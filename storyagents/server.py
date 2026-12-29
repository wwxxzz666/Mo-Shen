from __future__ import annotations

import asyncio
import inspect
import json
import mimetypes
import os
import re
import threading
import time
import uuid
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import unquote, urlparse

from storyagents.default_config import (
    DEFAULT_STORY_CONFIG,
    normalize_target_chapter_length,
    normalize_workflow_mode,
)
from storyagents.orchestration.story_graph import StoryAgentsGraph
from storyagents.orchestration.formatting import (
    ensure_chapter_summaries,
    normalize_chapter_beats,
    normalize_chapter_previous_versions,
    normalize_chapter_text,
    normalize_locked_chapters,
    normalize_style_reference,
    render_manuscript,
    summarize_chapter_fallback,
    sync_outline_and_beats,
)
from storyagents.orchestration.prompts import format_style_reference_block


H5_DIR = Path(__file__).resolve().parent / "h5"


WORKSHOP_LIMITS = {
    "quick": {
        "label": "灵感工坊",
        "max_chapters": None,
        "max_chapter_length": 5000,
        "max_continue_chapters": 3,
        "max_continuations": 2,
    },
    "standard": {
        "label": "故事工坊",
        "max_chapters": None,
        "max_chapter_length": 5000,
        "max_continue_chapters": 5,
        "max_continuations": 2,
    },
    "deep": {
        "label": "长篇工坊",
        "max_chapters": None,
        "max_chapter_length": 5000,
        "max_continue_chapters": None,
        "max_continuations": None,
    },
}


class TaskConflictError(ValueError):
    """Raised when a task action conflicts with the task's current state."""


class StoryTask:
    """In-process generation task that survives client disconnects."""

    def __init__(
        self,
        task_id: str,
        payload: dict[str, Any],
        overrides: Optional[dict[str, Any]] = None,
    ):
        self.task_id = task_id
        self.payload = payload
        self.overrides = dict(overrides) if overrides is not None else None
        self.status = "queued"
        self.events: list[dict[str, Any]] = []
        self.last_state: dict[str, Any] = {}
        self.story_id: Optional[str] = None
        self.error = ""
        self.pause_requested = False
        self.awaiting_outline = False
        self._outline_approved = False
        self._outline_override: Optional[dict[str, Any]] = None
        self._saving = False
        self.created_at = time.time()
        self.updated_at = self.created_at
        self._condition = threading.Condition()

    def _resolve_target_chapters(self) -> int:
        raw_target_chapters = self.last_state.get("target_chapters")
        if raw_target_chapters in (None, ""):
            raw_target_chapters = (
                self.payload.get("chapters")
                or DEFAULT_STORY_CONFIG["target_chapters"]
            )
        try:
            return max(1, int(raw_target_chapters))
        except (TypeError, ValueError):
            return max(1, int(DEFAULT_STORY_CONFIG["target_chapters"]))

    def _apply_outline_override_locked(
        self,
        *,
        plot_outline: Any = None,
        chapter_beats: Any = None,
    ) -> dict[str, Any]:
        if plot_outline is not None and not isinstance(plot_outline, str):
            raise ValueError("Field 'plot_outline' must be a string.")
        if chapter_beats is not None and (
            not isinstance(chapter_beats, list)
            or not all(isinstance(item, str) for item in chapter_beats)
        ):
            raise ValueError("Field 'chapter_beats' must be a list of strings.")

        cleaned_outline = plot_outline.strip() if isinstance(plot_outline, str) else ""
        cleaned_beats = (
            [item.strip() for item in chapter_beats if item.strip()]
            if isinstance(chapter_beats, list)
            else []
        )
        if not cleaned_outline and not cleaned_beats:
            raise ValueError("至少需要提供非空的 'plot_outline' 或 'chapter_beats'。")

        synced_outline, synced_beats = sync_outline_and_beats(
            plot_outline=plot_outline if cleaned_outline else None,
            chapter_beats=chapter_beats if cleaned_beats else None,
            fallback_outline=str(self.last_state.get("plot_outline") or ""),
            fallback_beats=list(self.last_state.get("chapter_beats") or []),
            target_chapters=self._resolve_target_chapters(),
        )
        override = {
            "plot_outline": synced_outline,
            "chapter_beats": list(synced_beats),
        }
        self._outline_override = override
        self.last_state["plot_outline"] = synced_outline
        self.last_state["chapter_beats"] = list(synced_beats)
        self.updated_at = time.time()
        return {
            "plot_outline": synced_outline,
            "chapter_beats": list(synced_beats),
        }

    def update_outline(
        self,
        *,
        plot_outline: Any = None,
        chapter_beats: Any = None,
    ) -> dict[str, Any]:
        with self._condition:
            if self.status in {"completed", "failed"} or not self.awaiting_outline:
                raise TaskConflictError("当前任务不在待确认大纲阶段，无法修改大纲。")
            return self._apply_outline_override_locked(
                plot_outline=plot_outline,
                chapter_beats=chapter_beats,
            )

    def get_outline_override(self) -> Optional[dict[str, Any]]:
        with self._condition:
            if self._outline_override is None:
                return None
            return {
                "plot_outline": str(self._outline_override.get("plot_outline") or ""),
                "chapter_beats": list(self._outline_override.get("chapter_beats") or []),
            }

    def set_awaiting_outline(self):
        with self._condition:
            self.awaiting_outline = True
            self.status = "awaiting_outline"
            self.updated_at = time.time()

    def append_event(
        self,
        event: dict[str, Any],
        *,
        mark_awaiting_outline: bool = False,
    ):
        with self._condition:
            self.events.append(event)
            event_type = event.get("event")
            if event_type == "node_complete":
                self.last_state.update(event.get("data") or {})
            elif event_type == "story_complete":
                for key, value in (event.get("data") or {}).items():
                    if value not in (None, "", []) or key not in self.last_state:
                        self.last_state[key] = value
            if mark_awaiting_outline:
                self.awaiting_outline = True
                self.status = "awaiting_outline"
            self.updated_at = time.time()

    def wait_if_paused(self):
        with self._condition:
            while (
                (self.awaiting_outline or self.pause_requested)
                and self.status not in {"completed", "failed"}
            ):
                if self.awaiting_outline:
                    if self.status != "awaiting_outline":
                        self.status = "awaiting_outline"
                        self.updated_at = time.time()
                elif self.pause_requested:
                    if self.status != "paused":
                        self.status = "paused"
                        self.updated_at = time.time()
                self._condition.wait(timeout=1)
            if self.status not in {"completed", "failed"} and self.status != "running":
                self.status = "running"
                self.updated_at = time.time()

    def pause(self):
        with self._condition:
            if self.status in {"queued", "running", "awaiting_outline"}:
                self.pause_requested = True
                self.updated_at = time.time()

    def resume(self):
        with self._condition:
            if self.status in {"completed", "failed"}:
                return
            self.pause_requested = False
            if self.status == "paused":
                self.status = "running"
            elif self.status == "awaiting_outline":
                self.awaiting_outline = False
                self._outline_approved = True
                self.status = "running"
            self.updated_at = time.time()
            self._condition.notify_all()

    def approve_outline(
        self,
        *,
        plot_outline: Any = None,
        chapter_beats: Any = None,
    ):
        with self._condition:
            if self.status in {"completed", "failed"}:
                return
            if plot_outline is not None or chapter_beats is not None:
                if not self.awaiting_outline:
                    raise TaskConflictError("当前任务不在待确认大纲阶段，无法修改大纲。")
                self._apply_outline_override_locked(
                    plot_outline=plot_outline,
                    chapter_beats=chapter_beats,
                )
            self.awaiting_outline = False
            self._outline_approved = True
            if self.pause_requested:
                self.status = "paused"
            else:
                self.status = "running"
                self._condition.notify_all()
            self.updated_at = time.time()

    def snapshot(self, after: int = 0) -> dict[str, Any]:
        with self._condition:
            safe_after = max(0, min(int(after), len(self.events)))
            completed_nodes: list[str] = []
            seen_nodes: set[str] = set()
            for event in self.events:
                if event.get("event") == "node_complete":
                    node_name = str((event.get("data") or {}).get("node") or "").strip()
                    if node_name and node_name not in seen_nodes:
                        seen_nodes.add(node_name)
                        completed_nodes.append(node_name)

            target_chapters = self._resolve_target_chapters()

            chapters = list(self.last_state.get("chapters") or [])
            completed_chapters = len(chapters)
            last_node = str(
                self.last_state.get("node")
                or (completed_nodes[-1] if completed_nodes else "")
            ).strip()
            current_draft = str(self.last_state.get("current_chapter_draft") or "").strip()

            writing_started = (
                completed_chapters > 0
                or bool(current_draft)
                or any(
                    node in {"Chapter Writer", "Continuity Reviewer", "Showrunner"}
                    for node in completed_nodes
                )
                or (
                    not self.awaiting_outline
                    and "Outline Agent" in completed_nodes
                    and self.status == "running"
                    and (
                        self._outline_approved
                        or not bool(self.payload.get("confirm_outline"))
                    )
                )
            )

            if self.status == "completed":
                phase = "completed"
                stage = f"已完成 {completed_chapters}/{target_chapters} 章"
                progress = 100
                current_chapter = target_chapters
            elif self.awaiting_outline or self.status == "awaiting_outline":
                phase = "awaiting_outline"
                stage = (
                    "待确认大纲（确认后将保持暂停）"
                    if self.pause_requested
                    else "待确认大纲"
                )
                progress = 25
                current_chapter = 0
            elif self._saving or completed_chapters >= target_chapters:
                phase = "saving"
                stage = f"已完成 {completed_chapters}/{target_chapters} 章 · 正在保存存档"
                progress = 95
                current_chapter = target_chapters
            elif writing_started:
                phase = "writing"
                current_chapter = min(target_chapters, completed_chapters + 1)
                if last_node == "Chapter Writer" and completed_chapters < current_chapter:
                    sub = 0.55
                elif (
                    last_node == "Continuity Reviewer"
                    and completed_chapters < current_chapter
                ):
                    sub = 0.8
                else:
                    sub = 0.15
                progress = min(
                    92,
                    max(
                        28,
                        int(round(25 + ((completed_chapters + sub) / target_chapters) * 65)),
                    ),
                )
                if completed_chapters > 0:
                    stage = (
                        f"已完成 {completed_chapters}/{target_chapters} 章 · "
                        f"正在写第 {current_chapter}/{target_chapters} 章"
                    )
                else:
                    stage = f"正在写第 {current_chapter}/{target_chapters} 章"
            elif self.status == "queued" and not completed_nodes:
                phase = "queued"
                stage = "任务排队中"
                progress = 5
                current_chapter = 0
            else:
                phase = "planning"
                stage = "策划中"
                current_chapter = 0
                planning_weights = {
                    "Planner": 15,
                    "Worldbuilder": 18,
                    "Character Designer": 21,
                    "Outline Agent": 25,
                }
                scores = [
                    planning_weights[node]
                    for node in completed_nodes
                    if node in planning_weights
                ]
                progress = min(25, max(10, max(scores) if scores else 10))

            if self.status == "failed":
                phase = "failed"
                stage = "创作失败"
                progress = min(95, progress)
            elif self.status == "paused":
                if phase == "saving":
                    phase = "paused"
                stage = "已暂停"
            elif self.pause_requested and self.status in {"queued", "running"}:
                stage = "等待当前步骤结束"

            state_snapshot = {
                "plot_outline": self.last_state.get("plot_outline", ""),
                "chapter_beats": normalize_chapter_beats(
                    self.last_state.get("chapter_beats") or [],
                    preserve_empty=True,
                ),
                "story_title": self.last_state.get("story_title", ""),
                "story_brief": self.last_state.get("story_brief", ""),
                "story_bible": self.last_state.get("story_bible", ""),
                "character_sheets": self.last_state.get("character_sheets", ""),
                "current_chapter_index": self.last_state.get("current_chapter_index", 0),
                "current_chapter_draft": self.last_state.get("current_chapter_draft", ""),
                "chapters": chapters,
                "chapter_summaries": list(self.last_state.get("chapter_summaries") or []),
                "continuity_notes": self.last_state.get("continuity_notes", ""),
                "final_manuscript": self.last_state.get("final_manuscript", ""),
                "target_chapters": target_chapters,
                "target_chapter_length": normalize_target_chapter_length(
                    self.last_state.get("target_chapter_length")
                    or self.payload.get("chapter_length")
                    or self.payload.get("target_chapter_length")
                    or DEFAULT_STORY_CONFIG["target_chapter_length"]
                ),
                "node": last_node,
                "completed_nodes": completed_nodes,
            }
            return {
                "task_id": self.task_id,
                "status": self.status,
                "phase": phase,
                "stage": stage,
                "progress": progress,
                "pause_requested": self.pause_requested,
                "awaiting_outline": self.awaiting_outline,
                "completed_chapters": completed_chapters,
                "current_chapter": current_chapter,
                "target_chapters": target_chapters,
                "story_id": self.story_id,
                "error": self.error,
                "workflow_mode": _resolve_mode(self.payload),
                "next_cursor": len(self.events),
                "events": self.events[safe_after:],
                "created_at": self.created_at,
                "updated_at": self.updated_at,
                "state": state_snapshot,
            }


