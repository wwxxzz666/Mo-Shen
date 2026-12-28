//! Shared story workspace passed between multi-agent roles.

use serde::{Deserialize, Serialize};

use crate::formatting::{ensure_chapter_summaries, normalize_chapter_text, take_last_chars};

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ContinuationContext {
    #[serde(default)]
    pub chapters: Vec<String>,
    #[serde(default)]
    pub chapter_summaries: Vec<String>,
    #[serde(default)]
    pub prior_chapter_count: usize,
    #[serde(default)]
    pub prior_chapter_summaries: Vec<String>,
    #[serde(default)]
    pub prior_closing_excerpt: String,
    #[serde(default)]
    pub story_title: String,
    #[serde(default)]
    pub story_bible: String,
    #[serde(default)]
    pub character_sheets: String,
    #[serde(default)]
    pub continuity_notes: String,
    #[serde(default)]
    pub style_reference: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct StoryState {
    pub user_request: String,
    pub story_title: String,
    pub story_brief: String,
    pub target_chapters: usize,
    pub target_chapter_length: usize,
    pub style_reference: String,
    pub story_bible: String,
    pub character_sheets: String,
    pub plot_outline: String,
    pub chapter_beats: Vec<String>,
    pub current_chapter_index: usize,
    pub current_chapter_draft: String,
    pub current_chapter_summary: String,
    pub chapters: Vec<String>,
    pub chapter_summaries: Vec<String>,
    pub prior_chapter_count: usize,
    pub prior_chapter_summaries: Vec<String>,
    pub prior_closing_excerpt: String,
    pub revision_notes: String,
    pub continuity_notes: String,
    pub reviewer_verdict: String,
    pub revision_count: usize,
    pub showrunner_note: String,
    pub showrunner_status: String,
    pub final_manuscript: String,
}

pub fn create_initial_state(
    user_request: &str,
    target_chapters: usize,
    target_chapter_length: usize,
    style_reference: &str,
    continuation_context: Option<&ContinuationContext>,
) -> StoryState {
    let mut resolved_style_reference = style_reference.to_string();
    let mut prior_chapter_count = 0usize;
    let mut prior_chapter_summaries: Vec<String> = Vec::new();
    let mut prior_closing_excerpt = String::new();
    let mut story_title = String::new();
    let mut story_bible = String::new();
    let mut character_sheets = String::new();
    let mut continuity_notes = String::new();

    if let Some(ctx) = continuation_context {
        let existing_chapters: Vec<String> = ctx
            .chapters
            .iter()
            .map(|c| normalize_chapter_text(c))
            .collect();
        if !existing_chapters.is_empty() {
            prior_chapter_count = existing_chapters.len();
            prior_chapter_summaries =
                ensure_chapter_summaries(&existing_chapters, &ctx.chapter_summaries);
        } else {
            prior_chapter_count = ctx.prior_chapter_count;
            let source = if !ctx.prior_chapter_summaries.is_empty() {
                &ctx.prior_chapter_summaries
            } else {
                &ctx.chapter_summaries
            };
            prior_chapter_summaries = source
                .iter()
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect();
        }

        let explicit_excerpt = ctx.prior_closing_excerpt.replace("\r\n", "\n");
        let explicit_trimmed = explicit_excerpt.trim();
        if !explicit_trimmed.is_empty() {
            prior_closing_excerpt = take_last_chars(explicit_trimmed, 500).trim().to_string();
        } else if let Some(last) = existing_chapters.last() {
            let normalized = normalize_chapter_text(last);
            prior_closing_excerpt = take_last_chars(&normalized, 500).trim().to_string();
        }

        story_title = ctx.story_title.trim().to_string();
        story_bible = ctx.story_bible.trim().to_string();
        character_sheets = ctx.character_sheets.trim().to_string();
        continuity_notes = ctx.continuity_notes.trim().to_string();
        if resolved_style_reference.is_empty() {
            resolved_style_reference = ctx.style_reference.clone();
        }
    }

    StoryState {
        user_request: user_request.to_string(),
        story_title,
        story_brief: String::new(),
        target_chapters,
        target_chapter_length,
        style_reference: resolved_style_reference,
        story_bible,
        character_sheets,
        plot_outline: String::new(),
        chapter_beats: Vec::new(),
        current_chapter_index: 1,
        current_chapter_draft: String::new(),
        current_chapter_summary: String::new(),
        chapters: Vec::new(),
        chapter_summaries: Vec::new(),
        prior_chapter_count,
        prior_chapter_summaries,
        prior_closing_excerpt,
        revision_notes: String::new(),
        continuity_notes,
        reviewer_verdict: String::new(),
        revision_count: 0,
        showrunner_note: String::new(),
        showrunner_status: String::new(),
        final_manuscript: String::new(),
    }
}
