# 墨神 Mo-Shen

<p align="center">
  <strong>v2.1 · 面向 Web 的多智能体小说创作与章节级可控编辑工作台</strong><br>
  <sub>三栏章节目录与检查器 · 可编辑分章大纲 · 单章重写 Diff 对比 · 服务端锁章与单章回滚 · 7 个专职 AI 智能体协作</sub>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11+-3776ab?logo=python&logoColor=white" alt="Python"></a>
  <img src="https://img.shields.io/badge/version-v2.1-blue" alt="Version">
  <img src="https://img.shields.io/badge/branch-main-orange" alt="Branch">
  <img src="https://img.shields.io/badge/AgentScope-2.0+-009688?logo=python&logoColor=white" alt="AgentScope">
  <img src="https://img.shields.io/badge/LLM-DeepSeek%20%7C%20OpenAI%20%7C%20Claude%20%7C%20Gemini-ff6b6b" alt="LLM">
  <img src="https://img.shields.io/badge/Platform-Web%20%7C%20%E5%BE%AE%E4%BF%A1%E5%B0%8F%E7%A8%8B%E5%BA%8F%20%7C%20CLI-blue" alt="Platform">
  <a href="https://github.com/the-shop/mitnc/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MITNC--1.0-red.svg" alt="License: MITNC-1.0"></a>
  <a href="https://github.com/wwxxzz666/Mo-Shen/stargazers"><img src="https://img.shields.io/github/stars/wwxxzz666/Mo-Shen?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#-v21-更新日志"><b>🆕 版本更新</b></a> ·
  <a href="#-界面预览"><b>📸 预览</b></a> ·
  <a href="#-快速开始"><b>🚀 快速开始</b></a> ·
  <a href="#-智能体流水线"><b>🤖 架构</b></a> ·
  <a href="#-路线图"><b>🗺️ 路线图</b></a> ·
  <a href="README_EN.md"><b>🌐 English</b></a>
</p>

---

