# 墨神 Mo-Shen

<p align="center">
  <strong>v2.0.3 · 面向 Web 与微信小程序的多智能体小说创作工作台</strong><br>
  <sub>试写风格继承 · 大纲确认与刷新恢复 · 后台生成与暂停 · 7 个专职 AI 智能体协作</sub>
</p>

<p align="center">
  <a href="https://www.rust-lang.org/"><img src="https://img.shields.io/badge/Rust-1.89+-dea584?logo=rust&logoColor=white" alt="Rust"></a>
  <img src="https://img.shields.io/badge/version-v2.0.3--rust-blue" alt="Version">
  <img src="https://img.shields.io/badge/branch-v2--rust-orange" alt="Branch">
  <img src="https://img.shields.io/badge/Runtime-Tokio%20%2B%20Axum-009688" alt="Tokio + Axum">
  <img src="https://img.shields.io/badge/LLM-DeepSeek%20%7C%20OpenAI%20%7C%20Claude%20%7C%20Gemini-ff6b6b" alt="LLM">
  <img src="https://img.shields.io/badge/Platform-Web%20%7C%20%E5%BE%AE%E4%BF%A1%E5%B0%8F%E7%A8%8B%E5%BA%8F%20%7C%20CLI-blue" alt="Platform">
  <a href="https://github.com/the-shop/mitnc/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MITNC--1.0-red.svg" alt="License: MITNC-1.0"></a>
  <a href="https://github.com/wwxxzz666/Mo-Shen/stargazers"><img src="https://img.shields.io/github/stars/wwxxzz666/Mo-Shen?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#-v203-更新日志"><b>🆕 版本更新</b></a> ·
  <a href="#-界面预览"><b>📸 预览</b></a> ·
  <a href="#-快速开始"><b>🚀 快速开始</b></a> ·
  <a href="#-智能体流水线"><b>🤖 架构</b></a> ·
  <a href="#-路线图"><b>🗺️ 路线图</b></a> ·
  <a href="README_EN.md"><b>🌐 English</b></a>
</p>

---

> **墨神 v2.0.3** 把「写小说」拆成专业流水线：**策划 → 世界观 → 角色 → 大纲确认 → 写作 → 审校 → 总编**。
> 每个环节由专职 AI 智能体负责，共享同一份故事状态，接力推进到成稿——而不是把所有事丢给一个模型一次写完。  
>
> 本分支（`v2-rust`）使用 **Rust（Tokio + Axum + Reqwest）** 完整重写了后端多智能体编排引擎、HTTP/SSE 服务、后台任务管理与 CLI，并内嵌 H5 Web 工作台为单一原生二进制，100% 兼容 `v2.0.3` 的 Web/小程序 API 与存档格式。  
> Python AgentScope 版保留在 [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main)；经典 LangGraph 版保留在历史标签 [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1)。
>
> 🏷️ 当前版本：`v2.0.3-rust` · 当前分支：`v2-rust` · ⚡ 单二进制部署见下方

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

## 🆕 v2.0.3 更新日志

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

## 🆕 v2-rust 更新了什么

本分支（`v2-rust`）将后端完整迁移为 **Rust（Tokio + Axum + Reqwest）**，不再依赖 Python 或 AgentScope 运行时。  
产品能力（三档工作流模式、试写风格继承、大纲确认、SSE 流式输出、持久化、H5 工作台）保持完全兼容，并可将 H5 静态资源内嵌进单一原生二进制。

### 版本演进对比

| 模块 | v1 · 历史标签（LangGraph） | main · Python AgentScope 版 | v2-rust · 当前分支（Rust） |
| :--- | :--- | :--- | :--- |
| 多 Agent 编排 | LangGraph `StateGraph` | AgentScope `Agent` + 工作流循环 | **Rust 原生异步流水线**（`src/orchestration/`） |
| 局部编辑 Editor | LangChain LLM 调用 | AgentScope Agent | **Rust `StoryEditor`**（`src/orchestration/editor.rs`） |
| HTTP / SSE 服务 | Python 服务 | Python HTTPServer | **Axum + Tokio**（`src/server/`） |
| 静态资源部署 | 独立目录 | 独立目录 | **`rust-embed` 单二进制内嵌 `h5/`** |
| 运行时 | Python 3.10+ | Python 3.11+ | **Rust 1.89+（编译期）/ 无运行时依赖** |
| 对外 API | CLI / HTTP / H5 | CLI / HTTP / H5 | **兼容 `v2.0.3` API 与存档格式** |

### 本分支主要改动

