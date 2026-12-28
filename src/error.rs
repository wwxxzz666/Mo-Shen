use thiserror::Error;

#[derive(Debug, Error)]
pub enum AppError {
    #[error("{0}")]
    Validation(String),

    #[error("{0}")]
    NotFound(String),

    #[error("{message}")]
    Conflict {
        message: String,
        code: String,
        current_updated_at: Option<String>,
        current_chapter_count: Option<usize>,
    },

    #[error("{0}")]
    Config(String),

    #[error("{0}")]
    Llm(String),

    #[error("{0}")]
    Workflow(String),

    #[error("Workflow cancelled")]
    Cancelled,

    #[error("{0}")]
    StructuredOutput(String),

    #[error("IO error: {0}")]
    Io(#[from] std::io::Error),

    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),

    #[error("HTTP client error: {0}")]
    Http(String),
}

impl From<reqwest::Error> for AppError {
    fn from(err: reqwest::Error) -> Self {
        AppError::Http(err.without_url().to_string())
    }
}

impl AppError {
    pub fn type_name(&self) -> &'static str {
        match self {
            AppError::Validation(_) => "ValueError",
            AppError::NotFound(_) => "NotFoundError",
            AppError::Conflict { .. } => "ConflictError",
            AppError::Config(_) => "ValueError",
            AppError::Llm(_) => "LlmError",
            AppError::Workflow(_) => "RuntimeError",
            AppError::Cancelled => "CancelledError",
            AppError::StructuredOutput(_) => "ValueError",
            AppError::Io(_) => "IOError",
            AppError::Json(_) => "JSONDecodeError",
            AppError::Http(_) => "RequestException",
        }
    }
}

pub type AppResult<T> = Result<T, AppError>;
