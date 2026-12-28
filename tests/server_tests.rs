use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;

use async_trait::async_trait;
use axum::Json;
use reqwest::StatusCode;
use serde_json::{json, Value};
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::Notify;

use storyagents::config::{
    validate_continuation_request, validate_workshop_request, RequestOverrides, StoryConfig,
};
use storyagents::error::AppResult;
use storyagents::llm::{ChatModel, DynChatModel};
use storyagents::orchestration::state::StoryState;
use storyagents::orchestration::workflow::{EventSink, StoryRunner, WorkflowEvent};
use storyagents::server::task::{StoryTask, StoryTaskRegistry, StoryWriteLease};
use storyagents::server::{create_router, AppState, DefaultRuntimeFactory, RuntimeFactory};
use storyagents::storage::{
    list_stories, read_story_file, save_new_story, validate_story_id, write_story_file,
};

struct FakeModel;

#[async_trait]
impl ChatModel for FakeModel {
    async fn generate(&self, _system: &str, user: &str) -> AppResult<String> {
        if user.contains("200 Chinese characters") {
            return Ok("潮声撞在防波堤上，旧钟楼的灯恰好熄灭。我握紧口袋里的车票，听见背后传来缓慢的脚步声。".to_string());
        }
        Ok("润色后的段落内容。".to_string())
    }

    async fn generate_structured_json(
        &self,
        _system: &str,
        _user: &str,
        schema_name: &str,
        _schema: &Value,
    ) -> AppResult<Value> {
        if schema_name == "EditResult" {
            return Ok(json!({
                "edited_text": "改写完成后的正文。",
                "changes_summary": "提升了节奏和画面感。"
            }));
        }
        Ok(json!({}))
    }
}

struct FakeRunner {
    workflow_mode: String,
    style_reference: String,
    empty_stream: bool,
    step_delay: Duration,
    hold_gate: Option<Arc<Notify>>,
    pause_on_outline: Option<Arc<Notify>>,
}

#[async_trait]
impl StoryRunner for FakeRunner {
    async fn generate_story(
        &self,
        _user_request: &str,
        target_chapters: Option<usize>,
    ) -> AppResult<(StoryState, String)> {
        let count = target_chapters.unwrap_or(1);
        let chapters: Vec<String> = (1..=count)
            .map(|i| format!("第 {i} 章正文内容，包含关键伏笔。"))
            .collect();
        let manuscript = storyagents::formatting::render_manuscript(&chapters);
        let state = StoryState {
            story_title: "测试故事".to_string(),
            story_brief: "测试简介".to_string(),
            story_bible: "测试世界观".to_string(),
            character_sheets: "测试人物".to_string(),
            plot_outline: "### Chapter 1: 启程".to_string(),
            chapters,
            chapter_summaries: (1..=count).map(|i| format!("第 {i} 章摘要")).collect(),
            continuity_notes: "连续性备注".to_string(),
            showrunner_status: "Complete".to_string(),
            final_manuscript: manuscript.clone(),
            target_chapters: count,
            target_chapter_length: 1500,
            style_reference: self.style_reference.clone(),
            ..Default::default()
        };
        Ok((state, manuscript))
    }

    async fn generate_story_stream(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
        sink: &dyn EventSink,
    ) -> AppResult<StoryState> {
        if let Some(ref gate) = self.hold_gate {
            gate.notified().await;
        }
        if self.empty_stream {
            return Ok(StoryState::default());
        }

        let count = target_chapters.unwrap_or(1);
        let mut state = StoryState {
            story_title: "雾港测试".to_string(),
            story_brief: "简介".to_string(),
            story_bible: "世界观".to_string(),
            character_sheets: "角色".to_string(),
            plot_outline: "### Chapter 1: 雾夜开端".to_string(),
            target_chapters: count,
            target_chapter_length: 1500,
            style_reference: self.style_reference.clone(),
            ..Default::default()
        };

        for node in ["Planner", "Outline Agent"] {
            if !self.step_delay.is_zero() {
                tokio::time::sleep(self.step_delay).await;
            }
            if node == "Outline Agent" {
                if let Some(ref notify) = self.pause_on_outline {
                    notify.notify_waiters();
                    tokio::time::sleep(Duration::from_millis(60)).await;
                }
            }
            if !sink
                .on_event(WorkflowEvent::node_complete(
                    node,
                    &state,
                    count,
                    &self.workflow_mode,
                ))
                .await
            {
                return Ok(state);
            }
        }

        for idx in 1..=count {
            if !self.step_delay.is_zero() {
                tokio::time::sleep(self.step_delay).await;
            }
            state.current_chapter_index = idx;
            let body = if user_request.contains("继续创作") {
                format!("续写第 {idx} 章正文，承接前文线索。")
            } else {
                format!("第 {idx} 章正文，留下铜钥匙悬念。")
            };
            state.current_chapter_draft = body.clone();
            if !sink
                .on_event(WorkflowEvent::node_complete(
                    "Chapter Writer",
                    &state,
                    count,
                    &self.workflow_mode,
                ))
                .await
            {
                return Ok(state);
            }

            state.chapters.push(body);
            state.chapter_summaries.push(format!("第 {idx} 章摘要"));
            state.final_manuscript = storyagents::formatting::render_manuscript(&state.chapters);
            state.showrunner_status = if idx == count {
                "Complete".to_string()
            } else {
                "Continue".to_string()
            };
            if !sink
                .on_event(WorkflowEvent::node_complete(
                    "Showrunner",
                    &state,
                    count,
                    &self.workflow_mode,
                ))
                .await
            {
                return Ok(state);
            }
        }

        let _ = sink
            .on_event(WorkflowEvent::story_complete(&state, count))
            .await;
        Ok(state)
    }
}

