use std::fs;
use std::path::PathBuf;

use clap::{Parser, Subcommand};

use storyagents::config::{normalize_target_chapter_length, normalize_workflow_mode, StoryConfig};
use storyagents::orchestration::workflow::StoryWorkflow;

#[derive(Parser, Debug)]
#[command(
    name = "storyagents",
    version,
    about = "StoryAgents (Mo-Shen) CLI: multi-agent fiction drafting assistant in Rust"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand, Debug)]
enum Commands {
    /// Generate a story directly from the command line.
    Draft {
        /// Story request or concept.
        #[arg(short = 'p', long)]
        prompt: String,

        /// Target chapter count for this run (1-12).
        #[arg(short = 'c', long, value_parser = clap::value_parser!(u64).range(1..=12))]
        chapters: Option<u64>,

        /// Target length for each chapter (words in English; characters otherwise).
        #[arg(long = "chapter-length", value_parser = clap::value_parser!(u64).range(300..=5000))]
        chapter_length: Option<u64>,

        /// Override the configured LLM provider.
        #[arg(long)]
        provider: Option<String>,

        /// Override the planning/showrunner model.
        #[arg(long = "deep-model")]
        deep_model: Option<String>,

        /// Override the drafting/review model.
        #[arg(long = "quick-model")]
        quick_model: Option<String>,

        /// Workflow mode: quick, standard, or deep.
        #[arg(long = "mode")]
        workflow_mode: Option<String>,

        /// Optional output language override.
        #[arg(long = "output-language")]
        output_language: Option<String>,

        /// Optional file path to save the generated manuscript.
        #[arg(short = 'o', long)]
        output: Option<PathBuf>,
    },

    /// Start the HTTP/SSE backend and H5 web studio.
    Serve {
        /// Bind address.
        #[arg(long, default_value = "127.0.0.1")]
        host: String,

        /// Bind port.
        #[arg(long, default_value_t = 8000)]
        port: u16,

        /// Default chapter count for API requests that omit chapters.
        #[arg(long, value_parser = clap::value_parser!(u64).range(1..=12))]
        chapters: Option<u64>,

        /// Default target length for each chapter.
        #[arg(long = "chapter-length", value_parser = clap::value_parser!(u64).range(300..=5000))]
        chapter_length: Option<u64>,

        /// Override the configured LLM provider for the server.
        #[arg(long)]
        provider: Option<String>,

        /// Override the planning/showrunner model for the server.
        #[arg(long = "deep-model")]
        deep_model: Option<String>,

        /// Override the drafting/review model for the server.
        #[arg(long = "quick-model")]
        quick_model: Option<String>,

        /// Default workflow mode: quick, standard, or deep.
        #[arg(long = "mode")]
        workflow_mode: Option<String>,

        /// Default output language for generated stories.
        #[arg(long = "output-language")]
        output_language: Option<String>,

        /// Optional DeepSeek reasoning_effort value (e.g. high, max).
        #[arg(long = "deepseek-reasoning-effort")]
        deepseek_reasoning_effort: Option<String>,

        /// Enable DeepSeek thinking mode.
        #[arg(long = "deepseek-thinking-enabled", default_value_t = false)]
        deepseek_thinking_enabled: bool,

        /// Optional path to override embedded H5 static assets.
        #[arg(long = "h5-dir")]
        h5_dir: Option<PathBuf>,
    },
}

struct CliConfigArgs {
    chapters: Option<usize>,
    chapter_length: Option<usize>,
    provider: Option<String>,
    deep_model: Option<String>,
    quick_model: Option<String>,
    workflow_mode: Option<String>,
    output_language: Option<String>,
    deepseek_reasoning_effort: Option<String>,
    deepseek_thinking_enabled: bool,
}

fn build_cli_config(args: CliConfigArgs) -> StoryConfig {
    let mut cfg = StoryConfig::from_env();
    if let Some(chapters) = args.chapters {
        cfg.target_chapters = chapters;
    }
    if let Some(chapter_length) = args.chapter_length {
        cfg.target_chapter_length =
            normalize_target_chapter_length(Some(chapter_length as i64), 1500);
    }
    if let Some(p) = args.provider {
        cfg.llm_provider = p;
    }
    if let Some(m) = args.deep_model {
        cfg.deep_think_llm = m;
    }
    if let Some(m) = args.quick_model {
        cfg.quick_think_llm = m;
    }
    if let Some(workflow_mode) = args.workflow_mode {
        cfg.workflow_mode = normalize_workflow_mode(&workflow_mode).to_string();
    }
    if let Some(lang) = args.output_language {
        cfg.output_language = lang;
    }
    if let Some(effort) = args.deepseek_reasoning_effort {
        let trimmed = effort.trim();
        if !trimmed.is_empty() {
            cfg.deepseek_reasoning_effort = Some(trimmed.to_string());
        }
    }
    if args.deepseek_thinking_enabled {
        cfg.deepseek_thinking_enabled = true;
    }
    cfg.normalize();
    cfg
}

#[tokio::main]
async fn main() {
    let _ = dotenvy::dotenv();
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();

    let cli = Cli::parse();

    let res = match cli.command {
        Commands::Draft {
            prompt,
            chapters,
            chapter_length,
            provider,
            deep_model,
            quick_model,
            workflow_mode,
            output_language,
            output,
        } => {
            let target_chapters = chapters.map(|c| c as usize);
            let cfg = build_cli_config(CliConfigArgs {
                chapters: target_chapters,
                chapter_length: chapter_length.map(|l| l as usize),
                provider,
                deep_model,
                quick_model,
                workflow_mode,
                output_language,
                deepseek_reasoning_effort: None,
                deepseek_thinking_enabled: false,
            });
            async {
                let workflow = StoryWorkflow::from_config(cfg)?;
                let (state, manuscript) = workflow.run(&prompt, target_chapters, None).await?;
                let title = if state.story_title.trim().is_empty() {
                    "Untitled Story"
                } else {
                    state.story_title.trim()
                };
                let full_text = format!("# {title}\n\n{manuscript}");
                println!("{full_text}");
                if let Some(path) = output {
                    fs::write(path, full_text.as_bytes())?;
                }
                Ok::<(), storyagents::error::AppError>(())
            }
            .await
        }
        Commands::Serve {
            host,
            port,
            chapters,
            chapter_length,
            provider,
            deep_model,
            quick_model,
            workflow_mode,
            output_language,
            deepseek_reasoning_effort,
            deepseek_thinking_enabled,
            h5_dir,
        } => {
            let cfg = build_cli_config(CliConfigArgs {
                chapters: chapters.map(|c| c as usize),
                chapter_length: chapter_length.map(|l| l as usize),
                provider,
                deep_model,
                quick_model,
                workflow_mode,
                output_language,
                deepseek_reasoning_effort,
                deepseek_thinking_enabled,
            });
            storyagents::server::serve(&host, port, cfg, h5_dir).await
        }
    };

    if let Err(err) = res {
        eprintln!("Error: {err}");
        std::process::exit(1);
    }
}