- ✅ **原生编排层**：`src/orchestration/` 实现 Planner / Worldbuilder / Character / Outline / Writer / Reviewer / Showrunner 流水线与条件路由
- ✅ **多厂商 LLM 客户端**：`src/llm.rs` 统一封装 OpenAI 兼容 / DeepSeek / Anthropic / Gemini 请求与结构化输出
- ✅ **安全与持久化**：`src/storage.rs` 实现原子写入、路径校验、乐观锁版本控制与续写合并
- ✅ **单二进制发布**：`rust-embed` 内嵌 `h5/`（排除 `README.md`），无需外部 Python 环境
- ✅ **构建与 CI**：新增 `Cargo.toml` / `Cargo.lock`、Rust 多阶段 `Dockerfile` 与 GitHub Actions Rust + 前端检查

### 编译要求

```text
Rust >= 1.89
cargo build --release --locked
```

历史 Python v2.0 变更记录见 [RELEASE_NOTES.md](RELEASE_NOTES.md)。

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
| 编排框架 | ✅ Rust 原生工作流（Tokio + Axum） | — | — |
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
StoryWorkflow     (Rust 原生编排)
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

服务器运行只需要 `storyagents` 二进制（已内嵌 H5 工作台），`miniprogram/` 目录不会参与 Rust 编译或 Docker 构建。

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

### 1. 编译安装

```bash
git clone -b v2-rust https://github.com/wwxxzz666/Mo-Shen.git
cd Mo-Shen
cargo build --release
```

