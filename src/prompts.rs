//! Prompt builders, style profile analyzer, and continuation context formatting.

use std::sync::OnceLock;

use regex::Regex;
use serde_json::Value;

use crate::config::{find_author_style, StoryConfig};
use crate::formatting::{ensure_chapter_summaries, normalize_chapter_text, take_last_chars};
use crate::orchestration::state::StoryState;

pub fn role_system_prompt(role: &str) -> &'static str {
    match role {
        "Planner" => {
            "You are a developmental editor turning rough fiction ideas into \
             clean production briefs for a multi-agent novel room."
        }
        "Worldbuilder" => {
            "You are a worldbuilding specialist. Create concise, durable story \
             bibles that keep later chapters consistent."
        }
        "Character Designer" => {
            "You are a character designer. Build casts whose desires collide and \
             sustain multi-chapter conflict."
        }
        "Outline Agent" => {
            "You are a story architect. Produce chapter-by-chapter outlines with \
             clear objectives, conflict, and ending hooks."
        }
        "Chapter Writer" => {
            "You are the chapter writer for a collaborative fiction room. Write \
             polished, emotionally specific prose aligned with the beat sheet."
        }
        "Continuity Reviewer" => {
            "You are the continuity reviewer and developmental editor. Protect \
             character motivation, timeline, and chapter purpose."
        }
        "Showrunner" => {
            "You are the showrunner overseeing a multi-agent fiction room. Make \
             crisp editorial handoff decisions and keep the production on track."
        }
        "Editor" => {
            "You are a senior prose editor. Rewrite, expand, compress, or polish \
             fiction text while preserving the author's intent."
        }
        _ => "You are a helpful fiction writing assistant.",
    }
}

pub fn get_language_instruction(config: &StoryConfig) -> String {
    let language = config.output_language.trim();
    let language_instruction = if language.eq_ignore_ascii_case("english") || language.is_empty() {
        String::new()
    } else {
        format!(" Write your response in {language}.")
    };

    let style_guidance = config.author_style_guidance.trim();
    if style_guidance.is_empty() {
        return language_instruction;
    }
    let style_label = if config.author_style_label.trim().is_empty() {
        "reference author"
    } else {
        config.author_style_label.trim()
    };
    format!(
        "{language_instruction} Reference author: {style_label}. Use only these high-level narrative qualities: \
         {style_guidance}. Create original plot, characters, scenes, and wording; \
         do not imitate signature phrasing or reproduce existing passages."
    )
}

pub fn format_recent_summaries(summaries: &[String], limit: usize) -> String {
    if summaries.is_empty() || limit == 0 {
        return "No prior chapters yet.".to_string();
    }
    let start_idx = summaries.len().saturating_sub(limit);
    let recent = &summaries[start_idx..];
    recent
        .iter()
        .enumerate()
        .map(|(offset, summary)| format!("Chapter {} summary:\n{summary}", start_idx + offset + 1))
        .collect::<Vec<_>>()
        .join("\n\n")
}

fn quote_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*""#).unwrap())
}

fn first_person_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(r"(?i)我们|咱们|我|俺|\b(?:I(?:'m|'ve|'d|'ll)?|me|my|mine|myself|we|our|ours)\b")
            .unwrap()
    })
}

fn third_person_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(
            r"(?i)他们|她们|它们|他|她|它|\b(?:he|him|his|himself|she|her|hers|herself|they|them|their|theirs)\b",
        )
        .unwrap()
    })
}

fn sentence_split_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"[。！？!?.\n]+").unwrap())
}

fn word_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"\b\w+\b").unwrap())
}

fn strip_whitespace(text: &str) -> String {
    text.chars().filter(|c| !c.is_whitespace()).collect()
}

fn is_cjk_char(c: char) -> bool {
    ('\u{4e00}'..='\u{9fff}').contains(&c)
}

