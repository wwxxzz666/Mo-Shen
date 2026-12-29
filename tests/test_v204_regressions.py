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

import storyagents.default_config as default_config_module
import storyagents.orchestration.editor as editor_module
import storyagents.orchestration.models as models_module
import storyagents.orchestration.prompts as prompts_module
import storyagents.orchestration.roles as roles_module
import storyagents.server as server_module
from storyagents.server import (
    StoryAgentsRequestHandler,
    StoryTask,
    StoryTaskRegistry,
    _resolve_mode,
    _sanitize_story_title,
    build_request_overrides,
    create_server,
    validate_continuation_request,
    validate_story_id,
    validate_workshop_request,
)


def _base_config() -> dict:
    return {
        "results_dir": "stories",
        "llm_provider": "deepseek",
        "deep_think_llm": "deepseek-chat",
        "quick_think_llm": "deepseek-chat",
        "backend_url": None,
        "deepseek_reasoning_effort": None,
        "deepseek_thinking_enabled": False,
        "output_language": "Chinese",
        "target_chapters": 3,
        "max_revision_rounds": 2,
        "target_chapter_length": 1500,
        "max_recur_limit": 80,
        "workflow_mode": "quick",
        "author_style": "",
        "author_style_label": "",
        "author_style_guidance": "",
        "style_reference": "",
        "fast_mode": True,
    }


def _clear_storyagents_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_var in default_config_module._ENV_OVERRIDES:
        monkeypatch.delenv(env_var, raising=False)


class _SimpleFakeGraph:
    def __init__(self, config):
        self.config = config

    def generate_story(self, prompt, target_chapters=1):
        chapters = [f"Chapter {idx} prose." for idx in range(1, target_chapters + 1)]
        manuscript = "\n\n".join(
            f"# Chapter {idx}\n\n{text}" for idx, text in enumerate(chapters, start=1)
        )
        state = {
            "story_title": "雾港来电",
            "story_brief": f"Brief: {prompt}",
            "story_bible": "Harbor rules.",
            "character_sheets": "Lin Zhou.",
            "plot_outline": "Outline.",
            "current_chapter_draft": chapters[-1],
            "chapters": chapters,
            "chapter_summaries": [f"Summary {idx}" for idx in range(1, target_chapters + 1)],
            "continuity_notes": "Keep the brass key.",
            "showrunner_status": "Complete",
            "target_chapter_length": self.config.get("target_chapter_length", 1500),
        }
        return state, manuscript

    def generate_story_stream(self, prompt, target_chapters=1):
        chapters = [f"Stream chapter {idx}." for idx in range(1, target_chapters + 1)]
        manuscript = "\n\n".join(
            f"# Chapter {idx}\n\n{text}" for idx, text in enumerate(chapters, start=1)
        )
        yield {
            "event": "node_complete",
            "data": {
                "node": "Showrunner",
                "story_title": "雾港来电",
                "story_brief": f"Brief: {prompt}",
                "story_bible": "Harbor rules.",
                "character_sheets": "Lin Zhou.",
                "plot_outline": "Outline.",
                "current_chapter_index": target_chapters,
                "current_chapter_draft": chapters[-1],
                "chapters": chapters,
                "chapter_summaries": [f"Summary {idx}" for idx in range(1, target_chapters + 1)],
                "continuity_notes": "Keep the brass key.",
                "showrunner_status": "Complete",
                "final_manuscript": manuscript,
                "target_chapters": target_chapters,
                "target_chapter_length": self.config.get("target_chapter_length", 1500),
            },
        }
        yield {
            "event": "story_complete",
            "data": {"target_chapters": target_chapters},
        }


@contextmanager
def _running_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    graph_factory=None,
    h5_dir: Path | None = None,
):
    results_dir = tmp_path / "stories"
    results_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(
        server_module.DEFAULT_STORY_CONFIG,
        "results_dir",
        str(results_dir),
    )
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=graph_factory or _SimpleFakeGraph,
        h5_dir=h5_dir,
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
    headers = {}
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


def _http_sse_events(
    url: str,
    payload: dict,
    *,
    request_timeout: float = 5.0,
) -> tuple[int, dict[str, str], list[dict]]:
    """POST JSON to an SSE endpoint and read cleanly to EOF."""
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


