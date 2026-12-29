from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pytest

import storyagents.orchestration.editor as editor_module
import storyagents.orchestration.models as models_module
import storyagents.orchestration.roles as roles_module
import storyagents.server as server_module
from storyagents.orchestration.editor import ChapterRewriter, create_chapter_rewriter
from storyagents.orchestration.formatting import (
    normalize_chapter_beats,
    normalize_chapter_previous_versions,
    normalize_locked_chapters,
    parse_chapter_beats_from_outline,
    render_manuscript,
    render_outline_from_beats,
    summarize_chapter_fallback,
    sync_outline_and_beats,
)
from storyagents.orchestration.prompts import rewrite_chapter_prompt
from storyagents.orchestration.roles import build_role_agents
from storyagents.orchestration.workflow import StoryWorkflow
from storyagents.schemas import (
    ChapterBeat,
    ShowrunnerDecision,
    ShowrunnerStatus,
    StoryOutline,
    StoryPlan,
)
from storyagents.server import StoryTask, create_server, merge_story_payloads


# ---------------------------------------------------------------------------
# Shared test helpers
# ---------------------------------------------------------------------------


@contextmanager
def _running_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    graph_factory=None,
):
    results_dir = tmp_path / "stories"
    results_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(
        server_module.DEFAULT_STORY_CONFIG,
        "results_dir",
        str(results_dir),
    )

    class _DefaultGraph:
        def __init__(self, config):
            self.config = config

        def generate_story(self, prompt, target_chapters=1):
            chapters = [f"Chapter {i} prose." for i in range(1, target_chapters + 1)]
            return (
                {
                    "story_title": "Test Story",
                    "story_brief": prompt,
                    "story_bible": "Bible",
                    "character_sheets": "Cast",
                    "plot_outline": "Outline",
                    "chapter_beats": [f"Chapter {i}: Beat {i}" for i in range(1, target_chapters + 1)],
                    "current_chapter_draft": chapters[-1],
                    "chapters": chapters,
                    "chapter_summaries": [f"Summary {i}" for i in range(1, target_chapters + 1)],
                    "continuity_notes": "Keep the brass key.",
                    "showrunner_status": "Complete",
                    "target_chapter_length": self.config.get("target_chapter_length", 1500),
                },
                render_manuscript(chapters),
            )

        def generate_story_stream(self, prompt, target_chapters=1, get_outline_override=None):
            chapters = [f"Chapter {i} prose." for i in range(1, target_chapters + 1)]
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "story_title": "Test Story",
                    "story_brief": prompt,
                    "story_bible": "Bible",
                    "character_sheets": "Cast",
                    "plot_outline": "Outline",
                    "chapter_beats": [f"Chapter {i}: Beat {i}" for i in range(1, target_chapters + 1)],
                    "current_chapter_index": target_chapters,
                    "current_chapter_draft": chapters[-1],
                    "chapters": chapters,
                    "chapter_summaries": [f"Summary {i}" for i in range(1, target_chapters + 1)],
                    "continuity_notes": "Keep the brass key.",
                    "showrunner_status": "Complete",
                    "final_manuscript": render_manuscript(chapters),
                    "target_chapters": target_chapters,
                    "target_chapter_length": self.config.get("target_chapter_length", 1500),
                },
            }
            yield {"event": "story_complete", "data": {"target_chapters": target_chapters}}

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=graph_factory or _DefaultGraph,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield server, f"http://{host}:{port}", results_dir, (host, port)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def _http_request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    req = Request(url, data=body, method=method, headers=headers or {})
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except HTTPError as exc:
        try:
            data = exc.read()
            hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            return exc.code, hdrs, data
        finally:
            exc.close()


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
) -> tuple[int, dict[str, str], dict | list]:
    body = None
    headers: dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    status, resp_headers, raw = _http_request(url, method=method, body=body, headers=headers)
    return status, resp_headers, json.loads(raw.decode("utf-8"))