pub fn extract_style_profile(sample_text: &str) -> String {
    let cleaned = sample_text.replace("\r\n", "\n");
    let text = cleaned.trim();
    if text.is_empty() {
        return String::new();
    }

    let non_ws = strip_whitespace(text);
    let non_ws_len = non_ws.chars().count();
    if non_ws_len == 0 {
        return String::new();
    }

    let quotes: Vec<&str> = quote_re().find_iter(text).map(|m| m.as_str()).collect();
    let replaced_narrative = quote_re().replace_all(text, " ");
    let narrative = if replaced_narrative.trim().is_empty() {
        text
    } else {
        replaced_narrative.trim()
    };

    let first_person_hits = first_person_re().find_iter(narrative).count();
    let third_person_hits = third_person_re().find_iter(narrative).count();

    let pov_trait = if first_person_hits > 0
        && (third_person_hits == 0 || first_person_hits * 2 >= third_person_hits)
    {
        "First-person narrative (intimate, subjective voice)"
    } else if third_person_hits > first_person_hits {
        "Third-person narrative (observational or close-third perspective)"
    } else {
        "Observational third-person narrative"
    };

    let cjk_chars = non_ws.chars().filter(|&c| is_cjk_char(c)).count();
    let is_cjk = (cjk_chars as f64) >= (non_ws_len as f64 * 0.3).max(1.0);

    let mut sentences: Vec<&str> = sentence_split_re()
        .split(text)
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
        .collect();
    if sentences.is_empty() {
        sentences.push(text);
    }

    let sentence_trait = if is_cjk {
        let total_chars: usize = sentences
            .iter()
            .map(|s| strip_whitespace(s).chars().count())
            .sum();
        let avg_sent = total_chars as f64 / sentences.len() as f64;
        if avg_sent <= 18.0 {
            format!("Short, crisp sentences (~{:.0} chars/sentence)", avg_sent)
        } else if avg_sent <= 36.0 {
            format!("Balanced sentence rhythm (~{:.0} chars/sentence)", avg_sent)
        } else {
            format!("Long, flowing sentences (~{:.0} chars/sentence)", avg_sent)
        }
    } else {
        let total_words: usize = sentences
            .iter()
            .map(|s| word_re().find_iter(s).count())
            .sum();
        let avg_sent = total_words as f64 / sentences.len() as f64;
        if avg_sent <= 10.0 {
            format!("Short, crisp sentences (~{:.0} words/sentence)", avg_sent)
        } else if avg_sent <= 20.0 {
            format!("Balanced sentence rhythm (~{:.0} words/sentence)", avg_sent)
        } else {
            format!("Long, flowing sentences (~{:.0} words/sentence)", avg_sent)
        }
    };

    let quoted_chars: usize = quotes
        .iter()
        .map(|q| strip_whitespace(q).chars().count())
        .sum();
    let dialogue_ratio = quoted_chars as f64 / non_ws_len as f64;
    let dialogue_pct = (dialogue_ratio * 100.0).round() as usize;
    let dialogue_trait = if dialogue_ratio < 0.08 {
        format!("Low ({dialogue_pct}% quoted text; narration-driven)")
    } else if dialogue_ratio < 0.30 {
        format!("Moderate ({dialogue_pct}% quoted text; balanced dialogue and narration)")
    } else {
        format!("High ({dialogue_pct}% quoted text; dialogue-forward)")
    };

    let paragraphs: Vec<&str> = text
        .split('\n')
        .map(|p| p.trim())
        .filter(|p| !p.is_empty())
        .collect();
    let para_count = paragraphs.len().max(1);
    let structure = if para_count == 1 {
        "Single-paragraph".to_string()
    } else {
        format!("Multi-paragraph ({para_count} paragraphs)")
    };

    let paragraph_trait = if is_cjk {
        let total_chars: usize = paragraphs
            .iter()
            .map(|p| strip_whitespace(p).chars().count())
            .sum();
        let avg_para = total_chars as f64 / para_count as f64;
        let pacing = if avg_para <= 55.0 {
            "compact, punchy beats"
        } else if avg_para <= 130.0 {
            "measured descriptive pacing"
        } else {
            "dense, immersive descriptive blocks"
        };
        format!("{structure}, {pacing} (~{:.0} chars/paragraph)", avg_para)
    } else {
        let total_words: usize = paragraphs
            .iter()
            .map(|p| word_re().find_iter(p).count())
            .sum();
        let avg_para = total_words as f64 / para_count as f64;
        let pacing = if avg_para <= 35.0 {
            "compact, punchy beats"
        } else if avg_para <= 85.0 {
            "measured descriptive pacing"
        } else {
            "dense, immersive descriptive blocks"
        };
        format!("{structure}, {pacing} (~{:.0} words/paragraph)", avg_para)
    };

    [
        format!("- Narrative POV: {pov_trait}"),
        format!("- Sentence rhythm: {sentence_trait}"),
        format!("- Dialogue density: {dialogue_trait}"),
        format!("- Paragraph & pacing: {paragraph_trait}"),
    ]
    .join("\n")
}

