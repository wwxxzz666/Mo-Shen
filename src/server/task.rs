//! Background generation tasks with pause/resume, outline approval, per-story write leases,
//! and monotonic microsecond timestamps.

use std::collections::{HashMap, HashSet};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{SystemTime, UNIX_EPOCH};

use chrono::{Local, TimeZone};
use serde_json::{json, Map, Value};
use tokio::sync::Notify;
use uuid::Uuid;

use crate::config::{
    normalize_target_chapter_length_value, normalize_workflow_mode, RequestOverrides,
    DEFAULT_TARGET_CHAPTERS, DEFAULT_TARGET_CHAPTER_LENGTH,
};
use crate::orchestration::workflow::WorkflowEvent;

const TERMINAL_TASK_TTL_SECS: f64 = 2.0 * 60.0 * 60.0;
const MAX_TERMINAL_TASKS: usize = 200;

fn now_unix_secs_f64() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

#[derive(Debug)]
struct TaskInner {
    status: String,
    events: Vec<Value>,
    last_state: Map<String, Value>,
    story_id: Option<String>,
    error: String,
    pause_requested: bool,
    awaiting_outline: bool,
    outline_approved: bool,
    saving: bool,
    created_at: f64,
    updated_at: f64,
}

pub struct StoryTask {
    pub task_id: String,
    pub payload: Map<String, Value>,
    pub overrides: Option<RequestOverrides>,
    inner: Mutex<TaskInner>,
    notify: Notify,
}

impl StoryTask {
    pub fn new(
        task_id: String,
        payload: Map<String, Value>,
        overrides: Option<RequestOverrides>,
    ) -> Self {
        let now = now_unix_secs_f64();
        Self {
            task_id,
            payload,
            overrides,
            inner: Mutex::new(TaskInner {
                status: "queued".to_string(),
                events: Vec::new(),
                last_state: Map::new(),
                story_id: None,
                error: String::new(),
                pause_requested: false,
                awaiting_outline: false,
                outline_approved: false,
                saving: false,
                created_at: now,
                updated_at: now,
            }),
            notify: Notify::new(),
        }
    }

