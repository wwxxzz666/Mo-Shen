//! Runtime configuration, environment overrides, workshop limits, and author style profiles.

use std::env;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::error::{AppError, AppResult};
use crate::formatting::normalize_style_reference;
use crate::orchestration::state::ContinuationContext;

pub const VALID_WORKFLOW_MODES: [&str; 3] = ["quick", "standard", "deep"];
pub const MIN_TARGET_CHAPTER_LENGTH: usize = 300;
pub const MAX_TARGET_CHAPTER_LENGTH: usize = 5000;
pub const DEFAULT_TARGET_CHAPTER_LENGTH: usize = 1500;
pub const DEFAULT_TARGET_CHAPTERS: usize = 3;
pub const DEFAULT_MAX_REVISION_ROUNDS: usize = 2;
pub const DEFAULT_MAX_RECUR_LIMIT: usize = 80;

#[derive(Debug, Clone, Copy)]
pub struct WorkshopLimits {
    pub label: &'static str,
    pub max_chapters: Option<usize>,
    pub max_chapter_length: usize,
    pub max_continue_chapters: Option<usize>,
    pub max_continuations: Option<usize>,
}

pub fn get_workshop_limits(mode: &str) -> WorkshopLimits {
    match normalize_workflow_mode(mode) {
        "standard" => WorkshopLimits {
            label: "故事工坊",
            max_chapters: None,
            max_chapter_length: 5000,
            max_continue_chapters: Some(5),
            max_continuations: Some(2),
        },
        "deep" => WorkshopLimits {
            label: "长篇工坊",
            max_chapters: None,
            max_chapter_length: 5000,
            max_continue_chapters: None,
            max_continuations: None,
        },
        _ => WorkshopLimits {
            label: "灵感工坊",
            max_chapters: None,
            max_chapter_length: 5000,
            max_continue_chapters: Some(3),
            max_continuations: Some(2),
        },
    }
}

#[derive(Debug, Clone, Copy)]
pub struct AuthorStyleProfile {
    pub key: &'static str,
    pub label: &'static str,
    pub guidance: &'static str,
}

pub const AUTHOR_STYLE_PROFILES: [AuthorStyleProfile; 7] = [
    AuthorStyleProfile {
        key: "jia_pingwa",
        label: "贾平凹",
        guidance: "favor grounded local detail, layered human relationships, and a patient, quietly pressurized narrative pace",
    },
    AuthorStyleProfile {
        key: "wang_xiaobo",
        label: "王小波",
        guidance: "favor lucid wit, restrained irony, intellectual play, and a clear-eyed response to absurd situations",
    },
    AuthorStyleProfile {
        key: "wang_shuo",
        label: "王朔",
        guidance: "favor lively urban dialogue, sharp social observation, irreverent humor, and characters who reveal themselves through verbal sparring",
    },
    AuthorStyleProfile {
        key: "lv_xin",
        label: "吕新",
        guidance: "favor restraint, distance, suggestive fragments, and emotional weight carried by what remains unsaid",
    },
    AuthorStyleProfile {
        key: "tian_er",
        label: "田耳",
        guidance: "favor everyday texture, a quietly uncanny undercurrent, vivid secondary characters, and tension emerging from ordinary life",
    },
    AuthorStyleProfile {
        key: "su_tong",
        label: "苏童",
        guidance: "favor sensory imagery, family and social undercurrents, elegant darkness, and a durable sense of fate",
    },
    AuthorStyleProfile {
        key: "yu_hua",
        label: "余华",
        guidance: "favor plainspoken narration, concrete events, emotional restraint, and humane attention to absurd or difficult circumstances",
    },
];

pub fn find_author_style(value: &str) -> Option<&'static AuthorStyleProfile> {
    let candidate = value.trim().to_ascii_lowercase();
    AUTHOR_STYLE_PROFILES.iter().find(|p| p.key == candidate)
}

