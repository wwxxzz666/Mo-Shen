"""Canonical manuscript formatting and completion checks."""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional


_CHAPTER_HEADING = re.compile(
    r"^\s{0,3}#{0,3}\s*(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)\b.*$",
    re.IGNORECASE,
)
_CHAPTER_BEATS_SECTION = re.compile(
    r"^\s{0,3}##\s+chapter\s+beats\s*:?\s*$",
    re.IGNORECASE,
)
_MAJOR_HEADING = re.compile(r"^\s{0,3}#{1,2}\s+\S")
_OUTLINE_BEAT_HEADING = re.compile(
    r"^\s{0,3}(?:"
    r"#{2,6}\s*(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)(?:\s*[:：\-—.\s].*)?"
    r"|"
    r"(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)\s*(?:[:：\-—].*|$)"
    r")\s*$",
    re.IGNORECASE,
)
_BEAT_PREFIX_RE = re.compile(
    r"^(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)"
    r"(?:\s*[:：\-—]\s*(.*)|\s+(.*)|\s*)?$",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(r"^\s*[-*•]\s+")


def normalize_chapter_text(text: Any) -> str:
    """Remove wrapper noise while keeping the chapter's internal Markdown."""
    value = str(text or "").replace("\r\n", "\n").strip()
    if not value:
        return ""
    lines = value.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if len(lines) > 1 and _CHAPTER_HEADING.match(lines[0].strip()):
        lines.pop(0)
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines).strip()


def render_manuscript(chapters: Iterable[Any]) -> str:
    """Render every chapter once with stable Markdown headings."""
    rendered = []
    for index, chapter in enumerate(chapters, start=1):
        body = normalize_chapter_text(chapter)
        if body:
            rendered.append(f"# Chapter {index}\n\n{body}")
    return "\n\n".join(rendered)


def summarize_chapter_fallback(chapter: Any, max_chars: int = 360) -> str:
    """Preserve both opening and closing beats when no reviewer summary exists."""
    text = normalize_chapter_text(chapter)
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    separator = "\n...\n"
    if max_chars <= len(separator) + 2:
        return text[:max_chars].strip()
    budget = max_chars - len(separator)
    head_len = budget // 2
    tail_len = budget - head_len
    head = text[:head_len].rstrip()
    tail = text[-tail_len:].lstrip()
    return f"{head}{separator}{tail}"


def normalize_style_reference(value: Any, max_chars: int = 1200) -> str:
    """Normalize confirmed style reference text at ingress."""
    text = str(value or "").replace("\r\n", "\n").strip()
    if not text:
        return ""
    return text[:max_chars].strip()


def _normalize_multiline(value: Any) -> str:
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def normalize_locked_chapters(value: Any, chapter_count: int) -> list[int]:
    """Return sorted unique valid chapter indices in [0, chapter_count)."""
    if (
        isinstance(chapter_count, bool)
        or not isinstance(chapter_count, int)
        or chapter_count <= 0
        or not isinstance(value, (list, tuple, set))
    ):
        return []
    valid: set[int] = set()
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            continue
        if 0 <= item < chapter_count:
            valid.add(item)
    return sorted(valid)


def normalize_chapter_beats(
    value: Any,
    preserve_empty: bool = False,
) -> list[str]:
    """Normalize chapter beat strings, optionally keeping blank positional entries."""
    if not isinstance(value, (list, tuple)):
        return []
    beats: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        cleaned = _normalize_multiline(item)
        if cleaned or preserve_empty:
            beats.append(cleaned)
    if preserve_empty and all(not item for item in beats):
        return []
    return beats


def _extract_beats_section(outline: str) -> tuple[str, str, str]:
    """Split outline into (preamble, beats_body, suffix) around ## Chapter Beats."""
    lines = outline.split("\n")
    start_idx: Optional[int] = None
    for idx, line in enumerate(lines):
        if _CHAPTER_BEATS_SECTION.match(line):
            start_idx = idx
            break
    if start_idx is None:
        return "", outline, ""

    end_idx = len(lines)
    for idx in range(start_idx + 1, len(lines)):
        if _MAJOR_HEADING.match(lines[idx]):
            end_idx = idx
            break

    preamble = "\n".join(lines[:start_idx]).rstrip()
    body = "\n".join(lines[start_idx + 1 : end_idx]).strip()
    suffix = "\n".join(lines[end_idx:]).strip()
    return preamble, body, suffix


def parse_chapter_beats_from_outline(
    plot_outline: str,
    target_chapters: Optional[int] = None,
) -> list[str]:
    """Parse ordered beat blocks from ## Chapter Beats or the full outline."""
    outline = _normalize_multiline(plot_outline)
    if not outline:
        return []

    has_beats_section = any(
        _CHAPTER_BEATS_SECTION.match(line) for line in outline.split("\n")
    )
    _, body, _ = _extract_beats_section(outline) if has_beats_section else ("", outline, "")
    if not body:
        return []

    beats: list[str] = []
    current: list[str] = []
    for raw_line in body.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _OUTLINE_BEAT_HEADING.match(stripped):
            if current:
                beats.append("\n".join(current))
                current = []
            heading_text = re.sub(r"^#{1,6}\s*", "", stripped).strip()
            if heading_text:
                current.append(heading_text)
        elif current:
            item_text = _BULLET_PREFIX_RE.sub("", stripped).strip()
            if item_text:
                current.append(item_text)

    if current:
        beats.append("\n".join(current))

    if (
        target_chapters is not None
        and not isinstance(target_chapters, bool)
        and isinstance(target_chapters, int)
        and target_chapters > 0
    ):
        beats = beats[:target_chapters]
    return beats


