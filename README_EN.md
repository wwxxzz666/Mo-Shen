# Mo-Shen (墨神)

<p align="center">
  <strong>v2.1 · AgentScope Multi-Agent Novel Workbench with Chapter-Level Controls</strong><br>
  <sub>3-column chapter workbench · editable outline checkpoint · single-chapter rewrite diff · server-enforced locks & rollback</sub>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11+-3776ab?logo=python&logoColor=white" alt="Python"></a>
  <img src="https://img.shields.io/badge/version-v2.1-blue" alt="Version">
  <img src="https://img.shields.io/badge/branch-main-orange" alt="Branch">
  <img src="https://img.shields.io/badge/AgentScope-2.0+-009688?logo=python&logoColor=white" alt="AgentScope">
  <img src="https://img.shields.io/badge/LLM-DeepSeek%20%7C%20OpenAI%20%7C%20Claude%20%7C%20Gemini-ff6b6b" alt="LLM">
  <img src="https://img.shields.io/badge/Platform-Web%20%7C%20WeChat%20Mini%20Program%20%7C%20CLI-blue" alt="Platform">
  <a href="https://github.com/the-shop/mitnc/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MITNC--1.0-red.svg" alt="License: MITNC-1.0"></a>
  <a href="https://github.com/wwxxzz666/Mo-Shen/stargazers"><img src="https://img.shields.io/github/stars/wwxxzz666/Mo-Shen?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#-whats-new-in-v21"><b>🆕 What's New</b></a> ·
  <a href="#-quick-start"><b>🚀 Quick Start</b></a> ·
  <a href="#-agent-pipeline"><b>🤖 Architecture</b></a> ·
  <a href="#-roadmap"><b>🗺️ Roadmap</b></a> ·
  <a href="README.md"><b>🇨🇳 简体中文</b></a>
</p>

---

