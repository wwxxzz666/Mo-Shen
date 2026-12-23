import json
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pytest

import storyagents.server as server_module
from storyagents.orchestration.roles import (
    _apply_outline,
    _apply_planner,
    _apply_showrunner,
    _apply_writer,
)
from storyagents.orchestration.prompts import actual_chapter_number, writer_prompt
from storyagents.orchestration.story_graph import StoryAgentsGraph
from storyagents.orchestration.workflow import StoryWorkflow
from storyagents.schemas import (
    ChapterBeat,
    ShowrunnerDecision,
    ShowrunnerStatus,
    StoryOutline,
    StoryPlan,
)
from storyagents.server import (
    H5_DIR,
    build_continuation_context_prompt,
    build_request_overrides,
    build_runtime_config,
    build_story_response_payload,
    create_server,
    enrich_generation_prompt,
    merge_story_payloads,
    normalize_style_reference,
    validate_continuation_request,
    validate_workshop_request,
)


class _FakeGraph:
    def __init__(self, config):
        self.config = config

    def generate_story(self, prompt, target_chapters=1):
        manuscript = "# Chapter 1\n\nA storm letter arrives."
        state = {
            "story_title": "A Letter from Tomorrow",
            "story_brief": f"Brief for: {prompt}",
            "story_bible": "World bible",
            "character_sheets": "Character sheets",
            "plot_outline": "Outline",
            "current_chapter_draft": "A storm letter arrives.",
            "chapters": ["A storm letter arrives."],
            "chapter_summaries": ["The letter appears and changes everything."],
            "continuity_notes": "Remember the wet envelope.",
            "showrunner_status": "Complete",
            "target_chapter_length": self.config.get("target_chapter_length", 1500),
        }
        return state, manuscript

    def generate_story_stream(self, prompt, target_chapters=1):
        chapters = [
            f"Continuation chapter {idx}"
            for idx in range(1, target_chapters + 1)
        ]
        final_manuscript = "\n\n".join(
            f"# Chapter {idx}\n\n{chapter}"
            for idx, chapter in enumerate(chapters, start=1)
        )
        yield {
            "event": "node_complete",
            "data": {
                "node": "Chapter Writer",
                "story_title": "A Letter from Tomorrow",
                "story_brief": "Brief for continuation",
                "story_bible": "World bible",
                "character_sheets": "Character sheets",
                "plot_outline": "Outline",
                "current_chapter_index": target_chapters,
                "current_chapter_draft": chapters[-1],
                "chapters": chapters,
                "chapter_summaries": [f"Summary {idx}" for idx in range(1, target_chapters + 1)],
                "continuity_notes": "Keep the wet envelope in play.",
                "showrunner_status": "Complete",
                "final_manuscript": final_manuscript,
                "target_chapters": target_chapters,
                "target_chapter_length": self.config.get("target_chapter_length", 1500),
            },
        }
        yield {
            "event": "story_complete",
            "data": {"target_chapters": target_chapters},
        }


class _OutlineGraph(_FakeGraph):
    def generate_story_stream(self, prompt, target_chapters=1):
        yield {
            "event": "node_complete",
            "data": {
                "node": "Outline Agent",
                "plot_outline": "Chapter 1: The letter arrives.",
                "target_chapters": target_chapters,
            },
        }
        yield from super().generate_story_stream(prompt, target_chapters)


def test_build_story_response_payload():
    payload = build_story_response_payload(
        {
            "story_title": "T",
            "story_brief": "B",
            "story_bible": "W",
            "character_sheets": "C",
            "plot_outline": "O",
            "current_chapter_draft": "D",
            "chapters": ["x"],
            "chapter_summaries": ["s"],
            "continuity_notes": "n",
            "showrunner_status": "Complete",
            "target_chapter_length": 1500,
        },
        "M",
    )

    assert payload["story_title"] == "T"
    assert payload["final_manuscript"] == "M"
    assert payload["chapters"] == ["x"]
    assert payload["target_chapter_length"] == 1500


def test_mode_helpers():
    overrides = build_request_overrides(
        {"mode": "standard", "chapters": 5, "chapter_length": 2200}
    )
    assert overrides["workflow_mode"] == "standard"
    assert overrides["target_chapters"] == 5
    assert overrides["target_chapter_length"] == 2200
    assert (
        build_request_overrides(
            {"mode": "deep", "chapter_length": 99999}
        )["target_chapter_length"]
        == 5000
    )
    assert build_request_overrides(
        {"mode": "quick", "chapter_length": 5000}
    )["target_chapter_length"] == 5000
    assert overrides["fast_mode"] is False

    config = build_runtime_config(workflow_mode="deep", target_chapter_length=2400)
    assert config["workflow_mode"] == "deep"
    assert config["fast_mode"] is False
    assert config["max_revision_rounds"] >= 3
    assert config["target_chapter_length"] == 2400


def test_author_style_is_validated_and_reaches_agent_config():
    overrides = build_request_overrides({"author_style": "yu_hua"})
    config = build_runtime_config(author_style=overrides["author_style"])
    prompt = enrich_generation_prompt(
        "Write a short story.",
        {"author_style": "yu_hua", "genre": "现实文学"},
    )

    assert overrides["author_style"] == "yu_hua"
    assert config["author_style_label"] == "余华"
    assert "plainspoken narration" in config["author_style_guidance"]
    assert "Reference author: 余华" in prompt
    assert build_request_overrides({"author_style": "unknown"})["author_style"] == ""


def test_workshop_limits_allow_unbounded_deep_chapters_but_enforce_other_modes():
    assert validate_workshop_request(
        {"mode": "quick", "chapters": 25, "chapter_length": 5000}
    ) == ("quick", 25, 5000)
    assert validate_workshop_request(
        {"mode": "standard", "chapters": 30, "chapter_length": 5000}
    ) == ("standard", 30, 5000)
    assert validate_workshop_request(
        {"mode": "deep", "chapters": 27, "chapter_length": 5000}
    ) == ("deep", 27, 5000)

    assert validate_workshop_request(
        {"mode": "standard", "chapters": 1, "chapter_length": 5100}
    ) == ("standard", 1, 5000)