> **墨神 v2.1** 把「写小说」拆成专业流水线：**策划 → 世界观 → 角色 → 可编辑大纲确认 → 写作 → 审校 → 总编**，并新增 Web 章节级可控编辑（单章重写对比、服务端锁章、单章回滚）。
> 每个环节由专职 AI 智能体负责，共享同一份故事状态，接力推进到成稿——而不是把所有事丢给一个模型一次写完。  
>
> 本分支多智能体编排使用 **[AgentScope](https://github.com/agentscope-ai/agentscope) 2.x**。  
> 经典 LangGraph 版保留在历史标签 [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1)。
>
> 🏷️ 当前版本：`v2.1` · 默认分支：`main` · ⚡ 30 秒本地启动见下方

---

## 📸 界面预览

![墨神首页，可选择灵感工坊、故事工坊或长篇工坊](docs/assets/homepage-v2.0.3.png)

以下截图使用示例故事《雾港来电》，展示从构思到成稿的过程。

<details>
<summary>故事工坊 · 写下故事需求，预览试写风格</summary>

![故事工坊 · 写下故事需求，预览试写风格](docs/assets/studio-v2.0.3.png)

</details>

<details>
<summary>大纲确认 · 查看各章情节和智能体协作记录</summary>

![大纲确认 · 查看各章情节和智能体协作记录](docs/assets/outline.png)

</details>

<details>
<summary>正文编辑 · 选中段落，直接修改、重写或润色</summary>

![正文编辑 · 选中段落，直接修改、重写或润色](docs/assets/edit.png)

</details>

<details>
<summary>创作历史 · 查看、续写和导出已保存的作品</summary>

![创作历史 · 查看、续写和导出已保存的作品](docs/assets/history.png)

</details>

---

## 🆕 v2.1 更新日志

`v2.1` 按 [产品路线图](PRODUCT_ROADMAP.md) 落地 **Web 章节级可控编辑**（`miniprogram/` 与 `v2-rust` 保持不变）：

- ✅ **三栏工作台与移动端目录**：Web 工作台左侧新增章节目录与锁定/版本状态，中间聚焦正文阅读与选区编辑，右侧按需展开「工作台检查器」（`大纲` / `重写与对比` / `版本记录`）；窄屏（`<= 900px`）改为可收放内联目录，保证正文阅读宽度；Agent 过程继续收在「协作详情」
- ✅ **确认前可编辑分章大纲**：故事工坊与长篇工坊在大纲确认关口支持分章要点与 Markdown 双模式编辑；新增 `POST /api/storyagents/tasks/<id>/outline` 保存大纲草稿（刷新后仍可继续确认），`approve-outline` 支持携带修改并由编排层 `get_outline_override` 同步注入 `plot_outline` 与 `chapter_beats` 直达章节写手；续写时按章位保留 `chapter_beats`
- ✅ **单章重写与行级 Diff 对比**：新增 `ChapterRewriter` 与 `POST /api/storyagents/stories/<id>/chapters/<index>/rewrite`（仅预览不落盘、固定服务端 `backend_url`、自动注入前文摘要/末 500 字/风格引导/连续性备注），前端以红绿行级 Diff 展示改动并在重写早期章节时提示后文衔接；仅在点击「接受替换」（`.../rewrite/accept`）后替换目标章，取消或失败保留原稿
- ✅ **服务端强制锁章**：新增 `POST /api/storyagents/stories/<id>/chapters/<index>/lock` 并持久化 `locked_chapters`；锁定章节在 `PATCH`（正文/摘要/截断/`final_manuscript`/末章草稿）、`POST /edit`（带 `story_id` + `chapter_index` 时调模型前即拦）、`rewrite`、`rewrite/accept` 与 `rollback` 上统一返回 `409 chapter_locked`，解锁后恢复编辑
- ✅ **单章上一版快照与回滚**：接受单章重写或 `PATCH` 改稿前自动保留该章上一版至 `chapter_previous_versions`；新增 `POST /api/storyagents/stories/<id>/chapters/<index>/rollback` 同步恢复正文、章节摘要与 `final_manuscript`，其余章节逐字不变
- ✅ **测试与多维验证**：新增 [tests/test_v21_features.py](tests/test_v21_features.py)（29 项后端测试）与 6 项前端单测；`pytest` **157 passed, 2 skipped**，前端 `node --test` **32 passed**，完成桌面（`1440×900`）+ 手机（`390×844`）浏览器端到端走查，并实测真模型（MiMo `mimo-v2.6-flash`）跑通起稿、局部润色与单章重写

### v2.0.4 更新回顾

`v2.0.4` 围绕安全性、数据一致性、并发可靠性与流式响应收尾做了一轮全面加固（`miniprogram/` 本版保持不变）：

- ✅ **安全加固（SSRF / 路径穿越 / XSS）**：移除请求体 `results_dir` 覆盖，`/edit` 固定使用服务端配置的 `backend_url`；新增 `validate_story_id` 拦截盘符前缀（如 `C:`）、`:`、`..`、控制字符、首尾空白/点及 Windows 保留设备名并统一返回 `400`；`/h5/` 静态路径改用 `is_relative_to` 防兄弟目录前缀穿越；H5 历史操作按钮 `data-id` 补充 `escapeAttr`，`deleteStory` 补充 `encodeURIComponent`
- ✅ **并发与存档安全性**：`_delete_story` 接入写锁（续写期间返回 `409 story_locked`）；`_save_story` 改用原子 `open(..., "x")` 预留唯一文件名防止同秒同标题覆盖；读取存档支持 `utf-8-sig`（兼容 UTF-8 BOM）；列表接口 `_list_stories` 轻量化读取，不再全量重渲染手稿
- ✅ **一致性、限额与校验修复**：统一 `_resolve_mode`（覆盖校验、任务快照与元数据落盘，修复仅传 `workflow_mode` 时误存/误报为 `quick`）；禁止在 `/continue` 传入 `mode: "deep"` 绕过旧档限额，且不对 `story_id` 提前 `.trim()`；修复 `PATCH` 修改 `target_chapter_length` 被回滚的问题；严格校验受保护字段与 `chapter_summaries` 类型，以及畸形/非对象 JSON 与非法 `Content-Length`
- ✅ **SSE 与任务生命周期修复**：`/draft/stream` 与 `/continue` 改为 `Connection: close`，确保无分块 HTTP/1.0 SSE 流在结束时正确发出 EOF；流未收到 `story_complete` 或章节不完整时不再存盘或消耗 `_continuation_count`；任务完成清理 `pause_requested` / `awaiting_outline`，终态下 `resume` / `approve-outline` 成为空操作，暂停态不再与 `saving` 混显，任务注册表按 2 小时 TTL 与 200 上限淘汰终态任务
- ✅ **配置与编排细节修复**：修复 `STORYAGENTS_FAST_MODE=false` 死分支；审校纯文本回退增加词边界与否定词防误判（如 `DO NOT APPROVE`、`Non-approved`、`DISAPPROVE`）；编辑器空回退改为报错；DeepSeek 空 `reasoning_effort` 不再误升为 `"high"`；`format_recent_summaries` 修复 `limit <= 0` 边界；H5 错误响应统一安全解析非 JSON 文本；CI 增加 `studio_state.js` 语法检查
- ✅ **测试与验证**：新增 [tests/test_v204_regressions.py](tests/test_v204_regressions.py)（84 项回归用例），`pytest` **128 passed, 2 skipped**，前端 `node --test` **26 passed**

### v2.0.3 更新回顾

`v2.0.3` 重点修复了从「试写 → 大纲确认 → 逐章创作 → 续写 / 历史管理」链路中的关键体验断点：

- ✅ **试写风格继承**：确认后的 200 字试写会提取叙事视角、句式节奏、对话密度与段落节奏，并连同参考片段传入正式写作与后续续写
- ✅ **章节摘要与章末反转保留**：总编归档优先使用连续性审校生成的章节摘要；无审校模式与续写上下文保留章头与章尾内容，不再丢失章末反转
- ✅ **章节编号修复**：修复最近章节摘要提示词中的章节编号整体偏大 1 位的问题
- ✅ **大纲确认与任务刷新恢复**：任务状态接口返回最新状态快照与已完成节点，刷新或重连后大纲内容不再丢失；服务重启导致的失效任务自动清理提示
- ✅ **Web 端暂停按钮可见**：将暂停/恢复按钮移入运行视图 `#studio-run-view`，并增加完成/失败后的「新建创作」返回按钮
- ✅ **微信小程序去演示化**：历史页与成稿页全面接入真实故事 API，移除写死的演示数据

更早版本记录见 [RELEASE_NOTES.md](RELEASE_NOTES.md)。

### v2.0.2 更新回顾

`v2.0.2` 将创作流程调整为用户任务优先，并为微信小程序补齐真实的服务端创作链路。

- ✅ **三工作室重构**：灵感工坊、故事工坊、长篇工坊按创作目的区分，Agent 数量不再作为主要卖点
- ✅ **200 字试写确认**：用户确认语言感觉后才启动正式创作，避免长篇生成后才发现风格不合适
- ✅ **大纲确认关口**：故事工坊和长篇工坊完成大纲后暂停，得到确认再进入正文
- ✅ **后台创作任务**：正式生成使用独立 `task_id`，页面退出或网络中断后可恢复进度
- ✅ **安全暂停与恢复**：任务在当前 Agent 步骤结束后暂停，避免破坏章节和故事状态
- ✅ **逐章可见**：正文按章展示，用户能及时判断方向是否合适
- ✅ **小程序接入真实 API**：移除原有定时器模拟工作流，接入试写、任务、大纲确认和成稿接口
- ✅ **移动端体验收口**：Agent 图降级为折叠的协作详情，核心页面优先展示进度、正文和用户操作
- ✅ **创作规格统一**：三个工坊均允许自定义章节数，每章最多 5000 字
- ✅ **东方诗意视觉**：使用暖白、竹青与墨色主题，采用中文衬线字体和更克制的交互动效

详细产品与状态设计见 [小程序优先体验方案](docs/MINIPROGRAM_UX_V21.md)。

### v2.0.1 更新回顾

`v2.0.1` 聚焦于章节生成参数控制与工程质量，补齐了每章目标长度从界面到工作流的完整链路。

- ✅ **每章目标字数控制**：Web 工作台新增 300–5000 的长度滑块，默认 1500
- ✅ **全链路参数支持**：H5、HTTP API、CLI、工作流状态与 Writer 提示词保持一致
- ✅ **语言单位适配**：英文按单词数、中文等其他语言按非空白字符数设置目标
- ✅ **自然长度区间**：默认以目标值 ±15% 生成，避免为凑字数重复填充或机械截断
- ✅ **续写继承设置**：保存故事后继续创作时，自动沿用原有的每章目标长度
- ✅ **工程化测试增强**：补充边界值、参数传递、页面字段、持久化与续写继承测试

相关实现与讨论：[PR #4](https://github.com/wwxxzz666/Mo-Shen/pull/4) · [Issue #2](https://github.com/wwxxzz666/Mo-Shen/issues/2)

---

## 🆕 v2.0 更新了什么

这一版的核心变化是：**多智能体协作引擎从 LangGraph 全面迁移到 AgentScope**。  
产品能力（三档模式、流式输出、持久化、H5 工作台）继续保留，底层编排与依赖大幅简化。

### 相对 v1 的主要变更

| 模块 | v1 · 历史标签（LangGraph） | v2.0+ · AgentScope |
| :--- | :--- | :--- |
| 多 Agent 编排 | LangGraph `StateGraph` | **AgentScope** `Agent` + 工作流循环 |
| 局部编辑 Editor | LangChain LLM 调用 | **AgentScope Agent**（`orchestration/editor.py`） |
| 运行时依赖 | LangGraph + LangChain 全家桶 | **AgentScope 2.x** 为主 |
| 核心目录 | `agents/` + `graph/` + `llm_clients/` | **`storyagents/orchestration/`** |
| Python | 3.10+ | **3.11+** |
| 对外 API | CLI / HTTP / H5 | **兼容不变**（`StoryAgentsGraph` 接口保留） |

### 本版具体改动清单

- ✅ **编排层重写**：新增 `storyagents/orchestration/`  
  - `roles.py`：Planner / Worldbuilder / Character / Outline / Writer / Reviewer / Showrunner  
  - `workflow.py`：顺序流水线 + 审校修订环 + 章节续写环  
  - `story_graph.py`：统一入口 `generate_story` / `generate_story_stream`  
  - `editor.py`：改写 / 扩写 / 精简 / 润色  
- ✅ **依赖瘦身**：移除 LangGraph、LangChain 运行时依赖  
- ✅ **兼容层**：`storyagents.graph` 仍可导入，内部转发到 orchestration  
- ✅ **测试增强**：单元测试 + 可选真实 API smoke（`STORYAGENTS_RUN_SMOKE=1`）  
- ✅ **文档更新**：README / Release Notes 按 AgentScope 版本重写  

### 升级注意

```text
Python >= 3.11
pip install -e .          # 或 uv sync
# 旧 LangGraph 相关代码路径已删除；请使用 orchestration 入口
```

完整变更记录见 [RELEASE_NOTES.md](RELEASE_NOTES.md)。

---

## 🧭 v2.0.2 创作流程

```mermaid
flowchart LR
    A[选择工坊] --> B[填写故事需求]
    B --> C[200 字风格试写]
    C --> D{确认风格}
    D -->|重新试写| C
    D -->|确认| E[生成故事大纲]
    E --> F{确认大纲}
    F -->|故事 / 长篇工坊| G[逐章生成正文]
    F -->|修改方向| E
    G --> H{继续 / 暂停 / 恢复}
    H --> G
    G --> I[成稿 / 导出 / 续写]
```

Agent 节点图和运行日志仍然保留，但默认收进“协作详情”；用户首先看到的是当前章节、正文内容、任务进度和可执行操作。

---

## ✨ 为什么是墨神

市面上能「AI 写小说」的工具不少，但墨神坚持两件事：

1. **多个专职 Agent 接力**，而不是单模型一把梭  
2. **源码开放（MITNC-1.0）、模型自选、可自托管部署**；作品文件存储在你自己的机器上（搭配本地模型时上下文完全留存本地，调用云端模型 API 时需向所选服务商发送创作上下文）  

| 能力 | 墨神 Mo-Shen | NovelAI / Sudowrite | 直接用 ChatGPT |
| :--- | :---: | :---: | :---: |
| 免费可用（Source-available） | ✅ MITNC-1.0 | ❌ 订阅制 | ❌ 付费 |
| 多 Agent 分工协作 | ✅ 7 个专职 Agent | ❌ 单模型 | ❌ 单轮对话 |
| 编排框架 | ✅ AgentScope 2.x | — | — |
| 模型自由选择 | ✅ DeepSeek / 通义 / Claude / GPT / Gemini | ❌ 锁定单一模型 | ⚠️ 单家 |
| 自托管部署（本地模型数据不出门） | ✅ | ❌ | ❌ |
| 长篇人设 / 伏笔一致性 | ✅ 连续性审校 Agent | ⚠️ 一般 | ❌ 容易忘设定 |
| 项目化管理（持久化 / 续写 / 编辑） | ✅ | ✅ | ❌ |

---

## 🤖 智能体流水线

7 个专职 Agent 组成可持续推进的创作链路；按你选的**工作流模式**自动启用或跳过进阶环节：

```mermaid
flowchart LR
    P["🧭 Planner<br/>策划"] --> W["🌍 Worldbuilder<br/>世界观"]
    W --> C["👤 Character<br/>角色设计"]
    C --> O["📋 Outline<br/>大纲"]
    O --> CW["✍️ Writer<br/>章节写作"]
    CW --> R["🔍 Reviewer<br/>连续性审校"]
    R --> S["🎬 Showrunner<br/>总编"]
    S -. 续写下一章 .-> CW

    classDef optional fill:#fff3cd,stroke:#ffc107,stroke-dasharray: 5 5;
    class W,C,R optional;
```

> 🟡 黄色节点为进阶环节，仅在更高工作流模式下启用。

### 三档工作流模式

| 模式 | 流程 | 适合场景 |
| :--- | :--- | :--- |
| ⚡ `quick` 快速出稿 | Planner → Outline → Writer → Showrunner | 试题材、试风格、先起一版 |
| 🎯 `standard` 标准创作 | + Worldbuilder + Character Designer | 中篇 / 连载，需要完整设定 |
| 💎 `deep` 深度打磨 | + Continuity Reviewer，提高修订轮次 | 长篇、伏笔密集、人设一致性要求高 |

### v2.0 技术架构（简图）

```text
用户请求
   │
   ▼
StoryAgentsGraph  (对外兼容入口)
   │
   ▼
StoryWorkflow     (AgentScope 编排)
   ├─ Planner Agent
   ├─ Worldbuilder / Character  (standard+)
   ├─ Outline Agent
   ├─ Chapter Writer  ◄──┐
   ├─ Continuity Reviewer ┤  (deep 模式可修订回写)
   └─ Showrunner ─────────┘  (Continue → 下一章)
   │
   ▼
成稿 / SSE 流式事件 / 故事持久化
```

---

## 🚀 快速开始

### 云服务器部署（Web/API 版）

服务器运行只需要 `storyagents` 后端和 H5 工作台，`miniprogram/` 目录不会参与 Python 安装或 Docker 构建。

```bash
docker build -t mo-shen .
docker run -d \
  --name mo-shen \
  --restart unless-stopped \
  -p 8000:8000 \
  -e DEEPSEEK_API_KEY="你的API_KEY" \
  -v mo-shen-stories:/app/stories \
  mo-shen
```

访问 `http://服务器公网IP:8000/h5/`。正式部署时建议在前面增加 HTTPS 反向代理，并为服务增加访问控制。

> 说明：小程序源码仍保留在仓库中，但不属于云服务器 Web/API 部署范围。

### 1. 安装

```bash
git clone https://github.com/wwxxzz666/Mo-Shen.git
cd Mo-Shen
pip install -e .
# 或：uv sync
```

> 需要 **Python 3.11+**（AgentScope 2.x 要求）。

### 2. 配置模型

在项目根目录创建 `.env`，填入 API Key（任选其一）：

```env
DEEPSEEK_API_KEY=sk-xxxx
# 或
OPENAI_API_KEY=sk-xxxx
ANTHROPIC_API_KEY=sk-ant-xxxx
GOOGLE_API_KEY=xxxx
```

常用环境变量：

```env
STORYAGENTS_LLM_PROVIDER=deepseek        # deepseek / openai / anthropic / google
STORYAGENTS_DEEP_THINK_LLM=deepseek-chat
STORYAGENTS_QUICK_THINK_LLM=deepseek-chat
STORYAGENTS_WORKFLOW_MODE=standard       # quick / standard / deep
STORYAGENTS_OUTPUT_LANGUAGE=Chinese
```

### 3. 启动 Web 工作台（推荐）

```bash
python -m storyagents.cli serve --port 8000 --mode standard
```

浏览器打开 👉 [http://127.0.0.1:8000/h5/](http://127.0.0.1:8000/h5/)

### 4. 命令行一把生成

```bash
python -m storyagents.cli draft \
  --prompt "写一个发生在海上记忆之城的悬疑故事" \
  --chapters 3 \
  --chapter-length 1500 \
  --mode deep
```

<details>
<summary><b>📦 更多命令</b></summary>

```bash
# 切换工作流模式
python -m storyagents.cli serve --port 8000 --mode quick
python -m storyagents.cli serve --port 8000 --mode deep

# 运行单元测试
python -m pytest tests -q

# 真实 API smoke（需显式开启 + Key）
# PowerShell:
#   $env:STORYAGENTS_RUN_SMOKE="1"
#   $env:DEEPSEEK_API_KEY="sk-..."
python -m pytest tests/test_real_api_smoke.py -m smoke -q
```
</details>

---

## 🧩 核心特性

- **🤖 AgentScope 多智能体协作** — 7 个专职 Agent 接力，状态共享、环节清晰  
- **🎚️ 三档工作流** — 快速出稿 / 标准创作 / 深度打磨  
- **🌊 流式实时输出** — 每个 Agent 节点完成事件可 SSE 推送  
- **💾 故事持久化** — 续写合并、局部编辑回写、历史记录  
- **✏️ 局部编辑与单章重写** — 选区 rewrite / expand / compress / polish 与整章重写 Diff 预览（AgentScope Editor / ChapterRewriter）  
- **🔒 章节锁定与单章回滚** — 服务端强制锁章防误改，改稿/重写自动保留单章上一版随时恢复  
- **🔌 多模型自由切换** — DeepSeek、通义、OpenAI、Claude、Gemini 等  
- **🏠 可本地部署** — 故事数据留在你自己的机器上  
- **📱 三端覆盖** — Web 工作台 / 微信小程序 / 命令行  

---

## 🏗️ 项目结构

```text
Mo-Shen/
├─ storyagents/
│  ├─ orchestration/           # v2.0 核心：AgentScope 编排
│  │  ├─ roles.py              #   7 类创作 Agent
│  │  ├─ editor.py             #   局部编辑
│  │  ├─ workflow.py           #   流水线与修订/续写循环
│  │  ├─ models.py             #   AgentScope 模型工厂
│  │  └─ story_graph.py        #   对外统一入口
│  ├─ graph/                   # 兼容层（转发到 orchestration）
│  ├─ h5/                      # Web 工作台
│  ├─ cli.py                   # CLI
│  └─ server.py                # HTTP API
├─ miniprogram/                # 微信小程序
├─ tests/                      # 单元测试 + 可选 smoke
├─ PRODUCT_ROADMAP.md
└─ RELEASE_NOTES.md
```

---

## 🗺️ 路线图

项目持续迭代（详见 [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md)）：

- ✅ **v2.0 AgentScope 编排迁移**（本分支）
- ✅ 三档工作流（quick / standard / deep）
- ✅ 故事持久化（编辑回写、续写合并）
- ✅ 东方诗意 UI 与移动端适配
- ✅ 每章目标字数控制（300–5000，续写自动继承）
- ✅ 200 字试写、大纲确认与后台任务恢复
- ✅ 微信小程序真实 API 创作流程
- ✅ **v2.0.4 安全、并发与 SSE 稳定性加固**
- ✅ **v2.1 章节级控制** — 确认前编辑大纲、单章重写 Diff 对比、服务端锁章、单章回滚
- 🔜 **v2.2 故事记忆面板** — 人物状态 / 关键事件 / 时间线 / 伏笔与改稿过期提醒  
- 🔜 **v2.3 导入已有稿件** — 导入 TXT / Markdown 分章校对并续写  
- 🔜 **v2.4 模型组合与用量对比** — 按节点配模型，记录真实耗时与 Token 用量  
- 🔜 多版本分支与作者模板库（候选清单）  

> 想要某个功能？欢迎 [提 Issue](https://github.com/wwxxzz666/Mo-Shen/issues) 👋

---

## 🔀 版本与分支

| 版本 | 分支 | 标签 | 说明 |
| :--- | :--- | :--- | :--- |
| **v2.1** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | — | Web 章节级可控编辑：三栏工作台、可编辑分章大纲、单章重写 Diff 对比、服务端强制锁章与单章回滚 |
| **v2.0.4** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.4`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0.4) | 安全性与并发加固、原子存档与 BOM 兼容、SSE `Connection: close` 与残稿防护、`_resolve_mode` 统一、任务淘汰及 84 项回归测试 |
| **v2.0.3** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.3`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.3) | 试写风格继承、摘要归档与章节编号修复、大纲刷新恢复、Web 暂停按钮与小程序真实历史/成稿 |
| **v2-rust** | [`v2-rust`](https://github.com/wwxxzz666/Mo-Shen/tree/v2-rust) | — | 实验性 Rust 重写分支（Tokio + Axum 单二进制，内嵌 H5） |
| **v2.0.2** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.2`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.2) | 小程序优先创作流程、试写与大纲确认、后台任务恢复、东方诗意 UI |
| **v2.0.1** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) / [`agentscope-mo-shen`](https://github.com/wwxxzz666/Mo-Shen/tree/agentscope-mo-shen) | [`v2.0.1`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.1) | 新增每章目标字数控制与相关工程化测试 |
| **v1** | 历史标签 | [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1) | 经典 LangGraph 版 |
| **v2.0** | 历史标签 | [`v2.0`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0) | AgentScope 迁移版本 |

```bash
# 使用最新 v2.1（默认 main）
git clone https://github.com/wwxxzz666/Mo-Shen.git

# 使用持续更新的 AgentScope 分支
git clone -b agentscope-mo-shen https://github.com/wwxxzz666/Mo-Shen.git

# 使用历史 v1 版本
git clone --branch v1 https://github.com/wwxxzz666/Mo-Shen.git
```

---

## 🤝 参与贡献

- 🐛 发现 Bug → [提 Issue](https://github.com/wwxxzz666/Mo-Shen/issues)  
- 💡 有新想法 → 在 Issue 里描述提案  
- 🔧 想写代码 → Fork → 新建分支 → 提 PR  

如果墨神对你有帮助，点个 ⭐ Star 是对作者最大的鼓励～

---

## 📄 License

[MITNC-1.0](LICENSE) © 2026 wwxxzz666

声明与批量迁移脚本见 [知识需要公开化](https://github.com/wwxxzz666/open-knowledge-mitnc)。

**v2.1** 基于 [AgentScope](https://github.com/agentscope-ai/agentscope) 构建。
**v1（历史版本）** 基于 LangGraph / LangChain。
