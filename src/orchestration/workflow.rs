//! Sequential multi-agent fiction workflow with revision loop and chapter loop.

use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::config::StoryConfig;
use crate::error::{AppError, AppResult};
use crate::formatting::validate_completed_story;
use crate::llm::{create_chat_model, DynChatModel, ModelOptions};

use super::roles::RoleAgents;
use super::routing::StoryConditionalLogic;
use super::state::{create_initial_state, ContinuationContext, StoryState};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkflowEvent {
    pub event: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub data: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    #[serde(rename = "type", skip_serializing_if = "Option::is_none")]
    pub error_type: Option<String>,
}

impl WorkflowEvent {
    pub fn node_complete(
        node: &str,
        state: &StoryState,
        target_chapters: usize,
        workflow_mode: &str,
    ) -> Self {
        let data = json!({
            "node": node,
            "story_title": state.story_title,
            "story_brief": state.story_brief,
            "story_bible": state.story_bible,
            "character_sheets": state.character_sheets,
            "plot_outline": state.plot_outline,
            "current_chapter_index": state.current_chapter_index,
            "current_chapter_draft": state.current_chapter_draft,
            "chapters": state.chapters,
            "chapter_summaries": state.chapter_summaries,
            "continuity_notes": state.continuity_notes,
            "showrunner_status": state.showrunner_status,
            "reviewer_verdict": state.reviewer_verdict,
            "revision_count": state.revision_count,
            "showrunner_note": state.showrunner_note,
            "final_manuscript": state.final_manuscript,
            "target_chapters": target_chapters,
            "target_chapter_length": state.target_chapter_length,
            "style_reference": state.style_reference,
            "workflow_mode": workflow_mode,
        });
        Self {
            event: "node_complete".to_string(),
            data: Some(data),
            error: None,
            error_type: None,
        }
    }

    pub fn story_complete(state: &StoryState, target_chapters: usize) -> Self {
        let data = json!({
            "target_chapters": target_chapters,
            "target_chapter_length": state.target_chapter_length,
            "story_title": state.story_title,
            "final_manuscript": state.final_manuscript,
            "chapters": state.chapters,
            "showrunner_status": state.showrunner_status,
        });
        Self {
            event: "story_complete".to_string(),
            data: Some(data),
            error: None,
            error_type: None,
        }
    }

    pub fn story_saved(
        story_id: &str,
        workflow_mode: &str,
        chapters: usize,
        updated_at: Option<&str>,
    ) -> Self {
        let mut data = json!({
            "story_id": story_id,
            "workflow_mode": workflow_mode,
            "chapters": chapters,
        });
        if let Some(ts) = updated_at {
            data["_updated_at"] = json!(ts);
        }
        Self {
            event: "story_saved".to_string(),
            data: Some(data),
            error: None,
            error_type: None,
        }
    }

    pub fn error_event(err: &AppError) -> Self {
        Self {
            event: "error".to_string(),
            data: None,
            error: Some(err.to_string()),
            error_type: Some(err.type_name().to_string()),
        }
    }
}

/// Sink receiving workflow events synchronously between agent steps.
/// Returning `false` stops the workflow cleanly (e.g. client disconnect).
/// Implementations may await pause/outline-approval gates inside `on_event`.
#[async_trait]
pub trait EventSink: Send + Sync {
    async fn on_event(&self, event: WorkflowEvent) -> bool;
}

struct NoopSink;

#[async_trait]
impl EventSink for NoopSink {
    async fn on_event(&self, _event: WorkflowEvent) -> bool {
        true
    }
}

#[async_trait]
pub trait StoryRunner: Send + Sync {
    async fn generate_story(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
    ) -> AppResult<(StoryState, String)>;

    async fn generate_story_stream(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
        sink: &dyn EventSink,
    ) -> AppResult<StoryState>;
}

pub struct StoryWorkflow {
    config: StoryConfig,
    include_worldbuilding: bool,
    include_continuity_review: bool,
    logic: StoryConditionalLogic,
    roles: RoleAgents,
}