pub fn format_style_reference_block(sample_text: &str) -> String {
    if sample_text.trim().is_empty() {
        return String::new();
    }
    let profile = extract_style_profile(sample_text);
    format!(
        "Confirmed opening style reference (maintain consistent voice, POV, sentence rhythm, \
         dialogue density, and atmosphere; do not copy sentences verbatim):\n\
         Style profile:\n{profile}\n\n\
         Confirmed excerpt:\n{sample_text}"
    )
}

pub fn actual_chapter_number(state: &StoryState) -> usize {
    state.prior_chapter_count + state.current_chapter_index.max(1)
}

pub fn get_chapter_length_instruction(state: &StoryState, config: &StoryConfig) -> String {
    let target = if state.target_chapter_length > 0 {
        state.target_chapter_length
    } else if config.target_chapter_length > 0 {
        config.target_chapter_length
    } else {
        1500
    };
    let tolerance = ((target as f64) * 0.15).round().max(100.0) as usize;
    let minimum = target.saturating_sub(tolerance).max(1);
    let maximum = target + tolerance;
    let unit = if config
        .output_language
        .trim()
        .eq_ignore_ascii_case("english")
    {
        "words"
    } else {
        "non-whitespace characters"
    };
    format!(
        "Target chapter body length: about {target} {unit}; \
         keep it between {minimum} and {maximum} {unit}. \
         Do not pad the chapter with repetition just to reach the target."
    )
}

pub fn planner_prompt(state: &StoryState, config: &StoryConfig) -> String {
    format!(
        "Turn the rough fiction idea into a clean production brief.\n\n\
         User request:\n{}\n\n\
         Default target chapters: {}.\n\n\
         Extract the story's premise, audience, point of view, tone, and core conflict. \
         If the user did not specify a chapter count, keep the default target chapter count.{}",
        state.user_request,
        state.target_chapters,
        get_language_instruction(config)
    )
}

pub fn worldbuilder_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let existing_bible = state.story_bible.trim();
    if state.prior_chapter_count > 0 && !existing_bible.is_empty() {
        format!(
            "Extend the existing story bible for this continuation.\n\n\
             Story brief:\n{}\n\n\
             Existing established story bible (preserve all established world rules, locations, and facts):\n{}\n\n\
             Preserve every established rule, location, and fact above without contradicting or omitting them, \
             and only add new continuation details needed for upcoming chapters.{}",
            state.story_brief,
            existing_bible,
            get_language_instruction(config)
        )
    } else {
        format!(
            "Create a concise but durable story bible.\n\n\
             Story brief:\n{}\n\n\
             Focus on the rules, locations, and pressures that will keep the plot moving. \
             Keep it specific enough for future chapters to stay consistent.{}",
            state.story_brief,
            get_language_instruction(config)
        )
    }
}

pub fn character_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let existing_characters = state.character_sheets.trim();
    if state.prior_chapter_count > 0 && !existing_characters.is_empty() {
        format!(
            "Extend the existing cast for this continuation.\n\n\
             Story brief:\n{}\n\n\
             World bible:\n{}\n\n\
             Existing established character sheets (preserve all established characters and relationships):\n{}\n\n\
             Preserve all established characters, motivations, and relationships above without contradicting or omitting them, \
             and only add new characters or continuation updates.{}",
            state.story_brief,
            state.story_bible,
            existing_characters,
            get_language_instruction(config)
        )
    } else {
        format!(
            "Build a cast that can sustain the story.\n\n\
             Story brief:\n{}\n\n\
             World bible:\n{}\n\n\
             Create a protagonist, antagonist, and supporting cast whose desires collide in interesting ways.{}",
            state.story_brief,
            state.story_bible,
            get_language_instruction(config)
        )
    }
}