def _write_story(results_dir: Path, story_id: str, data: dict, *, bom: bool = False) -> Path:
    path = results_dir / f"{story_id}.json"
    text = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8-sig" if bom else "utf-8")
    return path


def _sample_story(**overrides) -> dict:
    base = {
        "story_title": "雾港来电",
        "story_brief": "Brief",
        "story_bible": "Original world bible",
        "character_sheets": "Original cast",
        "plot_outline": "Chapter 1 outline",
        "current_chapter_draft": "Chapter 1 text.",
        "chapters": ["Chapter 1 text."],
        "chapter_summaries": ["Summary 1."],
        "continuity_notes": "Keep the brass key.",
        "showrunner_status": "Complete",
        "final_manuscript": "# Chapter 1\n\nChapter 1 text.",
        "target_chapter_length": 2100,
        "_target_chapter_length": 2100,
        "_workflow_mode": "quick",
        "_continuation_count": 0,
        "_prompt": "A harbor mystery",
        "_genre": "悬疑",
        "_author_style": "",
        "_style_reference": "",
        "style_reference": "",
        "_created_at": "2026-12-01 10:00:00",
        "_updated_at": "2026-12-01 10:00:00.000001",
    }
    base.update(overrides)
    return base


# 1. default_config._apply_env_overrides
def test_apply_env_overrides_fast_mode_false_selects_deep(monkeypatch):
    _clear_storyagents_env(monkeypatch)
    monkeypatch.setenv("STORYAGENTS_FAST_MODE", "false")

    cfg = default_config_module._apply_env_overrides(_base_config())

    assert cfg["workflow_mode"] == "deep"
    assert cfg["fast_mode"] is False
    assert cfg["max_revision_rounds"] >= 3


def test_apply_env_overrides_explicit_workflow_mode_wins(monkeypatch):
    _clear_storyagents_env(monkeypatch)
    monkeypatch.setenv("STORYAGENTS_FAST_MODE", "false")
    monkeypatch.setenv("STORYAGENTS_WORKFLOW_MODE", "standard")

    cfg = default_config_module._apply_env_overrides(_base_config())

    assert cfg["workflow_mode"] == "standard"
    assert cfg["fast_mode"] is False


@pytest.mark.parametrize("raw_chapters,expected_chapters", [("abc", 3), ("0", 1), ("   ", 3)])
def test_apply_env_overrides_invalid_numeric_env_does_not_crash(
    monkeypatch,
    raw_chapters,
    expected_chapters,
):
    _clear_storyagents_env(monkeypatch)
    monkeypatch.setenv("STORYAGENTS_TARGET_CHAPTERS", raw_chapters)
    monkeypatch.setenv("STORYAGENTS_TARGET_CHAPTER_LENGTH", "bad")

    cfg = default_config_module._apply_env_overrides(_base_config())

    assert cfg["target_chapters"] == expected_chapters
    assert cfg["target_chapter_length"] == default_config_module.DEFAULT_TARGET_CHAPTER_LENGTH


# 2. roles.is_fallback_approve & _apply_reviewer
@pytest.mark.parametrize(
    "text",
    [
        "APPROVE",
        "APPROVE.",
        "Approved: good pacing.",
        "canon approved",
    ],
)
def test_fallback_approve_accepts_affirmative_verdicts(text):
    assert roles_module.is_fallback_approve(text) is True
    result = roles_module._apply_reviewer(
        {"current_chapter_draft": "Some prose.", "revision_count": 1},
        None,
        text,
        {},
    )
    assert result["reviewer_verdict"] == "Approve"
    assert result["revision_count"] == 1


@pytest.mark.parametrize(
    "text",
    [
        "DO NOT APPROVE",
        "NOT APPROVED",
        "Don't approve yet",
        "DISAPPROVE",
        "UNAPPROVED",
        "cannot approve",
        "Non-approved",
        "non approved",
        "nonapproved",
    ],
)
def test_fallback_approve_rejects_negated_or_unapproved_verdicts(text):
    assert roles_module.is_fallback_approve(text) is False
    result = roles_module._apply_reviewer(
        {"current_chapter_draft": "Some prose.", "revision_count": 1},
        None,
        text,
        {},
    )
    assert result["reviewer_verdict"] == "Revise"
    assert result["revision_count"] == 2


