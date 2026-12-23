from storyagents.orchestration.prompts import (
    actual_chapter_number,
    character_prompt,
    extract_style_profile,
    format_recent_summaries,
    format_style_reference_block,
    get_chapter_length_instruction,
    outline_prompt,
    reviewer_prompt,
    showrunner_prompt,
    worldbuilder_prompt,
    writer_prompt,
)
from storyagents.orchestration.formatting import (
    ensure_chapter_summaries,
    normalize_chapter_text,
    normalize_style_reference,
    render_manuscript,
    summarize_chapter_fallback,
)
from storyagents.orchestration.roles import (
    _apply_character,
    _apply_outline,
    _apply_planner,
    _apply_reviewer,
    _apply_showrunner,
    _apply_worldbuilder,
    _apply_writer,
)
from storyagents.orchestration.routing import StoryConditionalLogic
from storyagents.orchestration.state import create_initial_state
from storyagents.orchestration.story_graph import StoryAgentsGraph
from storyagents.orchestration.workflow import StoryWorkflow
from storyagents.schemas import (
    ChapterBeat,
    ChapterReview,
    CharacterBundle,
    ReviewVerdict,
    ShowrunnerDecision,
    ShowrunnerStatus,
    StoryOutline,
    StoryPlan,
    StoryWorld,
)


class _FakeRoleAgent:
    """Deterministic stand-in for AgentScope role agents in unit tests."""

    def __init__(self, name: str):
        self.name = name

    async def run(self, state):
        if self.name == "Planner":
            plan = StoryPlan(
                title="The Salt Tower",
                premise="A courier discovers a drowned city's memory archive can rewrite grief.",
                genre="Speculative mystery",
                tone="Lyrical and tense",
                audience="Adult crossover readers",
                pov="Close third person",
                tense="Past tense",
                core_conflict="The protagonist must decide whether truth is worth reopening collective trauma.",
                must_include=["A submerged library", "A choice that costs a friendship"],
                target_chapters=state["target_chapters"],
            )
            return _apply_planner(state, plan, "", {})

        if self.name == "Worldbuilder":
            world = StoryWorld(
                world_summary="A coastal city survives by harvesting memories from flooded ruins.",
                rules=["Memories decay when exposed to direct sunlight."],
                key_locations=["The salt tower archive"],
                conflict_engine="Recovered memories destabilize political myths.",
            )
            from storyagents.orchestration.roles import _apply_worldbuilder

            return _apply_worldbuilder(state, world, "", {})

        if self.name == "Character Designer":
            bundle = CharacterBundle(
                protagonist="Mira, a disciplined courier.",
                antagonist="Archivist Vey.",
                supporting_cast=["Jun, Mira's engineer friend."],
                relationship_web="Trust frays under public pressure.",
            )
            from storyagents.orchestration.roles import _apply_character

            return _apply_character(state, bundle, "", {})

        if self.name == "Outline Agent":
            outline = StoryOutline(
                logline="A courier risks the city's fragile peace by uncovering a drowned memory.",
                act_structure="Chapter one opens the mystery; chapter two forces the public choice.",
                chapter_beats=[
                    ChapterBeat(
                        chapter_number=idx,
                        title=f"Beat {idx}",
                        objective=f"Objective {idx}",
                        conflict=f"Conflict {idx}",
                        ending_hook=f"Hook {idx}",
                    )
                    for idx in range(1, state["target_chapters"] + 1)
                ],
            )
            return _apply_outline(state, outline, "", {})

        if self.name == "Chapter Writer":
            chapter_number = state["current_chapter_index"]
            text = (
                f"Chapter {chapter_number}\n\n"
                f"Mira enters the scene for chapter {chapter_number} and makes a costly choice."
            )
            return _apply_writer(state, None, text, {})

        if self.name == "Continuity Reviewer":
            chapter_number = state["current_chapter_index"]
            review = ChapterReview(
                verdict=ReviewVerdict.APPROVE,
                continuity_notes=f"Chapter {chapter_number} locks in Mira's distrust.",
                revision_instructions="Ready to keep.",
                chapter_summary=f"Approved summary for chapter {chapter_number}.",
            )
            return _apply_reviewer(state, review, "", {})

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
                editorial_note=f"Chapter {current} lands the intended turn cleanly.",
                next_chapter_focus=(
                    "Escalate the emotional cost of telling the truth."
                    if status == ShowrunnerStatus.CONTINUE
                    else "Close the run with the consequences now in motion."
                ),
            )
            return _apply_showrunner(
                state,
                decision,
                decision.editorial_note,
                {"max_revision_rounds": 2},
            )

        raise AssertionError(f"Unexpected role: {self.name}")