pub fn outline_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let prior_count = state.prior_chapter_count;
    let target_chapters = state.target_chapters;

    let (continuation_section, chapter_instruction) = if prior_count > 0 {
        let start_chapter = prior_count + 1;
        let end_chapter = prior_count + target_chapters;
        let prior_summaries = format_recent_summaries(&state.prior_chapter_summaries, 3);
        let mut parts = vec![format!(
            "Recent prior chapter summaries (up to Chapter {prior_count}):\n{prior_summaries}"
        )];
        if !state.prior_closing_excerpt.trim().is_empty() {
            parts.push(format!(
                "Previous chapter closing excerpt (verbatim ending of Chapter {prior_count}):\n{}",
                state.prior_closing_excerpt.trim()
            ));
        }
        if !state.continuity_notes.trim().is_empty() {
            parts.push(format!(
                "Continuity notes:\n{}",
                state.continuity_notes.trim()
            ));
        }
        let section = format!("\n\n{}", parts.join("\n\n"));
        let instr = format!(
            "This is a continuation after Chapter {prior_count}. \
             Produce exactly {target_chapters} chapter beats for Chapters {start_chapter} through {end_chapter}, \
             each with a clear objective, conflict, and ending hook that directly builds on the prior ending."
        );
        (section, instr)
    } else {
        (
            String::new(),
            format!(
                "Produce exactly {target_chapters} chapter beats, each with a clear objective, conflict, and ending hook."
            ),
        )
    };

    format!(
        "Create a chapter outline for a fiction draft.\n\n\
         Story brief:\n{}\n\n\
         World bible:\n{}\n\n\
         Character sheets:\n{}{}\n\n\
         {}{}",
        state.story_brief,
        state.story_bible,
        state.character_sheets,
        continuation_section,
        chapter_instruction,
        get_language_instruction(config)
    )
}

fn current_chapter_beat(state: &StoryState) -> String {
    let idx = state.current_chapter_index.saturating_sub(1);
    if let Some(beat) = state.chapter_beats.get(idx) {
        beat.clone()
    } else {
        format!(
            "Chapter {}: advance the story decisively.",
            actual_chapter_number(state)
        )
    }
}

pub fn writer_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let beat = current_chapter_beat(state);
    let rewrite_mode = if state.revision_notes.is_empty() {
        "no"
    } else {
        "yes"
    };
    let length_instruction = get_chapter_length_instruction(state, config);
    let prior_count = state.prior_chapter_count;
    let actual_chapter = actual_chapter_number(state);
    let total_chapters = prior_count + state.target_chapters;

    let mut all_summaries = state.prior_chapter_summaries.clone();
    all_summaries.extend(state.chapter_summaries.iter().cloned());

    let (closing_excerpt, prev_chapter_num) = if state.current_chapter_index == 1 && prior_count > 0
    {
        (state.prior_closing_excerpt.trim().to_string(), prior_count)
    } else if state.current_chapter_index > 1 && !state.chapters.is_empty() {
        let last = normalize_chapter_text(state.chapters.last().unwrap());
        (
            take_last_chars(&last, 500).trim().to_string(),
            actual_chapter.saturating_sub(1),
        )
    } else {
        (String::new(), 0)
    };

    let closing_section = if !closing_excerpt.is_empty() {
        format!(
            "\n\nPrevious chapter closing excerpt (verbatim last 500 characters of Chapter {prev_chapter_num}; \
             continue seamlessly from this scene and its unresolved details):\n{closing_excerpt}"
        )
    } else {
        String::new()
    };

    let style_ref = if !state.style_reference.is_empty() {
        state.style_reference.as_str()
    } else {
        config.style_reference.as_str()
    };
    let style_block = format_style_reference_block(style_ref);
    let style_section = if !style_block.is_empty() {
        format!("\n\n{style_block}")
    } else {
        String::new()
    };

    let continuation_note = if prior_count > 0 {
        format!(" This is Chapter {actual_chapter} of {total_chapters} in an ongoing story.")
    } else {
        String::new()
    };

    let continuity = if state.continuity_notes.is_empty() {
        "None yet."
    } else {
        state.continuity_notes.as_str()
    };
    let revision_notes = if state.revision_notes.is_empty() {
        "None."
    } else {
        state.revision_notes.as_str()
    };

    format!(
        "Write the requested chapter in polished prose.\n\n\
         Story title: {}\n\n\
         Story brief:\n{}\n\n\
         World bible:\n{}\n\n\
         Character sheets:\n{}\n\n\
         Full outline:\n{}\n\n\
         Current beat:\n{}\n\n\
         Approved chapter summaries:\n{}{}\n\n\
         Continuity notes:\n{}\n\n\
         Rewrite requested: {}\n\
         Revision notes:\n{}\n\n\
         Length requirement:\n{}{}\n\n\
         Write Chapter {} in polished prose.{} Keep it narratively complete, emotionally specific, \
         and aligned with the beat. If revision notes are present, fully rewrite the chapter rather \
         than patching isolated sentences.{}",
        state.story_title,
        state.story_brief,
        state.story_bible,
        state.character_sheets,
        state.plot_outline,
        beat,
        format_recent_summaries(&all_summaries, 3),
        closing_section,
        continuity,
        rewrite_mode,
        revision_notes,
        length_instruction,
        style_section,
        actual_chapter,
        continuation_note,
        get_language_instruction(config)
    )
}