def _format_beat_markdown(chapter_number: int, beat: str) -> list[str]:
    raw_lines = [line.strip() for line in beat.split("\n") if line.strip()]
    if not raw_lines:
        return []

    first_line = re.sub(r"^#{1,6}\s*", "", raw_lines[0]).strip()
    prefix_match = _BEAT_PREFIX_RE.match(first_line)
    if prefix_match:
        title = (prefix_match.group(1) or prefix_match.group(2) or "").strip()
        heading = f"### Chapter {chapter_number}: {title}" if title else f"### Chapter {chapter_number}"
    else:
        heading = f"### Chapter {chapter_number}: {first_line}"

    block = [heading]
    for line in raw_lines[1:]:
        cleaned = _BULLET_PREFIX_RE.sub("", line).strip()
        if cleaned:
            block.append(f"- {cleaned}")
    return block


def render_outline_from_beats(plot_outline: str, chapter_beats: list[str]) -> str:
    """Render outline markdown preserving preamble while updating ## Chapter Beats."""
    normalized_outline = _normalize_multiline(plot_outline)
    beats = normalize_chapter_beats(chapter_beats)
    if not beats:
        return normalized_outline

    beat_lines: list[str] = ["## Chapter Beats"]
    for idx, beat in enumerate(beats, start=1):
        beat_lines.extend(_format_beat_markdown(idx, beat))
        beat_lines.append("")
    beats_section = "\n".join(beat_lines).rstrip()

    if normalized_outline:
        lines = normalized_outline.split("\n")
        if any(_CHAPTER_BEATS_SECTION.match(line) for line in lines):
            preamble, _, suffix = _extract_beats_section(normalized_outline)
            parts = [part for part in (preamble, beats_section, suffix) if part]
            return "\n\n".join(parts)

        first_beat_idx: Optional[int] = None
        for idx, line in enumerate(lines):
            if _OUTLINE_BEAT_HEADING.match(line.strip()):
                first_beat_idx = idx
                break
        if first_beat_idx is not None:
            preamble = "\n".join(lines[:first_beat_idx]).rstrip()
            parts = [part for part in (preamble, beats_section) if part]
            return "\n\n".join(parts)

        return f"{normalized_outline}\n\n{beats_section}"

    return beats_section


def sync_outline_and_beats(
    plot_outline: Any = None,
    chapter_beats: Any = None,
    *,
    fallback_outline: str = "",
    fallback_beats: Optional[list[str]] = None,
    target_chapters: Optional[int] = None,
) -> tuple[str, list[str]]:
    """Keep plot_outline and chapter_beats synchronized according to which was edited."""
    base_outline = _normalize_multiline(fallback_outline)
    base_beats = normalize_chapter_beats(fallback_beats or [])
    clean_outline = "" if plot_outline is None else _normalize_multiline(plot_outline)
    clean_beats = normalize_chapter_beats(chapter_beats) if chapter_beats is not None else []

    outline_provided = bool(clean_outline)
    beats_provided = bool(clean_beats)
    outline_changed = outline_provided and clean_outline != base_outline

    if beats_provided and (not outline_provided or not outline_changed):
        synced_outline = render_outline_from_beats(clean_outline or base_outline, clean_beats)
        return synced_outline, clean_beats
    if outline_provided and not beats_provided:
        parsed_beats = parse_chapter_beats_from_outline(
            clean_outline,
            target_chapters=target_chapters,
        )
        return clean_outline, (parsed_beats if parsed_beats else list(base_beats))
    if outline_provided and beats_provided:
        return clean_outline, clean_beats
    return base_outline, list(base_beats)


def normalize_chapter_previous_versions(
    value: Any,
    chapter_count: int,
) -> dict[str, dict[str, Any]]:
    """Normalize per-chapter previous version snapshots keyed by '0'..'N-1'."""
    if (
        isinstance(chapter_count, bool)
        or not isinstance(chapter_count, int)
        or chapter_count <= 0
        or not isinstance(value, dict)
    ):
        return {}
    valid_keys = {str(idx) for idx in range(chapter_count)}
    normalized: dict[str, dict[str, Any]] = {}
    for raw_key, raw_entry in value.items():
        if not isinstance(raw_key, str) or raw_key not in valid_keys:
            continue
        if not isinstance(raw_entry, dict):
            continue
        text = normalize_chapter_text(raw_entry.get("text"))
        if not text:
            continue
        normalized[raw_key] = {
            "text": text,
            "summary": _normalize_multiline(raw_entry.get("summary")),
            "saved_at": str(raw_entry.get("saved_at") or "").strip(),
            "source": str(raw_entry.get("source") or "").strip(),
        }
    return normalized


def ensure_chapter_summaries(chapters: list[str], summaries: Iterable[Any]) -> list[str]:
    """Keep the archive useful even when a fast workflow has no reviewer."""
    existing = [str(item or "").strip() for item in (summaries or [])]
    result = []
    for index, chapter in enumerate(chapters):
        summary = existing[index] if index < len(existing) else ""
        result.append(summary or summarize_chapter_fallback(chapter))
    return result


def validate_completed_story(state: dict[str, Any], expected_chapters: int) -> None:
    """Fail closed so incomplete runs are never reported or saved as complete."""
    chapters = state.get("chapters") or []
    if len(chapters) != expected_chapters:
        raise RuntimeError(
            f"Story completed with {len(chapters)} of {expected_chapters} chapters."
        )
    if any(not normalize_chapter_text(chapter) for chapter in chapters):
        raise RuntimeError("Story completed with an empty chapter.")
    if state.get("showrunner_status") != "Complete":
        raise RuntimeError("Story workflow did not reach a complete editorial decision.")