def _fake_agents(include_worldbuilding: bool = False, include_review: bool = False):
    names = ["Planner", "Outline Agent", "Chapter Writer", "Showrunner"]
    if include_worldbuilding:
        names = [
            "Planner",
            "Worldbuilder",
            "Character Designer",
            "Outline Agent",
            "Chapter Writer",
            "Showrunner",
        ]
    if include_review:
        names = [
            "Planner",
            "Worldbuilder",
            "Character Designer",
            "Outline Agent",
            "Chapter Writer",
            "Continuity Reviewer",
            "Showrunner",
        ]
    return {name: _FakeRoleAgent(name) for name in names}


def test_story_propagator_initial_state():
    state = create_initial_state("Write me a flooded-city mystery.", 2)

    assert state["target_chapters"] == 2
    assert state["target_chapter_length"] == 1500
    assert state["current_chapter_index"] == 1
    assert state["chapters"] == []
    assert state["revision_count"] == 0


def test_manuscript_format_removes_duplicate_agent_heading():
    chapters = ["# Chapter 1\n\nA complete first chapter.", "第二章正文。"]

    assert normalize_chapter_text(chapters[0]) == "A complete first chapter."
    assert render_manuscript(chapters) == (
        "# Chapter 1\n\nA complete first chapter.\n\n"
        "# Chapter 2\n\n第二章正文。"
    )


def test_chapter_length_instruction_uses_language_appropriate_units():
    state = create_initial_state("Write a mystery.", 1, target_chapter_length=2000)

    english = get_chapter_length_instruction(state, {"output_language": "English"})
    chinese = get_chapter_length_instruction(state, {"output_language": "Chinese"})

    assert "between 1700 and 2300 words" in english
    assert "between 1700 and 2300 non-whitespace characters" in chinese


def test_writer_receives_reference_author_guidance():
    state = create_initial_state("Write a story.", 1)
    prompt = writer_prompt(
        state,
        {
            "output_language": "Chinese",
            "author_style_label": "苏童",
            "author_style_guidance": "favor sensory imagery and family undercurrents",
        },
    )

    assert "Reference author: 苏童" in prompt
    assert "original plot, characters, scenes, and wording" in prompt


def test_planner_cannot_override_requested_chapter_count():
    state = create_initial_state("Write exactly two chapters.", 2)
    plan = StoryPlan(
        title="The Salt Tower",
        premise="A courier discovers a drowned memory archive.",
        genre="Speculative mystery",
        tone="Tense",
        audience="Adult readers",
        pov="Close third person",
        tense="Past tense",
        core_conflict="Truth threatens the city's fragile peace.",
        must_include=[],
        target_chapters=12,
    )

    updates = _apply_planner(state, plan, "", {})
    state.update(updates)

    assert state["target_chapters"] == 2
    assert "target_chapters" not in updates