    fn lock_inner(&self) -> MutexGuard<'_, TaskInner> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn terminal_updated_at(&self) -> Option<f64> {
        let inner = self.lock_inner();
        if matches!(inner.status.as_str(), "completed" | "failed") {
            Some(inner.updated_at)
        } else {
            None
        }
    }

    pub fn set_running(&self) {
        let mut inner = self.lock_inner();
        if inner.status != "completed" && inner.status != "failed" {
            inner.status = "running".to_string();
            inner.updated_at = now_unix_secs_f64();
        }
    }

    pub fn set_saving(&self, saving: bool) {
        let mut inner = self.lock_inner();
        inner.saving = saving;
        inner.updated_at = now_unix_secs_f64();
    }

    pub fn clone_last_state(&self) -> Map<String, Value> {
        let inner = self.lock_inner();
        inner.last_state.clone()
    }

    pub fn append_event(&self, event: &WorkflowEvent, mark_awaiting_outline: bool) {
        let val = serde_json::to_value(event).unwrap_or_else(|_| json!({}));
        let mut inner = self.lock_inner();
        inner.events.push(val);

        if event.event == "node_complete" {
            if let Some(obj) = event.data.as_ref().and_then(|v| v.as_object()) {
                for (k, v) in obj {
                    inner.last_state.insert(k.clone(), v.clone());
                }
            }
        } else if event.event == "story_complete" {
            if let Some(obj) = event.data.as_ref().and_then(|v| v.as_object()) {
                for (k, v) in obj {
                    let is_empty = match v {
                        Value::Null => true,
                        Value::String(s) => s.is_empty(),
                        Value::Array(a) => a.is_empty(),
                        _ => false,
                    };
                    if !is_empty || !inner.last_state.contains_key(k) {
                        inner.last_state.insert(k.clone(), v.clone());
                    }
                }
            }
        }

        if mark_awaiting_outline {
            inner.awaiting_outline = true;
            inner.status = "awaiting_outline".to_string();
        }
        inner.updated_at = now_unix_secs_f64();
    }

    pub fn mark_completed(&self, story_id: String, workflow_mode: &str, chapters_count: usize) {
        let mut inner = self.lock_inner();
        inner.story_id = Some(story_id.clone());
        inner.saving = false;
        inner.awaiting_outline = false;
        inner.pause_requested = false;
        let saved_ev = WorkflowEvent::story_saved(&story_id, workflow_mode, chapters_count, None);
        if let Ok(v) = serde_json::to_value(saved_ev) {
            inner.events.push(v);
        }
        inner.status = "completed".to_string();
        inner.updated_at = now_unix_secs_f64();
        self.notify.notify_waiters();
    }

    pub fn mark_failed(&self, err_msg: String, err_type: &str) {
        let mut inner = self.lock_inner();
        inner.saving = false;
        inner.awaiting_outline = false;
        inner.pause_requested = false;
        inner.error = err_msg.clone();
        inner.status = "failed".to_string();
        inner.updated_at = now_unix_secs_f64();
        inner.events.push(json!({
            "event": "error",
            "error": err_msg,
            "type": err_type,
        }));
        self.notify.notify_waiters();
    }

    /// Suspend asynchronously while the task is paused or awaiting outline approval.
    pub async fn wait_if_paused(&self) {
        loop {
            let notified = self.notify.notified();
            tokio::pin!(notified);
            // Register with Notify BEFORE taking the mutex so notify_waiters()
            // called immediately after we unlock can never be lost.
            let _ = notified.as_mut().enable();
            {
                let mut inner = self.lock_inner();
                let terminal = inner.status == "completed" || inner.status == "failed";
                if terminal || (!inner.awaiting_outline && !inner.pause_requested) {
                    if !terminal && inner.status != "running" {
                        inner.status = "running".to_string();
                        inner.updated_at = now_unix_secs_f64();
                    }
                    return;
                }
                if inner.awaiting_outline {
                    if inner.status != "awaiting_outline" {
                        inner.status = "awaiting_outline".to_string();
                        inner.updated_at = now_unix_secs_f64();
                    }
                } else if inner.pause_requested && inner.status != "paused" {
                    inner.status = "paused".to_string();
                    inner.updated_at = now_unix_secs_f64();
                }
            }
            notified.await;
        }
    }

    pub fn pause(&self) {
        let mut inner = self.lock_inner();
        if matches!(
            inner.status.as_str(),
            "queued" | "running" | "awaiting_outline"
        ) {
            inner.pause_requested = true;
            inner.updated_at = now_unix_secs_f64();
        }
    }

    pub fn resume(&self) {
        let mut inner = self.lock_inner();
        if matches!(inner.status.as_str(), "completed" | "failed") {
            return;
        }
        inner.pause_requested = false;
        if inner.status == "paused" {
            inner.status = "running".to_string();
        } else if inner.status == "awaiting_outline" {
            inner.awaiting_outline = false;
            inner.outline_approved = true;
            inner.status = "running".to_string();
        }
        inner.updated_at = now_unix_secs_f64();
        self.notify.notify_waiters();
    }

    pub fn approve_outline(&self) {
        let mut inner = self.lock_inner();
        if matches!(inner.status.as_str(), "completed" | "failed") {
            return;
        }
        inner.awaiting_outline = false;
        inner.outline_approved = true;
        if inner.pause_requested {
            inner.status = "paused".to_string();
        } else {
            inner.status = "running".to_string();
            self.notify.notify_waiters();
        }
        inner.updated_at = now_unix_secs_f64();
    }

    pub fn snapshot(&self, after: usize) -> Value {
        let inner = self.lock_inner();
        let safe_after = after.min(inner.events.len());

        let mut completed_nodes: Vec<String> = Vec::new();
        let mut seen_nodes: HashSet<String> = HashSet::new();
        for ev in &inner.events {
            if ev.get("event").and_then(|v| v.as_str()) == Some("node_complete") {
                if let Some(node_name) = ev
                    .pointer("/data/node")
                    .and_then(|v| v.as_str())
                    .map(|s| s.trim())
                    .filter(|s| !s.is_empty())
                {
                    if seen_nodes.insert(node_name.to_string()) {
                        completed_nodes.push(node_name.to_string());
                    }
                }
            }
        }

        let target_chapters = inner
            .last_state
            .get("target_chapters")
            .and_then(|v| v.as_u64())
            .or_else(|| self.payload.get("chapters").and_then(|v| v.as_u64()))
            .map(|n| (n as usize).max(1))
            .unwrap_or(DEFAULT_TARGET_CHAPTERS);

        let chapters: Vec<Value> = inner
            .last_state
            .get("chapters")
            .and_then(|v| v.as_array())
            .cloned()
            .unwrap_or_default();
        let completed_chapters = chapters.len();

        let last_node = inner
            .last_state
            .get("node")
            .and_then(|v| v.as_str())
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
            .or_else(|| completed_nodes.last().cloned())
            .unwrap_or_default();

        let current_draft = inner
            .last_state
            .get("current_chapter_draft")
            .and_then(|v| v.as_str())
            .map(|s| s.trim())
            .unwrap_or("");

        let confirm_outline = self
            .payload
            .get("confirm_outline")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);

        let writing_started = completed_chapters > 0
            || !current_draft.is_empty()
            || completed_nodes.iter().any(|n| {
                matches!(
                    n.as_str(),
                    "Chapter Writer" | "Continuity Reviewer" | "Showrunner"
                )
            })
            || (!inner.awaiting_outline
                && completed_nodes.iter().any(|n| n == "Outline Agent")
                && inner.status == "running"
                && (inner.outline_approved || !confirm_outline));

        let (mut phase, mut stage, mut progress, current_chapter) = if inner.status == "completed" {
            (
                "completed",
                format!("已完成 {completed_chapters}/{target_chapters} 章"),
                100usize,
                target_chapters,
            )
        } else if inner.awaiting_outline || inner.status == "awaiting_outline" {
            let s = if inner.pause_requested {
                "待确认大纲（确认后将保持暂停）"
            } else {
                "待确认大纲"
            };
            ("awaiting_outline", s.to_string(), 25usize, 0usize)
        } else if inner.saving || completed_chapters >= target_chapters {
            (
                "saving",
                format!("已完成 {completed_chapters}/{target_chapters} 章 · 正在保存存档"),
                95usize,
                target_chapters,
            )
        } else if writing_started {
            let cur = (completed_chapters + 1).min(target_chapters);
            let sub = if last_node == "Chapter Writer" && completed_chapters < cur {
                0.55
            } else if last_node == "Continuity Reviewer" && completed_chapters < cur {
                0.8
            } else {
                0.15
            };
            let raw_prog = (25.0
                + ((completed_chapters as f64 + sub) / target_chapters as f64) * 65.0)
                .round() as usize;
            let prog = raw_prog.clamp(28, 92);
            let st = if completed_chapters > 0 {
                format!(
                    "已完成 {completed_chapters}/{target_chapters} 章 · 正在写第 {cur}/{target_chapters} 章"
                )
            } else {
                format!("正在写第 {cur}/{target_chapters} 章")
            };
            ("writing", st, prog, cur)
        } else if inner.status == "queued" && completed_nodes.is_empty() {
            ("queued", "任务排队中".to_string(), 5usize, 0usize)
        } else {
            let max_score = completed_nodes
                .iter()
                .filter_map(|n| match n.as_str() {
                    "Planner" => Some(15usize),
                    "Worldbuilder" => Some(18),
                    "Character Designer" => Some(21),
                    "Outline Agent" => Some(25),
                    _ => None,
                })
                .max()
                .unwrap_or(10);
            (
                "planning",
                "策划中".to_string(),
                max_score.clamp(10, 25),
                0usize,
            )
        };

        if inner.status == "failed" {
            phase = "failed";
            stage = "创作失败".to_string();
            progress = progress.min(95);
        } else if inner.status == "paused" {
            if phase == "saving" {
                phase = "paused";
            }
            stage = "已暂停".to_string();
        } else if inner.pause_requested && matches!(inner.status.as_str(), "queued" | "running") {
            stage = "等待当前步骤结束".to_string();
        }

        let str_field = |k: &str| {
            inner
                .last_state
                .get(k)
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string()
        };

        let target_len_val = inner
            .last_state
            .get("target_chapter_length")
            .filter(|v| !v.is_null())
            .or_else(|| self.payload.get("chapter_length").filter(|v| !v.is_null()))
            .or_else(|| self.payload.get("target_chapter_length"));
        let target_chapter_length =
            normalize_target_chapter_length_value(target_len_val, DEFAULT_TARGET_CHAPTER_LENGTH);

        let workflow_mode = self
            .payload
            .get("mode")
            .and_then(|v| v.as_str())
            .map(normalize_workflow_mode)
            .unwrap_or("quick");

        let state_snapshot = json!({
            "plot_outline": str_field("plot_outline"),
            "story_title": str_field("story_title"),
            "story_brief": str_field("story_brief"),
            "story_bible": str_field("story_bible"),
            "character_sheets": str_field("character_sheets"),
            "current_chapter_index": inner.last_state.get("current_chapter_index").and_then(|v| v.as_u64()).unwrap_or(0),
            "current_chapter_draft": str_field("current_chapter_draft"),
            "chapters": chapters,
            "chapter_summaries": inner.last_state.get("chapter_summaries").and_then(|v| v.as_array()).cloned().unwrap_or_default(),
            "continuity_notes": str_field("continuity_notes"),
            "final_manuscript": str_field("final_manuscript"),
            "target_chapters": target_chapters,
            "target_chapter_length": target_chapter_length,
            "node": last_node,
            "completed_nodes": completed_nodes,
        });

        json!({
            "task_id": self.task_id,
            "status": inner.status,
            "phase": phase,
            "stage": stage,
            "progress": progress,
            "pause_requested": inner.pause_requested,
            "awaiting_outline": inner.awaiting_outline,
            "completed_chapters": completed_chapters,
            "current_chapter": current_chapter,
            "target_chapters": target_chapters,
            "story_id": inner.story_id,
            "error": inner.error,
            "workflow_mode": workflow_mode,
            "next_cursor": inner.events.len(),
            "events": &inner.events[safe_after..],
            "created_at": inner.created_at,
            "updated_at": inner.updated_at,
            "state": state_snapshot,
        })
    }
}

