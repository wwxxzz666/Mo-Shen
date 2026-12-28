//! Structured LLM output schemas and canonical Markdown renderers.

use schemars::JsonSchema;
use serde::{Deserialize, Deserializer, Serialize};
use serde_json::Value;

const MAX_EXACT_F64_INT: f64 = 9_007_199_254_740_992.0;

fn deserialize_null_default_string<'de, D>(deserializer: D) -> Result<String, D::Error>
where
    D: Deserializer<'de>,
{
    Ok(Option::<String>::deserialize(deserializer)?.unwrap_or_default())
}

fn deserialize_null_default_vec<'de, D, T>(deserializer: D) -> Result<Vec<T>, D::Error>
where
    D: Deserializer<'de>,
    T: Deserialize<'de>,
{
    Ok(Option::<Vec<T>>::deserialize(deserializer)?.unwrap_or_default())
}

fn parse_whole_nonneg_f64(f: f64) -> Option<usize> {
    if f.is_finite() && f >= 0.0 && f.fract() == 0.0 && f <= MAX_EXACT_F64_INT {
        usize::try_from(f as u64).ok()
    } else {
        None
    }
}

fn parse_lenient_usize<E>(value: Value, allow_null_default: Option<usize>) -> Result<usize, E>
where
    E: serde::de::Error,
{
    match value {
        Value::Null => allow_null_default
            .ok_or_else(|| E::custom("Expected a non-negative integer, got null.")),
        Value::Number(n) => {
            if let Some(u) = n.as_u64() {
                usize::try_from(u).map_err(|_| E::custom(format!("Integer out of range: {u}")))
            } else if let Some(f) = n.as_f64() {
                parse_whole_nonneg_f64(f)
                    .ok_or_else(|| E::custom(format!("Expected a whole non-negative integer: {f}")))
            } else {
                Err(E::custom(format!("Expected a non-negative integer: {n}")))
            }
        }
        Value::String(s) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                return allow_null_default.ok_or_else(|| {
                    E::custom("Expected a non-negative integer, got empty string.")
                });
            }
            if let Ok(u) = trimmed.parse::<usize>() {
                Ok(u)
            } else if let Ok(f) = trimmed.parse::<f64>() {
                parse_whole_nonneg_f64(f).ok_or_else(|| {
                    E::custom(format!(
                        "Expected a whole non-negative integer string: {trimmed}"
                    ))
                })
            } else {
                Err(E::custom(format!(
                    "Expected a non-negative integer string: {trimmed}"
                )))
            }
        }
        other => Err(E::custom(format!(
            "Expected a non-negative integer, got {other}"
        ))),
    }
}

fn deserialize_target_chapters<'de, D>(deserializer: D) -> Result<usize, D::Error>
where
    D: Deserializer<'de>,
{
    let val = Value::deserialize(deserializer)?;
    let parsed = parse_lenient_usize(val, Some(default_target_chapters()))?;
    Ok(parsed.max(1))
}

fn deserialize_chapter_number<'de, D>(deserializer: D) -> Result<usize, D::Error>
where
    D: Deserializer<'de>,
{
    let val = Value::deserialize(deserializer)?;
    parse_lenient_usize(val, None)
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct StoryPlan {
    /// Working title for the novel or novella.
    pub title: String,
    /// One-paragraph premise for the story.
    pub premise: String,
    /// Primary genre and subgenre if relevant.
    pub genre: String,
    /// Desired emotional tone and reading experience.
    pub tone: String,
    /// Target audience for the story.
    pub audience: String,
    /// Narrative point of view, such as first person or close third.
    pub pov: String,
    /// Narrative tense, such as past tense or present tense.
    pub tense: String,
    /// The central conflict driving the story.
    pub core_conflict: String,
    /// Concrete elements or scenes that must appear in the story.
    #[serde(default, deserialize_with = "deserialize_null_default_vec")]
    pub must_include: Vec<String>,
    /// Recommended chapter count for the first draft.
    #[serde(
        default = "default_target_chapters",
        deserialize_with = "deserialize_target_chapters"
    )]
    pub target_chapters: usize,
}

