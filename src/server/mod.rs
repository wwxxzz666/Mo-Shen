//! Axum HTTP/SSE server wiring and injectable workflow/model factory.

pub mod handlers;
pub mod task;

use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;

use axum::extract::DefaultBodyLimit;
use axum::http::{Method, StatusCode, Uri};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::Router;
use tokio::net::TcpListener;
use tower_http::cors::{Any, CorsLayer};

use crate::config::{RequestOverrides, StoryConfig};
use crate::error::AppResult;
use crate::llm::{create_chat_model, DynChatModel, ModelOptions};
use crate::orchestration::workflow::{StoryRunner, StoryWorkflow};

use self::task::StoryTaskRegistry;

pub trait RuntimeFactory: Send + Sync {
    fn create_runner(
        &self,
        base_config: &StoryConfig,
        overrides: &RequestOverrides,
    ) -> AppResult<Arc<dyn StoryRunner>>;

    fn create_quick_model(
        &self,
        base_config: &StoryConfig,
        overrides: &RequestOverrides,
    ) -> AppResult<DynChatModel>;
}

pub struct DefaultRuntimeFactory;

impl RuntimeFactory for DefaultRuntimeFactory {
    fn create_runner(
        &self,
        base_config: &StoryConfig,
        overrides: &RequestOverrides,
    ) -> AppResult<Arc<dyn StoryRunner>> {
        let mut cfg = base_config.clone();
        cfg.apply_overrides(overrides);
        let workflow = StoryWorkflow::from_config(cfg)?;
        Ok(Arc::new(workflow))
    }

    fn create_quick_model(
        &self,
        base_config: &StoryConfig,
        overrides: &RequestOverrides,
    ) -> AppResult<DynChatModel> {
        let mut cfg = base_config.clone();
        cfg.apply_overrides(overrides);
        let options = ModelOptions {
            thinking_enabled: cfg.deepseek_thinking_enabled,
            reasoning_effort: cfg.deepseek_reasoning_effort.clone(),
        };
        create_chat_model(
            &cfg.llm_provider,
            &cfg.quick_think_llm,
            cfg.backend_url.as_deref(),
            options,
        )
    }
}

pub struct AppState {
    pub base_config: StoryConfig,
    pub results_dir: PathBuf,
    pub h5_dir: Option<PathBuf>,
    pub task_registry: Arc<StoryTaskRegistry>,
    pub factory: Arc<dyn RuntimeFactory>,
}

const MAX_REQUEST_BODY_BYTES: usize = 32 * 1024 * 1024;

async fn handle_fallback(uri: Uri) -> Response {
    if uri.path().starts_with("/api/") {
        handlers::not_found_json()
    } else {
        (StatusCode::NOT_FOUND, "Not Found").into_response()
    }
}

pub fn create_router(state: Arc<AppState>) -> Router {
    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods([
            Method::GET,
            Method::POST,
            Method::PATCH,
            Method::DELETE,
            Method::OPTIONS,
        ])
        .allow_headers(Any);

    Router::new()
        .route("/health", get(handlers::health))
        .route("/api/storyagents/stories", get(handlers::get_stories))
        .route("/api/storyagents/stories/", get(handlers::get_stories))
        .route(
            "/api/storyagents/stories/{id}",
            get(handlers::get_story)
                .patch(handlers::patch_story)
                .delete(handlers::delete_story),
        )
        .route("/api/storyagents/tasks", post(handlers::create_task))
        .route(
            "/api/storyagents/tasks/{id}",
            get(handlers::get_task).post(handlers::control_task_default),
        )
        .route(
            "/api/storyagents/tasks/{id}/",
            get(handlers::get_task).post(handlers::control_task_default),
        )
        .route(
            "/api/storyagents/tasks/{id}/{action}",
            post(handlers::control_task_action),
        )
        .route("/api/storyagents/draft", post(handlers::handle_draft))
        .route(
            "/api/storyagents/draft/stream",
            post(handlers::handle_draft_stream),
        )
        .route("/api/storyagents/preview", post(handlers::handle_preview))
        .route("/api/storyagents/edit", post(handlers::handle_edit))
        .route("/api/storyagents/continue", post(handlers::handle_continue))
        .route("/", get(handlers::serve_h5_index))
        .route("/h5", get(handlers::serve_h5_index))
        .route("/h5/", get(handlers::serve_h5_index))
        .route("/h5/{*path}", get(handlers::serve_h5_path))
        .fallback(handle_fallback)
        .layer(DefaultBodyLimit::max(MAX_REQUEST_BODY_BYTES))
        .layer(cors)
        .with_state(state)
}

pub async fn serve(
    host: &str,
    port: u16,
    base_config: StoryConfig,
    h5_dir: Option<PathBuf>,
) -> AppResult<()> {
    let results_dir = base_config.results_dir.clone();
    let state = Arc::new(AppState {
        base_config,
        results_dir,
        h5_dir,
        task_registry: Arc::new(StoryTaskRegistry::new()),
        factory: Arc::new(DefaultRuntimeFactory),
    });

    let app = create_router(state);
    let addr: SocketAddr = format!("{host}:{port}")
        .parse()
        .map_err(|e| crate::error::AppError::Config(format!("Invalid bind address: {e}")))?;
    let listener = TcpListener::bind(addr).await?;

    println!("StoryAgents (Rust) server running at http://{host}:{port}");
    println!("H5 UI: http://{host}:{port}/h5/");
    println!("Draft API: http://{host}:{port}/api/storyagents/draft");

    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await
        .map_err(crate::error::AppError::from)
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
}