# 3. editor.StoryEditor.edit_async
def test_editor_fallback_whitespace_raises_runtime_error(monkeypatch):
    calls = {"count": 0}

    class _FakeAgent:
        async def reply(self, msg, structured_schema=None):
            calls["count"] += 1
            if structured_schema is not None:
                raise RuntimeError("structured output failed")
            return SimpleNamespace(get_text_content=lambda: "   \n\t  ")

    editor = editor_module.StoryEditor(model=object())
    monkeypatch.setattr(editor, "_build_agent", lambda: _FakeAgent())

    with pytest.raises(RuntimeError, match=r"^Editor fallback returned empty text\.$"):
        asyncio.run(editor.edit_async("原文段落", action="polish"))

    assert calls["count"] == 2


# 4. models.create_chat_model
@pytest.mark.parametrize("effort", ["", "   "])
def test_deepseek_model_omits_blank_reasoning_effort(monkeypatch, effort):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    captured_params: dict = {}

    class _FakeDeepSeekCredential:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class _FakeDeepSeekChatModel:
        @staticmethod
        def Parameters(**kwargs):
            captured_params.update(kwargs)
            return kwargs

        def __init__(self, **kwargs):
            self.kwargs = kwargs

    import agentscope.credential as credential_module
    import agentscope.model as model_module

    monkeypatch.setattr(credential_module, "DeepSeekCredential", _FakeDeepSeekCredential)
    monkeypatch.setattr(model_module, "DeepSeekChatModel", _FakeDeepSeekChatModel)

    models_module.create_chat_model(
        "deepseek",
        "deepseek-chat",
        thinking_enabled=False,
        reasoning_effort=effort,
    )

    assert "reasoning_effort" not in captured_params
    assert captured_params["thinking_enable"] is False


# 5. prompts.format_recent_summaries
@pytest.mark.parametrize("limit", [0, -1])
def test_format_recent_summaries_non_positive_limit(limit):
    result = prompts_module.format_recent_summaries(["Ch1 summary", "Ch2 summary"], limit=limit)
    assert result == "No prior chapters yet."


# 6. server.py helpers
def test_build_request_overrides_ignores_results_dir_and_backend_url():
    overrides = build_request_overrides(
        {
            "provider": "deepseek",
            "results_dir": "/tmp/evil",
            "backend_url": "https://evil.example/v1",
        }
    )
    assert "results_dir" not in overrides
    assert "backend_url" not in overrides
    assert overrides["llm_provider"] == "deepseek"


def test_resolve_mode_consistency_and_continuation_limit():
    deep_payload = {"mode": "deep", "workflow_mode": "quick", "continue_chapters": 10}
    assert _resolve_mode(deep_payload) == "deep"
    assert validate_continuation_request(deep_payload, used_continuations=0) == ("deep", 10)
    assert build_request_overrides(deep_payload)["workflow_mode"] == "deep"

    quick_payload = {"mode": "quick", "workflow_mode": "deep", "continue_chapters": 10}
    assert _resolve_mode(quick_payload) == "quick"
    with pytest.raises(ValueError):
        validate_continuation_request(quick_payload, used_continuations=0)


@pytest.mark.parametrize("blank_length", [None, "   "])
def test_blank_chapter_length_and_chapters_fall_back_safely(blank_length):
    payload = {
        "mode": "quick",
        "chapters": "   ",
        "chapter_length": blank_length,
        "target_chapter_length": 2200,
    }
    mode, chapters, length = validate_workshop_request(payload)
    overrides = build_request_overrides(payload)

    assert mode == "quick"
    assert chapters == server_module.DEFAULT_STORY_CONFIG["target_chapters"]
    assert length == 2200
    assert "target_chapters" not in overrides
    assert overrides["target_chapter_length"] == 2200


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "   ",
        "..",
        ".",
        "trail.",
        "trail ",
        " lead",
        "a/b",
        "a\\b",
        "C:evil",
        "bad:stream",
        "CON",
        "NUL.txt",
        "COM1 .json",
        "bad\x00id",
    ],
)
def test_validate_story_id_rejects_unsafe_ids(bad_id):
    with pytest.raises(ValueError):
        validate_story_id(bad_id)


def test_validate_story_id_accepts_normal_ids():
    assert validate_story_id("1700000001_雾港来电") == "1700000001_雾港来电"
    assert validate_story_id("1700000002_harbor-story") == "1700000002_harbor-story"


