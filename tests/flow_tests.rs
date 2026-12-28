use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};

use async_trait::async_trait;
use axum::extract::State;
use axum::http::{HeaderMap, StatusCode, Uri};
use axum::response::{IntoResponse, Response};
use axum::{Json, Router};
use serde_json::{json, Value};
use tokio::net::TcpListener;

use storyagents::config::{
    build_request_overrides, normalize_target_chapter_length_usize, resolve_mode,
    validate_continuation_request, validate_workshop_request, StoryConfig,
};
use storyagents::error::{AppError, AppResult};
use storyagents::formatting::{
    normalize_chapter_text, render_manuscript, summarize_chapter_fallback,
};
use storyagents::llm::{create_chat_model, ChatModel, ModelOptions};
use storyagents::orchestration::editor::{StoryEditor, VALID_EDIT_ACTIONS};
use storyagents::orchestration::roles::RoleAgents;
use storyagents::orchestration::routing::StoryConditionalLogic;
use storyagents::orchestration::state::{create_initial_state, ContinuationContext, StoryState};
use storyagents::orchestration::workflow::{EventSink, StoryWorkflow, WorkflowEvent};
use storyagents::prompts::{
    build_continuation_context_prompt, character_prompt, editor_prompt, extract_style_profile,
    format_recent_summaries, get_chapter_length_instruction, outline_prompt, reviewer_prompt,
    showrunner_prompt, worldbuilder_prompt, writer_prompt,
};
use storyagents::schemas::{
    ChapterBeat, ChapterReview, CharacterBundle, EditResult, ShowrunnerDecision, StoryOutline,
    StoryPlan, StoryWorld,
};

struct RecordingMockModel {
    calls: Arc<Mutex<Vec<(String, String)>>>,
    revise_first_chapter_once: bool,
    review_calls: Mutex<usize>,
}

impl RecordingMockModel {
    fn new(revise_first_chapter_once: bool) -> Self {
        Self {
            calls: Arc::new(Mutex::new(Vec::new())),
            revise_first_chapter_once,
            review_calls: Mutex::new(0),
        }
    }
}

#[async_trait]
impl ChatModel for RecordingMockModel {
    async fn generate(&self, system_prompt: &str, user_prompt: &str) -> AppResult<String> {
        self.calls
            .lock()
            .unwrap()
            .push((system_prompt.to_string(), user_prompt.to_string()));

        if system_prompt.contains("chapter writer") {
            let chapter_num = if user_prompt.contains("Write Chapter 4") {
                4
            } else if user_prompt.contains("Write Chapter 3") {
                3
            } else if user_prompt.contains("Write Chapter 2") {
                2
            } else {
                1
            };
            return Ok(format!(
                "# Chapter {chapter_num}\n\n雾港码头灯火微弱，第 {chapter_num} 章正文展开。结尾留下铁盒里的蓝钥匙线索。"
            ));
        }

        if system_prompt.contains("prose editor") {
            return Ok("润色后的纯文本段落。".to_string());
        }

        Ok("Fallback text".to_string())
    }

    async fn generate_structured_json(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        schema_name: &str,
        _schema: &Value,
    ) -> AppResult<Value> {
        self.calls
            .lock()
            .unwrap()
            .push((system_prompt.to_string(), user_prompt.to_string()));

        match schema_name {
            "StoryPlan" => Ok(json!({
                "title": "雾港来电",
                "premise": "深夜来电揭开旧案。",
                "genre": "悬疑",
                "tone": "克制紧张",
                "audience": "大众读者",
                "pov": "close third",
                "tense": "past",
                "core_conflict": "真相与隐瞒",
                "must_include": ["旧码头"],
                "target_chapters": 9
            })),
            "StoryWorld" => Ok(json!({
                "world_summary": "常年大雾的港口城市。",
                "rules": ["午夜后渡轮停航"],
                "key_locations": ["旧灯塔"],
                "conflict_engine": "潮汐封锁与通信中断"
            })),
            "CharacterBundle" => Ok(json!({
                "protagonist": "林川，接线员",
                "antagonist": "陈默，港务主管",
                "supporting_cast": ["老周，摆渡人"],
                "relationship_web": "互相隐瞒十年前的失踪案"
            })),
            "StoryOutline" => Ok(json!({
                "logline": "一通来电引出十年悬案。",
                "act_structure": "三幕递进",
                "chapter_beats": [
                    {
                        "chapter_number": 1,
                        "title": "雾夜来电",
                        "objective": "引出悬念",
                        "conflict": "电话断线",
                        "ending_hook": "发现蓝钥匙"
                    },
                    {
                        "chapter_number": 2,
                        "title": "旧码头回声",
                        "objective": "追查线索",
                        "conflict": "遭到阻拦",
                        "ending_hook": "灯塔亮起"
                    }
                ]
            })),
            "ChapterReview" => {
                let mut count = self.review_calls.lock().unwrap();
                *count += 1;
                if self.revise_first_chapter_once && *count == 1 {
                    Ok(json!({
                        "verdict": "Revise",
                        "continuity_notes": "注意蓝钥匙的材质细节",
                        "revision_instructions": "加强章末反转张力",
                        "chapter_summary": "初稿摘要"
                    }))
                } else {
                    Ok(json!({
                        "verdict": "Approve",
                        "continuity_notes": "时间线一致",
                        "revision_instructions": "",
                        "chapter_summary": "审校归档摘要：保留了铁盒蓝钥匙反转。"
                    }))
                }
            }
            "ShowrunnerDecision" => {
                let is_last = user_prompt.contains("Current chapter: 2 of 2")
                    || user_prompt.contains("Current chapter: 4 of 4")
                    || user_prompt.contains("Current chapter: 1 of 1");
                Ok(json!({
                    "status": if is_last { "Complete" } else { "Continue" },
                    "editorial_note": "节奏稳定。",
                    "next_chapter_focus": "继续追查灯塔信号。"
                }))
            }
            "EditResult" => Ok(json!({
                "edited_text": "改写后的精致段落。",
                "changes_summary": "优化了意象与节奏。"
            })),
            _ => Ok(json!({})),
        }
    }
}