def _raw_http_request(
    addr: tuple[str, int],
    method: str,
    target: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    hdrs = {"Host": f"{addr[0]}:{addr[1]}", "Connection": "close"}
    if headers:
        hdrs.update(headers)
    raw_req = f"{method} {target} HTTP/1.1\r\n"
    for key, value in hdrs.items():
        raw_req += f"{key}: {value}\r\n"
    raw_req += "\r\n"
    payload = raw_req.encode("latin-1") + body
    with socket.create_connection(addr, timeout=5) as sock:
        sock.sendall(payload)
        chunks = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
    response = b"".join(chunks)
    header_blob, _, resp_body = response.partition(b"\r\n\r\n")
    lines = header_blob.decode("latin-1").split("\r\n")
    status_code = int(lines[0].split(" ", 2)[1])
    resp_headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            resp_headers[k.strip().lower()] = v.strip()
    return status_code, resp_headers, resp_body


def _http_sse_events(url: str, payload: dict) -> tuple[int, dict[str, str], list[dict]]:
    status, headers, raw = _http_request(
        url,
        method="POST",
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    events: list[dict] = []
    for line in raw.decode("utf-8").splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return status, headers, events


def _write_story(results_dir: Path, story_id: str, data: dict) -> Path:
    path = results_dir / f"{story_id}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _sample_3ch_story(**overrides) -> dict:
    chapters = [
        "Chapter one opens at the foggy pier with a brass key.",
        "Chapter two follows Lin Zhou into the archive room.",
        "Chapter three uncovers the hidden ledger under the floorboards.",
    ]
    summaries = [
        "Lin Zhou finds a brass key at the foggy pier.",
        "Lin Zhou enters the archive room and meets the archivist.",
        "Lin Zhou discovers the hidden ledger.",
    ]
    beats = [
        "Chapter 1: Foggy Pier\nObjective: Introduce the brass key.\nConflict: Harbor patrol.\nEnding Hook: Key hums.",
        "Chapter 2: The Archive\nObjective: Search old records.\nConflict: Locked cabinet.\nEnding Hook: Footsteps outside.",
        "Chapter 3: Hidden Ledger\nObjective: Reveal the truth.\nConflict: Archivist blocks exit.\nEnding Hook: Bell tolls.",
    ]
    base = {
        "story_title": "雾港来电",
        "story_brief": "A harbor mystery about a missing ship.",
        "story_bible": "Fog Harbor runs on tide bells and brass keys.",
        "character_sheets": "Lin Zhou: investigator. Old Chen: archivist.",
        "plot_outline": "## Logline\nA key unlocks a buried debt.\n\n## Chapter Beats\n### Chapter 1: Foggy Pier\n- Objective: Introduce the brass key.",
        "chapter_beats": beats,
        "current_chapter_draft": chapters[-1],
        "chapters": chapters,
        "chapter_summaries": summaries,
        "locked_chapters": [],
        "chapter_previous_versions": {},
        "continuity_notes": "Keep the brass key warm to the touch.",
        "showrunner_status": "Complete",
        "final_manuscript": render_manuscript(chapters),
        "target_chapter_length": 1800,
        "_target_chapter_length": 1800,
        "_workflow_mode": "standard",
        "_continuation_count": 0,
        "_prompt": "A harbor mystery",
        "_genre": "悬疑",
        "_author_style": "yu_hua",
        "_style_reference": "雨夜的码头只有一盏昏黄路灯，潮水拍打着铁链。",
        "style_reference": "雨夜的码头只有一盏昏黄路灯，潮水拍打着铁链。",
        "_created_at": "2026-12-01 10:00:00",
        "_updated_at": "2026-12-01 10:00:00.000001",
    }
    base.update(overrides)
    return base


def _poll_task_until(base_url: str, task_id: str, predicate, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    snapshot: dict = {}
    while time.time() < deadline:
        status, _, snapshot = _http_json(f"{base_url}/api/storyagents/tasks/{task_id}?after=0")
        assert status == 200
        if predicate(snapshot):
            return snapshot
        time.sleep(0.02)
    raise AssertionError(f"Timed out waiting for task {task_id}; last snapshot: {snapshot}")


# ---------------------------------------------------------------------------
# 1. formatting.py v2.1 helpers
# ---------------------------------------------------------------------------


def test_normalize_locked_chapters_filters_sorts_and_dedupes():
    raw = [2, True, False, 1.5, 0.0, "0", -1, 3, 99, 0, 2, 1]
    assert normalize_locked_chapters(raw, 3) == [0, 1, 2]
    assert normalize_locked_chapters((2, 0, 2), 3) == [0, 2]
    assert normalize_locked_chapters({1, 0, 5}, 2) == [0, 1]

    assert normalize_locked_chapters("0,1", 3) == []
    assert normalize_locked_chapters({0: True}, 3) == []
    assert normalize_locked_chapters([0], 0) == []
    assert normalize_locked_chapters([0], -2) == []
    assert normalize_locked_chapters([0], True) == []


def test_normalize_chapter_beats_cleans_and_filters():
    assert normalize_chapter_beats(None) == []
    assert normalize_chapter_beats("Chapter 1") == []
    assert normalize_chapter_beats({"a": "b"}) == []
    result = normalize_chapter_beats(
        [
            "  Chapter 1: Pier\r\nObjective: Meet  ",
            "",
            "   \n\t ",
            123,
            None,
            ("nested",),
            "Chapter 2: Archive\rConflict: Rain",
        ]
    )
    assert result == [
        "Chapter 1: Pier\nObjective: Meet",
        "Chapter 2: Archive\nConflict: Rain",
    ]


def test_parse_chapter_beats_from_outline_english_chinese_and_standalone():
    outline_en = (
        "## Logline\nA secret.\n\n"
        "## Chapter Beats\n"
        "### Chapter 1: Arrival\n"
        "- Objective: Land at the pier.\n"
        "* Conflict: Patrol.\n"
        "• Ending Hook: Bell rings.\n\n"
        "### Chapter 2: Archive\n"
        "- Objective: Search ledger.\n\n"
        "## Author Notes\n"
        "Keep it tense."
    )
    beats_en = parse_chapter_beats_from_outline(outline_en)
    assert beats_en == [
        "Chapter 1: Arrival\nObjective: Land at the pier.\nConflict: Patrol.\nEnding Hook: Bell rings.",
        "Chapter 2: Archive\nObjective: Search ledger.",
    ]
    assert parse_chapter_beats_from_outline(outline_en, target_chapters=1) == [beats_en[0]]
    assert parse_chapter_beats_from_outline(outline_en, target_chapters=True) == beats_en

    outline_zh = (
        "## 故事梗概\n港口的秘密。\n\n"
        "## Chapter Beats\n"
        "### 第1章：夜雾登岸\n"
        "- 目标：找到铜钥匙。\n"
        "### 第二章 档案馆\n"
        "- 冲突：管理员阻拦。\n"
    )
    assert parse_chapter_beats_from_outline(outline_zh) == [
        "第1章：夜雾登岸\n目标：找到铜钥匙。",
        "第二章 档案馆\n冲突：管理员阻拦。",
    ]

    standalone = (
        "Prologue note ignored before first heading.\n"
        "Chapter 1: Storm\n"
        "- Rain begins.\n"
        "Chapter 2:\n"
        "Doors lock.\n"
        "第3章：尾声\n"
        "黎明到来。"
    )
    assert parse_chapter_beats_from_outline(standalone) == [
        "Chapter 1: Storm\nRain begins.",
        "Chapter 2:\nDoors lock.",
        "第3章：尾声\n黎明到来。",
    ]
    assert parse_chapter_beats_from_outline("   ") == []


def test_render_outline_from_beats_preserves_preamble_suffix_and_avoids_duplicate_headers():
    outline = (
        "## Logline\nA mystery at sea.\n\n"
        "## Act Structure\nThree acts.\n\n"
        "## Chapter Beats\n"
        "### Chapter 1: Old Beat\n"
        "- Old line\n\n"
        "## Continuity Appendix\n"
        "Keep the lighthouse dark."
    )
    beats = [
        "Chapter 1: Foggy Pier\nObjective: Find key.\n- Conflict: Guard.",
        "### Chapter 2: Archive Door\nObjective: Enter room.",
        "第3章：地下室\n揭开账本。",
        "Unprefixed Epilogue Beat\nFinal reveal.",
    ]
    rendered = render_outline_from_beats(outline, beats)

    assert rendered.startswith("## Logline\nA mystery at sea.\n\n## Act Structure\nThree acts.")
    assert rendered.endswith("## Continuity Appendix\nKeep the lighthouse dark.")
    assert "Old Beat" not in rendered
    assert "### Chapter 1: Foggy Pier" in rendered
    assert "Chapter 1: Chapter 1:" not in rendered
    assert "### Chapter 2: Archive Door" in rendered
    assert "### Chapter 3: 地下室" in rendered
    assert "### Chapter 4: Unprefixed Epilogue Beat" in rendered
    assert "- Objective: Find key.\n- Conflict: Guard." in rendered

    # Standalone headings without ## Chapter Beats preserve preamble before first beat
    standalone_outline = "Premise line.\n\nChapter 1: Old\n- Text"
    rendered_standalone = render_outline_from_beats(standalone_outline, ["Chapter 1: New\nDetail"])
    assert rendered_standalone.startswith("Premise line.\n\n## Chapter Beats\n### Chapter 1: New")

    # Plain prose outline without any beat headings appends ## Chapter Beats
    plain_outline = "High-level summary."
    rendered_plain = render_outline_from_beats(plain_outline, ["Chapter 1: Start"])
    assert rendered_plain == "High-level summary.\n\n## Chapter Beats\n### Chapter 1: Start"

    # Empty beats returns normalized outline
    assert render_outline_from_beats(outline, []) == outline


def test_sync_outline_and_beats_all_four_branches():
    base_outline = "## Logline\nHarbor.\n\n## Chapter Beats\n### Chapter 1: Old\n- Old line"
    base_beats = ["Chapter 1: Old\nOld line"]

    # Branch 1a: beats provided, outline omitted -> renders outline from beats
    out_1a, beats_1a = sync_outline_and_beats(
        None,
        ["Chapter 1: Edited Beat\nNew line"],
        fallback_outline=base_outline,
        fallback_beats=base_beats,
    )
    assert "### Chapter 1: Edited Beat" in out_1a
    assert beats_1a == ["Chapter 1: Edited Beat\nNew line"]

    # Branch 1b: beats provided, outline unchanged (== fallback_outline) -> beats win & re-render outline
    out_1b, beats_1b = sync_outline_and_beats(
        base_outline,
        ["Chapter 1: Beat Override\nUpdated objective"],
        fallback_outline=base_outline,
        fallback_beats=base_beats,
    )
    assert "### Chapter 1: Beat Override" in out_1b
    assert "Old Beat" not in out_1b
    assert beats_1b == ["Chapter 1: Beat Override\nUpdated objective"]

    # Branch 2: outline provided & changed, beats not provided -> parses beats from outline
    edited_outline = (
        "## Logline\nHarbor.\n\n## Chapter Beats\n"
        "### Chapter 1: Rewritten\n- Objective: Run.\n"
        "### Chapter 2: Escape\n- Objective: Sail."
    )
    out_2a, beats_2a = sync_outline_and_beats(
        edited_outline,
        None,
        fallback_outline=base_outline,
        fallback_beats=base_beats,
        target_chapters=1,
    )
    assert out_2a == edited_outline
    assert beats_2a == ["Chapter 1: Rewritten\nObjective: Run."]

    # Branch 2 fallback when edited outline has no parseable beat headings -> keeps fallback_beats
    out_2b, beats_2b = sync_outline_and_beats(
        "Pure prose outline without chapter headings",
        [],
        fallback_outline=base_outline,
        fallback_beats=base_beats,
    )
    assert out_2b == "Pure prose outline without chapter headings"
    assert beats_2b == base_beats

    # Branch 3: both outline changed and beats provided -> keeps both explicitly
    out_3, beats_3 = sync_outline_and_beats(
        "## Logline\nCustom changed outline",
        ["Chapter 1: Explicit beat"],
        fallback_outline=base_outline,
        fallback_beats=base_beats,
    )
    assert out_3 == "## Logline\nCustom changed outline"
    assert beats_3 == ["Chapter 1: Explicit beat"]

    # Branch 4: neither provided -> returns fallbacks
    out_4, beats_4 = sync_outline_and_beats(
        None,
        None,
        fallback_outline=base_outline,
        fallback_beats=base_beats,
    )
    assert out_4 == base_outline
    assert beats_4 == base_beats


def test_normalize_chapter_previous_versions_filters_and_normalizes():
    raw = {
        "0": {
            "text": "# Chapter 1\n\nFirst body.\r\nSecond line.",
            "summary": "Sum 1\r\nMore",
            "saved_at": " 2026-12-01 10:00:00 ",
            "source": " edit ",
        },
        "1": {"text": "   \n  ", "summary": "blank text dropped"},
        "2": {"text": "Chapter 2 heading only"},
        "3": {"text": "Out of range key"},
        "-1": {"text": "Negative key"},
        0: {"text": "Non-string key"},
        "bad": "not a dict",
    }
    normalized = normalize_chapter_previous_versions(raw, 3)
    assert list(normalized.keys()) == ["0", "2"]
    assert normalized["0"] == {
        "text": "First body.\nSecond line.",
        "summary": "Sum 1\nMore",
        "saved_at": "2026-12-01 10:00:00",
        "source": "edit",
    }
    assert normalized["2"] == {
        "text": "Chapter 2 heading only",
        "summary": "",
        "saved_at": "",
        "source": "",
    }

    assert normalize_chapter_previous_versions(raw, 0) == {}
    assert normalize_chapter_previous_versions(raw, True) == {}
    assert normalize_chapter_previous_versions(["not", "dict"], 3) == {}


# ---------------------------------------------------------------------------
# 2. ChapterRewriter & create_chapter_rewriter & rewrite_chapter_prompt
# ---------------------------------------------------------------------------


def test_chapter_rewriter_structured_normalization_and_fallback_summary(monkeypatch):
    captured_prompts: list[str] = []
    long_body = "A" * 220 + "\n" + "B" * 220

    class _FakeAgent:
        async def reply(self, msg, structured_schema=None):
            captured_prompts.append(msg.get_text_content())
            assert structured_schema is editor_module.ChapterRewriteResult
            return SimpleNamespace(
                structured_output={
                    "rewritten_text": f"# Chapter 2\n\n{long_body}",
                    "changes_summary": "   ",
                    "chapter_summary": "   ",
                },
                get_text_content=lambda: "",
            )

    rewriter = ChapterRewriter(model=object())
    monkeypatch.setattr(rewriter, "_build_agent", lambda: _FakeAgent())

    result = asyncio.run(
        rewriter.rewrite_async(
            chapter_index=2,
            total_chapters=3,
            original_chapter="Old ch2 text",
            instruction="Increase tension in the archive.",
            story_brief="Harbor brief",
            story_bible="Harbor rules",
            character_sheets="Lin Zhou",
            plot_outline="Full outline",
            current_beat="Chapter 2: Archive Tension",
            prior_summaries=["Ch1 summary: brass key found."],
            previous_chapter_ending="X" * 600 + "LAST_500_MARKER",
            style_reference="雨夜的码头只有一盏昏黄路灯，潮水拍打着铁链。",
            continuity_notes="Keep the brass key warm.",
            output_language="Chinese",
        )
    )

    assert not result["rewritten_text"].startswith("# Chapter")
    assert result["rewritten_text"] == long_body
    assert result["chapter_summary"] == summarize_chapter_fallback(long_body)
    assert result["changes_summary"] == "已完成第2章重写。"
    assert len(captured_prompts) == 1
    assert "Ch1 summary: brass key found." in captured_prompts[0]
    assert "LAST_500_MARKER" in captured_prompts[0]
    assert "Chapter 2: Archive Tension" in captured_prompts[0]


def test_chapter_rewriter_plain_text_fallback_and_blank_runtime_error(monkeypatch):
    calls: list[bool] = []

    class _FallbackAgent:
        async def reply(self, msg, structured_schema=None):
            calls.append(structured_schema is not None)
            if structured_schema is not None:
                raise RuntimeError("structured failed")
            return SimpleNamespace(
                get_text_content=lambda: "# 第2章\n\n重写后的正文段落。",
            )

    rewriter = ChapterRewriter(model=object())
    monkeypatch.setattr(rewriter, "_build_agent", lambda: _FallbackAgent())

    result = rewriter.rewrite(
        chapter_index=2,
        total_chapters=3,
        original_chapter="旧正文",
        instruction="加强冲突",
        output_language="English",
    )
    assert calls == [True, False]
    assert result["rewritten_text"] == "重写后的正文段落。"
    assert result["changes_summary"] == "Rewrote chapter 2."
    assert result["chapter_summary"] == "重写后的正文段落。"

    # Blank fallback raises RuntimeError
    class _BlankFallbackAgent:
        async def reply(self, msg, structured_schema=None):
            if structured_schema is not None:
                raise RuntimeError("structured failed")
            return SimpleNamespace(get_text_content=lambda: "   \n\t  ")

    monkeypatch.setattr(ChapterRewriter, "_build_agent", lambda self: _BlankFallbackAgent())
    with pytest.raises(RuntimeError, match=r"^Chapter rewriter returned empty text\.$"):
        create_chapter_rewriter(object())(
            chapter_index=1,
            total_chapters=2,
            original_chapter="Old",
            instruction="Rewrite",
        )


def test_rewrite_chapter_prompt_includes_all_canon_and_context_fields():
    ending = "PREFIX_" + ("z" * 520) + "_TAIL_END"
    prompt = rewrite_chapter_prompt(
        chapter_index=2,
        total_chapters=3,
        original_chapter="# Chapter 2\n\nOriginal chapter body.",
        instruction="Make the confrontation sharper.",
        story_brief="A harbor mystery brief.",
        story_bible="Tide bells govern the harbor.",
        character_sheets="Lin Zhou and Old Chen.",
        plot_outline="## Chapter Beats\n### Chapter 2: Archive",
        current_beat="Chapter 2: Confrontation in the Archive",
        prior_summaries=["Chapter 1 ended at the pier gate."],
        previous_chapter_ending=ending,
        style_reference="我站在雨里，听见远处的钟声响了三下。",
        continuity_notes="Brass key has a hairline crack.",
        target_chapter_length=1600,
        output_language="English",
        author_style="plainspoken restraint",
    )

    assert "Chapter 1 ended at the pier gate." in prompt
    assert "_TAIL_END" in prompt
    assert "PREFIX_" not in prompt  # truncated to last 500 chars
    assert "Chapter 2: Confrontation in the Archive" in prompt
    assert "Confirmed opening style reference" in prompt
    assert "我站在雨里，听见远处的钟声响了三下。" in prompt
    assert "Brass key has a hairline crack." in prompt
    assert "Make the confrontation sharper." in prompt
    assert "Original chapter body." in prompt
    assert "plainspoken restraint" in prompt


# ---------------------------------------------------------------------------
# 3. Editable outline before confirmation
# ---------------------------------------------------------------------------


def test_story_workflow_stream_emits_chapter_beats_and_propagates_outline_override():
    writer_prompts_seen: list[str] = []
    writer_states_seen: list[tuple[int, str, list[str]]] = []
    override_calls = {"count": 0}

    config = {
        "workflow_mode": "quick",
        "max_revision_rounds": 1,
        "target_chapter_length": 1500,
        "output_language": "English",
    }
    agents = build_role_agents(
        deep_model=object(),
        quick_model=object(),
        config=config,
        include_worldbuilding=False,
        include_continuity_review=False,
    )

    # Patch each StoryRoleAgent._build_agent so real prompt builders and apply_result run
    def _make_fake_agent(role_name: str):
        class _RoleFakeAgent:
            async def reply(self, msg, structured_schema=None):
                if role_name == "Planner":
                    return SimpleNamespace(
                        structured_output=StoryPlan(
                            title="Harbor Bell",
                            premise="A bell rings.",
                            genre="Mystery",
                            tone="Tense",
                            audience="Adult",
                            pov="Close third",
                            tense="Past",
                            core_conflict="Truth vs silence",
                            must_include=["Brass key"],
                            target_chapters=2,
                        ).model_dump(),
                        get_text_content=lambda: "",
                    )
                if role_name == "Outline Agent":
                    return SimpleNamespace(
                        structured_output=StoryOutline(
                            logline="A bell rings at midnight.",
                            act_structure="Two-part mystery.",
                            chapter_beats=[
                                ChapterBeat(
                                    chapter_number=1,
                                    title="Pier Arrival",
                                    objective="Find the key.",
                                    conflict="Fog hides tracks.",
                                    ending_hook="Key glows.",
                                ),
                                ChapterBeat(
                                    chapter_number=2,
                                    title="Original Ch2 Title",
                                    objective="Original Ch2 objective.",
                                    conflict="Original Ch2 conflict.",
                                    ending_hook="Original Ch2 hook.",
                                ),
                            ],
                        ).model_dump(),
                        get_text_content=lambda: "",
                    )
                if role_name == "Chapter Writer":
                    writer_prompts_seen.append(msg.get_text_content())
                    idx = len(writer_prompts_seen)
                    return SimpleNamespace(
                        structured_output=None,
                        get_text_content=lambda: f"Written prose for chapter {idx}.",
                    )
                if role_name == "Showrunner":
                    ch_num = len(writer_prompts_seen)
                    status = (
                        ShowrunnerStatus.COMPLETE
                        if ch_num >= 2
                        else ShowrunnerStatus.CONTINUE
                    )
                    return SimpleNamespace(
                        structured_output=ShowrunnerDecision(
                            status=status,
                            editorial_note=f"Accept chapter {ch_num}",
                            next_chapter_focus="Proceed",
                        ).model_dump(),
                        get_text_content=lambda: "",
                    )
                raise AssertionError(f"Unexpected role {role_name}")

        return _RoleFakeAgent()

    for name, agent in agents.items():
        agent._build_agent = lambda n=name: _make_fake_agent(n)

    orig_writer_run = agents["Chapter Writer"].run

    async def _recording_writer_run(state):
        writer_states_seen.append(
            (
                state["current_chapter_index"],
                state["plot_outline"],
                list(state["chapter_beats"]),
            )
        )
        return await orig_writer_run(state)

    agents["Chapter Writer"].run = _recording_writer_run

    workflow = StoryWorkflow(
        deep_model=object(),
        quick_model=object(),
        config=config,
        role_agents=agents,
    )

    edited_ch2_beat = (
        "Chapter 2: Flooded Lighthouse\n"
        "Objective: Confront the lighthouse keeper.\n"
        "Conflict: Rising tide traps both.\n"
        "Ending Hook: Beacon shatters."
    )

    def _get_outline_override():
        override_calls["count"] += 1
        return {
            "chapter_beats": [
                "Chapter 1: Pier Arrival\nObjective: Find the key.\nConflict: Fog hides tracks.\nEnding Hook: Key glows.",
                edited_ch2_beat,
            ]
        }

    async def _collect():
        events = []
        async for ev in workflow.stream(
            "Write a 2-chapter mystery.",
            2,
            get_outline_override=_get_outline_override,
        ):
            events.append(ev)
        return events

    events = asyncio.run(_collect())

    assert override_calls["count"] == 1
    outline_events = [
        ev for ev in events
        if ev.get("event") == "node_complete" and ev["data"].get("node") == "Outline Agent"
    ]
    assert len(outline_events) == 1
    assert len(outline_events[0]["data"]["chapter_beats"]) == 2
    assert "Original Ch2 Title" in outline_events[0]["data"]["chapter_beats"][1]

    # Chapter Writer for Ch2 received the edited Ch2 beat in both state and prompt
    assert len(writer_states_seen) == 2
    ch2_idx, ch2_outline, ch2_beats = writer_states_seen[1]
    assert ch2_idx == 2
    assert "Flooded Lighthouse" in ch2_outline
    assert "Original Ch2 Title" not in ch2_outline
    assert ch2_beats[1] == edited_ch2_beat
    assert "Flooded Lighthouse" in writer_prompts_seen[1]
    assert "Confront the lighthouse keeper." in writer_prompts_seen[1]
    assert "Original Ch2 objective." not in writer_prompts_seen[1]


def test_server_editable_outline_draft_and_approve_flows(tmp_path, monkeypatch):
    writer_calls: list[dict] = []

    class _ConfirmOutlineGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1, get_outline_override=None):
            default_outline = (
                "## Logline\nOriginal logline.\n\n"
                "## Chapter Beats\n"
                "### Chapter 1: Ch1 Default\n- Objective: Default 1.\n"
                "### Chapter 2: Ch2 Default\n- Objective: Default 2."
            )
            default_beats = [
                "Chapter 1: Ch1 Default\nObjective: Default 1.",
                "Chapter 2: Ch2 Default\nObjective: Default 2.",
            ]
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Outline Agent",
                    "story_title": "Editable Outline Story",
                    "story_brief": "Brief",
                    "plot_outline": default_outline,
                    "chapter_beats": default_beats,
                    "target_chapters": target_chapters,
                },
            }
            override = get_outline_override() if get_outline_override else None
            effective_outline = (
                override["plot_outline"]
                if isinstance(override, dict) and override.get("plot_outline")
                else default_outline
            )
            effective_beats = (
                override["chapter_beats"]
                if isinstance(override, dict) and override.get("chapter_beats")
                else default_beats
            )
            writer_calls.append(
                {
                    "plot_outline": effective_outline,
                    "chapter_beats": list(effective_beats),
                }
            )
            chapters = [f"Prose for {beat}" for beat in effective_beats[:target_chapters]]
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "plot_outline": effective_outline,
                    "chapter_beats": list(effective_beats),
                    "current_chapter_index": target_chapters,
                    "current_chapter_draft": chapters[-1],
                    "chapters": chapters,
                    "chapter_summaries": [f"Summary {i}" for i in range(1, target_chapters + 1)],
                    "showrunner_status": "Complete",
                    "final_manuscript": render_manuscript(chapters),
                    "target_chapters": target_chapters,
                },
            }
            yield {"event": "story_complete", "data": {"target_chapters": target_chapters}}

    with _running_server(tmp_path, monkeypatch, graph_factory=_ConfirmOutlineGraph) as (_, base_url, results_dir, _):
        # Flow A: POST /outline saves draft while staying awaiting_outline, then empty POST /approve-outline
        s1, _, created1 = _http_json(
            f"{base_url}/api/storyagents/tasks",
            method="POST",
            payload={
                "prompt": "Outline flow A",
                "mode": "standard",
                "chapters": 2,
                "confirm_outline": True,
            },
        )
        assert s1 == 202
        tid1 = created1["task_id"]
        awaiting1 = _poll_task_until(base_url, tid1, lambda s: s["status"] == "awaiting_outline")
        assert awaiting1["awaiting_outline"] is True

        draft_beats = [
            "Chapter 1: Ch1 Default\nObjective: Default 1.",
            "Chapter 2: Edited Ch2 Draft\nObjective: Meet the captain.",
        ]
        os1, _, draft_snap = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid1}/outline",
            method="POST",
            payload={"chapter_beats": draft_beats},
        )
        assert os1 == 200
        assert draft_snap["status"] == "awaiting_outline"
        assert draft_snap["awaiting_outline"] is True
        assert draft_snap["state"]["chapter_beats"] == draft_beats
        assert "Edited Ch2 Draft" in draft_snap["state"]["plot_outline"]

        # Survives GET /tasks/<id> snapshot read
        gs1, _, read_snap = _http_json(f"{base_url}/api/storyagents/tasks/{tid1}")
        assert gs1 == 200
        assert read_snap["status"] == "awaiting_outline"
        assert read_snap["state"]["chapter_beats"] == draft_beats

        # Approve with empty body
        as1, _, _ = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid1}/approve-outline",
            method="POST",
            payload={},
        )
        assert as1 == 200
        done1 = _poll_task_until(base_url, tid1, lambda s: s["status"] == "completed")
        assert writer_calls[0]["chapter_beats"] == draft_beats
        assert "Edited Ch2 Draft" in writer_calls[0]["plot_outline"]

        story1_id = done1["story_id"]
        stored1 = json.loads((results_dir / f"{story1_id}.json").read_text(encoding="utf-8"))
        assert stored1["chapter_beats"] == draft_beats
        _, _, fetched1 = _http_json(f"{base_url}/api/storyagents/stories/{quote(story1_id)}")
        assert fetched1["chapter_beats"] == draft_beats

        # Flow B: inline body override directly on POST /approve-outline
        s2, _, created2 = _http_json(
            f"{base_url}/api/storyagents/tasks",
            method="POST",
            payload={
                "prompt": "Outline flow B",
                "mode": "standard",
                "chapters": 2,
                "confirm_outline": True,
            },
        )
        assert s2 == 202
        tid2 = created2["task_id"]
        _poll_task_until(base_url, tid2, lambda s: s["status"] == "awaiting_outline")

        inline_outline = (
            "## Logline\nInline logline.\n\n"
            "## Chapter Beats\n"
            "### Chapter 1: Inline One\n- Objective: Start.\n"
            "### Chapter 2: Inline Two\n- Objective: Climax."
        )
        as2, _, _ = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid2}/approve-outline",
            method="POST",
            payload={"plot_outline": inline_outline},
        )
        assert as2 == 200
        done2 = _poll_task_until(base_url, tid2, lambda s: s["status"] == "completed")
        expected_inline_beats = [
            "Chapter 1: Inline One\nObjective: Start.",
            "Chapter 2: Inline Two\nObjective: Climax.",
        ]
        assert writer_calls[1]["plot_outline"] == inline_outline
        assert writer_calls[1]["chapter_beats"] == expected_inline_beats
        stored2 = json.loads((results_dir / f"{done2['story_id']}.json").read_text(encoding="utf-8"))
        assert stored2["chapter_beats"] == expected_inline_beats


