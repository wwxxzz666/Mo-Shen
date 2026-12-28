//! Specialized multi-agent fiction roles (Planner, Worldbuilder, Character Designer,
//! Outline Agent, Chapter Writer, Continuity Reviewer, Showrunner).

use std::sync::OnceLock;

use regex::Regex;
use serde::de::DeserializeOwned;

use crate::config::StoryConfig;
use crate::error::{AppError, AppResult};
use crate::formatting::{
    ensure_chapter_summaries, normalize_chapter_text, render_manuscript, summarize_chapter_fallback,
};
use crate::llm::{schema_for_inline, DynChatModel};
use crate::prompts::{
    character_prompt, outline_prompt, planner_prompt, reviewer_prompt, role_system_prompt,
    showrunner_prompt, worldbuilder_prompt, writer_prompt,
};
use crate::schemas::{
    outline_to_beat_text, render_character_bundle, render_story_outline, render_story_plan,
    render_story_world, ChapterReview, CharacterBundle, ReviewVerdict, ShowrunnerDecision,
    ShowrunnerStatus, StoryOutline, StoryPlan, StoryWorld,
};

use super::state::StoryState;

fn fallback_beats(target_chapters: usize, start_chapter: usize) -> Vec<String> {
    (start_chapter..start_chapter + target_chapters)
        .map(|idx| {
            [
                format!("Chapter {idx}: Working Beat {idx}"),
                "Objective: Advance the central conflict.".to_string(),
                "Conflict: Force the protagonist to make a meaningful choice.".to_string(),
                "Ending Hook: End with a turn that pulls readers into the next chapter."
                    .to_string(),
            ]
            .join("\n")
        })
        .collect()
}

fn first_nonempty_title(text: &str, default: &str) -> String {
    for line in text.lines() {
        let cleaned = line.trim().trim_start_matches('#').trim();
        if !cleaned.is_empty() {
            return cleaned.to_string();
        }
    }
    default.to_string()
}

fn merge_existing_canon(existing: &str, generated: &str) -> String {
    let existing_clean = existing.trim();
    let generated_clean = generated.trim();
    if existing_clean.is_empty() {
        return generated_clean.to_string();
    }
    if generated_clean.is_empty() {
        return existing_clean.to_string();
    }
    if generated_clean.contains(existing_clean) {
        return generated_clean.to_string();
    }
    format!("{existing_clean}\n\n{generated_clean}")
}

fn is_fallback_approve(text: &str) -> bool {
    static APPROVE_RE: OnceLock<Regex> = OnceLock::new();
    static NEGATED_RE: OnceLock<Regex> = OnceLock::new();
    let approve_re =
        APPROVE_RE.get_or_init(|| Regex::new(r"(?i)\bapprov(?:e|ed)\b").expect("valid regex"));
    let negated_re = NEGATED_RE.get_or_init(|| {
        Regex::new(
            r"(?i)\b(?:not|do\s+not|don't|does\s+not|cannot|can't|never)\s+approv(?:e|ed)\b|\b(?:disapprov|unapprov)",
        )
        .expect("valid regex")
    });
    approve_re.is_match(text) && !negated_re.is_match(text)
}

/// Invoke an LLM role with structured JSON output, falling back to plain text only on
/// structured output parsing or schema-validation failures.
async fn call_structured_or_fallback<T>(
    model: &DynChatModel,
    role_name: &str,
    prompt: &str,
    schema_name: &str,
    schema_value: serde_json::Value,
) -> AppResult<(Option<T>, String)>
where
    T: DeserializeOwned,
{
    let system_prompt = role_system_prompt(role_name);
    match model
        .generate_structured_json(system_prompt, prompt, schema_name, &schema_value)
        .await
    {
        Ok(val) => match serde_json::from_value::<T>(val) {
            Ok(parsed) => Ok((Some(parsed), String::new())),
            Err(_) => {
                let text = model.generate(system_prompt, prompt).await?;
                Ok((None, text))
            }
        },
        Err(AppError::StructuredOutput(_)) => {
            let text = model.generate(system_prompt, prompt).await?;
            Ok((None, text))
        }
        Err(err) => Err(err),
    }
}

pub struct RoleAgents {
    deep_model: DynChatModel,
    quick_model: DynChatModel,
    config: StoryConfig,
}

impl RoleAgents {
    pub fn new(deep_model: DynChatModel, quick_model: DynChatModel, config: StoryConfig) -> Self {
        Self {
            deep_model,
            quick_model,
            config,
        }
    }

