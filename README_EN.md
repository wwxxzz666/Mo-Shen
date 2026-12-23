# Mo-Shen (墨神)

<p align="center">
  <strong>v2.0.3 · AgentScope Multi-Agent Novel Workbench</strong><br>
  <sub>Style-preview inheritance · outline confirmation & recovery · seven specialized AI agents in relay</sub>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11+-3776ab?logo=python&logoColor=white" alt="Python"></a>
  <img src="https://img.shields.io/badge/version-v2.0.3-blue" alt="Version">
  <img src="https://img.shields.io/badge/branch-main-orange" alt="Branch">
  <img src="https://img.shields.io/badge/AgentScope-2.0+-009688?logo=python&logoColor=white" alt="AgentScope">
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

> **Mo-Shen v2.0.3 (AgentScope edition)** breaks novel writing into a professional pipeline:  
> **Planning → Worldbuilding → Characters → Outline → Writing → Review → Showrunning**.  
> Each stage is owned by a dedicated agent sharing one story state — not a single model doing everything at once.  
>
> The default branch runs on **[AgentScope](https://github.com/agentscope-ai/agentscope) 2.x**.  
> Classic LangGraph edition is preserved at historical tag [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1).  
>
> 🏷️ Version: `v2.0.3` · Default branch: `main`

---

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
| **v2.0.3** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | `v2.0.3` | Style-preview inheritance, chapter summary/numbering fixes, outline recovery, Web pause button & real Mini Program history/manuscript |
| **v2.0.2** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.2`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0.2) | Workshop flow, style preview, outline checkpoint, background tasks & Mini Program API |
| **v1** | historical tag | [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1) | Classic LangGraph edition |

```bash
# Latest v2.0.3 (default main)
git clone https://github.com/wwxxzz666/Mo-Shen.git

# Historical v1 LangGraph edition
git clone --branch v1 https://github.com/wwxxzz666/Mo-Shen.git
```

---

## 📄 License

[MITNC-1.0](LICENSE) © 2026 wwxxzz666

Statement & batch migration script: [open-knowledge-mitnc](https://github.com/wwxxzz666/open-knowledge-mitnc).

**v2.0.3** is built on [AgentScope](https://github.com/agentscope-ai/agentscope).  
**v1 (historical tag)** uses LangGraph / LangChain.