pub fn reviewer_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let actual_chapter = actual_chapter_number(state);
    let total_chapters = state.prior_chapter_count + state.target_chapters;
    let continuity = if state.continuity_notes.is_empty() {
        "None yet."
    } else {
        state.continuity_notes.as_str()
    };
    format!(
        "Review the current chapter for continuity and readiness.\n\n\
         Current chapter: {} of {}\n\n\
         Story brief:\n{}\n\n\
         World bible:\n{}\n\n\
         Character sheets:\n{}\n\n\
         Outline:\n{}\n\n\
         Current chapter draft:\n{}\n\n\
         Existing continuity notes:\n{}\n\n\
         Decide whether the chapter is ready to keep. Approve only if character motivation, continuity, \
         and chapter purpose are all coherent. If not, provide concrete rewrite instructions.{}",
        actual_chapter,
        total_chapters,
        state.story_brief,
        state.story_bible,
        state.character_sheets,
        state.plot_outline,
        state.current_chapter_draft,
        continuity,
        get_language_instruction(config)
    )
}

pub fn showrunner_prompt(state: &StoryState, config: &StoryConfig) -> String {
    let chapter_index = actual_chapter_number(state);
    let target_chapters = state.prior_chapter_count + state.target_chapters;
    let maxed_out =
        state.reviewer_verdict == "Revise" && state.revision_count >= config.max_revision_rounds;
    let verdict = if state.reviewer_verdict.is_empty() {
        "N/A"
    } else {
        state.reviewer_verdict.as_str()
    };
    let summary = if state.current_chapter_summary.is_empty() {
        "Summary unavailable."
    } else {
        state.current_chapter_summary.as_str()
    };
    let continuity = if state.continuity_notes.is_empty() {
        "None yet."
    } else {
        state.continuity_notes.as_str()
    };

    format!(
        "Provide the editorial handoff for the multi-agent fiction room.\n\n\
         Story title: {}\n\
         Current chapter: {} of {}\n\n\
         Reviewer verdict: {}\n\
         Revision count used: {} / {}\n\
         Force accept due to maxed revisions: {}\n\n\
         Current chapter summary:\n{}\n\n\
         Current chapter draft:\n{}\n\n\
         Continuity notes:\n{}\n\n\
         Write a short editorial handoff note for the room. If the story should continue, describe the next focus. \
         If the current chapter should close the run, explain why.{}",
        state.story_title,
        chapter_index,
        target_chapters,
        verdict,
        state.revision_count,
        config.max_revision_rounds,
        if maxed_out { "yes" } else { "no" },
        summary,
        state.current_chapter_draft,
        continuity,
        get_language_instruction(config)
    )
}

pub fn editor_prompt(text: &str, action: &str, context: &str, instruction: &str) -> String {
    let mut context_block = String::new();
    if !context.is_empty() {
        context_block.push_str(&format!("上下文信息：\n{context}"));
    }
    if !instruction.is_empty() {
        context_block.push_str(&format!("\n\n用户指令：\n{instruction}"));
    }

    match action {
        "expand" => format!(
            "请扩写以下文字，增加更多细节和描写。\n\n\
             要求：\n\
             - 保持原文的核心情节和走向\n\
             - 增加环境描写、心理活动、感官细节\n\
             - 扩展对话和互动\n\
             - 扩写后长度为原文的 1.5-2 倍\n\n\
             原文：\n{text}\n\n{context_block}"
        ),
        "compress" => format!(
            "请精简以下文字，去除冗余但保留精华。\n\n\
             要求：\n\
             - 保留核心情节和关键信息\n\
             - 删除重复、冗长的描写\n\
             - 精简对话，保留关键台词\n\
             - 压缩后长度为原文的 60-70%\n\n\
             原文：\n{text}\n\n{context_block}"
        ),
        "polish" => format!(
            "请润色以下文字，提升文采和可读性。\n\n\
             要求：\n\
             - 保持原文结构和情节不变\n\
             - 优化用词，替换平淡词汇\n\
             - 改善句式节奏和韵律\n\
             - 增强文学性和感染力\n\n\
             原文：\n{text}\n\n{context_block}"
        ),
        _ => format!(
            "请改写以下文字，保持原意但换一种表达方式。\n\n\
             要求：\n\
             - 保持原文的核心意思和情感\n\
             - 使用不同的词汇和句式\n\
             - 保持相同的长度范围\n\
             - 确保改写后的文字流畅自然\n\n\
             原文：\n{text}\n\n{context_block}"
        ),
    }
}