    pub async fn run_role(&self, role_name: &str, state: &mut StoryState) -> AppResult<()> {
        match role_name {
            "Planner" => self.run_planner(state).await,
            "Worldbuilder" => self.run_worldbuilder(state).await,
            "Character Designer" => self.run_character(state).await,
            "Outline Agent" => self.run_outline(state).await,
            "Chapter Writer" => self.run_writer(state).await,
            "Continuity Reviewer" => self.run_reviewer(state).await,
            "Showrunner" => self.run_showrunner(state).await,
            other => Err(AppError::Workflow(format!("Unknown role agent: {other}"))),
        }
    }

    async fn run_planner(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = planner_prompt(state, &self.config);
        let schema = schema_for_inline::<StoryPlan>()?;
        let (structured, text) = call_structured_or_fallback::<StoryPlan>(
            &self.deep_model,
            "Planner",
            &prompt,
            "StoryPlan",
            schema,
        )
        .await?;

        let existing_title = if state.prior_chapter_count > 0 {
            state.story_title.trim().to_string()
        } else {
            String::new()
        };

        if let Some(plan) = structured {
            let rendered = render_story_plan(&plan);
            state.story_title = if !existing_title.is_empty() {
                existing_title
            } else {
                plan.title
            };
            state.story_brief = rendered;
        } else {
            state.story_title = if !existing_title.is_empty() {
                existing_title
            } else {
                first_nonempty_title(&text, "Untitled Story")
            };
            state.story_brief = text;
        }
        Ok(())
    }

    async fn run_worldbuilder(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = worldbuilder_prompt(state, &self.config);
        let schema = schema_for_inline::<StoryWorld>()?;
        let (structured, text) = call_structured_or_fallback::<StoryWorld>(
            &self.quick_model,
            "Worldbuilder",
            &prompt,
            "StoryWorld",
            schema,
        )
        .await?;

        let existing = state.story_bible.trim().to_string();
        let is_continuation = state.prior_chapter_count > 0;
        let generated = match structured {
            Some(world) => render_story_world(&world),
            None => text.trim().to_string(),
        };

        state.story_bible = if is_continuation {
            merge_existing_canon(&existing, &generated)
        } else if !generated.is_empty() {
            generated
        } else {
            existing
        };
        Ok(())
    }

    async fn run_character(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = character_prompt(state, &self.config);
        let schema = schema_for_inline::<CharacterBundle>()?;
        let (structured, text) = call_structured_or_fallback::<CharacterBundle>(
            &self.quick_model,
            "Character Designer",
            &prompt,
            "CharacterBundle",
            schema,
        )
        .await?;

        let existing = state.character_sheets.trim().to_string();
        let is_continuation = state.prior_chapter_count > 0;
        let generated = match structured {
            Some(bundle) => render_character_bundle(&bundle),
            None => text.trim().to_string(),
        };

        state.character_sheets = if is_continuation {
            merge_existing_canon(&existing, &generated)
        } else if !generated.is_empty() {
            generated
        } else {
            existing
        };
        Ok(())
    }

    async fn run_outline(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = outline_prompt(state, &self.config);
        let schema = schema_for_inline::<StoryOutline>()?;
        let (structured, text) = call_structured_or_fallback::<StoryOutline>(
            &self.deep_model,
            "Outline Agent",
            &prompt,
            "StoryOutline",
            schema,
        )
        .await?;

        let start_chapter = state.prior_chapter_count + 1;
        if let Some(outline) = structured {
            let rendered = render_story_outline(&outline);
            let mut beats = outline_to_beat_text(&outline);
            if beats.is_empty() {
                beats = fallback_beats(state.target_chapters, start_chapter);
            }
            state.plot_outline = rendered;
            state.chapter_beats = beats;
        } else {
            state.plot_outline = text;
            state.chapter_beats = fallback_beats(state.target_chapters, start_chapter);
        }
        Ok(())
    }

    async fn run_writer(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = writer_prompt(state, &self.config);
        let text = self
            .quick_model
            .generate(role_system_prompt("Chapter Writer"), &prompt)
            .await?;
        state.current_chapter_draft = normalize_chapter_text(&text);
        Ok(())
    }

    async fn run_reviewer(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = reviewer_prompt(state, &self.config);
        let schema = schema_for_inline::<ChapterReview>()?;
        let (structured, text) = call_structured_or_fallback::<ChapterReview>(
            &self.quick_model,
            "Continuity Reviewer",
            &prompt,
            "ChapterReview",
            schema,
        )
        .await?;

        if let Some(review) = structured {
            if review.verdict == ReviewVerdict::Revise {
                state.revision_count += 1;
            }
            let existing_notes = state.continuity_notes.trim().to_string();
            let new_notes = review.continuity_notes.trim().to_string();
            state.continuity_notes = if !existing_notes.is_empty() && !new_notes.is_empty() {
                if existing_notes.contains(&new_notes) {
                    existing_notes
                } else if new_notes.contains(&existing_notes) {
                    new_notes
                } else {
                    format!("{existing_notes}\n\n{new_notes}")
                }
            } else if !new_notes.is_empty() {
                new_notes
            } else {
                existing_notes
            };
            state.reviewer_verdict = review.verdict.as_str().to_string();
            state.revision_notes = review.revision_instructions;
            state.current_chapter_summary = review.chapter_summary;
        } else {
            let verdict = if is_fallback_approve(&text) {
                ReviewVerdict::Approve
            } else {
                ReviewVerdict::Revise
            };
            if verdict == ReviewVerdict::Revise {
                state.revision_count += 1;
            }
            state.reviewer_verdict = verdict.as_str().to_string();
            state.revision_notes = text;
            state.current_chapter_summary =
                summarize_chapter_fallback(&state.current_chapter_draft, 360);
        }
        Ok(())
    }

