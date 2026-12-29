"""Local text editor powered by an AgentScope Agent."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from storyagents.schemas import EditResult

from .formatting import normalize_chapter_text, summarize_chapter_fallback
from .prompts import ROLE_SYSTEM_PROMPTS, editor_prompt, rewrite_chapter_prompt


VALID_EDIT_ACTIONS = ("rewrite", "expand", "compress", "polish")


class ChapterRewriteResult(BaseModel):
    """Structured result from a full-chapter rewrite operation."""

    rewritten_text: str = Field(
        description="Complete rewritten chapter prose without chapter headings or meta commentary."
    )
    changes_summary: str = Field(
        description="Concise summary of the main changes made in the rewrite."
    )
    chapter_summary: str = Field(
        description="Updated summary of the rewritten chapter preserving key beats and ending hook."
    )


class StoryEditor:
    """AgentScope-based editor for rewrite / expand / compress / polish."""

    def __init__(self, model: Any):
        self.model = model

    def _build_agent(self):
        from agentscope.agent import Agent, InjectionConfig, ReActConfig

        return Agent(
            name="Editor",
            system_prompt=ROLE_SYSTEM_PROMPTS["Editor"],
            model=self.model,
            react_config=ReActConfig(max_iters=4),
            injection_config=InjectionConfig(inject_runtime_state=False),
        )

    async def edit_async(
        self,
        text: str,
        action: str = "rewrite",
        context: str = "",
        instruction: str = "",
    ) -> Dict[str, Any]:
        if action not in VALID_EDIT_ACTIONS:
            raise ValueError(
                "Invalid action. Must be one of: "
                + ", ".join(VALID_EDIT_ACTIONS)
            )

        from agentscope.message import UserMsg

        agent = self._build_agent()
        prompt = editor_prompt(
            text,
            action=action,
            context=context,
            instruction=instruction,
        )
        user_msg = UserMsg(name="user", content=prompt)

        try:
            reply = await agent.reply(user_msg, structured_schema=EditResult)
            raw = reply.structured_output
            if raw:
                result = EditResult.model_validate(raw)
                return {
                    "edited_text": result.edited_text,
                    "changes_summary": result.changes_summary,
                }
            content = reply.get_text_content() or ""
            return {
                "edited_text": content,
                "changes_summary": f"已完成{action}操作。",
            }
        except Exception:
            fallback = self._build_agent()
            reply = await fallback.reply(user_msg)
            content = reply.get_text_content() or ""
            if not content.strip():
                raise RuntimeError("Editor fallback returned empty text.")
            return {
                "edited_text": content,
                "changes_summary": f"已完成{action}操作。",
            }

    def edit(
        self,
        text: str,
        action: str = "rewrite",
        context: str = "",
        instruction: str = "",
    ) -> Dict[str, Any]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(
                self.edit_async(
                    text,
                    action=action,
                    context=context,
                    instruction=instruction,
                )
            )

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(
                self.edit_async(
                    text,
                    action=action,
                    context=context,
                    instruction=instruction,
                )
            )
        finally:
            loop.close()


def create_editor(model: Any):
    """Factory matching the historical create_editor(llm) call shape."""
    editor = StoryEditor(model)

    def edit_text(
        text: str,
        action: str = "rewrite",
        context: str = "",
        instruction: str = "",
    ) -> Dict[str, Any]:
        return editor.edit(
            text,
            action=action,
            context=context,
            instruction=instruction,
        )

    return edit_text


class ChapterRewriter:
    """AgentScope-based full-chapter rewriter preserving story continuity."""

    def __init__(self, model: Any):
        self.model = model

    def _build_agent(self):
        from agentscope.agent import Agent, InjectionConfig, ReActConfig

        return Agent(
            name="Chapter Rewriter",
            system_prompt=ROLE_SYSTEM_PROMPTS["Chapter Rewriter"],
            model=self.model,
            react_config=ReActConfig(max_iters=4),
            injection_config=InjectionConfig(inject_runtime_state=False),
        )

    async def rewrite_async(
        self,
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
    ) -> Dict[str, Any]:
        from agentscope.message import UserMsg

        default_changes = (
            f"Rewrote chapter {chapter_index}."
            if str(output_language or "").strip().lower() == "english"
            else f"已完成第{chapter_index}章重写。"
        )
        prompt = rewrite_chapter_prompt(
            chapter_index=chapter_index,
            total_chapters=total_chapters,
            original_chapter=original_chapter,
            instruction=instruction,
            story_brief=story_brief,
            story_bible=story_bible,
            character_sheets=character_sheets,
            plot_outline=plot_outline,
            current_beat=current_beat,
            prior_summaries=prior_summaries,
            previous_chapter_ending=previous_chapter_ending,
            style_reference=style_reference,
            continuity_notes=continuity_notes,
            target_chapter_length=target_chapter_length,
            output_language=output_language,
            author_style=author_style,
        )
        user_msg = UserMsg(name="user", content=prompt)

        agent = self._build_agent()
        try:
            reply = await agent.reply(
                user_msg,
                structured_schema=ChapterRewriteResult,
            )
            raw = reply.structured_output
            if raw:
                result = ChapterRewriteResult.model_validate(raw)
                rewritten = normalize_chapter_text(result.rewritten_text)
                if rewritten:
                    summary = (
                        str(result.chapter_summary or "").strip()
                        or summarize_chapter_fallback(rewritten)
                    )
                    changes = str(result.changes_summary or "").strip() or default_changes
                    return {
                        "rewritten_text": rewritten,
                        "changes_summary": changes,
                        "chapter_summary": summary,
                    }
            else:
                content = normalize_chapter_text(reply.get_text_content() or "")
                if content:
                    return {
                        "rewritten_text": content,
                        "changes_summary": default_changes,
                        "chapter_summary": summarize_chapter_fallback(content),
                    }
        except Exception:
            pass

        fallback = self._build_agent()
        reply = await fallback.reply(user_msg)
        content = normalize_chapter_text(reply.get_text_content() or "")
        if not content:
            raise RuntimeError("Chapter rewriter returned empty text.")
        return {
            "rewritten_text": content,
            "changes_summary": default_changes,
            "chapter_summary": summarize_chapter_fallback(content),
        }

    def rewrite(
        self,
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
    ) -> Dict[str, Any]:
        coro = self.rewrite_async(
            chapter_index=chapter_index,
            total_chapters=total_chapters,
            original_chapter=original_chapter,
            instruction=instruction,
            story_brief=story_brief,
            story_bible=story_bible,
            character_sheets=character_sheets,
            plot_outline=plot_outline,
            current_beat=current_beat,
            prior_summaries=prior_summaries,
            previous_chapter_ending=previous_chapter_ending,
            style_reference=style_reference,
            continuity_notes=continuity_notes,
            target_chapter_length=target_chapter_length,
            output_language=output_language,
            author_style=author_style,
        )
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def create_chapter_rewriter(model: Any):
    """Factory returning a sync full-chapter rewrite callable."""
    rewriter = ChapterRewriter(model)

    def rewrite_chapter(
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
    ) -> Dict[str, Any]:
        return rewriter.rewrite(
            chapter_index=chapter_index,
            total_chapters=total_chapters,
            original_chapter=original_chapter,
            instruction=instruction,
            story_brief=story_brief,
            story_bible=story_bible,
            character_sheets=character_sheets,
            plot_outline=plot_outline,
            current_beat=current_beat,
            prior_summaries=prior_summaries,
            previous_chapter_ending=previous_chapter_ending,
            style_reference=style_reference,
            continuity_notes=continuity_notes,
            target_chapter_length=target_chapter_length,
            output_language=output_language,
            author_style=author_style,
        )

    return rewrite_chapter
