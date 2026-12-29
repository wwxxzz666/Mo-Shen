"""Prompt builders for AgentScope story roles."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .formatting import normalize_chapter_text


def get_language_instruction(config: dict) -> str:
    language = config.get("output_language", "English").strip()
    language_instruction = "" if language.lower() == "english" else f" Write your response in {language}."
    style_guidance = str(config.get("author_style_guidance", "") or "").strip()
    if not style_guidance:
        return language_instruction
    style_label = str(config.get("author_style_label", "") or "reference author").strip()
    return (
        f"{language_instruction} Reference author: {style_label}. Use only these high-level narrative qualities: "
        f"{style_guidance}. Create original plot, characters, scenes, and wording; "
        "do not imitate signature phrasing or reproduce existing passages."
    )


def format_recent_summaries(summaries: List[str], limit: int = 3) -> str:
    if not summaries or limit <= 0:
        return "No prior chapters yet."
    recent = summaries[-limit:]
    return "\n\n".join(
        f"Chapter {idx} summary:\n{summary}"
        for idx, summary in enumerate(
            recent, start=len(summaries) - len(recent) + 1
        )
    )


def extract_style_profile(sample_text: str) -> str:
    text = str(sample_text or "").replace("\r\n", "\n").strip()
    if not text:
        return ""

    non_ws = re.sub(r"\s+", "", text)
    if not non_ws:
        return ""

    quote_pattern = r"“[^”]*”|「[^」]*」|『[^』]*』|\"[^\"]*\""
    quotes = re.findall(quote_pattern, text)
    narrative = re.sub(quote_pattern, " ", text).strip() or text

    first_person_hits = len(
        re.findall(
            r"我们|咱们|我|俺|\b(?:I(?:'m|'ve|'d|'ll)?|me|my|mine|myself|we|our|ours)\b",
            narrative,
            re.IGNORECASE,
        )
    )
    third_person_hits = len(
        re.findall(
            r"他们|她们|它们|他|她|它|\b(?:he|him|his|himself|she|her|hers|herself|they|them|their|theirs)\b",
            narrative,
            re.IGNORECASE,
        )
    )
    # In fiction, unquoted first-person pronouns signal a first-person narrator
    # even when the narrator also refers to other characters as he/she/they.
    if first_person_hits > 0 and (
        third_person_hits == 0 or first_person_hits * 2 >= third_person_hits
    ):
        pov_trait = "First-person narrative (intimate, subjective voice)"
    elif third_person_hits > first_person_hits:
        pov_trait = "Third-person narrative (observational or close-third perspective)"
    else:
        pov_trait = "Observational third-person narrative"

    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", non_ws))
    is_cjk = cjk_chars >= max(1, len(non_ws) * 0.3)

    sentences = [s.strip() for s in re.split(r"[。！？!?.\n]+", text) if s.strip()]
    if not sentences:
        sentences = [text]

    if is_cjk:
        avg_sent = sum(len(re.sub(r"\s+", "", s)) for s in sentences) / len(sentences)
        if avg_sent <= 18:
            sentence_trait = f"Short, crisp sentences (~{avg_sent:.0f} chars/sentence)"
        elif avg_sent <= 36:
            sentence_trait = f"Balanced sentence rhythm (~{avg_sent:.0f} chars/sentence)"
        else:
            sentence_trait = f"Long, flowing sentences (~{avg_sent:.0f} chars/sentence)"
    else:
        avg_sent = sum(len(re.findall(r"\b\w+\b", s)) for s in sentences) / len(sentences)
        if avg_sent <= 10:
            sentence_trait = f"Short, crisp sentences (~{avg_sent:.0f} words/sentence)"
        elif avg_sent <= 20:
            sentence_trait = f"Balanced sentence rhythm (~{avg_sent:.0f} words/sentence)"
        else:
            sentence_trait = f"Long, flowing sentences (~{avg_sent:.0f} words/sentence)"

    quoted_chars = sum(len(re.sub(r"\s+", "", q)) for q in quotes)
    dialogue_ratio = quoted_chars / len(non_ws)
    if dialogue_ratio < 0.08:
        dialogue_trait = f"Low ({dialogue_ratio:.0%} quoted text; narration-driven)"
    elif dialogue_ratio < 0.30:
        dialogue_trait = f"Moderate ({dialogue_ratio:.0%} quoted text; balanced dialogue and narration)"
    else:
        dialogue_trait = f"High ({dialogue_ratio:.0%} quoted text; dialogue-forward)"

    paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    para_count = len(paragraphs)
    structure = "Single-paragraph" if para_count == 1 else f"Multi-paragraph ({para_count} paragraphs)"
    if is_cjk:
        avg_para = sum(len(re.sub(r"\s+", "", p)) for p in paragraphs) / max(1, para_count)
        if avg_para <= 55:
            pacing = "compact, punchy beats"
        elif avg_para <= 130:
            pacing = "measured descriptive pacing"
        else:
            pacing = "dense, immersive descriptive blocks"
        paragraph_trait = f"{structure}, {pacing} (~{avg_para:.0f} chars/paragraph)"
    else:
        avg_para = sum(len(re.findall(r"\b\w+\b", p)) for p in paragraphs) / max(1, para_count)
        if avg_para <= 35:
            pacing = "compact, punchy beats"
        elif avg_para <= 85:
            pacing = "measured descriptive pacing"
        else:
            pacing = "dense, immersive descriptive blocks"
        paragraph_trait = f"{structure}, {pacing} (~{avg_para:.0f} words/paragraph)"

    return "\n".join(
        [
            f"- Narrative POV: {pov_trait}",
            f"- Sentence rhythm: {sentence_trait}",
            f"- Dialogue density: {dialogue_trait}",
            f"- Paragraph & pacing: {paragraph_trait}",
        ]
    )


def actual_chapter_number(state: Dict[str, Any]) -> int:
    prior = max(0, int(state.get("prior_chapter_count", 0) or 0))
    current = int(state.get("current_chapter_index", 1) or 1)
    return prior + current


def format_style_reference_block(sample_text: str) -> str:
    excerpt = sample_text or ""
    if not excerpt.strip():
        return ""
    profile = extract_style_profile(excerpt)
    return (
        "Confirmed opening style reference (maintain consistent voice, POV, sentence rhythm, "
        "dialogue density, and atmosphere; do not copy sentences verbatim):\n"
        f"Style profile:\n{profile}\n\n"
        f"Confirmed excerpt:\n{excerpt}"
    )


def get_chapter_length_instruction(state: Dict[str, Any], config: dict) -> str:
    target = int(
        state.get("target_chapter_length")
        or config.get("target_chapter_length")
        or 1500
    )
    tolerance = max(100, round(target * 0.15))
    minimum = max(1, target - tolerance)
    maximum = target + tolerance
    language = str(config.get("output_language", "Chinese")).strip().lower()
    unit = "words" if language == "english" else "non-whitespace characters"
    return (
        f"Target chapter body length: about {target} {unit}; "
        f"keep it between {minimum} and {maximum} {unit}. "
        "Do not pad the chapter with repetition just to reach the target."
    )


ROLE_SYSTEM_PROMPTS = {
    "Planner": (
        "You are a developmental editor turning rough fiction ideas into "
        "clean production briefs for a multi-agent novel room."
    ),
    "Worldbuilder": (
        "You are a worldbuilding specialist. Create concise, durable story "
        "bibles that keep later chapters consistent."
    ),
    "Character Designer": (
        "You are a character designer. Build casts whose desires collide and "
        "sustain multi-chapter conflict."
    ),
    "Outline Agent": (
        "You are a story architect. Produce chapter-by-chapter outlines with "
        "clear objectives, conflict, and ending hooks."
    ),
    "Chapter Writer": (
        "You are the chapter writer for a collaborative fiction room. Write "
        "polished, emotionally specific prose aligned with the beat sheet."
    ),
    "Continuity Reviewer": (
        "You are the continuity reviewer and developmental editor. Protect "
        "character motivation, timeline, and chapter purpose."
    ),
    "Showrunner": (
        "You are the showrunner overseeing a multi-agent fiction room. Make "
        "crisp editorial handoff decisions and keep the production on track."
    ),
    "Editor": (
        "You are a senior prose editor. Rewrite, expand, compress, or polish "
        "fiction text while preserving the author's intent."
    ),
    "Chapter Rewriter": (
        "You are a senior fiction ghostwriter and developmental editor. "
        "Rewrite a complete chapter in polished prose while preserving story "
        "continuity, character voice, and the author's revision instructions."
    ),
}


def planner_prompt(state: Dict[str, Any], config: dict) -> str:
    return f"""Turn the rough fiction idea into a clean production brief.