def test_server_outline_validation_and_state_conflicts(tmp_path, monkeypatch):
    allow_finish = threading.Event()

    class _SlowGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1, get_outline_override=None):
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Planner",
                    "story_title": "Slow Story",
                    "target_chapters": target_chapters,
                },
            }
            allow_finish.wait(timeout=5)
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Outline Agent",
                    "plot_outline": "## Chapter Beats\n### Chapter 1: Start",
                    "chapter_beats": ["Chapter 1: Start"],
                    "target_chapters": target_chapters,
                },
            }
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "story_title": "Slow Story",
                    "chapters": ["Chapter one."],
                    "chapter_summaries": ["Sum 1."],
                    "showrunner_status": "Complete",
                    "final_manuscript": "# Chapter 1\n\nChapter one.",
                    "target_chapters": target_chapters,
                },
            }
            yield {"event": "story_complete", "data": {"target_chapters": target_chapters}}

    with _running_server(tmp_path, monkeypatch, graph_factory=_SlowGraph) as (server, base_url, _, _):
        _, _, created = _http_json(
            f"{base_url}/api/storyagents/tasks",
            method="POST",
            payload={
                "prompt": "Validation test",
                "mode": "quick",
                "chapters": 1,
                "confirm_outline": True,
            },
        )
        tid = created["task_id"]
        _poll_task_until(base_url, tid, lambda s: s["state"]["node"] == "Planner")

        # Editing outline before awaiting_outline -> 409 task_state_conflict
        st_early, _, d_early = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid}/outline",
            method="POST",
            payload={"plot_outline": "Premature"},
        )
        assert st_early == 409
        assert d_early["code"] == "task_state_conflict"

        # Inline override on approve-outline before awaiting_outline -> 409 task_state_conflict
        st_app_early, _, d_app_early = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid}/approve-outline",
            method="POST",
            payload={"chapter_beats": ["Chapter 1: Premature"]},
        )
        assert st_app_early == 409
        assert d_app_early["code"] == "task_state_conflict"

        # Release to reach awaiting_outline
        allow_finish.set()
        _poll_task_until(base_url, tid, lambda s: s["status"] == "awaiting_outline")

        # Bad types / blank payload -> 400
        for endpoint in ("outline", "approve-outline"):
            for bad_payload in (
                {"plot_outline": 123},
                {"chapter_beats": "not-a-list"},
                {"chapter_beats": ["ok", 456]},
            ):
                bs, _, bdata = _http_json(
                    f"{base_url}/api/storyagents/tasks/{tid}/{endpoint}",
                    method="POST",
                    payload=bad_payload,
                )
                assert bs == 400, f"{endpoint} {bad_payload} -> {bs}"
                assert "error" in bdata

        empty_s, _, empty_d = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid}/outline",
            method="POST",
            payload={"plot_outline": "   ", "chapter_beats": ["   "]},
        )
        assert empty_s == 400
        assert "error" in empty_d

        # Approve and let task complete
        _http_json(f"{base_url}/api/storyagents/tasks/{tid}/approve-outline", method="POST", payload={})
        completed = _poll_task_until(base_url, tid, lambda s: s["status"] == "completed")

        # Editing outline on completed task -> 409 task_state_conflict
        st_done, _, d_done = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid}/outline",
            method="POST",
            payload={"plot_outline": "Too late"},
        )
        assert st_done == 409
        assert d_done["code"] == "task_state_conflict"

        # approve-outline on terminal task (completed and failed) is a no-op
        task_obj = server.task_registry.get(tid)
        assert task_obj is not None
        before_updated = task_obj.updated_at
        noop_s, _, noop_d = _http_json(
            f"{base_url}/api/storyagents/tasks/{tid}/approve-outline",
            method="POST",
            payload={"plot_outline": "Ignored on terminal"},
        )
        assert noop_s == 200
        assert noop_d["status"] == "completed"
        assert noop_d["updated_at"] == before_updated
        assert noop_d["state"]["plot_outline"] == completed["state"]["plot_outline"]

        failed_task = server.task_registry.create({"chapters": 1})
        failed_task.status = "failed"
        failed_task.updated_at = 9876.5
        fs, _, fd = _http_json(
            f"{base_url}/api/storyagents/tasks/{failed_task.task_id}/approve-outline",
            method="POST",
            payload={},
        )
        assert fs == 200
        assert fd["status"] == "failed"
        assert fd["updated_at"] == 9876.5


