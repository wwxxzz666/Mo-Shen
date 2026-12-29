# Release Notes

## 2026-12-29 · v2.1

### Web 章节级可控编辑

- **三栏工作台与移动端目录**：Web 工作台新增左侧章节目录（展示锁定状态与上一版指示点）、中间正文阅读/选区编辑区与右侧按需展开的「工作台检查器」（`大纲` / `重写与对比` / `版本记录`）；`<= 900px` 窄屏改为可收放内联目录，保证阅读宽度无横向溢出；Agent 节点过程仍收在「协作详情」
- **确认前可编辑分章大纲**：`StoryWorkflow._snapshot()` 暴露 `chapter_beats` 并通过 `get_outline_override` 在 `Outline Agent` 产出后、`Chapter Writer` 启动前原地同步 `plot_outline` 与 `chapter_beats`；新增 `POST /api/storyagents/tasks/<id>/outline` 保存大纲草稿（刷新后保持待确认并保留修改），`approve-outline` 兼容空体与内联覆盖；H5 大纲关口支持分章要点与 Markdown 双模式编辑、轮询不覆盖脏草稿、禁止空要点提交，且续写按章位保留 `chapter_beats`
- **单章重写与行级 Diff 对比**：新增 `rewrite_chapter_prompt`、`ChapterRewriter` 与 `create_chapter_rewriter`；新增 `POST /api/storyagents/stories/<id>/chapters/<index>/rewrite`（仅预览不落盘、固定服务端 `backend_url`、传入 1-based 章号/前文摘要/上一章末 500 字/展开后的作者风格引导/连续性备注，并返回 `affects_later_chapters`）与 `POST .../rewrite/accept`（写锁 + 乐观并发 + 锁检查 + 仅替换目标章）；前端新增 LCS 行级 Diff 视图、早期章节后文提示及 `AbortController` / `requestSeq` 防陈旧响应覆盖
- **服务端强制锁章**：新增 `POST /api/storyagents/stories/<id>/chapters/<index>/lock` 持久化 `locked_chapters`；在 `PATCH`（正文/摘要/截断/`final_manuscript`/末章草稿，并拒绝直改 `locked_chapters` 与 `chapter_previous_versions`）、`POST /edit`（带 `story_id` + `chapter_index` 时调模型前即拦截）、`rewrite`、`rewrite/accept`、`rollback` 全面返回 `409 chapter_locked`，解锁后恢复修改
- **单章上一版快照与回滚**：接受单章重写或 `PATCH` 改稿前自动保留该章上一版至 `chapter_previous_versions`；新增 `POST /api/storyagents/stories/<id>/chapters/<index>/rollback` 同步恢复正文、章节摘要与 `final_manuscript`，其余章节逐字不变，恢复后弹出快照（二次回滚返回 `404 no_previous_version`）
- **验证**：新增 `tests/test_v21_features.py`（29 项后端回归）与 6 项前端单测；`pytest` **157 passed, 2 skipped**，前端 `node --test` **32 passed**，`uv lock --check --offline`、`compileall`、`node --check` 全过；完成 `1440×900` 桌面与 `390×844` 窄屏浏览器端到端走查（0 控制台报错、0 网络失败请求）及真实大模型（MiMo `mimo-v2.6-flash`）起稿/润色/单章重写实测（`miniprogram/` 与 `v2-rust` 未改动）

## 2026-12-29 · v2.0.4

### 安全、并发与可靠性加固

- **安全收口**：`build_request_overrides` 移除 `results_dir` 覆盖，`/edit` 固定使用服务端配置的 `backend_url` 并转发 `deepseek_thinking_enabled` / `deepseek_reasoning_effort`（`/preview` 同步转发 `reasoning_effort`）；新增 `validate_story_id` / `_validated_story_path` 拦截盘符前缀、`:`、`..`、控制字符、首尾空白/点与 Windows 保留设备名并统一返回 `400`；`/h5/` 静态路径检查改用 `is_relative_to`；H5 历史列表 `data-id` 增加 `escapeAttr` 转义，`deleteStory` 增加 `encodeURIComponent`
- **存档与并发安全**：`_delete_story` 接入写锁（并发返回 `409 story_locked`）；`_save_story` 改用原子 `open(..., "x")` 预留唯一文件名并清洗标题防止同秒覆盖；支持 `utf-8-sig`（兼容 UTF-8 BOM）；`_list_stories` 轻量化读取，跳过全量章节归一化与全文重渲染
- **一致性与参数校验**：统一 `_resolve_mode`（覆盖参数校验、`StoryTask.snapshot` 与 `_apply_story_metadata`）；`/continue` 强制继承存档 `_workflow_mode` 并停止对 `story_id` 提前 `.trim()`；修复 `PATCH target_chapter_length` 被旧值覆盖；严格校验受保护字段、`chapter_summaries`、畸形/非对象 JSON 与非法 `Content-Length`
- **SSE 收尾与任务生命周期**：`/draft/stream` 与 `/continue` 改用 `Connection: close` 确保 HTTP/1.0 SSE 流结束时正常发送 EOF；仅在收到 `story_complete` 且章节完整时保存与增加 `_continuation_count`；任务完成后清理 `pause_requested` / `awaiting_outline`，终态下 `resume` / `approve-outline` 成为空操作，暂停态与 `saving` 解耦，`StoryTaskRegistry` 按 2 小时 TTL 与 200 上限淘汰终态任务
- **配置、编排与前端健壮性**：修复 `STORYAGENTS_FAST_MODE=false` 死分支与非法数值环境变量崩溃；审校纯文本回退增加词边界与否定词防误判（`is_fallback_approve`）；编辑器空回退改为报错；DeepSeek 空 `reasoning_effort` 不再误升为 `"high"`；`format_recent_summaries` 修复 `limit <= 0`；H5 的 `/draft`、`/tasks`、`/preview`、`/continue` 改为安全解析非 JSON 错误响应；CI 新增 `node --check storyagents/h5/studio_state.js`
- **验证**：新增 `tests/test_v204_regressions.py`（84 项回归用例）；`pytest` **128 passed, 2 skipped**，前端 `node --test` **26 passed**，`uv lock --check --offline` 与 `compileall` 均通过（`miniprogram/` 未改动）