> 需要 **Rust 1.89+**（通过 [rustup](https://rustup.rs/) 安装）。编译完成后生成单个可执行文件 `target/release/storyagents`（已通过 `rust-embed` 内嵌 `h5/` 静态资源）。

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
STORYAGENTS_LLM_PROVIDER=deepseek        # deepseek / openai / anthropic / google / qwen / glm / minimax / ollama
STORYAGENTS_DEEP_THINK_LLM=deepseek-chat
STORYAGENTS_QUICK_THINK_LLM=deepseek-chat
STORYAGENTS_WORKFLOW_MODE=standard       # quick / standard / deep
STORYAGENTS_OUTPUT_LANGUAGE=Chinese
```

### 3. 启动 Web 工作台（推荐）

```bash
cargo run --release -- serve --port 8000 --mode standard
# 或直接运行编译产物：
./target/release/storyagents serve --port 8000 --mode standard
```

浏览器打开 👉 [http://127.0.0.1:8000/h5/](http://127.0.0.1:8000/h5/)

### 4. 命令行一把生成

```bash
cargo run --release -- draft \
  --prompt "写一个发生在海上记忆之城的悬疑故事" \
  --chapters 3 \
  --chapter-length 1500 \
  --mode deep
```

<details>
<summary><b>📦 更多命令</b></summary>

```bash
# 切换工作流模式
cargo run -- serve --port 8000 --mode quick
cargo run -- serve --port 8000 --mode deep

# 运行 Rust 单元与集成测试
cargo test

# 运行静态检查与格式检查
cargo clippy --all-targets -- -D warnings
cargo fmt --all -- --check

# 运行前端契约测试（需 Node.js 22+）
node --test tests/frontend/*.test.js
```
</details>

---

## 🧩 核心特性

- **🤖 Rust 原生多智能体协作** — 7 个专职 Agent 接力，状态共享、环节清晰  
- **🎚️ 三档工作流** — 快速出稿 / 标准创作 / 深度打磨  
- **🌊 流式实时输出** — 每个 Agent 节点完成事件可 SSE 推送  
- **💾 故事持久化** — 续写合并、局部编辑回写、历史记录  
- **✏️ 局部编辑** — rewrite / expand / compress / polish（Rust `StoryEditor`）  
- **🔌 多模型自由切换** — DeepSeek、通义、OpenAI、Claude、Gemini 等  
- **🏠 可本地部署** — 故事数据留在你自己的机器上  
- **📱 三端覆盖** — Web 工作台 / 微信小程序 / 命令行  

---

## 🏗️ 项目结构

```text
Mo-Shen/
├─ Cargo.toml                  # Rust 项目配置（二进制名 storyagents）
├─ src/
│  ├─ main.rs                  # Clap CLI（draft / serve）
│  ├─ config.rs                # 环境变量配置、工坊限制、参考作家风格
│  ├─ api_key_env.rs           # 多厂商 API Key 环境变量映射
│  ├─ schemas.rs               # 结构化输出 Schema（serde + schemars）与渲染器
│  ├─ formatting.rs            # 正文归一化、手稿渲染、回退摘要、UTF-8 安全截断
│  ├─ prompts.rs               # 8 角色 Prompt 构建器与试写风格特征提取
│  ├─ llm.rs                   # 统一异步 ChatModel（OpenAI 兼容 / DeepSeek / Anthropic / Gemini）
│  ├─ storage.rs               # JSON 存档原子读写、历史迁移、续写合并
│  ├─ orchestration/           # 7-Agent 多智能体编排与局部编辑
│  │  ├─ state.rs              #   共享故事工作区 StoryState
│  │  ├─ routing.rs            #   审校修订与章节推进条件路由
│  │  ├─ roles.rs              #   7 类专职创作 Agent
│  │  ├─ workflow.rs           #   可暂停/流式多智能体流水线
│  │  └─ editor.rs             #   局部改写 / 扩写 / 精简 / 润色
│  └─ server/                  # Axum HTTP/SSE 服务端
│     ├─ mod.rs                #   路由、CORS、RuntimeFactory
│     ├─ task.rs               #   后台任务状态机、大纲确认、单故事写锁、微秒版本号
│     └─ handlers.rs           #   全部 API 接口与 rust-embed 内嵌 H5
├─ h5/                         # Web 工作台静态资源（编译时内嵌至二进制）
├─ miniprogram/                # 微信小程序（未改动）
├─ tests/                      # Rust 流程/服务端集成测试 + 前端契约测试
├─ Dockerfile                  # Rust 多阶段精简镜像构建
├─ PRODUCT_ROADMAP.md
└─ RELEASE_NOTES.md
```

---

## 🗺️ 路线图

项目持续迭代（详见 [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md)）：

- ✅ **v2-rust 原生 Rust 后端重写**（本分支）
- ✅ 三档工作流（quick / standard / deep）
- ✅ 故事持久化（编辑回写、续写合并）
- ✅ 东方诗意 UI 与移动端适配
- ✅ 每章目标字数控制（300–5000，续写自动继承）
- ✅ 200 字试写、大纲确认与后台任务恢复
- ✅ 微信小程序真实 API 创作流程
- 🔜 章节级控制 — 单章重写、锁定满意章节  
- 🔜 一致性面板 — 角色卡 / 世界规则 / 时间线  
- 🔜 导入已有稿件 — 自动补齐大纲、人物、世界观  
- 🔜 多版本分支 — 同一故事分叉 A/B 剧情线  
- 🔜 作者模板库 — 题材 / 节奏 / 角色模板一键复用  

> 想要某个功能？欢迎 [提 Issue](https://github.com/wwxxzz666/Mo-Shen/issues) 👋

---

## 🔀 版本与分支

| 版本 | 分支 | 标签 | 说明 |
| :--- | :--- | :--- | :--- |
| **v2.0.3-rust** | [`v2-rust`](https://github.com/wwxxzz666/Mo-Shen/tree/v2-rust) | — | Rust（Tokio + Axum + Reqwest）单二进制重写，兼容 `v2.0.3` API 与存档格式 |
| **v2.0.3** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | `v2.0.3` | Python AgentScope 版：试写风格继承、摘要归档与章节编号修复、大纲刷新恢复、Web 暂停按钮与小程序真实历史/成稿 |
| **v2.0.2** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.2`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.2) | 小程序优先创作流程、试写与大纲确认、后台任务恢复、东方诗意 UI |
| **v2.0.1** | [`main`](https://github.com/wwxxzz666/Mo-Shen/tree/main) | [`v2.0.1`](https://github.com/wwxxzz666/Mo-Shen/tree/v2.0.1) | 新增每章目标字数控制与相关工程化测试 |
| **v1** | 历史标签 | [`v1`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v1) | 经典 LangGraph 版 |
| **v2.0** | 历史标签 | [`v2.0`](https://github.com/wwxxzz666/Mo-Shen/releases/tag/v2.0) | Python AgentScope 迁移版本 |

```bash
# 使用 Rust 单二进制分支（本分支）
git clone -b v2-rust https://github.com/wwxxzz666/Mo-Shen.git

# 使用 Python AgentScope 版（默认 main）
git clone https://github.com/wwxxzz666/Mo-Shen.git

# 使用历史 v1 LangGraph 版本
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

**v2.0.3-rust** 基于 Rust（[Tokio](https://tokio.rs/) / [Axum](https://github.com/tokio-rs/axum) / Reqwest）构建。  
`main` 分支（Python 版）基于 [AgentScope](https://github.com/agentscope-ai/agentscope)；**v1（历史版本）** 基于 LangGraph / LangChain。