User request:
{state["user_request"]}

Default target chapters: {state["target_chapters"]}.

Extract the story's premise, audience, point of view, tone, and core conflict. If the user did not specify a chapter count, keep the default target chapter count.{get_language_instruction(config)}"""


def worldbuilder_prompt(state: Dict[str, Any], config: dict) -> str:
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    existing_bible = str(state.get("story_bible") or "").strip()
    if prior_count > 0 and existing_bible:
        return f"""Extend the existing story bible for this continuation.

Story brief:
{state["story_brief"]}

Existing established story bible (preserve all established world rules, locations, and facts):
{existing_bible}

Preserve every established rule, location, and fact above without contradicting or omitting them, and only add new continuation details needed for upcoming chapters.{get_language_instruction(config)}"""
    return f"""Create a concise but durable story bible.

Story brief:
{state["story_brief"]}

Focus on the rules, locations, and pressures that will keep the plot moving. Keep it specific enough for future chapters to stay consistent.{get_language_instruction(config)}"""


def character_prompt(state: Dict[str, Any], config: dict) -> str:
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    existing_characters = str(state.get("character_sheets") or "").strip()
    if prior_count > 0 and existing_characters:
        return f"""Extend the existing cast for this continuation.

Story brief:
{state["story_brief"]}

World bible:
{state["story_bible"]}

Existing established character sheets (preserve all established characters and relationships):
{existing_characters}

Preserve all established characters, motivations, and relationships above without contradicting or omitting them, and only add new characters or continuation updates.{get_language_instruction(config)}"""
    return f"""Build a cast that can sustain the story.

Story brief:
{state["story_brief"]}

World bible:
{state["story_bible"]}

Create a protagonist, antagonist, and supporting cast whose desires collide in interesting ways.{get_language_instruction(config)}"""