def test_story_conditional_logic_routes_revision_loop():
    logic = StoryConditionalLogic(max_revision_rounds=2)

    assert logic.after_reviewer({"reviewer_verdict": "Revise", "revision_count": 1}) == "Chapter Writer"
    assert logic.after_reviewer({"reviewer_verdict": "Revise", "revision_count": 2}) == "Showrunner"
    assert logic.after_showrunner(
        {"showrunner_status": "Continue", "chapters": ["c1"], "target_chapters": 2}
    ) == "Chapter Writer"
    assert logic.after_showrunner(
        {"showrunner_status": "Continue", "chapters": ["c1", "c2"], "target_chapters": 2}
    ) == "__end__"


def test_story_graph_runs_two_chapters_end_to_end():
    workflow = StoryWorkflow(
        deep_model=None,
        quick_model=None,
        config={"max_revision_rounds": 2, "output_language": "English", "workflow_mode": "quick"},
        role_agents=_fake_agents(),
    )
    graph = StoryAgentsGraph(
        config={
            "max_revision_rounds": 2,
            "output_language": "English",
            "workflow_mode": "quick",
            "target_chapters": 2,
            "results_dir": ".",
            "llm_provider": "deepseek",
            "deep_think_llm": "deepseek-chat",
            "quick_think_llm": "deepseek-chat",
        },
        workflow=workflow,
    )

    result, manuscript = graph.generate_story(
        "Write a two-chapter speculative mystery about archived memories.",
        target_chapters=2,
    )

    assert result["story_title"] == "The Salt Tower"
    assert len(result["chapters"]) == 2
    assert "Chapter 1" in manuscript
    assert "Chapter 2" in manuscript
    assert result["showrunner_status"] == "Complete"


def test_story_graph_stream_emits_node_events():
    workflow = StoryWorkflow(
        deep_model=None,
        quick_model=None,
        config={"max_revision_rounds": 2, "output_language": "English", "workflow_mode": "quick"},
        role_agents=_fake_agents(),
    )
    graph = StoryAgentsGraph(
        config={
            "max_revision_rounds": 2,
            "output_language": "English",
            "workflow_mode": "quick",
            "target_chapters": 1,
            "results_dir": ".",
            "llm_provider": "deepseek",
            "deep_think_llm": "deepseek-chat",
            "quick_think_llm": "deepseek-chat",
        },
        workflow=workflow,
    )

    events = list(
        graph.generate_story_stream(
            "Write a one-chapter story.",
            target_chapters=1,
        )
    )
    node_names = [
        event["data"]["node"]
        for event in events
        if event["event"] == "node_complete"
    ]
    assert node_names == ["Planner", "Outline Agent", "Chapter Writer", "Showrunner"]
    assert events[-1]["event"] == "story_complete"


def test_format_recent_summaries_uses_exact_one_based_chapter_numbers():
    assert "Chapter 1 summary:\nFirst twist." in format_recent_summaries(["First twist."])
    assert "Chapter 2 summary:" not in format_recent_summaries(["First twist."])

    five_summaries = [f"Summary {i}" for i in range(1, 6)]
    rendered = format_recent_summaries(five_summaries, limit=3)
    assert "Chapter 3 summary:\nSummary 3" in rendered
    assert "Chapter 4 summary:\nSummary 4" in rendered
    assert "Chapter 5 summary:\nSummary 5" in rendered
    assert "Chapter 6 summary:" not in rendered


def test_showrunner_archives_reviewer_summary_and_preserves_ending_twist():
    twist = "章末反转：失踪者竟是十年前已经死亡的父亲。"
    opening = "第一章开头，林川在暴雨夜翻开旧档案。" + ("雨声敲打着玻璃窗。" * 40)
    chapter_text = f"{opening}\n\n{twist}"

    state = create_initial_state("悬疑测试", 2)
    state["current_chapter_draft"] = chapter_text
    review = ChapterReview(
        verdict=ReviewVerdict.APPROVE,
        continuity_notes="林川确认父亲还活着。",
        revision_instructions="通过。",
        chapter_summary=f"林川调查失踪案，{twist}",
    )
    state.update(_apply_reviewer(state, review, "", {}))

    decision = ShowrunnerDecision(
        status=ShowrunnerStatus.CONTINUE,
        editorial_note="第一章反转到位。",
        next_chapter_focus="第二章追查父亲失踪真相。",
    )
    updates = _apply_showrunner(state, decision, decision.editorial_note, {"max_revision_rounds": 2})
    state.update(updates)

    assert len(state["chapter_summaries"]) == 1
    assert twist in state["chapter_summaries"][0]
    assert state["current_chapter_summary"] == ""

    next_prompt = writer_prompt(state, {"output_language": "Chinese"})
    assert "Chapter 1 summary:" in next_prompt
    assert twist in next_prompt