class StoryTaskRegistry:
    """Thread-safe registry shared by all request handlers in one server."""

    _TERMINAL_STATUSES = frozenset({"completed", "failed"})
    _TERMINAL_TASK_TTL_SECONDS = 7200
    _MAX_TERMINAL_TASKS = 200

    def __init__(self):
        self._tasks: dict[str, StoryTask] = {}
        self._active_story_writes: dict[str, str] = {}
        self._last_updated_at_us: int = 0
        self._lock = threading.Lock()

    def _prune_terminal_tasks_locked(self, now: float) -> None:
        terminal: list[tuple[float, str]] = []
        for task_id, existing in list(self._tasks.items()):
            with existing._condition:
                status = existing.status
                updated_at = existing.updated_at
            if status not in self._TERMINAL_STATUSES:
                continue
            if now - updated_at > self._TERMINAL_TASK_TTL_SECONDS:
                self._tasks.pop(task_id, None)
            else:
                terminal.append((updated_at, task_id))
        if len(terminal) > self._MAX_TERMINAL_TASKS:
            terminal.sort(key=lambda item: item[0])
            excess = len(terminal) - self._MAX_TERMINAL_TASKS
            for _, task_id in terminal[:excess]:
                self._tasks.pop(task_id, None)

    def create(
        self,
        payload: dict[str, Any],
        overrides: Optional[dict[str, Any]] = None,
    ) -> StoryTask:
        task = StoryTask(uuid.uuid4().hex, payload, overrides=overrides)
        with self._lock:
            self._prune_terminal_tasks_locked(task.created_at)
            self._tasks[task.task_id] = task
        return task

    def get(self, task_id: str) -> Optional[StoryTask]:
        with self._lock:
            return self._tasks.get(task_id)

    def try_acquire_story_write(self, story_id: str, op: str) -> Optional[str]:
        with self._lock:
            existing = self._active_story_writes.get(story_id)
            if existing is not None:
                return existing
            self._active_story_writes[story_id] = op
            return None

    def release_story_write(self, story_id: str) -> None:
        with self._lock:
            self._active_story_writes.pop(story_id, None)

    def try_acquire_continuation(self, story_id: str) -> bool:
        return self.try_acquire_story_write(story_id, "continue") is None

    def release_continuation(self, story_id: str) -> None:
        self.release_story_write(story_id)

    def is_continuing(self, story_id: str) -> bool:
        with self._lock:
            return self._active_story_writes.get(story_id) == "continue"

    def next_updated_at(self, previous: Optional[str] = None) -> str:
        with self._lock:
            now_us = time.time_ns() // 1000
            if now_us <= self._last_updated_at_us:
                now_us = self._last_updated_at_us + 1
            while True:
                self._last_updated_at_us = now_us
                sec, micros = divmod(now_us, 1_000_000)
                candidate = (
                    f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(sec))}"
                    f".{micros:06d}"
                )
                if previous is None or candidate != str(previous):
                    return candidate
                now_us += 1


AUTHOR_STYLE_PROFILES = {
    "jia_pingwa": {
        "label": "贾平凹",
        "guidance": "favor grounded local detail, layered human relationships, and a patient, quietly pressurized narrative pace",
    },
    "wang_xiaobo": {
        "label": "王小波",
        "guidance": "favor lucid wit, restrained irony, intellectual play, and a clear-eyed response to absurd situations",
    },
    "wang_shuo": {
        "label": "王朔",
        "guidance": "favor lively urban dialogue, sharp social observation, irreverent humor, and characters who reveal themselves through verbal sparring",
    },
    "lv_xin": {
        "label": "吕新",
        "guidance": "favor restraint, distance, suggestive fragments, and emotional weight carried by what remains unsaid",
    },
    "tian_er": {
        "label": "田耳",
        "guidance": "favor everyday texture, a quietly uncanny undercurrent, vivid secondary characters, and tension emerging from ordinary life",
    },
    "su_tong": {
        "label": "苏童",
        "guidance": "favor sensory imagery, family and social undercurrents, elegant darkness, and a durable sense of fate",
    },
    "yu_hua": {
        "label": "余华",
        "guidance": "favor plainspoken narration, concrete events, emotional restraint, and humane attention to absurd or difficult circumstances",
    },
}


def normalize_author_style(value: Any) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in AUTHOR_STYLE_PROFILES else ""


def get_author_style_label(value: Any) -> str:
    key = normalize_author_style(value)
    return AUTHOR_STYLE_PROFILES.get(key, {}).get("label", "")


def get_author_style_guidance(value: Any) -> str:
    key = normalize_author_style(value)
    return AUTHOR_STYLE_PROFILES.get(key, {}).get("guidance", "")


def enrich_generation_prompt(prompt: str, payload: dict[str, Any]) -> str:
    """Carry form choices into every Agent without changing the public API shape."""
    constraints = []
    for label, key in (("Genre", "genre"), ("Tone", "tone"), ("Audience", "audience")):
        value = str(payload.get(key, "") or "").strip()
        if value:
            constraints.append(f"{label}: {value}")

    style_key = normalize_author_style(payload.get("author_style"))
    if style_key:
        profile = AUTHOR_STYLE_PROFILES[style_key]
        constraints.append(
            "Reference author: "
            f"{profile['label']}. Use only these high-level narrative qualities: {profile['guidance']}. "
            "Create original plot, characters, scenes, and wording; do not imitate signature phrasing or reproduce existing passages."
        )

    style_reference = payload.get("style_reference") or ""
    if style_reference:
        style_block = format_style_reference_block(style_reference)
        if style_block:
            constraints.append(f"Confirmed style preview:\n{style_block}")
        else:
            constraints.append(f"Confirmed style preview: {style_reference}")

    if not constraints:
        return prompt
    return f"{prompt}\n\nCreative constraints:\n" + "\n".join(
        f"- {item}" for item in constraints
    )


def build_continuation_context_prompt(
    existing_story: dict[str, Any],
    continue_chapters: int,
) -> str:
    """Build a structured continuation prompt with full story memory and closing hook."""
    story_title = str(existing_story.get("story_title", "") or "").strip()
    story_brief = str(existing_story.get("story_brief", "") or "").strip()
    story_bible = str(existing_story.get("story_bible", "") or "").strip()
    character_sheets = str(existing_story.get("character_sheets", "") or "").strip()
    plot_outline = str(existing_story.get("plot_outline", "") or "").strip()
    continuity_notes = str(existing_story.get("continuity_notes", "") or "").strip()
    existing_chapters = [
        normalize_chapter_text(chapter)
        for chapter in (existing_story.get("chapters", []) or [])
    ]
    existing_summaries = ensure_chapter_summaries(
        existing_chapters,
        existing_story.get("chapter_summaries", []) or [],
    )

    sections = [f"继续创作故事《{story_title}》。"]

    if story_brief:
        sections.append(f"故事简介：\n{story_brief}")
    if story_bible:
        sections.append(f"世界观设定：\n{story_bible}")
    if character_sheets:
        sections.append(f"人物设定：\n{character_sheets}")
    if plot_outline:
        sections.append(f"已有大纲：\n{plot_outline}")
    if continuity_notes:
        sections.append(f"连续性备忘：\n{continuity_notes}")

    chapter_blocks = [
        f"--- 第 {index + 1} 章 ---\n{summary}"
        for index, summary in enumerate(existing_summaries)
    ]

    sections.append(
        f"已完成章节（共 {len(existing_chapters)} 章）：\n"
        + "\n".join(chapter_blocks)
    )

    if existing_chapters:
        closing_excerpt = normalize_chapter_text(existing_chapters[-1])[-500:].strip()
        if closing_excerpt:
            sections.append(
                f"上一章结尾原文节选（第 {len(existing_chapters)} 章末尾，请自然承接此处场景与悬念）：\n{closing_excerpt}"
            )

    sections.append(
        f"请继续创作后续 {continue_chapters} 章，保持故事的连贯性、人物设定与风格一致性。"
    )
    return "\n\n".join(sections)