struct CollectingSink {
    events: Mutex<Vec<WorkflowEvent>>,
}

#[async_trait]
impl EventSink for CollectingSink {
    async fn on_event(&self, event: WorkflowEvent) -> bool {
        self.events.lock().unwrap().push(event);
        true
    }
}

#[tokio::test]
async fn test_editor_prompt_actions_and_execution() {
    assert_eq!(
        VALID_EDIT_ACTIONS,
        ["rewrite", "expand", "compress", "polish"]
    );
    let prompt = editor_prompt("雨夜降临。", "polish", "悬疑背景", "更克制一些");
    assert!(prompt.contains("雨夜降临。"));
    assert!(prompt.contains("悬疑背景"));
    assert!(prompt.contains("更克制一些"));

    let model = Arc::new(RecordingMockModel::new(false));
    let editor = StoryEditor::new(model);
    let res = editor
        .edit("雨夜降临。", "polish", "悬疑背景", "更克制")
        .await
        .unwrap();
    assert_eq!(res.edited_text, "改写后的精致段落。");
    assert_eq!(res.changes_summary, "优化了意象与节奏。");

    let err = editor.edit("abc", "invalid", "", "").await;
    assert!(err.is_err());
}

#[test]
fn test_manuscript_formatting_and_fallback_summary() {
    assert_eq!(
        normalize_chapter_text("# Chapter 1\n\n第一段\r\n第二段"),
        "第一段\n第二段"
    );
    assert_eq!(
        normalize_chapter_text("## 第 2 章：风暴\n\n风起云涌。"),
        "风起云涌。"
    );

    let manuscript = render_manuscript(&[
        "# Chapter 1\n\n雾起。".to_string(),
        "第 2 章\n\n灯亮。".to_string(),
    ]);
    assert_eq!(manuscript, "# Chapter 1\n\n雾起。\n\n# Chapter 2\n\n灯亮。");

    let long_chapter = format!(
        "开头悬念。{}结尾反转：黑匣子打开了。",
        "中段描写。".repeat(80)
    );
    let summary = summarize_chapter_fallback(&long_chapter, 120);
    assert!(summary.contains("开头悬念"));
    assert!(summary.contains("结尾反转：黑匣子打开了"));
    assert!(summary.contains("\n...\n"));
}

#[test]
fn test_length_units_recent_summaries_and_style_profile() {
    let mut zh_cfg = StoryConfig::from_env();
    zh_cfg.output_language = "Chinese".to_string();
    zh_cfg.set_author_style("yu_hua");

    let state = create_initial_state(
        "测试请求",
        2,
        1500,
        "我站在雨里看着远处的码头。\n“你真的要走吗？”他低声问。",
        None,
    );
    let zh_len = get_chapter_length_instruction(&state, &zh_cfg);
    assert!(zh_len.contains("1500 non-whitespace characters"));
    assert!(zh_len.contains("1275 and 1725"));

    let mut en_cfg = zh_cfg.clone();
    en_cfg.output_language = "English".to_string();
    let en_len = get_chapter_length_instruction(&state, &en_cfg);
    assert!(en_len.contains("1500 words"));

    let summaries = vec![
        "s1".to_string(),
        "s2".to_string(),
        "s3".to_string(),
        "s4".to_string(),
    ];
    let recent = format_recent_summaries(&summaries, 3);
    assert!(recent.contains("Chapter 2 summary:\ns2"));
    assert!(recent.contains("Chapter 3 summary:\ns3"));
    assert!(recent.contains("Chapter 4 summary:\ns4"));
    assert!(!recent.contains("Chapter 1 summary"));

    let wp = writer_prompt(&state, &zh_cfg);
    assert!(wp.contains("First-person narrative"));
    assert!(wp.contains("Confirmed opening style reference"));
    assert!(wp.contains("Reference author: 余华"));
}

#[test]
fn test_conditional_logic_routes_revision_loop() {
    let logic = StoryConditionalLogic::new(2);
    let mut state = StoryState {
        reviewer_verdict: "Revise".to_string(),
        revision_count: 1,
        target_chapters: 2,
        ..Default::default()
    };
    assert_eq!(logic.after_reviewer(&state), "Chapter Writer");

    state.revision_count = 2;
    assert_eq!(logic.after_reviewer(&state), "Showrunner");

    state.showrunner_status = "Continue".to_string();
    state.chapters = vec!["c1".to_string()];
    assert_eq!(logic.after_showrunner(&state), "Chapter Writer");

    state.chapters.push("c2".to_string());
    assert_eq!(logic.after_showrunner(&state), "__end__");
}