def test_fallback_summary_retains_opening_and_closing_twist_without_reviewer():
    opening = "序幕：雾气笼罩着港口灯塔。"
    filler = "海风整夜吹过防波堤，潮水一浪接着一浪拍打着石阶。" * 25
    ending_twist = "尾声反转：怀表背面刻着的正是林川自己的名字。"
    chapter = f"{opening}\n{filler}\n{ending_twist}"

    fallback = summarize_chapter_fallback(chapter, max_chars=240)
    assert "雾气笼罩着港口灯塔" in fallback
    assert "林川自己的名字" in fallback
    assert len(fallback) <= 240

    archived = ensure_chapter_summaries([chapter], [])
    assert len(archived) == 1
    assert "林川自己的名字" in archived[0]

    # Free-text reviewer fallback must also retain the ending twist.
    state = create_initial_state("悬疑测试", 2)
    state["current_chapter_draft"] = chapter
    fallback_review = _apply_reviewer(state, None, "APPROVE: looks solid.", {})
    assert "林川自己的名字" in fallback_review["current_chapter_summary"]


def test_writer_prompt_inherits_confirmed_style_reference_distinctly():
    sample_a = "“别回头。”他压低声音。“门开了。”我握紧钥匙，快步跨出门槛。"
    sample_b = (
        "暮色像一层微凉的灰尘落在旧码头上，远处的渡轮缓缓拉响汽笛，"
        "她在湿润的石阶旁站了许久，听着潮水沿着青苔一点点退去，心里却没有半分波澜。"
    )

    profile_a = extract_style_profile(sample_a)
    profile_b = extract_style_profile(sample_b)
    assert profile_a and profile_b
    assert profile_a != profile_b
    assert "First-person" in profile_a
    assert "Third-person" in profile_b

    block_a = format_style_reference_block(sample_a)
    assert sample_a in block_a

    state_a = create_initial_state("写悬疑", 1, style_reference=sample_a)
    state_b = create_initial_state("写悬疑", 1, style_reference=sample_b)
    prompt_a = writer_prompt(state_a, {"output_language": "Chinese"})
    prompt_b = writer_prompt(state_b, {"output_language": "Chinese"})

    assert prompt_a != prompt_b
    assert sample_a in prompt_a
    assert sample_b in prompt_b
    assert sample_a not in prompt_b


def test_deep_workflow_archives_reviewer_summaries_end_to_end():
    workflow = StoryWorkflow(
        deep_model=None,
        quick_model=None,
        config={
            "max_revision_rounds": 2,
            "output_language": "English",
            "workflow_mode": "deep",
            "style_reference": "I kept walking until the rain erased my footsteps.",
        },
        role_agents=_fake_agents(include_worldbuilding=True, include_review=True),
    )
    graph = StoryAgentsGraph(
        config={
            "max_revision_rounds": 2,
            "output_language": "English",
            "workflow_mode": "deep",
            "target_chapters": 2,
            "results_dir": ".",
            "llm_provider": "deepseek",
            "deep_think_llm": "deepseek-chat",
            "quick_think_llm": "deepseek-chat",
            "style_reference": "I kept walking until the rain erased my footsteps.",
        },
        workflow=workflow,
    )

    result, _ = graph.generate_story("Write a mystery.", target_chapters=2)
    assert result["chapter_summaries"] == [
        "Approved summary for chapter 1.",
        "Approved summary for chapter 2.",
    ]
    assert result["style_reference"] == "I kept walking until the rain erased my footsteps."