_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def validate_story_id(story_id: str) -> str:
    if not isinstance(story_id, str) or not story_id:
        raise ValueError("Invalid story ID.")
    if story_id != story_id.strip() or story_id.startswith(".") or story_id.endswith("."):
        raise ValueError("Invalid story ID.")
    if ".." in story_id or "/" in story_id or "\\" in story_id or ":" in story_id:
        raise ValueError("Invalid story ID.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in story_id):
        raise ValueError("Invalid story ID.")
    stem = story_id.split(".", 1)[0].rstrip(" ")
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        raise ValueError("Invalid story ID.")
    return story_id


def _sanitize_story_title(title: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|\x00-\x1f\x7f]', "", str(title or ""))
    cleaned = cleaned.replace("..", "_")
    cleaned = cleaned.strip(" .\t\r\n")[:40].strip(" .\t\r\n")
    if not cleaned:
        return ""
    stem = cleaned.split(".", 1)[0].rstrip(" ")
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"story_{cleaned}"[:40].strip(" .\t\r\n")
    return cleaned


def _is_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _resolve_mode(payload: dict[str, Any]) -> str:
    for key in ("mode", "workflow_mode"):
        raw = payload.get(key)
        if _is_present(raw):
            return normalize_workflow_mode(raw)
    return "quick"


def _resolve_chapter_length_input(
    payload: dict[str, Any],
    fallback: Any = None,
) -> Any:
    raw_length = payload.get("chapter_length")
    if _is_present(raw_length):
        return raw_length.strip() if isinstance(raw_length, str) else raw_length
    raw_target = payload.get("target_chapter_length")
    if _is_present(raw_target):
        return raw_target.strip() if isinstance(raw_target, str) else raw_target
    return fallback


def get_workshop_limits(mode: Any) -> dict[str, Any]:
    return WORKSHOP_LIMITS[normalize_workflow_mode(mode)]


def _positive_int(value: Any, field_name: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{field_name}' must be a positive integer.") from exc
    if parsed < 1:
        raise ValueError(f"Field '{field_name}' must be at least 1.")
    return parsed


def validate_workshop_request(payload: dict[str, Any]) -> tuple[str, int, int]:
    """Validate initial-generation limits for the selected workshop."""
    mode = _resolve_mode(payload)
    limits = get_workshop_limits(mode)
    raw_chapters = payload.get("chapters")
    if _is_present(raw_chapters):
        chapters_input = (
            raw_chapters.strip() if isinstance(raw_chapters, str) else raw_chapters
        )
    else:
        chapters_input = DEFAULT_STORY_CONFIG["target_chapters"]
    chapters = _positive_int(chapters_input, "chapters")
    chapter_length = normalize_target_chapter_length(
        _resolve_chapter_length_input(payload)
    )
    max_chapters = limits["max_chapters"]
    if max_chapters is not None and chapters > max_chapters:
        raise ValueError(f"{limits['label']}单次最多生成 {max_chapters} 章。")
    if chapter_length > limits["max_chapter_length"]:
        raise ValueError(
            f"{limits['label']}每章最多 {limits['max_chapter_length']} 字。"
        )
    return mode, chapters, chapter_length


def validate_continuation_request(
    payload: dict[str, Any],
    *,
    used_continuations: int,
) -> tuple[str, int]:
    """Validate a continuation without applying a hidden cap to long-form mode."""
    mode = _resolve_mode(payload)
    limits = get_workshop_limits(mode)
    max_runs = limits["max_continuations"]
    if max_runs is not None and used_continuations >= max_runs:
        raise ValueError(f"{limits['label']}最多续写 {max_runs} 次。")
    raw_continue = payload.get("continue_chapters")
    continue_input = (
        (raw_continue.strip() if isinstance(raw_continue, str) else raw_continue)
        if _is_present(raw_continue)
        else 3
    )
    chapters = _positive_int(continue_input, "continue_chapters")
    max_chapters = limits["max_continue_chapters"]
    if max_chapters is not None and chapters > max_chapters:
        raise ValueError(f"{limits['label']}每次续写最多 {max_chapters} 章。")
    return mode, chapters


def build_runtime_config(
    *,
    provider: Optional[str] = None,
    deep_model: Optional[str] = None,
    quick_model: Optional[str] = None,
    workflow_mode: Optional[str] = None,
    output_language: Optional[str] = None,
    chapter_count: Optional[int] = None,
    target_chapter_length: Optional[int] = None,
    author_style: Optional[str] = None,
    style_reference: Optional[str] = None,
    continuation_context: Optional[dict[str, Any]] = None,
    results_dir: Optional[str] = None,
    deepseek_reasoning_effort: Optional[str] = None,
    deepseek_thinking_enabled: Optional[bool] = None,
) -> dict[str, Any]:
    config = DEFAULT_STORY_CONFIG.copy()
    if provider:
        config["llm_provider"] = provider
    if deep_model:
        config["deep_think_llm"] = deep_model
    if quick_model:
        config["quick_think_llm"] = quick_model
    if workflow_mode:
        config["workflow_mode"] = normalize_workflow_mode(workflow_mode)
        config["fast_mode"] = config["workflow_mode"] == "quick"
        if config["workflow_mode"] == "deep":
            config["max_revision_rounds"] = max(int(config["max_revision_rounds"]), 3)
    if output_language:
        config["output_language"] = output_language
    if chapter_count is not None:
        config["target_chapters"] = chapter_count
    if target_chapter_length is not None:
        config["target_chapter_length"] = normalize_target_chapter_length(
            target_chapter_length
        )
    if author_style is not None:
        style_key = normalize_author_style(author_style)
        config["author_style"] = style_key
        config["author_style_label"] = get_author_style_label(style_key)
        config["author_style_guidance"] = get_author_style_guidance(style_key)
    if style_reference is not None:
        config["style_reference"] = str(style_reference or "")
    if continuation_context is not None:
        config["continuation_context"] = continuation_context
    if results_dir:
        config["results_dir"] = results_dir
    if deepseek_reasoning_effort:
        config["deepseek_reasoning_effort"] = deepseek_reasoning_effort
    if deepseek_thinking_enabled is not None:
        config["deepseek_thinking_enabled"] = deepseek_thinking_enabled
    return config


def build_request_overrides(payload: dict[str, Any]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    field_map = {
        "provider": "llm_provider",
        "deep_model": "deep_think_llm",
        "quick_model": "quick_think_llm",
        "output_language": "output_language",
        "deepseek_reasoning_effort": "deepseek_reasoning_effort",
        "deepseek_thinking_enabled": "deepseek_thinking_enabled",
        "author_style": "author_style",
    }
    for incoming, target in field_map.items():
        if incoming in payload and payload[incoming] not in (None, ""):
            overrides[target] = (
                normalize_author_style(payload[incoming])
                if incoming == "author_style"
                else payload[incoming]
            )
    if _is_present(payload.get("mode")) or _is_present(payload.get("workflow_mode")):
        overrides["workflow_mode"] = _resolve_mode(payload)
    if "style_reference" in payload and payload["style_reference"] not in (None, ""):
        normalized_ref = normalize_style_reference(payload["style_reference"])
        if normalized_ref:
            overrides["style_reference"] = normalized_ref
    if _is_present(payload.get("chapters")):
        _, chapters, _ = validate_workshop_request(payload)
        overrides["target_chapters"] = chapters
    chapter_length = _resolve_chapter_length_input(payload)
    if chapter_length is not None:
        _, _, normalized_length = validate_workshop_request(payload)
        overrides["target_chapter_length"] = normalized_length
    if "workflow_mode" in overrides:
        overrides["fast_mode"] = overrides["workflow_mode"] == "quick"
        if overrides["workflow_mode"] == "deep":
            overrides["max_revision_rounds"] = max(
                int(DEFAULT_STORY_CONFIG["max_revision_rounds"]),
                3,
            )
    return overrides


def build_story_response_payload(
    state: dict[str, Any],
    manuscript: str,
    *,
    overrides: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    resolved_overrides = overrides or {}
    chapters = [normalize_chapter_text(item) for item in (state.get("chapters", []) or [])]
    chapter_summaries = ensure_chapter_summaries(
        chapters,
        state.get("chapter_summaries", []) or [],
    )
    canonical_manuscript = str(manuscript or "").replace("\r\n", "\n").strip()
    if not canonical_manuscript and chapters:
        canonical_manuscript = render_manuscript(chapters)
    style_reference = (
        state.get("style_reference")
        or state.get("_style_reference")
        or resolved_overrides.get("style_reference")
        or ""
    )
    return {
        "story_title": state.get("story_title", ""),
        "story_brief": state.get("story_brief", ""),
        "story_bible": state.get("story_bible", ""),
        "character_sheets": state.get("character_sheets", ""),
        "plot_outline": state.get("plot_outline", ""),
        "chapter_beats": normalize_chapter_beats(
            state.get("chapter_beats") or [],
            preserve_empty=True,
        ),
        "current_chapter_draft": state.get("current_chapter_draft", ""),
        "chapters": chapters,
        "chapter_summaries": chapter_summaries,
        "locked_chapters": normalize_locked_chapters(
            state.get("locked_chapters") or [],
            len(chapters),
        ),
        "chapter_previous_versions": normalize_chapter_previous_versions(
            state.get("chapter_previous_versions") or {},
            len(chapters),
        ),
        "continuity_notes": state.get("continuity_notes", ""),
        "showrunner_status": state.get("showrunner_status", ""),
        "final_manuscript": canonical_manuscript,
        "target_chapter_length": normalize_target_chapter_length(
            state.get("target_chapter_length")
            or resolved_overrides.get("target_chapter_length")
            or DEFAULT_STORY_CONFIG["target_chapter_length"]
        ),
        "workflow_mode": normalize_workflow_mode(
            resolved_overrides.get("workflow_mode")
            or state.get("workflow_mode")
            or state.get("_workflow_mode")
        ),
        "author_style": normalize_author_style(
            state.get("author_style")
            or state.get("_author_style")
            or resolved_overrides.get("author_style")
        ),
        "style_reference": style_reference,
    }


def merge_story_payloads(
    existing_story: dict[str, Any],
    generated_story: dict[str, Any],
) -> dict[str, Any]:
    existing_chapters = [
        normalize_chapter_text(chapter)
        for chapter in (existing_story.get("chapters", []) or [])
    ]
    new_chapters = [
        normalize_chapter_text(chapter)
        for chapter in (generated_story.get("chapters", []) or [])
    ]
    merged_chapters = existing_chapters + new_chapters

    existing_summaries = ensure_chapter_summaries(
        existing_chapters,
        existing_story.get("chapter_summaries", []) or [],
    )
    new_summaries = ensure_chapter_summaries(
        new_chapters,
        generated_story.get("chapter_summaries", []) or [],
    )
    merged_summaries = existing_summaries + new_summaries

    existing_outline = str(existing_story.get("plot_outline", "") or "").strip()
    new_outline = str(generated_story.get("plot_outline", "") or "").strip()
    if existing_outline and new_outline and new_outline not in existing_outline:
        merged_outline = f"{existing_outline}\n\n{new_outline}"
    else:
        merged_outline = existing_outline or new_outline

    existing_notes = str(existing_story.get("continuity_notes", "") or "").strip()
    new_notes = str(generated_story.get("continuity_notes", "") or "").strip()
    if existing_notes and new_notes:
        if existing_notes == new_notes or new_notes in existing_notes:
            merged_notes = existing_notes
        elif existing_notes in new_notes:
            merged_notes = new_notes
        else:
            merged_notes = f"{existing_notes}\n\n{new_notes}"
    else:
        merged_notes = existing_notes or new_notes

    final_manuscript = render_manuscript(merged_chapters)
    merged_style_reference = (
        existing_story.get("_style_reference")
        or existing_story.get("style_reference")
        or generated_story.get("style_reference")
        or ""
    )

    existing_beats = normalize_chapter_beats(
        existing_story.get("chapter_beats") or [],
        preserve_empty=True,
    )
    new_beats = normalize_chapter_beats(
        generated_story.get("chapter_beats") or [],
        preserve_empty=True,
    )
    if any(new_beats):
        padded_existing = list(existing_beats) + [
            "" for _ in range(max(0, len(existing_chapters) - len(existing_beats)))
        ]
        merged_beats = padded_existing[: len(existing_chapters)] + new_beats
    else:
        merged_beats = existing_beats

    merged_locked = normalize_locked_chapters(
        existing_story.get("locked_chapters") or [],
        len(merged_chapters),
    )
    merged_previous_versions = normalize_chapter_previous_versions(
        existing_story.get("chapter_previous_versions") or {},
        len(merged_chapters),
    )

    return {
        "story_title": existing_story.get("story_title") or generated_story.get("story_title", ""),
        "story_brief": existing_story.get("story_brief") or generated_story.get("story_brief", ""),
        "story_bible": existing_story.get("story_bible") or generated_story.get("story_bible", ""),
        "character_sheets": existing_story.get("character_sheets") or generated_story.get("character_sheets", ""),
        "plot_outline": merged_outline,
        "chapter_beats": merged_beats,
        "current_chapter_draft": (
            merged_chapters[-1]
            if merged_chapters
            else (
                generated_story.get("current_chapter_draft")
                or existing_story.get("current_chapter_draft", "")
            )
        ),
        "chapters": merged_chapters,
        "chapter_summaries": merged_summaries,
        "locked_chapters": merged_locked,
        "chapter_previous_versions": merged_previous_versions,
        "continuity_notes": merged_notes,
        "showrunner_status": generated_story.get("showrunner_status") or existing_story.get("showrunner_status", ""),
        "final_manuscript": final_manuscript,
        "style_reference": merged_style_reference,
        "target_chapter_length": normalize_target_chapter_length(
            generated_story.get("target_chapter_length")
            or existing_story.get("target_chapter_length")
            or DEFAULT_STORY_CONFIG["target_chapter_length"]
        ),
    }


class StoryAgentsRequestHandler(BaseHTTPRequestHandler):
    server_version = "StoryAgentsHTTP/0.1"

    def __init__(
        self,
        *args,
        graph_factory: Callable[[dict[str, Any]], StoryAgentsGraph],
        h5_dir: Path,
        results_dir: Path,
        task_registry: StoryTaskRegistry,
        **kwargs,
    ):
        self.graph_factory = graph_factory
        self.h5_dir = h5_dir
        self.results_dir = results_dir
        self.task_registry = task_registry
        super().__init__(*args, **kwargs)

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_common_headers(content_type="application/json")
        self.send_header("Access-Control-Request-Method", "GET, POST, PATCH, DELETE, OPTIONS")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            self._send_json({"status": "ok"})
            return

        if parsed.path == "/api/storyagents/stories":
            self._list_stories()
            return

        stories_prefix = "/api/storyagents/stories/"
        if parsed.path.startswith(stories_prefix):
            story_id = parsed.path.removeprefix(stories_prefix)
            self._serve_story(story_id)
            return

        if parsed.path.startswith("/api/storyagents/tasks/"):
            task_id = parsed.path.removeprefix("/api/storyagents/tasks/").strip("/")
            self._serve_task(task_id, parsed.query)
            return

        if parsed.path in ("/", "/h5", "/h5/"):
            self._serve_file(self.h5_dir / "index.html")
            return

        if parsed.path.startswith("/h5/"):
            relative = unquote(parsed.path.removeprefix("/h5/")).strip("/")
            if (
                "\\" in relative
                or ":" in relative
                or "\x00" in relative
                or ".." in Path(relative).parts
            ):
                self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
                return
            h5_root = self.h5_dir.resolve()
            target = (h5_root / relative).resolve()
            if not target.is_relative_to(h5_root):
                self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
                return
            self._serve_file(target)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_DELETE(self):
        parsed = urlparse(self.path)
        prefix = "/api/storyagents/stories/"
        if parsed.path.startswith(prefix):
            story_id = parsed.path.removeprefix(prefix)
            self._delete_story(story_id)
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_PATCH(self):
        parsed = urlparse(self.path)
        prefix = "/api/storyagents/stories/"
        if parsed.path.startswith(prefix):
            story_id = parsed.path.removeprefix(prefix)
            self._update_story(story_id)
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path == "/api/storyagents/draft":
            self._handle_draft()
            return

        if parsed.path == "/api/storyagents/draft/stream":
            self._handle_draft_stream()
            return

        if parsed.path == "/api/storyagents/preview":
            self._handle_preview()
            return

        if parsed.path == "/api/storyagents/tasks":
            self._create_task()
            return

        if parsed.path.startswith("/api/storyagents/tasks/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 4 and parts[:3] == ["api", "storyagents", "tasks"]:
                self._control_task(parts[3], "resume")
                return
            if len(parts) == 5 and parts[:3] == ["api", "storyagents", "tasks"]:
                self._control_task(parts[3], parts[4])
                return

        if parsed.path == "/api/storyagents/edit":
            self._handle_edit()
            return

        if parsed.path == "/api/storyagents/continue":
            self._handle_continue()
            return

        stories_prefix = "/api/storyagents/stories/"
        if parsed.path.startswith(stories_prefix):
            rest = parsed.path.removeprefix(stories_prefix)
            parts = rest.split("/")
            if any(not part for part in parts):
                self._send_json(
                    {"error": "Invalid story chapter route."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if len(parts) == 4 and parts[1] == "chapters":
                raw_story_id, _, raw_index, subaction = parts
                if subaction == "lock":
                    self._handle_chapter_lock(raw_story_id, raw_index)
                    return
                if subaction == "rewrite":
                    self._handle_chapter_rewrite(raw_story_id, raw_index)
                    return
                if subaction == "rollback":
                    self._handle_chapter_rollback(raw_story_id, raw_index)
                    return
                self._send_json(
                    {"error": "Unsupported chapter action."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if (
                len(parts) == 5
                and parts[1] == "chapters"
                and parts[3] == "rewrite"
                and parts[4] == "accept"
            ):
                self._handle_chapter_rewrite_accept(parts[0], parts[2])
                return
            self._send_json(
                {"error": "Invalid story chapter route."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def _create_task(self):
        try:
            payload = self._read_json_body()
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                raise ValueError("Field 'prompt' is required.")
            _, chapter_count, _ = validate_workshop_request(payload)
            payload = dict(payload)
            payload["chapters"] = chapter_count
            overrides = build_request_overrides(payload)
            payload["style_reference"] = overrides.get("style_reference", "")
            task = self.task_registry.create(payload, overrides=overrides)
            worker = threading.Thread(
                target=self._run_task,
                args=(task,),
                daemon=True,
                name=f"story-task-{task.task_id[:8]}",
            )
            worker.start()
            self._send_json(task.snapshot(), status=HTTPStatus.ACCEPTED)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    def _run_task(self, task: StoryTask):
        try:
            payload = dict(task.payload)
            overrides = (
                dict(task.overrides)
                if task.overrides is not None
                else build_request_overrides(payload)
            )
            graph = self.graph_factory(overrides)
            prompt = enrich_generation_prompt(str(payload["prompt"]).strip(), payload)
            task.wait_if_paused()
            with task._condition:
                task.status = "running"
                task.updated_at = time.time()
            require_outline = bool(payload.get("confirm_outline"))
            stream_kwargs: dict[str, Any] = {
                "target_chapters": int(payload["chapters"]),
            }
            try:
                sig = inspect.signature(graph.generate_story_stream)
                params = sig.parameters
                if "get_outline_override" in params or any(
                    param.kind == inspect.Parameter.VAR_KEYWORD
                    for param in params.values()
                ):
                    stream_kwargs["get_outline_override"] = task.get_outline_override
            except (TypeError, ValueError):
                pass
            for event in graph.generate_story_stream(
                prompt,
                **stream_kwargs,
            ):
                node = (event.get("data") or {}).get("node")
                task.append_event(
                    event,
                    mark_awaiting_outline=(require_outline and node == "Outline Agent"),
                )
                task.wait_if_paused()

            with task._condition:
                final_state = dict(task.last_state)
                final_manuscript = str(final_state.get("final_manuscript") or "").strip()
                if not final_manuscript and final_state.get("chapters"):
                    final_manuscript = render_manuscript(final_state["chapters"])
                    final_state["final_manuscript"] = final_manuscript
                if not final_manuscript:
                    raise RuntimeError("Story generation finished without a final manuscript.")
                task._saving = True
                task.updated_at = time.time()

            response = build_story_response_payload(
                final_state,
                final_manuscript,
                overrides=overrides,
            )
            story_id = self._save_story(payload, response)
            with task._condition:
                task.story_id = story_id
                task._saving = False
                task.awaiting_outline = False
                task.pause_requested = False
                task.events.append(
                    {
                        "event": "story_saved",
                        "data": {
                            "story_id": story_id,
                            "workflow_mode": response["workflow_mode"],
                            "chapters": len(response["chapters"]),
                        },
                    }
                )
                task.status = "completed"
                task.updated_at = time.time()
        except Exception as exc:
            with task._condition:
                task._saving = False
                task.awaiting_outline = False
                task.pause_requested = False
                task.error = str(exc)
                task.status = "failed"
                task.updated_at = time.time()
            task.append_event(
                {
                    "event": "error",
                    "error": str(exc),
                    "type": exc.__class__.__name__,
                }
            )

    def _serve_task(self, task_id: str, query: str):
        task = self.task_registry.get(unquote(task_id))
        if task is None:
            self._send_json({"error": "Task not found."}, status=HTTPStatus.NOT_FOUND)
            return
        after = 0
        for pair in query.split("&"):
            if pair.startswith("after="):
                try:
                    after = int(pair.split("=", 1)[1])
                except ValueError:
                    after = 0
        self._send_json(task.snapshot(after))

    def _control_task(self, task_id: str, action: str):
        task = self.task_registry.get(unquote(task_id))
        if task is None:
            self._send_json({"error": "Task not found."}, status=HTTPStatus.NOT_FOUND)
            return
        if action == "pause":
            task.pause()
        elif action == "outline":
            try:
                payload = self._read_json_body()
                task.update_outline(
                    plot_outline=payload.get("plot_outline"),
                    chapter_beats=payload.get("chapter_beats"),
                )
            except TaskConflictError as exc:
                self._send_json(
                    {"error": str(exc), "code": "task_state_conflict"},
                    status=HTTPStatus.CONFLICT,
                )
                return
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
        elif action == "approve-outline":
            try:
                payload = self._read_json_body()
                task.approve_outline(
                    plot_outline=payload.get("plot_outline"),
                    chapter_beats=payload.get("chapter_beats"),
                )
            except TaskConflictError as exc:
                self._send_json(
                    {"error": str(exc), "code": "task_state_conflict"},
                    status=HTTPStatus.CONFLICT,
                )
                return
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
        elif action == "resume":
            task.resume()
        else:
            self._send_json({"error": "Unsupported task action."}, status=HTTPStatus.BAD_REQUEST)
            return
        self._send_json(task.snapshot())

    def _handle_draft(self):
        try:
            payload = self._read_json_body()
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                self._send_json(
                    {"error": "Field 'prompt' is required."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            _, chapter_count, _ = validate_workshop_request(payload)

            payload = dict(payload)
            overrides = build_request_overrides(payload)
            payload["style_reference"] = overrides.get("style_reference", "")
            graph = self.graph_factory(overrides)
            generation_prompt = enrich_generation_prompt(prompt, payload)
            state, manuscript = graph.generate_story(
                generation_prompt,
                target_chapters=chapter_count,
            )
            response = build_story_response_payload(
                state,
                manuscript,
                overrides=overrides,
            )
            story_id = self._save_story(payload, response)
            response["story_id"] = story_id
            self._send_json(response)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "type": exc.__class__.__name__},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_draft_stream(self):
        sse_started = False
        try:
            payload = self._read_json_body()
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                self._send_json(
                    {"error": "Field 'prompt' is required."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            _, chapter_count, _ = validate_workshop_request(payload)

            payload = dict(payload)
            overrides = build_request_overrides(payload)
            payload["style_reference"] = overrides.get("style_reference", "")
            graph = self.graph_factory(overrides)
            generation_prompt = enrich_generation_prompt(prompt, payload)

            # Send SSE headers
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            sse_started = True

            # Stream events
            last_state: dict[str, Any] = {}
            saw_story_complete = False
            for event in graph.generate_story_stream(
                generation_prompt,
                target_chapters=chapter_count,
            ):
                if not self._write_sse_event(event):
                    break

                # Track state only after SSE send succeeds
                event_type = event.get("event")
                raw_data = event.get("data") or {}
                if event_type == "node_complete":
                    last_state.update(raw_data)
                elif event_type == "story_complete":
                    saw_story_complete = True
                    for key, value in raw_data.items():
                        if value not in (None, "", []) or key not in last_state:
                            last_state[key] = value

            # Save final story only after complete stream delivery
            final_manuscript = str(last_state.get("final_manuscript") or "").strip()
            if (
                saw_story_complete
                and len(last_state.get("chapters") or []) == chapter_count
                and last_state.get("showrunner_status") == "Complete"
                and final_manuscript
            ):
                response = build_story_response_payload(
                    last_state,
                    final_manuscript,
                    overrides=overrides,
                )
                story_id = self._save_story(payload, response)
                saved_event = {
                    "event": "story_saved",
                    "data": {
                        "story_id": story_id,
                        "workflow_mode": response["workflow_mode"],
                        "chapters": len(response["chapters"]),
                    },
                }
                self._write_sse_event(saved_event)

        except ValueError as exc:
            if sse_started:
                self._write_sse_event({"event": "error", "error": str(exc)})
            else:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            if sse_started:
                self._write_sse_event(
                    {"event": "error", "error": str(exc), "type": exc.__class__.__name__},
                )
            else:
                self._send_json(
                    {"error": str(exc), "type": exc.__class__.__name__},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )

    def _handle_preview(self):
        """Generate a short, unsaved sample using the current workshop settings."""
        try:
            payload = self._read_json_body()
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                self._send_json(
                    {"error": "Field 'prompt' is required."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            from agentscope.agent import Agent, InjectionConfig, ReActConfig
            from agentscope.message import UserMsg
            from storyagents.orchestration.models import create_chat_model

            mode, _, _ = validate_workshop_request(payload)
            payload = dict(payload)
            overrides = build_request_overrides(payload)
            payload["style_reference"] = overrides.get("style_reference", "")
            config = build_runtime_config(
                provider=overrides.get("llm_provider"),
                quick_model=overrides.get("quick_think_llm"),
                workflow_mode=mode,
                output_language=overrides.get("output_language"),
                author_style=overrides.get("author_style"),
                style_reference=overrides.get("style_reference"),
                target_chapter_length=overrides.get("target_chapter_length"),
            )
            model = create_chat_model(
                provider=config["llm_provider"],
                model=config["quick_think_llm"],
                base_url=config.get("backend_url"),
                stream=False,
                thinking_enabled=bool(config.get("deepseek_thinking_enabled", False)),
                reasoning_effort=config.get("deepseek_reasoning_effort"),
            )
            agent = Agent(
                name="Style Preview",
                system_prompt=(
                    "You write compact original fiction previews. Follow the supplied constraints, "
                    "but never explain them or mention the reference author."
                ),
                model=model,
                react_config=ReActConfig(max_iters=3),
                injection_config=InjectionConfig(inject_runtime_state=False),
            )
            preview_prompt = enrich_generation_prompt(prompt, payload)
            preview_prompt += (
                "\n\nWrite one self-contained Chinese fiction preview of about 200 Chinese characters. "
                "Begin directly with prose. Do not add a title, outline, commentary, or Markdown."
            )

            async def generate_preview():
                reply = await agent.reply(UserMsg(name="user", content=preview_prompt))
                return (reply.get_text_content() or "").strip()

            preview = asyncio.run(generate_preview())
            if not preview:
                raise RuntimeError("Preview generation returned no text.")
            self._send_json({"preview": preview[:260], "mode": mode})
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "type": exc.__class__.__name__},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_edit(self):
        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            from storyagents.orchestration.editor import VALID_EDIT_ACTIONS, create_editor
            from storyagents.orchestration.models import create_chat_model

            text = str(payload.get("text", "")).strip()
            action = str(payload.get("action", "rewrite")).strip()
            context = str(payload.get("context", "")).strip()
            instruction = str(payload.get("instruction", "")).strip()

            if not text:
                self._send_json(
                    {"error": "Field 'text' is required."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            if action not in VALID_EDIT_ACTIONS:
                self._send_json(
                    {
                        "error": (
                            "Invalid action. Must be one of: "
                            + ", ".join(VALID_EDIT_ACTIONS)
                        )
                    },
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            raw_story_id = payload.get("story_id")
            if raw_story_id is not None and not isinstance(raw_story_id, str):
                self._send_json(
                    {"error": "Invalid story ID."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if isinstance(raw_story_id, str) and raw_story_id and not raw_story_id.strip():
                self._send_json(
                    {"error": "Invalid story ID."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if isinstance(raw_story_id, str) and raw_story_id.strip():
                try:
                    story_path = self._validated_story_path(raw_story_id)
                except ValueError:
                    self._send_json(
                        {"error": "Invalid story ID."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                if not story_path.exists():
                    self._send_json(
                        {"error": "Story not found."},
                        status=HTTPStatus.NOT_FOUND,
                    )
                    return
                raw_chapter_index = payload.get("chapter_index")
                if isinstance(raw_chapter_index, bool) or not isinstance(
                    raw_chapter_index, int
                ):
                    self._send_json(
                        {"error": "Field 'chapter_index' must be an integer."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                existing_story = self._read_story_file(story_path)
                existing_chapters = existing_story.get("chapters") or []
                if raw_chapter_index < 0 or raw_chapter_index >= len(existing_chapters):
                    self._send_json(
                        {"error": "Chapter index out of range."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                locked_chapters = normalize_locked_chapters(
                    existing_story.get("locked_chapters") or [],
                    len(existing_chapters),
                )
                if raw_chapter_index in locked_chapters:
                    self._send_chapter_locked(raw_chapter_index, locked_chapters)
                    return

            provider = payload.get("provider", DEFAULT_STORY_CONFIG["llm_provider"])
            model_name = payload.get(
                "quick_model",
                DEFAULT_STORY_CONFIG["quick_think_llm"],
            )
            chat_model = create_chat_model(
                provider=provider,
                model=model_name,
                base_url=DEFAULT_STORY_CONFIG.get("backend_url"),
                stream=False,
                thinking_enabled=bool(
                    DEFAULT_STORY_CONFIG.get("deepseek_thinking_enabled", False)
                ),
                reasoning_effort=DEFAULT_STORY_CONFIG.get("deepseek_reasoning_effort"),
            )
            editor = create_editor(chat_model)
            result = editor(
                text,
                action=action,
                context=context,
                instruction=instruction,
            )

            self._send_json(result)
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "type": exc.__class__.__name__},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_continue(self):
        acquired_story_id: Optional[str] = None
        sse_started = False
        try:
            try:
                payload = self._read_json_body()
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            raw_story_id = payload.get("story_id")
            if raw_story_id is None or (
                isinstance(raw_story_id, str) and not raw_story_id.strip()
            ):
                self._send_json(
                    {"error": "Field 'story_id' is required."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if not isinstance(raw_story_id, str):
                self._send_json(
                    {"error": "Invalid story ID."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            try:
                path = self._validated_story_path(raw_story_id)
            except ValueError:
                self._send_json(
                    {"error": "Invalid story ID."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            safe_id = path.stem

            if self.task_registry.try_acquire_story_write(safe_id, "continue") is not None:
                self._send_json(
                    {
                        "error": "该作品正在写入或续写中，请稍后再试。",
                        "code": "story_locked",
                    },
                    status=HTTPStatus.CONFLICT,
                )
                return
            acquired_story_id = safe_id

            if not path.exists():
                self._send_json(
                    {"error": "Story not found."},
                    status=HTTPStatus.NOT_FOUND,
                )
                return

            existing_story = self._read_story_file(path)
            payload = payload.copy()
            stored_mode = normalize_workflow_mode(
                existing_story.get("_workflow_mode")
                if _is_present(existing_story.get("_workflow_mode"))
                else DEFAULT_STORY_CONFIG["workflow_mode"]
            )
            payload["mode"] = stored_mode
            payload.pop("workflow_mode", None)

            stored_length = (
                existing_story.get("_target_chapter_length")
                if _is_present(existing_story.get("_target_chapter_length"))
                else existing_story.get("target_chapter_length")
            )
            if not _is_present(payload.get("chapter_length")) and not _is_present(
                payload.get("target_chapter_length")
            ):
                payload["chapter_length"] = stored_length
                payload.pop("target_chapter_length", None)

            if not _is_present(payload.get("author_style")):
                payload["author_style"] = existing_story.get("_author_style", "")

            inherited_style_reference = (
                existing_story.get("_style_reference")
                or existing_story.get("style_reference")
                or ""
            )

            # Build continuation prompt
            existing_chapters = list(existing_story.get("chapters", []))
            existing_summaries = ensure_chapter_summaries(
                existing_chapters,
                existing_story.get("chapter_summaries", []),
            )

            used_continuations = max(
                0,
                int(existing_story.get("_continuation_count", 0) or 0),
            )
            try:
                continuation_mode, continue_chapters = validate_continuation_request(
                    payload,
                    used_continuations=used_continuations,
                )
                payload["mode"] = continuation_mode
                overrides = build_request_overrides(payload)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if not overrides.get("style_reference") and inherited_style_reference:
                overrides["style_reference"] = inherited_style_reference
            payload["style_reference"] = overrides.get("style_reference", "")
            overrides["continuation_context"] = {
                "chapters": existing_chapters,
                "chapter_summaries": existing_summaries,
                "continuity_notes": existing_story.get("continuity_notes", ""),
                "story_bible": existing_story.get("story_bible", ""),
                "character_sheets": existing_story.get("character_sheets", ""),
                "story_title": existing_story.get("story_title", ""),
                "style_reference": overrides.get("style_reference", ""),
            }

            # Create a prompt that includes context from existing story
            context_prompt = build_continuation_context_prompt(
                existing_story,
                continue_chapters,
            )

            graph = self.graph_factory(overrides)
            generation_prompt = enrich_generation_prompt(context_prompt, payload)

            # Send SSE headers
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            sse_started = True

            # Stream events
            last_state: dict[str, Any] = {}
            saw_story_complete = False
            for event in graph.generate_story_stream(
                generation_prompt,
                target_chapters=continue_chapters,
            ):
                event_type = event.get("event")
                raw_data = event.get("data") or {}
                outbound_event = event
                if event_type == "node_complete":
                    merged_event_data = dict(raw_data)
                    merged_event_data["story_id"] = safe_id
                    new_event_chapters = [
                        normalize_chapter_text(chapter)
                        for chapter in (raw_data.get("chapters") or [])
                    ]
                    new_event_summaries = ensure_chapter_summaries(
                        new_event_chapters,
                        raw_data.get("chapter_summaries") or [],
                    )
                    merged_event_data["chapters"] = existing_chapters + new_event_chapters
                    merged_event_data["chapter_summaries"] = (
                        existing_summaries + new_event_summaries
                    )
                    if merged_event_data.get("final_manuscript"):
                        merged_event_data["final_manuscript"] = render_manuscript(
                            merged_event_data["chapters"]
                        )
                    outbound_event = {"event": "node_complete", "data": merged_event_data}
                if not self._write_sse_event(outbound_event):
                    break
                if event_type == "node_complete":
                    last_state.update(raw_data)
                elif event_type == "story_complete":
                    saw_story_complete = True
                    for key, value in raw_data.items():
                        if value not in (None, "", []) or key not in last_state:
                            last_state[key] = value

            final_manuscript = str(last_state.get("final_manuscript") or "").strip()
            if (
                saw_story_complete
                and len(last_state.get("chapters") or []) == continue_chapters
                and last_state.get("showrunner_status") == "Complete"
                and final_manuscript
            ):
                generated_story = build_story_response_payload(
                    last_state,
                    final_manuscript,
                    overrides=overrides,
                )
                merged_story = merge_story_payloads(existing_story, generated_story)
                updated_story = self._apply_story_metadata(
                    existing_story,
                    merged_story,
                    payload=payload,
                )
                updated_story["_continuation_count"] = used_continuations + 1
                self._write_story_file(
                    path,
                    updated_story,
                )
                saved_event = {
                    "event": "story_saved",
                    "data": {
                        "story_id": safe_id,
                        "workflow_mode": generated_story["workflow_mode"],
                        "chapters": len(merged_story["chapters"]),
                        "_updated_at": updated_story.get("_updated_at", ""),
                    },
                }
                self._write_sse_event(saved_event)

        except Exception as exc:
            if sse_started:
                self._write_sse_event(
                    {"event": "error", "error": str(exc), "type": exc.__class__.__name__},
                )
            else:
                self._send_json(
                    {"error": str(exc), "type": exc.__class__.__name__},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
        finally:
            if acquired_story_id is not None:
                self.task_registry.release_story_write(acquired_story_id)

    def _list_stories(self):
        stories = []
        if self.results_dir.exists():
            for f in sorted(self.results_dir.glob("*.json"), reverse=True):
                try:
                    data = json.loads(f.read_text(encoding="utf-8-sig"))
                    if not isinstance(data, dict):
                        continue
                    raw_chapters = data.get("chapters")
                    chapter_count = (
                        sum(1 for item in raw_chapters if isinstance(item, str))
                        if isinstance(raw_chapters, list)
                        else 0
                    )
                    raw_locked = data.get("locked_chapters")
                    locked_count = (
                        len(normalize_locked_chapters(raw_locked, chapter_count))
                        if isinstance(raw_locked, list)
                        else 0
                    )
                    stories.append({
                        "id": f.stem,
                        "title": data.get("story_title", ""),
                        "prompt": data.get("_prompt", ""),
                        "genre": data.get("_genre", ""),
                        "mode": data.get("_workflow_mode", DEFAULT_STORY_CONFIG["workflow_mode"]),
                        "author_style": get_author_style_label(data.get("_author_style", "")),
                        "chapters": chapter_count,
                        "locked_count": locked_count,
                        "created_at": data.get("_created_at", ""),
                        "updated_at": data.get("_updated_at", ""),
                    })
                except Exception:
                    continue
        self._send_json(stories)

    def _serve_story(self, story_id):
        try:
            path = self._validated_story_path(story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Story not found")
            return
        data = self._read_story_file(path)
        self._send_json(data)

    def _delete_story(self, story_id):
        try:
            path = self._validated_story_path(story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        safe_id = path.stem
        if self.task_registry.try_acquire_story_write(safe_id, "delete") is not None:
            self._send_json(
                {
                    "error": "该作品正在写入或续写中，请稍后再试。",
                    "code": "story_locked",
                },
                status=HTTPStatus.CONFLICT,
            )
            return
        try:
            if not path.exists():
                self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
                return
            path.unlink()
            self._send_json({"deleted": path.stem})
        finally:
            self.task_registry.release_story_write(safe_id)

    def _parse_chapter_index(self, raw_index: str) -> int:
        if (
            not isinstance(raw_index, str)
            or not re.fullmatch(r"[0-9]+", raw_index)
            or (len(raw_index) > 1 and raw_index.startswith("0"))
        ):
            raise ValueError("Invalid chapter index.")
        return int(raw_index)

    def _send_chapter_locked(self, chapter_index: int, locked_chapters: list[int]):
        self._send_json(
            {
                "error": f"第 {chapter_index + 1} 章已锁定，请先解锁后再修改。",
                "code": "chapter_locked",
                "chapter_index": chapter_index,
                "locked_chapters": locked_chapters,
            },
            status=HTTPStatus.CONFLICT,
        )

    def _check_version_conflict(
        self,
        payload: dict[str, Any],
        existing_story: dict[str, Any],
        existing_chapters: list[str],
    ) -> Optional[tuple[HTTPStatus, dict[str, Any]]]:
        existing_updated_at = str(existing_story.get("_updated_at", "") or "")
        expected_updated_at = payload.get("expected_updated_at")
        expected_chapter_count = payload.get("expected_chapter_count")

        version_conflict = False
        if (
            expected_updated_at is not None
            and str(expected_updated_at) != existing_updated_at
        ):
            version_conflict = True
        if expected_chapter_count is not None:
            if isinstance(expected_chapter_count, bool) or not isinstance(
                expected_chapter_count, int
            ):
                return (
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Field 'expected_chapter_count' must be an integer."},
                )
            if len(existing_chapters) != expected_chapter_count:
                version_conflict = True

        if version_conflict:
            return (
                HTTPStatus.CONFLICT,
                {
                    "error": "存档已被其他操作（如续写）更新，请先刷新最新存档再合并修改。",
                    "code": "version_conflict",
                    "current_updated_at": existing_updated_at,
                    "current_chapter_count": len(existing_chapters),
                },
            )
        return None

    def _handle_chapter_lock(self, raw_story_id: str, raw_index: str):
        try:
            path = self._validated_story_path(raw_story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            chapter_index = self._parse_chapter_index(raw_index)
        except ValueError:
            self._send_json({"error": "Invalid chapter index."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        locked_flag = payload.get("locked")
        if "locked" not in payload or not isinstance(locked_flag, bool):
            self._send_json(
                {"error": "Field 'locked' must be a boolean."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        safe_id = path.stem
        if self.task_registry.try_acquire_story_write(safe_id, "lock") is not None:
            self._send_json(
                {
                    "error": "该作品正在续写或保存中，请等待当前操作完成后再修改锁定状态。",
                    "code": "story_locked",
                },
                status=HTTPStatus.CONFLICT,
            )
            return
        try:
            if not path.exists():
                self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
                return
            existing_story = self._read_story_file(path)
            existing_chapters = list(existing_story.get("chapters") or [])
            if chapter_index < 0 or chapter_index >= len(existing_chapters):
                self._send_json(
                    {"error": "Chapter index out of range."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            conflict = self._check_version_conflict(
                payload, existing_story, existing_chapters
            )
            if conflict is not None:
                status, body = conflict
                self._send_json(body, status=status)
                return
            locked_set = set(
                normalize_locked_chapters(
                    existing_story.get("locked_chapters") or [],
                    len(existing_chapters),
                )
            )
            if locked_flag:
                locked_set.add(chapter_index)
            else:
                locked_set.discard(chapter_index)
            next_locked = sorted(locked_set)
            updated_story = existing_story.copy()
            updated_story["locked_chapters"] = next_locked
            updated_story = self._apply_story_metadata(existing_story, updated_story)
            self._write_story_file(path, updated_story)
            self._send_json(
                {
                    "id": safe_id,
                    "chapter_index": chapter_index,
                    "locked": locked_flag,
                    "locked_chapters": next_locked,
                    "_updated_at": updated_story.get("_updated_at", ""),
                    "chapter_count": len(existing_chapters),
                }
            )
        finally:
            self.task_registry.release_story_write(safe_id)

    def _handle_chapter_rewrite(self, raw_story_id: str, raw_index: str):
        try:
            path = self._validated_story_path(raw_story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            chapter_index = self._parse_chapter_index(raw_index)
        except ValueError:
            self._send_json({"error": "Invalid chapter index."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        raw_instruction = payload.get("instruction")
        if not isinstance(raw_instruction, str) or not raw_instruction.strip():
            self._send_json(
                {"error": "Field 'instruction' is required."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        instruction = raw_instruction.strip()

        if not path.exists():
            self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
            return
        existing_story = self._read_story_file(path)
        chapters = list(existing_story.get("chapters") or [])
        if chapter_index < 0 or chapter_index >= len(chapters):
            self._send_json(
                {"error": "Chapter index out of range."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        locked_chapters = normalize_locked_chapters(
            existing_story.get("locked_chapters") or [],
            len(chapters),
        )
        if chapter_index in locked_chapters:
            self._send_chapter_locked(chapter_index, locked_chapters)
            return
        conflict = self._check_version_conflict(payload, existing_story, chapters)
        if conflict is not None:
            status, body = conflict
            self._send_json(body, status=status)
            return

        chapter_summaries = ensure_chapter_summaries(
            chapters,
            existing_story.get("chapter_summaries") or [],
        )
        chapter_beats = normalize_chapter_beats(
            existing_story.get("chapter_beats") or [],
            preserve_empty=True,
        )
        try:
            from storyagents.orchestration.editor import create_chapter_rewriter
            from storyagents.orchestration.models import create_chat_model

            chat_model = create_chat_model(
                provider=DEFAULT_STORY_CONFIG["llm_provider"],
                model=DEFAULT_STORY_CONFIG["quick_think_llm"],
                base_url=DEFAULT_STORY_CONFIG.get("backend_url"),
                stream=False,
                thinking_enabled=bool(
                    DEFAULT_STORY_CONFIG.get("deepseek_thinking_enabled", False)
                ),
                reasoning_effort=DEFAULT_STORY_CONFIG.get("deepseek_reasoning_effort"),
            )
            rewriter = create_chapter_rewriter(chat_model)
            result = rewriter(
                chapter_index=chapter_index + 1,
                total_chapters=len(chapters),
                original_chapter=chapters[chapter_index],
                instruction=instruction,
                story_brief=str(existing_story.get("story_brief") or ""),
                story_bible=str(existing_story.get("story_bible") or ""),
                character_sheets=str(existing_story.get("character_sheets") or ""),
                plot_outline=str(existing_story.get("plot_outline") or ""),
                current_beat=(
                    chapter_beats[chapter_index]
                    if chapter_index < len(chapter_beats)
                    else ""
                ),
                prior_summaries=chapter_summaries[:chapter_index],
                previous_chapter_ending=(
                    normalize_chapter_text(chapters[chapter_index - 1])[-500:]
                    if chapter_index > 0
                    else ""
                ),
                style_reference=str(
                    existing_story.get("_style_reference")
                    or existing_story.get("style_reference")
                    or ""
                ),
                continuity_notes=str(existing_story.get("continuity_notes") or ""),
                target_chapter_length=normalize_target_chapter_length(
                    existing_story.get("_target_chapter_length")
                    or existing_story.get("target_chapter_length")
                    or DEFAULT_STORY_CONFIG["target_chapter_length"]
                ),
                output_language=str(
                    DEFAULT_STORY_CONFIG.get("output_language") or "Chinese"
                ),
                author_style=get_author_style_guidance(
                    existing_story.get("_author_style") or ""
                ),
            )
            rewritten_text = normalize_chapter_text(
                (result or {}).get("rewritten_text") if isinstance(result, dict) else ""
            )
            if not rewritten_text:
                raise RuntimeError("Chapter rewriter returned empty text.")
            changes_summary = str((result or {}).get("changes_summary") or "").strip()
            chapter_summary = (
                str((result or {}).get("chapter_summary") or "").strip()
                or summarize_chapter_fallback(rewritten_text)
            )
        except Exception as exc:
            self._send_json(
                {"error": str(exc), "type": exc.__class__.__name__},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            return

        self._send_json(
            {
                "id": path.stem,
                "chapter_index": chapter_index,
                "original_text": chapters[chapter_index],
                "rewritten_text": rewritten_text,
                "changes_summary": changes_summary,
                "chapter_summary": chapter_summary,
                "base_updated_at": str(existing_story.get("_updated_at", "") or ""),
                "base_chapter_count": len(chapters),
                "affects_later_chapters": chapter_index < len(chapters) - 1,
                "later_chapter_count": max(0, len(chapters) - 1 - chapter_index),
            }
        )

    def _handle_chapter_rewrite_accept(self, raw_story_id: str, raw_index: str):
        try:
            path = self._validated_story_path(raw_story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            chapter_index = self._parse_chapter_index(raw_index)
        except ValueError:
            self._send_json({"error": "Invalid chapter index."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        raw_rewritten = payload.get("rewritten_text")
        if not isinstance(raw_rewritten, str):
            self._send_json(
                {"error": "Field 'rewritten_text' is required."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        normalized_rewritten = normalize_chapter_text(raw_rewritten)
        if not normalized_rewritten:
            self._send_json(
                {"error": "Field 'rewritten_text' is required."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        raw_summary = payload.get("chapter_summary")
        if raw_summary is not None and not isinstance(raw_summary, str):
            self._send_json(
                {"error": "Field 'chapter_summary' must be a string."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        safe_id = path.stem
        if self.task_registry.try_acquire_story_write(safe_id, "rewrite_accept") is not None:
            self._send_json(
                {
                    "error": "该作品正在续写或保存中，请等待当前操作完成后再应用重写。",
                    "code": "story_locked",
                },
                status=HTTPStatus.CONFLICT,
            )
            return
        try:
            if not path.exists():
                self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
                return
            existing_story = self._read_story_file(path)
            existing_chapters = list(existing_story.get("chapters") or [])
            if chapter_index < 0 or chapter_index >= len(existing_chapters):
                self._send_json(
                    {"error": "Chapter index out of range."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            locked_chapters = normalize_locked_chapters(
                existing_story.get("locked_chapters") or [],
                len(existing_chapters),
            )
            if chapter_index in locked_chapters:
                self._send_chapter_locked(chapter_index, locked_chapters)
                return
            conflict = self._check_version_conflict(
                payload, existing_story, existing_chapters
            )
            if conflict is not None:
                status, body = conflict
                self._send_json(body, status=status)
                return

            existing_summaries = ensure_chapter_summaries(
                existing_chapters,
                existing_story.get("chapter_summaries") or [],
            )
            existing_updated_at = str(existing_story.get("_updated_at", "") or "")
            previous_versions = normalize_chapter_previous_versions(
                existing_story.get("chapter_previous_versions") or {},
                len(existing_chapters),
            )
            previous_versions[str(chapter_index)] = {
                "text": existing_chapters[chapter_index],
                "summary": existing_summaries[chapter_index],
                "saved_at": existing_updated_at,
                "source": "rewrite",
            }
            next_chapters = list(existing_chapters)
            next_chapters[chapter_index] = normalized_rewritten
            next_summaries = list(existing_summaries)
            summary_text = raw_summary.strip() if isinstance(raw_summary, str) else ""
            next_summaries[chapter_index] = summary_text or summarize_chapter_fallback(
                normalized_rewritten
            )
            updated_story = existing_story.copy()
            updated_story["chapters"] = next_chapters
            updated_story["chapter_summaries"] = next_summaries
            updated_story["chapter_previous_versions"] = previous_versions
            updated_story["final_manuscript"] = render_manuscript(next_chapters)
            updated_story["current_chapter_draft"] = next_chapters[-1]
            updated_story = self._apply_story_metadata(existing_story, updated_story)
            self._write_story_file(path, updated_story)

            response = updated_story.copy()
            response["id"] = safe_id
            response["story_id"] = safe_id
            response["rewritten_chapter_index"] = chapter_index
            response["affects_later_chapters"] = chapter_index < len(next_chapters) - 1
            self._send_json(response)
        finally:
            self.task_registry.release_story_write(safe_id)

    def _handle_chapter_rollback(self, raw_story_id: str, raw_index: str):
        try:
            path = self._validated_story_path(raw_story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            chapter_index = self._parse_chapter_index(raw_index)
        except ValueError:
            self._send_json({"error": "Invalid chapter index."}, status=HTTPStatus.BAD_REQUEST)
            return
        try:
            payload = self._read_json_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        safe_id = path.stem
        if self.task_registry.try_acquire_story_write(safe_id, "rollback") is not None:
            self._send_json(
                {
                    "error": "该作品正在续写或保存中，请等待当前操作完成后再恢复版本。",
                    "code": "story_locked",
                },
                status=HTTPStatus.CONFLICT,
            )
            return
        try:
            if not path.exists():
                self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
                return
            existing_story = self._read_story_file(path)
            existing_chapters = list(existing_story.get("chapters") or [])
            if chapter_index < 0 or chapter_index >= len(existing_chapters):
                self._send_json(
                    {"error": "Chapter index out of range."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            locked_chapters = normalize_locked_chapters(
                existing_story.get("locked_chapters") or [],
                len(existing_chapters),
            )
            if chapter_index in locked_chapters:
                self._send_chapter_locked(chapter_index, locked_chapters)
                return
            conflict = self._check_version_conflict(
                payload, existing_story, existing_chapters
            )
            if conflict is not None:
                status, body = conflict
                self._send_json(body, status=status)
                return

            previous_versions = normalize_chapter_previous_versions(
                existing_story.get("chapter_previous_versions") or {},
                len(existing_chapters),
            )
            prev = previous_versions.get(str(chapter_index))
            prev_text = (
                normalize_chapter_text(prev.get("text"))
                if isinstance(prev, dict)
                else ""
            )
            if not prev_text:
                self._send_json(
                    {
                        "error": "该章节暂无可恢复的上一版本。",
                        "code": "no_previous_version",
                    },
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            existing_summaries = ensure_chapter_summaries(
                existing_chapters,
                existing_story.get("chapter_summaries") or [],
            )
            next_chapters = list(existing_chapters)
            next_chapters[chapter_index] = prev_text
            next_summaries = list(existing_summaries)
            prev_summary = str(prev.get("summary") or "").strip()
            next_summaries[chapter_index] = prev_summary or summarize_chapter_fallback(
                prev_text
            )
            previous_versions.pop(str(chapter_index), None)

            updated_story = existing_story.copy()
            updated_story["chapters"] = next_chapters
            updated_story["chapter_summaries"] = next_summaries
            updated_story["chapter_previous_versions"] = previous_versions
            updated_story["final_manuscript"] = render_manuscript(next_chapters)
            updated_story["current_chapter_draft"] = next_chapters[-1]
            updated_story = self._apply_story_metadata(existing_story, updated_story)
            self._write_story_file(path, updated_story)

            response = updated_story.copy()
            response["id"] = safe_id
            response["story_id"] = safe_id
            response["rolled_back_chapter_index"] = chapter_index
            self._send_json(response)
        finally:
            self.task_registry.release_story_write(safe_id)

    def _update_story(self, story_id):
        try:
            path = self._validated_story_path(story_id)
        except ValueError:
            self._send_json({"error": "Invalid story ID."}, status=HTTPStatus.BAD_REQUEST)
            return
        safe_id = path.stem
        try:
            payload = self._read_json_body()
        except (ValueError, UnicodeDecodeError) as exc:
            message = str(exc)
            self._send_json(
                {
                    "error": (
                        message
                        if message.startswith("Invalid JSON body:")
                        else f"Invalid JSON body: {message}"
                    )
                },
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        if not isinstance(payload, dict):
            self._send_json(
                {"error": "Request body must be a JSON object."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        if "locked_chapters" in payload or "chapter_previous_versions" in payload:
            self._send_json(
                {
                    "error": "请使用专用接口修改章节锁定状态或历史版本。",
                    "code": "protected_field",
                },
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        if self.task_registry.try_acquire_story_write(safe_id, "patch") is not None:
            self._send_json(
                {
                    "error": "该作品正在续写或保存中，请等待当前操作完成后再保存修改。",
                    "code": "story_locked",
                },
                status=HTTPStatus.CONFLICT,
            )
            return

        try:
            if not path.exists():
                self._send_json({"error": "Story not found"}, status=HTTPStatus.NOT_FOUND)
                return

            existing_story = self._read_story_file(path)
            existing_chapters = [
                normalize_chapter_text(c)
                for c in (existing_story.get("chapters") or [])
            ]
            existing_updated_at = str(existing_story.get("_updated_at", "") or "")
            conflict = self._check_version_conflict(
                payload, existing_story, existing_chapters
            )
            if conflict is not None:
                status, body = conflict
                self._send_json(body, status=status)
                return

            existing_locked = normalize_locked_chapters(
                existing_story.get("locked_chapters") or [],
                len(existing_chapters),
            )
            existing_summaries = ensure_chapter_summaries(
                existing_chapters,
                existing_story.get("chapter_summaries") or [],
            )

            allowed_fields = {
                "story_title",
                "story_brief",
                "story_bible",
                "character_sheets",
                "plot_outline",
                "current_chapter_draft",
                "chapters",
                "chapter_summaries",
                "continuity_notes",
                "showrunner_status",
                "final_manuscript",
                "target_chapter_length",
            }
            updates = {key: payload[key] for key in allowed_fields if key in payload}
            if not updates:
                self._send_json(
                    {"error": "No updatable fields provided."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

            for protected_key in (
                "story_brief",
                "story_bible",
                "character_sheets",
                "plot_outline",
                "continuity_notes",
            ):
                if protected_key not in updates:
                    continue
                val = updates[protected_key]
                if val is not None and not isinstance(val, str):
                    self._send_json(
                        {"error": f"Field '{protected_key}' must be a string or null."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                if (
                    not (val or "").strip()
                    and str(existing_story.get(protected_key) or "").strip()
                ):
                    updates.pop(protected_key)

            if "chapter_summaries" in updates:
                raw_summaries = updates["chapter_summaries"]
                if not isinstance(raw_summaries, list) or not all(
                    isinstance(item, str) for item in raw_summaries
                ):
                    self._send_json(
                        {"error": "Field 'chapter_summaries' must be a list of strings."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                for locked_idx in existing_locked:
                    if locked_idx >= len(raw_summaries):
                        if "chapters" not in updates:
                            self._send_chapter_locked(locked_idx, existing_locked)
                            return
                    elif (
                        raw_summaries[locked_idx].strip()
                        != existing_summaries[locked_idx].strip()
                    ):
                        self._send_chapter_locked(locked_idx, existing_locked)
                        return

            if "chapters" not in updates and existing_locked:
                if "final_manuscript" in updates:
                    raw_manuscript = updates["final_manuscript"]
                    if raw_manuscript is not None and not isinstance(
                        raw_manuscript, str
                    ):
                        self._send_json(
                            {"error": "Field 'final_manuscript' must be a string or null."},
                            status=HTTPStatus.BAD_REQUEST,
                        )
                        return
                    normalized_incoming = (
                        str(raw_manuscript or "").replace("\r\n", "\n").strip()
                    )
                    if normalized_incoming != render_manuscript(existing_chapters):
                        self._send_chapter_locked(existing_locked[0], existing_locked)
                        return
                if "current_chapter_draft" in updates:
                    raw_draft = updates["current_chapter_draft"]
                    if raw_draft is not None and not isinstance(raw_draft, str):
                        self._send_json(
                            {
                                "error": "Field 'current_chapter_draft' must be a string or null."
                            },
                            status=HTTPStatus.BAD_REQUEST,
                        )
                        return
                    last_idx = len(existing_chapters) - 1
                    if (
                        last_idx >= 0
                        and last_idx in existing_locked
                        and normalize_chapter_text(raw_draft) != existing_chapters[-1]
                    ):
                        self._send_chapter_locked(last_idx, existing_locked)
                        return

            if "chapters" in updates:
                raw_chapters = updates["chapters"]
                if not isinstance(raw_chapters, list) or not all(
                    isinstance(item, str) for item in raw_chapters
                ):
                    self._send_json(
                        {"error": "Field 'chapters' must be a list of strings."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return

                normalized_chapters = [normalize_chapter_text(c) for c in raw_chapters]
                if not normalized_chapters or any(not c for c in normalized_chapters):
                    self._send_json(
                        {"error": "章节正文不能为空，无法通过局部编辑清空整章。"},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                for locked_idx in existing_locked:
                    if (
                        locked_idx >= len(normalized_chapters)
                        or normalized_chapters[locked_idx] != existing_chapters[locked_idx]
                    ):
                        self._send_chapter_locked(locked_idx, existing_locked)
                        return
                next_previous_versions = normalize_chapter_previous_versions(
                    existing_story.get("chapter_previous_versions") or {},
                    len(normalized_chapters),
                )
                next_summaries: list[str] = []
                for idx, chapter in enumerate(normalized_chapters):
                    if idx < len(existing_chapters) and chapter != existing_chapters[idx]:
                        next_previous_versions[str(idx)] = {
                            "text": existing_chapters[idx],
                            "summary": existing_summaries[idx],
                            "saved_at": existing_updated_at,
                            "source": "edit",
                        }
                    if (
                        idx < len(existing_chapters)
                        and chapter == existing_chapters[idx]
                        and existing_summaries[idx]
                    ):
                        next_summaries.append(existing_summaries[idx])
                    else:
                        next_summaries.append(summarize_chapter_fallback(chapter))

                updates["chapters"] = normalized_chapters
                updates["chapter_summaries"] = next_summaries
                updates["chapter_previous_versions"] = next_previous_versions
                updates["final_manuscript"] = render_manuscript(normalized_chapters)
                updates["current_chapter_draft"] = (
                    normalized_chapters[-1] if normalized_chapters else ""
                )

            updated_story = existing_story.copy()
            updated_story.update(updates)
            if "chapters" not in updates and "chapter_summaries" in updates:
                updated_story["chapter_summaries"] = ensure_chapter_summaries(
                    updated_story.get("chapters") or [],
                    updated_story.get("chapter_summaries") or [],
                )
            updated_story = self._apply_story_metadata(existing_story, updated_story)
            self._write_story_file(path, updated_story)

            response = updated_story.copy()
            response["story_id"] = path.stem
            self._send_json(response)
        finally:
            self.task_registry.release_story_write(safe_id)

    def _save_story(self, payload, story_data):
        os.makedirs(self.results_dir, exist_ok=True)
        title = story_data.get("story_title", "未命名")
        safe_title = _sanitize_story_title(title)
        ts = int(time.time())
        base_id = f"{ts}_{safe_title}" if safe_title else str(ts)
        story_data = self._apply_story_metadata(
            {},
            story_data,
            payload=payload,
            timestamp=ts,
        )

        story_id: Optional[str] = None
        target_path: Optional[Path] = None
        candidates = [base_id] + [f"{base_id}_{idx}" for idx in range(1, 101)]
        for candidate_id in candidates:
            candidate_path = self.results_dir / f"{candidate_id}.json"
            try:
                with open(candidate_path, "x", encoding="utf-8"):
                    pass
                story_id = candidate_id
                target_path = candidate_path
                break
            except FileExistsError:
                continue

        if target_path is None or story_id is None:
            while True:
                candidate_id = f"{base_id}_{uuid.uuid4().hex[:8]}"
                candidate_path = self.results_dir / f"{candidate_id}.json"
                try:
                    with open(candidate_path, "x", encoding="utf-8"):
                        pass
                    story_id = candidate_id
                    target_path = candidate_path
                    break
                except FileExistsError:
                    continue

        try:
            self._write_story_file(target_path, story_data)
        except Exception:
            try:
                target_path.unlink()
            except OSError:
                pass
            raise
        return story_id

    def _safe_story_id(self, story_id: str) -> str:
        return re.sub(r'[\\/]', '', unquote(str(story_id or ""))).strip()

    def _story_path(self, story_id: str) -> Path:
        return self.results_dir / f"{self._safe_story_id(story_id)}.json"

    def _validated_story_path(self, story_id: str) -> Path:
        safe_id = validate_story_id(unquote(story_id))
        results_root = self.results_dir.resolve()
        candidate = (results_root / f"{safe_id}.json").resolve()
        if candidate.parent != results_root:
            raise ValueError("Invalid story ID.")
        return candidate

    def _read_story_file(self, path: Path) -> dict[str, Any]:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        chapters = [normalize_chapter_text(c) for c in (data.get("chapters") or [])]
        data["chapters"] = chapters
        data["chapter_summaries"] = ensure_chapter_summaries(
            chapters,
            data.get("chapter_summaries") or [],
        )
        data["chapter_beats"] = normalize_chapter_beats(
            data.get("chapter_beats") or [],
            preserve_empty=True,
        )
        data["locked_chapters"] = normalize_locked_chapters(
            data.get("locked_chapters") or [],
            len(chapters),
        )
        data["chapter_previous_versions"] = normalize_chapter_previous_versions(
            data.get("chapter_previous_versions") or {},
            len(chapters),
        )
        style_reference = normalize_style_reference(
            data.get("_style_reference") or data.get("style_reference")
        )
        data["_style_reference"] = style_reference
        data["style_reference"] = style_reference
        if any(chapters):
            data["final_manuscript"] = render_manuscript(chapters)
        return data

    def _write_story_file(self, path: Path, payload: dict[str, Any]):
        payload["_updated_at"] = self.task_registry.next_updated_at(
            previous=payload.get("_updated_at")
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(payload, ensure_ascii=False, indent=2)
        tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp_path.write_text(content, encoding="utf-8")
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _apply_story_metadata(
        self,
        existing_story: dict[str, Any],
        story_data: dict[str, Any],
        *,
        payload: Optional[dict[str, Any]] = None,
        timestamp: Optional[int] = None,
    ) -> dict[str, Any]:
        ts = timestamp or int(time.time())
        result = story_data.copy()
        result["_prompt"] = (
            payload.get("prompt", existing_story.get("_prompt", ""))
            if payload is not None
            else existing_story.get("_prompt", "")
        )
        result["_genre"] = (
            payload.get("genre", existing_story.get("_genre", ""))
            if payload is not None
            else existing_story.get("_genre", "")
        )
        result["_author_style"] = normalize_author_style(
            (
                payload.get("author_style", existing_story.get("_author_style", ""))
                if payload is not None
                else existing_story.get("_author_style", "")
            )
        )
        existing_style_reference = (
            existing_story.get("_style_reference")
            or existing_story.get("style_reference")
            or story_data.get("style_reference")
            or ""
        )
        if payload is not None and payload.get("style_reference") not in (None, ""):
            style_reference = payload.get("style_reference")
        else:
            style_reference = existing_style_reference
        result["_style_reference"] = style_reference or ""
        result["style_reference"] = style_reference or ""
        result["_continuation_count"] = max(
            0,
            int(existing_story.get("_continuation_count", 0) or 0),
        )
        if payload is not None and (
            _is_present(payload.get("mode")) or _is_present(payload.get("workflow_mode"))
        ):
            workflow_mode = _resolve_mode(payload)
        else:
            mode_candidates = (
                existing_story.get("_workflow_mode"),
                story_data.get("workflow_mode"),
                DEFAULT_STORY_CONFIG["workflow_mode"],
            )
            mode_source = next(
                (item for item in mode_candidates if _is_present(item)),
                DEFAULT_STORY_CONFIG["workflow_mode"],
            )
            workflow_mode = normalize_workflow_mode(mode_source)
        result["_workflow_mode"] = workflow_mode
        if payload is not None:
            length_candidates = (
                payload.get("chapter_length"),
                payload.get("target_chapter_length"),
                existing_story.get("_target_chapter_length"),
                existing_story.get("target_chapter_length"),
            )
        else:
            length_candidates = (
                story_data.get("target_chapter_length"),
                existing_story.get("_target_chapter_length"),
                existing_story.get("target_chapter_length"),
            )
        chapter_length_source = next(
            (item for item in length_candidates if _is_present(item)),
            None,
        )
        normalized_chapter_length = normalize_target_chapter_length(
            chapter_length_source
        )
        result["target_chapter_length"] = normalized_chapter_length
        result["_target_chapter_length"] = normalized_chapter_length
        result["_created_at"] = existing_story.get(
            "_created_at",
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)),
        )
        result["_updated_at"] = existing_story.get(
            "_updated_at",
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)),
        )
        chapter_count = len(result.get("chapters") or [])
        if "chapter_beats" in result:
            result["chapter_beats"] = normalize_chapter_beats(
                result.get("chapter_beats") or [],
                preserve_empty=True,
            )
        elif "chapter_beats" in existing_story:
            result["chapter_beats"] = normalize_chapter_beats(
                existing_story.get("chapter_beats") or [],
                preserve_empty=True,
            )
        else:
            result["chapter_beats"] = []
        result["locked_chapters"] = normalize_locked_chapters(
            result.get("locked_chapters")
            if "locked_chapters" in result
            else existing_story.get("locked_chapters") or [],
            chapter_count,
        )
        result["chapter_previous_versions"] = normalize_chapter_previous_versions(
            result.get("chapter_previous_versions")
            if "chapter_previous_versions" in result
            else existing_story.get("chapter_previous_versions") or {},
            chapter_count,
        )
        return result

    def log_message(self, format: str, *args):
        return

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            content_length = int(raw_length)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if content_length < 0:
            raise ValueError("Invalid Content-Length header.")
        raw = self.rfile.read(content_length) if content_length > 0 else b"{}"
        if not raw:
            return {}
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Request body must be valid UTF-8.") from exc
        try:
            parsed = json.loads(decoded)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Request body must be a JSON object.")
        return parsed

    def _send_common_headers(self, *, content_type: str):
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_common_headers(content_type="application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _write_sse_event(self, payload: dict[str, Any]) -> bool:
        try:
            event_data = json.dumps(payload, ensure_ascii=False)
            self.wfile.write(f"data: {event_data}\n\n".encode("utf-8"))
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return False

    def _serve_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File Not Found")
            return
        content = path.read_bytes()
        mime_type, _ = mimetypes.guess_type(str(path))
        self.send_response(HTTPStatus.OK)
        self._send_common_headers(content_type=f"{mime_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    graph_factory: Optional[Callable[[dict[str, Any]], StoryAgentsGraph]] = None,
    h5_dir: Optional[Path] = None,
) -> ThreadingHTTPServer:
    if graph_factory is None:
        graph_factory = lambda overrides: StoryAgentsGraph(
            config=build_runtime_config(
                provider=overrides.get("llm_provider"),
                deep_model=overrides.get("deep_think_llm"),
                quick_model=overrides.get("quick_think_llm"),
                workflow_mode=overrides.get("workflow_mode"),
                output_language=overrides.get("output_language"),
                chapter_count=overrides.get("target_chapters"),
                target_chapter_length=overrides.get("target_chapter_length"),
                author_style=overrides.get("author_style"),
                style_reference=overrides.get("style_reference"),
                continuation_context=overrides.get("continuation_context"),
                results_dir=overrides.get("results_dir"),
                deepseek_reasoning_effort=overrides.get("deepseek_reasoning_effort"),
                deepseek_thinking_enabled=overrides.get("deepseek_thinking_enabled"),
            )
        )
    task_registry = StoryTaskRegistry()
    handler = partial(
        StoryAgentsRequestHandler,
        graph_factory=graph_factory,
        h5_dir=(h5_dir or H5_DIR),
        results_dir=Path(DEFAULT_STORY_CONFIG["results_dir"]),
        task_registry=task_registry,
    )
    server = ThreadingHTTPServer((host, port), handler)
    server.task_registry = task_registry
    return server


def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    graph_factory: Optional[Callable[[dict[str, Any]], StoryAgentsGraph]] = None,
):
    server = create_server(host, port, graph_factory=graph_factory)
    print(f"StoryAgents server running at http://{host}:{port}")
    print(f"H5 UI: http://{host}:{port}/h5/")
    print(f"Draft API: http://{host}:{port}/api/storyagents/draft")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    serve()


if __name__ == "__main__":
    main()