struct RegistryInner {
    tasks: HashMap<String, Arc<StoryTask>>,
    active_story_writes: HashMap<String, String>,
    last_updated_at_us: i64,
}

/// Thread-safe registry shared by all request handlers in one server instance.
pub struct StoryTaskRegistry {
    inner: Mutex<RegistryInner>,
}

impl Default for StoryTaskRegistry {
    fn default() -> Self {
        Self::new()
    }
}

impl StoryTaskRegistry {
    pub fn new() -> Self {
        Self {
            inner: Mutex::new(RegistryInner {
                tasks: HashMap::new(),
                active_story_writes: HashMap::new(),
                last_updated_at_us: 0,
            }),
        }
    }

    fn lock_inner(&self) -> MutexGuard<'_, RegistryInner> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn prune_terminal_tasks(inner: &mut RegistryInner, now: f64) {
        let mut terminal: Vec<(String, f64)> = inner
            .tasks
            .iter()
            .filter_map(|(id, task)| task.terminal_updated_at().map(|ts| (id.clone(), ts)))
            .collect();

        let mut remaining: Vec<(String, f64)> = Vec::with_capacity(terminal.len());
        for (id, updated_at) in terminal.drain(..) {
            if now - updated_at > TERMINAL_TASK_TTL_SECS {
                inner.tasks.remove(&id);
            } else {
                remaining.push((id, updated_at));
            }
        }