# ---------------------------------------------------------------------------
# 4. Server-enforced chapter locking
# ---------------------------------------------------------------------------


def test_http_chapter_lock_persistence_listing_and_validation(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (server, base_url, results_dir, addr):
        story_id = "1700000100_lock_story"
        _write_story(results_dir, story_id, _sample_3ch_story())
        encoded = quote(story_id)

        # Lock Ch0
        ls, _, ldata = _http_json(
            f"{base_url}/api/storyagents/stories/{encoded}/chapters/0/lock",
            method="POST",
            payload={"locked": True},
        )
        assert ls == 200
        assert ldata["locked"] is True
        assert ldata["locked_chapters"] == [0]

        # Persisted on GET /stories/<id> and locked_count in GET /stories
        gs, _, gdata = _http_json(f"{base_url}/api/storyagents/stories/{encoded}")
        assert gs == 200
        assert gdata["locked_chapters"] == [0]

        list_s, _, listed = _http_json(f"{base_url}/api/storyagents/stories")
        assert list_s == 200
        item = next(row for row in listed if row["id"] == story_id)
        assert item["locked_count"] == 1

        # Validation errors on lock endpoint
        for bad_payload in ({}, {"locked": "true"}, {"locked": 1}, {"locked": 0}, {"locked": None}):
            bs, _, _ = _http_json(
                f"{base_url}/api/storyagents/stories/{encoded}/chapters/0/lock",
                method="POST",
                payload=bad_payload,
            )
            assert bs == 400

        for bad_idx in ("-1", "abc", "3", "99"):
            bs, _, _ = _http_json(
                f"{base_url}/api/storyagents/stories/{encoded}/chapters/{bad_idx}/lock",
                method="POST",
                payload={"locked": True},
            )
            assert bs == 400

        # Traversal / invalid story_id
        for bad_id in ("%2E%2E", "CON", "C:evil"):
            ts, thdrs, tbody = _raw_http_request(
                addr,
                "POST",
                f"/api/storyagents/stories/{bad_id}/chapters/0/lock",
                headers={"Content-Type": "application/json", "Content-Length": "15"},
                body=b'{"locked": true}',
            )
            assert ts == 400
            assert thdrs.get("content-type", "").startswith("application/json")
            assert "error" in json.loads(tbody.decode("utf-8"))

        # Version conflict
        cs, _, cdata = _http_json(
            f"{base_url}/api/storyagents/stories/{encoded}/chapters/1/lock",
            method="POST",
            payload={"locked": True, "expected_updated_at": "stale-ts"},
        )
        assert cs == 409
        assert cdata["code"] == "version_conflict"

        cs2, _, cdata2 = _http_json(
            f"{base_url}/api/storyagents/stories/{encoded}/chapters/1/lock",
            method="POST",
            payload={"locked": True, "expected_chapter_count": 2},
        )
        assert cs2 == 409
        assert cdata2["code"] == "version_conflict"

        # Write lease busy -> 409 story_locked
        assert server.task_registry.try_acquire_story_write(story_id, "continue") is None
        try:
            busy_s, _, busy_d = _http_json(
                f"{base_url}/api/storyagents/stories/{encoded}/chapters/1/lock",
                method="POST",
                payload={"locked": True},
            )
            assert busy_s == 409
            assert busy_d["code"] == "story_locked"
        finally:
            server.task_registry.release_story_write(story_id)

        # Unlock Ch0
        us, _, udata = _http_json(
            f"{base_url}/api/storyagents/stories/{encoded}/chapters/0/lock",
            method="POST",
            payload={"locked": False},
        )
        assert us == 200
        assert udata["locked"] is False
        assert udata["locked_chapters"] == []

        _, _, listed_after = _http_json(f"{base_url}/api/storyagents/stories")
        assert next(row for row in listed_after if row["id"] == story_id)["locked_count"] == 0


def test_http_locked_chapter_blocks_all_mutations_and_unlock_restores_access(tmp_path, monkeypatch):
    editor_called = {"count": 0}
    rewriter_called = {"count": 0}

    monkeypatch.setattr(
        models_module,
        "create_chat_model",
        lambda **kwargs: object(),
    )

    def _fake_create_editor(_model):
        def _edit(text, action="rewrite", context="", instruction=""):
            editor_called["count"] += 1
            return {"edited_text": f"Edited: {text}", "changes_summary": "ok"}

        return _edit

    def _fake_create_rewriter(_model):
        def _rewrite(**kwargs):
            rewriter_called["count"] += 1
            return {
                "rewritten_text": "Rewritten prose.",
                "changes_summary": "ok",
                "chapter_summary": "Sum.",
            }

        return _rewrite

    monkeypatch.setattr(editor_module, "create_editor", _fake_create_editor)
    monkeypatch.setattr(editor_module, "create_chapter_rewriter", _fake_create_rewriter)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000101_locked_mutations"
        story = _sample_3ch_story(
            locked_chapters=[0],
            chapter_previous_versions={
                "0": {
                    "text": "Previous Ch0 text.",
                    "summary": "Previous Ch0 summary.",
                    "saved_at": "2026-12-01 09:00:00",
                    "source": "edit",
                }
            },
        )
        _write_story(results_dir, story_id, story)
        encoded = quote(story_id)
        story_url = f"{base_url}/api/storyagents/stories/{encoded}"

        # 1) POST /edit with story_id + chapter_index=0 -> 409 chapter_locked, editor LLM NOT called
        es, _, edata = _http_json(
            f"{base_url}/api/storyagents/edit",
            method="POST",
            payload={
                "text": story["chapters"][0],
                "action": "polish",
                "story_id": story_id,
                "chapter_index": 0,
            },
        )
        assert es == 409
        assert edata["code"] == "chapter_locked"
        assert editor_called["count"] == 0

        # 2) POST .../chapters/0/rewrite -> 409 chapter_locked, rewriter LLM NOT called
        rs, _, rdata = _http_json(
            f"{story_url}/chapters/0/rewrite",
            method="POST",
            payload={"instruction": "Tighten prose"},
        )
        assert rs == 409
        assert rdata["code"] == "chapter_locked"
        assert rewriter_called["count"] == 0

        # 3) POST .../chapters/0/rewrite/accept -> 409 chapter_locked
        as_, _, adata = _http_json(
            f"{story_url}/chapters/0/rewrite/accept",
            method="POST",
            payload={"rewritten_text": "Attempted override."},
        )
        assert as_ == 409
        assert adata["code"] == "chapter_locked"

        # 4) POST .../chapters/0/rollback -> 409 chapter_locked
        rbs, _, rbdata = _http_json(
            f"{story_url}/chapters/0/rollback",
            method="POST",
            payload={},
        )
        assert rbs == 409
        assert rbdata["code"] == "chapter_locked"

        # 5) PATCH changing Ch0 text -> 409 chapter_locked
        ps1, _, pd1 = _http_json(
            story_url,
            method="PATCH",
            payload={"chapters": ["Modified Ch0!", story["chapters"][1], story["chapters"][2]]},
        )
        assert ps1 == 409
        assert pd1["code"] == "chapter_locked"

        # 6) PATCH truncating chapters (lock Ch2, try to truncate to 2 chapters) -> 409 chapter_locked
        _http_json(f"{story_url}/chapters/2/lock", method="POST", payload={"locked": True})
        ps_trunc, _, pd_trunc = _http_json(
            story_url,
            method="PATCH",
            payload={"chapters": [story["chapters"][0], story["chapters"][1]]},
        )
        assert ps_trunc == 409
        assert pd_trunc["code"] == "chapter_locked"
        assert pd_trunc["chapter_index"] == 2

        # 7) PATCH altering current_chapter_draft while last chapter (Ch2) is locked -> 409 chapter_locked
        ps_draft, _, pd_draft = _http_json(
            story_url,
            method="PATCH",
            payload={"current_chapter_draft": "Drifted last chapter draft."},
        )
        assert ps_draft == 409
        assert pd_draft["code"] == "chapter_locked"
        assert pd_draft["chapter_index"] == 2

        # Unlock Ch2 so only Ch0 remains locked
        _http_json(f"{story_url}/chapters/2/lock", method="POST", payload={"locked": False})

        # 8) PATCH altering Ch0 summary -> 409 chapter_locked
        ps_sum, _, pd_sum = _http_json(
            story_url,
            method="PATCH",
            payload={
                "chapter_summaries": [
                    "Altered Ch0 summary!",
                    story["chapter_summaries"][1],
                    story["chapter_summaries"][2],
                ]
            },
        )
        assert ps_sum == 409
        assert pd_sum["code"] == "chapter_locked"

        # 9) PATCH sending mismatched final_manuscript (without chapters) -> 409 chapter_locked
        ps_ms, _, pd_ms = _http_json(
            story_url,
            method="PATCH",
            payload={"final_manuscript": "# Chapter 1\n\nTampered manuscript"},
        )
        assert ps_ms == 409
        assert pd_ms["code"] == "chapter_locked"

        # 10) PATCH sending protected fields -> 400 protected_field
        for protected_key in ("locked_chapters", "chapter_previous_versions"):
            prot_s, _, prot_d = _http_json(
                story_url,
                method="PATCH",
                payload={protected_key: [] if protected_key == "locked_chapters" else {}},
            )
            assert prot_s == 400
            assert prot_d["code"] == "protected_field"

        # 11) PATCH changing unlocked Ch1 while keeping Ch0 verbatim succeeds
        ps_ok, _, pd_ok = _http_json(
            story_url,
            method="PATCH",
            payload={"chapters": [story["chapters"][0], "Updated unlocked Ch1.", story["chapters"][2]]},
        )
        assert ps_ok == 200
        assert pd_ok["chapters"][0] == story["chapters"][0]
        assert pd_ok["chapters"][1] == "Updated unlocked Ch1."

        # 12) Unlocking Ch0 allows mutation again (edit + PATCH)
        _http_json(f"{story_url}/chapters/0/lock", method="POST", payload={"locked": False})
        es_ok, _, edata_ok = _http_json(
            f"{base_url}/api/storyagents/edit",
            method="POST",
            payload={
                "text": story["chapters"][0],
                "action": "polish",
                "story_id": story_id,
                "chapter_index": 0,
            },
        )
        assert es_ok == 200
        assert edata_ok["edited_text"].startswith("Edited: ")
        assert editor_called["count"] == 1

        ps_unlocked, _, pd_unlocked = _http_json(
            story_url,
            method="PATCH",
            payload={"chapters": ["Unlocked Ch0 updated.", "Updated unlocked Ch1.", story["chapters"][2]]},
        )
        assert ps_unlocked == 200
        assert pd_unlocked["chapters"][0] == "Unlocked Ch0 updated."


# ---------------------------------------------------------------------------
# 5. Single-chapter rewrite preview & accept + roadmap acceptance scenario
# ---------------------------------------------------------------------------


def test_http_single_chapter_rewrite_preview_and_accept_e2e(tmp_path, monkeypatch):
    monkeypatch.setitem(
        server_module.DEFAULT_STORY_CONFIG,
        "backend_url",
        "https://pinned-server.example/v1",
    )
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "llm_provider", "deepseek")
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "quick_think_llm", "deepseek-chat")
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "output_language", "Chinese")

    captured_model_kwargs: list[dict] = []
    captured_rewriter_kwargs: list[dict] = []

    def _fake_create_chat_model(**kwargs):
        captured_model_kwargs.append(dict(kwargs))
        return object()

    def _fake_create_chapter_rewriter(_model):
        def _rewrite(**kwargs):
            captured_rewriter_kwargs.append(dict(kwargs))
            return {
                "rewritten_text": "Rewritten Chapter 2 prose with sharper stakes.",
                "changes_summary": "Heightened confrontation in the archive.",
                "chapter_summary": "Lin Zhou corners Old Chen in the archive.",
            }

        return _rewrite

    monkeypatch.setattr(models_module, "create_chat_model", _fake_create_chat_model)
    monkeypatch.setattr(editor_module, "create_chapter_rewriter", _fake_create_chapter_rewriter)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000200_rewrite_e2e"
        long_ch0 = ("P" * 120) + ("Q" * 500)
        story = _sample_3ch_story(
            chapters=[
                long_ch0,
                "Original Ch2 text.",
                "Original Ch3 text untouched.",
            ],
            locked_chapters=[0],
        )
        story_path = _write_story(results_dir, story_id, story)
        story_url = f"{base_url}/api/storyagents/stories/{quote(story_id)}"
        disk_before = story_path.read_bytes()

        # Blank / invalid instruction -> 400
        for bad_payload in ({}, {"instruction": "   "}, {"instruction": 123}):
            bs, _, _ = _http_json(f"{story_url}/chapters/1/rewrite", method="POST", payload=bad_payload)
            assert bs == 400

        # Rewrite Ch1 while Ch0 is locked -> preview only
        rs, _, preview = _http_json(
            f"{story_url}/chapters/1/rewrite",
            method="POST",
            payload={"instruction": "  Make Old Chen more suspicious.  ", "backend_url": "https://evil.example"},
        )
        assert rs == 200
        assert preview["id"] == story_id
        assert preview["chapter_index"] == 1
        assert preview["original_text"] == "Original Ch2 text."
        assert preview["rewritten_text"] == "Rewritten Chapter 2 prose with sharper stakes."
        assert preview["changes_summary"] == "Heightened confrontation in the archive."
        assert preview["chapter_summary"] == "Lin Zhou corners Old Chen in the archive."
        assert preview["affects_later_chapters"] is True
        assert preview["later_chapter_count"] == 1
        assert preview["base_updated_at"] == story["_updated_at"]
        assert preview["base_chapter_count"] == 3

        # Disk file is completely unchanged before accept
        assert story_path.read_bytes() == disk_before

        # Verify model & rewriter arguments
        assert len(captured_model_kwargs) == 1
        assert captured_model_kwargs[0]["base_url"] == "https://pinned-server.example/v1"
        assert len(captured_rewriter_kwargs) == 1
        rw_args = captured_rewriter_kwargs[0]
        assert rw_args["chapter_index"] == 2
        assert rw_args["total_chapters"] == 3
        assert rw_args["original_chapter"] == "Original Ch2 text."
        assert rw_args["instruction"] == "Make Old Chen more suspicious."
        assert rw_args["prior_summaries"] == [story["chapter_summaries"][0]]
        assert rw_args["previous_chapter_ending"] == long_ch0[-500:]
        assert len(rw_args["previous_chapter_ending"]) == 500
        assert rw_args["current_beat"] == story["chapter_beats"][1]
        assert rw_args["style_reference"] == story["style_reference"]
        assert rw_args["continuity_notes"] == story["continuity_notes"]
        expected_guidance = server_module.get_author_style_guidance("yu_hua")
        assert expected_guidance
        assert rw_args["author_style"] == expected_guidance
        assert rw_args["author_style"] != "yu_hua"

        # Optimistic concurrency check on accept
        cs, _, cdata = _http_json(
            f"{story_url}/chapters/1/rewrite/accept",
            method="POST",
            payload={
                "rewritten_text": preview["rewritten_text"],
                "chapter_summary": preview["chapter_summary"],
                "expected_updated_at": "wrong-timestamp",
            },
        )
        assert cs == 409
        assert cdata["code"] == "version_conflict"
        assert story_path.read_bytes() == disk_before

        # Accept rewrite with matching optimistic concurrency token
        as_, _, accepted = _http_json(
            f"{story_url}/chapters/1/rewrite/accept",
            method="POST",
            payload={
                "rewritten_text": preview["rewritten_text"],
                "chapter_summary": preview["chapter_summary"],
                "expected_updated_at": preview["base_updated_at"],
                "expected_chapter_count": 3,
            },
        )
        assert as_ == 200
        assert accepted["rewritten_chapter_index"] == 1
        assert accepted["affects_later_chapters"] is True
        assert accepted["chapters"][0] == long_ch0
        assert accepted["chapters"][1] == "Rewritten Chapter 2 prose with sharper stakes."
        assert accepted["chapters"][2] == "Original Ch3 text untouched."
        assert accepted["chapter_summaries"][0] == story["chapter_summaries"][0]
        assert accepted["chapter_summaries"][1] == "Lin Zhou corners Old Chen in the archive."
        assert accepted["chapter_summaries"][2] == story["chapter_summaries"][2]
        assert accepted["final_manuscript"] == render_manuscript(accepted["chapters"])
        assert accepted["chapter_previous_versions"]["1"] == {
            "text": "Original Ch2 text.",
            "summary": story["chapter_summaries"][1],
            "saved_at": story["_updated_at"],
            "source": "rewrite",
        }

        persisted = json.loads(story_path.read_text(encoding="utf-8"))
        assert persisted["chapters"] == accepted["chapters"]
        assert persisted["chapter_previous_versions"]["1"]["source"] == "rewrite"