def test_background_task_can_pause_resume_and_complete(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda config: _FakeGraph(config),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.1)

    try:
        create_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps(
                {
                    "prompt": "Write a suspense story.",
                    "chapters": 2,
                    "chapter_length": 1500,
                    "mode": "standard",
                    "confirm_outline": False,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(create_request, timeout=5) as response:
            created = json.loads(response.read().decode("utf-8"))
        task_id = created["task_id"]

        deadline = time.time() + 5
        snapshot = created
        while time.time() < deadline and snapshot["status"] not in {"completed", "failed"}:
            with urlopen(
                f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}?after=0",
                timeout=5,
            ) as response:
                snapshot = json.loads(response.read().decode("utf-8"))
            time.sleep(0.05)

        assert snapshot["status"] == "completed"
        assert snapshot["story_id"]
        assert any(event.get("event") == "node_complete" for event in snapshot["events"])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_background_task_waits_for_outline_approval(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda config: _OutlineGraph(config),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps({
                "prompt": "Write a suspense story.",
                "chapters": 1,
                "mode": "standard",
                "confirm_outline": True,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            task_id = json.loads(response.read().decode("utf-8"))["task_id"]

        deadline = time.time() + 3
        snapshot = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as response:
                snapshot = json.loads(response.read().decode("utf-8"))
            if snapshot["status"] == "awaiting_outline":
                break
            time.sleep(0.03)
        assert snapshot["status"] == "awaiting_outline"

        approve = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/approve-outline",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(approve, timeout=5) as response:
            approved = json.loads(response.read().decode("utf-8"))
        assert approved["status"] == "running"

        deadline = time.time() + 3
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as response:
                snapshot = json.loads(response.read().decode("utf-8"))
            if snapshot["status"] == "completed":
                break
            time.sleep(0.03)
        assert snapshot["status"] == "completed"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_continuation_limits_are_mode_specific():
    assert validate_continuation_request(
        {"mode": "quick", "continue_chapters": 3}, used_continuations=1
    ) == ("quick", 3)
    assert validate_continuation_request(
        {"mode": "deep", "continue_chapters": 29}, used_continuations=99
    ) == ("deep", 29)

    with pytest.raises(ValueError, match="故事工坊最多续写 2 次"):
        validate_continuation_request(
            {"mode": "standard", "continue_chapters": 1}, used_continuations=2
        )
    with pytest.raises(ValueError, match="灵感工坊每次续写最多 3 章"):
        validate_continuation_request(
            {"mode": "quick", "continue_chapters": 4}, used_continuations=0
        )


def test_storyagents_server_health_and_draft_endpoint():
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda config: _FakeGraph(config),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.2)

    try:
        with urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            health = json.loads(response.read().decode("utf-8"))
        assert health["status"] == "ok"

        request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/draft",
            data=json.dumps(
                {
                    "prompt": "Write a suspense story.",
                    "chapters": 1,
                    "mode": "standard",
                    "output_language": "English",
                    "chapter_length": 1800,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            cors = response.headers.get("Access-Control-Allow-Origin")

        assert payload["story_title"] == "A Letter from Tomorrow"
        assert payload["showrunner_status"] == "Complete"
        assert payload["chapters"] == ["A storm letter arrives."]
        assert payload["workflow_mode"] == "standard"
        assert payload["target_chapter_length"] == 1800
        assert cors == "*"

        with urlopen(f"http://127.0.0.1:{port}/h5/", timeout=5) as response:
            html = response.read().decode("utf-8")
        assert "墨神" in html
        assert html.index("/h5/sse.js") < html.index("/h5/app.js")
        assert "/h5/app.js" in html
        assert 'name="chapter_length"' in html
        assert 'id="confirm-preview-button"' in html
        assert 'id="outline-gate"' in html
        assert 'id="workflow-map-panel"' in html

        with urlopen(f"http://127.0.0.1:{port}/h5/sse.js", timeout=5) as response:
            sse_helper = response.read().decode("utf-8")
        assert "parseEventLine" in sse_helper
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_story_updates_and_continuation_persist(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda config: _FakeGraph(config),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.2)

    try:
        draft_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/draft",
            data=json.dumps(
                {
                    "prompt": "Write a suspense story.",
                    "chapters": 1,
                    "chapter_length": 2100,
                    "mode": "deep",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(draft_request, timeout=5) as response:
            draft_payload = json.loads(response.read().decode("utf-8"))

        story_id = draft_payload["story_id"]
        encoded_story_id = quote(story_id, safe="")
        update_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_story_id}",
            data=json.dumps(
                {
                    "current_chapter_draft": "An edited storm letter arrives.",
                    "chapters": ["An edited storm letter arrives."],
                    "final_manuscript": "# Chapter 1\n\nAn edited storm letter arrives.",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(update_request, timeout=5) as response:
            updated_payload = json.loads(response.read().decode("utf-8"))

        assert updated_payload["story_id"] == story_id
        assert updated_payload["current_chapter_draft"] == "An edited storm letter arrives."

        continue_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        stream_lines = []
        with urlopen(continue_request, timeout=5) as response:
            while True:
                line = response.readline().decode("utf-8")
                if not line:
                    break
                stream_lines.append(line)
                if '"event": "story_saved"' in line:
                    break
        stream_text = "".join(stream_lines)

        assert '"event": "node_complete"' in stream_text
        assert '"event": "story_saved"' in stream_text

        with urlopen(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_story_id}",
            timeout=5,
        ) as response:
            final_payload = json.loads(response.read().decode("utf-8"))

        assert final_payload["chapters"] == [
            "An edited storm letter arrives.",
            "Continuation chapter 1",
        ]
        assert "An edited storm letter arrives." in final_payload["final_manuscript"]
        assert "Continuation chapter 1" in final_payload["final_manuscript"]
        assert final_payload["_updated_at"]
        assert final_payload["_workflow_mode"] == "deep"
        assert final_payload["target_chapter_length"] == 2100
        assert final_payload["_target_chapter_length"] == 2100

        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories", timeout=5) as response:
            stories = json.loads(response.read().decode("utf-8"))

        assert stories[0]["mode"] == "deep"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_style_reference_changes_prompt_and_persists_into_continuation(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))

    prompt_one = enrich_generation_prompt(
        "写一部悬疑小说。",
        {"genre": "悬疑", "style_reference": "“别碰那封信。”我把灯关掉，听见门外脚步渐近。"},
    )
    prompt_two = enrich_generation_prompt(
        "写一部悬疑小说。",
        {"genre": "悬疑", "style_reference": "梅雨季的长街静得出奇，她站在石桥尽头，目送最后一班电车消失在雾里。"},
    )
    assert prompt_one != prompt_two
    assert "别碰那封信" in prompt_one
    assert "梅雨季的长街" in prompt_two

    captured_configs = []
    captured_prompts = []

    class _CapturingGraph(_FakeGraph):
        def __init__(self, config):
            super().__init__(config)
            captured_configs.append(dict(config))

        def generate_story(self, prompt, target_chapters=1):
            captured_prompts.append(prompt)
            return super().generate_story(prompt, target_chapters)

        def generate_story_stream(self, prompt, target_chapters=1):
            captured_prompts.append(prompt)
            yield from super().generate_story_stream(prompt, target_chapters)

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _CapturingGraph(overrides),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        style_sample = "“别碰那封信。”我把灯关掉，听见门外脚步渐近。"
        draft_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/draft",
            data=json.dumps(
                {
                    "prompt": "写悬疑",
                    "chapters": 1,
                    "mode": "standard",
                    "style_reference": style_sample,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(draft_request, timeout=5) as response:
            draft_payload = json.loads(response.read().decode("utf-8"))

        assert captured_configs[0]["style_reference"] == style_sample
        assert style_sample in captured_prompts[0]
        assert draft_payload["style_reference"] == style_sample

        story_id = draft_payload["story_id"]
        encoded_story_id = quote(story_id, safe="")
        with urlopen(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_story_id}",
            timeout=5,
        ) as response:
            saved = json.loads(response.read().decode("utf-8"))
        assert saved["_style_reference"] == style_sample

        continue_request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(continue_request, timeout=5) as response:
            while True:
                line = response.readline().decode("utf-8")
                if not line or '"event": "story_saved"' in line:
                    break

        assert captured_configs[1]["style_reference"] == style_sample
        assert style_sample in captured_prompts[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_task_snapshot_restores_outline_when_cursor_already_consumed(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda config: _OutlineGraph(config),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps(
                {
                    "prompt": "Write a suspense story.",
                    "chapters": 1,
                    "mode": "standard",
                    "confirm_outline": True,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            task_id = json.loads(response.read().decode("utf-8"))["task_id"]

        deadline = time.time() + 3
        snapshot = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as response:
                snapshot = json.loads(response.read().decode("utf-8"))
            if snapshot["status"] == "awaiting_outline":
                break
            time.sleep(0.03)

        assert snapshot["status"] == "awaiting_outline"
        cursor = snapshot["next_cursor"]

        # Simulate a client reconnecting after page refresh with its saved cursor.
        with urlopen(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}?after={cursor}",
            timeout=5,
        ) as response:
            recovered = json.loads(response.read().decode("utf-8"))

        assert recovered["status"] == "awaiting_outline"
        assert recovered["events"] == []
        assert recovered["state"]["plot_outline"] == "Chapter 1: The letter arrives."
        assert "Outline Agent" in recovered["state"]["completed_nodes"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_continuation_context_uses_archived_summaries_and_last_chapter_ending():
    twist = "章末真相：那枚怀表属于十年前失踪的父亲。"
    long_chapter = ("开头调查旧案。" * 120) + "\n\n" + twist
    existing_story = {
        "story_title": "长夜余烬",
        "story_brief": "刑警追查十年前旧案。",
        "story_bible": "海港城市常年大雾。",
        "character_sheets": "林川：刑警。",
        "plot_outline": "第一章揭开旧案。",
        "continuity_notes": "林川左手有旧伤。",
        "chapters": [long_chapter],
        "chapter_summaries": ["林川查到关键线索，发现怀表与父亲失踪案有关。"],
    }

    prompt = build_continuation_context_prompt(existing_story, continue_chapters=2)
    assert "林川查到关键线索，发现怀表与父亲失踪案有关。" in prompt
    assert twist in prompt
    assert "海港城市常年大雾。" in prompt
    assert "林川：刑警。" in prompt
    assert "林川左手有旧伤。" in prompt


def test_h5_pause_button_lives_inside_run_view():
    html = (H5_DIR / "index.html").read_text(encoding="utf-8")
    setup_pos = html.index('id="studio-setup-view"')
    run_pos = html.index('id="studio-run-view"')
    stop_pos = html.index('id="stop-button"')
    new_story_pos = html.index('id="new-story-button"')

    assert setup_pos < run_pos < stop_pos
    assert run_pos < new_story_pos


def _read_sse_until_done(response) -> str:
    lines = []
    while True:
        line = response.readline().decode("utf-8")
        if not line:
            break
        lines.append(line)
        if '"event": "story_saved"' in line or '"event": "error"' in line:
            break
    return "".join(lines)


def _build_capturing_workflow_graph(
    overrides,
    *,
    captured_writer_prompts: list[str],
    omit_clues_in_planner: bool = False,
):
    config = build_runtime_config(
        workflow_mode=overrides.get("workflow_mode", "quick"),
        output_language=overrides.get("output_language", "Chinese"),
        chapter_count=overrides.get("target_chapters", 1),
        target_chapter_length=overrides.get("target_chapter_length", 1500),
        author_style=overrides.get("author_style"),
        style_reference=overrides.get("style_reference"),
        continuation_context=overrides.get("continuation_context"),
        results_dir=overrides.get("results_dir"),
    )

    class _RecordingAgent:
        def __init__(self, name: str):
            self.name = name

        async def run(self, state):
            if self.name == "Planner":
                plan = StoryPlan(
                    title="误改标题" if omit_clues_in_planner else "旧港奇案",
                    premise="普通刑侦调查。" if omit_clues_in_planner else "主角调查海港旧案。",
                    genre="悬疑",
                    tone="冷静",
                    audience="成人",
                    pov="第三人称",
                    tense="过去时",
                    core_conflict="寻找幕后真相。",
                    must_include=[],
                    target_chapters=state["target_chapters"],
                )
                return _apply_planner(state, plan, "", config)

            if self.name == "Outline Agent":
                start = state.get("prior_chapter_count", 0) + 1
                outline = StoryOutline(
                    logline="续写章节大纲。",
                    act_structure="按章推进。",
                    chapter_beats=[
                        ChapterBeat(
                            chapter_number=start + idx,
                            title=f"第{start + idx}章",
                            objective=f"推进第{start + idx}章",
                            conflict=f"第{start + idx}章冲突",
                            ending_hook=f"第{start + idx}章悬念",
                        )
                        for idx in range(state["target_chapters"])
                    ],
                )
                return _apply_outline(state, outline, "", config)

            if self.name == "Chapter Writer":
                prompt = writer_prompt(state, config)
                captured_writer_prompts.append(prompt)
                actual = actual_chapter_number(state)
                body = (
                    f"第{actual}章正文展开。" + ("海风沿着堤岸吹过。" * 35)
                    + f"\n\n第{actual}章结尾记号：SIG-{actual}。"
                )
                return _apply_writer(state, None, f"# Chapter {actual}\n\n{body}", config)

            if self.name == "Showrunner":
                current = state["current_chapter_index"]
                total = state["target_chapters"]
                status = (
                    ShowrunnerStatus.CONTINUE
                    if current < total
                    else ShowrunnerStatus.COMPLETE
                )
                decision = ShowrunnerDecision(
                    status=status,
                    editorial_note=f"第{actual_chapter_number(state)}章通过。",
                    next_chapter_focus="承接上一章末尾。",
                )
                return _apply_showrunner(state, decision, decision.editorial_note, config)

            raise AssertionError(f"Unexpected role: {self.name}")

    role_agents = {
        name: _RecordingAgent(name)
        for name in ("Planner", "Outline Agent", "Chapter Writer", "Showrunner")
    }
    workflow = StoryWorkflow(
        deep_model=None,
        quick_model=None,
        config=config,
        role_agents=role_agents,
    )
    return StoryAgentsGraph(config=config, workflow=workflow)


def test_edit_chapter_refreshes_summary_and_reaches_continuation_writer(tmp_path, monkeypatch):
    """Scenario 1: 改稿再续写 (红钥匙 -> 蓝钥匙)."""
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    captured_writer_prompts: list[str] = []

    story_id = "1700000001_红蓝钥匙测试"
    filler = "雨声顺着铁皮屋檐滑落，潮湿的石板路空无一人，远处的雾笛一声接一声地响着。" * 25
    assert len(filler) > 500
    original_ch1 = f"红钥匙就放在旧木桌最显眼的位置。\n{filler}\n钟楼的指针停在了凌晨两点。"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "钥匙谜局",
                "story_brief": "刑警在雨夜调查失窃案。",
                "story_bible": "老城区半夜停电。",
                "character_sheets": "林川：刑警。",
                "plot_outline": "第一章发现线索。",
                "continuity_notes": "林川手腕有伤。",
                "chapters": [original_ch1],
                "chapter_summaries": ["第一章审校摘要：桌上放着一把红钥匙，指针停在两点。"],
                "final_manuscript": f"# Chapter 1\n\n{original_ch1}",
                "current_chapter_draft": original_ch1,
                "_workflow_mode": "quick",
                "_style_reference": "“别碰桌子。”我压低帽檐，盯着窗外雨幕。",
                "style_reference": "“别碰桌子。”我压低帽檐，盯着窗外雨幕。",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _build_capturing_workflow_graph(
            overrides,
            captured_writer_prompts=captured_writer_prompts,
            omit_clues_in_planner=True,
        ),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        edited_ch1 = original_ch1.replace("红钥匙", "蓝钥匙")
        encoded_id = quote(story_id, safe="")

        # Send stale summary & stale manuscript alongside edited chapter to verify chapter-canonical regeneration.
        patch_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps(
                {
                    "chapters": [edited_ch1],
                    "chapter_summaries": ["过期摘要：红钥匙"],
                    "final_manuscript": "# Chapter 1\n\n过期全文：红钥匙",
                    "story_bible": "",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(patch_req, timeout=5) as resp:
            patched = json.loads(resp.read().decode("utf-8"))

        assert "蓝钥匙" in patched["chapters"][0]
        assert "红钥匙" not in patched["chapters"][0]
        assert "蓝钥匙" in patched["chapter_summaries"][0]
        assert "红钥匙" not in patched["chapter_summaries"][0]
        assert "蓝钥匙" in patched["final_manuscript"]
        assert "红钥匙" not in patched["final_manuscript"]
        assert patched["story_bible"] == "老城区半夜停电。"

        # Reload archive to verify persistence
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            reloaded = json.loads(resp.read().decode("utf-8"))
        assert "蓝钥匙" in reloaded["final_manuscript"]
        assert "红钥匙" not in reloaded["final_manuscript"]
        assert "蓝钥匙" in reloaded["chapter_summaries"][0]
        assert "红钥匙" not in reloaded["chapter_summaries"][0]

        # Continue 1 chapter and inspect actual writer_prompt
        cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cont_req, timeout=5) as resp:
            sse_body = _read_sse_until_done(resp)
        assert '"event": "story_saved"' in sse_body

        assert len(captured_writer_prompts) == 1
        assert "蓝钥匙" in captured_writer_prompts[0]
        assert "红钥匙" not in captured_writer_prompts[0]
        assert "Write Chapter 2 in polished prose." in captured_writer_prompts[0]

        # Invalid chapters payload returns 400
        bad_patch = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": [123]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with pytest.raises(HTTPError) as exc_info:
            urlopen(bad_patch, timeout=5)
        assert exc_info.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_end_of_chapter_clue_omitted_by_planner_reaches_writer_in_multi_chapter_continue(
    tmp_path, monkeypatch
):
    """Scenario 2: 章末反转 (End-of-chapter clue omitted by Planner, continue 2 chapters)."""
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    captured_writer_prompts: list[str] = []

    story_id = "1700000002_章末反转测试"
    clue = "章末独有线索：地下暗格刻着暗号M-404。"
    style_ref = "“快走。”我拽起箱子冲进浓雾，身后脚步紧追不舍。"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "雾都暗格",
                "story_brief": "追查旧案。",
                "story_bible": "旧城地下布满防空通道。",
                "character_sheets": "周叙：侦探；顾宁：记者。",
                "plot_outline": "前三章完成初步调查。",
                "continuity_notes": "周叙随身携带铜指南针。",
                "chapters": [
                    "第一章：旧书店失火。",
                    "第二章：顾宁拍到可疑背影。",
                    ("第三章排查旧厂房。" * 45) + "\n\n" + clue,
                ],
                "chapter_summaries": [
                    "第一章摘要：旧书店起火。",
                    "第二章摘要：顾宁发现可疑背影。",
                    "第三章摘要：旧厂房藏有地下入口。",
                ],
                "_workflow_mode": "quick",
                "_style_reference": style_ref,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _build_capturing_workflow_graph(
            overrides,
            captured_writer_prompts=captured_writer_prompts,
            omit_clues_in_planner=True,
        ),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 2}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cont_req, timeout=5) as resp:
            sse_body = _read_sse_until_done(resp)

        assert '"chapters": 5' in sse_body
        assert len(captured_writer_prompts) == 2

        # Chapter 4 writer prompt directly gets Ch 3 ending clue, 3 summaries, continuity notes, and style ref
        ch4_prompt = captured_writer_prompts[0]
        assert "Write Chapter 4 in polished prose." in ch4_prompt
        assert clue in ch4_prompt
        assert "Chapter 1 summary:\n第一章摘要：旧书店起火。" in ch4_prompt
        assert "Chapter 2 summary:\n第二章摘要：顾宁发现可疑背影。" in ch4_prompt
        assert "Chapter 3 summary:\n第三章摘要：旧厂房藏有地下入口。" in ch4_prompt
        assert "周叙随身携带铜指南针。" in ch4_prompt
        assert style_ref in ch4_prompt

        # Chapter 5 writer prompt gets Ch 4's summary & ending excerpt with actual chapter number 5
        ch5_prompt = captured_writer_prompts[1]
        assert "Write Chapter 5 in polished prose." in ch5_prompt
        assert "Chapter 4 summary:" in ch5_prompt
        assert "SIG-4" in ch5_prompt

        encoded_id = quote(story_id, safe="")
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            saved = json.loads(resp.read().decode("utf-8"))

        assert len(saved["chapters"]) == 5
        assert len(saved["chapter_summaries"]) == 5
        assert saved["chapters"][0] == "第一章：旧书店失火。"
        assert saved["story_title"] == "雾都暗格"
        assert saved["story_bible"] == "旧城地下布满防空通道。"
        assert saved["character_sheets"] == "周叙：侦探；顾宁：记者。"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_legacy_save_missing_summaries_and_raw_style_reference_stays_aligned(tmp_path, monkeypatch):
    """Scenario 3 & 5: 旧存档缺失摘要与未规范化的 style_reference，续写、改稿、再续写仍 1:1 对应."""
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    captured_writer_prompts: list[str] = []

    story_id = "1700000003_旧存档兼容"
    raw_legacy_style = "  旧风格第一行\r\n旧风格第二行  " + ("风" * 1400)
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "旧港长夜",
                "story_brief": "旧存档简介。",
                "story_bible": "旧存档世界观：雾城钟楼。",
                "character_sheets": "旧存档人物：林川与沈砚。",
                "plot_outline": "旧大纲一二章。",
                "continuity_notes": "旧连续性备忘。",
                "chapters": [
                    "# Chapter 1\n\n第一章正文：钟声响起。",
                    "# Chapter 2\n\n第二章正文：港口发现旧怀表。",
                ],
                "chapter_summaries": ["第一章人工摘要：钟声响起。"],
                "final_manuscript": "",
                "_workflow_mode": "quick",
                "_style_reference": raw_legacy_style,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _build_capturing_workflow_graph(
            overrides,
            captured_writer_prompts=captured_writer_prompts,
            omit_clues_in_planner=True,
        ),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        encoded_id = quote(story_id, safe="")

        # Legacy read ingress aligns summaries, normalizes style_reference, and builds final_manuscript
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            loaded = json.loads(resp.read().decode("utf-8"))
        assert len(loaded["chapter_summaries"]) == 2
        assert loaded["chapter_summaries"][0] == "第一章人工摘要：钟声响起。"
        assert "旧怀表" in loaded["chapter_summaries"][1]
        assert "\r" not in loaded["_style_reference"]
        assert len(loaded["_style_reference"]) <= 1200
        assert loaded["style_reference"] == loaded["_style_reference"]
        assert "# Chapter 1" in loaded["final_manuscript"]
        assert "# Chapter 2" in loaded["final_manuscript"]

        # Continue to append Chapter 3
        cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cont_req, timeout=5) as resp:
            _read_sse_until_done(resp)

        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            after_ch3 = json.loads(resp.read().decode("utf-8"))
        assert len(after_ch3["chapters"]) == 3
        assert len(after_ch3["chapter_summaries"]) == 3
        assert after_ch3["chapter_summaries"][0] == "第一章人工摘要：钟声响起。"
        assert "旧怀表" in after_ch3["chapter_summaries"][1]
        assert "SIG-3" in after_ch3["chapter_summaries"][2]
        assert after_ch3["story_bible"] == "旧存档世界观：雾城钟楼。"
        assert after_ch3["character_sheets"] == "旧存档人物：林川与沈砚。"

        # Edit Chapter 2 only, preserve Chapter 1 & Chapter 3 summaries
        edited_chapters = list(after_ch3["chapters"])
        edited_chapters[1] = "第二章改稿：港口发现的是青铜罗盘而非怀表。"
        patch_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": edited_chapters}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(patch_req, timeout=5) as resp:
            after_patch = json.loads(resp.read().decode("utf-8"))

        assert after_patch["chapter_summaries"][0] == "第一章人工摘要：钟声响起。"
        assert "青铜罗盘" in after_patch["chapter_summaries"][1]
        assert "旧怀表" not in after_patch["chapter_summaries"][1]
        assert after_patch["chapter_summaries"][2] == after_ch3["chapter_summaries"][2]

        # Continue again (Chapter 4) and verify writer sees updated Chapter 2 summary and preserved settings
        cont_req2 = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cont_req2, timeout=5) as resp:
            _read_sse_until_done(resp)

        assert "青铜罗盘" in captured_writer_prompts[-1]
        assert "旧怀表" not in captured_writer_prompts[-1]
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            final_saved = json.loads(resp.read().decode("utf-8"))
        assert len(final_saved["chapters"]) == 4
        assert len(final_saved["chapter_summaries"]) == 4
        assert final_saved["story_bible"] == "旧存档世界观：雾城钟楼。"
        assert final_saved["character_sheets"] == "旧存档人物：林川与沈砚。"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_single_chapter_task_progress_phases_pause_and_empty_stream_failure(tmp_path, monkeypatch):
    """Scenario 4: 单章进度各阶段、暂停请求语义以及无正文失败语义."""
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))

    planner_done = threading.Event()
    allow_outline = threading.Event()
    writer_started = threading.Event()
    allow_writer_finish = threading.Event()
    allow_showrunner = threading.Event()
    allow_save = threading.Event()

    class _SteppedSingleChapterGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1):
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Planner",
                    "story_title": "单章测试",
                    "story_brief": "测试简介",
                    "target_chapters": target_chapters,
                    "chapters": [],
                },
            }
            planner_done.set()
            allow_outline.wait(timeout=5)
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Outline Agent",
                    "plot_outline": "第一章大纲",
                    "target_chapters": target_chapters,
                    "chapters": [],
                },
            }
            writer_started.set()
            allow_writer_finish.wait(timeout=5)
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Chapter Writer",
                    "current_chapter_index": 1,
                    "current_chapter_draft": "第一章初稿。",
                    "chapters": [],
                    "target_chapters": target_chapters,
                },
            }
            allow_showrunner.wait(timeout=5)
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Showrunner",
                    "current_chapter_index": 1,
                    "current_chapter_draft": "第一章初稿。",
                    "chapters": ["第一章初稿。"],
                    "chapter_summaries": ["第一章摘要。"],
                    "showrunner_status": "Complete",
                    "final_manuscript": "# Chapter 1\n\n第一章初稿。",
                    "target_chapters": target_chapters,
                },
            }
            yield {
                "event": "story_complete",
                "data": {"target_chapters": target_chapters},
            }

    original_save = server_module.StoryAgentsRequestHandler._save_story

    def _gated_save(handler, payload, story_data):
        allow_save.wait(timeout=5)
        return original_save(handler, payload, story_data)

    monkeypatch.setattr(server_module.StoryAgentsRequestHandler, "_save_story", _gated_save)

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _SteppedSingleChapterGraph(overrides),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps(
                {
                    "prompt": "写一章悬疑。",
                    "chapters": 1,
                    "mode": "standard",
                    "confirm_outline": True,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        task_id = created["task_id"]

        # 1. After Planner: planning phase, progress == 15 (NOT 95%), current_chapter == 0
        assert planner_done.wait(timeout=5)
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
            snap_planner = json.loads(resp.read().decode("utf-8"))
        assert snap_planner["phase"] == "planning"
        assert snap_planner["stage"] == "策划中"
        assert snap_planner["current_chapter"] == 0
        assert snap_planner["progress"] == 15

        # 2. After Outline Agent: awaiting_outline, progress == 25
        allow_outline.set()
        deadline = time.time() + 5
        snap_outline = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_outline = json.loads(resp.read().decode("utf-8"))
            if snap_outline["status"] == "awaiting_outline":
                break
            time.sleep(0.02)
        assert snap_outline["status"] == "awaiting_outline"
        assert snap_outline["phase"] == "awaiting_outline"
        assert snap_outline["stage"] == "待确认大纲"
        assert snap_outline["progress"] == 25
        assert snap_outline["awaiting_outline"] is True

        # 3. Approve outline -> writing starts; request pause while Chapter Writer is running
        approve_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/approve-outline",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(approve_req, timeout=5) as resp:
            approved = json.loads(resp.read().decode("utf-8"))
        assert approved["status"] == "running"
        assert approved["phase"] == "writing"
        assert approved["current_chapter"] == 1
        assert approved["awaiting_outline"] is False

        assert writer_started.wait(timeout=5)
        pause_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/pause",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(pause_req, timeout=5) as resp:
            pause_pending = json.loads(resp.read().decode("utf-8"))
        assert pause_pending["status"] == "running"
        assert pause_pending["pause_requested"] is True
        assert pause_pending["stage"] == "等待当前步骤结束"

        # Let Chapter Writer finish -> task transitions to actually paused
        allow_writer_finish.set()
        deadline = time.time() + 5
        snap_paused = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_paused = json.loads(resp.read().decode("utf-8"))
            if snap_paused["status"] == "paused":
                break
            time.sleep(0.02)
        assert snap_paused["status"] == "paused"
        assert snap_paused["stage"] == "已暂停"
        assert snap_paused["phase"] == "writing"
        assert 28 <= snap_paused["progress"] <= 92

        # 4. Resume -> Showrunner completes -> saving phase (95%) until save succeeds
        allow_showrunner.set()
        resume_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/resume",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(resume_req, timeout=5) as resp:
            resumed = json.loads(resp.read().decode("utf-8"))
        assert resumed["status"] == "running"
        assert resumed["pause_requested"] is False

        deadline = time.time() + 5
        snap_saving = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_saving = json.loads(resp.read().decode("utf-8"))
            if snap_saving["phase"] == "saving":
                break
            time.sleep(0.02)
        assert snap_saving["phase"] == "saving"
        assert snap_saving["progress"] == 95
        assert snap_saving["status"] == "running"

        # 5. Allow save -> completed (100%) with story_id
        allow_save.set()
        deadline = time.time() + 5
        snap_done = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_done = json.loads(resp.read().decode("utf-8"))
            if snap_done["status"] == "completed":
                break
            time.sleep(0.02)
        assert snap_done["status"] == "completed"
        assert snap_done["phase"] == "completed"
        assert snap_done["progress"] == 100
        assert snap_done["story_id"]
        assert snap_done["completed_chapters"] == 1
    finally:
        allow_outline.set()
        allow_writer_finish.set()
        allow_showrunner.set()
        allow_save.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_task_fails_cleanly_when_stream_ends_without_manuscript(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))

    class _EmptyStreamGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1):
            yield {
                "event": "node_complete",
                "data": {"node": "Planner", "story_title": "空流测试", "target_chapters": target_chapters},
            }

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda overrides: _EmptyStreamGraph(overrides),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps({"prompt": "测试空流", "chapters": 1, "mode": "quick"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            task_id = json.loads(resp.read().decode("utf-8"))["task_id"]

        deadline = time.time() + 5
        snap = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap = json.loads(resp.read().decode("utf-8"))
            if snap["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)

        assert snap["status"] == "failed"
        assert snap["phase"] == "failed"
        assert snap["stage"] == "创作失败"
        assert snap["story_id"] is None
        assert snap["progress"] < 100
        assert any(event.get("event") == "error" for event in snap["events"])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_style_reference_ingress_normalization_and_merge_story_payloads(tmp_path, monkeypatch):
    raw_ref = "  开头第一句。\r\n第二句。  " + ("雨" * 1500)
    expected = normalize_style_reference(raw_ref)
    assert "\r" not in expected
    assert len(expected) == 1200

    # Request ingress normalizes style_reference
    overrides = build_request_overrides({"style_reference": raw_ref})
    assert overrides["style_reference"] == expected

    # build_runtime_config trusts ingress and does NOT re-normalize raw input
    cfg_raw = build_runtime_config(style_reference=raw_ref)
    assert cfg_raw["style_reference"] == raw_ref
    cfg_normalized = build_runtime_config(style_reference=overrides["style_reference"])
    assert cfg_normalized["style_reference"] == expected

    # Verify /api/storyagents/tasks invokes normalize_style_reference strictly ONCE (request ingress only)
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    norm_calls = []
    real_norm = server_module.normalize_style_reference

    def _spy_norm(value, max_chars=1200):
        norm_calls.append(value)
        return real_norm(value, max_chars=max_chars)

    monkeypatch.setattr(server_module, "normalize_style_reference", _spy_norm)
    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _FakeGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps(
                {
                    "prompt": "写悬疑",
                    "chapters": 1,
                    "mode": "quick",
                    "style_reference": raw_ref,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            task_id = json.loads(resp.read().decode("utf-8"))["task_id"]

        deadline = time.time() + 5
        snap = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap = json.loads(resp.read().decode("utf-8"))
            if snap["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)

        assert snap["status"] == "completed"
        assert len(norm_calls) == 1
        assert norm_calls[0] == raw_ref
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    merged = merge_story_payloads(
        {
            "story_title": "旧标题",
            "story_brief": "旧简介",
            "story_bible": "旧世界观",
            "character_sheets": "旧人物",
            "plot_outline": "一二章大纲",
            "continuity_notes": "旧备注",
            "chapters": ["第一章", "第二章正文包含旧铜锁"],
            "chapter_summaries": ["第一章摘要"],
            "_style_reference": expected,
        },
        {
            "story_title": "新标题",
            "story_brief": "新简介",
            "story_bible": "",
            "character_sheets": "",
            "plot_outline": "第三章大纲",
            "continuity_notes": "新备注",
            "chapters": ["第三章"],
            "chapter_summaries": ["第三章摘要"],
        },
    )
    assert merged["story_title"] == "旧标题"
    assert merged["story_brief"] == "旧简介"
    assert merged["story_bible"] == "旧世界观"
    assert merged["character_sheets"] == "旧人物"
    assert "一二章大纲" in merged["plot_outline"]
    assert "第三章大纲" in merged["plot_outline"]
    assert merged["continuity_notes"] == "旧备注\n\n新备注"
    assert merged["style_reference"] == expected
    assert len(merged["chapters"]) == 3
    assert len(merged["chapter_summaries"]) == 3
    assert merged["chapter_summaries"][0] == "第一章摘要"
    assert "旧铜锁" in merged["chapter_summaries"][1]
    assert merged["chapter_summaries"][2] == "第三章摘要"


def test_patch_rejects_empty_chapters_and_preserves_saved_file(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    story_id = "1700000010_空章节校验"
    story_path = tmp_path / f"{story_id}.json"
    original_data = {
        "story_title": "不可清空测试",
        "story_brief": "简介",
        "chapters": ["第一章正文完整。", "第二章正文完整。"],
        "chapter_summaries": ["第一章摘要", "第二章摘要"],
        "final_manuscript": "# Chapter 1\n\n第一章正文完整。\n\n# Chapter 2\n\n第二章正文完整。",
    }
    story_path.write_text(json.dumps(original_data, ensure_ascii=False), encoding="utf-8")

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _FakeGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        encoded_id = quote(story_id, safe="")
        for bad_chapters in (["", "第二章"], ["   "], [], ["第一章正文", "  \n\t  "]):
            patch_req = Request(
                f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
                data=json.dumps({"chapters": bad_chapters}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with pytest.raises(HTTPError) as exc_info:
                urlopen(patch_req, timeout=5)
            assert exc_info.value.code == 400
            err_body = json.loads(exc_info.value.read().decode("utf-8"))
            assert "不能为空" in err_body["error"]

        persisted = json.loads(story_path.read_text(encoding="utf-8"))
        assert persisted["chapters"] == original_data["chapters"]
        assert persisted["final_manuscript"] == original_data["final_manuscript"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_legacy_archive_rebuilds_stale_nonempty_final_manuscript_from_chapters(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    story_id = "1700000011_过期全文重建"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "钥匙重建测试",
                "chapters": ["桌上放着蓝钥匙。"],
                "final_manuscript": "# Chapter 1\n\n桌上放着红钥匙。",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _FakeGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        encoded_id = quote(story_id, safe="")
        with urlopen(f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}", timeout=5) as resp:
            loaded = json.loads(resp.read().decode("utf-8"))
        assert "蓝钥匙" in loaded["final_manuscript"]
        assert "红钥匙" not in loaded["final_manuscript"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_pause_during_outline_agent_stays_paused_after_approve_outline_until_resume(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))

    outline_started = threading.Event()
    allow_outline_finish = threading.Event()
    writer_entered = threading.Event()

    class _OutlinePauseGraph:
        def __init__(self, config):
            self.config = config

        def generate_story_stream(self, prompt, target_chapters=1):
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Planner",
                    "story_title": "大纲暂停测试",
                    "story_brief": "测试大纲阶段暂停。",
                    "target_chapters": target_chapters,
                    "chapters": [],
                },
            }
            outline_started.set()
            allow_outline_finish.wait(timeout=5)
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Outline Agent",
                    "plot_outline": "第一章大纲：雨夜开场。",
                    "target_chapters": target_chapters,
                    "chapters": [],
                },
            }
            writer_entered.set()
            yield {
                "event": "node_complete",
                "data": {
                    "node": "Chapter Writer",
                    "current_chapter_index": 1,
                    "current_chapter_draft": "第一章正文。",
                    "chapters": ["第一章正文。"],
                    "chapter_summaries": ["第一章摘要。"],
                    "showrunner_status": "Complete",
                    "final_manuscript": "# Chapter 1\n\n第一章正文。",
                    "target_chapters": target_chapters,
                },
            }
            yield {
                "event": "story_complete",
                "data": {"target_chapters": target_chapters},
            }

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _OutlinePauseGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        create_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks",
            data=json.dumps(
                {
                    "prompt": "测试大纲阶段暂停",
                    "chapters": 1,
                    "mode": "standard",
                    "confirm_outline": True,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(create_req, timeout=5) as resp:
            task_id = json.loads(resp.read().decode("utf-8"))["task_id"]

        assert outline_started.wait(timeout=5)

        # Request pause while Outline Agent is still executing
        pause_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/pause",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(pause_req, timeout=5) as resp:
            paused_during_outline = json.loads(resp.read().decode("utf-8"))
        assert paused_during_outline["pause_requested"] is True

        # Let Outline Agent finish -> transitions to awaiting_outline with pause_requested preserved
        allow_outline_finish.set()
        deadline = time.time() + 5
        snap_awaiting = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_awaiting = json.loads(resp.read().decode("utf-8"))
            if snap_awaiting["status"] == "awaiting_outline":
                break
            time.sleep(0.02)

        assert snap_awaiting["status"] == "awaiting_outline"
        assert snap_awaiting["phase"] == "awaiting_outline"
        assert snap_awaiting["awaiting_outline"] is True
        assert snap_awaiting["pause_requested"] is True
        assert snap_awaiting["stage"] == "待确认大纲（确认后将保持暂停）"

        # Approve outline -> must transition to paused and NOT start Chapter Writer yet
        approve_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/approve-outline",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(approve_req, timeout=5) as resp:
            snap_after_approve = json.loads(resp.read().decode("utf-8"))

        assert snap_after_approve["status"] == "paused"
        assert snap_after_approve["awaiting_outline"] is False
        assert snap_after_approve["pause_requested"] is True
        assert snap_after_approve["stage"] == "已暂停"
        assert snap_after_approve["progress"] == 25
        assert not writer_entered.wait(timeout=0.25)

        # Resume -> starts Chapter Writer and completes
        resume_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}/resume",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(resume_req, timeout=5) as resp:
            snap_resumed = json.loads(resp.read().decode("utf-8"))
        assert snap_resumed["status"] == "running"
        assert snap_resumed["pause_requested"] is False

        assert writer_entered.wait(timeout=5)
        deadline = time.time() + 5
        snap_done = {}
        while time.time() < deadline:
            with urlopen(f"http://127.0.0.1:{port}/api/storyagents/tasks/{task_id}", timeout=5) as resp:
                snap_done = json.loads(resp.read().decode("utf-8"))
            if snap_done["status"] == "completed":
                break
            time.sleep(0.02)
        assert snap_done["status"] == "completed"
        assert snap_done["story_id"]
    finally:
        allow_outline_finish.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_concurrent_patch_and_duplicate_continue_blocked_with_409(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    story_id = "1700000012_并发续写锁"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "并发保护测试",
                "story_brief": "测试简介",
                "chapters": ["第一章原文。"],
                "chapter_summaries": ["第一章摘要。"],
                "final_manuscript": "# Chapter 1\n\n第一章原文。",
                "_workflow_mode": "quick",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    continue_entered = threading.Event()
    allow_continue_finish = threading.Event()

    class _SlowContinueGraph(_FakeGraph):
        def generate_story_stream(self, prompt, target_chapters=1):
            continue_entered.set()
            allow_continue_finish.wait(timeout=5)
            yield from super().generate_story_stream(prompt, target_chapters)

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _SlowContinueGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    continue_result = {}

    def _run_continue():
        req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=10) as resp:
            continue_result["sse"] = _read_sse_until_done(resp)

    worker = threading.Thread(target=_run_continue, daemon=True)
    try:
        worker.start()
        assert continue_entered.wait(timeout=5)

        encoded_id = quote(story_id, safe="")
        # Concurrent PATCH must fail with 409 Conflict
        patch_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": ["试图覆盖第一章。"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with pytest.raises(HTTPError) as patch_exc:
            urlopen(patch_req, timeout=5)
        assert patch_exc.value.code == 409
        patch_err = json.loads(patch_exc.value.read().decode("utf-8"))
        assert patch_err["code"] == "story_locked"
        assert "续写" in patch_err["error"]

        # Duplicate concurrent continue must also fail with 409 Conflict
        dup_continue_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as dup_exc:
            urlopen(dup_continue_req, timeout=5)
        assert dup_exc.value.code == 409
        dup_err = json.loads(dup_exc.value.read().decode("utf-8"))
        assert dup_err["code"] == "story_locked"
        assert "续写" in dup_err["error"]

        # Release continuation -> finishes cleanly and file still has original Chapter 1 + new Chapter 2
        allow_continue_finish.set()
        worker.join(timeout=5)
        assert '"event": "story_saved"' in continue_result.get("sse", "")

        saved = json.loads(story_path.read_text(encoding="utf-8"))
        assert saved["chapters"] == ["第一章原文。", "Continuation chapter 1"]

        # Lock is released after continuation completes, so PATCH now succeeds
        post_patch_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": ["第一章修改后。", "Continuation chapter 1"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(post_patch_req, timeout=5) as resp:
            patched = json.loads(resp.read().decode("utf-8"))
        assert patched["chapters"][0] == "第一章修改后。"
    finally:
        allow_continue_finish.set()
        worker.join(timeout=2)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_patch_holds_write_lease_blocking_concurrent_continue_and_patch(tmp_path, monkeypatch):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    story_id = "1700000013_PATCH写锁互斥"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "写锁互斥测试",
                "story_brief": "测试 PATCH 持锁时阻塞续写与并发 PATCH",
                "chapters": ["第一章原文。"],
                "chapter_summaries": ["第一章摘要。"],
                "final_manuscript": "# Chapter 1\n\n第一章原文。",
                "_workflow_mode": "quick",
                "_updated_at": "2026-01-01 00:00:00.000001",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    patch_in_critical_section = threading.Event()
    allow_patch_finish = threading.Event()
    gate_armed = {"active": True}
    continue_calls = {"count": 0}

    real_read_story_file = server_module.StoryAgentsRequestHandler._read_story_file

    def _gated_read_story_file(handler, path):
        data = real_read_story_file(handler, path)
        if gate_armed["active"] and path == story_path:
            gate_armed["active"] = False
            patch_in_critical_section.set()
            allow_patch_finish.wait(timeout=5)
        return data

    monkeypatch.setattr(
        server_module.StoryAgentsRequestHandler,
        "_read_story_file",
        _gated_read_story_file,
    )

    class _CountingGraph(_FakeGraph):
        def generate_story_stream(self, prompt, target_chapters=1):
            continue_calls["count"] += 1
            yield from super().generate_story_stream(prompt, target_chapters)

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _CountingGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    encoded_id = quote(story_id, safe="")
    patch_result = {}

    def _run_patch():
        req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": ["第一章已由PATCH修改。"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(req, timeout=10) as resp:
            patch_result["body"] = json.loads(resp.read().decode("utf-8"))

    worker = threading.Thread(target=_run_patch, daemon=True)
    try:
        worker.start()
        assert patch_in_critical_section.wait(timeout=5)

        # While PATCH holds the write lease, /continue on the same story_id must fail with 409
        cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as cont_exc:
            urlopen(cont_req, timeout=5)
        assert cont_exc.value.code == 409
        cont_err = json.loads(cont_exc.value.read().decode("utf-8"))
        assert cont_err["code"] == "story_locked"
        assert continue_calls["count"] == 0

        # A second concurrent PATCH on the same story_id must also fail with 409
        second_patch = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"chapters": ["并发覆盖尝试。"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with pytest.raises(HTTPError) as patch_exc:
            urlopen(second_patch, timeout=5)
        assert patch_exc.value.code == 409
        patch_err = json.loads(patch_exc.value.read().decode("utf-8"))
        assert patch_err["code"] == "story_locked"

        # Release PATCH -> completes and releases write lease
        allow_patch_finish.set()
        worker.join(timeout=5)
        assert patch_result["body"]["chapters"] == ["第一章已由PATCH修改。"]

        # After PATCH releases the lease, /continue succeeds and builds on the patched chapter
        after_cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(after_cont_req, timeout=5) as resp:
            sse_text = _read_sse_until_done(resp)
        assert '"event": "story_saved"' in sse_text
        assert continue_calls["count"] == 1

        saved = json.loads(story_path.read_text(encoding="utf-8"))
        assert saved["chapters"] == ["第一章已由PATCH修改。", "Continuation chapter 1"]
    finally:
        allow_patch_finish.set()
        worker.join(timeout=2)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_stale_patch_retry_blocked_with_version_conflict_preserves_newer_chapters(
    tmp_path, monkeypatch
):
    monkeypatch.setitem(server_module.DEFAULT_STORY_CONFIG, "results_dir", str(tmp_path))
    story_id = "1700000014_乐观锁防覆盖"
    story_path = tmp_path / f"{story_id}.json"
    story_path.write_text(
        json.dumps(
            {
                "story_title": "乐观锁保护测试",
                "story_brief": "两客户端并发刷新与过期重试测试",
                "chapters": ["第一章原文。", "第二章原文。"],
                "chapter_summaries": ["第一章摘要。", "第二章摘要。"],
                "final_manuscript": "# Chapter 1\n\n第一章原文。\n\n# Chapter 2\n\n第二章原文。",
                "_workflow_mode": "quick",
                "_updated_at": "2026-01-01 00:00:00.000001",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    server = create_server(
        "127.0.0.1",
        0,
        graph_factory=lambda cfg: _FakeGraph(cfg),
        h5_dir=H5_DIR,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        encoded_id = quote(story_id, safe="")

        # Both Client A and Client B load the 2-chapter story at version T1
        with urlopen(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            timeout=5,
        ) as resp:
            initial_story = json.loads(resp.read().decode("utf-8"))
        t1 = initial_story["_updated_at"]
        assert len(initial_story["chapters"]) == 2

        # Client A continues to 3 chapters -> updates _updated_at to T2
        cont_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/continue",
            data=json.dumps({"story_id": story_id, "continue_chapters": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cont_req, timeout=5) as resp:
            sse_text = _read_sse_until_done(resp)
        assert '"event": "story_saved"' in sse_text

        with urlopen(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            timeout=5,
        ) as resp:
            after_continue = json.loads(resp.read().decode("utf-8"))
        t2 = after_continue["_updated_at"]
        assert t2 != t1
        assert len(after_continue["chapters"]) == 3
        assert after_continue["chapters"][2] == "Continuation chapter 1"

        # Client B retries stale PATCH (2 chapters) using expected_updated_at=T1,
        # expected_chapter_count=2, and both together -> all must fail with 409 version_conflict
        stale_payloads = [
            {
                "chapters": ["第一章客户端B旧稿。", "第二章原文。"],
                "expected_updated_at": t1,
            },
            {
                "chapters": ["第一章客户端B旧稿。", "第二章原文。"],
                "expected_chapter_count": 2,
            },
            {
                "chapters": ["第一章客户端B旧稿。", "第二章原文。"],
                "expected_updated_at": t1,
                "expected_chapter_count": 2,
            },
        ]
        for stale_body in stale_payloads:
            stale_req = Request(
                f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
                data=json.dumps(stale_body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with pytest.raises(HTTPError) as exc_info:
                urlopen(stale_req, timeout=5)
            assert exc_info.value.code == 409
            err = json.loads(exc_info.value.read().decode("utf-8"))
            assert err["code"] == "version_conflict"
            assert err["current_updated_at"] == t2
            assert err["current_chapter_count"] == 3

        # Confirm the 3rd chapter on disk is completely untouched
        persisted_after_conflicts = json.loads(story_path.read_text(encoding="utf-8"))
        assert persisted_after_conflicts["chapters"] == [
            "第一章原文。",
            "第二章原文。",
            "Continuation chapter 1",
        ]
        assert persisted_after_conflicts["_updated_at"] == t2

        # Client B refreshes to T2 & 3 chapters and merges its edit -> succeeds with bumped _updated_at
        fresh_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps(
                {
                    "chapters": [
                        "第一章客户端B合并后的修改。",
                        "第二章原文。",
                        "Continuation chapter 1",
                    ],
                    "expected_updated_at": t2,
                    "expected_chapter_count": 3,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(fresh_req, timeout=5) as resp:
            merged_resp = json.loads(resp.read().decode("utf-8"))
        t3 = merged_resp["_updated_at"]
        assert t3 != t2
        assert merged_resp["chapters"] == [
            "第一章客户端B合并后的修改。",
            "第二章原文。",
            "Continuation chapter 1",
        ]

        # Backward-compatible PATCH omitting both expected_* fields still succeeds
        compat_req = Request(
            f"http://127.0.0.1:{port}/api/storyagents/stories/{encoded_id}",
            data=json.dumps({"story_title": "兼容无版本字段标题"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(compat_req, timeout=5) as resp:
            compat_resp = json.loads(resp.read().decode("utf-8"))
        assert compat_resp["story_title"] == "兼容无版本字段标题"
        assert compat_resp["_updated_at"] != t3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