pub fn normalize_author_style(value: &str) -> String {
    find_author_style(value)
        .map(|p| p.key.to_string())
        .unwrap_or_default()
}

pub fn get_author_style_label(value: &str) -> String {
    find_author_style(value)
        .map(|p| p.label.to_string())
        .unwrap_or_default()
}

pub fn get_author_style_guidance(value: &str) -> String {
    find_author_style(value)
        .map(|p| p.guidance.to_string())
        .unwrap_or_default()
}

pub fn normalize_workflow_mode(mode: &str) -> &'static str {
    match mode.trim().to_ascii_lowercase().as_str() {
        "quick" => "quick",
        "standard" => "standard",
        "deep" => "deep",
        _ => "quick",
    }
}

pub fn normalize_target_chapter_length_usize(value: usize) -> usize {
    value.clamp(MIN_TARGET_CHAPTER_LENGTH, MAX_TARGET_CHAPTER_LENGTH)
}

pub fn normalize_target_chapter_length(value: Option<i64>, default: usize) -> usize {
    let parsed = value.unwrap_or(default as i64);
    parsed.clamp(
        MIN_TARGET_CHAPTER_LENGTH as i64,
        MAX_TARGET_CHAPTER_LENGTH as i64,
    ) as usize
}

pub fn normalize_target_chapter_length_value(value: Option<&Value>, default: usize) -> usize {
    let parsed = match value {
        Some(Value::Number(n)) => n.as_i64().or_else(|| n.as_f64().map(|f| f as i64)),
        Some(Value::String(s)) => s.trim().parse::<i64>().ok(),
        _ => None,
    };
    normalize_target_chapter_length(parsed, default)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StoryConfig {
    pub results_dir: PathBuf,
    pub llm_provider: String,
    pub deep_think_llm: String,
    pub quick_think_llm: String,
    pub backend_url: Option<String>,
    pub deepseek_reasoning_effort: Option<String>,
    pub deepseek_thinking_enabled: bool,
    pub output_language: String,
    pub target_chapters: usize,
    pub max_revision_rounds: usize,
    pub target_chapter_length: usize,
    pub max_recur_limit: usize,
    pub workflow_mode: String,
    pub author_style: String,
    pub author_style_label: String,
    pub author_style_guidance: String,
    pub style_reference: String,
    pub fast_mode: bool,
    #[serde(skip)]
    pub continuation_context: Option<ContinuationContext>,
}

impl Default for StoryConfig {
    fn default() -> Self {
        Self::from_env()
    }
}

fn parse_bool_env(val: &str) -> bool {
    matches!(
        val.trim().to_ascii_lowercase().as_str(),
        "true" | "1" | "yes" | "on"
    )
}

impl StoryConfig {
    /// Load default configuration with environment variable overrides applied.
    pub fn from_env() -> Self {
        let results_dir = env::var("STORYAGENTS_RESULTS_DIR")
            .ok()
            .filter(|v| !v.trim().is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("stories"));

        let mut cfg = Self {
            results_dir,
            llm_provider: "deepseek".to_string(),
            deep_think_llm: "deepseek-chat".to_string(),
            quick_think_llm: "deepseek-chat".to_string(),
            backend_url: None,
            deepseek_reasoning_effort: None,
            deepseek_thinking_enabled: false,
            output_language: "Chinese".to_string(),
            target_chapters: DEFAULT_TARGET_CHAPTERS,
            max_revision_rounds: DEFAULT_MAX_REVISION_ROUNDS,
            target_chapter_length: DEFAULT_TARGET_CHAPTER_LENGTH,
            max_recur_limit: DEFAULT_MAX_RECUR_LIMIT,
            workflow_mode: "quick".to_string(),
            author_style: String::new(),
            author_style_label: String::new(),
            author_style_guidance: String::new(),
            style_reference: String::new(),
            fast_mode: true,
            continuation_context: None,
        };

        if let Ok(v) = env::var("STORYAGENTS_LLM_PROVIDER") {
            if !v.trim().is_empty() {
                cfg.llm_provider = v.trim().to_string();
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_DEEP_THINK_LLM") {
            if !v.trim().is_empty() {
                cfg.deep_think_llm = v.trim().to_string();
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_QUICK_THINK_LLM") {
            if !v.trim().is_empty() {
                cfg.quick_think_llm = v.trim().to_string();
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_LLM_BACKEND_URL") {
            if !v.trim().is_empty() {
                cfg.backend_url = Some(v.trim().to_string());
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_OUTPUT_LANGUAGE") {
            if !v.trim().is_empty() {
                cfg.output_language = v.trim().to_string();
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_TARGET_CHAPTERS") {
            if let Ok(parsed) = v.trim().parse::<usize>() {
                if parsed >= 1 {
                    cfg.target_chapters = parsed;
                }
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_TARGET_CHAPTER_LENGTH") {
            if let Ok(parsed) = v.trim().parse::<i64>() {
                cfg.target_chapter_length =
                    normalize_target_chapter_length(Some(parsed), DEFAULT_TARGET_CHAPTER_LENGTH);
            }
        }
        if let Ok(v) = env::var("STORYAGENTS_MAX_REVISION_ROUNDS") {
            if let Ok(parsed) = v.trim().parse::<usize>() {
                cfg.max_revision_rounds = parsed;
            }
        }

        let explicit_mode = env::var("STORYAGENTS_WORKFLOW_MODE")
            .ok()
            .filter(|v| !v.trim().is_empty());
        if let Ok(v) = env::var("STORYAGENTS_FAST_MODE") {
            if !v.trim().is_empty() {
                cfg.fast_mode = parse_bool_env(&v);
                if explicit_mode.is_none() {
                    cfg.workflow_mode = if cfg.fast_mode { "quick" } else { "deep" }.to_string();
                }
            }
        }
        if let Some(mode) = explicit_mode {
            cfg.workflow_mode = normalize_workflow_mode(&mode).to_string();
        }

        cfg.normalize();
        cfg
    }

    pub fn normalize(&mut self) {
        self.workflow_mode = normalize_workflow_mode(&self.workflow_mode).to_string();
        self.fast_mode = self.workflow_mode == "quick";
        self.target_chapter_length =
            normalize_target_chapter_length_usize(self.target_chapter_length);
        if self.workflow_mode == "deep" {
            self.max_revision_rounds = self.max_revision_rounds.max(3);
        }
        let key = normalize_author_style(&self.author_style);
        self.author_style_label = get_author_style_label(&key);
        self.author_style_guidance = get_author_style_guidance(&key);
        self.author_style = key;
    }

    pub fn set_author_style(&mut self, style: &str) {
        let key = normalize_author_style(style);
        self.author_style_label = get_author_style_label(&key);
        self.author_style_guidance = get_author_style_guidance(&key);
        self.author_style = key;
    }

    pub fn apply_overrides(&mut self, overrides: &RequestOverrides) {
        if let Some(ref v) = overrides.llm_provider {
            self.llm_provider = v.clone();
        }
        if let Some(ref v) = overrides.deep_think_llm {
            self.deep_think_llm = v.clone();
        }
        if let Some(ref v) = overrides.quick_think_llm {
            self.quick_think_llm = v.clone();
        }
        if let Some(ref v) = overrides.backend_url {
            self.backend_url = Some(v.clone());
        }
        if let Some(ref v) = overrides.workflow_mode {
            self.workflow_mode = normalize_workflow_mode(v).to_string();
            self.fast_mode = self.workflow_mode == "quick";
            if self.workflow_mode == "deep" {
                self.max_revision_rounds = self.max_revision_rounds.max(3);
            }
        }
        if let Some(ref v) = overrides.output_language {
            self.output_language = v.clone();
        }
        if let Some(v) = overrides.target_chapters {
            self.target_chapters = v;
        }
        if let Some(v) = overrides.target_chapter_length {
            self.target_chapter_length = normalize_target_chapter_length_usize(v);
        }
        if let Some(ref v) = overrides.results_dir {
            self.results_dir = PathBuf::from(v);
        }
        if let Some(ref v) = overrides.deepseek_reasoning_effort {
            self.deepseek_reasoning_effort = Some(v.clone());
        }
        if let Some(v) = overrides.deepseek_thinking_enabled {
            self.deepseek_thinking_enabled = v;
        }
        if let Some(ref v) = overrides.author_style {
            self.set_author_style(v);
        }
        if let Some(ref v) = overrides.style_reference {
            self.style_reference = v.clone();
        }
        if let Some(ref ctx) = overrides.continuation_context {
            self.continuation_context = Some(ctx.clone());
        }
        self.normalize();
    }
}

#[derive(Debug, Clone, Default)]
pub struct RequestOverrides {
    pub llm_provider: Option<String>,
    pub deep_think_llm: Option<String>,
    pub quick_think_llm: Option<String>,
    pub backend_url: Option<String>,
    pub workflow_mode: Option<String>,
    pub output_language: Option<String>,
    pub target_chapters: Option<usize>,
    pub target_chapter_length: Option<usize>,
    pub results_dir: Option<String>,
    pub deepseek_reasoning_effort: Option<String>,
    pub deepseek_thinking_enabled: Option<bool>,
    pub author_style: Option<String>,
    pub style_reference: Option<String>,
    pub continuation_context: Option<ContinuationContext>,
}

fn positive_int_from_value(value: Option<&Value>, field_name: &str) -> AppResult<usize> {
    let parsed = match value {
        Some(Value::Number(n)) => n.as_i64().ok_or_else(|| {
            AppError::Validation(format!("Field '{field_name}' must be a positive integer."))
        })?,
        Some(Value::String(s)) => s.trim().parse::<i64>().map_err(|_| {
            AppError::Validation(format!("Field '{field_name}' must be a positive integer."))
        })?,
        _ => {
            return Err(AppError::Validation(format!(
                "Field '{field_name}' must be a positive integer."
            )))
        }
    };
    if parsed < 1 {
        return Err(AppError::Validation(format!(
            "Field '{field_name}' must be at least 1."
        )));
    }
    Ok(parsed as usize)
}

fn non_empty_str<'a>(payload: &'a serde_json::Map<String, Value>, key: &str) -> Option<&'a str> {
    payload
        .get(key)
        .and_then(|v| v.as_str())
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
}

fn is_present_value(value: &Value) -> bool {
    !value.is_null() && value.as_str().map(|s| !s.trim().is_empty()).unwrap_or(true)
}

fn resolve_explicit_mode(payload: &serde_json::Map<String, Value>) -> Option<&'static str> {
    non_empty_str(payload, "mode")
        .or_else(|| non_empty_str(payload, "workflow_mode"))
        .map(normalize_workflow_mode)
}

/// Resolve the effective workflow mode from a request payload.
/// Prefers non-empty `mode`, then non-empty `workflow_mode`, otherwise `"quick"`.
pub fn resolve_mode(payload: &serde_json::Map<String, Value>) -> &'static str {
    resolve_explicit_mode(payload).unwrap_or("quick")
}

fn resolve_chapter_length_value(payload: &serde_json::Map<String, Value>) -> Option<&Value> {
    payload
        .get("chapter_length")
        .filter(|v| is_present_value(v))
        .or_else(|| {
            payload
                .get("target_chapter_length")
                .filter(|v| is_present_value(v))
        })
}

/// Validate initial-generation limits for the selected workshop.
pub fn validate_workshop_request(
    payload: &serde_json::Map<String, Value>,
    default_chapters: usize,
) -> AppResult<(&'static str, usize, usize)> {
    let mode = resolve_mode(payload);
    let limits = get_workshop_limits(mode);

    let chapters = match payload.get("chapters") {
        None | Some(Value::Null) => default_chapters,
        Some(Value::String(s)) if s.trim().is_empty() => default_chapters,
        other => positive_int_from_value(other, "chapters")?,
    };

    let length_val = resolve_chapter_length_value(payload);
    let chapter_length =
        normalize_target_chapter_length_value(length_val, DEFAULT_TARGET_CHAPTER_LENGTH);

    if let Some(max_chapters) = limits.max_chapters {
        if chapters > max_chapters {
            return Err(AppError::Validation(format!(
                "{}单次最多生成 {} 章。",
                limits.label, max_chapters
            )));
        }
    }
    if chapter_length > limits.max_chapter_length {
        return Err(AppError::Validation(format!(
            "{}每章最多 {} 字。",
            limits.label, limits.max_chapter_length
        )));
    }

    Ok((mode, chapters, chapter_length))
}

/// Validate a continuation request against mode-specific limits.
pub fn validate_continuation_request(
    payload: &serde_json::Map<String, Value>,
    used_continuations: usize,
) -> AppResult<(&'static str, usize)> {
    let mode = resolve_mode(payload);
    let limits = get_workshop_limits(mode);

    if let Some(max_runs) = limits.max_continuations {
        if used_continuations >= max_runs {
            return Err(AppError::Validation(format!(
                "{}最多续写 {} 次。",
                limits.label, max_runs
            )));
        }
    }

    let chapters = match payload.get("continue_chapters") {
        None | Some(Value::Null) => 3,
        other => positive_int_from_value(other, "continue_chapters")?,
    };

    if let Some(max_chapters) = limits.max_continue_chapters {
        if chapters > max_chapters {
            return Err(AppError::Validation(format!(
                "{}每次续写最多 {} 章。",
                limits.label, max_chapters
            )));
        }
    }

    Ok((mode, chapters))
}

/// Extract normalized runtime overrides from a JSON request body.
pub fn build_request_overrides(
    payload: &serde_json::Map<String, Value>,
    default_chapters: usize,
) -> AppResult<RequestOverrides> {
    let mut overrides = RequestOverrides::default();

    if let Some(v) = non_empty_str(payload, "provider") {
        overrides.llm_provider = Some(v.to_string());
    }
    if let Some(v) = non_empty_str(payload, "deep_model") {
        overrides.deep_think_llm = Some(v.to_string());
    }
    if let Some(v) = non_empty_str(payload, "quick_model") {
        overrides.quick_think_llm = Some(v.to_string());
    }
    if let Some(mode) = resolve_explicit_mode(payload) {
        overrides.workflow_mode = Some(mode.to_string());
    }
    if let Some(v) = non_empty_str(payload, "output_language") {
        overrides.output_language = Some(v.to_string());
    }
    if let Some(v) = non_empty_str(payload, "deepseek_reasoning_effort") {
        overrides.deepseek_reasoning_effort = Some(v.to_string());
    }
    if let Some(Value::Bool(b)) = payload.get("deepseek_thinking_enabled") {
        overrides.deepseek_thinking_enabled = Some(*b);
    }
    if let Some(v) = non_empty_str(payload, "author_style") {
        overrides.author_style = Some(normalize_author_style(v));
    }
    if let Some(v) = payload.get("style_reference").and_then(|v| v.as_str()) {
        let normalized = normalize_style_reference(v, 1200);
        if !normalized.is_empty() {
            overrides.style_reference = Some(normalized);
        }
    }

    let has_chapters = payload
        .get("chapters")
        .map(is_present_value)
        .unwrap_or(false);
    if has_chapters {
        let (_, chapters, _) = validate_workshop_request(payload, default_chapters)?;
        overrides.target_chapters = Some(chapters);
    }

    if resolve_chapter_length_value(payload).is_some() {
        let (_, _, length) = validate_workshop_request(payload, default_chapters)?;
        overrides.target_chapter_length = Some(length);
    }

    Ok(overrides)
}
