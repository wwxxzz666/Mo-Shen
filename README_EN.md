# Mo-Shen (墨神)

<p align="center">
  <strong>v2.0.3-rust · Multi-Agent Novel Workbench (Rust)</strong><br>
  <sub>Style-preview inheritance · outline confirmation & recovery · seven specialized AI agents in relay</sub>
</p>

<p align="center">
  <a href="https://www.rust-lang.org/"><img src="https://img.shields.io/badge/Rust-1.89+-dea584?logo=rust&logoColor=white" alt="Rust"></a>
  <img src="https://img.shields.io/badge/version-v2.0.3--rust-blue" alt="Version">
  <img src="https://img.shields.io/badge/branch-v2--rust-orange" alt="Branch">
  <img src="https://img.shields.io/badge/Runtime-Tokio%20%2B%20Axum-009688" alt="Tokio + Axum">
  <img src="https://img.shields.io/badge/LLM-DeepSeek%20%7C%20OpenAI%20%7C%20Claude%20%7C%20Gemini-ff6b6b" alt="LLM">
  <img src="https://img.shields.io/badge/Platform-Web%20%7C%20WeChat%20Mini%20Program%20%7C%20CLI-blue" alt="Platform">
  <a href="https://github.com/the-shop/mitnc/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MITNC--1.0-red.svg" alt="License: MITNC-1.0"></a>
  <a href="https://github.com/wwxxzz666/Mo-Shen/stargazers"><img src="https://img.shields.io/github/stars/wwxxzz666/Mo-Shen?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#-whats-new-in-v20"><b>🆕 What's New</b></a> ·
  <a href="#-quick-start"><b>🚀 Quick Start</b></a> ·
  <a href="#-agent-pipeline"><b>🤖 Architecture</b></a> ·
  <a href="#-roadmap"><b>🗺️ Roadmap</b></a> ·
  <a href="README.md"><b>🇨🇳 简体中文</b></a>
</p>

---

> **Mo-Shen v2.0.3-rust** breaks novel writing into a professional pipeline:  
> **Planning → Worldbuilding → Characters → Outline → Writing → Review → Showrunning**.  
> Each stage is owned by a dedicated agent sharing one story state — not a single model doing everything at once.  
>
> This `v2-rust` branch is a full **Rust (Tokio + Axum + Reqwest)** rewrite of the multi-agent backend, HTTP/SSE server, background task manager, and CLI, embedding the H5 Web studio into a single native binary with 100% API and archive compatibility with `v2.0.3`.  
> The Python AgentScope edition stays on [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main); the classic LangGraph edition is preserved at [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1).  
>
> 🏷️ Version: `v2.0.3-rust` · Branch: `v2-rust`

---

## 🆕 What's New in v2-rust

This branch (`v2-rust`) rewrites the backend in **Rust (Tokio + Axum + Reqwest)** with no Python or AgentScope runtime dependency.  
Product features (workflow modes, style-preview inheritance, outline checkpoint, SSE streaming, persistence, H5 studio) remain compatible with `v2.0.3`, with `h5/` embedded directly into a single native binary.

### Edition comparison

| Area | v1 · tag (LangGraph) | main · Python AgentScope | v2-rust · this branch (Rust) |
| :--- | :--- | :--- | :--- |
| Orchestration | LangGraph `StateGraph` | AgentScope `Agent` + workflow loop | **Rust native async workflow** (`src/orchestration/`) |
| Local editor | LangChain LLM calls | AgentScope Agent | **Rust `StoryEditor`** (`src/orchestration/editor.rs`) |
| HTTP / SSE server | Python server | Python HTTPServer | **Axum + Tokio** (`src/server/`) |
| Static assets | External directory | External directory | **`rust-embed` embedded `h5/`** |
| Runtime | Python 3.10+ | Python 3.11+ | **Rust 1.89+ (build-time) / single native binary** |
| Public API | CLI / HTTP / H5 | CLI / HTTP / H5 | **Compatible with `v2.0.3` API & archives** |

### Highlights

- ✅ Native `src/orchestration/` (7-agent pipeline, conditional routing, pause/resume)
- ✅ Unified async `src/llm.rs` client (OpenAI-compatible / DeepSeek / Anthropic / Gemini)
- ✅ Atomic JSON persistence, path validation, optimistic locking & continuation merge (`src/storage.rs`)
- ✅ Single-binary release build embedding `h5/` (`README.md` excluded)
- ✅ Multi-stage Rust `Dockerfile` and GitHub Actions CI for Rust + frontend contract tests

See [RELEASE_NOTES.md](RELEASE_NOTES.md) for historical Python v2.0 notes.

---

## 📸 Preview

![Mo-Shen home with three writing modes](docs/assets/homepage-v2.0.3.png)

These screenshots follow a sample story, *A Call from Fog Harbor*, from premise to manuscript.

<details>
<summary>Story studio · Describe the story and preview the writing style</summary>

![Story studio · Describe the story and preview the writing style](docs/assets/studio-v2.0.3.png)

</details>

<details>
<summary>Outline review · Check the chapter plan and agent activity</summary>

![Outline review · Check the chapter plan and agent activity](docs/assets/outline.png)

</details>

<details>
<summary>Manuscript editor · Select text to edit, rewrite, or polish</summary>

![Manuscript editor · Select text to edit, rewrite, or polish](docs/assets/edit.png)

</details>

<details>
<summary>History · Reopen, continue, or export a saved story</summary>

![History · Reopen, continue, or export a saved story](docs/assets/history.png)

</details>

---

## ✨ Why Mo-Shen

1. **Multiple specialized agents in relay**, not one model for everything  
2. **Source-available (MITNC-1.0), model-agnostic, self-hostable** — stories are stored on your own machine (fully local when using local models; cloud LLM APIs receive generation context from your chosen provider)  