#[tokio::test]
async fn test_quick_workflow_two_chapters_and_stream_events() {
    let mut cfg = StoryConfig::from_env();
    cfg.workflow_mode = "quick".to_string();
    cfg.normalize();

    let model = Arc::new(RecordingMockModel::new(false));
    let workflow = StoryWorkflow::new(model.clone(), model.clone(), cfg);

    let sink = CollectingSink {
        events: Mutex::new(Vec::new()),
    };
    let state = workflow
        .run_with_sink("写一个雾港悬疑故事", Some(2), None, &sink)
        .await
        .unwrap();

    // Planner returned target_chapters=9, but requested chapter count (2) must win.
    assert_eq!(state.chapters.len(), 2);
    assert_eq!(state.story_title, "雾港来电");
    assert_eq!(state.showrunner_status, "Complete");
    assert!(state.final_manuscript.contains("# Chapter 1"));
    assert!(state.final_manuscript.contains("# Chapter 2"));

    let events = sink.events.lock().unwrap();
    let node_names: Vec<String> = events
        .iter()
        .filter(|e| e.event == "node_complete")
        .filter_map(|e| {
            e.data
                .as_ref()
                .and_then(|d| d.get("node"))
                .and_then(|n| n.as_str())
                .map(|s| s.to_string())
        })
        .collect();
    assert_eq!(
        node_names,
        vec![
            "Planner",
            "Outline Agent",
            "Chapter Writer",
            "Showrunner",
            "Chapter Writer",
            "Showrunner"
        ]
    );
    assert_eq!(events.last().unwrap().event, "story_complete");
}

#[tokio::test]
async fn test_deep_workflow_revision_and_reviewer_summary_archiving() {
    let mut cfg = StoryConfig::from_env();
    cfg.workflow_mode = "deep".to_string();
    cfg.normalize();

    let model = Arc::new(RecordingMockModel::new(true));
    let workflow = StoryWorkflow::new(model.clone(), model.clone(), cfg);

    let sink = CollectingSink {
        events: Mutex::new(Vec::new()),
    };
    let state = workflow
        .run_with_sink("深度悬疑长篇", Some(1), None, &sink)
        .await
        .unwrap();

    assert_eq!(state.chapters.len(), 1);
    assert_eq!(
        state.chapter_summaries[0],
        "审校归档摘要：保留了铁盒蓝钥匙反转。"
    );

    let events = sink.events.lock().unwrap();
    let nodes: Vec<String> = events
        .iter()
        .filter(|e| e.event == "node_complete")
        .filter_map(|e| {
            e.data
                .as_ref()
                .and_then(|d| d.get("node"))
                .and_then(|n| n.as_str())
                .map(|s| s.to_string())
        })
        .collect();
    assert_eq!(
        nodes,
        vec![
            "Planner",
            "Worldbuilder",
            "Character Designer",
            "Outline Agent",
            "Chapter Writer",
            "Continuity Reviewer",
            "Chapter Writer",
            "Continuity Reviewer",
            "Showrunner",
        ]
    );
}

#[tokio::test]
async fn test_continuation_preserves_canon_and_advances_chapter_numbers() {
    let mut cfg = StoryConfig::from_env();
    cfg.workflow_mode = "standard".to_string();
    cfg.normalize();

    let cont = ContinuationContext {
        chapters: vec![
            "第一章正文。".to_string(),
            "第二章正文，末尾发现了刻着编号07的铜牌。".to_string(),
        ],
        chapter_summaries: vec!["第一章摘要".to_string(), "第二章摘要".to_string()],
        story_title: "雾港旧案".to_string(),
        story_bible: "既有规则：港口子夜封航。".to_string(),
        character_sheets: "既有角色：老陈是退隐船长。".to_string(),
        continuity_notes: "铜牌尚未交给警方。".to_string(),
        style_reference: "我推开门，咸湿的风扑面而来。".to_string(),
        ..Default::default()
    };

    let model = Arc::new(RecordingMockModel::new(false));
    let workflow = StoryWorkflow::new(model.clone(), model.clone(), cfg);
    let (state, _) = workflow
        .run("续写两章", Some(2), Some(&cont))
        .await
        .unwrap();

    // Preserves existing title and merges existing world/character canon.
    assert_eq!(state.story_title, "雾港旧案");
    assert!(state.story_bible.contains("既有规则：港口子夜封航。"));
    assert!(state
        .character_sheets
        .contains("既有角色：老陈是退隐船长。"));

    // Writer received Chapter 3 of 4 and prior closing excerpt.
    let calls = model.calls.lock().unwrap();
    let writer_calls: Vec<&String> = calls
        .iter()
        .filter(|(sys, _)| sys.contains("chapter writer"))
        .map(|(_, user)| user)
        .collect();
    assert_eq!(writer_calls.len(), 2);
    assert!(writer_calls[0].contains("Write Chapter 3"));
    assert!(writer_calls[0].contains("Chapter 3 of 4"));
    assert!(writer_calls[0].contains("编号07的铜牌"));
    assert!(writer_calls[1].contains("Write Chapter 4"));
}

// ---------- Regression tests ----------