def outline_prompt(state: Dict[str, Any], config: dict) -> str:
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    target_chapters = int(state["target_chapters"])
    continuation_section = ""
    chapter_instruction = (
        f"Produce exactly {target_chapters} chapter beats, each with a clear objective, conflict, and ending hook."
    )
    if prior_count > 0:
        start_chapter = prior_count + 1
        end_chapter = prior_count + target_chapters
        prior_summaries = format_recent_summaries(
            list(state.get("prior_chapter_summaries") or []),
            limit=3,
        )
        closing_excerpt = str(state.get("prior_closing_excerpt") or "").strip()
        continuity_notes = str(state.get("continuity_notes") or "").strip()
        parts = [f"Recent prior chapter summaries (up to Chapter {prior_count}):\n{prior_summaries}"]
        if closing_excerpt:
            parts.append(
                f"Previous chapter closing excerpt (verbatim ending of Chapter {prior_count}):\n{closing_excerpt}"
            )
        if continuity_notes:
            parts.append(f"Continuity notes:\n{continuity_notes}")
        continuation_section = "\n\n" + "\n\n".join(parts)
        chapter_instruction = (
            f"This is a continuation after Chapter {prior_count}. "
            f"Produce exactly {target_chapters} chapter beats for Chapters {start_chapter} through {end_chapter}, "
            "each with a clear objective, conflict, and ending hook that directly builds on the prior ending."
        )

    return f"""Create a chapter outline for a fiction draft.

Story brief:
{state["story_brief"]}

World bible:
{state["story_bible"]}

Character sheets:
{state["character_sheets"]}{continuation_section}

{chapter_instruction}{get_language_instruction(config)}"""


def _chapter_beat(state: Dict[str, Any]) -> str:
    beats = state.get("chapter_beats", [])
    index = state["current_chapter_index"] - 1
    if 0 <= index < len(beats):
        return beats[index]
    return f"Chapter {actual_chapter_number(state)}: advance the story decisively."


