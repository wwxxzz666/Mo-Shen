//! Canonical manuscript formatting, UTF-8 safe slicing, and completion checks.

use std::sync::OnceLock;

use regex::Regex;

use crate::error::{AppError, AppResult};
use crate::orchestration::state::StoryState;

fn chapter_heading_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(
            r"(?i)^\s{0,3}#{0,3}\s*(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)\b.*$",
        )
        .expect("valid chapter heading regex")
    })
}

/// Safely take the first `max_chars` Unicode scalar values from `s`.
pub fn take_first_chars(s: &str, max_chars: usize) -> &str {
    if max_chars == 0 {
        return "";
    }
    match s.char_indices().nth(max_chars) {
        Some((idx, _)) => &s[..idx],
        None => s,
    }
}

/// Safely take the last `max_chars` Unicode scalar values from `s`.
pub fn take_last_chars(s: &str, max_chars: usize) -> &str {
    if max_chars == 0 {
        return "";
    }
    let total = s.chars().count();
    if total <= max_chars {
        return s;
    }
    let skip = total - max_chars;
    match s.char_indices().nth(skip) {
        Some((idx, _)) => &s[idx..],
        None => "",
    }
}

/// Remove wrapper noise while keeping the chapter's internal Markdown.
pub fn normalize_chapter_text(text: &str) -> String {
    let value = text.replace("\r\n", "\n");
    let trimmed = value.trim();
    if trimmed.is_empty() {
        return String::new();
    }
    let mut lines: Vec<&str> = trimmed.split('\n').collect();
    while !lines.is_empty() && lines[0].trim().is_empty() {
        lines.remove(0);
    }
    if lines.len() > 1 && chapter_heading_regex().is_match(lines[0].trim()) {
        lines.remove(0);
    }
    while !lines.is_empty() && lines[0].trim().is_empty() {
        lines.remove(0);
    }
    lines.join("\n").trim().to_string()
}

/// Render every chapter once with stable Markdown headings.
pub fn render_manuscript(chapters: &[String]) -> String {
    let mut rendered = Vec::with_capacity(chapters.len());
    for (idx, chapter) in chapters.iter().enumerate() {
        let body = normalize_chapter_text(chapter);
        if !body.is_empty() {
            rendered.push(format!("# Chapter {}\n\n{}", idx + 1, body));
        }
    }
    rendered.join("\n\n")
}

/// Preserve both opening and closing beats when no reviewer summary exists.
pub fn summarize_chapter_fallback(chapter: &str, max_chars: usize) -> String {
    let text = normalize_chapter_text(chapter);
    if text.is_empty() {
        return String::new();
    }
    let char_len = text.chars().count();
    if char_len <= max_chars {
        return text;
    }
    let separator = "\n...\n";
    let sep_len = separator.chars().count();
    if max_chars <= sep_len + 2 {
        return take_first_chars(&text, max_chars).trim().to_string();
    }
    let budget = max_chars - sep_len;
    let head_len = budget / 2;
    let tail_len = budget - head_len;
    let head = take_first_chars(&text, head_len).trim_end();
    let tail = take_last_chars(&text, tail_len).trim_start();
    format!("{head}{separator}{tail}")
}

/// Normalize confirmed style reference text at ingress (max 1200 Unicode chars by default).
pub fn normalize_style_reference(value: &str, max_chars: usize) -> String {
    let cleaned = value.replace("\r\n", "\n");
    let trimmed = cleaned.trim();
    if trimmed.is_empty() {
        return String::new();
    }
    take_first_chars(trimmed, max_chars).trim().to_string()
}

/// Keep the archive useful even when a fast workflow has no reviewer.
pub fn ensure_chapter_summaries(chapters: &[String], summaries: &[String]) -> Vec<String> {
    let mut result = Vec::with_capacity(chapters.len());
    for (idx, chapter) in chapters.iter().enumerate() {
        let existing = summaries
            .get(idx)
            .map(|s| s.trim())
            .filter(|s| !s.is_empty());
        match existing {
            Some(summary) => result.push(summary.to_string()),
            None => result.push(summarize_chapter_fallback(chapter, 360)),
        }
    }
    result
}

/// Fail closed so incomplete runs are never reported or saved as complete.
pub fn validate_completed_story(state: &StoryState, expected_chapters: usize) -> AppResult<()> {
    if state.chapters.len() != expected_chapters {
        return Err(AppError::Workflow(format!(
            "Story completed with {} of {} chapters.",
            state.chapters.len(),
            expected_chapters
        )));
    }
    if state
        .chapters
        .iter()
        .any(|chapter| normalize_chapter_text(chapter).is_empty())
    {
        return Err(AppError::Workflow(
            "Story completed with an empty chapter.".to_string(),
        ));
    }
    if state.showrunner_status != "Complete" {
        return Err(AppError::Workflow(
            "Story workflow did not reach a complete editorial decision.".to_string(),
        ));
    }
    Ok(())
}