@pytest.mark.parametrize("failure_mode", ["exception", "blank"])
def test_http_chapter_rewrite_failure_returns_500_and_leaves_disk_untouched(
    tmp_path,
    monkeypatch,
    failure_mode,
):
    monkeypatch.setattr(models_module, "create_chat_model", lambda **kwargs: object())

    def _failing_rewriter(_model):
        def _rewrite(**kwargs):
            if failure_mode == "exception":
                raise RuntimeError("LLM connection timeout")
            return {"rewritten_text": "   \n ", "changes_summary": "", "chapter_summary": ""}

        return _rewrite

    monkeypatch.setattr(editor_module, "create_chapter_rewriter", _failing_rewriter)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = f"1700000201_rewrite_fail_{failure_mode}"
        story_path = _write_story(results_dir, story_id, _sample_3ch_story())
        before_bytes = story_path.read_bytes()

        status, hdrs, data = _http_json(
            f"{base_url}/api/storyagents/stories/{quote(story_id)}/chapters/1/rewrite",
            method="POST",
            payload={"instruction": "Rewrite chapter 2"},
        )
        assert status == 500
        assert hdrs.get("content-type", "").startswith("application/json")
        assert isinstance(data, dict) and "error" in data
        assert story_path.read_bytes() == before_bytes


