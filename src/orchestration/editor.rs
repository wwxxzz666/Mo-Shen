//! Local prose editor for rewrite / expand / compress / polish operations.

use crate::error::{AppError, AppResult};
use crate::llm::{schema_for_inline, DynChatModel};
use crate::prompts::{editor_prompt, role_system_prompt};
use crate::schemas::EditResult;

pub const VALID_EDIT_ACTIONS: [&str; 4] = ["rewrite", "expand", "compress", "polish"];

pub struct StoryEditor {
    model: DynChatModel,
}

impl StoryEditor {
    pub fn new(model: DynChatModel) -> Self {
        Self { model }
    }

    pub async fn edit(
        &self,
        text: &str,
        action: &str,
        context: &str,
        instruction: &str,
    ) -> AppResult<EditResult> {
        if !VALID_EDIT_ACTIONS.contains(&action) {
            return Err(AppError::Validation(format!(
                "Invalid action. Must be one of: {}",
                VALID_EDIT_ACTIONS.join(", ")
            )));
        }

        let prompt = editor_prompt(text, action, context, instruction);
        let system_prompt = role_system_prompt("Editor");
        let schema = schema_for_inline::<EditResult>()?;

        let fallback = |content: String| -> AppResult<EditResult> {
            if content.trim().is_empty() {
                return Err(AppError::Workflow(
                    "Editor fallback returned empty text.".to_string(),
                ));
            }
            Ok(EditResult {
                edited_text: content,
                changes_summary: format!("已完成{action}操作。"),
            })
        };

        match self
            .model
            .generate_structured_json(system_prompt, &prompt, "EditResult", &schema)
            .await
        {
            Ok(val) => match serde_json::from_value::<EditResult>(val) {
                Ok(mut res) => {
                    if res.changes_summary.trim().is_empty() {
                        res.changes_summary = format!("已完成{action}操作。");
                    }
                    Ok(res)
                }
                Err(_) => {
                    let content = self.model.generate(system_prompt, &prompt).await?;
                    fallback(content)
                }
            },
            Err(AppError::StructuredOutput(_)) => {
                let content = self.model.generate(system_prompt, &prompt).await?;
                fallback(content)
            }
            Err(err) => Err(err),
        }
    }
}