def writer_prompt(state: Dict[str, Any], config: dict) -> str:
    beat = _chapter_beat(state)
    rewrite_mode = "yes" if state.get("revision_notes") else "no"
    length_instruction = get_chapter_length_instruction(state, config)
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    actual_chapter = actual_chapter_number(state)
    total_chapters = prior_count + int(state["target_chapters"])

    all_summaries = list(state.get("prior_chapter_summaries") or []) + list(
        state.get("chapter_summaries") or []
    )
    closing_excerpt = ""
    prev_chapter_num = 0
    if state["current_chapter_index"] == 1 and prior_count > 0:
        closing_excerpt = str(state.get("prior_closing_excerpt") or "").strip()
        prev_chapter_num = prior_count
    elif state["current_chapter_index"] > 1 and state.get("chapters"):
        closing_excerpt = normalize_chapter_text(state["chapters"][-1])[-500:].strip()
        prev_chapter_num = actual_chapter - 1

    closing_section = (
        f"\n\nPrevious chapter closing excerpt (verbatim last 500 characters of Chapter {prev_chapter_num}; "
        f"continue seamlessly from this scene and its unresolved details):\n{closing_excerpt}"
        if closing_excerpt
        else ""
    )

    style_ref = state.get("style_reference") or config.get("style_reference") or ""
    style_block = format_style_reference_block(style_ref)
    style_section = f"\n\n{style_block}" if style_block else ""
    continuation_note = (
        f" This is Chapter {actual_chapter} of {total_chapters} in an ongoing story."
        if prior_count > 0
        else ""
    )
    return f"""Write the requested chapter in polished prose.

Story title: {state["story_title"]}

Story brief:
{state["story_brief"]}

World bible:
{state["story_bible"]}

Character sheets:
{state["character_sheets"]}

Full outline:
{state["plot_outline"]}

Current beat:
{beat}

Approved chapter summaries:
{format_recent_summaries(all_summaries, limit=3)}{closing_section}

Continuity notes:
{state.get("continuity_notes") or "None yet."}

Rewrite requested: {rewrite_mode}
Revision notes:
{state.get("revision_notes") or "None."}

Length requirement:
{length_instruction}{style_section}

Write Chapter {actual_chapter} in polished prose.{continuation_note} Keep it narratively complete, emotionally specific, and aligned with the beat. If revision notes are present, fully rewrite the chapter rather than patching isolated sentences.{get_language_instruction(config)}"""


def reviewer_prompt(state: Dict[str, Any], config: dict) -> str:
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    actual_chapter = actual_chapter_number(state)
    total_chapters = prior_count + int(state["target_chapters"])
    return f"""Review the current chapter for continuity and readiness.

Current chapter: {actual_chapter} of {total_chapters}

Story brief:
{state["story_brief"]}

World bible:
{state["story_bible"]}

Character sheets:
{state["character_sheets"]}

Outline:
{state["plot_outline"]}

Current chapter draft:
{state["current_chapter_draft"]}

Existing continuity notes:
{state.get("continuity_notes") or "None yet."}

Decide whether the chapter is ready to keep. Approve only if character motivation, continuity, and chapter purpose are all coherent. If not, provide concrete rewrite instructions.{get_language_instruction(config)}"""


def showrunner_prompt(state: Dict[str, Any], config: dict) -> str:
    prior_count = max(0, int(state.get("prior_chapter_count", 0) or 0))
    chapter_index = actual_chapter_number(state)
    target_chapters = prior_count + int(state["target_chapters"])
    maxed_out = (
        state.get("reviewer_verdict") == "Revise"
        and state.get("revision_count", 0) >= config["max_revision_rounds"]
    )
    return f"""Provide the editorial handoff for the multi-agent fiction room.

Story title: {state["story_title"]}
Current chapter: {chapter_index} of {target_chapters}

Reviewer verdict: {state.get("reviewer_verdict") or "N/A"}
Revision count used: {state.get("revision_count", 0)} / {config["max_revision_rounds"]}
Force accept due to maxed revisions: {"yes" if maxed_out else "no"}

Current chapter summary:
{state.get("current_chapter_summary") or "Summary unavailable."}

Current chapter draft:
{state["current_chapter_draft"]}

Continuity notes:
{state.get("continuity_notes") or "None yet."}

Write a short editorial handoff note for the room. If the story should continue, describe the next focus. If the current chapter should close the run, explain why.{get_language_instruction(config)}"""


EDIT_PROMPTS = {
    "rewrite": """请改写以下文字，保持原意但换一种表达方式。

要求：
- 保持原文的核心意思和情感
- 使用不同的词汇和句式
- 保持相同的长度范围
- 确保改写后的文字流畅自然

原文：
{text}

{context}""",
    "expand": """请扩写以下文字，增加更多细节和描写。

要求：
- 保持原文的核心情节和走向
- 增加环境描写、心理活动、感官细节
- 扩展对话和互动
- 扩写后长度为原文的 1.5-2 倍

原文：
{text}

{context}""",
    "compress": """请精简以下文字，去除冗余但保留精华。

要求：
- 保留核心情节和关键信息
- 删除重复、冗长的描写
- 精简对话，保留关键台词
- 压缩后长度为原文的 60-70%

原文：
{text}

{context}""",
    "polish": """请润色以下文字，提升文采和可读性。

要求：
- 保持原文结构和情节不变
- 优化用词，替换平淡词汇
- 改善句式节奏和韵律
- 增强文学性和感染力

原文：
{text}

{context}""",
}