def test_create_initial_state_seeds_continuation_context_without_re_normalizing_style():
    raw_style = "  第一行\r\n第二行  " + ("字" * 1500)
    normalized_style = normalize_style_reference(raw_style)
    assert "\r" not in normalized_style
    assert len(normalized_style) <= 1200

    # create_initial_state trusts ingress normalization and does not re-normalize internally
    passthrough_state = create_initial_state("续写", target_chapters=1, style_reference=raw_style)
    assert passthrough_state["style_reference"] == raw_style

    prior_ch1 = "第一章开头：雨夜港口出现一艘无名铁船。"
    prior_ch2 = "第二章开头：林川追查船员名单。"
    prior_ch3 = ("第三章中段排查线索。" * 40) + "\n\n章末线索：怀表背面刻着编号K-7049。"

    state = create_initial_state(
        "续写两章",
        target_chapters=2,
        style_reference=normalized_style,
        continuation_context={
            "chapters": [prior_ch1, prior_ch2, prior_ch3],
            "chapter_summaries": ["第一章摘要：无名铁船抵港。"],
            "continuity_notes": "林川左肩带伤，不能举枪。",
            "story_bible": "雾港每逢涨潮封锁码头。",
            "character_sheets": "林川：刑警；沈砚：档案员。",
            "story_title": "雾港残卷",
        },
    )

    assert state["style_reference"] == normalized_style
    assert state["prior_chapter_count"] == 3
    assert len(state["prior_chapter_summaries"]) == 3
    assert state["prior_chapter_summaries"][0] == "第一章摘要：无名铁船抵港。"
    assert "林川追查船员名单" in state["prior_chapter_summaries"][1]
    assert "K-7049" in state["prior_chapter_summaries"][2]
    assert "K-7049" in state["prior_closing_excerpt"]
    assert len(state["prior_closing_excerpt"]) <= 500
    assert state["chapters"] == []
    assert state["chapter_summaries"] == []
    assert state["current_chapter_index"] == 1
    assert actual_chapter_number(state) == 4
    assert state["story_bible"] == "雾港每逢涨潮封锁码头。"
    assert state["character_sheets"] == "林川：刑警；沈砚：档案员。"
    assert state["continuity_notes"] == "林川左肩带伤，不能举枪。"
    assert state["story_title"] == "雾港残卷"