# ---------------------------------------------------------------------------
# 6. Single-chapter version tracking & rollback + continuation preservation
# ---------------------------------------------------------------------------


def test_http_patch_snapshot_and_chapter_rollback(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000300_rollback_test"
        story = _sample_3ch_story()
        story_path = _write_story(results_dir, story_id, story)
        story_url = f"{base_url}/api/storyagents/stories/{quote(story_id)}"

        # PATCH changing only Ch1 snapshots Ch1 ("edit") and leaves Ch0/Ch2 unsnapshotted
        ps, _, patched = _http_json(
            story_url,
            method="PATCH",
            payload={
                "chapters": [
                    story["chapters"][0],
                    "Manually edited chapter 2 text.",
                    story["chapters"][2],
                ]
            },
        )
        assert ps == 200
        assert list(patched["chapter_previous_versions"].keys()) == ["1"]
        assert patched["chapter_previous_versions"]["1"] == {
            "text": story["chapters"][1],
            "summary": story["chapter_summaries"][1],
            "saved_at": story["_updated_at"],
            "source": "edit",
        }

        # Rollback Ch1 restores Ch1 text, Ch1 summary, final_manuscript, pops key "1", preserves Ch0 & Ch2
        rbs, _, rolled = _http_json(f"{story_url}/chapters/1/rollback", method="POST", payload={})
        assert rbs == 200
        assert rolled["rolled_back_chapter_index"] == 1
        assert rolled["chapters"] == story["chapters"]
        assert rolled["chapter_summaries"] == story["chapter_summaries"]
        assert rolled["final_manuscript"] == render_manuscript(story["chapters"])
        assert rolled["chapter_previous_versions"] == {}

        persisted = json.loads(story_path.read_text(encoding="utf-8"))
        assert persisted["chapters"] == story["chapters"]
        assert persisted["chapter_previous_versions"] == {}

        # Second rollback returns 404 no_previous_version
        rbs2, _, rb_err = _http_json(f"{story_url}/chapters/1/rollback", method="POST", payload={})
        assert rbs2 == 404
        assert rb_err["code"] == "no_previous_version"


def test_merge_story_payloads_and_continue_preserve_v21_metadata(tmp_path, monkeypatch):
    # Direct unit test of merge_story_payloads
    existing = _sample_3ch_story(
        locked_chapters=[0, 2],
        chapter_previous_versions={
            "1": {
                "text": "Old Ch2",
                "summary": "Old Ch2 sum",
                "saved_at": "2026-12-01 09:00:00",
                "source": "rewrite",
            }
        },
    )
    generated = {
        "chapters": ["Chapter four.", "Chapter five."],
        "chapter_summaries": ["Summary four.", "Summary five."],
        "chapter_beats": ["Chapter 4: Beat 4", "Chapter 5: Beat 5"],
        "plot_outline": "## Chapter Beats\n### Chapter 4: Beat 4\n### Chapter 5: Beat 5",
        "continuity_notes": "New continuity detail.",
        "showrunner_status": "Complete",
    }
    merged = merge_story_payloads(existing, generated)
    assert merged["locked_chapters"] == [0, 2]
    assert merged["chapter_previous_versions"] == existing["chapter_previous_versions"]
    assert merged["chapter_beats"] == existing["chapter_beats"] + generated["chapter_beats"]
    assert len(merged["chapters"]) == 5

    # HTTP /continue end-to-end preserves locked_chapters, chapter_previous_versions, aligns chapter_beats
    class _ContinueGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1, get_outline_override=None):
            new_chapters = [f"Continued chapter {i}." for i in range(4, 4 + target_chapters)]
            new_beats = [f"Chapter {i}: Continued Beat {i}" for i in range(4, 4 + target_chapters)]
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "story_title": "雾港来电",
                    "plot_outline": "## Chapter Beats\n### Chapter 4: Continued Beat 4",
                    "chapter_beats": new_beats,
                    "current_chapter_index": target_chapters,
                    "current_chapter_draft": new_chapters[-1],
                    "chapters": new_chapters,
                    "chapter_summaries": [f"Continued summary {i}" for i in range(target_chapters)],
                    "continuity_notes": "Keep the brass key warm to the touch.\n\nNew clue.",
                    "showrunner_status": "Complete",
                    "final_manuscript": render_manuscript(new_chapters),
                    "target_chapters": target_chapters,
                },
            }
            yield {"event": "story_complete", "data": {"target_chapters": target_chapters}}

    with _running_server(tmp_path, monkeypatch, graph_factory=_ContinueGraph) as (_, base_url, results_dir, _):
        story_id = "1700000301_continue_preserve"
        story_path = _write_story(results_dir, story_id, existing)

        cs, _, events = _http_sse_events(
            f"{base_url}/api/storyagents/continue",
            {"story_id": story_id, "continue_chapters": 2},
        )
        assert cs == 200
        assert any(ev.get("event") == "story_saved" for ev in events)

        saved = json.loads(story_path.read_text(encoding="utf-8"))
        assert len(saved["chapters"]) == 5
        assert saved["locked_chapters"] == [0, 2]
        assert saved["chapter_previous_versions"] == existing["chapter_previous_versions"]
        assert saved["chapter_beats"] == existing["chapter_beats"] + [
            "Chapter 4: Continued Beat 4",
            "Chapter 5: Continued Beat 5",
        ]