fn default_target_chapters() -> usize {
    1
}

pub fn render_story_plan(plan: &StoryPlan) -> String {
    let must_include = if plan.must_include.is_empty() {
        "- None specified".to_string()
    } else {
        plan.must_include
            .iter()
            .map(|item| format!("- {item}"))
            .collect::<Vec<_>>()
            .join("\n")
    };

    [
        format!("# {}", plan.title),
        String::new(),
        format!("**Premise**: {}", plan.premise),
        String::new(),
        format!("**Genre**: {}", plan.genre),
        format!("**Tone**: {}", plan.tone),
        format!("**Audience**: {}", plan.audience),
        format!("**POV**: {}", plan.pov),
        format!("**Tense**: {}", plan.tense),
        format!("**Core Conflict**: {}", plan.core_conflict),
        format!("**Target Chapters**: {}", plan.target_chapters),
        String::new(),
        "## Must Include".to_string(),
        must_include,
    ]
    .join("\n")
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct StoryWorld {
    /// High-level world summary for the story.
    pub world_summary: String,
    /// Important rules, constraints, or genre promises that should stay consistent.
    #[serde(default, deserialize_with = "deserialize_null_default_vec")]
    pub rules: Vec<String>,
    /// Important locations that should shape the plot.
    #[serde(default, deserialize_with = "deserialize_null_default_vec")]
    pub key_locations: Vec<String>,
    /// Why this world naturally keeps producing conflict and momentum.
    pub conflict_engine: String,
}

pub fn render_story_world(world: &StoryWorld) -> String {
    let rules = if world.rules.is_empty() {
        "- None".to_string()
    } else {
        world
            .rules
            .iter()
            .map(|item| format!("- {item}"))
            .collect::<Vec<_>>()
            .join("\n")
    };
    let locations = if world.key_locations.is_empty() {
        "- None".to_string()
    } else {
        world
            .key_locations
            .iter()
            .map(|item| format!("- {item}"))
            .collect::<Vec<_>>()
            .join("\n")
    };

    [
        "## World Summary".to_string(),
        world.world_summary.clone(),
        String::new(),
        "## Rules".to_string(),
        rules,
        String::new(),
        "## Key Locations".to_string(),
        locations,
        String::new(),
        "## Conflict Engine".to_string(),
        world.conflict_engine.clone(),
    ]
    .join("\n")
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct CharacterBundle {
    /// Profile of the protagonist with goals and flaws.
    pub protagonist: String,
    /// Profile of the antagonist or primary opposing force.
    pub antagonist: String,
    /// Important supporting characters and what each contributes.
    #[serde(default, deserialize_with = "deserialize_null_default_vec")]
    pub supporting_cast: Vec<String>,
    /// How the main characters relate to and pressure each other.
    pub relationship_web: String,
}

pub fn render_character_bundle(bundle: &CharacterBundle) -> String {
    let cast = if bundle.supporting_cast.is_empty() {
        "- None".to_string()
    } else {
        bundle
            .supporting_cast
            .iter()
            .map(|item| format!("- {item}"))
            .collect::<Vec<_>>()
            .join("\n")
    };

    [
        "## Protagonist".to_string(),
        bundle.protagonist.clone(),
        String::new(),
        "## Antagonist".to_string(),
        bundle.antagonist.clone(),
        String::new(),
        "## Supporting Cast".to_string(),
        cast,
        String::new(),
        "## Relationship Web".to_string(),
        bundle.relationship_web.clone(),
    ]
    .join("\n")
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct ChapterBeat {
    /// 1-based chapter index.
    #[serde(deserialize_with = "deserialize_chapter_number")]
    pub chapter_number: usize,
    /// Working chapter title.
    pub title: String,
    /// What the chapter must accomplish.
    pub objective: String,
    /// The central pressure or conflict in the chapter.
    pub conflict: String,
    /// How the chapter should propel the reader forward.
    pub ending_hook: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct StoryOutline {
    /// One-sentence story logline.
    pub logline: String,
    /// Short explanation of the story arc.
    pub act_structure: String,
    /// Ordered chapter beats for the draft.
    #[serde(default, deserialize_with = "deserialize_null_default_vec")]
    pub chapter_beats: Vec<ChapterBeat>,
}

pub fn render_story_outline(outline: &StoryOutline) -> String {
    let mut beat_lines = Vec::new();
    for beat in &outline.chapter_beats {
        beat_lines.push(format!(
            "### Chapter {}: {}",
            beat.chapter_number, beat.title
        ));
        beat_lines.push(format!("- Objective: {}", beat.objective));
        beat_lines.push(format!("- Conflict: {}", beat.conflict));
        beat_lines.push(format!("- Ending Hook: {}", beat.ending_hook));
        beat_lines.push(String::new());
    }
    if beat_lines.is_empty() {
        beat_lines.push("- No chapter beats generated".to_string());
    }

    let mut lines = vec![
        "## Logline".to_string(),
        outline.logline.clone(),
        String::new(),
        "## Act Structure".to_string(),
        outline.act_structure.clone(),
        String::new(),
        "## Chapter Beats".to_string(),
    ];
    lines.extend(beat_lines);
    lines.join("\n").trim_end().to_string()
}

pub fn outline_to_beat_text(outline: &StoryOutline) -> Vec<String> {
    outline
        .chapter_beats
        .iter()
        .map(|beat| {
            [
                format!("Chapter {}: {}", beat.chapter_number, beat.title),
                format!("Objective: {}", beat.objective),
                format!("Conflict: {}", beat.conflict),
                format!("Ending Hook: {}", beat.ending_hook),
            ]
            .join("\n")
        })
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, JsonSchema)]
pub enum ReviewVerdict {
    Approve,
    Revise,
}

impl ReviewVerdict {
    pub fn as_str(&self) -> &'static str {
        match self {
            ReviewVerdict::Approve => "Approve",
            ReviewVerdict::Revise => "Revise",
        }
    }
}

impl<'de> Deserialize<'de> for ReviewVerdict {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        let raw = String::deserialize(deserializer)?;
        match raw.trim().to_ascii_lowercase().as_str() {
            "approve" | "approved" => Ok(ReviewVerdict::Approve),
            "revise" | "revision" | "reject" => Ok(ReviewVerdict::Revise),
            other => Err(serde::de::Error::custom(format!(
                "Invalid ReviewVerdict: {other}"
            ))),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct ChapterReview {
    /// Approve if the chapter is ready to keep, otherwise Revise.
    pub verdict: ReviewVerdict,
    /// Important canon, timeline, or emotional continuity notes to preserve.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub continuity_notes: String,
    /// Specific changes the writer should make if the chapter needs revision.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub revision_instructions: String,
    /// A concise summary of the current chapter for future context retrieval.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub chapter_summary: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, JsonSchema)]
pub enum ShowrunnerStatus {
    Continue,
    Complete,
}

impl ShowrunnerStatus {
    pub fn as_str(&self) -> &'static str {
        match self {
            ShowrunnerStatus::Continue => "Continue",
            ShowrunnerStatus::Complete => "Complete",
        }
    }
}

impl<'de> Deserialize<'de> for ShowrunnerStatus {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        let raw = String::deserialize(deserializer)?;
        match raw.trim().to_ascii_lowercase().as_str() {
            "continue" => Ok(ShowrunnerStatus::Continue),
            "complete" | "completed" | "done" => Ok(ShowrunnerStatus::Complete),
            other => Err(serde::de::Error::custom(format!(
                "Invalid ShowrunnerStatus: {other}"
            ))),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct ShowrunnerDecision {
    /// Continue if another chapter should be drafted, otherwise Complete.
    pub status: ShowrunnerStatus,
    /// Short editorial note on what is working and what to carry forward.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub editorial_note: String,
    /// Guidance for the next chapter, or a closing note if the story is done.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub next_chapter_focus: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, JsonSchema)]
pub struct EditResult {
    /// The edited text after the operation.
    pub edited_text: String,
    /// A brief summary of what changes were made.
    #[serde(default, deserialize_with = "deserialize_null_default_string")]
    pub changes_summary: String,
}