#[test]
fn test_config_overrides_mode_precedence_and_normalization() {
    let evil = json!({
        "backend_url": "http://127.0.0.1:1/evil",
        "results_dir": "C:/evil-dir",
        "mode": "quick",
        "author_style": "yu_hua"
    })
    .as_object()
    .unwrap()
    .clone();
    let overrides = build_request_overrides(&evil, 3).unwrap();
    assert!(overrides.backend_url.is_none());
    assert!(overrides.results_dir.is_none());

    // mode vs workflow_mode precedence is consistent across resolve_mode, validation, and overrides.
    let deep_over_quick = json!({
        "mode": "deep",
        "workflow_mode": "quick",
        "continue_chapters": 10
    })
    .as_object()
    .unwrap()
    .clone();
    assert_eq!(resolve_mode(&deep_over_quick), "deep");
    assert_eq!(
        validate_continuation_request(&deep_over_quick, 0).unwrap(),
        ("deep", 10)
    );
    assert_eq!(
        build_request_overrides(&deep_over_quick, 3)
            .unwrap()
            .workflow_mode
            .as_deref(),
        Some("deep")
    );

    let quick_over_deep = json!({
        "mode": "quick",
        "workflow_mode": "deep",
        "continue_chapters": 10
    })
    .as_object()
    .unwrap()
    .clone();
    assert_eq!(resolve_mode(&quick_over_deep), "quick");
    assert!(validate_continuation_request(&quick_over_deep, 0).is_err());
    assert_eq!(
        build_request_overrides(&quick_over_deep, 3)
            .unwrap()
            .workflow_mode
            .as_deref(),
        Some("quick")
    );

    let empty_mode_falls_back_to_workflow_mode = json!({
        "mode": "   ",
        "workflow_mode": "standard",
        "continue_chapters": 6
    })
    .as_object()
    .unwrap()
    .clone();
    assert_eq!(
        resolve_mode(&empty_mode_falls_back_to_workflow_mode),
        "standard"
    );
    assert!(validate_continuation_request(&empty_mode_falls_back_to_workflow_mode, 0).is_err());

    // chapter_length: null or whitespace falls back to target_chapter_length.
    let null_len = json!({
        "chapter_length": null,
        "target_chapter_length": 2200
    })
    .as_object()
    .unwrap()
    .clone();
    assert_eq!(validate_workshop_request(&null_len, 3).unwrap().2, 2200);
    assert_eq!(
        build_request_overrides(&null_len, 3)
            .unwrap()
            .target_chapter_length,
        Some(2200)
    );

    let ws_len = json!({
        "chapter_length": "   ",
        "target_chapter_length": "1800"
    })
    .as_object()
    .unwrap()
    .clone();
    assert_eq!(validate_workshop_request(&ws_len, 3).unwrap().2, 1800);
    assert_eq!(
        build_request_overrides(&ws_len, 3)
            .unwrap()
            .target_chapter_length,
        Some(1800)
    );

    // Whitespace chapters does not clobber default/existing value.
    let ws_chapters = json!({ "chapters": "   " }).as_object().unwrap().clone();
    assert_eq!(validate_workshop_request(&ws_chapters, 4).unwrap().1, 4);
    assert_eq!(
        build_request_overrides(&ws_chapters, 4)
            .unwrap()
            .target_chapters,
        None
    );

    // normalize() clears stale author_style_label/guidance when empty or unknown.
    let mut cfg = StoryConfig::from_env();
    cfg.set_author_style("yu_hua");
    assert_eq!(cfg.author_style_label, "余华");
    assert!(!cfg.author_style_guidance.is_empty());

    cfg.author_style = String::new();
    cfg.normalize();
    assert!(cfg.author_style.is_empty());
    assert!(cfg.author_style_label.is_empty());
    assert!(cfg.author_style_guidance.is_empty());

    cfg.set_author_style("yu_hua");
    cfg.author_style = "nonexistent_author".to_string();
    cfg.normalize();
    assert!(cfg.author_style.is_empty());
    assert!(cfg.author_style_label.is_empty());
    assert!(cfg.author_style_guidance.is_empty());

    // usize::MAX clamps to 5000 (not 300 from signed wraparound).
    assert_eq!(normalize_target_chapter_length_usize(usize::MAX), 5000);
    cfg.target_chapter_length = usize::MAX;
    cfg.normalize();
    assert_eq!(cfg.target_chapter_length, 5000);
}

