//! JSON story archive persistence, legacy normalization, metadata, and merging.

use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::thread;
use std::time::Duration;

use chrono::{Local, TimeZone};
use regex::Regex;
use serde_json::{json, Map, Value};
use uuid::Uuid;

use crate::config::{
    get_author_style_label, normalize_author_style, normalize_target_chapter_length_value,
    normalize_workflow_mode, RequestOverrides, DEFAULT_TARGET_CHAPTER_LENGTH,
};
use crate::error::{AppError, AppResult};
use crate::formatting::{
    ensure_chapter_summaries, normalize_chapter_text, normalize_style_reference, render_manuscript,
    take_first_chars,
};
use crate::server::task::StoryTaskRegistry;

fn unsafe_title_chars_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"[\\/*?:"<>|]"#).unwrap())
}

const WINDOWS_RESERVED_NAMES: [&str; 22] = [
    "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8",
    "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
];

fn is_windows_reserved_name(name: &str) -> bool {
    let base = name.split('.').next().unwrap_or(name).trim_end();
    WINDOWS_RESERVED_NAMES.contains(&base.to_ascii_uppercase().as_str())
}

pub fn safe_story_id(story_id: &str) -> String {
    story_id.replace(['/', '\\'], "").trim().to_string()
}

pub fn validate_story_id(raw: &str) -> AppResult<String> {
    if raw.is_empty() {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    if raw.trim() != raw {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    if raw.starts_with('.') || raw.ends_with('.') || raw.contains("..") {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    if raw
        .chars()
        .any(|c| matches!(c, '/' | '\\' | ':') || c.is_control())
    {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    if is_windows_reserved_name(raw) {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    Ok(raw.to_string())
}

pub fn validated_story_path(
    results_dir: &Path,
    raw_story_id: &str,
) -> AppResult<(String, PathBuf)> {
    let safe_id = validate_story_id(raw_story_id)?;
    let expected_name = format!("{safe_id}.json");
    let path = results_dir.join(&expected_name);
    if path.parent() != Some(results_dir) || path.file_name() != Some(OsStr::new(&expected_name)) {
        return Err(AppError::Validation("Invalid story ID.".to_string()));
    }
    Ok((safe_id, path))
}

pub fn story_path(results_dir: &Path, story_id: &str) -> PathBuf {
    results_dir.join(format!("{}.json", safe_story_id(story_id)))
}

fn get_string(map: &Map<String, Value>, key: &str) -> String {
    map.get(key)
        .and_then(|v| v.as_str())
        .map(|s| s.to_string())
        .unwrap_or_default()
}

fn get_string_vec(map: &Map<String, Value>, key: &str) -> Vec<String> {
    map.get(key)
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|item| item.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default()
}

pub fn read_story_file(path: &Path) -> AppResult<Map<String, Value>> {
    let raw = fs::read_to_string(path)?;
    let raw = raw.strip_prefix('\u{feff}').unwrap_or(&raw);
    let mut data: Map<String, Value> = serde_json::from_str(raw)?;
    let chapters: Vec<String> = get_string_vec(&data, "chapters")
        .into_iter()
        .map(|c| normalize_chapter_text(&c))
        .collect();
    let raw_summaries = get_string_vec(&data, "chapter_summaries");
    let summaries = ensure_chapter_summaries(&chapters, &raw_summaries);

    let raw_style = {
        let s1 = get_string(&data, "_style_reference");
        if !s1.is_empty() {
            s1
        } else {
            get_string(&data, "style_reference")
        }
    };
    let style_reference = normalize_style_reference(&raw_style, 1200);

    data.insert("chapters".to_string(), json!(chapters));
    data.insert("chapter_summaries".to_string(), json!(summaries));
    data.insert("_style_reference".to_string(), json!(style_reference));
    data.insert("style_reference".to_string(), json!(style_reference));

    if chapters.iter().any(|c| !c.is_empty()) {
        data.insert(
            "final_manuscript".to_string(),
            json!(render_manuscript(&chapters)),
        );
    }
    Ok(data)
}

pub fn write_story_file(
    path: &Path,
    payload: &mut Map<String, Value>,
    registry: &StoryTaskRegistry,
) -> AppResult<()> {
    let prev = payload
        .get("_updated_at")
        .and_then(|v| v.as_str())
        .map(|s| s.to_string());
    let next_ts = registry.next_updated_at(prev.as_deref());
    payload.insert("_updated_at".to_string(), json!(next_ts));

    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let content = serde_json::to_string_pretty(&Value::Object(payload.clone()))?;
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("story.json");
    let tmp_path = path.with_file_name(format!(".{file_name}.{}.tmp", Uuid::new_v4().simple()));

    let write_res = (|| -> std::io::Result<()> {
        let mut file = fs::File::create(&tmp_path)?;
        file.write_all(content.as_bytes())?;
        file.sync_all()?;
        Ok(())
    })();
    if let Err(err) = write_res {
        let _ = fs::remove_file(&tmp_path);
        return Err(AppError::from(err));
    }

    // Never unlink the destination before rename. On Windows, std::fs::rename
    // replaces existing targets atomically; retry briefly for transient AV/indexer locks.
    let mut last_err = None;
    for attempt in 0..5 {
        match fs::rename(&tmp_path, path) {
            Ok(()) => return Ok(()),
            Err(err) => {
                let is_transient = err.kind() == std::io::ErrorKind::PermissionDenied
                    || matches!(err.raw_os_error(), Some(5) | Some(32) | Some(33));
                last_err = Some(err);
                if cfg!(windows) && is_transient && attempt < 4 {
                    thread::sleep(Duration::from_millis(15 * (attempt + 1)));
                    continue;
                }
                break;
            }
        }
    }

    let _ = fs::remove_file(&tmp_path);
    Err(AppError::from(last_err.expect("rename error recorded")))
}

pub fn build_story_response_payload(
    state: &Map<String, Value>,
    manuscript: &str,
    overrides: Option<&RequestOverrides>,
) -> Map<String, Value> {
    let chapters: Vec<String> = get_string_vec(state, "chapters")
        .into_iter()
        .map(|c| normalize_chapter_text(&c))
        .collect();
    let chapter_summaries =
        ensure_chapter_summaries(&chapters, &get_string_vec(state, "chapter_summaries"));

    let mut canonical_manuscript = manuscript.replace("\r\n", "\n").trim().to_string();
    if canonical_manuscript.is_empty() && !chapters.is_empty() {
        canonical_manuscript = render_manuscript(&chapters);
    }

    let style_reference = [
        get_string(state, "style_reference"),
        get_string(state, "_style_reference"),
        overrides
            .and_then(|o| o.style_reference.clone())
            .unwrap_or_default(),
    ]
    .into_iter()
    .find(|s| !s.is_empty())
    .unwrap_or_default();

    let target_len = if let Some(val) = state.get("target_chapter_length").filter(|v| !v.is_null())
    {
        normalize_target_chapter_length_value(Some(val), DEFAULT_TARGET_CHAPTER_LENGTH)
    } else if let Some(len) = overrides.and_then(|o| o.target_chapter_length) {
        normalize_target_chapter_length_value(Some(&json!(len)), DEFAULT_TARGET_CHAPTER_LENGTH)
    } else {
        DEFAULT_TARGET_CHAPTER_LENGTH
    };

    let workflow_mode = overrides
        .and_then(|o| o.workflow_mode.as_deref())
        .or_else(|| {
            state
                .get("workflow_mode")
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
        })
        .or_else(|| {
            state
                .get("_workflow_mode")
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
        })
        .map(normalize_workflow_mode)
        .unwrap_or("quick");

    let author_style = [
        get_string(state, "author_style"),
        get_string(state, "_author_style"),
        overrides
            .and_then(|o| o.author_style.clone())
            .unwrap_or_default(),
    ]
    .into_iter()
    .find(|s| !s.is_empty())
    .map(|s| normalize_author_style(&s))
    .unwrap_or_default();

    let mut out = Map::new();
    out.insert(
        "story_title".to_string(),
        json!(get_string(state, "story_title")),
    );
    out.insert(
        "story_brief".to_string(),
        json!(get_string(state, "story_brief")),
    );
    out.insert(
        "story_bible".to_string(),
        json!(get_string(state, "story_bible")),
    );
    out.insert(
        "character_sheets".to_string(),
        json!(get_string(state, "character_sheets")),
    );
    out.insert(
        "plot_outline".to_string(),
        json!(get_string(state, "plot_outline")),
    );
    out.insert(
        "current_chapter_draft".to_string(),
        json!(get_string(state, "current_chapter_draft")),
    );
    out.insert("chapters".to_string(), json!(chapters));
    out.insert("chapter_summaries".to_string(), json!(chapter_summaries));
    out.insert(
        "continuity_notes".to_string(),
        json!(get_string(state, "continuity_notes")),
    );
    out.insert(
        "showrunner_status".to_string(),
        json!(get_string(state, "showrunner_status")),
    );
    out.insert("final_manuscript".to_string(), json!(canonical_manuscript));
    out.insert("target_chapter_length".to_string(), json!(target_len));
    out.insert("workflow_mode".to_string(), json!(workflow_mode));
    out.insert("author_style".to_string(), json!(author_style));
    out.insert("style_reference".to_string(), json!(style_reference));
    out
}

pub fn merge_story_payloads(
    existing_story: &Map<String, Value>,
    generated_story: &Map<String, Value>,
) -> Map<String, Value> {
    let existing_chapters: Vec<String> = get_string_vec(existing_story, "chapters")
        .into_iter()
        .map(|c| normalize_chapter_text(&c))
        .collect();
    let new_chapters: Vec<String> = get_string_vec(generated_story, "chapters")
        .into_iter()
        .map(|c| normalize_chapter_text(&c))
        .collect();
    let mut merged_chapters = existing_chapters.clone();
    merged_chapters.extend(new_chapters.clone());

    let existing_summaries = ensure_chapter_summaries(
        &existing_chapters,
        &get_string_vec(existing_story, "chapter_summaries"),
    );
    let new_summaries = ensure_chapter_summaries(
        &new_chapters,
        &get_string_vec(generated_story, "chapter_summaries"),
    );
    let mut merged_summaries = existing_summaries;
    merged_summaries.extend(new_summaries);

    let existing_outline = get_string(existing_story, "plot_outline")
        .trim()
        .to_string();
    let new_outline = get_string(generated_story, "plot_outline")
        .trim()
        .to_string();
    let merged_outline = if !existing_outline.is_empty()
        && !new_outline.is_empty()
        && !existing_outline.contains(&new_outline)
    {
        format!("{existing_outline}\n\n{new_outline}")
    } else if !existing_outline.is_empty() {
        existing_outline
    } else {
        new_outline
    };

    let existing_notes = get_string(existing_story, "continuity_notes")
        .trim()
        .to_string();
    let new_notes = get_string(generated_story, "continuity_notes")
        .trim()
        .to_string();
    let merged_notes = if !existing_notes.is_empty() && !new_notes.is_empty() {
        if existing_notes == new_notes || existing_notes.contains(&new_notes) {
            existing_notes
        } else if new_notes.contains(&existing_notes) {
            new_notes
        } else {
            format!("{existing_notes}\n\n{new_notes}")
        }
    } else if !existing_notes.is_empty() {
        existing_notes
    } else {
        new_notes
    };

    let final_manuscript = render_manuscript(&merged_chapters);
    let merged_style_reference = [
        get_string(existing_story, "_style_reference"),
        get_string(existing_story, "style_reference"),
        get_string(generated_story, "style_reference"),
    ]
    .into_iter()
    .find(|s| !s.is_empty())
    .unwrap_or_default();

    let pick_existing_or_new = |key: &str| {
        let a = get_string(existing_story, key);
        if !a.is_empty() {
            a
        } else {
            get_string(generated_story, key)
        }
    };

    let current_draft = merged_chapters.last().cloned().unwrap_or_else(|| {
        let g = get_string(generated_story, "current_chapter_draft");
        if !g.is_empty() {
            g
        } else {
            get_string(existing_story, "current_chapter_draft")
        }
    });

    let showrunner_status = {
        let g = get_string(generated_story, "showrunner_status");
        if !g.is_empty() {
            g
        } else {
            get_string(existing_story, "showrunner_status")
        }
    };

    let target_len_val = generated_story
        .get("target_chapter_length")
        .filter(|v| !v.is_null())
        .or_else(|| existing_story.get("target_chapter_length"));
    let target_len =
        normalize_target_chapter_length_value(target_len_val, DEFAULT_TARGET_CHAPTER_LENGTH);

    let mut out = Map::new();
    out.insert(
        "story_title".to_string(),
        json!(pick_existing_or_new("story_title")),
    );
    out.insert(
        "story_brief".to_string(),
        json!(pick_existing_or_new("story_brief")),
    );
    out.insert(
        "story_bible".to_string(),
        json!(pick_existing_or_new("story_bible")),
    );
    out.insert(
        "character_sheets".to_string(),
        json!(pick_existing_or_new("character_sheets")),
    );
    out.insert("plot_outline".to_string(), json!(merged_outline));
    out.insert("current_chapter_draft".to_string(), json!(current_draft));
    out.insert("chapters".to_string(), json!(merged_chapters));
    out.insert("chapter_summaries".to_string(), json!(merged_summaries));
    out.insert("continuity_notes".to_string(), json!(merged_notes));
    out.insert("showrunner_status".to_string(), json!(showrunner_status));
    out.insert("final_manuscript".to_string(), json!(final_manuscript));
    out.insert("style_reference".to_string(), json!(merged_style_reference));
    out.insert("target_chapter_length".to_string(), json!(target_len));
    out
}

pub fn apply_story_metadata(
    existing_story: &Map<String, Value>,
    story_data: &Map<String, Value>,
    payload: Option<&Map<String, Value>>,
    timestamp_secs: Option<i64>,
    default_workflow_mode: &str,
) -> Map<String, Value> {
    let ts = timestamp_secs.unwrap_or_else(|| Local::now().timestamp());
    let formatted_ts = Local
        .timestamp_opt(ts, 0)
        .single()
        .unwrap_or_else(Local::now)
        .format("%Y-%m-%d %H:%M:%S")
        .to_string();

    let mut result = story_data.clone();

    let prompt_val = payload
        .and_then(|p| p.get("prompt").and_then(|v| v.as_str()))
        .map(|s| s.to_string())
        .unwrap_or_else(|| get_string(existing_story, "_prompt"));
    result.insert("_prompt".to_string(), json!(prompt_val));

    let genre_val = payload
        .and_then(|p| p.get("genre").and_then(|v| v.as_str()))
        .map(|s| s.to_string())
        .unwrap_or_else(|| get_string(existing_story, "_genre"));
    result.insert("_genre".to_string(), json!(genre_val));

    let raw_style = payload
        .and_then(|p| p.get("author_style").and_then(|v| v.as_str()))
        .map(|s| s.to_string())
        .unwrap_or_else(|| get_string(existing_story, "_author_style"));
    result.insert(
        "_author_style".to_string(),
        json!(normalize_author_style(&raw_style)),
    );

    let existing_style_ref = [
        get_string(existing_story, "_style_reference"),
        get_string(existing_story, "style_reference"),
        get_string(story_data, "style_reference"),
    ]
    .into_iter()
    .find(|s| !s.is_empty())
    .unwrap_or_default();

    let style_ref = payload
        .and_then(|p| p.get("style_reference").and_then(|v| v.as_str()))
        .filter(|s| !s.is_empty())
        .map(|s| s.to_string())
        .unwrap_or(existing_style_ref);
    result.insert("_style_reference".to_string(), json!(style_ref));
    result.insert("style_reference".to_string(), json!(style_ref));

    let cont_count = existing_story
        .get("_continuation_count")
        .and_then(|v| v.as_u64())
        .unwrap_or(0);
    result.insert("_continuation_count".to_string(), json!(cont_count));

    let raw_mode = payload
        .and_then(|p| p.get("mode").and_then(|v| v.as_str()))
        .filter(|s| !s.is_empty())
        .map(|s| s.to_string())
        .or_else(|| {
            let m = get_string(existing_story, "_workflow_mode");
            if m.is_empty() {
                None
            } else {
                Some(m)
            }
        })
        .unwrap_or_else(|| default_workflow_mode.to_string());
    result.insert(
        "_workflow_mode".to_string(),
        json!(normalize_workflow_mode(&raw_mode)),
    );

    let is_nonempty_val =
        |v: &Value| !v.is_null() && v.as_str().map(|s| !s.trim().is_empty()).unwrap_or(true);
    let len_source = if let Some(p) = payload {
        p.get("chapter_length")
            .filter(|v| is_nonempty_val(v))
            .or_else(|| {
                p.get("target_chapter_length")
                    .filter(|v| is_nonempty_val(v))
            })
            .or_else(|| {
                existing_story
                    .get("_target_chapter_length")
                    .filter(|v| !v.is_null())
            })
            .or_else(|| {
                existing_story
                    .get("target_chapter_length")
                    .filter(|v| !v.is_null())
            })
    } else {
        story_data
            .get("target_chapter_length")
            .filter(|v| is_nonempty_val(v))
            .or_else(|| {
                existing_story
                    .get("_target_chapter_length")
                    .filter(|v| !v.is_null())
            })
            .or_else(|| {
                existing_story
                    .get("target_chapter_length")
                    .filter(|v| !v.is_null())
            })
    };
    let normalized_len =
        normalize_target_chapter_length_value(len_source, DEFAULT_TARGET_CHAPTER_LENGTH);
    result.insert("target_chapter_length".to_string(), json!(normalized_len));
    result.insert("_target_chapter_length".to_string(), json!(normalized_len));

    let created_at = {
        let c = get_string(existing_story, "_created_at");
        if c.is_empty() {
            formatted_ts.clone()
        } else {
            c
        }
    };
    let updated_at = {
        let u = get_string(existing_story, "_updated_at");
        if u.is_empty() {
            formatted_ts
        } else {
            u
        }
    };
    result.insert("_created_at".to_string(), json!(created_at));
    result.insert("_updated_at".to_string(), json!(updated_at));
    result
}

fn sanitize_story_title(title: &str) -> String {
    let stripped = unsafe_title_chars_re().replace_all(title, "");
    let mut cleaned: String = stripped.chars().filter(|c| !c.is_control()).collect();
    while cleaned.contains("..") {
        cleaned = cleaned.replace("..", ".");
    }
    cleaned = cleaned
        .trim_matches(|c: char| c.is_whitespace() || c == '.')
        .to_string();
    cleaned = take_first_chars(&cleaned, 40)
        .trim_matches(|c: char| c.is_whitespace() || c == '.')
        .to_string();
    if !cleaned.is_empty() && is_windows_reserved_name(&cleaned) {
        cleaned = format!("story_{cleaned}");
    }
    cleaned
}

fn reserve_unique_story_file(results_dir: &Path, base_id: &str) -> AppResult<(String, PathBuf)> {
    for attempt in 0..=100u32 {
        let candidate = if attempt == 0 {
            base_id.to_string()
        } else {
            format!("{base_id}_{attempt}")
        };
        let (safe_id, path) = validated_story_path(results_dir, &candidate)?;
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(file) => {
                drop(file);
                return Ok((safe_id, path));
            }
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(AppError::from(err)),
        }
    }

    loop {
        let suffix = &Uuid::new_v4().simple().to_string()[..8];
        let candidate = format!("{base_id}_{suffix}");
        let (safe_id, path) = validated_story_path(results_dir, &candidate)?;
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(file) => {
                drop(file);
                return Ok((safe_id, path));
            }
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(AppError::from(err)),
        }
    }
}

pub fn save_new_story(
    results_dir: &Path,
    payload: &Map<String, Value>,
    story_data: &Map<String, Value>,
    registry: &StoryTaskRegistry,
    default_workflow_mode: &str,
) -> AppResult<String> {
    fs::create_dir_all(results_dir)?;
    let title = story_data
        .get("story_title")
        .and_then(|v| v.as_str())
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
        .unwrap_or("未命名");
    let safe_title = sanitize_story_title(title);
    let ts = Local::now().timestamp();
    let base_id = if safe_title.is_empty() {
        ts.to_string()
    } else {
        format!("{ts}_{safe_title}")
    };

    let (story_id, path) = reserve_unique_story_file(results_dir, &base_id)?;
    let empty = Map::new();
    let mut with_meta = apply_story_metadata(
        &empty,
        story_data,
        Some(payload),
        Some(ts),
        default_workflow_mode,
    );
    if let Err(err) = write_story_file(&path, &mut with_meta, registry) {
        let _ = fs::remove_file(&path);
        return Err(err);
    }
    Ok(story_id)
}

pub fn list_stories(results_dir: &Path, default_workflow_mode: &str) -> Vec<Value> {
    let mut files: Vec<PathBuf> = match fs::read_dir(results_dir) {
        Ok(entries) => entries
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("json"))
            .collect(),
        Err(_) => return Vec::new(),
    };

    files.sort_by(|a, b| b.file_name().cmp(&a.file_name()));

    let mut stories = Vec::new();
    for file in files {
        let Ok(raw) = fs::read_to_string(&file) else {
            continue;
        };
        let raw = raw.strip_prefix('\u{feff}').unwrap_or(&raw);
        let Ok(data) = serde_json::from_str::<Map<String, Value>>(raw) else {
            continue;
        };
        let id = file
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or_default()
            .to_string();
        let chapters_len = data
            .get("chapters")
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter(|item| item.is_string()).count())
            .unwrap_or(0);
        let mode = {
            let m = get_string(&data, "_workflow_mode");
            if m.is_empty() {
                default_workflow_mode.to_string()
            } else {
                m
            }
        };
        stories.push(json!({
            "id": id,
            "title": get_string(&data, "story_title"),
            "prompt": get_string(&data, "_prompt"),
            "genre": get_string(&data, "_genre"),
            "mode": mode,
            "author_style": get_author_style_label(&get_string(&data, "_author_style")),
            "chapters": chapters_len,
            "created_at": get_string(&data, "_created_at"),
            "updated_at": get_string(&data, "_updated_at"),
        }));
    }
    stories
}
