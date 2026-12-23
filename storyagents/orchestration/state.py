from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict

from .formatting import (
    ensure_chapter_summaries,
    normalize_chapter_text,
)


class StoryState(TypedDict, total=False):
    """Shared story workspace passed between AgentScope role agents."""

    messages: List[Any]
    user_request: str
    story_title: str
    story_brief: str
    target_chapters: int
    target_chapter_length: int
    style_reference: str
    story_bible: str
    character_sheets: str
    plot_outline: str
    chapter_beats: List[str]
    current_chapter_index: int
    current_chapter_draft: str
    current_chapter_summary: str
    chapters: List[str]
    chapter_summaries: List[str]
    prior_chapter_count: int
    prior_chapter_summaries: List[str]
    prior_closing_excerpt: str
    revision_notes: str
    continuity_notes: str
    reviewer_verdict: str
    revision_count: int
    showrunner_note: str
    showrunner_status: str
    final_manuscript: str


def create_initial_state(
    user_request: str,
    target_chapters: int,
    target_chapter_length: int = 1500,
    style_reference: str = "",
    continuation_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    resolved_style_reference = str(style_reference or "")
    prior_chapter_count = 0
    prior_chapter_summaries: List[str] = []
    prior_closing_excerpt = ""
    story_title = ""
    story_bible = ""
    character_sheets = ""
    continuity_notes = ""

    if isinstance(continuation_context, dict) and continuation_context:
        existing_chapters = [
            normalize_chapter_text(chapter)
            for chapter in (continuation_context.get("chapters") or [])
        ]
        if existing_chapters:
            prior_chapter_count = len(existing_chapters)
            prior_chapter_summaries = ensure_chapter_summaries(
                existing_chapters,
                continuation_context.get("chapter_summaries") or [],
            )
        else:
            prior_chapter_count = max(
                0, int(continuation_context.get("prior_chapter_count") or 0)
            )
            prior_chapter_summaries = [
                str(item or "").strip()
                for item in (
                    continuation_context.get("prior_chapter_summaries")
                    or continuation_context.get("chapter_summaries")
                    or []
                )
                if str(item or "").strip()
            ]

        explicit_excerpt = (
            str(continuation_context.get("prior_closing_excerpt") or "")
            .replace("\r\n", "\n")
            .strip()
        )
        if explicit_excerpt:
            prior_closing_excerpt = explicit_excerpt[-500:].strip()
        elif existing_chapters:
            prior_closing_excerpt = normalize_chapter_text(existing_chapters[-1])[-500:].strip()

        story_title = str(continuation_context.get("story_title") or "").strip()
        story_bible = str(continuation_context.get("story_bible") or "").strip()
        character_sheets = str(continuation_context.get("character_sheets") or "").strip()
        continuity_notes = str(continuation_context.get("continuity_notes") or "").strip()
        if not resolved_style_reference:
            resolved_style_reference = str(
                continuation_context.get("style_reference")
                or continuation_context.get("_style_reference")
                or ""
            )

    return {
        "messages": [("human", user_request)],
        "user_request": user_request,
        "story_title": story_title,
        "story_brief": "",
        "target_chapters": target_chapters,
        "target_chapter_length": target_chapter_length,
        "style_reference": resolved_style_reference,
        "story_bible": story_bible,
        "character_sheets": character_sheets,
        "plot_outline": "",
        "chapter_beats": [],
        "current_chapter_index": 1,
        "current_chapter_draft": "",
        "current_chapter_summary": "",
        "chapters": [],
        "chapter_summaries": [],
        "prior_chapter_count": prior_chapter_count,
        "prior_chapter_summaries": prior_chapter_summaries,
        "prior_closing_excerpt": prior_closing_excerpt,
        "revision_notes": "",
        "continuity_notes": continuity_notes,
        "reviewer_verdict": "",
        "revision_count": 0,
        "showrunner_note": "",
        "showrunner_status": "",
        "final_manuscript": "",
    }