struct FakeFactory {
    empty_stream: bool,
    step_delay: Duration,
    hold_gate: Option<Arc<Notify>>,
    pause_on_outline: Option<Arc<Notify>>,
}

impl FakeFactory {
    fn normal() -> Self {
        Self {
            empty_stream: false,
            step_delay: Duration::from_millis(10),
            hold_gate: None,
            pause_on_outline: None,
        }
    }
}

impl RuntimeFactory for FakeFactory {
    fn create_runner(
        &self,
        base_config: &StoryConfig,
        overrides: &RequestOverrides,
    ) -> AppResult<Arc<dyn StoryRunner>> {
        let mut cfg = base_config.clone();
        cfg.apply_overrides(overrides);
        Ok(Arc::new(FakeRunner {
            workflow_mode: cfg.workflow_mode,
            style_reference: cfg.style_reference,
            empty_stream: self.empty_stream,
            step_delay: self.step_delay,
            hold_gate: self.hold_gate.clone(),
            pause_on_outline: self.pause_on_outline.clone(),
        }))
    }

    fn create_quick_model(
        &self,
        _base_config: &StoryConfig,
        _overrides: &RequestOverrides,
    ) -> AppResult<DynChatModel> {
        Ok(Arc::new(FakeModel))
    }
}

async fn spawn_test_server(factory: FakeFactory) -> (String, TempDir, Arc<StoryTaskRegistry>) {
    let tmp = TempDir::new().unwrap();
    let mut cfg = StoryConfig::from_env();
    cfg.results_dir = tmp.path().to_path_buf();
    cfg.workflow_mode = "quick".to_string();
    cfg.normalize();

    let registry = Arc::new(StoryTaskRegistry::new());
    let state = Arc::new(AppState {
        base_config: cfg,
        results_dir: tmp.path().to_path_buf(),
        h5_dir: Some(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("h5")),
        task_registry: Arc::clone(&registry),
        factory: Arc::new(factory),
    });

    let app = create_router(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });

    (format!("http://{addr}"), tmp, registry)
}

#[test]
fn test_workshop_and_continuation_limits() {
    let quick_req = json!({"mode": "quick", "chapters": 10, "chapter_length": 2000})
        .as_object()
        .unwrap()
        .clone();
    assert!(validate_workshop_request(&quick_req, 3).is_ok());

    let over_quick = json!({"mode": "quick", "continue_chapters": 4})
        .as_object()
        .unwrap()
        .clone();
    assert!(validate_continuation_request(&over_quick, 0).is_err());

    let maxed_quick = json!({"mode": "quick", "continue_chapters": 2})
        .as_object()
        .unwrap()
        .clone();
    assert!(validate_continuation_request(&maxed_quick, 2).is_err());

    let deep_req = json!({"mode": "deep", "continue_chapters": 12})
        .as_object()
        .unwrap()
        .clone();
    assert!(validate_continuation_request(&deep_req, 20).is_ok());
}