# ---------------------------------------------------------------------------
# 7. Malformed subroutes return 400 JSON
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "target,body",
    [
        ("/api/storyagents/stories/valid_id/chapters/-1/lock", b'{"locked": true}'),
        ("/api/storyagents/stories/valid_id/chapters/abc/lock", b'{"locked": true}'),
        ("/api/storyagents/stories/valid_id/chapters/0/unknown", b"{}"),
        ("/api/storyagents/stories/%2E%2E/chapters/0/lock", b'{"locked": true}'),
        ("/api/storyagents/stories/..%2Fsecret/chapters/0/rewrite", b'{"instruction": "x"}'),
        ("/api/storyagents/stories/valid_id/chapters//lock", b'{"locked": true}'),
        ("/api/storyagents/stories/valid_id/chapters/0/rewrite/unknown", b"{}"),
    ],
)
def test_http_malformed_chapter_subroutes_return_400_json(tmp_path, monkeypatch, target, body):
    with _running_server(tmp_path, monkeypatch) as (_, _, results_dir, addr):
        _write_story(results_dir, "valid_id", _sample_3ch_story())
        status, resp_headers, resp_body = _raw_http_request(
            addr,
            "POST",
            target,
            headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
            body=body,
        )
        assert status == 400, f"{target} -> {status}"
        assert resp_headers.get("content-type", "").startswith("application/json")
        data = json.loads(resp_body.decode("utf-8"))
        assert isinstance(data, dict) and "error" in data


# ---------------------------------------------------------------------------
# 8. v2.1 review regression tests
# ---------------------------------------------------------------------------