def test_continuation_workflow_passes_prior_ending_and_advances_actual_chapter_numbers():
    captured_outline_prompts = []
    captured_writer_prompts = []
    captured_showrunner_prompts = []

    ch3_unique_clue = "章末独有线索：地下闸门密码刻在铜钥匙内侧，编号X-991。"
    ch4_unique_ending = "第四章收尾反转：沈砚悄悄把真正底片塞进了通风口。"
    confirmed_style = "“别开灯。”我攥着湿透的信封，听见走廊尽头传来铁门轻响。"

    class _CapturingContinuationAgent:
        def __init__(self, name: str, config: dict):
            self.name = name
            self.config = config

        async def run(self, state):
            if self.name == "Planner":
                # Deliberately omit ch3_unique_clue from story_brief to prove writer gets it directly.
                plan = StoryPlan(
                    title="误报的新标题",
                    premise="主角继续调查港口案件。",
                    genre="悬疑",
                    tone="紧张",
                    audience="成人",
                    pov="第一人称",
                    tense="过去时",
                    core_conflict="寻找幕后真相。",
                    must_include=["港口夜色"],
                    target_chapters=state["target_chapters"],
                )
                return _apply_planner(state, plan, "", self.config)

            if self.name == "Outline Agent":
                captured_outline_prompts.append(outline_prompt(state, self.config))
                start = state.get("prior_chapter_count", 0) + 1
                outline = StoryOutline(
                    logline="续写两章收束港口谜团。",
                    act_structure="第四章潜入闸门，第五章揭露真相。",
                    chapter_beats=[
                        ChapterBeat(
                            chapter_number=start + idx,
                            title=f"第{start + idx}章要点",
                            objective=f"推进第{start + idx}章目标",
                            conflict=f"第{start + idx}章冲突",
                            ending_hook=f"第{start + idx}章悬念",
                        )
                        for idx in range(state["target_chapters"])
                    ],
                )
                return _apply_outline(state, outline, "", self.config)

            if self.name == "Chapter Writer":
                prompt = writer_prompt(state, self.config)
                captured_writer_prompts.append(prompt)
                actual = actual_chapter_number(state)
                if actual == 4:
                    body = ("第四章展开调查。" * 35) + "\n\n" + ch4_unique_ending
                else:
                    body = f"第{actual}章承接通风口底片线索，揭开真相。"
                return _apply_writer(state, None, f"# Chapter {actual}\n\n{body}", self.config)

            if self.name == "Showrunner":
                captured_showrunner_prompts.append(showrunner_prompt(state, self.config))
                current = state["current_chapter_index"]
                total = state["target_chapters"]
                status = (
                    ShowrunnerStatus.CONTINUE
                    if current < total
                    else ShowrunnerStatus.COMPLETE
                )
                decision = ShowrunnerDecision(
                    status=status,
                    editorial_note=f"第 {actual_chapter_number(state)} 章完成。",
                    next_chapter_focus="紧接上一章末尾的通风口线索。",
                )
                return _apply_showrunner(state, decision, decision.editorial_note, self.config)

            raise AssertionError(f"Unexpected role: {self.name}")

    config = {
        "max_revision_rounds": 2,
        "output_language": "Chinese",
        "workflow_mode": "quick",
        "target_chapters": 2,
        "target_chapter_length": 1500,
        "style_reference": confirmed_style,
        "results_dir": ".",
        "llm_provider": "deepseek",
        "deep_think_llm": "deepseek-chat",
        "quick_think_llm": "deepseek-chat",
        "continuation_context": {
            "story_title": "雾港残卷",
            "story_bible": "潮汐钟楼控制全城水闸。",
            "character_sheets": "林川：刑警；沈砚：档案员。",
            "continuity_notes": "林川左肩受伤。",
            "chapters": [
                "第一章：林川在旧码头发现匿名信。",
                "第二章：沈砚交出半张水闸图纸。",
                ("第三章在雾气中搜查地下室。" * 45) + "\n\n" + ch3_unique_clue,
            ],
            "chapter_summaries": [
                "第一章摘要：旧码头出现匿名信。",
                "第二章摘要：沈砚提供半张水闸图纸。",
                "第三章摘要：地下室搜查发现异常闸门。",
            ],
            "style_reference": confirmed_style,
        },
    }
    role_agents = {
        name: _CapturingContinuationAgent(name, config)
        for name in ("Planner", "Outline Agent", "Chapter Writer", "Showrunner")
    }
    workflow = StoryWorkflow(
        deep_model=None,
        quick_model=None,
        config=config,
        role_agents=role_agents,
    )
    graph = StoryAgentsGraph(config=config, workflow=workflow)

    result, _ = graph.generate_story("继续写两章", target_chapters=2)

    # New run produces ONLY the 2 newly written chapters (no duplicate old chapters)
    assert len(result["chapters"]) == 2
    assert len(result["chapter_summaries"]) == 2
    assert result["story_title"] == "雾港残卷"
    # Quick mode skips Worldbuilder & Character Designer, so seeded settings must remain intact
    assert result["story_bible"] == "潮汐钟楼控制全城水闸。"
    assert result["character_sheets"] == "林川：刑警；沈砚：档案员。"

    # Outline prompt receives prior context and requests Chapters 4 through 5
    assert len(captured_outline_prompts) == 1
    assert "Chapters 4 through 5" in captured_outline_prompts[0]
    assert ch3_unique_clue in captured_outline_prompts[0]

    # Chapter 4 writer prompt directly receives Ch 3 ending clue, recent 3 summaries, continuity notes, and style reference
    assert len(captured_writer_prompts) == 2
    ch4_prompt = captured_writer_prompts[0]
    assert "Write Chapter 4 in polished prose." in ch4_prompt
    assert "Chapter 1 summary:\n第一章摘要：旧码头出现匿名信。" in ch4_prompt
    assert "Chapter 2 summary:\n第二章摘要：沈砚提供半张水闸图纸。" in ch4_prompt
    assert "Chapter 3 summary:\n第三章摘要：地下室搜查发现异常闸门。" in ch4_prompt
    assert ch3_unique_clue in ch4_prompt
    assert "林川左肩受伤。" in ch4_prompt
    assert confirmed_style in ch4_prompt

    # Chapter 5 writer prompt receives Ch 2-4 summaries and Ch 4's closing excerpt with actual chapter 5
    ch5_prompt = captured_writer_prompts[1]
    assert "Write Chapter 5 in polished prose." in ch5_prompt
    assert "Chapter 1 summary:" not in ch5_prompt
    assert "Chapter 2 summary:" in ch5_prompt
    assert "Chapter 3 summary:" in ch5_prompt
    assert "Chapter 4 summary:" in ch5_prompt
    assert ch4_unique_ending in ch5_prompt

    # Showrunner prompts use actual chapter numbers (4 of 5, 5 of 5)
    assert "Current chapter: 4 of 5" in captured_showrunner_prompts[0]
    assert "Current chapter: 5 of 5" in captured_showrunner_prompts[1]

    # Reviewer prompt also reflects actual chapter numbers
    review_state = create_initial_state(
        "续写",
        target_chapters=2,
        continuation_context={"chapters": ["c1", "c2", "c3"]},
    )
    review_state["current_chapter_draft"] = "第四章正文"
    assert "Current chapter: 4 of 5" in reviewer_prompt(review_state, config)