        if remaining.len() > MAX_TERMINAL_TASKS {
            remaining.sort_by(|a, b| a.1.total_cmp(&b.1));
            let overflow = remaining.len() - MAX_TERMINAL_TASKS;
            for (id, _) in remaining.into_iter().take(overflow) {
                inner.tasks.remove(&id);
            }
        }
    }

    pub fn create(
        &self,
        payload: Map<String, Value>,
        overrides: Option<RequestOverrides>,
    ) -> Arc<StoryTask> {
        let task_id = Uuid::new_v4().simple().to_string();
        let task = Arc::new(StoryTask::new(task_id.clone(), payload, overrides));
        let mut inner = self.lock_inner();
        Self::prune_terminal_tasks(&mut inner, now_unix_secs_f64());
        inner.tasks.insert(task_id, Arc::clone(&task));
        task
    }

    pub fn get(&self, task_id: &str) -> Option<Arc<StoryTask>> {
        let inner = self.lock_inner();
        inner.tasks.get(task_id).cloned()
    }

    pub fn try_acquire_story_write(&self, story_id: &str, op: &str) -> Option<String> {
        let mut inner = self.lock_inner();
        if let Some(existing) = inner.active_story_writes.get(story_id) {
            return Some(existing.clone());
        }
        inner
            .active_story_writes
            .insert(story_id.to_string(), op.to_string());
        None
    }

    pub fn release_story_write(&self, story_id: &str) {
        let mut inner = self.lock_inner();
        inner.active_story_writes.remove(story_id);
    }

    pub fn is_continuing(&self, story_id: &str) -> bool {
        let inner = self.lock_inner();
        inner
            .active_story_writes
            .get(story_id)
            .map(|v| v == "continue")
            .unwrap_or(false)
    }

    /// Generate a strictly monotonic microsecond local timestamp (`YYYY-MM-DD HH:MM:SS.ffffff`).
    pub fn next_updated_at(&self, previous: Option<&str>) -> String {
        let mut inner = self.lock_inner();
        let now_us = Local::now().timestamp_micros();
        let mut candidate_us = if now_us <= inner.last_updated_at_us {
            inner.last_updated_at_us + 1
        } else {
            now_us
        };

        loop {
            inner.last_updated_at_us = candidate_us;
            let dt = Local
                .timestamp_micros(candidate_us)
                .single()
                .unwrap_or_else(Local::now);
            let candidate = dt.format("%Y-%m-%d %H:%M:%S%.6f").to_string();
            if previous.map(|p| p != candidate).unwrap_or(true) {
                return candidate;
            }
            candidate_us += 1;
        }
    }
}

/// RAII guard that releases a per-story write lease automatically on drop.
pub struct StoryWriteLease {
    registry: Arc<StoryTaskRegistry>,
    story_id: String,
}

impl StoryWriteLease {
    pub fn try_acquire(
        registry: Arc<StoryTaskRegistry>,
        story_id: &str,
        op: &str,
    ) -> Result<Self, String> {
        if let Some(existing) = registry.try_acquire_story_write(story_id, op) {
            return Err(existing);
        }
        Ok(Self {
            registry,
            story_id: story_id.to_string(),
        })
    }
}

impl Drop for StoryWriteLease {
    fn drop(&mut self) {
        self.registry.release_story_write(&self.story_id);
    }
}