impl StoryWorkflow {
    pub fn from_config(config: StoryConfig) -> AppResult<Self> {
        let options = ModelOptions {
            thinking_enabled: config.deepseek_thinking_enabled,
            reasoning_effort: config.deepseek_reasoning_effort.clone(),
        };
        let deep_model = create_chat_model(
            &config.llm_provider,
            &config.deep_think_llm,
            config.backend_url.as_deref(),
            options.clone(),
        )?;
        let quick_model = create_chat_model(
            &config.llm_provider,
            &config.quick_think_llm,
            config.backend_url.as_deref(),
            options,
        )?;
        Ok(Self::new(deep_model, quick_model, config))
    }

    pub fn new(
        deep_model: DynChatModel,
        quick_model: DynChatModel,
        mut config: StoryConfig,
    ) -> Self {
        config.normalize();
        let include_worldbuilding = matches!(config.workflow_mode.as_str(), "standard" | "deep");
        let include_continuity_review = config.workflow_mode == "deep";
        let logic = StoryConditionalLogic::new(config.max_revision_rounds);
        let roles = RoleAgents::new(deep_model, quick_model, config.clone());
        Self {
            config,
            include_worldbuilding,
            include_continuity_review,
            logic,
            roles,
        }
    }

    fn required_step_budget(&self, target_chapters: usize) -> usize {
        let setup_steps = 2 + if self.include_worldbuilding { 2 } else { 0 };
        let per_chapter = if self.include_continuity_review {
            (2 * self.logic.max_revision_rounds) + 1
        } else {
            2
        };
        setup_steps + target_chapters.max(1) * per_chapter
    }

    pub async fn run(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
        continuation_context: Option<&ContinuationContext>,
    ) -> AppResult<(StoryState, String)> {
        let state = self
            .run_with_sink(
                user_request,
                target_chapters,
                continuation_context,
                &NoopSink,
            )
            .await?;
        let manuscript = state.final_manuscript.clone();
        Ok((state, manuscript))
    }

    pub async fn run_with_sink(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
        continuation_context: Option<&ContinuationContext>,
        sink: &dyn EventSink,
    ) -> AppResult<StoryState> {
        let chapter_count = target_chapters
            .unwrap_or(self.config.target_chapters)
            .max(1);
        let effective_continuation =
            continuation_context.or(self.config.continuation_context.as_ref());

        let mut state = create_initial_state(
            user_request,
            chapter_count,
            self.config.target_chapter_length,
            &self.config.style_reference,
            effective_continuation,
        );

        let max_steps = self
            .config
            .max_recur_limit
            .max(self.required_step_budget(chapter_count));
        let mut steps = 0usize;

        macro_rules! run_and_emit {
            ($role:expr) => {{
                steps += 1;
                if steps > max_steps {
                    return Err(AppError::Workflow(format!(
                        "Story workflow exceeded max steps ({max_steps})."
                    )));
                }
                self.roles.run_role($role, &mut state).await?;
                let ev = WorkflowEvent::node_complete(
                    $role,
                    &state,
                    chapter_count,
                    &self.config.workflow_mode,
                );
                if !sink.on_event(ev).await {
                    return Err(AppError::Cancelled);
                }
            }};
        }

        // Planning phase
        run_and_emit!("Planner");

        if self.include_worldbuilding {
            run_and_emit!("Worldbuilder");
            run_and_emit!("Character Designer");
        }

        run_and_emit!("Outline Agent");

        // Chapter loop with optional continuity revision
        loop {
            run_and_emit!("Chapter Writer");

            if self.include_continuity_review {
                run_and_emit!("Continuity Reviewer");
                if self.logic.after_reviewer(&state) == "Chapter Writer" {
                    continue;
                }
            }

            run_and_emit!("Showrunner");

            if self.logic.after_showrunner(&state) == "Chapter Writer" {
                continue;
            }
            break;
        }

        validate_completed_story(&state, chapter_count)?;

        let _ = sink
            .on_event(WorkflowEvent::story_complete(&state, chapter_count))
            .await;

        Ok(state)
    }
}

#[async_trait]
impl StoryRunner for StoryWorkflow {
    async fn generate_story(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
    ) -> AppResult<(StoryState, String)> {
        self.run(user_request, target_chapters, None).await
    }

    async fn generate_story_stream(
        &self,
        user_request: &str,
        target_chapters: Option<usize>,
        sink: &dyn EventSink,
    ) -> AppResult<StoryState> {
        self.run_with_sink(user_request, target_chapters, None, sink)
            .await
    }
}