def test_standard_and_deep_continuation_preserve_existing_story_bible_and_character_sheets():
    for mode in ("standard", "deep"):
        captured_world_prompts = []
        captured_char_prompts = []
        captured_writer_prompts = []

        class _CanonPreservingAgent:
            def __init__(self, name: str, config: dict):
                self.name = name
                self.config = config

            async def run(self, state):
                if self.name == "Planner":
                    # Deliberately omit existing story_bible ("雾城钟楼") and character_sheets ("林川与沈砚")
                    plan = StoryPlan(
                        title="被忽略的新标题",
                        premise="雨夜调查继续推进。",
                        genre="悬疑",
                        tone="冷静",
                        audience="成人",
                        pov="第三人称",
                        tense="过去时",
                        core_conflict="追查新线索。",
                        must_include=["雨夜追查"],
                        target_chapters=state["target_chapters"],
                    )
                    return _apply_planner(state, plan, "", self.config)

                if self.name == "Worldbuilder":
                    captured_world_prompts.append(worldbuilder_prompt(state, self.config))
                    # Deliberately return new world text WITHOUT "雾城钟楼"
                    world = StoryWorld(
                        world_summary="续写新增场景：旧船坞地窖在涨潮时会被淹没。",
                        rules=["潮汐退去后地窖铁门才会开启。"],
                        key_locations=["旧船坞地窖"],
                        conflict_engine="新线索藏在潮水退去后的地窖深处。",
                    )
                    return _apply_worldbuilder(state, world, "", self.config)

                if self.name == "Character Designer":
                    captured_char_prompts.append(character_prompt(state, self.config))
                    # Deliberately return new cast text WITHOUT "林川与沈砚"
                    bundle = CharacterBundle(
                        protagonist="续写新增线人周伯，掌握旧船坞钥匙。",
                        antagonist="匿名船主。",
                        supporting_cast=["守闸人老郑。"],
                        relationship_web="周伯对匿名船主心存戒备。",
                    )
                    return _apply_character(state, bundle, "", self.config)

                if self.name == "Outline Agent":
                    start = state.get("prior_chapter_count", 0) + 1
                    outline = StoryOutline(
                        logline="续写推进。",
                        act_structure="单章推进。",
                        chapter_beats=[
                            ChapterBeat(
                                chapter_number=start,
                                title=f"第{start}章",
                                objective="调查地窖",
                                conflict="潮汐逼近",
                                ending_hook="发现新证物",
                            )
                        ],
                    )
                    return _apply_outline(state, outline, "", self.config)

                if self.name == "Chapter Writer":
                    captured_writer_prompts.append(writer_prompt(state, self.config))
                    actual = actual_chapter_number(state)
                    return _apply_writer(
                        state,
                        None,
                        f"# Chapter {actual}\n\n第{actual}章正文。",
                        self.config,
                    )

                if self.name == "Continuity Reviewer":
                    review = ChapterReview(
                        verdict=ReviewVerdict.APPROVE,
                        continuity_notes="设定连贯。",
                        revision_instructions="通过。",
                        chapter_summary="续写章节摘要。",
                    )
                    return _apply_reviewer(state, review, "", self.config)

                if self.name == "Showrunner":
                    decision = ShowrunnerDecision(
                        status=ShowrunnerStatus.COMPLETE,
                        editorial_note="续写完成。",
                        next_chapter_focus="收束线索。",
                    )
                    return _apply_showrunner(state, decision, decision.editorial_note, self.config)

                raise AssertionError(f"Unexpected role: {self.name}")

        config = {
            "max_revision_rounds": 2,
            "output_language": "Chinese",
            "workflow_mode": mode,
            "target_chapters": 1,
            "target_chapter_length": 1500,
            "results_dir": ".",
            "llm_provider": "deepseek",
            "deep_think_llm": "deepseek-chat",
            "quick_think_llm": "deepseek-chat",
            "continuation_context": {
                "story_title": "雾城档案",
                "story_bible": "既有世界观：雾城钟楼每逢午夜鸣响三次。",
                "character_sheets": "既有主要人物：林川与沈砚联手查案。",
                "continuity_notes": "林川左臂有伤。",
                "chapters": ["第一章：林川与沈砚登上雾城钟楼。"],
                "chapter_summaries": ["第一章摘要：登上雾城钟楼。"],
            },
        }
        roles = [
            "Planner",
            "Worldbuilder",
            "Character Designer",
            "Outline Agent",
            "Chapter Writer",
            "Showrunner",
        ]
        if mode == "deep":
            roles.append("Continuity Reviewer")

        workflow = StoryWorkflow(
            deep_model=None,
            quick_model=None,
            config=config,
            role_agents={name: _CanonPreservingAgent(name, config) for name in roles},
        )
        graph = StoryAgentsGraph(config=config, workflow=workflow)

        result, _ = graph.generate_story("继续写一章", target_chapters=1)

        assert len(captured_world_prompts) == 1
        assert "雾城钟楼" in captured_world_prompts[0]
        assert len(captured_char_prompts) == 1
        assert "林川与沈砚" in captured_char_prompts[0]
        assert "雾城钟楼" in captured_char_prompts[0]

        assert len(captured_writer_prompts) == 1
        assert "雾城钟楼" in captured_writer_prompts[0]
        assert "林川与沈砚" in captured_writer_prompts[0]
        assert "旧船坞地窖" in captured_writer_prompts[0]
        assert "周伯" in captured_writer_prompts[0]

        assert "雾城钟楼" in result["story_bible"]
        assert "旧船坞地窖" in result["story_bible"]
        assert "林川与沈砚" in result["character_sheets"]
        assert "周伯" in result["character_sheets"]