> **Mo-Shen v2.1 (AgentScope edition)** breaks novel writing into a professional pipeline:  
> **Planning → Worldbuilding → Characters → Editable Outline → Writing → Review → Showrunning**, plus Web chapter-level controls (single-chapter rewrite diff, server-enforced chapter locking, and single-chapter rollback).  
> Each stage is owned by a dedicated agent sharing one story state — not a single model doing everything at once.  
>
> The default branch runs on **[AgentScope](https://github.com/agentscope-ai/agentscope) 2.x**.  
> Classic LangGraph edition is preserved at historical tag [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1).  
>
> 🏷️ Version: `v2.1` · Default branch: `main`

---

## 🆕 What's New in v2.1

`v2.1` delivers **Web chapter-level controls** per [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md) (`miniprogram/` and `v2-rust` untouched):

- ✅ **3-column workbench & mobile chapter drawer**: left chapter directory with lock/version indicators, center reading/selection editor, and on-demand right inspector (`Outline` / `Rewrite & Diff` / `Versions`); collapsible inline directory on narrow viewports (`<= 900px`) while keeping Agent telemetry inside collaboration details
- ✅ **Editable outline before confirmation**: Story and Long-form workshops support dual beat-card / Markdown editing at the outline checkpoint, draft persistence across refresh (`POST /api/storyagents/tasks/<id>/outline`), and direct injection of synced `plot_outline` + `chapter_beats` into `Chapter Writer` via `get_outline_override` (with positional `chapter_beats` preservation on `/continue`)
- ✅ **Single-chapter rewrite with line-level diff preview**: new `ChapterRewriter` and preview endpoint (`POST /api/storyagents/stories/<id>/chapters/<index>/rewrite`) passing canon context, prior summaries, last 500 chars of the previous chapter, and expanded author-style guidance without mutating disk; line diff preview + later-chapter notice; disk updates only on explicit accept (`.../rewrite/accept`)
- ✅ **Server-enforced chapter locking**: `POST /api/storyagents/stories/<id>/chapters/<index>/lock` persists `locked_chapters` and rejects mutations to locked chapters across `PATCH`, `POST /edit` (before LLM invocation when `story_id` + `chapter_index` are passed), `rewrite`, `rewrite/accept`, and `rollback` with `409 chapter_locked`
- ✅ **Single-chapter previous-version rollback**: accepting a rewrite or `PATCH` edit snapshots the prior chapter into `chapter_previous_versions`; `POST /api/storyagents/stories/<id>/chapters/<index>/rollback` restores chapter text, summary, and `final_manuscript` while keeping all other chapters verbatim
- ✅ **Verification**: 29 new backend tests in `tests/test_v21_features.py` + 6 new frontend tests (`pytest` **157 passed, 2 skipped**; `node --test` **32 passed**), desktop (`1440×900`) & mobile (`390×844`) browser E2E walkthrough, and live LLM verification (MiMo `mimo-v2.6-flash`) across drafting, editing, and chapter rewriting

### What's New in v2.0.4

`v2.0.4` hardens security, concurrency, data consistency, and SSE stream completion (leaving `miniprogram/` unchanged):

- ✅ **Security hardening**: dropped request `results_dir` override; pinned `/edit` `backend_url` to server config; added `validate_story_id` rejecting drive prefixes (`C:`), `:`, `..`, control chars, leading/trailing dots/spaces, and Windows reserved names (`400` JSON); hardened `/h5/` static path checks with `is_relative_to`; escaped `data-id` attributes (`escapeAttr`) and URI-encoded `DELETE` IDs in H5
- ✅ **Concurrency & archive safety**: acquired write lease on `DELETE` (`409 story_locked`); atomic `open(..., "x")` unique filename reservation in `_save_story` preventing same-second overwrites; UTF-8 BOM (`utf-8-sig`) support; lightweight `_list_stories` without full manuscript re-rendering
- ✅ **Consistency & validation**: unified `_resolve_mode` across validation, task snapshots, and metadata persistence; blocked `mode: "deep"` bypass on `/continue` and stopped pre-trimming `story_id`; fixed `PATCH target_chapter_length` rollback; validated protected fields, `chapter_summaries`, JSON object shape, and `Content-Length`
- ✅ **SSE & task lifecycle**: switched SSE responses to `Connection: close` for clean HTTP/1.0 EOF; gated draft/continuation saves and `_continuation_count` on `story_complete` and full chapter validation; cleared terminal task flags, made `resume`/`approve-outline` no-ops on terminal states, separated `paused` from `saving`, and pruned terminal tasks (`7200s` TTL / `200` cap)
- ✅ **Config, orchestration & CI**: fixed dead `STORYAGENTS_FAST_MODE=false` branch; added negation/word-boundary guard in reviewer fallback (`is_fallback_approve`); rejected empty editor fallback; omitted blank DeepSeek `reasoning_effort`; fixed `format_recent_summaries(limit<=0)`; safe non-JSON error parsing in H5; added `node --check storyagents/h5/studio_state.js` to CI
- ✅ **Verification**: added 84 regression tests in `tests/test_v204_regressions.py` (`pytest` **128 passed, 2 skipped**; frontend `node --test` **26 passed**)

## 🆕 What's New in v2.0

The headline change: **multi-agent orchestration moved from LangGraph to AgentScope**.  
Product features (workflow modes, streaming, persistence, H5 studio) remain; the runtime stack is simpler.

### v1 (main) → v2.0 (this branch)

| Area | v1 · main (LangGraph) | v2.0 · agentscope-mo-shen |
| :--- | :--- | :--- |
| Orchestration | LangGraph `StateGraph` | **AgentScope** `Agent` + workflow loop |
| Local editor | LangChain LLM calls | **AgentScope Agent** (`orchestration/editor.py`) |
| Runtime deps | LangGraph + LangChain stack | **AgentScope 2.x** first |
| Core package layout | `agents/` + `graph/` + `llm_clients/` | **`storyagents/orchestration/`** |
| Python | 3.10+ | **3.11+** |
| Public API | CLI / HTTP / H5 | **Compatible** (`StoryAgentsGraph` kept) |

### Changelog highlights

- ✅ New `storyagents/orchestration/` (roles, workflow, editor, model factory)  
- ✅ Dropped LangGraph / LangChain runtime dependencies  
- ✅ Compatibility shim: `storyagents.graph` re-exports orchestration  
- ✅ Unit tests + optional live API smoke (`STORYAGENTS_RUN_SMOKE=1`)  
- ✅ Docs rewritten for the AgentScope edition  

See [RELEASE_NOTES.md](RELEASE_NOTES.md) for the full log.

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
| Orchestration | ✅ AgentScope 2.x | — | — |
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

### 1. Install

```bash
git clone https://github.com/wwxxzz666/Mo-Shen.git
cd Mo-Shen
pip install -e .
# or: uv sync
```

> Requires **Python 3.11+**.

### 2. Configure a model

Create `.env` with one of:

```env
DEEPSEEK_API_KEY=sk-xxxx
# or OPENAI_API_KEY / ANTHROPIC_API_KEY / GOOGLE_API_KEY
```

### 3. Start the Web studio

```bash
python -m storyagents.cli serve --port 8000 --mode standard
```

Open [http://127.0.0.1:8000/h5/](http://127.0.0.1:8000/h5/)

### 4. Or draft from CLI

```bash
python -m storyagents.cli draft \
  --prompt "A mystery set in a city of drowned memories" \
  --chapters 3 \
  --mode deep
```

---

## 🏗️ Project Structure

```text
Mo-Shen/
├─ storyagents/
│  ├─ orchestration/     # AgentScope multi-agent core (v2.0)
│  ├─ graph/             # Compatibility re-export
│  ├─ h5/                # Web studio
│  ├─ cli.py
│  └─ server.py
├─ miniprogram/
├─ tests/
└─ RELEASE_NOTES.md
```

---

## 🗺️ Roadmap

- ✅ **v2.0 AgentScope migration** (this branch)
- ✅ Workflow modes + persistence + Web workbench UI
- ✅ **v2.0.4 Security, concurrency & SSE hardening**
- ✅ **v2.1 Chapter-level controls** (editable outline, chapter rewrite diff, server locks, single-chapter rollback)
- 🔜 **v2.2 Story memory** (character state, events, timeline & foreshadowing with stale tracking)
- 🔜 **v2.3 Import existing manuscripts** (TXT / Markdown chapter split & continuation)
- 🔜 **v2.4 Model combo comparison** (real latency & token usage)
- 🔜 A/B story branches & author template library (backlog)

---

## 🔀 Versions & Branches

| Version | Branch | Tag | Notes |
| :--- | :--- | :--- | :--- |
| **v2.1** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | — | Web chapter-level controls: 3-column workbench, editable outline checkpoint, chapter rewrite diff, server-enforced locks & single-chapter rollback |
| **v2.0.4** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.4`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0.4) | Security & concurrency hardening, atomic saves & BOM support, SSE `Connection: close` & incomplete-stream guard, `_resolve_mode`, task pruning, and 84 regression tests |
| **v2.0.3** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.3`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.3) | Style-preview inheritance, chapter summary/numbering fixes, outline recovery, Web pause button & real Mini Program history/manuscript |
| **v2-rust** | [`v2-rust`](https://github.com/wwxxzz666/Mo-Shen/tree/v2-rust) | — | Experimental Rust rewrite branch (Tokio + Axum single binary with embedded H5) |
| **v2.0.2** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.2`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0.2) | Workshop flow, style preview, outline checkpoint, background tasks & Mini Program API |
| **v1** | historical tag | [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1) | Classic LangGraph edition |

```bash
# Latest v2.1 (default main)
git clone https://github.com/wwxxzz666/Mo-Shen.git

# Historical v1 LangGraph edition
git clone --branch v1 https://github.com/wwxxzz666/Mo-Shen.git
```

---

## 📄 License

[MITNC-1.0](LICENSE) © 2026 wwxxzz666

Statement & batch migration script: [open-knowledge-mitnc](https://github.com/wwxxzz666/open-knowledge-mitnc).

**v2.1** is built on [AgentScope](https://github.com/agentscope-ai/agentscope).  
**v1 (historical tag)** uses LangGraph / LangChain.