#[test]
fn test_schemas_null_defaults_and_lenient_integers() {
    let review: ChapterReview = serde_json::from_value(json!({
        "verdict": "Approve",
        "continuity_notes": null,
        "revision_instructions": null,
        "chapter_summary": null
    }))
    .unwrap();
    assert_eq!(review.continuity_notes, "");
    assert_eq!(review.revision_instructions, "");
    assert_eq!(review.chapter_summary, "");

    let decision: ShowrunnerDecision = serde_json::from_value(json!({
        "status": "Complete",
        "editorial_note": null,
        "next_chapter_focus": null
    }))
    .unwrap();
    assert_eq!(decision.editorial_note, "");
    assert_eq!(decision.next_chapter_focus, "");

    let edit: EditResult = serde_json::from_value(json!({
        "edited_text": "改写文本",
        "changes_summary": null
    }))
    .unwrap();
    assert_eq!(edit.changes_summary, "");

    let plan_base = json!({
        "title": "标题",
        "premise": "梗概",
        "genre": "悬疑",
        "tone": "冷峻",
        "audience": "大众",
        "pov": "first person",
        "tense": "past",
        "core_conflict": "冲突",
        "must_include": null,
        "target_chapters": "3"
    });
    let p1: StoryPlan = serde_json::from_value(plan_base.clone()).unwrap();
    assert!(p1.must_include.is_empty());
    assert_eq!(p1.target_chapters, 3);

    for (raw, expected) in [(json!(3.0), 3usize), (json!(null), 1), (json!(0), 1)] {
        let mut v = plan_base.clone();
        v["target_chapters"] = raw;
        let parsed: StoryPlan = serde_json::from_value(v).unwrap();
        assert_eq!(parsed.target_chapters, expected);
    }

    let world: StoryWorld = serde_json::from_value(json!({
        "world_summary": "雾港",
        "rules": null,
        "key_locations": null,
        "conflict_engine": "潮汐"
    }))
    .unwrap();
    assert!(world.rules.is_empty());
    assert!(world.key_locations.is_empty());

    let bundle: CharacterBundle = serde_json::from_value(json!({
        "protagonist": "林川",
        "antagonist": "陈默",
        "supporting_cast": null,
        "relationship_web": "旧案纠葛"
    }))
    .unwrap();
    assert!(bundle.supporting_cast.is_empty());

    let outline: StoryOutline = serde_json::from_value(json!({
        "logline": "一通来电",
        "act_structure": "三幕",
        "chapter_beats": null
    }))
    .unwrap();
    assert!(outline.chapter_beats.is_empty());

    let beat_base = json!({
        "chapter_number": "2",
        "title": "第二章",
        "objective": "推进",
        "conflict": "阻挠",
        "ending_hook": "反转"
    });
    let b1: ChapterBeat = serde_json::from_value(beat_base.clone()).unwrap();
    assert_eq!(b1.chapter_number, 2);

    let mut b_float = beat_base.clone();
    b_float["chapter_number"] = json!(2.0);
    assert_eq!(
        serde_json::from_value::<ChapterBeat>(b_float)
            .unwrap()
            .chapter_number,
        2
    );

    for bad in [
        json!(null),
        json!(1.5),
        json!("1.5"),
        json!(-1),
        json!("-2"),
    ] {
        let mut v = beat_base.clone();
        v["chapter_number"] = bad.clone();
        assert!(
            serde_json::from_value::<ChapterBeat>(v).is_err(),
            "expected ChapterBeat::chapter_number to reject {bad}"
        );
    }
}

#[test]
fn test_prompts_alignment_pov_deep_continuation_and_editor_label() {
    assert_eq!(
        format_recent_summaries(&["s1".to_string(), "s2".to_string()], 0),
        "No prior chapters yet."
    );

    // Null in chapter_summaries preserves Chapter 3 index alignment.
    let existing = json!({
        "story_title": "索引测试",
        "chapters": ["第一章正文", "第二章回退正文", "第三章正文"],
        "chapter_summaries": ["s1", null, "s3"]
    })
    .as_object()
    .unwrap()
    .clone();
    let cont_prompt = build_continuation_context_prompt(&existing, 1);
    assert!(cont_prompt.contains("--- 第 1 章 ---\ns1"));
    assert!(cont_prompt.contains("--- 第 2 章 ---\n第二章回退正文"));
    assert!(cont_prompt.contains("--- 第 3 章 ---\ns3"));
    assert!(!cont_prompt.contains("--- 第 2 章 ---\ns3"));

    // Distinct 1st-person vs 3rd-person style profiles with no cross-leakage.
    let first_profile = extract_style_profile("我推开窗，听见雨点打在屋檐上。我低头看着手里的信。");
    assert!(first_profile.contains("First-person narrative"));
    assert!(!first_profile.contains("Third-person narrative"));

    let third_profile = extract_style_profile("他推开窗，看见街灯在雾里摇晃。她沉默地收起了钥匙。");
    assert!(third_profile.contains("Third-person narrative"));
    assert!(!third_profile.contains("First-person narrative"));

    // Deep mode continuation preserves story_bible, character_sheets, and actual_chapter_number.
    let mut cfg = StoryConfig::from_env();
    cfg.workflow_mode = "deep".to_string();
    cfg.normalize();
    let raw_style = "  \r\n保留原样的风格样段\r\n\r\n".to_string() + &"字".repeat(1300);
    let long_closing = format!("前文铺垫{}", "尾".repeat(520));
    let ctx = ContinuationContext {
        chapters: vec!["c1".to_string(), long_closing.clone()],
        chapter_summaries: vec!["s1".to_string(), "s2".to_string()],
        story_title: "长篇续写".to_string(),
        story_bible: "既有规则：灯塔午夜禁行。".to_string(),
        character_sheets: "既有角色：林川是接线员。".to_string(),
        continuity_notes: "未解悬念：蓝钥匙。".to_string(),
        style_reference: raw_style.clone(),
        ..Default::default()
    };
    let mut state = create_initial_state("继续写三章", 3, 1500, "", Some(&ctx));
    assert_eq!(state.style_reference, raw_style);
    assert_eq!(state.prior_closing_excerpt.chars().count(), 500);

    // Explicit prior_closing_excerpt is also capped at 500 chars.
    let explicit_ctx = ContinuationContext {
        prior_chapter_count: 2,
        prior_closing_excerpt: format!("开头{}", "钩".repeat(600)),
        ..Default::default()
    };
    let explicit_state = create_initial_state("继续", 1, 1500, "", Some(&explicit_ctx));
    assert_eq!(explicit_state.prior_closing_excerpt.chars().count(), 500);

    state.current_chapter_index = 2;
    state.current_chapter_draft = "第四章草稿。".to_string();
    assert!(worldbuilder_prompt(&state, &cfg).contains("既有规则：灯塔午夜禁行。"));
    assert!(character_prompt(&state, &cfg).contains("既有角色：林川是接线员。"));

    let op = outline_prompt(&state, &cfg);
    assert!(op.contains("既有规则：灯塔午夜禁行。"));
    assert!(op.contains("既有角色：林川是接线员。"));
    assert!(op.contains("Chapters 3 through 5"));

    let rp = reviewer_prompt(&state, &cfg);
    assert!(rp.contains("既有规则：灯塔午夜禁行。"));
    assert!(rp.contains("既有角色：林川是接线员。"));
    assert!(rp.contains("Current chapter: 4 of 5"));

    let sp = showrunner_prompt(&state, &cfg);
    assert!(sp.contains("Current chapter: 4 of 5"));

    assert!(editor_prompt("文本", "polish", "", "").contains("润色"));
    assert!(editor_prompt("文本", "expand", "", "").contains("扩写"));
    assert!(editor_prompt("文本", "compress", "", "").contains("精简"));
    assert!(editor_prompt("文本", "rewrite", "", "").contains("改写"));
}

