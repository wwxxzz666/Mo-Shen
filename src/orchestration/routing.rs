//! Conditional routing rules between Reviewer, Writer, and Showrunner.

use super::state::StoryState;

#[derive(Debug, Clone, Copy)]
pub struct StoryConditionalLogic {
    pub max_revision_rounds: usize,
}

impl StoryConditionalLogic {
    pub fn new(max_revision_rounds: usize) -> Self {
        Self {
            max_revision_rounds,
        }
    }

    pub fn after_reviewer(&self, state: &StoryState) -> &'static str {
        if state.reviewer_verdict == "Revise" && state.revision_count < self.max_revision_rounds {
            "Chapter Writer"
        } else {
            "Showrunner"
        }
    }

    pub fn after_showrunner(&self, state: &StoryState) -> &'static str {
        if state.showrunner_status == "Continue" && state.chapters.len() < state.target_chapters {
            "Chapter Writer"
        } else {
            "__end__"
        }
    }
}