def test_sanitize_story_title_strips_truncates_and_prefixes_reserved():
    assert _sanitize_story_title("a:b\x00c\nd..e . ") == "abcd_e"
    truncated = _sanitize_story_title("甲" * 38 + " .  extra")
    assert truncated == "甲" * 38
    assert _sanitize_story_title("CON") == "story_CON"
    assert _sanitize_story_title("NUL.txt") == "story_NUL.txt"


def test_apply_story_metadata_chapter_length_precedence():
    existing = _sample_story(target_chapter_length=1800, _target_chapter_length=1900)

    patched = StoryAgentsRequestHandler._apply_story_metadata(
        None,
        existing,
        {"target_chapter_length": 2400},
        payload=None,
    )
    assert patched["target_chapter_length"] == 2400
    assert patched["_target_chapter_length"] == 2400

    for blank in (None, ""):
        from_private = StoryAgentsRequestHandler._apply_story_metadata(
            None,
            existing,
            {},
            payload={"chapter_length": blank},
        )
        assert from_private["target_chapter_length"] == 1900
        assert from_private["_target_chapter_length"] == 1900

        existing_public_only = _sample_story(target_chapter_length=1750, _target_chapter_length=None)
        from_public = StoryAgentsRequestHandler._apply_story_metadata(
            None,
            existing_public_only,
            {},
            payload={"chapter_length": blank},
        )
        assert from_public["target_chapter_length"] == 1750
        assert from_public["_target_chapter_length"] == 1750


@pytest.mark.parametrize(
    "payload",
    [
        {"workflow_mode": "deep"},
        {"mode": None, "workflow_mode": "deep"},
    ],
)
def test_workflow_mode_only_payload_resolves_and_persists_deep(payload):
    task = StoryTask("task-deep-mode", payload)
    assert task.snapshot()["workflow_mode"] == "deep"

    meta = StoryAgentsRequestHandler._apply_story_metadata(
        None,
        {},
        {},
        payload=payload,
    )
    assert meta["_workflow_mode"] == "deep"


# 7. server.py HTTP end-to-end tests
def test_http_invalid_story_ids_return_400_json(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, addr):
        valid_id = "1700000001_雾港来电"
        _write_story(results_dir, valid_id, _sample_story())

        encoded_ids = ["%2E%2E", "C:evil", "CON", "NUL.txt", "trail%20"]
        for method in ("GET", "PATCH", "DELETE"):
            for raw_id in encoded_ids:
                body = b"{}" if method == "PATCH" else b""
                hdrs = {"Content-Type": "application/json", "Content-Length": str(len(body))} if body else {}
                status, resp_headers, resp_body = _raw_http_request(
                    addr,
                    method,
                    f"/api/storyagents/stories/{raw_id}",
                    headers=hdrs,
                    body=body,
                )
                assert status == 400, f"{method} {raw_id} -> {status}"
                assert resp_headers.get("content-type", "").startswith("application/json")
                assert "error" in json.loads(resp_body.decode("utf-8"))

        for bad_id in ["%2E%2E", "C:evil", "CON", "NUL.txt", "trail ", f"{valid_id} "]:
            status, resp_headers, data = _http_json(
                f"{base_url}/api/storyagents/continue",
                method="POST",
                payload={"story_id": bad_id, "continue_chapters": 1},
            )
            assert status == 400, f"continue {bad_id!r} -> {status}"
            assert resp_headers.get("content-type", "").startswith("application/json")
            assert isinstance(data, dict) and "error" in data