## 2026-12-23 · v2.0.3

### 体验与可靠性修复

- **试写风格真正继承到正式创作**：确认 200 字试写后，前端（Web H5 / 微信小程序）将确认原文作为 `style_reference` 提交给正式任务与草稿接口，编排层自动提取叙事视角、句式节奏、对话密度与段落节奏，并连同样例一并传入写手提示词与故事存档；续写时自动继承
- **章节摘要归档与章末反转保留**：修复总编（Showrunner）归档时忽略连续性审校摘要的问题，并在无审校的快速/标准模式下改用“开头 + 结尾”双端回退摘要；续写上下文改用已归档摘要并附带上一章章尾原文，避免章末反转丢失
- **章节编号偏移修复**：修复 `format_recent_summaries` 1-based 枚举再次 `+ 1` 导致的章节号整体偏大一位问题
- **大纲确认与任务恢复闭环**：任务状态快照 `GET /api/storyagents/tasks/{id}` 新增 `state` 字段（含 `plot_outline`、`completed_nodes`、章节与产物），页面刷新或游标已消费后仍可完整恢复大纲内容；遇到重启失效的 404 任务时自动清理并提示重新创作
- **Web 端暂停按钮可见性修复**：将 `#stop-button` 从隐藏的设置区迁入运行视图 `#studio-run-view`，新增完成/失败后的「新建创作」返回入口，并修复 `.chat-header` 多余的 `</details>` 标签
- **微信小程序历史与成稿去演示化**：历史页接入真实 `GET/DELETE /api/storyagents/stories` 接口，成稿页移除假演示小说并支持按 `story_id` 读取真实成稿，补齐加载、空态与重试交互

### 文档与工程质量

- 中文 README 首屏补入现有产品截图，统一 `MITNC-1.0` Source-available 与本地/云端模型数据边界表述
- 补充试写继承、摘要归档、章节编号、任务大纲恢复、续写上下文与暂停按钮布局回归测试

## 2026-08-13 · v2.0.2

### 用户创作流程

- 三种模式重新命名并按使用目的拆分为灵感工坊、故事工坊和长篇工坊
- 增加约 200 字风格试写，确认风格后才开始正式创作
- 故事工坊和长篇工坊增加大纲确认关口
- 正文逐章展示，Agent 节点与日志收进“协作详情”
- 三个工坊均允许自定义章节数，每章最多 5000 字

### 后台任务与恢复

- 新增独立创作任务与 `task_id`
- 支持任务状态查询、事件游标、暂停、恢复和大纲确认
- 页面退出或网络中断后可恢复已有任务，不重复生成已完成内容
- 暂停在当前 Agent 步骤完成后生效，保护章节和共享故事状态

### 微信小程序

- 工作室从定时器模拟数据切换为真实 HTTP API
- 接入试写、正式任务、大纲确认、暂停恢复和成稿读取
- 增加本地草稿和活动任务恢复
- 使用适合触屏和纵向小屏的东方诗意界面

### 工程质量

- 增强小说章节格式规范化和成稿完整性校验
- 增加后台任务、大纲确认、请求边界和前端 SSE 测试
- Python 测试 20 项通过，前端测试 4 项通过；真实模型 smoke 保持为显式启用

## 2026-07-29 · v2.0（分支 agentscope-mo-shen）

### 版本分轨

- 默认分支 `main` → 经典 LangGraph 版，标签 **`v1`**
- 分支 `agentscope-mo-shen` → AgentScope 版，标签 **`v2.0`**
- README 按双版本结构展示：对照表、架构说明、克隆方式

### 运行时（相对 v1）

- 多智能体协作编排从 **LangGraph** 切换为 **AgentScope 2.x**
- 新增 `storyagents/orchestration/`：角色 Agent、共享故事状态、条件路由与章节循环
- 局部编辑 **Editor** 迁到 AgentScope
- 清理旧 `agents/` / LangGraph `graph/` 实现与 `llm_clients/`
- 移除 LangChain 运行时依赖
- 仍保留 `quick` / `standard` / `deep` 与 CLI / HTTP / H5 接口
- `StoryAgentsGraph` API 兼容
- Python **3.11+**
- 真实 API smoke：`tests/test_real_api_smoke.py`（`STORYAGENTS_RUN_SMOKE=1`）

## 2026-06-01

### UI Refresh

- H5 工作台升级为黑金液态玻璃风格
- 首页、工作台、历史页和编辑弹窗统一为新的视觉语言
- 新增工作流模式选择区，模式说明与界面状态同步可见

### Story Persistence

- 生成完成后返回并保存 `story_id`
- 局部编辑后的正文可直接回写原故事项目
- 续写结果会自动合并回原故事，不再只停留在流式展示
- 历史记录保留创建时间、更新时间和模式信息

### Workflow Modes

- 新增三档模式：`quick` / `standard` / `deep`
- `quick` 走最短四节点链路，适合快速起稿
- `standard` 增加世界观与角色设计
- `deep` 进一步加入连续性审校，并自动提高修订轮次下限
- 前端会根据模式切换智能体列表与可见产物标签

### Docs

- README 重写为新版首页说明
- README 已补入可线上展示的界面截图
- 增加本文件，便于后续继续累积版本记录