    async fn run_showrunner(&self, state: &mut StoryState) -> AppResult<()> {
        let prompt = showrunner_prompt(state, &self.config);
        let schema = schema_for_inline::<ShowrunnerDecision>()?;
        let (structured, text) = call_structured_or_fallback::<ShowrunnerDecision>(
            &self.deep_model,
            "Showrunner",
            &prompt,
            "ShowrunnerDecision",
            schema,
        )
        .await?;

        let chapter_index = state.current_chapter_index;
        let target_chapters = state.target_chapters;
        let default_status = if chapter_index >= target_chapters {
            ShowrunnerStatus::Complete
        } else {
            ShowrunnerStatus::Continue
        };

        let (editorial_note, next_focus, mut status) = if let Some(decision) = structured {
            (
                decision.editorial_note,
                decision.next_chapter_focus,
                decision.status,
            )
        } else {
            (text, String::new(), default_status)
        };

        if chapter_index >= target_chapters {
            status = ShowrunnerStatus::Complete;
        }

        let mut accepted_chapters: Vec<String> = state
            .chapters
            .iter()
            .map(|c| normalize_chapter_text(c))
            .collect();
        let mut accepted_summaries = state.chapter_summaries.clone();

        if accepted_chapters.len() < chapter_index {
            let current_chapter = normalize_chapter_text(&state.current_chapter_draft);
            if current_chapter.is_empty() {
                return Err(AppError::Workflow(format!(
                    "Chapter {chapter_index} is empty and cannot be accepted."
                )));
            }
            accepted_chapters.push(current_chapter);
        }

        let current_summary = state.current_chapter_summary.trim().to_string();
        if !current_summary.is_empty() {
            if accepted_summaries.len() < chapter_index {
                let earlier_len = chapter_index.saturating_sub(1).min(accepted_chapters.len());
                accepted_summaries = ensure_chapter_summaries(
                    &accepted_chapters[..earlier_len],
                    &accepted_summaries,
                );
                while accepted_summaries.len() < chapter_index.saturating_sub(1) {
                    accepted_summaries.push(String::new());
                }
                accepted_summaries.push(current_summary);
            } else if let Some(slot) = accepted_summaries.get_mut(chapter_index.saturating_sub(1)) {
                if slot.trim().is_empty() {
                    *slot = current_summary;
                }
            }
        }

        accepted_summaries = ensure_chapter_summaries(&accepted_chapters, &accepted_summaries);
        let final_manuscript = render_manuscript(&accepted_chapters);

        state.chapters = accepted_chapters;
        state.chapter_summaries = accepted_summaries;
        state.current_chapter_summary.clear();
        state.showrunner_note = editorial_note;
        state.showrunner_status = status.as_str().to_string();
        state.final_manuscript = final_manuscript;
        state.revision_notes.clear();
        state.reviewer_verdict.clear();
        state.revision_count = 0;

        if status == ShowrunnerStatus::Continue && chapter_index < target_chapters {
            state.current_chapter_index = chapter_index + 1;
            if !next_focus.trim().is_empty() {
                let combined = if state.continuity_notes.trim().is_empty() {
                    format!("Showrunner handoff:\n{}", next_focus.trim())
                } else {
                    format!(
                        "{}\n\nShowrunner handoff:\n{}",
                        state.continuity_notes.trim(),
                        next_focus.trim()
                    )
                };
                state.continuity_notes = combined;
            }
        }

        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fallback_approve_guards_negations() {
        assert!(is_fallback_approve("APPROVE: ready to keep."));
        assert!(is_fallback_approve("Approved with minor note."));
        assert!(!is_fallback_approve("NOT APPROVE"));
        assert!(!is_fallback_approve("NOT APPROVED yet"));
        assert!(!is_fallback_approve("DO NOT APPROVE this draft"));
        assert!(!is_fallback_approve("Don't approve until timeline fixed"));
        assert!(!is_fallback_approve("DISAPPROVE"));
        assert!(!is_fallback_approve("Unapproved draft"));
        assert!(!is_fallback_approve("Revise chapter pacing"));
    }
}