def test_http_h5_prefix_and_traversal_blocked(tmp_path, monkeypatch):
    h5_dir = tmp_path / "h5"
    h5_dir.mkdir()
    (h5_dir / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    h5_evil = tmp_path / "h5_evil"
    h5_evil.mkdir()
    (h5_evil / "secret.txt").write_text("TOP_SECRET_SIBLING", encoding="utf-8")
    (tmp_path / "server.py").write_text("TOP_SECRET_PARENT", encoding="utf-8")

    with _running_server(tmp_path, monkeypatch, h5_dir=h5_dir) as (_, _, _, addr):
        ok_status, _, ok_body = _raw_http_request(addr, "GET", "/h5/index.html")
        assert ok_status == 200
        assert b"<html>ok</html>" in ok_body

        for target in (
            "/h5/..%2fserver.py",
            "/h5/..%5cserver.py",
            "/h5/..%2fh5_evil/secret.txt",
            "/h5/C:foo",
        ):
            status, _, body = _raw_http_request(addr, "GET", target)
            assert status in (403, 404), f"{target} -> {status}"
            assert b"TOP_SECRET" not in body


def test_http_same_second_save_story_collision_creates_distinct_files(tmp_path, monkeypatch):
    monkeypatch.setattr(server_module.time, "time", lambda: 1700000001.25)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        s1, _, r1 = _http_json(
            f"{base_url}/api/storyagents/draft",
            method="POST",
            payload={"prompt": "First draft", "mode": "quick", "chapters": 1},
        )
        s2, _, r2 = _http_json(
            f"{base_url}/api/storyagents/draft",
            method="POST",
            payload={"prompt": "Second draft", "mode": "quick", "chapters": 1},
        )
        assert s1 == 200 and s2 == 200
        assert r1["story_id"] != r2["story_id"]
        assert (results_dir / f"{r1['story_id']}.json").exists()
        assert (results_dir / f"{r2['story_id']}.json").exists()

        ls, _, listed = _http_json(f"{base_url}/api/storyagents/stories")
        assert ls == 200
        ids = {item["id"] for item in listed}
        assert {r1["story_id"], r2["story_id"]}.issubset(ids)
        prompts = {item["prompt"] for item in listed}
        assert prompts == {"First draft", "Second draft"}


def test_http_utf8_bom_story_loads_cleanly(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000010_bom_story"
        path = _write_story(results_dir, story_id, _sample_story(story_title="BOM 标题"), bom=True)
        assert path.read_bytes().startswith(b"\xef\xbb\xbf")

        ls, _, listed = _http_json(f"{base_url}/api/storyagents/stories")
        assert ls == 200
        assert any(item["id"] == story_id and item["title"] == "BOM 标题" for item in listed)

        gs, _, story = _http_json(f"{base_url}/api/storyagents/stories/{quote(story_id)}")
        assert gs == 200
        assert story["story_title"] == "BOM 标题"


def test_http_list_stories_is_lightweight_and_counts_strings_only(tmp_path, monkeypatch):
    def _fail_render(_chapters):
        raise AssertionError("render_manuscript must not be called while listing stories")

    monkeypatch.setattr(server_module, "render_manuscript", _fail_render)
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000020_lightweight"
        raw_story = _sample_story(chapters=["ch1", 123, None, {"nested": True}, "ch2"])
        raw_story.pop("final_manuscript", None)
        _write_story(results_dir, story_id, raw_story)

        status, _, listed = _http_json(f"{base_url}/api/storyagents/stories")
        assert status == 200
        match = next(item for item in listed if item["id"] == story_id)
        assert match["chapters"] == 2


def test_http_patch_target_chapter_length_and_strict_validation(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000030_patch_test"
        _write_story(results_dir, story_id, _sample_story())
        url = f"{base_url}/api/storyagents/stories/{quote(story_id)}"

        status, _, updated = _http_json(url, method="PATCH", payload={"target_chapter_length": 2400})
        assert status == 200
        assert updated["target_chapter_length"] == 2400
        assert updated["_target_chapter_length"] == 2400

        gs, _, reloaded = _http_json(url)
        assert gs == 200
        assert reloaded["target_chapter_length"] == 2400
        assert reloaded["_target_chapter_length"] == 2400

        for invalid_payload in (
            {"story_bible": 123},
            {"chapter_summaries": "not-a-list"},
            {"chapter_summaries": ["ok", 99]},
        ):
            bad_status, _, bad_data = _http_json(url, method="PATCH", payload=invalid_payload)
            assert bad_status == 400, f"{invalid_payload} -> {bad_status}"
            assert "error" in bad_data


def test_http_delete_blocked_by_continue_write_lease(tmp_path, monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    class _BlockingGraph(_SimpleFakeGraph):
        def generate_story_stream(self, prompt, target_chapters=1):
            entered.set()
            release.wait(timeout=5)
            yield from super().generate_story_stream(prompt, target_chapters)

    with _running_server(tmp_path, monkeypatch, graph_factory=_BlockingGraph) as (_, base_url, results_dir, _):
        story_id = "1700000040_locked_story"
        story_path = _write_story(results_dir, story_id, _sample_story())
        continue_result: dict = {}

        def _run_continue():
            continue_result["response"] = _http_sse_events(
                f"{base_url}/api/storyagents/continue",
                {"story_id": story_id, "continue_chapters": 1},
            )

        thread = threading.Thread(target=_run_continue, daemon=True)
        thread.start()
        try:
            assert entered.wait(timeout=5)
            ds, _, ddata = _http_json(
                f"{base_url}/api/storyagents/stories/{quote(story_id)}",
                method="DELETE",
            )
            assert ds == 409
            assert ddata.get("code") == "story_locked"
            assert story_path.exists()
        finally:
            release.set()
            thread.join(timeout=5)

        cont_status, cont_headers, cont_events = continue_result["response"]
        assert cont_status == 200
        assert cont_headers.get("connection", "").lower() == "close"
        assert any(ev.get("event") == "story_saved" for ev in cont_events)


def test_http_continue_blocks_mode_bypass_and_inherits_blank_mode(tmp_path, monkeypatch):
    captured_overrides: list[dict] = []

    class _RecordingGraph(_SimpleFakeGraph):
        def __init__(self, config):
            captured_overrides.append(dict(config))
            super().__init__(config)

    with _running_server(tmp_path, monkeypatch, graph_factory=_RecordingGraph) as (_, base_url, results_dir, _):
        story_id = "1700000050_quick_story"
        story_path = _write_story(
            results_dir,
            story_id,
            _sample_story(_workflow_mode="quick", _target_chapter_length=2100, target_chapter_length=2100),
        )

        bs, _, bdata = _http_json(
            f"{base_url}/api/storyagents/continue",
            method="POST",
            payload={"story_id": story_id, "mode": "deep", "continue_chapters": 5},
        )
        assert bs == 400
        assert "error" in bdata
        assert captured_overrides == []
        assert json.loads(story_path.read_text(encoding="utf-8"))["_workflow_mode"] == "quick"

        for blank_mode in (None, ""):
            cs, chdrs, events = _http_sse_events(
                f"{base_url}/api/storyagents/continue",
                {"story_id": story_id, "mode": blank_mode, "continue_chapters": 1},
            )
            assert cs == 200
            assert chdrs.get("connection", "").lower() == "close"
            assert any(ev.get("event") == "story_saved" for ev in events)

        assert len(captured_overrides) == 2
        for cfg in captured_overrides:
            assert cfg["workflow_mode"] == "quick"
            assert cfg["target_chapter_length"] == 2100
        saved = json.loads(story_path.read_text(encoding="utf-8"))
        assert saved["_workflow_mode"] == "quick"
        assert saved["_target_chapter_length"] == 2100
        assert saved["_continuation_count"] == 2


@pytest.mark.parametrize("emit_complete", [False, True])
def test_http_incomplete_stream_does_not_save_or_burn_continuation(
    tmp_path,
    monkeypatch,
    emit_complete,
):
    class _IncompleteGraph(_SimpleFakeGraph):
        def generate_story_stream(self, prompt, target_chapters=1):
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "story_title": "Incomplete Story",
                    "current_chapter_index": 1,
                    "current_chapter_draft": "Only chapter 1.",
                    "chapters": ["Only chapter 1."],
                    "chapter_summaries": ["Summary 1."],
                    "showrunner_status": "Continue",
                    "final_manuscript": "# Chapter 1\n\nOnly chapter 1.",
                    "target_chapters": target_chapters,
                },
            }
            if emit_complete:
                yield {
                    "event": "story_complete",
                    "data": {"target_chapters": target_chapters},
                }

    with _running_server(tmp_path, monkeypatch, graph_factory=_IncompleteGraph) as (server, base_url, results_dir, _):
        draft_status, draft_headers, draft_events = _http_sse_events(
            f"{base_url}/api/storyagents/draft/stream",
            {"prompt": "Two chapters", "mode": "quick", "chapters": 2},
        )
        assert draft_status == 200
        assert draft_headers.get("connection", "").lower() == "close"
        assert not any(ev.get("event") == "story_saved" for ev in draft_events)
        assert list(results_dir.glob("*.json")) == []

        story_id = "1700000060_continue_incomplete"
        story_path = _write_story(results_dir, story_id, _sample_story(_continuation_count=0))

        cont_status, cont_headers, cont_events = _http_sse_events(
            f"{base_url}/api/storyagents/continue",
            {"story_id": story_id, "continue_chapters": 2},
        )
        assert cont_status == 200
        assert cont_headers.get("connection", "").lower() == "close"
        assert not any(ev.get("event") == "story_saved" for ev in cont_events)
        deadline = time.time() + 2
        while time.time() < deadline and server.task_registry.is_continuing(story_id):
            time.sleep(0.02)
        assert not server.task_registry.is_continuing(story_id)
        after = json.loads(story_path.read_text(encoding="utf-8"))
        assert after["_continuation_count"] == 0
        assert len(after["chapters"]) == 1


def test_http_edit_ignores_caller_backend_url_and_forwards_server_config(tmp_path, monkeypatch):
    monkeypatch.setitem(
        server_module.DEFAULT_STORY_CONFIG,
        "backend_url",
        "https://server-config.example/v1",
    )
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "deepseek_thinking_enabled", True)
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "deepseek_reasoning_effort", "high")

    captured_model_kwargs: dict = {}

    def _fake_create_chat_model(**kwargs):
        captured_model_kwargs.update(kwargs)
        return object()

    def _fake_create_editor(_model):
        def _edit(text, action="rewrite", context="", instruction=""):
            return {"edited_text": f"[{action}]{text}", "changes_summary": "ok"}

        return _edit

    monkeypatch.setattr(models_module, "create_chat_model", _fake_create_chat_model)
    monkeypatch.setattr(editor_module, "create_editor", _fake_create_editor)

    with _running_server(tmp_path, monkeypatch) as (_, base_url, _, _):
        status, _, data = _http_json(
            f"{base_url}/api/storyagents/edit",
            method="POST",
            payload={
                "text": "一段文字",
                "action": "polish",
                "backend_url": "https://evil.example/v1",
                "thinking_enabled": False,
                "reasoning_effort": "max",
            },
        )
        assert status == 200
        assert data["edited_text"] == "[polish]一段文字"
        assert captured_model_kwargs["base_url"] == "https://server-config.example/v1"
        assert captured_model_kwargs["thinking_enabled"] is True
        assert captured_model_kwargs["reasoning_effort"] == "high"