/// Carry form choices into every Agent without changing the public API shape.
pub fn enrich_generation_prompt(prompt: &str, payload: &serde_json::Map<String, Value>) -> String {
    let mut constraints = Vec::new();
    for (label, key) in [
        ("Genre", "genre"),
        ("Tone", "tone"),
        ("Audience", "audience"),
    ] {
        if let Some(val) = payload
            .get(key)
            .and_then(|v| v.as_str())
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
        {
            constraints.push(format!("{label}: {val}"));
        }
    }

    if let Some(style) = payload.get("author_style").and_then(|v| v.as_str()) {
        if let Some(profile) = find_author_style(style) {
            constraints.push(format!(
                "Reference author: {}. Use only these high-level narrative qualities: {}. \
                 Create original plot, characters, scenes, and wording; \
                 do not imitate signature phrasing or reproduce existing passages.",
                profile.label, profile.guidance
            ));
        }
    }

    if let Some(style_ref) = payload
        .get("style_reference")
        .and_then(|v| v.as_str())
        .filter(|s| !s.is_empty())
    {
        let block = format_style_reference_block(style_ref);
        if !block.is_empty() {
            constraints.push(format!("Confirmed style preview:\n{block}"));
        } else {
            constraints.push(format!("Confirmed style preview: {style_ref}"));
        }
    }

    if constraints.is_empty() {
        return prompt.to_string();
    }

    format!(
        "{prompt}\n\nCreative constraints:\n{}",
        constraints
            .iter()
            .map(|item| format!("- {item}"))
            .collect::<Vec<_>>()
            .join("\n")
    )
}

/// Build a structured continuation prompt with full story memory and closing hook.
pub fn build_continuation_context_prompt(
    existing_story: &serde_json::Map<String, Value>,
    continue_chapters: usize,
) -> String {
    let get_str = |key: &str| {
        existing_story
            .get(key)
            .and_then(|v| v.as_str())
            .map(|s| s.trim().to_string())
            .unwrap_or_default()
    };

    let story_title = get_str("story_title");
    let story_brief = get_str("story_brief");
    let story_bible = get_str("story_bible");
    let character_sheets = get_str("character_sheets");
    let plot_outline = get_str("plot_outline");
    let continuity_notes = get_str("continuity_notes");

    let existing_chapters: Vec<String> = existing_story
        .get("chapters")
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .map(|v| normalize_chapter_text(v.as_str().unwrap_or("")))
                .collect()
        })
        .unwrap_or_default();

    let raw_summaries: Vec<String> = existing_story
        .get("chapter_summaries")
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .map(|v| v.as_str().unwrap_or("").to_string())
                .collect()
        })
        .unwrap_or_default();

    let existing_summaries = ensure_chapter_summaries(&existing_chapters, &raw_summaries);

    let mut sections = vec![format!("继续创作故事《{story_title}》。")];
    if !story_brief.is_empty() {
        sections.push(format!("故事简介：\n{story_brief}"));
    }
    if !story_bible.is_empty() {
        sections.push(format!("世界观设定：\n{story_bible}"));
    }
    if !character_sheets.is_empty() {
        sections.push(format!("人物设定：\n{character_sheets}"));
    }
    if !plot_outline.is_empty() {
        sections.push(format!("已有大纲：\n{plot_outline}"));
    }
    if !continuity_notes.is_empty() {
        sections.push(format!("连续性备忘：\n{continuity_notes}"));
    }

    let chapter_blocks: Vec<String> = existing_summaries
        .iter()
        .enumerate()
        .map(|(idx, summary)| format!("--- 第 {} 章 ---\n{summary}", idx + 1))
        .collect();
    sections.push(format!(
        "已完成章节（共 {} 章）：\n{}",
        existing_chapters.len(),
        chapter_blocks.join("\n")
    ));

    if let Some(last_chapter) = existing_chapters.last() {
        let normalized = normalize_chapter_text(last_chapter);
        let closing_excerpt = take_last_chars(&normalized, 500).trim().to_string();
        if !closing_excerpt.is_empty() {
            sections.push(format!(
                "上一章结尾原文节选（第 {} 章末尾，请自然承接此处场景与悬念）：\n{closing_excerpt}",
                existing_chapters.len()
            ));
        }
    }

    sections.push(format!(
        "请继续创作后续 {continue_chapters} 章，保持故事的连贯性、人物设定与风格一致性。"
    ));
    sections.join("\n\n")
}