#[tokio::test]
async fn test_health_h5_draft_crud_preview_edit() {
    let (base, _tmp, _reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    // Health
    let health: Value = client
        .get(format!("{base}/health"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(health["status"], "ok");

    // H5 index & pause button (#stop-button) inside #studio-run-view
    let html = client
        .get(format!("{base}/h5/"))
        .send()
        .await
        .unwrap()
        .text()
        .await
        .unwrap();
    let run_view_idx = html.find("id=\"studio-run-view\"").unwrap();
    let stop_btn_idx = html.find("id=\"stop-button\"").unwrap();
    assert!(stop_btn_idx > run_view_idx);

    // Draft
    let draft_resp: Value = client
        .post(format!("{base}/api/storyagents/draft"))
        .json(&json!({
            "prompt": "雾夜灯塔失踪案",
            "chapters": 2,
            "mode": "standard",
            "author_style": "yu_hua",
            "style_reference": "潮水拍岸，灯火熄灭。"
        }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let story_id = draft_resp["story_id"].as_str().unwrap().to_string();
    assert_eq!(draft_resp["chapters"].as_array().unwrap().len(), 2);
    assert_eq!(draft_resp["workflow_mode"], "standard");
    assert_eq!(draft_resp["author_style"], "yu_hua");

    // List stories
    let list: Vec<Value> = client
        .get(format!("{base}/api/storyagents/stories"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(list.len(), 1);
    assert_eq!(list[0]["id"], story_id);
    assert_eq!(list[0]["author_style"], "余华");

    // Get story
    let loaded: Value = client
        .get(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(loaded["story_title"], "测试故事");

    // Preview
    let preview: Value = client
        .post(format!("{base}/api/storyagents/preview"))
        .json(&json!({ "prompt": "雾夜灯塔", "mode": "quick" }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(preview["preview"].as_str().unwrap().contains("潮声"));

    // Edit
    let edit: Value = client
        .post(format!("{base}/api/storyagents/edit"))
        .json(&json!({ "text": "原句。", "action": "polish" }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(edit["edited_text"], "改写完成后的正文。");

    // Delete
    let del: Value = client
        .delete(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(del["deleted"], story_id);

    // Draft stream SSE
    let sse_text = client
        .post(format!("{base}/api/storyagents/draft/stream"))
        .json(&json!({ "prompt": "雾港流式测试", "chapters": 1 }))
        .send()
        .await
        .unwrap()
        .text()
        .await
        .unwrap();
    assert!(sse_text.contains("\"event\":\"node_complete\""));
    assert!(sse_text.contains("\"event\":\"story_complete\""));
    assert!(sse_text.contains("\"event\":\"story_saved\""));
}

#[tokio::test]
async fn test_background_task_outline_approval_and_snapshot_restore() {
    let (base, _tmp, _reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    let created: Value = client
        .post(format!("{base}/api/storyagents/tasks"))
        .json(&json!({
            "prompt": "雾港悬案",
            "chapters": 1,
            "mode": "standard",
            "confirm_outline": true
        }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let task_id = created["task_id"].as_str().unwrap().to_string();

    // Wait until awaiting_outline
    let mut snap = created;
    for _ in 0..40 {
        snap = client
            .get(format!("{base}/api/storyagents/tasks/{task_id}?after=0"))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        if snap["status"] == "awaiting_outline" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert_eq!(snap["status"], "awaiting_outline");
    assert_eq!(snap["phase"], "awaiting_outline");

    // Even when cursor has already consumed all events, state snapshot restores plot_outline!
    let cursor = snap["next_cursor"].as_u64().unwrap();
    let restored: Value = client
        .get(format!(
            "{base}/api/storyagents/tasks/{task_id}?after={cursor}"
        ))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(restored["events"].as_array().unwrap().len(), 0);
    assert!(restored["state"]["plot_outline"]
        .as_str()
        .unwrap()
        .contains("雾夜开端"));

    // Approve outline -> completes
    let _ = client
        .post(format!(
            "{base}/api/storyagents/tasks/{task_id}/approve-outline"
        ))
        .send()
        .await
        .unwrap();

    for _ in 0..40 {
        snap = client
            .get(format!("{base}/api/storyagents/tasks/{task_id}"))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        if snap["status"] == "completed" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert_eq!(snap["status"], "completed");
    assert_eq!(snap["progress"], 100);
    assert!(snap["story_id"].as_str().is_some());
}

#[tokio::test]
async fn test_pause_during_outline_stays_paused_after_approve_until_resume() {
    let outline_notify = Arc::new(Notify::new());
    let factory = FakeFactory {
        empty_stream: false,
        step_delay: Duration::from_millis(5),
        hold_gate: None,
        pause_on_outline: Some(Arc::clone(&outline_notify)),
    };
    let (base, _tmp, _reg) = spawn_test_server(factory).await;
    let client = reqwest::Client::new();

    let created: Value = client
        .post(format!("{base}/api/storyagents/tasks"))
        .json(&json!({
            "prompt": "暂停测试",
            "chapters": 1,
            "confirm_outline": true
        }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let task_id = created["task_id"].as_str().unwrap().to_string();

    outline_notify.notified().await;
    // Pause while outline is finishing / awaiting
    let _ = client
        .post(format!("{base}/api/storyagents/tasks/{task_id}/pause"))
        .send()
        .await
        .unwrap();

    // Wait for awaiting_outline
    for _ in 0..30 {
        let s: Value = client
            .get(format!("{base}/api/storyagents/tasks/{task_id}"))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        if s["status"] == "awaiting_outline" {
            assert_eq!(s["pause_requested"], true);
            break;
        }
        tokio::time::sleep(Duration::from_millis(15)).await;
    }

    // Approve outline: because pause_requested is true, status must become paused, NOT running/completed!
    let approved: Value = client
        .post(format!(
            "{base}/api/storyagents/tasks/{task_id}/approve-outline"
        ))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(approved["status"], "paused");

    tokio::time::sleep(Duration::from_millis(50)).await;
    let still_paused: Value = client
        .get(format!("{base}/api/storyagents/tasks/{task_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(still_paused["status"], "paused");

    // Resume -> completes
    let _ = client
        .post(format!("{base}/api/storyagents/tasks/{task_id}/resume"))
        .send()
        .await
        .unwrap();

    let mut final_snap = still_paused;
    for _ in 0..40 {
        final_snap = client
            .get(format!("{base}/api/storyagents/tasks/{task_id}"))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        if final_snap["status"] == "completed" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert_eq!(final_snap["status"], "completed");
}

#[tokio::test]
async fn test_task_fails_cleanly_on_empty_stream() {
    let factory = FakeFactory {
        empty_stream: true,
        step_delay: Duration::ZERO,
        hold_gate: None,
        pause_on_outline: None,
    };
    let (base, _tmp, _reg) = spawn_test_server(factory).await;
    let client = reqwest::Client::new();

    let created: Value = client
        .post(format!("{base}/api/storyagents/tasks"))
        .json(&json!({ "prompt": "空流失败测试", "chapters": 1 }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    let task_id = created["task_id"].as_str().unwrap().to_string();

    let mut snap = created;
    for _ in 0..30 {
        snap = client
            .get(format!("{base}/api/storyagents/tasks/{task_id}"))
            .send()
            .await
            .unwrap()
            .json()
            .await
            .unwrap();
        if snap["status"] == "failed" {
            break;
        }
        tokio::time::sleep(Duration::from_millis(15)).await;
    }
    assert_eq!(snap["status"], "failed");
    assert_eq!(snap["phase"], "failed");
    assert_eq!(snap["stage"], "创作失败");
    assert!(snap["story_id"].is_null());
    assert!(snap["progress"].as_u64().unwrap() < 100);
    assert!(snap["events"]
        .as_array()
        .unwrap()
        .iter()
        .any(|ev| ev["event"] == "error"));
    assert!(snap["error"]
        .as_str()
        .unwrap()
        .contains("without a final manuscript"));
}

#[tokio::test]
async fn test_patch_validation_optimistic_lock_and_continue_concurrency() {
    let gate = Arc::new(Notify::new());
    let factory = FakeFactory {
        empty_stream: false,
        step_delay: Duration::from_millis(5),
        hold_gate: Some(Arc::clone(&gate)),
        pause_on_outline: None,
    };
    let (base, tmp, _reg) = spawn_test_server(factory).await;
    let client = reqwest::Client::new();

    // Seed a legacy archive missing summaries & with stale manuscript to verify auto-repair on read
    let story_id = "1700000001_旧档";
    let seed = json!({
        "story_title": "旧档测试",
        "story_brief": "原有简介",
        "story_bible": "原有世界观",
        "chapters": ["第一章原文。"],
        "final_manuscript": "过期正文",
        "_workflow_mode": "standard",
        "_updated_at": "2026-01-01 00:00:00.000001"
    });
    fs::write(
        tmp.path().join(format!("{story_id}.json")),
        serde_json::to_string_pretty(&seed).unwrap(),
    )
    .unwrap();

    let loaded: Value = client
        .get(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(loaded["final_manuscript"], "# Chapter 1\n\n第一章原文。");
    assert_eq!(loaded["chapter_summaries"][0], "第一章原文。");

    // Reject empty chapter on PATCH
    let bad_patch = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({ "chapters": ["   "] }))
        .send()
        .await
        .unwrap();
    assert_eq!(bad_patch.status(), StatusCode::BAD_REQUEST);

    // Reject stale expected_updated_at with 409 version_conflict
    let stale_patch = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({
            "chapters": ["修改后的第一章。"],
            "expected_updated_at": "1999-01-01 00:00:00.000000"
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(stale_patch.status(), StatusCode::CONFLICT);
    let stale_body: Value = stale_patch.json().await.unwrap();
    assert_eq!(stale_body["code"], "version_conflict");

    // Valid PATCH updates chapter, refreshes summary, and protects story_bible from empty overwrite
    let ok_patch: Value = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({
            "chapters": ["修改后的第一章：发现了绿信封。"],
            "story_bible": "",
            "expected_updated_at": "2026-01-01 00:00:00.000001",
            "expected_chapter_count": 1
        }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(ok_patch["story_bible"], "原有世界观");
    assert!(ok_patch["chapter_summaries"][0]
        .as_str()
        .unwrap()
        .contains("绿信封"));

    // Start a continuation stream (blocked on gate) -> concurrent PATCH and duplicate continue get 409 story_locked
    let cont_client = client.clone();
    let cont_url = format!("{base}/api/storyagents/continue");
    let cont_handle = tokio::spawn(async move {
        cont_client
            .post(cont_url)
            .json(&json!({ "story_id": story_id, "continue_chapters": 1 }))
            .send()
            .await
            .unwrap()
            .text()
            .await
            .unwrap()
    });

    tokio::time::sleep(Duration::from_millis(60)).await;

    let locked_patch = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({ "chapters": ["尝试并发写入"] }))
        .send()
        .await
        .unwrap();
    assert_eq!(locked_patch.status(), StatusCode::CONFLICT);
    let locked_body: Value = locked_patch.json().await.unwrap();
    assert_eq!(locked_body["code"], "story_locked");

    let dup_continue = client
        .post(format!("{base}/api/storyagents/continue"))
        .json(&json!({ "story_id": story_id, "continue_chapters": 1 }))
        .send()
        .await
        .unwrap();
    assert_eq!(dup_continue.status(), StatusCode::CONFLICT);

    // Release gate and wait for continuation SSE to complete
    gate.notify_waiters();
    let sse_text = cont_handle.await.unwrap();
    assert!(sse_text.contains("\"event\":\"story_saved\""));

    // Verify persisted continuation merged chapters and incremented _continuation_count
    let after_cont: Value = client
        .get(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(after_cont["chapters"].as_array().unwrap().len(), 2);
    assert_eq!(after_cont["_continuation_count"], 1);
}

// ---------- Regression tests ----------

#[tokio::test]
async fn test_wait_if_paused_no_lost_wakeup_stress() {
    for i in 0..100 {
        let task = Arc::new(StoryTask::new(
            format!("t{i}"),
            json!({}).as_object().unwrap().clone(),
            None,
        ));
        task.set_running();

        match i % 3 {
            0 => {
                task.pause();
                let waiter = {
                    let t = Arc::clone(&task);
                    tokio::spawn(async move {
                        t.wait_if_paused().await;
                    })
                };
                task.resume();
                tokio::time::timeout(Duration::from_millis(500), waiter)
                    .await
                    .expect("lost wakeup on pause/resume")
                    .unwrap();
            }
            1 => {
                task.append_event(
                    &WorkflowEvent::node_complete(
                        "Outline Agent",
                        &StoryState::default(),
                        1,
                        "quick",
                    ),
                    true,
                );
                let waiter = {
                    let t = Arc::clone(&task);
                    tokio::spawn(async move {
                        t.wait_if_paused().await;
                    })
                };
                task.approve_outline();
                tokio::time::timeout(Duration::from_millis(500), waiter)
                    .await
                    .expect("lost wakeup on awaiting_outline/approve")
                    .unwrap();
            }
            _ => {
                task.pause();
                let waiter = {
                    let t = Arc::clone(&task);
                    tokio::spawn(async move {
                        t.wait_if_paused().await;
                    })
                };
                task.mark_completed("s1".to_string(), "quick", 1);
                tokio::time::timeout(Duration::from_millis(500), waiter)
                    .await
                    .expect("lost wakeup on pause/complete")
                    .unwrap();
            }
        }
    }
}

#[tokio::test]
async fn test_validate_story_id_and_handler_400s() {
    for bad in [
        "C:evil.json",
        "C:\\foo",
        "CON",
        "NUL.txt",
        "bad:stream",
        "..",
        "trail.",
        "trail ",
        "bad\x07id",
    ] {
        assert!(
            validate_story_id(bad).is_err(),
            "validate_story_id should reject {bad:?}"
        );
    }

    let (base, _tmp, _reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    // reqwest/WHATWG URL parsing normalizes `%2E%2E` client-side to `/api/storyagents/`,
    // so send `%2E%2E` over a raw TCP socket to test server-side handling directly.
    for encoded in [
        "C:evil.json",
        "C:%5Cfoo",
        "CON",
        "NUL.txt",
        "bad:stream",
        "trail.",
        "trail%20",
        "bad%07id",
    ] {
        let g = client
            .get(format!("{base}/api/storyagents/stories/{encoded}"))
            .send()
            .await
            .unwrap();
        assert_eq!(g.status(), StatusCode::BAD_REQUEST, "GET {encoded}");
        assert!(g.json::<Value>().await.unwrap()["error"].is_string());

        let p = client
            .patch(format!("{base}/api/storyagents/stories/{encoded}"))
            .json(&json!({ "story_title": "x" }))
            .send()
            .await
            .unwrap();
        assert_eq!(p.status(), StatusCode::BAD_REQUEST, "PATCH {encoded}");
        assert!(p.json::<Value>().await.unwrap()["error"].is_string());

        let d = client
            .delete(format!("{base}/api/storyagents/stories/{encoded}"))
            .send()
            .await
            .unwrap();
        assert_eq!(d.status(), StatusCode::BAD_REQUEST, "DELETE {encoded}");
        assert!(d.json::<Value>().await.unwrap()["error"].is_string());
    }

    let addr = base.strip_prefix("http://").unwrap().to_string();
    for method in ["GET", "PATCH", "DELETE"] {
        let addr_clone = addr.clone();
        let raw_resp = tokio::task::spawn_blocking(move || {
            use std::io::{Read, Write};
            let mut stream = std::net::TcpStream::connect(&addr_clone).unwrap();
            let req = format!(
                "{method} /api/storyagents/stories/%2E%2E HTTP/1.1\r\nHost: {addr_clone}\r\nConnection: close\r\n\r\n"
            );
            stream.write_all(req.as_bytes()).unwrap();
            let mut buf = String::new();
            stream.read_to_string(&mut buf).unwrap();
            buf
        })
        .await
        .unwrap();
        assert!(
            raw_resp.starts_with("HTTP/1.1 400 "),
            "{method} %2E%2E expected 400 JSON, got: {raw_resp}"
        );
        assert!(
            raw_resp.contains("\"error\""),
            "{method} %2E%2E should return JSON error: {raw_resp}"
        );
    }

    for raw in [
        "C:evil.json",
        "C:\\foo",
        "CON",
        "NUL.txt",
        "bad:stream",
        "..",
        "trail.",
        "trail ",
        "bad\x07id",
    ] {
        let c = client
            .post(format!("{base}/api/storyagents/continue"))
            .json(&json!({ "story_id": raw, "continue_chapters": 1 }))
            .send()
            .await
            .unwrap();
        assert_eq!(c.status(), StatusCode::BAD_REQUEST, "CONTINUE {raw:?}");
        assert!(c.json::<Value>().await.unwrap()["error"].is_string());
    }
}

#[test]
fn test_storage_collision_atomic_overwrite_and_utf8_bom() {
    let tmp = TempDir::new().unwrap();
    let registry = StoryTaskRegistry::new();
    let p1 = json!({ "prompt": "第一份" }).as_object().unwrap().clone();
    let p2 = json!({ "prompt": "第二份" }).as_object().unwrap().clone();
    let s1 = json!({ "story_title": "同名作品", "chapters": ["甲"] })
        .as_object()
        .unwrap()
        .clone();
    let s2 = json!({ "story_title": "同名作品", "chapters": ["乙"] })
        .as_object()
        .unwrap()
        .clone();

    let id1 = save_new_story(tmp.path(), &p1, &s1, &registry, "quick").unwrap();
    let id2 = save_new_story(tmp.path(), &p2, &s2, &registry, "quick").unwrap();
    assert_ne!(id1, id2);

    let path1 = tmp.path().join(format!("{id1}.json"));
    let path2 = tmp.path().join(format!("{id2}.json"));
    assert_eq!(read_story_file(&path1).unwrap()["_prompt"], "第一份");
    assert_eq!(read_story_file(&path2).unwrap()["_prompt"], "第二份");

    // Atomic overwrite keeps data intact and advances _updated_at monotonically with no leftover .tmp files.
    let mut overwrite = read_story_file(&path1).unwrap();
    let prev_ts = overwrite["_updated_at"].as_str().unwrap().to_string();
    overwrite.insert("story_title".to_string(), json!("覆盖后标题"));
    write_story_file(&path1, &mut overwrite, &registry).unwrap();
    let after = read_story_file(&path1).unwrap();
    assert_eq!(after["story_title"], "覆盖后标题");
    assert!(after["_updated_at"].as_str().unwrap() > prev_ts.as_str());
    let has_tmp = fs::read_dir(tmp.path())
        .unwrap()
        .filter_map(|e| e.ok())
        .any(|e| e.file_name().to_string_lossy().ends_with(".tmp"));
    assert!(!has_tmp);

    // UTF-8 BOM stripping in read_story_file and list_stories.
    let bom_path = tmp.path().join("1700000099_bom.json");
    let bom_content = format!(
        "\u{feff}{}",
        json!({ "story_title": "BOM测试", "chapters": ["带BOM正文"] })
    );
    fs::write(&bom_path, bom_content).unwrap();
    let bom_loaded = read_story_file(&bom_path).unwrap();
    assert_eq!(bom_loaded["story_title"], "BOM测试");
    let listed = list_stories(tmp.path(), "quick");
    assert!(listed.iter().any(|item| item["id"] == "1700000099_bom"));
}

#[tokio::test]
async fn test_patch_length_persistence_validation_and_conflict_fields() {
    let (base, tmp, _reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    let story_id = "1700000101_patch";
    let seed = json!({
        "story_title": "PATCH回归",
        "story_bible": "原有世界观",
        "chapters": ["第一章内容。"],
        "chapter_summaries": ["第一章摘要"],
        "target_chapter_length": 1500,
        "_target_chapter_length": 1500,
        "_workflow_mode": "standard",
        "_updated_at": "2026-01-01 00:00:00.000001"
    });
    fs::write(
        tmp.path().join(format!("{story_id}.json")),
        serde_json::to_string_pretty(&seed).unwrap(),
    )
    .unwrap();

    // Updating target_chapter_length persists across reload.
    let patched: Value = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({ "target_chapter_length": 2400 }))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(patched["target_chapter_length"], 2400);
    let reloaded: Value = client
        .get(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(reloaded["target_chapter_length"], 2400);
    assert_eq!(reloaded["_target_chapter_length"], 2400);

    // Non-string non-null protected field -> 400.
    let bad_bible = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({ "story_bible": 123 }))
        .send()
        .await
        .unwrap();
    assert_eq!(bad_bible.status(), StatusCode::BAD_REQUEST);

    // Non-array chapter_summaries -> 400.
    let bad_sums = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({ "chapter_summaries": "not-an-array" }))
        .send()
        .await
        .unwrap();
    assert_eq!(bad_sums.status(), StatusCode::BAD_REQUEST);

    // Stale PATCH 409 carries current_updated_at & current_chapter_count.
    let live_ts = reloaded["_updated_at"].as_str().unwrap();
    let stale = client
        .patch(format!("{base}/api/storyagents/stories/{story_id}"))
        .json(&json!({
            "story_title": "过期覆盖",
            "expected_updated_at": "1999-01-01 00:00:00.000000"
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(stale.status(), StatusCode::CONFLICT);
    let stale_json: Value = stale.json().await.unwrap();
    assert_eq!(stale_json["code"], "version_conflict");
    assert_eq!(stale_json["current_updated_at"], live_ts);
    assert_eq!(stale_json["current_chapter_count"], 1);
}

#[tokio::test]
async fn test_reverse_write_lease_contention() {
    let (base, tmp, reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    let story_id = "1700000102_lease";
    let seed = json!({
        "story_title": "租约测试",
        "chapters": ["第一章内容。"],
        "_workflow_mode": "quick",
        "_updated_at": "2026-01-01 00:00:00.000001"
    });
    fs::write(
        tmp.path().join(format!("{story_id}.json")),
        serde_json::to_string_pretty(&seed).unwrap(),
    )
    .unwrap();

    // PATCH lease blocks continue and delete.
    let patch_lease = StoryWriteLease::try_acquire(Arc::clone(&reg), story_id, "patch").unwrap();
    let cont_resp = client
        .post(format!("{base}/api/storyagents/continue"))
        .json(&json!({ "story_id": story_id, "continue_chapters": 1 }))
        .send()
        .await
        .unwrap();
    assert_eq!(cont_resp.status(), StatusCode::CONFLICT);
    assert_eq!(
        cont_resp.json::<Value>().await.unwrap()["code"],
        "story_locked"
    );

    let del_resp = client
        .delete(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap();
    assert_eq!(del_resp.status(), StatusCode::CONFLICT);
    assert_eq!(
        del_resp.json::<Value>().await.unwrap()["code"],
        "story_locked"
    );
    drop(patch_lease);

    // continue lease blocks delete.
    let cont_lease = StoryWriteLease::try_acquire(Arc::clone(&reg), story_id, "continue").unwrap();
    let del_resp2 = client
        .delete(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap();
    assert_eq!(del_resp2.status(), StatusCode::CONFLICT);
    assert_eq!(
        del_resp2.json::<Value>().await.unwrap()["code"],
        "story_locked"
    );
    drop(cont_lease);
}

#[tokio::test]
async fn test_continue_blocks_mode_bypass_and_inherits_settings() {
    let (base, tmp, _reg) = spawn_test_server(FakeFactory::normal()).await;
    let client = reqwest::Client::new();

    let story_id = "1700000103_mode";
    let seed = json!({
        "story_title": "模式防绕过",
        "chapters": ["第一章内容。"],
        "_workflow_mode": "quick",
        "_target_chapter_length": 1800,
        "target_chapter_length": 1800,
        "_author_style": "yu_hua",
        "_continuation_count": 0,
        "_updated_at": "2026-01-01 00:00:00.000001"
    });
    fs::write(
        tmp.path().join(format!("{story_id}.json")),
        serde_json::to_string_pretty(&seed).unwrap(),
    )
    .unwrap();

    // Attempting mode: "deep" or workflow_mode: "deep" cannot exceed quick limit (max 3).
    for bypass in [
        json!({ "story_id": story_id, "mode": "deep", "continue_chapters": 5 }),
        json!({ "story_id": story_id, "workflow_mode": "deep", "continue_chapters": 5 }),
    ] {
        let resp = client
            .post(format!("{base}/api/storyagents/continue"))
            .json(&bypass)
            .send()
            .await
            .unwrap();
        assert_eq!(resp.status(), StatusCode::BAD_REQUEST);
    }

    // Null/empty mode and whitespace chapter_length inherit stored quick settings.
    let sse_text = client
        .post(format!("{base}/api/storyagents/continue"))
        .json(&json!({
            "story_id": story_id,
            "mode": null,
            "chapter_length": "   ",
            "continue_chapters": 1
        }))
        .send()
        .await
        .unwrap()
        .text()
        .await
        .unwrap();
    assert!(sse_text.contains("\"event\":\"story_saved\""));

    let reloaded: Value = client
        .get(format!("{base}/api/storyagents/stories/{story_id}"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert_eq!(reloaded["_workflow_mode"], "quick");
    assert_eq!(reloaded["_author_style"], "yu_hua");
    assert_eq!(reloaded["_target_chapter_length"], 1800);
    assert_eq!(reloaded["_continuation_count"], 1);
}

struct GatedDisconnectRunner {
    after_ch1_gate: Arc<Notify>,
}

#[async_trait]
impl StoryRunner for GatedDisconnectRunner {
    async fn generate_story(
        &self,
        _user_request: &str,
        _target_chapters: Option<usize>,
    ) -> AppResult<(StoryState, String)> {
        unreachable!()
    }

    async fn generate_story_stream(
        &self,
        _user_request: &str,
        target_chapters: Option<usize>,
        sink: &dyn EventSink,
    ) -> AppResult<StoryState> {
        let count = target_chapters.unwrap_or(2);
        let mut state = StoryState {
            story_title: "断连测试".to_string(),
            target_chapters: count,
            chapters: vec!["第一章正文".to_string()],
            chapter_summaries: vec!["第一章摘要".to_string()],
            showrunner_status: "Continue".to_string(),
            final_manuscript: "# Chapter 1\n\n第一章正文".to_string(),
            ..Default::default()
        };
        if !sink
            .on_event(WorkflowEvent::node_complete(
                "Showrunner",
                &state,
                count,
                "quick",
            ))
            .await
        {
            return Err(storyagents::error::AppError::Cancelled);
        }

        self.after_ch1_gate.notified().await;
        // Wait briefly for Hyper to observe the client disconnect before finishing Chapter 2.
        tokio::time::sleep(Duration::from_millis(80)).await;

        state.chapters.push("第二章正文".to_string());
        state.chapter_summaries.push("第二章摘要".to_string());
        state.showrunner_status = "Complete".to_string();
        state.final_manuscript = storyagents::formatting::render_manuscript(&state.chapters);
        if !sink
            .on_event(WorkflowEvent::node_complete(
                "Showrunner",
                &state,
                count,
                "quick",
            ))
            .await
        {
            return Err(storyagents::error::AppError::Cancelled);
        }
        let _ = sink
            .on_event(WorkflowEvent::story_complete(&state, count))
            .await;
        Ok(state)
    }
}

struct GatedDisconnectFactory {
    after_ch1_gate: Arc<Notify>,
}

impl RuntimeFactory for GatedDisconnectFactory {
    fn create_runner(
        &self,
        _base_config: &StoryConfig,
        _overrides: &RequestOverrides,
    ) -> AppResult<Arc<dyn StoryRunner>> {
        Ok(Arc::new(GatedDisconnectRunner {
            after_ch1_gate: Arc::clone(&self.after_ch1_gate),
        }))
    }

    fn create_quick_model(
        &self,
        _base_config: &StoryConfig,
        _overrides: &RequestOverrides,
    ) -> AppResult<DynChatModel> {
        Ok(Arc::new(FakeModel))
    }
}

#[tokio::test]
async fn test_disconnect_does_not_save_partial_draft_or_continuation() {
    let gate = Arc::new(Notify::new());
    let tmp = TempDir::new().unwrap();
    let mut cfg = StoryConfig::from_env();
    cfg.results_dir = tmp.path().to_path_buf();
    cfg.workflow_mode = "quick".to_string();
    cfg.normalize();

    let registry = Arc::new(StoryTaskRegistry::new());
    let state = Arc::new(AppState {
        base_config: cfg,
        results_dir: tmp.path().to_path_buf(),
        h5_dir: None,
        task_registry: Arc::clone(&registry),
        factory: Arc::new(GatedDisconnectFactory {
            after_ch1_gate: Arc::clone(&gate),
        }),
    });
    let app = create_router(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    let base = format!("http://{addr}");
    let client = reqwest::Client::new();

    // 1) draft/stream disconnect after Chapter 1 Showrunner -> no file saved.
    let mut resp = client
        .post(format!("{base}/api/storyagents/draft/stream"))
        .json(&json!({ "prompt": "断连草稿", "chapters": 2 }))
        .send()
        .await
        .unwrap();
    let first_chunk = resp.chunk().await.unwrap().unwrap();
    assert!(String::from_utf8_lossy(&first_chunk).contains("Showrunner"));
    drop(resp);
    gate.notify_waiters();
    tokio::time::sleep(Duration::from_millis(180)).await;
    assert!(list_stories(tmp.path(), "quick").is_empty());

    // 2) continue disconnect after Chapter 1 Showrunner -> _continuation_count remains 0.
    let story_id = "1700000104_disconnect";
    let seed = json!({
        "story_title": "断连续写",
        "chapters": ["已有第一章"],
        "_workflow_mode": "quick",
        "_continuation_count": 0,
        "_updated_at": "2026-01-01 00:00:00.000001"
    });
    let story_path = tmp.path().join(format!("{story_id}.json"));
    fs::write(&story_path, serde_json::to_string_pretty(&seed).unwrap()).unwrap();

    let mut cont_resp = client
        .post(format!("{base}/api/storyagents/continue"))
        .json(&json!({ "story_id": story_id, "continue_chapters": 2 }))
        .send()
        .await
        .unwrap();
    let cont_chunk = cont_resp.chunk().await.unwrap().unwrap();
    assert!(String::from_utf8_lossy(&cont_chunk).contains("Showrunner"));
    drop(cont_resp);
    gate.notify_waiters();
    tokio::time::sleep(Duration::from_millis(180)).await;

    let after = read_story_file(&story_path).unwrap();
    assert_eq!(after["_continuation_count"], 0);
    assert_eq!(after["chapters"].as_array().unwrap().len(), 1);
}

#[tokio::test]
async fn test_handle_edit_ignores_caller_backend_url() {
    let spy_hits = Arc::new(AtomicUsize::new(0));
    let spy_hits_clone = Arc::clone(&spy_hits);
    let spy_app = axum::Router::new().fallback(move || {
        let hits = Arc::clone(&spy_hits_clone);
        async move {
            hits.fetch_add(1, Ordering::SeqCst);
            (StatusCode::OK, Json(json!({})))
        }
    });
    let spy_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let spy_addr = spy_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(spy_listener, spy_app).await.unwrap();
    });

    let real_hits = Arc::new(AtomicUsize::new(0));
    let real_hits_clone = Arc::clone(&real_hits);
    let real_app = axum::Router::new().fallback(move || {
        let hits = Arc::clone(&real_hits_clone);
        async move {
            hits.fetch_add(1, Ordering::SeqCst);
            (
                StatusCode::OK,
                Json(json!({
                    "choices": [{
                        "finish_reason": "stop",
                        "message": {
                            "content": "{\"edited_text\":\"合法后端改写\",\"changes_summary\":\"已润色\"}"
                        }
                    }]
                })),
            )
        }
    });
    let real_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let real_addr = real_listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(real_listener, real_app).await.unwrap();
    });

    let tmp = TempDir::new().unwrap();
    let mut cfg = StoryConfig::from_env();
    cfg.results_dir = tmp.path().to_path_buf();
    cfg.llm_provider = "ollama".to_string();
    cfg.quick_think_llm = "test-model".to_string();
    cfg.backend_url = Some(format!("http://{real_addr}/v1"));
    cfg.normalize();

    let state = Arc::new(AppState {
        base_config: cfg,
        results_dir: tmp.path().to_path_buf(),
        h5_dir: None,
        task_registry: Arc::new(StoryTaskRegistry::new()),
        factory: Arc::new(DefaultRuntimeFactory),
    });
    let app = create_router(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });

    let resp = reqwest::Client::new()
        .post(format!("http://{addr}/api/storyagents/edit"))
        .json(&json!({
            "text": "待润色原句。",
            "action": "polish",
            "provider": "ollama",
            "backend_url": format!("http://{spy_addr}/v1")
        }))
        .send()
        .await
        .unwrap();
    assert_eq!(resp.status(), StatusCode::OK);
    let body: Value = resp.json().await.unwrap();
    assert_eq!(body["edited_text"], "合法后端改写");
    assert_eq!(spy_hits.load(Ordering::SeqCst), 0);
    assert_eq!(real_hits.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn test_embedded_h5_fallback_cors_and_trailing_slash() {
    let tmp = TempDir::new().unwrap();
    let mut cfg = StoryConfig::from_env();
    cfg.results_dir = tmp.path().to_path_buf();
    cfg.workflow_mode = "quick".to_string();
    cfg.normalize();

    let state = Arc::new(AppState {
        base_config: cfg,
        results_dir: tmp.path().to_path_buf(),
        h5_dir: None,
        task_registry: Arc::new(StoryTaskRegistry::new()),
        factory: Arc::new(FakeFactory::normal()),
    });
    let app = create_router(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    let base = format!("http://{addr}");
    let client = reqwest::Client::new();

    let index = client.get(format!("{base}/h5/")).send().await.unwrap();
    assert_eq!(index.status(), StatusCode::OK);
    assert!(index
        .text()
        .await
        .unwrap()
        .contains("id=\"studio-run-view\""));

    let readme = client
        .get(format!("{base}/h5/README.md"))
        .send()
        .await
        .unwrap();
    assert_eq!(readme.status(), StatusCode::NOT_FOUND);

    let missing_asset = client
        .get(format!("{base}/h5/nonexistent"))
        .send()
        .await
        .unwrap();
    assert_eq!(missing_asset.status(), StatusCode::NOT_FOUND);

    let missing_api = client
        .get(format!("{base}/api/nonexistent"))
        .header("Origin", "http://example.com")
        .send()
        .await
        .unwrap();
    assert_eq!(missing_api.status(), StatusCode::NOT_FOUND);
    assert_eq!(
        missing_api
            .headers()
            .get("access-control-allow-origin")
            .and_then(|v| v.to_str().ok()),
        Some("*")
    );
    assert!(missing_api.json::<Value>().await.unwrap()["error"].is_string());

    let trailing = client
        .get(format!("{base}/api/storyagents/stories/"))
        .send()
        .await
        .unwrap();
    assert_eq!(trailing.status(), StatusCode::OK);
    assert!(trailing.json::<Value>().await.unwrap().is_array());
}

#[test]
fn test_story_task_terminal_hygiene_and_registry_pruning() {
    let task = StoryTask::new(
        "done-1".to_string(),
        json!({}).as_object().unwrap().clone(),
        None,
    );
    task.pause();
    task.mark_completed("s1".to_string(), "quick", 1);
    let snap = task.snapshot(0);
    assert_eq!(snap["status"], "completed");
    assert_eq!(snap["pause_requested"], false);

    task.resume();
    task.approve_outline();
    assert_eq!(task.snapshot(0)["status"], "completed");

    let failed = StoryTask::new(
        "fail-1".to_string(),
        json!({}).as_object().unwrap().clone(),
        None,
    );
    failed.mark_failed("boom".to_string(), "RuntimeError");
    failed.resume();
    failed.approve_outline();
    assert_eq!(failed.snapshot(0)["status"], "failed");

    let registry = StoryTaskRegistry::new();
    let mut ids = Vec::new();
    for i in 0..205 {
        let t = registry.create(json!({}).as_object().unwrap().clone(), None);
        t.mark_completed(format!("s{i}"), "quick", 1);
        ids.push(t.task_id.clone());
    }
    // Creating one more task triggers prune_terminal_tasks (cap = 200).
    let active = registry.create(json!({}).as_object().unwrap().clone(), None);
    assert!(registry.get(&active.task_id).is_some());

    let surviving = ids.iter().filter(|id| registry.get(id).is_some()).count();
    assert_eq!(surviving, 200);
}