| Capability | Mo-Shen | NovelAI / Sudowrite | Plain ChatGPT |
| :--- | :---: | :---: | :---: |
| Free & source-available | ✅ MITNC-1.0 | ❌ Subscription | ❌ Paid |
| Multi-agent collaboration | ✅ 7 agents | ❌ Single model | ❌ Single turn |
| Orchestration | ✅ Rust native workflow (Tokio + Axum) | — | — |
| Model choice | ✅ DeepSeek / Qwen / Claude / GPT / Gemini | ❌ Locked | ⚠️ One vendor |
| Self-host (local data with local models) | ✅ | ❌ | ❌ |
| Long-form consistency | ✅ Continuity reviewer | ⚠️ Limited | ❌ |
| Project management | ✅ Persist / continue / edit | ✅ | ❌ |

---

## 🤖 Agent Pipeline

```mermaid
flowchart LR
    P["🧭 Planner"] --> W["🌍 Worldbuilder"]
    W --> C["👤 Character"]
    C --> O["📋 Outline"]
    O --> CW["✍️ Writer"]
    CW --> R["🔍 Reviewer"]
    R --> S["🎬 Showrunner"]
    S -. next chapter .-> CW

    classDef optional fill:#fff3cd,stroke:#ffc107,stroke-dasharray: 5 5;
    class W,C,R optional;
```

> 🟡 Yellow nodes are advanced stages, enabled only in higher workflow modes.

| Mode | Flow | Best for |
| :--- | :--- | :--- |
| ⚡ `quick` | Planner → Outline → Writer → Showrunner | Fast drafts |
| 🎯 `standard` | + Worldbuilder + Character | Mid-length / serials |
| 💎 `deep` | + Continuity Reviewer, more revision rounds | Long-form consistency |

---

## 🚀 Quick Start

### 1. Build

```bash
git clone -b v2-rust https://github.com/wwxxzz666/Mo-Shen.git
cd Mo-Shen
cargo build --release
```

> Requires **Rust 1.89+**. Produces a single binary `target/release/storyagents` with embedded `h5/` assets.

### 2. Configure a model

Create `.env` with one of:

```env
DEEPSEEK_API_KEY=sk-xxxx
# or OPENAI_API_KEY / ANTHROPIC_API_KEY / GOOGLE_API_KEY
```

### 3. Start the Web studio

```bash
cargo run --release -- serve --port 8000 --mode standard
```

Open [http://127.0.0.1:8000/h5/](http://127.0.0.1:8000/h5/)

### 4. Or draft from CLI

```bash
cargo run --release -- draft \
  --prompt "A mystery set in a city of drowned memories" \
  --chapters 3 \
  --mode deep
```

---

## 🏗️ Project Structure

```text
Mo-Shen/
├─ Cargo.toml
├─ src/
│  ├─ main.rs            # Clap CLI (draft / serve)
│  ├─ config.rs          # Env overrides, workshop limits, author styles
│  ├─ schemas.rs         # Structured LLM output schemas & Markdown renderers
│  ├─ prompts.rs         # Role prompt builders & style profile analyzer
│  ├─ llm.rs             # Async multi-provider LLM client
│  ├─ storage.rs         # Atomic JSON archive persistence & merging
│  ├─ orchestration/     # 7-agent pipeline & local editor
│  └─ server/            # Axum HTTP/SSE server, task registry & embedded H5
├─ h5/                   # Web studio assets
├─ miniprogram/          # WeChat Mini Program (unchanged)
├─ tests/                # Rust unit/integration & frontend contract tests
└─ Dockerfile            # Multi-stage Rust container build
```

---

## 🗺️ Roadmap

- ✅ **v2-rust native Rust rewrite** (this branch)
- ✅ Workflow modes + persistence + liquid-glass UI
- 🔜 Chapter-level controls  
- 🔜 Consistency panel  
- 🔜 Import existing manuscripts  
- 🔜 A/B story branches  
- 🔜 Author template library  

---

## 🔀 Versions & Branches

| Version | Branch | Tag | Notes |
| :--- | :--- | :--- | :--- |
| **v2.0.3-rust** | [`v2-rust`](https://github.com/wwxxzz666/Mo-Shen/tree/v2-rust) | — | Rust (Tokio + Axum + Reqwest) single-binary rewrite compatible with `v2.0.3` API & archives |
| **v2.0.3** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | `v2.0.3` | Python AgentScope edition: style-preview inheritance, chapter summary/numbering fixes, outline recovery, Web pause button & real Mini Program history/manuscript |
| **v2.0.2** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.2`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0.2) | Workshop flow, style preview, outline checkpoint, background tasks & Mini Program API |
| **v1** | historical tag | [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1) | Classic LangGraph edition |

```bash
# Rust single-binary edition (this branch)
git clone -b v2-rust https://github.com/wwxxzz666/Mo-Shen.git

# Python AgentScope edition (default main)
git clone https://github.com/wwxxzz666/Mo-Shen.git

# Historical v1 LangGraph edition
git clone --branch v1 https://github.com/wwxxzz666/Mo-Shen.git
```

---

## 📄 License

[MITNC-1.0](LICENSE) © 2026 wwxxzz666

Statement & batch migration script: [open-knowledge-mitnc](https://github.com/wwxxzz666/open-knowledge-mitnc).

**v2.0.3-rust** is built with Rust ([Tokio](https://tokio.rs/) / [Axum](https://github.com/tokio-rs/axum) / Reqwest).  
The Python edition on `main` uses [AgentScope](https://github.com/agentscope-ai/agentscope); **v1 (historical tag)** uses LangGraph / LangChain.