def test_story_task_hygiene_and_registry_pruning(tmp_path, monkeypatch):
    outline_reached = threading.Event()

    class _OutlineTaskGraph(_SimpleFakeGraph):
        def generate_story_stream(self, prompt, target_chapters=1):
            outline_reached.set()
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Outline Agent",
                    "plot_outline": "Outline ready.",
                    "target_chapters": target_chapters,
                },
            }
            yield from super().generate_story_stream(prompt, target_chapters)

    with _running_server(tmp_path, monkeypatch, graph_factory=_OutlineTaskGraph) as (server, base_url, _, _):
        status, _, created = _http_json(
            f"{base_url}/api/storyagents/tasks",
            method="POST",
            payload={
                "prompt": "Task hygiene test",
                "mode": "quick",
                "chapters": 1,
                "confirm_outline": True,
            },
        )
        assert status == 202
        task_id = created["task_id"]
        assert outline_reached.wait(timeout=5)

        task = server.task_registry.get(task_id)
        assert task is not None
        deadline = time.time() + 5
        while time.time() < deadline:
            snap = task.snapshot()
            if snap["awaiting_outline"]:
                break
            time.sleep(0.02)
        assert task.snapshot()["awaiting_outline"] is True

        # Pause while awaiting outline, then approve -> stays paused before completion.
        ps, _, paused_snap = _http_json(f"{base_url}/api/storyagents/tasks/{task_id}/pause", method="POST")
        assert ps == 200 and paused_snap["pause_requested"] is True
        as_, _, approved_snap = _http_json(
            f"{base_url}/api/storyagents/tasks/{task_id}/approve-outline",
            method="POST",
        )
        assert as_ == 200
        assert approved_snap["awaiting_outline"] is False
        assert approved_snap["status"] == "paused"

        rs, _, _ = _http_json(f"{base_url}/api/storyagents/tasks/{task_id}/resume", method="POST")
        assert rs == 200

        deadline = time.time() + 5
        final_snap = task.snapshot()
        while time.time() < deadline and final_snap["status"] not in ("completed", "failed"):
            time.sleep(0.02)
            final_snap = task.snapshot()
        assert final_snap["status"] == "completed"
        assert final_snap["pause_requested"] is False
        assert final_snap["awaiting_outline"] is False

    # Paused task with all chapters complete shows phase == "paused" and stage == "已暂停".
    paused_done = StoryTask("paused-done", {"chapters": 1})
    paused_done.status = "paused"
    paused_done.last_state = {"chapters": ["ch1"], "target_chapters": 1}
    snap = paused_done.snapshot()
    assert snap["phase"] == "paused"
    assert snap["stage"] == "已暂停"

    # resume() / approve_outline() are no-ops on completed and failed tasks.
    for terminal_status in ("completed", "failed"):
        terminal = StoryTask(f"term-{terminal_status}", {"chapters": 1})
        terminal.status = terminal_status
        terminal.pause_requested = False
        terminal.awaiting_outline = False
        terminal.updated_at = 1234.5
        terminal.resume()
        terminal.approve_outline()
        assert terminal.status == terminal_status
        assert terminal.pause_requested is False
        assert terminal.awaiting_outline is False
        assert terminal._outline_approved is False
        assert terminal.updated_at == 1234.5

    # Registry pruning: evicts tasks older than 7200s and caps terminal tasks at 200.
    registry = StoryTaskRegistry()
    now = time.time()
    active_task = registry.create({"chapters": 1})
    active_task.status = "running"
    active_task.updated_at = now - 10_000

    expired_task = registry.create({"chapters": 1})
    expired_task.status = "failed"
    expired_task.updated_at = now - 7201

    ordered_ids = []
    for idx in range(205):
        t = registry.create({"chapters": 1})
        t.status = "completed"
        t.updated_at = now - 500 + idx
        ordered_ids.append(t.task_id)

    # Trigger one final prune after marking the 205th task completed.
    newest_active = registry.create({"chapters": 1})
    assert registry.get(active_task.task_id) is active_task
    assert registry.get(newest_active.task_id) is newest_active
    assert registry.get(expired_task.task_id) is None
    for dropped_id in ordered_ids[:5]:
        assert registry.get(dropped_id) is None
    remaining_terminal = [
        t for t in registry._tasks.values() if t.status in registry._TERMINAL_STATUSES
    ]
    assert len(remaining_terminal) == 200
    assert {t.task_id for t in remaining_terminal} == set(ordered_ids[5:])


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/storyagents/tasks",
        "/api/storyagents/draft",
        "/api/storyagents/draft/stream",
        "/api/storyagents/edit",
        "/api/storyagents/continue",
        "/api/storyagents/preview",
    ],
)
@pytest.mark.parametrize(
    "headers,body",
    [
        ({"Content-Type": "application/json", "Content-Length": "9"}, b"{bad json"),
        ({"Content-Type": "application/json", "Content-Length": "9"}, b"[1, 2, 3]"),
        ({"Content-Type": "application/json", "Content-Length": "abc"}, b""),
        ({"Content-Type": "application/json", "Content-Length": "-1"}, b""),
    ],
)
def test_http_malformed_json_and_invalid_content_length_return_400_json(
    tmp_path,
    monkeypatch,
    endpoint,
    headers,
    body,
):
    with _running_server(tmp_path, monkeypatch) as (_, _, _, addr):
        status, resp_headers, resp_body = _raw_http_request(
            addr,
            "POST",
            endpoint,
            headers=headers,
            body=body,
        )
        assert status == 400, f"{endpoint} {headers} -> {status}"
        assert resp_headers.get("content-type", "").startswith("application/json")
        data = json.loads(resp_body.decode("utf-8"))
        assert isinstance(data, dict) and "error" in data


def test_http_patch_malformed_json_no_double_prefix(tmp_path, monkeypatch):
    with _running_server(tmp_path, monkeypatch) as (_, base_url, results_dir, _):
        story_id = "1700000070_patch_bad_json"
        _write_story(results_dir, story_id, _sample_story())
        status, resp_headers, raw = _http_request(
            f"{base_url}/api/storyagents/stories/{quote(story_id)}",
            method="PATCH",
            body=b"{bad json",
            headers={"Content-Type": "application/json"},
        )
        assert status == 400
        assert resp_headers.get("content-type", "").startswith("application/json")
        data = json.loads(raw.decode("utf-8"))
        assert data["error"].startswith("Invalid JSON body: ")
        assert not data["error"].startswith("Invalid JSON body: Invalid JSON body:")