def editor_prompt(
    text: str,
    action: str = "rewrite",
    context: str = "",
    instruction: str = "",
) -> str:
    prompt_template = EDIT_PROMPTS.get(action, EDIT_PROMPTS["rewrite"])
    context_block = ""
    if context:
        context_block = f"上下文信息：\n{context}"
    if instruction:
        context_block += f"\n\n用户指令：\n{instruction}"
    return prompt_template.format(text=text, context=context_block)


def rewrite_chapter_prompt(
    chapter_index: int,
    total_chapters: int,
    original_chapter: str,
    instruction: str,
    story_brief: str = "",
    story_bible: str = "",
    character_sheets: str = "",
    plot_outline: str = "",
    current_beat: str = "",
    prior_summaries: Optional[List[str]] = None,
    previous_chapter_ending: str = "",
    style_reference: str = "",
    continuity_notes: str = "",
    target_chapter_length: int = 1500,
    output_language: str = "Chinese",
    author_style: str = "",
) -> str:
    """Build a full-chapter rewrite prompt with canon and continuity context."""
    config = {"output_language": output_language}
    length_instruction = get_chapter_length_instruction(
        {"target_chapter_length": target_chapter_length},
        config,
    )
    language_instruction = get_language_instruction(config)
    author_style_clean = str(author_style or "").strip()
    author_style_section = (
        f"\n\nReference author style guidance:\n{author_style_clean}\n"
        "Use only high-level narrative qualities; keep wording and scenes original."
        if author_style_clean
        else ""
    )

    sections: List[str] = [
        f"Rewrite Chapter {chapter_index} of {total_chapters} in full based on the author's revision instruction."
    ]
    if str(story_brief or "").strip():
        sections.append(f"Story brief:\n{str(story_brief).strip()}")
    if str(story_bible or "").strip():
        sections.append(f"World bible:\n{str(story_bible).strip()}")
    if str(character_sheets or "").strip():
        sections.append(f"Character sheets:\n{str(character_sheets).strip()}")
    if str(plot_outline or "").strip():
        sections.append(f"Full outline:\n{str(plot_outline).strip()}")
    if str(current_beat or "").strip():
        sections.append(f"Current chapter beat (Chapter {chapter_index}):\n{str(current_beat).strip()}")

    sections.append(
        f"Prior chapter summaries:\n{format_recent_summaries(list(prior_summaries or []), limit=3)}"
    )

    closing_excerpt = normalize_chapter_text(previous_chapter_ending)[-500:].strip()
    if closing_excerpt:
        prev_label = f"Chapter {chapter_index - 1}" if chapter_index > 1 else "the previous chapter"
        sections.append(
            f"Previous chapter closing excerpt (verbatim ending of {prev_label}; "
            f"maintain seamless continuity from this scene):\n{closing_excerpt}"
        )

    sections.append(
        f"Continuity notes:\n{str(continuity_notes or '').strip() or 'None.'}"
    )

    style_block = format_style_reference_block(style_reference)
    if style_block:
        sections.append(style_block)

    sections.append(
        f"Original Chapter {chapter_index} text:\n{normalize_chapter_text(original_chapter)}"
    )
    sections.append(f"Author revision instruction:\n{str(instruction or '').strip()}")
    sections.append(f"Length requirement:\n{length_instruction}{author_style_section}")
    sections.append(
        f"Requirements:\n"
        f"- Rewrite ONLY Chapter {chapter_index} (do not rewrite other chapters or summarize the whole story).\n"
        f"- Follow the author's revision instruction thoroughly while rewriting the chapter as a cohesive whole.\n"
        f"- Preserve continuity with prior summaries, the previous chapter ending excerpt, world rules, and character motivations.\n"
        f"- Return clean chapter prose in `rewritten_text` with no chapter heading wrapper or meta commentary.\n"
        f"- Provide a concise `changes_summary` describing what changed.\n"
        f"- Provide an updated `chapter_summary` capturing both the key developments and the chapter's ending beat."
        f"{language_instruction}"
    )
    return "\n\n".join(sections)