enum MockStructuredBehavior {
    HttpErr(&'static str),
    LlmErr(&'static str),
    ConfigErr(&'static str),
    StructuredErr(&'static str),
    BadSchema,
}

struct FailingMockModel {
    behavior: MockStructuredBehavior,
    fallback_text: String,
    structured_calls: AtomicUsize,
    generate_calls: AtomicUsize,
}

impl FailingMockModel {
    fn new(behavior: MockStructuredBehavior, fallback_text: &str) -> Self {
        Self {
            behavior,
            fallback_text: fallback_text.to_string(),
            structured_calls: AtomicUsize::new(0),
            generate_calls: AtomicUsize::new(0),
        }
    }
}

#[async_trait]
impl ChatModel for FailingMockModel {
    async fn generate(&self, _system_prompt: &str, _user_prompt: &str) -> AppResult<String> {
        self.generate_calls.fetch_add(1, Ordering::SeqCst);
        Ok(self.fallback_text.clone())
    }

    async fn generate_structured_json(
        &self,
        _system_prompt: &str,
        _user_prompt: &str,
        _schema_name: &str,
        _schema: &Value,
    ) -> AppResult<Value> {
        self.structured_calls.fetch_add(1, Ordering::SeqCst);
        match self.behavior {
            MockStructuredBehavior::HttpErr(m) => Err(AppError::Http(m.to_string())),
            MockStructuredBehavior::LlmErr(m) => Err(AppError::Llm(m.to_string())),
            MockStructuredBehavior::ConfigErr(m) => Err(AppError::Config(m.to_string())),
            MockStructuredBehavior::StructuredErr(m) => {
                Err(AppError::StructuredOutput(m.to_string()))
            }
            MockStructuredBehavior::BadSchema => Ok(json!({ "unexpected": 123 })),
        }
    }
}

#[tokio::test]
async fn test_structured_fallback_propagation_and_empty_editor_error() {
    let cfg = StoryConfig::from_env();

    // Fatal errors propagate immediately with NO plain-text fallback (calls == 1).
    type ErrPredicate = fn(&AppError) -> bool;
    let cases: [(MockStructuredBehavior, ErrPredicate); 3] = [
        (MockStructuredBehavior::HttpErr("conn refused"), |e| {
            matches!(e, AppError::Http(_))
        }),
        (MockStructuredBehavior::LlmErr("401 unauthorized"), |e| {
            matches!(e, AppError::Llm(_))
        }),
        (MockStructuredBehavior::ConfigErr("bad key"), |e| {
            matches!(e, AppError::Config(_))
        }),
    ];
    for (behavior, check) in cases {
        let model = Arc::new(FailingMockModel::new(behavior, "should not be called"));
        let roles = RoleAgents::new(model.clone(), model.clone(), cfg.clone());
        let mut state = create_initial_state("测试", 1, 1500, "", None);
        let role_err = roles.run_role("Planner", &mut state).await.unwrap_err();
        assert!(check(&role_err));
        assert_eq!(model.structured_calls.load(Ordering::SeqCst), 1);
        assert_eq!(model.generate_calls.load(Ordering::SeqCst), 0);

        let editor = StoryEditor::new(model.clone());
        let edit_err = editor.edit("原文", "polish", "", "").await.unwrap_err();
        assert!(check(&edit_err));
        assert_eq!(model.structured_calls.load(Ordering::SeqCst), 2);
        assert_eq!(model.generate_calls.load(Ordering::SeqCst), 0);
    }

    // StructuredOutput and serde mismatch DO fall back (structured=1, generate=1).
    for behavior in [
        MockStructuredBehavior::StructuredErr("not json"),
        MockStructuredBehavior::BadSchema,
    ] {
        let role_model = Arc::new(FailingMockModel::new(behavior, "备用标题\n备用简介"));
        let roles = RoleAgents::new(role_model.clone(), role_model.clone(), cfg.clone());
        let mut state = create_initial_state("测试", 1, 1500, "", None);
        roles.run_role("Planner", &mut state).await.unwrap();
        assert_eq!(role_model.structured_calls.load(Ordering::SeqCst), 1);
        assert_eq!(role_model.generate_calls.load(Ordering::SeqCst), 1);
        assert_eq!(state.story_title, "备用标题");
    }

    for behavior in [
        MockStructuredBehavior::StructuredErr("not json"),
        MockStructuredBehavior::BadSchema,
    ] {
        let edit_model = Arc::new(FailingMockModel::new(behavior, "润色后的备用正文"));
        let editor = StoryEditor::new(edit_model.clone());
        let res = editor.edit("原文", "polish", "", "").await.unwrap();
        assert_eq!(res.edited_text, "润色后的备用正文");
        assert_eq!(edit_model.structured_calls.load(Ordering::SeqCst), 1);
        assert_eq!(edit_model.generate_calls.load(Ordering::SeqCst), 1);
    }

    // Empty / whitespace fallback in StoryEditor returns Err.
    let empty_model = Arc::new(FailingMockModel::new(
        MockStructuredBehavior::StructuredErr("parse failed"),
        "   \n\t  ",
    ));
    let editor = StoryEditor::new(empty_model);
    let err = editor.edit("原文", "polish", "", "").await.unwrap_err();
    assert!(matches!(err, AppError::Workflow(_)));
}

struct CancelImmediatelySink;

#[async_trait]
impl EventSink for CancelImmediatelySink {
    async fn on_event(&self, _event: WorkflowEvent) -> bool {
        false
    }
}

#[tokio::test]
async fn test_workflow_returns_cancelled_when_sink_returns_false() {
    let mut cfg = StoryConfig::from_env();
    cfg.workflow_mode = "quick".to_string();
    cfg.normalize();

    let model = Arc::new(RecordingMockModel::new(false));
    let workflow = StoryWorkflow::new(model.clone(), model.clone(), cfg);
    let err = workflow
        .run_with_sink("取消测试", Some(2), None, &CancelImmediatelySink)
        .await
        .unwrap_err();
    assert!(matches!(err, AppError::Cancelled));
}

struct EnvGuard {
    key: &'static str,
    prev: Option<String>,
}

impl EnvGuard {
    fn set(key: &'static str, value: &str) -> Self {
        let prev = std::env::var(key).ok();
        std::env::set_var(key, value);
        Self { key, prev }
    }
}

impl Drop for EnvGuard {
    fn drop(&mut self) {
        if let Some(ref val) = self.prev {
            std::env::set_var(self.key, val);
        } else {
            std::env::remove_var(self.key);
        }
    }
}

#[derive(Clone)]
struct CapturedReq {
    path: String,
    query: Option<String>,
    headers: HeaderMap,
    body: Value,
}

type MockResponder = dyn Fn(usize, &CapturedReq) -> (StatusCode, Value) + Send + Sync;

#[derive(Clone)]
struct MockLlmState {
    requests: Arc<Mutex<Vec<CapturedReq>>>,
    responder: Arc<MockResponder>,
}

async fn mock_llm_handler(
    State(state): State<MockLlmState>,
    uri: Uri,
    headers: HeaderMap,
    Json(body): Json<Value>,
) -> Response {
    let captured = CapturedReq {
        path: uri.path().to_string(),
        query: uri.query().map(|q| q.to_string()),
        headers,
        body,
    };
    let idx = {
        let mut reqs = state.requests.lock().unwrap();
        let idx = reqs.len();
        reqs.push(captured.clone());
        idx
    };
    let (status, resp_body) = (state.responder)(idx, &captured);
    (status, Json(resp_body)).into_response()
}

async fn spawn_mock_llm(
    responder: impl Fn(usize, &CapturedReq) -> (StatusCode, Value) + Send + Sync + 'static,
) -> (String, Arc<Mutex<Vec<CapturedReq>>>) {
    let requests = Arc::new(Mutex::new(Vec::new()));
    let state = MockLlmState {
        requests: Arc::clone(&requests),
        responder: Arc::new(responder),
    };
    let app = Router::new().fallback(mock_llm_handler).with_state(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    (format!("http://{addr}"), requests)
}

#[tokio::test]
async fn test_llm_http_contracts_gemini_openai_anthropic() {
    let _g_key = EnvGuard::set("GOOGLE_API_KEY", "SUPER_SECRET_GEMINI_KEY_123");
    let _d_key = EnvGuard::set("DEEPSEEK_API_KEY", "SUPER_SECRET_DEEPSEEK_KEY_456");
    let _a_key = EnvGuard::set("ANTHROPIC_API_KEY", "SUPER_SECRET_ANTHROPIC_KEY_789");

    // --- Gemini ---
    let (gemini_url, gemini_reqs) = spawn_mock_llm(|idx, _| match idx {
        0 => (
            StatusCode::OK,
            json!({
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            { "thought": true, "text": "INTERNAL_THOUGHT" },
                            { "text": "FINAL_GEMINI_TEXT" }
                        ]
                    }
                }]
            }),
        ),
        1 => (
            StatusCode::OK,
            json!({ "promptFeedback": { "blockReason": "SAFETY" } }),
        ),
        _ => (
            StatusCode::OK,
            json!({
                "candidates": [{
                    "finishReason": "MAX_TOKENS",
                    "content": { "parts": [{ "text": "partial" }] }
                }]
            }),
        ),
    })
    .await;

    let gemini = create_chat_model(
        "google",
        "models/gemini-2.5-flash",
        Some(&gemini_url),
        ModelOptions::default(),
    )
    .unwrap();
    let out = gemini.generate("sys", "user").await.unwrap();
    assert_eq!(out, "FINAL_GEMINI_TEXT");

    {
        let reqs = gemini_reqs.lock().unwrap();
        assert_eq!(reqs[0].path, "/models/gemini-2.5-flash:generateContent");
        assert!(reqs[0]
            .query
            .as_deref()
            .map(|q| !q.contains("key="))
            .unwrap_or(true));
        assert_eq!(
            reqs[0]
                .headers
                .get("x-goog-api-key")
                .and_then(|v| v.to_str().ok()),
            Some("SUPER_SECRET_GEMINI_KEY_123")
        );
    }

    let safety_err = gemini.generate("sys", "user").await.unwrap_err();
    assert!(matches!(safety_err, AppError::Llm(ref m) if m.contains("SAFETY")));

    let max_tok_err = gemini.generate("sys", "user").await.unwrap_err();
    assert!(matches!(max_tok_err, AppError::Llm(ref m) if m.contains("MAX_TOKENS")));

    // Refused connection error must not leak API key.
    let dead_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let dead_addr = dead_listener.local_addr().unwrap();
    drop(dead_listener);
    let dead_gemini = create_chat_model(
        "google",
        "gemini-2.5-flash",
        Some(&format!("http://{dead_addr}")),
        ModelOptions::default(),
    )
    .unwrap();
    let conn_err = dead_gemini.generate("sys", "user").await.unwrap_err();
    assert!(!conn_err.to_string().contains("SUPER_SECRET_GEMINI_KEY_123"));

    // --- OpenAI-compatible (deepseek) ---
    let (retry_url, retry_reqs) = spawn_mock_llm(|idx, _| {
        if idx == 0 {
            (
                StatusCode::BAD_REQUEST,
                json!({ "error": { "message": "response_format is not supported" } }),
            )
        } else {
            (
                StatusCode::OK,
                json!({
                    "choices": [{
                        "finish_reason": "stop",
                        "message": { "content": "{\"ok\": true}" }
                    }]
                }),
            )
        }
    })
    .await;

    let ds_retry = create_chat_model(
        "deepseek",
        "deepseek-chat",
        Some(&retry_url),
        ModelOptions {
            thinking_enabled: false,
            reasoning_effort: Some("   ".to_string()),
        },
    )
    .unwrap();
    let val = ds_retry
        .generate_structured_json("sys", "user", "Test", &json!({"type": "object"}))
        .await
        .unwrap();
    assert_eq!(val["ok"], true);
    {
        let reqs = retry_reqs.lock().unwrap();
        assert_eq!(reqs.len(), 2);
        assert!(reqs[0].body.get("response_format").is_some());
        assert!(reqs[0].body.get("reasoning_effort").is_none());
        assert!(reqs[1].body.get("response_format").is_none());
        assert!(reqs[1].body.get("reasoning_effort").is_none());
    }

    for status in [StatusCode::UNAUTHORIZED, StatusCode::TOO_MANY_REQUESTS] {
        let (no_retry_url, no_retry_reqs) = spawn_mock_llm(move |_, _| {
            (status, json!({ "error": { "message": "response_format" } }))
        })
        .await;
        let ds_no_retry = create_chat_model(
            "deepseek",
            "deepseek-chat",
            Some(&no_retry_url),
            ModelOptions::default(),
        )
        .unwrap();
        assert!(ds_no_retry
            .generate_structured_json("sys", "user", "Test", &json!({"type": "object"}))
            .await
            .is_err());
        assert_eq!(no_retry_reqs.lock().unwrap().len(), 1);
    }

    // --- Anthropic ---
    let (anth_url, anth_reqs) = spawn_mock_llm(|idx, _| {
        if idx == 0 {
            (
                StatusCode::OK,
                json!({
                    "stop_reason": "tool_use",
                    "content": [{
                        "type": "tool_use",
                        "input": { "verdict": "Approve" }
                    }]
                }),
            )
        } else {
            (
                StatusCode::OK,
                json!({
                    "stop_reason": "max_tokens",
                    "content": [{ "type": "text", "text": "truncated" }]
                }),
            )
        }
    })
    .await;

    let anth = create_chat_model(
        "anthropic",
        "claude-sonnet-4-5",
        Some(&format!("{anth_url}/v1")),
        ModelOptions::default(),
    )
    .unwrap();
    let schema = json!({
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "properties": { "verdict": { "$ref": "#/definitions/V" } },
        "definitions": { "V": { "type": "string" } }
    });
    let anth_val = anth
        .generate_structured_json("sys", "user", "Review", &schema)
        .await
        .unwrap();
    assert_eq!(anth_val["verdict"], "Approve");
    {
        let reqs = anth_reqs.lock().unwrap();
        assert_eq!(reqs[0].path, "/v1/messages");
        let input_schema = &reqs[0].body["tools"][0]["input_schema"];
        assert!(input_schema.get("$schema").is_none());
        assert!(input_schema.get("definitions").is_none());
        assert!(!input_schema.to_string().contains("\"$ref\""));
    }

    let anth_trunc = anth.generate("sys", "user").await.unwrap_err();
    assert!(matches!(anth_trunc, AppError::Llm(ref m) if m.contains("max_tokens")));
}