def test_rewrite_chapter_prompt_labels_and_previous_ending_normalization(tmp_path, monkeypatch):
    prompt_ch1 = rewrite_chapter_prompt(
        chapter_index=1,
        total_chapters=3,
        original_chapter="Chapter 1 body.",
        instruction="Tighten opening.",
        previous_chapter_ending="",
        output_language="English",
    )
    assert "Chapter 1 of 3" in prompt_ch1
    assert "Previous chapter closing excerpt" not in prompt_ch1

    prompt_ch2 = rewrite_chapter_prompt(
        chapter_index=2,
        total_chapters=3,
        original_chapter="Chapter 2 body.",
        instruction="Sharpen confrontation.",
        previous_chapter_ending="Final line of chapter one.",
        output_language="English",
    )
    assert "Chapter 2 of 3" in prompt_ch2
    assert "verbatim ending of Chapter 1" in prompt_ch2

    # Server normalizes Ch0 (strips heading) BEFORE slicing last 500 chars
    captured_rewriter_kwargs: list[dict] = []
    monkeypatch.setattr(models_module, "create_chat_model", lambda **kwargs: object())

    def _fake_rewriter(_model):
        def _rewrite(**kwargs):
            captured_rewriter_kwargs.append(dict(kwargs))
            return {
                "rewritten_text": "Rewritten Ch2.",
                "changes_summary": "Updated.",
                "chapter_summary": "Ch2 sum.",
            }

        return _rewrite

    monkeypatch.setattr(editor_module, "create_chapter_rewriter", _fake_rewriter)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        # Case A: heading + 490 chars -> raw > 500, normalized == 490 without heading
        body_490 = "B" * 490
        story_a_id = "1700000400_ending_norm_490"
        _write_story(
            results_dir,
            story_a_id,
            _sample_3ch_story(
                chapters=["# Chapter 1\n\n" + body_490, "Ch2 body.", "Ch3 body."],
                _author_style="yu_hua",
            ),
        )
        s_a, _, _ = _http_json(
            f"{base_url}/api/storyagents/stories/{quote(story_a_id)}/chapters/1/rewrite",
            method="POST",
            payload={"instruction": "Tighten Ch2."},
        )
        assert s_a == 200
        ending_a = captured_rewriter_kwargs[0]["previous_chapter_ending"]
        assert "Chapter 1" not in ending_a
        assert ending_a == body_490
        assert len(ending_a) <= 500
        assert captured_rewriter_kwargs[0]["author_style"] == server_module.get_author_style_guidance("yu_hua")

        # Case B: heading + >500 chars -> normalized then sliced to last 500 chars without heading
        body_tail = ("A" * 120) + ("Z" * 500)
        story_b_id = "1700000401_ending_norm_long"
        _write_story(
            results_dir,
            story_b_id,
            _sample_3ch_story(
                chapters=["# Chapter 1\n\n" + body_tail, "Ch2 body.", "Ch3 body."],
            ),
        )
        s_b, _, _ = _http_json(
            f"{base_url}/api/storyagents/stories/{quote(story_b_id)}/chapters/1/rewrite",
            method="POST",
            payload={"instruction": "Tighten Ch2."},
        )
        assert s_b == 200
        ending_b = captured_rewriter_kwargs[1]["previous_chapter_ending"]
        assert "Chapter 1" not in ending_b
        assert ending_b == "Z" * 500
        assert len(ending_b) == 500


def test_continue_preserves_positional_chapter_beats_for_legacy_stories(tmp_path, monkeypatch):
    assert normalize_chapter_beats(["", "  "], preserve_empty=True) == []

    # Direct unit checks for merge_story_payloads + _apply_story_metadata
    legacy_empty_beats = _sample_3ch_story(
        chapters=["Ch1 body.", "Ch2 body."],
        chapter_summaries=["Sum 1.", "Sum 2."],
        chapter_beats=[],
    )
    legacy_sparse_beats = _sample_3ch_story(
        chapters=["Ch1 body.", "Ch2 body."],
        chapter_summaries=["Sum 1.", "Sum 2."],
        chapter_beats=["", "Beat 2"],
    )
    generated = {
        "chapters": ["Ch3 body."],
        "chapter_summaries": ["Sum 3."],
        "chapter_beats": ["New beat 3"],
        "plot_outline": "## Chapter Beats\n### Chapter 3: New beat 3",
        "continuity_notes": "Keep the brass key warm to the touch.",
        "showrunner_status": "Complete",
    }

    merged_empty = merge_story_payloads(legacy_empty_beats, generated)
    assert merged_empty["chapter_beats"] == ["", "", "New beat 3"]
    meta_empty = server_module.StoryAgentsRequestHandler._apply_story_metadata(
        None,
        legacy_empty_beats,
        merged_empty,
    )
    assert meta_empty["chapter_beats"] == ["", "", "New beat 3"]

    merged_sparse = merge_story_payloads(legacy_sparse_beats, generated)
    assert merged_sparse["chapter_beats"] == ["", "Beat 2", "New beat 3"]
    meta_sparse = server_module.StoryAgentsRequestHandler._apply_story_metadata(
        None,
        legacy_sparse_beats,
        merged_sparse,
    )
    assert meta_sparse["chapter_beats"] == ["", "Beat 2", "New beat 3"]

    # End-to-end HTTP POST /api/storyagents/continue for both legacy cases
    class _SingleContinueGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1, get_outline_override=None):
            new_chapters = ["Ch3 continued."]
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "story_title": "雾港来电",
                    "plot_outline": "## Chapter Beats\n### Chapter 3: New beat 3",
                    "chapter_beats": ["New beat 3"],
                    "current_chapter_index": 1,
                    "current_chapter_draft": new_chapters[-1],
                    "chapters": new_chapters,
                    "chapter_summaries": ["Sum 3."],
                    "continuity_notes": "Keep the brass key warm to the touch.",
                    "showrunner_status": "Complete",
                    "final_manuscript": render_manuscript(new_chapters),
                    "target_chapters": target_chapters,
                },
            }
            yield {"event": "story_complete", "data": {"target_chapters": target_chapters}}

    with _running_server(tmp_path, monkeypatch, graph_factory=_SingleContinueGraph) as (_, base_url, results_dir, _):
        for story_id, existing_payload, expected_beats in (
            ("1700000410_legacy_empty_beats", legacy_empty_beats, ["", "", "New beat 3"]),
            ("1700000411_legacy_sparse_beats", legacy_sparse_beats, ["", "Beat 2", "New beat 3"]),
        ):
            story_path = _write_story(results_dir, story_id, existing_payload)
            status, _, events = _http_sse_events(
                f"{base_url}/api/storyagents/continue",
                {"story_id": story_id, "continue_chapters": 1},
            )
            assert status == 200
            assert any(ev.get("event") == "story_saved" for ev in events)
            saved = json.loads(story_path.read_text(encoding="utf-8"))
            assert len(saved["chapters"]) == 3
            assert saved["chapter_beats"] == expected_beats
            assert saved["chapter_beats"][2] == "New beat 3"


def test_http_edit_whitespace_story_id_and_input_validation_and_patch_snapshot_preservation(
    tmp_path,
    monkeypatch,
):
    editor_calls = {"count": 0}
    monkeypatch.setattr(models_module, "create_chat_model", lambda **kwargs: object())

    def _counting_editor(_model):
        def _edit(*args, **kwargs):
            editor_calls["count"] += 1
            return {"edited_text": "edited", "changes_summary": "ok"}

        return _edit

    monkeypatch.setattr(editor_module, "create_editor", _counting_editor)

    # Direct unit verification of _parse_chapter_index for leading-zero and non-ASCII digits
    for bad_idx in ("01", "00", "٠", "０"):
        with pytest.raises(ValueError):
            server_module.StoryAgentsRequestHandler._parse_chapter_index(None, bad_idx)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        # 1) POST /api/storyagents/edit with whitespace-only story_id returns 400 JSON without calling editor
        es, ehdrs, edata = _http_json(
            f"{base_url}/api/storyagents/edit",
            method="POST",
            payload={
                "text": "Some prose to polish.",
                "action": "polish",
                "story_id": "   ",
                "chapter_index": 0,
            },
        )
        assert es == 400
        assert ehdrs.get("content-type", "").startswith("application/json")
        assert "error" in edata
        assert editor_calls["count"] == 0

        # Prepare story with existing snapshots on Ch0 and Ch2
        story_id = "1700000420_validation_and_snapshots"
        existing_snapshots = {
            "0": {
                "text": "Original Ch0 v1.",
                "summary": "Sum 0 v1.",
                "saved_at": "2026-12-01 08:00:00",
                "source": "edit",
            },
            "2": {
                "text": "Original Ch2 v1.",
                "summary": "Sum 2 v1.",
                "saved_at": "2026-12-01 08:30:00",
                "source": "rewrite",
            },
        }
        story = _sample_3ch_story(chapter_previous_versions=existing_snapshots)
        story_path = _write_story(results_dir, story_id, story)
        encoded = quote(story_id)
        story_url = f"{base_url}/api/storyagents/stories/{encoded}"

        # 2) HTTP _parse_chapter_index invalid indices return 400 JSON
        for bad_idx in ("01", "00", "٠", "０"):
            ls, lhdrs, ldata = _http_json(
                f"{story_url}/chapters/{quote(bad_idx)}/lock",
                method="POST",
                payload={"locked": True},
            )
            assert ls == 400, f"bad_idx={bad_idx!r} -> {ls}"
            assert lhdrs.get("content-type", "").startswith("application/json")
            assert "error" in ldata

        # 3) expected_chapter_count as numeric string "3" returns 400 JSON
        ps_bad, phdrs, pdata_bad = _http_json(
            story_url,
            method="PATCH",
            payload={
                "story_title": "Should fail validation",
                "expected_chapter_count": "3",
            },
        )
        assert ps_bad == 400
        assert phdrs.get("content-type", "").startswith("application/json")
        assert "error" in pdata_bad

        # 4) PATCH changing Ch1 preserves existing snapshots for untouched Ch0 and Ch2
        ps_ok, _, patched = _http_json(
            story_url,
            method="PATCH",
            payload={
                "chapters": [
                    story["chapters"][0],
                    "Updated Ch1 text.",
                    story["chapters"][2],
                ]
            },
        )
        assert ps_ok == 200
        assert patched["chapter_previous_versions"]["0"] == existing_snapshots["0"]
        assert patched["chapter_previous_versions"]["2"] == existing_snapshots["2"]
        assert patched["chapter_previous_versions"]["1"] == {
            "text": story["chapters"][1],
            "summary": story["chapter_summaries"][1],
            "saved_at": story["_updated_at"],
            "source": "edit",
        }
        persisted = json.loads(story_path.read_text(encoding="utf-8"))
        assert persisted["chapter_previous_versions"] == patched["chapter_previous_versions"]
