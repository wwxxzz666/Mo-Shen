const AGENTS = [
  { name: "策划编辑", role: "把你的灵感压缩成一份明确、可执行的创作需求。" },
  { name: "剧情架构师", role: "生成章节节拍，确保故事持续前进。" },
  { name: "章节写手", role: "扩写为正文，让人物真正开口与行动。" },
  { name: "总编", role: "最终拍板，决定通过、续章或返工。" },
];

const AGENT_LIBRARY = {
  "Planner": { name: "策划编辑", role: "把你的灵感压缩成一份明确、可执行的创作需求。" },
  "Worldbuilder": { name: "世界观设计师", role: "补齐世界规则、氛围母题和叙事约束，让故事更稳。" },
  "Character Designer": { name: "角色设计师", role: "整理主角弧线、关系张力和人物说话方式。" },
  "Outline Agent": { name: "剧情架构师", role: "生成章节节拍，确保故事持续向前推进。" },
  "Chapter Writer": { name: "章节写手", role: "扩写为正文，让人物真正开口与行动。" },
  "Continuity Reviewer": { name: "连续性审校", role: "检查设定、人设和伏笔是否前后一致。" },
  "Showrunner": { name: "总编", role: "最后拍板，决定通过、返工或继续打磨。" },
};

const WORKFLOW_MODES = {
  quick: {
    label: "灵感工坊",
    chip: "4 节点",
    summary: "直接从 brief 到章节出稿，适合试题材、试节奏和快速起篇。",
    logIntro: "当前是「快速出稿」模式，会走四段式创作流程，优先把故事尽快成形。",
    agents: ["Planner", "Outline Agent", "Chapter Writer", "Showrunner"],
    artifacts: ["storyBrief", "outline", "chapter", "manuscript"],
    limits: { maxChapters: null, maxChapterLength: 5000, maxContinuationChapters: 3, maxContinuations: 2 },
    phases: [
      { label: "正在整理创作需求...", target: 16 },
      { label: "正在规划章节大纲...", target: 42 },
      { label: "正在撰写正文初稿...", target: 78 },
      { label: "正在收束并生成成稿...", target: 96 },
    ],
  },
  standard: {
    label: "故事工坊",
    chip: "6 节点",
    summary: "补齐世界观和角色层，再进入大纲与正文，更适合中篇和稳定连载。",
    logIntro: "当前是「标准创作」模式，会先补设定和角色，再推进大纲与正文。",
    agents: ["Planner", "Worldbuilder", "Character Designer", "Outline Agent", "Chapter Writer", "Showrunner"],
    artifacts: ["storyBrief", "world", "characters", "outline", "chapter", "manuscript"],
    limits: { maxChapters: null, maxChapterLength: 5000, maxContinuationChapters: 5, maxContinuations: 2 },
    phases: [
      { label: "正在整理创作需求...", target: 12 },
      { label: "正在扩展世界观与角色设定...", target: 38 },
      { label: "正在规划章节大纲...", target: 62 },
      { label: "正在撰写正文初稿...", target: 86 },
      { label: "正在汇总并整理成稿...", target: 96 },
    ],
  },
  deep: {
    label: "长篇工坊",
    chip: "7 节点",
    summary: "在标准模式上加入连续性审校，更适合长篇、伏笔密集和一致性要求高的项目。",
    logIntro: "当前是「深度打磨」模式，会额外加入连续性审校，优先保证人设与设定稳定。",
    agents: ["Planner", "Worldbuilder", "Character Designer", "Outline Agent", "Chapter Writer", "Continuity Reviewer", "Showrunner"],
    artifacts: ["storyBrief", "world", "characters", "outline", "chapter", "manuscript"],
    limits: { maxChapters: null, maxChapterLength: 5000, maxContinuationChapters: null, maxContinuations: null },
    phases: [
      { label: "正在整理创作需求...", target: 10 },
      { label: "正在扩展世界观与角色设定...", target: 34 },
      { label: "正在规划章节大纲...", target: 58 },
      { label: "正在撰写正文初稿...", target: 80 },
      { label: "正在进行连续性审校...", target: 92 },
      { label: "正在整理最终成稿...", target: 96 },
    ],
  },
};

const MODE_PRESETS = {
  quick: [
    { label: "灵感速写", tag: "15 MIN", genre: "都市 / 短篇", tone: "轻快、直接、有画面感", audience: "全年龄", prompt: "写一个三幕结构的短篇故事，用一个强烈场景快速建立人物、冲突和结尾反转。" },
    { label: "悬念开场", tag: "HOOK FIRST", genre: "悬疑 / 推理", tone: "冷静、紧张、节奏明快", audience: "成年向", prompt: "写一个以神秘事件开场的短篇悬疑故事，第一段就抛出问题，并在结尾留下钩子。" },
    { label: "一章试读", tag: "PILOT", genre: "科幻 / 近未来", tone: "克制、锋利、带科技感", audience: "成年向", prompt: "写一章适合作为长篇试读的科幻故事，突出主角、世界规则和一个必须立刻解决的危机。" },
  ],
  standard: [
    { label: "连载起稿", tag: "SERIES", genre: "都市 / 成长", tone: "细腻、稳定、带情绪推进", audience: "全年龄", prompt: "规划一部适合连载的成长故事，先建立人物关系和日常世界，再逐步引出主线冲突。" },
    { label: "世界观搭建", tag: "WORLD BUILD", genre: "奇幻 / 冒险", tone: "宏大、清晰、富有探索感", audience: "全年龄", prompt: "构建一个规则明确的奇幻世界，设计势力、资源、禁忌和主角必须承担的使命。" },
    { label: "人物群像", tag: "ENSEMBLE", genre: "现实 / 群像", tone: "真实、克制、关系复杂", audience: "成年向", prompt: "创作一组彼此牵动的角色，让每个人都有独立目标，并通过共同事件推动关系变化。" },
  ],
  deep: [
    { label: "长篇工程", tag: "LONG FORM", genre: "史诗 / 奇幻", tone: "厚重、沉浸、伏笔密集", audience: "成年向", prompt: "设计一部多线并进的长篇故事，建立历史、阵营、人物弧光与可回收的长期伏笔。" },
    { label: "连续性审校", tag: "CANON CHECK", genre: "悬疑 / 长篇", tone: "严谨、压迫、逻辑导向", audience: "成年向", prompt: "创作一个线索密集的长篇悬疑项目，明确时间线、证据链、人物动机和真相揭示节奏。" },
    { label: "多线叙事", tag: "MULTI-THREAD", genre: "科幻 / 社会寓言", tone: "冷峻、复杂、具有思辨性", audience: "成年向", prompt: "构建一个多视角科幻故事，让不同角色面对同一系统危机，并在最终章节汇合各条叙事线。" },
  ],
};

/* ---- Style Presets ---- */
const STYLE_PRESETS = {
  wuxia: {
    genre: "武侠 / 江湖",
    tone: "豪迈、侠义、江湖气",
    audience: "成年向",
    prompt_hint: "写一个武侠故事，主角是一名落魄剑客，被迫卷入江湖纷争。",
  },
  detective: {
    genre: "悬疑 / 推理",
    tone: "冷峻、克制、暗流涌动",
    audience: "成年向",
    prompt_hint: "写一个推理故事，一桩看似简单的命案背后隐藏着惊人真相。",
  },
  murakami: {
    genre: "都市 / 文学",
    tone: "疏离、迷幻、超现实",
    audience: "成年向",
    prompt_hint: "写一个都市故事，主角在东京的酒吧遇到一个神秘女人。",
  },
  healing: {
    genre: "治愈 / 日常",
    tone: "温暖、细腻、感动",
    audience: "全年龄",
    prompt_hint: "写一个治愈故事，主角经营一家深夜食堂，每个客人都有自己的故事。",
  },
  cyberpunk: {
    genre: "科幻 / 赛博朋克",
    tone: "黑暗、高科技、低生活",
    audience: "成年向",
    prompt_hint: "写一个赛博朋克故事，主角是一名黑客，在霓虹灯下的都市中寻找真相。",
  },
  xianxia: {
    genre: "仙侠 / 玄幻",
    tone: "飘逸、大气、仙气",
    audience: "全年龄",
    prompt_hint: "写一个仙侠故事，主角是一名修仙者，踏上寻找天道的旅程。",
  },
};

const ARTIFACT_DEFS = [
  { key: "storyBrief", label: "需求", title: "故事需求" },
  { key: "world", label: "设定", title: "世界设定" },
  { key: "characters", label: "角色", title: "角色关系" },
  { key: "outline", label: "大纲", title: "章节大纲" },
  { key: "chapter", label: "章节", title: "当前章节" },
  { key: "manuscript", label: "成稿", title: "最终稿" },
];

const StudioState = window.StoryAgentsStudioState;

const state = {
  artifacts: {},
  activeArtifact: "storyBrief",
  selectedChapterIndex: 0,
  title: "",
  storyId: null,
  storyVersionLoaded: false,
  storyUpdatedAt: null,
  storyBaseChapterCount: null,
  lockedChapters: [],
  chapterBeats: [],
  chapterPreviousVersions: {},
  mode: "quick",
  chapters: [],
  chapterSummaries: [],
  continuityNotes: "",
  targetChapterLength: 1500,
  taskId: null,
  taskCursor: 0,
  seenEventCursor: 0,
  taskStatus: "idle",
  pauseRequested: false,
  isGenerating: false,
  isContinuing: false,
  continuationSaveState: "idle",
  inspectorOpen: false,
  inspectorTab: "outline",
  inspectorOutlineMode: "beats",
  outlineDraft: {
    taskId: null,
    storyId: null,
    mode: "beats",
    beats: [],
    markdown: "",
    baseMarkdown: "",
    beatsClearedByMarkdown: false,
    dirty: false,
    saving: false,
    statusText: "",
    statusKind: "",
  },
  rewrite: StudioState.createRewriteState(),
  rewriteBusy: false,
  rewriteAcceptBusy: false,
  rollbackBusy: false,
  lockingChapterIndex: null,
  preview: StudioState.createPreviewState(),
  editSave: StudioState.createEditSaveState(),
};

const form = document.querySelector("#story-form");
const promptInput = document.querySelector("#prompt");
const chapterSlider = document.querySelector("#chapters");
const chapterCount = document.querySelector("#chapter-count");
const chapterLengthSlider = document.querySelector("#chapter-length");
const chapterLengthCount = document.querySelector("#chapter-length-count");
const modeGrid = document.querySelector("#mode-grid");
const modeSummary = document.querySelector("#mode-summary");
const modePresets = document.querySelector("#mode-presets");
const modePresetsHint = document.querySelector("#mode-presets-hint");
const chips = Array.from(document.querySelectorAll(".chip"));
const submitButton = document.querySelector("#submit-button");
const previewButton = document.querySelector("#preview-button");
const stylePreview = document.querySelector("#style-preview");
const stylePreviewText = document.querySelector("#style-preview-text");
const retryPreviewButton = document.querySelector("#retry-preview-button");
const confirmPreviewButton = document.querySelector("#confirm-preview-button");
const outlineGate = document.querySelector("#outline-gate");
const outlineGateContent = document.querySelector("#outline-gate-content");
const outlineModeToggle = document.querySelector("#outline-mode-toggle");
const outlineGateStatus = document.querySelector("#outline-gate-status");
const outlineBeatsEditor = document.querySelector("#outline-beats-editor");
const outlineRawEditor = document.querySelector("#outline-raw-editor");
const outlineGateTextarea = document.querySelector("#outline-gate-textarea");
const saveOutlineDraftButton = document.querySelector("#save-outline-draft-button");
const approveOutlineButton = document.querySelector("#approve-outline-button");
const workbenchShell = document.querySelector("#workbench-shell");
const chapterDrawerToggle = document.querySelector("#chapter-drawer-toggle");
const chapterDrawerBackdrop = document.querySelector("#chapter-drawer-backdrop");
const chapterSidebar = document.querySelector("#chapter-sidebar");
const collapseSidebarBtn = document.querySelector("#collapse-sidebar-btn");
const chapterSidebarList = document.querySelector("#chapter-sidebar-list");
const chapterSidebarEmpty = document.querySelector("#chapter-sidebar-empty");
const lockedChapterBanner = document.querySelector("#locked-chapter-banner");
const unlockActiveChapterBtn = document.querySelector("#unlock-active-chapter-btn");
const toggleInspectorBtn = document.querySelector("#toggle-inspector-btn");
const inspectorPanel = document.querySelector("#inspector-panel");
const closeInspectorBtn = document.querySelector("#close-inspector-btn");
const inspectorOutlineModeToggle = document.querySelector("#inspector-outline-mode-toggle");
const inspectorOutlineHint = document.querySelector("#inspector-outline-hint");
const inspectorOutlineStatus = document.querySelector("#inspector-outline-status");
const inspectorBeatsEditor = document.querySelector("#inspector-beats-editor");
const inspectorOutlineTextarea = document.querySelector("#inspector-outline-textarea");
const inspectorOutlineActions = document.querySelector("#inspector-outline-actions");
const inspectorSaveOutlineBtn = document.querySelector("#inspector-save-outline-btn");
const rewriteTargetLabel = document.querySelector("#rewrite-target-label");
const rewriteTargetLock = document.querySelector("#rewrite-target-lock");
const rewriteInstructionInput = document.querySelector("#rewrite-instruction");
const rewriteDisabledReason = document.querySelector("#rewrite-disabled-reason");
const rewriteGenerateBtn = document.querySelector("#rewrite-generate-btn");
const rewriteCancelBtn = document.querySelector("#rewrite-cancel-btn");
const rewriteErrorEl = document.querySelector("#rewrite-error");
const rewritePreviewBox = document.querySelector("#rewrite-preview-box");
const rewriteLaterWarning = document.querySelector("#rewrite-later-warning");
const rewriteChangesSummary = document.querySelector("#rewrite-changes-summary");
const rewriteDiffTruncated = document.querySelector("#rewrite-diff-truncated");
const rewriteDiffView = document.querySelector("#rewrite-diff-view");
const rewriteAcceptBtn = document.querySelector("#rewrite-accept-btn");
const rewriteDiscardBtn = document.querySelector("#rewrite-discard-btn");
const versionsTargetLabel = document.querySelector("#versions-target-label");
const versionsTargetLock = document.querySelector("#versions-target-lock");
const versionsContent = document.querySelector("#versions-content");
const versionsErrorEl = document.querySelector("#versions-error");
const rollbackChapterBtn = document.querySelector("#rollback-chapter-btn");
const editToolbarLockedNote = document.querySelector("#edit-toolbar-locked-note");
const reconnectTaskButton = document.querySelector("#reconnect-task-button");
const newStoryButton = document.querySelector("#new-story-button");
const runState = document.querySelector("#run-state");
const agentList = document.querySelector("#agent-list");
const artifactTabs = document.querySelector("#artifact-tabs");
const artifactContent = document.querySelector("#artifact-content");
const saveStatusBar = document.querySelector("#save-status-bar");
const saveStatusPill = document.querySelector("#save-status-pill");
const retrySaveButton = document.querySelector("#retry-save-button");
const editModalError = document.querySelector("#edit-modal-error");
const activityLog = document.querySelector("#activity-log");
const workflowGraph = document.querySelector("#workflow-graph");
const topbarStreamText = document.querySelector("#topbar-stream-text");
const mapStatusText = document.querySelector("#map-status-text");
const agentCardTemplate = document.querySelector("#agent-card-template");
const progressPanel = document.querySelector("#progress-panel");
const progressFill = document.querySelector("#progress-fill");
const progressPercent = document.querySelector("#progress-percent");
const progressStage = document.querySelector("#progress-stage");
const progressTitle = document.querySelector("#progress-title");

let progressValue = 0;
let previewAbortController = null;
let activePollRunId = 0;
let activeContinueRunId = 0;
let activeContinueAbortController = null;
let activeContinuePreflightSeq = 0;
let activeContinuePreflightAbort = null;
let activeWorkbenchEpoch = 0;
let activeEditRequestSeq = 0;
let activeRewriteAbortController = null;
let activeLockRequestId = 0;
let activeRollbackRequestId = 0;
let activeRewriteAcceptRequestId = 0;

function resetTransientChapterActionFlags() {
  activeLockRequestId += 1;
  activeRollbackRequestId += 1;
  activeRewriteAcceptRequestId += 1;
  state.lockingChapterIndex = null;
  state.rollbackBusy = false;
  state.rewriteAcceptBusy = false;
}

function isMobileWorkbench() {
  return window.matchMedia("(max-width: 900px)").matches;
}

async function readJsonSafely(response) {
  let raw = "";
  try {
    raw = await response.text();
  } catch (_) {
    return { raw: "", data: null };
  }
  if (!raw || !raw.trim()) {
    return { raw: "", data: null };
  }
  try {
    return { raw, data: JSON.parse(raw) };
  } catch (_) {
    return { raw, data: null };
  }
}

function formatApiErrorMessage(status, data, raw, fallback) {
  const code = typeof data?.code === "string" ? data.code : "";
  if (status === 409) {
    if (code === "chapter_locked") {
      return data?.error || "当前章节已锁定，请先解锁后再执行此操作。";
    }
    if (code === "version_conflict") {
      return data?.error || "存档已在其他页面更新，存在版本冲突，请重新加载最新存档后再试。";
    }
    if (code === "story_locked") {
      return data?.error || "该作品正在后台更新或续写中，暂不可修改，请稍后再试。";
    }
  }
  if (data && typeof data.error === "string" && data.error.trim()) {
    return data.error.trim();
  }
  const snippet = String(raw || "").trim().slice(0, 180);
  if (snippet) {
    return `${fallback || `HTTP ${status}`}：${snippet}`;
  }
  return fallback || `请求失败（HTTP ${status}）`;
}

function isChapterLockedAt(index) {
  return StudioState.isChapterLocked(state.lockedChapters, index);
}

function isActiveChapterLocked() {
  if (!Array.isArray(state.chapters) || state.chapters.length === 0) {
    return false;
  }
  return isChapterLockedAt(state.selectedChapterIndex);
}

function resetOutlineDraft() {
  state.outlineDraft = {
    taskId: null,
    storyId: null,
    mode: "beats",
    beats: [],
    markdown: "",
    baseMarkdown: "",
    beatsClearedByMarkdown: false,
    dirty: false,
    saving: false,
    statusText: "",
    statusKind: "",
  };
}

function getRewritePreviewPayload() {
  const rs = state.rewrite;
  if (!rs || typeof rs !== "object") return null;
  if (rs.status !== "ready") return null;
  if (typeof rs.rewrittenText !== "string" || !rs.rewrittenText) return null;
  return rs;
}

function clearActiveRewritePreview({ clearInstruction = false, keepError = false } = {}) {
  if (activeRewriteAbortController) {
    activeRewriteAbortController.abort();
    activeRewriteAbortController = null;
  }
  const prevError = keepError ? (state.rewrite?.error || rewriteErrorEl?.textContent || "") : "";
  state.rewrite = StudioState.clearRewritePreview(state.rewrite);
  state.rewriteBusy = false;
  if (clearInstruction && rewriteInstructionInput) {
    rewriteInstructionInput.value = "";
  }
  if (rewriteErrorEl) {
    rewriteErrorEl.textContent = prevError;
    rewriteErrorEl.classList.toggle("is-hidden", !prevError);
  }
  renderInspectorRewrite();
}

function syncChapterDrawerAriaExpanded() {
  if (!workbenchShell || !chapterDrawerToggle) return;
  if (isMobileWorkbench()) {
    chapterDrawerToggle.setAttribute(
      "aria-expanded",
      String(workbenchShell.classList.contains("is-drawer-open")),
    );
  } else {
    chapterDrawerToggle.setAttribute(
      "aria-expanded",
      String(!workbenchShell.classList.contains("is-sidebar-collapsed")),
    );
  }
}

function setMobileDrawerOpen(isOpen) {
  if (!workbenchShell) return;
  workbenchShell.classList.toggle("is-drawer-open", Boolean(isOpen));
  chapterDrawerBackdrop?.classList.toggle("is-hidden", !isOpen);
  syncChapterDrawerAriaExpanded();
}

function setInspectorOpen(isOpen, tab = null) {
  state.inspectorOpen = Boolean(isOpen);
  if (tab) {
    state.inspectorTab = tab;
  }
  if (inspectorPanel) {
    inspectorPanel.classList.toggle("is-hidden", !state.inspectorOpen);
  }
  if (workbenchShell) {
    workbenchShell.classList.toggle("has-inspector-open", state.inspectorOpen);
  }
  if (toggleInspectorBtn) {
    toggleInspectorBtn.classList.toggle("is-active", state.inspectorOpen);
    toggleInspectorBtn.setAttribute("aria-expanded", String(state.inspectorOpen));
    toggleInspectorBtn.textContent = state.inspectorOpen ? "收起检查器" : "检查器";
  }
  if (state.inspectorOpen) {
    renderInspector();
  }
}

function selectChapter(index, options = {}) {
  const { switchToChapterTab = false, closeMobileDrawer = false, scrollToSection = false } = options;
  if (!Array.isArray(state.chapters) || state.chapters.length === 0) return;
  const clamped = Math.max(0, Math.min(Number(index) || 0, state.chapters.length - 1));
  const changed = clamped !== state.selectedChapterIndex;
  state.selectedChapterIndex = clamped;
  state.artifacts.chapter = state.chapters[clamped] || "";
  if (changed) {
    clearActiveRewritePreview();
    if (versionsErrorEl) {
      versionsErrorEl.textContent = "";
      versionsErrorEl.classList.add("is-hidden");
    }
  }
  if (switchToChapterTab) {
    state.activeArtifact = "chapter";
    renderArtifactTabs();
  }
  renderArtifactContent();
  if (scrollToSection && state.activeArtifact === "manuscript") {
    const sectionEl = artifactContent?.querySelector(`.manuscript-chapter[data-chapter-index="${clamped}"]`);
    sectionEl?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  if (closeMobileDrawer && isMobileWorkbench()) {
    setMobileDrawerOpen(false);
  }
}

function bumpWorkbenchEpoch() {
  activeWorkbenchEpoch += 1;
  return activeWorkbenchEpoch;
}

function cancelContinuePreflight() {
  activeContinuePreflightSeq += 1;
  if (activeContinuePreflightAbort) {
    activeContinuePreflightAbort.abort();
    activeContinuePreflightAbort = null;
  }
}

function cancelActiveContinuation() {
  cancelContinuePreflight();
  activeContinueRunId += 1;
  if (activeContinueAbortController) {
    activeContinueAbortController.abort();
    activeContinueAbortController = null;
  }
  bumpWorkbenchEpoch();
  state.isContinuing = false;
  state.continuationSaveState = "idle";
}

function invalidateEditRequests() {
  activeEditRequestSeq += 1;
}

function confirmDiscardUnsavedEdits(actionLabel) {
  if (!StudioState.hasUnsavedChanges(state.editSave)) {
    return true;
  }
  const confirmed = window.confirm(
    `当前作品有尚未保存的修改，继续${actionLabel}将丢失这些修改。\n\n点击「取消」返回重试保存，点击「确定」放弃未保存修改。`,
  );
  if (!confirmed) {
    if (!document.querySelector("#view-studio")?.classList.contains("is-active")) {
      switchView("studio");
      showStudioRunView(true);
    }
    setArtifactPanelOpen(true);
    renderSaveStatusUi();
    if (retrySaveButton && !retrySaveButton.classList.contains("is-hidden")) {
      retrySaveButton.classList.remove("is-highlighted");
      void retrySaveButton.offsetWidth;
      retrySaveButton.classList.add("is-highlighted");
      retrySaveButton.scrollIntoView({ behavior: "smooth", block: "nearest" });
      retrySaveButton.focus();
    }
    return false;
  }
  return true;
}

function createTaskPollError(message, { httpStatus = null, isNetworkError = false } = {}) {
  const err = new Error(message);
  err.httpStatus = httpStatus;
  err.isNetworkError = isNetworkError;
  err.pollKind = StudioState.classifyTaskPollError({ httpStatus, isNetworkError });
  return err;
}

function normalizeWorkflowMode(mode) {
  return Object.prototype.hasOwnProperty.call(WORKFLOW_MODES, mode) ? mode : "quick";
}

function getWorkflowConfig(mode = state.mode) {
  return WORKFLOW_MODES[normalizeWorkflowMode(mode)];
}

function getActiveAgents(mode = state.mode) {
  return getWorkflowConfig(mode).agents.map((node) => ({ node, ...AGENT_LIBRARY[node] }));
}

function getNodeToAgentMap(mode = state.mode) {
  return getWorkflowConfig(mode).agents.reduce((acc, node, index) => {
    acc[node] = index;
    return acc;
  }, {});
}

function getVisibleArtifactDefs(mode = state.mode) {
  const visibleKeys = new Set(getWorkflowConfig(mode).artifacts);
  return ARTIFACT_DEFS.filter((artifact) => visibleKeys.has(artifact.key));
}

const STUDIO_COPY = {
  quick: {
    kicker: "灵感工坊 / QUICK",
    title: "把一个想法，快速变成故事",
    description: "适合试题材、试风格和快速起稿。只要写下你的核心想法，智能体会直接推进到可读初稿。",
    promptTitle: "故事需求 / 大纲",
    promptHint: "写下人物、场景、冲突、结局方向，或任何还没成形的想法。",
    placeholder: "例如：一个失去记忆的剑客，在暴雨夜收到一封来自未来的信……",
  },
  standard: {
    kicker: "故事工坊 / STANDARD",
    title: "先搭好故事，再开始写",
    description: "适合中篇和稳定连载。智能体会先补齐世界、角色与大纲，再进入章节创作。",
    promptTitle: "故事需求 / 大纲",
    promptHint: "描述你想讲的故事，以及你希望读者记住的核心冲突。",
    placeholder: "例如：一座只在午夜出现的城市，收留所有不愿醒来的人……",
  },
  deep: {
    kicker: "长篇工坊 / DEEP",
    title: "让复杂的长篇，保持清晰",
    description: "适合长篇、群像和伏笔密集的项目。智能体会增加连续性审校，持续维护设定和人物弧线。",
    promptTitle: "故事需求 / 大纲",
    promptHint: "尽量写清楚世界规则、人物关系、主线冲突和你想埋下的长期伏笔。",
    placeholder: "例如：在被海水淹没的记忆城，七个阵营争夺最后一枚真实的记忆……",
  },
};

function updateStudioCopy() {
  const copy = STUDIO_COPY[normalizeWorkflowMode(state.mode)];
  if (!copy) return;
  const header = document.querySelector(".studio-left-panel .panel-header");
  header?.querySelector(".panel-kicker")?.replaceChildren(copy.kicker);
  header?.querySelector(".panel-title")?.replaceChildren(copy.title);
  const description = document.querySelector("#studio-description");
  if (description) description.textContent = copy.description;
  const promptSection = promptInput?.closest(".panel-section");
  promptSection?.querySelector(".section-title")?.replaceChildren(copy.promptTitle);
  promptInput?.setAttribute("placeholder", copy.placeholder);
  const oldSummary = document.querySelector("#mode-summary");
  if (oldSummary) oldSummary.textContent = copy.description;
  const hint = promptSection?.querySelector(".section-caption");
  if (hint) hint.textContent = copy.promptHint;
}

function setArtifactPanelOpen(isOpen) {
  const panel = document.querySelector("#artifact-panel");
  const showArtifactsBtn = document.querySelector("#show-artifacts");
  if (!panel) return;
  panel.classList.toggle("is-collapsed", !isOpen);
  if (isOpen) {
    panel.style.visibility = "";
    panel.style.opacity = "";
  }
  if (showArtifactsBtn) {
    showArtifactsBtn.textContent = isOpen ? "收起档案" : "创作档案";
  }
}

function showStudioRunView(isRunning) {
  document.body.classList.toggle("is-running", isRunning);
  document.querySelector(".studio-layout")?.classList.toggle("is-run-view", isRunning);
  document.querySelector("#studio-setup-view")?.classList.toggle("is-hidden", isRunning);
  document.querySelector("#studio-run-view")?.classList.toggle("is-hidden", !isRunning);
  document.querySelector("#workflow-map-panel")?.classList.toggle("is-hidden", !isRunning);
  document.querySelector("#studio-chat-shell")?.classList.toggle("is-hidden", !isRunning);
  document.querySelector("#studio-output")?.classList.toggle("is-hidden", !isRunning);
  if (!isRunning) setArtifactPanelOpen(false);
}

function openStudio(mode, { updateHash = true } = {}) {
  if (!confirmDiscardUnsavedEdits("切换工坊")) {
    return;
  }
  cancelActiveContinuation();
  bumpWorkbenchEpoch();
  activePollRunId += 1;
  taskPollCancelled = true;
  state.isGenerating = false;
  state.storyVersionLoaded = false;
  state.storyUpdatedAt = null;
  state.storyBaseChapterCount = null;
  state.lockedChapters = [];
  state.chapterBeats = [];
  state.chapterPreviousVersions = {};
  resetTransientChapterActionFlags();
  clearActiveRewritePreview({ clearInstruction: true });
  resetOutlineDraft();
  invalidateEditRequests();
  reconnectTaskButton?.classList.add("is-hidden");
  state.editSave = StudioState.createEditSaveState();
  renderSaveStatusUi();
  setWorkflowMode(mode, {
    rerenderAgents: true,
    rerenderArtifacts: true,
    resetActivityHint: true,
    invalidatePreview: true,
  });
  showStudioRunView(false);
  switchView("studio");
  window.scrollTo({ top: 0, behavior: "smooth" });
  if (updateHash) window.history.replaceState(null, "", `#studio/${normalizeWorkflowMode(mode)}`);
}

function updateWorkflowModeUi() {
  const mode = normalizeWorkflowMode(state.mode);
  const config = getWorkflowConfig(mode);
  updateStudioCopy();
  applyWorkshopLimits(config);
  if (modeSummary) {
    modeSummary.textContent = `${config.label} · ${config.summary}`;
  }
  if (modeGrid) {
    modeGrid.querySelectorAll(".mode-card").forEach((card) => {
      const isActive = card.dataset.mode === mode;
      card.classList.toggle("is-selected", isActive);
      const input = card.querySelector('input[type="radio"]');
      if (input) {
        input.checked = isActive;
      }
    });
  }
}

function applyWorkshopLimits(config) {
  const limits = config.limits;
  if (chapterSlider && chapterCount) {
    const requested = Math.max(1, Number(chapterSlider.value) || 1);
    const chapters = limits.maxChapters ? Math.min(requested, limits.maxChapters) : requested;
    chapterSlider.value = String(chapters);
    if (limits.maxChapters) {
      chapterSlider.max = String(limits.maxChapters);
      chapterSlider.title = `最多 ${limits.maxChapters} 章`;
      chapterCount.textContent = `${chapters} 章 · 最多 ${limits.maxChapters} 章`;
    } else {
      chapterSlider.removeAttribute("max");
      chapterSlider.title = "章节数不设上限";
      chapterCount.textContent = `${chapters} 章 · 不设上限`;
    }
  }

  if (chapterLengthSlider && chapterLengthCount) {
    const requested = Math.max(300, Number(chapterLengthSlider.value) || 1500);
    const length = Math.min(requested, limits.maxChapterLength);
    chapterLengthSlider.max = String(limits.maxChapterLength);
    chapterLengthSlider.value = String(length);
    chapterLengthSlider.title = `每章最多 ${limits.maxChapterLength} 字`;
    chapterLengthCount.textContent = `${length} 字 · 最多 ${limits.maxChapterLength} 字`;
  }
}

function renderModePresets() {
  if (!modePresets) return;
  const mode = normalizeWorkflowMode(state.mode);
  const presets = MODE_PRESETS[mode] || [];
  modePresets.innerHTML = "";
  if (modePresetsHint) {
    modePresetsHint.textContent = `${getWorkflowConfig(mode).label} · 选择一个固定方案快速开始`;
  }
  presets.forEach((preset) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mode-preset-card";
    button.innerHTML = `<span class="mode-preset-tag">${preset.tag}</span><strong>${preset.label}</strong><small>${preset.genre} · ${preset.tone}</small>`;
    button.addEventListener("click", () => {
      const genre = document.querySelector("#genre");
      const tone = document.querySelector("#tone");
      const audience = document.querySelector("#audience");
      if (genre) genre.value = preset.genre;
      if (tone) tone.value = preset.tone;
      if (audience) audience.value = preset.audience;
      if (promptInput) {
        promptInput.value = preset.prompt;
        promptInput.focus();
      }
      modePresets.querySelectorAll(".mode-preset-card").forEach((card) => card.classList.remove("is-selected"));
      button.classList.add("is-selected");
      invalidatePreviewConfirmation();
    });
    modePresets.appendChild(button);
  });
}

function setWorkflowMode(mode, options = {}) {
  const {
    rerenderAgents = false,
    rerenderArtifacts = false,
    resetActivityHint = false,
    invalidatePreview = false,
    preservePreview = false,
  } = options;
  const prevMode = normalizeWorkflowMode(state.mode);
  const nextMode = normalizeWorkflowMode(mode);
  state.mode = nextMode;
  updateWorkflowModeUi();
  renderModePresets();
  if (!preservePreview && (invalidatePreview || nextMode !== prevMode)) {
    invalidatePreviewConfirmation();
  }
  if (rerenderAgents) {
    renderAgentCards();
    resetAgentStatuses();
  }
  if (rerenderArtifacts) {
    renderArtifactTabs();
    renderArtifactContent();
  }
  if (resetActivityHint) {
    resetLog();
  }
}

const PROGRESS_PHASES = [
  { label: "正在整理创作需求...", target: 12 },
  { label: "正在规划章节大纲...", target: 36 },
  { label: "正在撰写正文初稿...", target: 72 },
  { label: "正在整理最终成稿...", target: 96 },
];

/* ---- View Switching ---- */
function switchView(viewName) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("is-active"));
  const target = document.querySelector(`#view-${viewName}`);
  if (target) target.classList.add("is-active");
  if (viewName !== "studio") document.body.classList.remove("is-running");

  document.querySelectorAll(".topbar-item").forEach((btn) => {
    const isStudio = viewName === "studio" && btn.dataset.studioMode === normalizeWorkflowMode(state.mode);
    const isLegacyStudio = btn.dataset.view === "studio" && !btn.dataset.studioMode;
    btn.classList.toggle("is-active", isStudio || (!isLegacyStudio && !btn.dataset.studioMode && btn.dataset.view === viewName));
  });
}

document.querySelectorAll(".topbar-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (btn.dataset.view) switchView(btn.dataset.view);
  });
});

document.querySelectorAll("[data-goto]").forEach((el) => {
  el.addEventListener("click", () => {
    if (el.dataset.goto) switchView(el.dataset.goto);
  });
});

document.querySelectorAll("[data-studio-mode]").forEach((el) => {
  el.addEventListener("click", () => openStudio(el.dataset.studioMode));
});

function openStudioFromHash() {
  const match = window.location.hash.match(/^#studio\/(quick|standard|deep)$/);
  if (match) openStudio(match[1], { updateHash: false });
}

window.addEventListener("hashchange", openStudioFromHash);

/* ---- Utilities ---- */
function setProgress(value, label, titleText = null) {
  progressValue = Math.max(0, Math.min(100, Number(value) || 0));
  if (titleText !== null && progressTitle) {
    progressTitle.textContent = titleText;
  }
  progressPanel.classList.remove("is-hidden");
  progressFill.style.width = `${progressValue}%`;
  progressPercent.textContent = `${Math.round(progressValue)}%`;
  progressStage.textContent = label || "";
  const progressbar = progressPanel.querySelector(".progress-track");
  progressbar?.setAttribute("aria-valuenow", String(Math.round(progressValue)));
}

function finishProgress(label = "已生成完成", title = "创作完成") {
  setProgress(100, label, title);
}

function failProgress(label = "生成失败，请稍后重试", title = "创作失败") {
  setProgress(Math.min(99, Math.max(progressValue, 12)), label, title);
}

function resetProgress() {
  progressValue = 0;
  progressPanel.classList.add("is-hidden");
  progressFill.style.width = "0%";
  progressPercent.textContent = "0%";
  progressStage.textContent = "正在准备创作任务...";
  if (progressTitle) {
    progressTitle.textContent = "生成中";
  }
}

/* ---- Agent Cards ---- */
function renderAgentCards() {
  agentList.innerHTML = "";
  if (workflowGraph) workflowGraph.innerHTML = "";
  getActiveAgents().forEach((agent, index) => {
    const fragment = agentCardTemplate.content.cloneNode(true);
    const card = fragment.querySelector(".agent-card");
    card.dataset.agent = agent.node;
    fragment.querySelector(".agent-index").textContent = String(index + 1).padStart(2, "0");
    fragment.querySelector(".agent-name").textContent = agent.name;
    fragment.querySelector(".agent-role").textContent = agent.role;
    agentList.appendChild(fragment);

    if (workflowGraph) {
      if (index > 0) {
        const link = document.createElement("span");
        link.className = "workflow-link";
        workflowGraph.appendChild(link);
      }
      const node = document.createElement("div");
      node.className = "workflow-node";
      node.dataset.agent = agent.node;
      node.innerHTML = `<span class="workflow-node-index">${String(index + 1).padStart(2, "0")}</span><strong>${agent.name}</strong><small>${agent.node}</small>`;
      workflowGraph.appendChild(node);
    }
  });
}

function setAgentStatus(index, statusText, className) {
  const cards = Array.from(document.querySelectorAll(".agent-card"));
  cards.forEach((card) => {
    card.classList.remove("is-active");
  });
  const card = cards[index];
  if (!card) {
    return;
  }
  const badge = card.querySelector(".agent-status");
  badge.textContent = statusText;
  if (className === "active") {
    card.classList.add("is-active");
  }
  if (className === "done") {
    card.classList.remove("is-active");
    card.classList.add("is-done");
  }
  const agent = getActiveAgents()[index];
  const graphNode = agent && workflowGraph?.querySelector(`[data-agent="${CSS.escape(agent.node)}"]`);
  if (graphNode) {
    graphNode.classList.toggle("is-active", className === "active");
    graphNode.classList.toggle("is-done", className === "done");
  }
  if (mapStatusText && className === "active") mapStatusText.textContent = "RUNNING";
}

function resetAgentStatuses() {
  Array.from(document.querySelectorAll(".agent-card")).forEach((card) => {
    card.classList.remove("is-active", "is-done");
    card.querySelector(".agent-status").textContent = "待命";
  });
}

/* ---- Activity Log ---- */
function pushLog(title, message) {
  const item = document.createElement("div");
  item.className = "activity-item";
  const strong = document.createElement("strong");
  strong.textContent = String(title ?? "");
  const paragraph = document.createElement("p");
  paragraph.textContent = String(message ?? "");
  item.appendChild(strong);
  item.appendChild(paragraph);
  activityLog.prepend(item);
  if (topbarStreamText) topbarStreamText.textContent = `${title} // ${message}`;
}

function resetLog() {
  activityLog.innerHTML = "";
  pushLog("系统就绪", getWorkflowConfig().logIntro);
}

/* ---- Save Status UI ---- */
function renderSaveStatusUi() {
  if (!saveStatusBar || !saveStatusPill || !retrySaveButton) return;
  const badge = StudioState.deriveSaveStatusBadge({
    storyId: state.storyId,
    chapters: state.chapters,
    editSave: state.editSave || StudioState.createEditSaveState(),
    isContinuing: state.isContinuing,
    continuationSaveState: state.continuationSaveState,
  });
  saveStatusPill.classList.remove("is-unsaved", "is-saving", "is-saved");

  if (!badge.visible) {
    saveStatusBar.classList.add("is-hidden");
    retrySaveButton.classList.add("is-hidden");
    retrySaveButton.disabled = false;
    return;
  }

  saveStatusBar.classList.remove("is-hidden");
  if (badge.stateClass) {
    saveStatusPill.classList.add(badge.stateClass);
  }
  saveStatusPill.textContent = badge.text;
  saveStatusPill.title = badge.title || "";
  retrySaveButton.classList.toggle("is-hidden", !badge.showRetry);
  retrySaveButton.disabled = Boolean(badge.retryDisabled);
}

/* ---- Artifacts ---- */
function hasArtifactContent(key) {
  if (key === "chapter") {
    return state.chapters.length > 0 || Boolean(state.artifacts.chapter);
  }
  if (key === "manuscript") {
    return state.chapters.length > 0 || Boolean(state.artifacts.manuscript);
  }
  const value = state.artifacts[key];
  return Array.isArray(value) ? value.length > 0 : Boolean(value);
}

function renderArtifactTabs() {
  const visibleArtifacts = getVisibleArtifactDefs();
  const currentIsVisible = visibleArtifacts.some((artifact) => artifact.key === state.activeArtifact);
  if (!currentIsVisible) {
    if (hasArtifactContent("manuscript") && visibleArtifacts.some((a) => a.key === "manuscript")) {
      state.activeArtifact = "manuscript";
    } else {
      const firstWithContent = visibleArtifacts.find((a) => hasArtifactContent(a.key));
      state.activeArtifact = firstWithContent?.key || visibleArtifacts[0]?.key || "storyBrief";
    }
  }
  artifactTabs.innerHTML = "";
  visibleArtifacts.forEach((artifact) => {
    const button = document.createElement("button");
    button.className = `artifact-tab${artifact.key === state.activeArtifact ? " is-active" : ""}`;
    button.type = "button";
    button.textContent = artifact.label;
    button.dataset.key = artifact.key;
    button.addEventListener("click", () => {
      state.activeArtifact = artifact.key;
      renderArtifactTabs();
      renderArtifactContent();
    });
    artifactTabs.appendChild(button);
  });
}

function renderArtifactContent() {
  const visibleArtifacts = getVisibleArtifactDefs();
  const active = visibleArtifacts.find((item) => item.key === state.activeArtifact) || visibleArtifacts[0];
  if (!active) {
    artifactContent.innerHTML = "";
    renderChapterSidebar();
    renderLockedBanner();
    renderInspector();
    return;
  }
  const wrapper = document.createElement("div");
  wrapper.className = "artifact-card";

  if (active.key === "chapter") {
    const hasChapters = Array.isArray(state.chapters) && state.chapters.length > 0;
    const fallbackDraft = state.artifacts.chapter || "";
    if (!hasChapters && !fallbackDraft) {
      wrapper.innerHTML = `
        <h3>${escapeHtml(active.title)}</h3>
        <p>这里会显示对应阶段生成的内容。先发起一次故事生成吧。</p>
      `;
      artifactContent.innerHTML = "";
      artifactContent.appendChild(wrapper);
      renderChapterSidebar();
      renderLockedBanner();
      renderInspector();
      return;
    }

    const heading = document.createElement("h3");
    heading.textContent = hasChapters
      ? `${active.title} · 第 ${Math.min(state.selectedChapterIndex, state.chapters.length - 1) + 1} 章`
      : active.title;
    wrapper.appendChild(heading);

    if (hasChapters) {
      state.selectedChapterIndex = Math.max(
        0,
        Math.min(state.selectedChapterIndex, state.chapters.length - 1),
      );
      const selectorBar = document.createElement("div");
      selectorBar.className = "chapter-selector-bar";
      selectorBar.setAttribute("role", "tablist");
      selectorBar.setAttribute("aria-label", "章节选择");
      state.chapters.forEach((_, idx) => {
        const chBtn = document.createElement("button");
        chBtn.type = "button";
        const chLocked = isChapterLockedAt(idx);
        chBtn.className = `chapter-selector-btn${idx === state.selectedChapterIndex ? " is-active" : ""}${chLocked ? " is-locked" : ""}`;
        chBtn.dataset.chapterIndex = String(idx);
        chBtn.textContent = `第 ${idx + 1} 章`;
        chBtn.addEventListener("click", () => {
          selectChapter(idx);
        });
        selectorBar.appendChild(chBtn);
      });
      wrapper.appendChild(selectorBar);

      const hint = document.createElement("p");
      hint.className = "artifact-edit-hint";
      const editable = StudioState.canEditChapters({
        storyId: state.storyId,
        isContinuing: state.isContinuing,
        isGenerating: state.isGenerating,
        chapters: state.chapters,
        storyVersionLoaded: state.storyVersionLoaded,
        continuationSaveState: state.continuationSaveState,
      });
      const activeLocked = isActiveChapterLocked();
      hint.textContent = state.isContinuing
        ? "续写进行中，暂不可编辑正文，完成后自动同步最新存档。"
        : state.isGenerating
          ? "创作完成并保存存档后即可选中文字编辑。"
          : state.storyId && (!state.storyVersionLoaded || state.continuationSaveState === "unconfirmed")
            ? "尚未同步到最新服务端存档，请从历史重新打开该作品后再编辑。"
            : activeLocked
              ? "此章已锁定，仅可查看。解锁后才能编辑、重写或恢复版本。"
              : !editable
                ? "创作完成并保存存档后即可选中文字编辑。"
                : "选中章节内任意文字可直接修改或调用 AI 改写，保存后自动同步全文与摘要。";
      wrapper.appendChild(hint);

      const pre = document.createElement("pre");
      pre.className = "artifact-chapter-text";
      pre.dataset.chapterIndex = String(state.selectedChapterIndex);
      pre.textContent = state.chapters[state.selectedChapterIndex] || "";
      wrapper.appendChild(pre);
    } else {
      const pre = document.createElement("pre");
      pre.textContent = fallbackDraft;
      wrapper.appendChild(pre);
    }

    artifactContent.innerHTML = "";
    artifactContent.appendChild(wrapper);
    renderSaveStatusUi();
    renderChapterSidebar();
    renderLockedBanner();
    renderInspector();
    return;
  }

  if (active.key === "manuscript") {
    const hasChapters = Array.isArray(state.chapters) && state.chapters.length > 0;
    const manuscriptText =
      (hasChapters ? StudioState.renderManuscriptFromChapters(state.chapters) : "") ||
      state.artifacts.manuscript ||
      "";
    if (!hasChapters && !manuscriptText) {
      wrapper.innerHTML = `
        <h3>${escapeHtml(active.title)}</h3>
        <p>这里会显示对应阶段生成的内容。先发起一次故事生成吧。</p>
      `;
      artifactContent.innerHTML = "";
      artifactContent.appendChild(wrapper);
      renderChapterSidebar();
      renderLockedBanner();
      renderInspector();
      return;
    }

    const heading = document.createElement("h3");
    heading.textContent = state.title ? `${active.title} · ${state.title}` : active.title;
    wrapper.appendChild(heading);

    if (hasChapters) {
      const hint = document.createElement("p");
      hint.className = "artifact-edit-hint";
      const editable = StudioState.canEditChapters({
        storyId: state.storyId,
        isContinuing: state.isContinuing,
        isGenerating: state.isGenerating,
        chapters: state.chapters,
        storyVersionLoaded: state.storyVersionLoaded,
        continuationSaveState: state.continuationSaveState,
      });
      hint.textContent = state.isContinuing
        ? "续写进行中，暂不可编辑正文，完成后自动同步最新存档。"
        : state.isGenerating
          ? "创作完成并保存存档后即可选中文字编辑。"
          : state.storyId && (!state.storyVersionLoaded || state.continuationSaveState === "unconfirmed")
            ? "尚未同步到最新服务端存档，请从历史重新打开该作品后再编辑。"
            : !editable
              ? "创作完成并保存存档后即可选中文字编辑。"
              : "选中任意章节中的文字即可精准修改该处内容，不影响其他章节。已锁定章节仅可查看。";
      wrapper.appendChild(hint);

      const listEl = document.createElement("div");
      listEl.className = "manuscript-chapters";
      state.chapters.forEach((chapterBody, idx) => {
        const chLocked = isChapterLockedAt(idx);
        const section = document.createElement("section");
        section.className = `manuscript-chapter${chLocked ? " is-locked" : ""}`;
        section.dataset.chapterIndex = String(idx);

        const headRow = document.createElement("div");
        headRow.className = "manuscript-chapter-head";

        const chTitle = document.createElement("h4");
        chTitle.className = "manuscript-chapter-heading";
        chTitle.textContent = `第 ${idx + 1} 章`;
        headRow.appendChild(chTitle);

        if (chLocked) {
          const badge = document.createElement("span");
          badge.className = "chapter-lock-badge";
          badge.textContent = "已锁定";
          headRow.appendChild(badge);
        }

        const pre = document.createElement("pre");
        pre.className = "artifact-chapter-text";
        pre.dataset.chapterIndex = String(idx);
        pre.textContent = String(chapterBody ?? "");

        section.appendChild(headRow);
        section.appendChild(pre);
        listEl.appendChild(section);
      });
      wrapper.appendChild(listEl);
    } else {
      const pre = document.createElement("pre");
      pre.textContent = manuscriptText;
      wrapper.appendChild(pre);
    }

    artifactContent.innerHTML = "";
    artifactContent.appendChild(wrapper);

    if (manuscriptText) {
      const bar = document.createElement("div");
      bar.className = "export-bar";
      const txtBtn = document.createElement("button");
      txtBtn.type = "button";
      txtBtn.className = "export-btn";
      txtBtn.textContent = "导出 TXT";
      txtBtn.addEventListener("click", exportTxt);
      const docxBtn = document.createElement("button");
      docxBtn.type = "button";
      docxBtn.className = "export-btn";
      docxBtn.textContent = "导出 DOCX";
      docxBtn.addEventListener("click", exportDocx);
      bar.appendChild(txtBtn);
      bar.appendChild(docxBtn);
      artifactContent.appendChild(bar);
    }
    renderSaveStatusUi();
    renderChapterSidebar();
    renderLockedBanner();
    renderInspector();
    return;
  }

  const content = state.artifacts[active.key];
  if (!content) {
    wrapper.innerHTML = `
      <h3>${escapeHtml(active.title)}</h3>
      <p>这里会显示对应阶段生成的内容。先发起一次故事生成吧。</p>
    `;
    artifactContent.innerHTML = "";
    artifactContent.appendChild(wrapper);
    renderChapterSidebar();
    renderLockedBanner();
    renderInspector();
    return;
  }

  const heading = document.createElement("h3");
  heading.textContent = active.title;
  wrapper.appendChild(heading);
  if (Array.isArray(content)) {
    const list = document.createElement("ul");
    content.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      list.appendChild(li);
    });
    wrapper.appendChild(list);
  } else {
    const pre = document.createElement("pre");
    pre.textContent = content;
    wrapper.appendChild(pre);
  }

  artifactContent.innerHTML = "";
  artifactContent.appendChild(wrapper);
  renderSaveStatusUi();
  renderChapterSidebar();
  renderLockedBanner();
  renderInspector();
}

/* ---- Export ---- */
function getExportFilename(ext) {
  const raw = state.title || "未命名故事";
  const safe = raw.replace(/[\\/*?:"<>|]/g, "").slice(0, 60);
  return `${safe || "story"}.${ext}`;
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function exportTxt() {
  const text =
    (Array.isArray(state.chapters) && state.chapters.length > 0
      ? StudioState.renderManuscriptFromChapters(state.chapters)
      : "") ||
    state.artifacts.manuscript ||
    "";
  if (!text) return;
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  triggerDownload(blob, getExportFilename("txt"));
}

async function exportDocx() {
  const text =
    (Array.isArray(state.chapters) && state.chapters.length > 0
      ? StudioState.renderManuscriptFromChapters(state.chapters)
      : "") ||
    state.artifacts.manuscript ||
    "";
  if (!text) return;

  const { Document, Paragraph, TextRun, Packer, HeadingLevel, AlignmentType } = docx;

  const lines = text.split("\n");
  const children = [];

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      children.push(new Paragraph({ text: "" }));
      continue;
    }
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)/);
    if (headingMatch) {
      const level = headingMatch[1].length === 1 ? HeadingLevel.HEADING_1
        : headingMatch[1].length === 2 ? HeadingLevel.HEADING_2
        : HeadingLevel.HEADING_3;
      children.push(new Paragraph({
        heading: level,
        alignment: level === HeadingLevel.HEADING_1 ? AlignmentType.CENTER : AlignmentType.LEFT,
        children: [new TextRun({ text: headingMatch[2], bold: true, font: "Microsoft YaHei" })],
      }));
    } else {
      children.push(new Paragraph({
        children: [new TextRun({ text: trimmed, font: "Microsoft YaHei", size: 24 })],
        spacing: { line: 360 },
      }));
    }
  }

  const doc = new Document({
    sections: [{ children }],
  });
  const blob = await Packer.toBlob(doc);
  triggerDownload(blob, getExportFilename("docx"));
}

/* ---- Run State ---- */
function setRunState(text, className) {
  runState.textContent = text;
  runState.classList.remove("is-running", "is-done", "is-error");
  if (className) {
    runState.classList.add(className);
  }
  if (mapStatusText) {
    mapStatusText.textContent =
      className === "is-running"
        ? "RUNNING"
        : className === "is-done"
          ? "COMPLETE"
          : className === "is-error"
            ? "ERROR"
            : "STANDBY";
  }
}

function scrollToOutput() {
  const el = document.querySelector(".studio-output");
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ---- v2.1 Chapter Sidebar, Inspector, Outline Draft, Rewrite & Rollback ---- */
function renderLockedBanner() {
  if (!lockedChapterBanner) return;
  const shouldShow =
    Array.isArray(state.chapters) &&
    state.chapters.length > 0 &&
    (state.activeArtifact === "chapter" || state.activeArtifact === "manuscript") &&
    isActiveChapterLocked();
  lockedChapterBanner.classList.toggle("is-hidden", !shouldShow);
  if (unlockActiveChapterBtn) {
    const canUnlock = Boolean(
      state.storyId &&
      state.storyVersionLoaded &&
      !state.isGenerating &&
      !state.isContinuing &&
      !StudioState.hasUnsavedChanges(state.editSave) &&
      state.lockingChapterIndex !== state.selectedChapterIndex,
    );
    unlockActiveChapterBtn.disabled = !canUnlock;
    unlockActiveChapterBtn.textContent =
      state.lockingChapterIndex === state.selectedChapterIndex ? "解锁中…" : "解锁本章";
  }
}

function renderChapterSidebar() {
  if (!chapterSidebarList || !chapterSidebarEmpty) return;
  const chapters = Array.isArray(state.chapters) ? state.chapters : [];
  chapterSidebarList.innerHTML = "";
  chapterSidebarEmpty.classList.toggle("is-hidden", chapters.length > 0);
  if (chapters.length === 0) return;

  const canLock = Boolean(
    state.storyId &&
    state.storyVersionLoaded &&
    Number.isInteger(state.storyBaseChapterCount) &&
    !state.isGenerating &&
    !state.isContinuing &&
    !StudioState.hasUnsavedChanges(state.editSave),
  );

  chapters.forEach((_, idx) => {
    const locked = isChapterLockedAt(idx);
    const hasPrev = StudioState.hasChapterPreviousVersion(state.chapterPreviousVersions, idx);
    const isActive = idx === state.selectedChapterIndex;
    const isLockBusy = state.lockingChapterIndex === idx;

    const item = document.createElement("div");
    item.className = `chapter-sidebar-item${isActive ? " is-active" : ""}${locked ? " is-locked" : ""}`;
    item.dataset.chapterIndex = String(idx);

    const selectBtn = document.createElement("button");
    selectBtn.type = "button";
    selectBtn.className = "chapter-sidebar-select";
    selectBtn.setAttribute("aria-current", isActive ? "true" : "false");
    const beatHint = typeof state.chapterBeats[idx] === "string" ? state.chapterBeats[idx].trim() : "";
    if (beatHint) {
      selectBtn.title = `第 ${idx + 1} 章：${beatHint.slice(0, 80)}`;
    }

    const label = document.createElement("span");
    label.className = "chapter-sidebar-label";
    label.textContent = `第 ${idx + 1} 章`;
    selectBtn.appendChild(label);

    const badges = document.createElement("span");
    badges.className = "chapter-sidebar-badges";
    if (hasPrev) {
      const dot = document.createElement("span");
      dot.className = "chapter-prev-dot";
      dot.title = "有上一版本可恢复";
      dot.setAttribute("aria-label", "有上一版本可恢复");
      badges.appendChild(dot);
    }
    if (locked) {
      const lockBadge = document.createElement("span");
      lockBadge.className = "chapter-lock-badge";
      lockBadge.textContent = "已锁";
      badges.appendChild(lockBadge);
    }
    if (badges.childElementCount > 0) {
      selectBtn.appendChild(badges);
    }

    selectBtn.addEventListener("click", () => {
      selectChapter(idx, {
        switchToChapterTab: state.activeArtifact !== "manuscript",
        scrollToSection: state.activeArtifact === "manuscript",
        closeMobileDrawer: true,
      });
    });

    const lockBtn = document.createElement("button");
    lockBtn.type = "button";
    lockBtn.className = `chapter-lock-toggle${locked ? " is-locked" : ""}`;
    lockBtn.disabled = !canLock || isLockBusy;
    lockBtn.textContent = isLockBusy ? "…" : locked ? "🔒" : "🔓";
    lockBtn.title = locked ? `解锁第 ${idx + 1} 章` : `锁定第 ${idx + 1} 章`;
    lockBtn.setAttribute("aria-label", locked ? `解锁第 ${idx + 1} 章` : `锁定第 ${idx + 1} 章`);
    lockBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleChapterLock(idx, !locked);
    });

    item.appendChild(selectBtn);
    item.appendChild(lockBtn);
    chapterSidebarList.appendChild(item);
  });
}

async function toggleChapterLock(chapterIndex, nextLocked) {
  if (!state.storyId || !state.storyVersionLoaded || !Number.isInteger(state.storyBaseChapterCount)) {
    pushLog("暂不可锁定", "请先打开已保存且版本已同步的作品后再锁定或解锁章节。");
    return;
  }
  if (state.isGenerating || state.isContinuing || StudioState.hasUnsavedChanges(state.editSave)) {
    pushLog("暂不可锁定", "当前有任务运行中或存在未保存修改，请稍后再试。");
    return;
  }
  if (state.lockingChapterIndex !== null) return;

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const reqLockId = ++activeLockRequestId;
  const isStale = () =>
    reqLockId !== activeLockRequestId ||
    reqEpoch !== activeWorkbenchEpoch ||
    state.storyId !== reqStoryId;

  state.lockingChapterIndex = chapterIndex;
  renderChapterSidebar();
  renderLockedBanner();

  try {
    const response = await fetch(
      `/api/storyagents/stories/${encodeURIComponent(reqStoryId)}/chapters/${chapterIndex}/lock`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          locked: Boolean(nextLocked),
          expected_updated_at: typeof state.storyUpdatedAt === "string" ? state.storyUpdatedAt : "",
          expected_chapter_count: state.storyBaseChapterCount,
        }),
      },
    );
    if (isStale()) return;

    const { raw, data } = await readJsonSafely(response);
    if (isStale()) return;

    if (!response.ok) {
      const msg = formatApiErrorMessage(response.status, data, raw, "切换章节锁定状态失败");
      pushLog("锁定操作失败", msg);
      addSystemMessage(`切换第 ${chapterIndex + 1} 章锁定状态失败：${msg}`);
      if (state.inspectorTab === "rewrite" && rewriteErrorEl) {
        rewriteErrorEl.textContent = msg;
        rewriteErrorEl.classList.remove("is-hidden");
      } else if (state.inspectorTab === "versions" && versionsErrorEl) {
        versionsErrorEl.textContent = msg;
        versionsErrorEl.classList.remove("is-hidden");
      }
      return;
    }

    const chapterCount = Number.isInteger(data?.chapter_count) ? data.chapter_count : state.chapters.length;
    state.lockedChapters = StudioState.normalizeLockedChapters(data?.locked_chapters, chapterCount);
    if (typeof data?._updated_at === "string") {
      state.storyUpdatedAt = data._updated_at.trim();
    }
    state.storyBaseChapterCount = chapterCount;

    if (nextLocked && chapterIndex === state.selectedChapterIndex) {
      document.querySelector("#edit-toolbar")?.classList.add("is-hidden");
    }

    pushLog(
      nextLocked ? "章节已锁定" : "章节已解锁",
      `第 ${chapterIndex + 1} 章已${nextLocked ? "锁定（仅可查看）" : "解锁（恢复编辑、重写与回滚）"}。`,
    );
  } catch (error) {
    if (isStale()) return;
    pushLog("锁定操作失败", `网络或系统错误：${error.message}`);
  } finally {
    if (reqLockId === activeLockRequestId) {
      state.lockingChapterIndex = null;
      if (!isStale()) {
        renderArtifactContent();
      }
    }
  }
}

function getOutlinePayloadFromDraft() {
  const draft = state.outlineDraft;
  if (draft.mode === "markdown") {
    const md = String(draft.markdown || "");
    const parsedBeats = StudioState.parseOutlineBeats(md);
    if (parsedBeats.length > 0) {
      return { plot_outline: md, chapter_beats: parsedBeats };
    }
    if (draft.beatsClearedByMarkdown || !md.trim()) {
      return { plot_outline: md };
    }
    return {
      plot_outline: md,
      chapter_beats: draft.beats.slice(),
    };
  }
  const beats = Array.isArray(draft.beats) ? draft.beats.map((b) => String(b ?? "")) : [];
  const baseMd = draft.baseMarkdown || draft.markdown || "";
  const renderedMd = StudioState.renderOutlineFromBeats(baseMd, beats);
  return {
    plot_outline: renderedMd,
    chapter_beats: beats,
  };
}

function validateOutlineDraftForSubmit() {
  const draft = state.outlineDraft;
  if (draft.mode !== "beats") {
    return true;
  }
  const beats = Array.isArray(draft.beats) ? draft.beats : [];
  if (beats.some((beat) => !String(beat ?? "").trim())) {
    draft.statusText = "章节要点不能为空，请填写或删除空白条目。";
    draft.statusKind = "error";
    renderOutlineGateEditor();
    renderInspectorOutline();
    return false;
  }
  return true;
}

function renderOutlineStatusEl(el) {
  if (!el) return;
  const draft = state.outlineDraft;
  el.classList.remove("is-hidden", "is-error", "is-dirty");
  if (!draft.statusText) {
    el.textContent = "";
    el.classList.add("is-hidden");
    return;
  }
  el.textContent = draft.statusText;
  if (draft.statusKind === "error") el.classList.add("is-error");
  if (draft.statusKind === "dirty") el.classList.add("is-dirty");
}

function buildEditableBeatList(container, beats, { readOnly = false, onChange, onAddBeat }) {
  if (!container) return;
  container.innerHTML = "";
  const list = Array.isArray(beats) ? beats : [];
  if (list.length === 0) {
    const empty = document.createElement("p");
    empty.className = "inspector-hint";
    empty.textContent = readOnly ? "暂无分章要点，可切换到 Markdown 查看完整大纲。" : "暂未拆出分章要点，可点击下方添加或切换到 Markdown 编辑。";
    container.appendChild(empty);
  } else {
    list.forEach((beat, idx) => {
      const row = document.createElement("div");
      row.className = "outline-beat-row";

      const label = document.createElement("label");
      label.className = "outline-beat-label";
      label.textContent = `第 ${idx + 1} 章要点`;

      const textarea = document.createElement("textarea");
      textarea.className = "outline-beat-input";
      textarea.rows = 2;
      textarea.value = String(beat ?? "");
      textarea.readOnly = readOnly;
      textarea.dataset.beatIndex = String(idx);
      textarea.placeholder = `填写第 ${idx + 1} 章的核心冲突与推进要点…`;

      if (!readOnly && onChange) {
        textarea.addEventListener("input", () => {
          onChange(idx, textarea.value, textarea);
        });
      }

      row.appendChild(label);
      row.appendChild(textarea);
      container.appendChild(row);
    });
  }

  if (!readOnly && onAddBeat) {
    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "outline-button inspector-mini-btn";
    addBtn.textContent = "+ 添加章节要点";
    addBtn.addEventListener("click", onAddBeat);
    container.appendChild(addBtn);
  }
}

function handleOutlineBeatInput(idx, value, sourceEl) {
  const draft = state.outlineDraft;
  draft.beats[idx] = String(value ?? "");
  draft.beatsClearedByMarkdown = false;
  const nextMd = StudioState.renderOutlineFromBeats(draft.baseMarkdown || draft.markdown || "", draft.beats);
  draft.markdown = nextMd;
  draft.dirty = true;
  draft.statusText = "有未保存的大纲修改";
  draft.statusKind = "dirty";
  if (outlineGateContent) outlineGateContent.textContent = nextMd;
  if (outlineGateTextarea && outlineGateTextarea !== sourceEl) {
    outlineGateTextarea.value = nextMd;
  }
  if (inspectorOutlineTextarea && inspectorOutlineTextarea !== sourceEl) {
    inspectorOutlineTextarea.value = nextMd;
  }
  // Mirror to sibling beat editor without replacing the focused input
  [outlineBeatsEditor, inspectorBeatsEditor].forEach((container) => {
    if (!container || container.contains(sourceEl)) return;
    const sibling = container.querySelector(`.outline-beat-input[data-beat-index="${idx}"]`);
    if (sibling && sibling.value !== draft.beats[idx]) {
      sibling.value = draft.beats[idx];
    }
  });
  renderOutlineStatusEl(outlineGateStatus);
  renderOutlineStatusEl(inspectorOutlineStatus);
}

function handleOutlineMarkdownInput(value, sourceEl) {
  const draft = state.outlineDraft;
  const nextMd = String(value ?? "");
  draft.markdown = nextMd;
  const parsed = StudioState.parseOutlineBeats(nextMd);
  if (parsed.length > 0 || !nextMd.trim()) {
    draft.beats = parsed;
    draft.beatsClearedByMarkdown = false;
  } else {
    draft.beatsClearedByMarkdown = true;
  }
  draft.dirty = true;
  draft.statusText = "有未保存的大纲修改";
  draft.statusKind = "dirty";
  if (outlineGateContent) outlineGateContent.textContent = nextMd;
  if (outlineGateTextarea && outlineGateTextarea !== sourceEl) {
    outlineGateTextarea.value = nextMd;
  }
  if (inspectorOutlineTextarea && inspectorOutlineTextarea !== sourceEl) {
    inspectorOutlineTextarea.value = nextMd;
  }
  renderOutlineStatusEl(outlineGateStatus);
  renderOutlineStatusEl(inspectorOutlineStatus);
}

function toggleOutlineEditorMode(target = "gate") {
  const isGate = target === "gate";
  const currentMode = isGate ? state.outlineDraft.mode : state.inspectorOutlineMode;
  const nextMode = currentMode === "beats" ? "markdown" : "beats";
  const isAwaiting = state.taskStatus === "awaiting_outline" && Boolean(state.taskId);

  if (isGate || isAwaiting) {
    const draft = state.outlineDraft;
    if (nextMode === "markdown") {
      draft.markdown = StudioState.renderOutlineFromBeats(draft.baseMarkdown || draft.markdown || "", draft.beats);
      if (outlineGateContent) outlineGateContent.textContent = draft.markdown;
    } else {
      const currentMd = draft.markdown || draft.baseMarkdown || "";
      const parsed = StudioState.parseOutlineBeats(currentMd);
      if (parsed.length === 0 && currentMd.trim()) {
        draft.beatsClearedByMarkdown = true;
        draft.statusText = "当前 Markdown 未检测到章节标题（如 ### Chapter 1），已保留原文。请补充标题或继续在 Markdown 模式编辑。";
        draft.statusKind = "dirty";
        renderOutlineStatusEl(outlineGateStatus);
        renderOutlineStatusEl(inspectorOutlineStatus);
        return;
      }
      draft.beats = parsed;
      draft.beatsClearedByMarkdown = false;
      draft.baseMarkdown = currentMd;
    }
    draft.mode = nextMode;
    state.inspectorOutlineMode = nextMode;
    renderOutlineGateEditor();
    renderInspectorOutline();
    return;
  }

  state.inspectorOutlineMode = nextMode;
  renderInspectorOutline();
}

function syncOutlineDraftFromSnapshot(snapshot) {
  const taskId = state.taskId;
  const taskState = snapshot?.state || {};
  const serverOutline = String(taskState.plot_outline || state.artifacts.outline || "");
  const serverBeatsRaw = Array.isArray(taskState.chapter_beats)
    ? taskState.chapter_beats.map((b) => String(b ?? ""))
    : [];
  const serverBeats = serverBeatsRaw.length > 0 ? serverBeatsRaw : StudioState.parseOutlineBeats(serverOutline);

  const draft = state.outlineDraft;
  const isSameTask = Boolean(taskId && draft.taskId === taskId);
  if (isSameTask && (draft.dirty || draft.saving)) {
    return;
  }
  if (
    isSameTask &&
    draft.baseMarkdown === serverOutline &&
    JSON.stringify(draft.beats) === JSON.stringify(serverBeats)
  ) {
    return;
  }

  draft.taskId = taskId;
  draft.storyId = state.storyId;
  draft.baseMarkdown = serverOutline;
  draft.markdown = serverOutline;
  draft.beats = serverBeats.slice();
  draft.beatsClearedByMarkdown = false;
  if (!isSameTask) {
    draft.mode = serverBeats.length > 0 ? "beats" : "markdown";
    draft.dirty = false;
    draft.saving = false;
    draft.statusText = "";
    draft.statusKind = "";
  }
  if (outlineGateContent) {
    outlineGateContent.textContent = serverOutline || "大纲正在整理，请稍候……";
  }
  renderOutlineGateEditor();
  if (state.inspectorOpen && state.inspectorTab === "outline") {
    renderInspectorOutline();
  }
}

function renderOutlineGateEditor() {
  const draft = state.outlineDraft;
  const isMd = draft.mode === "markdown";
  outlineBeatsEditor?.classList.toggle("is-hidden", isMd);
  outlineRawEditor?.classList.toggle("is-hidden", !isMd);
  if (outlineModeToggle) {
    outlineModeToggle.textContent = isMd ? "切换分章要点" : "切换 Markdown";
    outlineModeToggle.setAttribute("aria-pressed", String(isMd));
  }
  if (!isMd) {
    buildEditableBeatList(outlineBeatsEditor, draft.beats, {
      readOnly: false,
      onChange: (idx, value, el) => handleOutlineBeatInput(idx, value, el),
      onAddBeat: () => {
        draft.beats.push("");
        draft.beatsClearedByMarkdown = false;
        draft.markdown = StudioState.renderOutlineFromBeats(draft.baseMarkdown || draft.markdown || "", draft.beats);
        draft.dirty = true;
        draft.statusText = "有未保存的大纲修改";
        draft.statusKind = "dirty";
        renderOutlineGateEditor();
        renderInspectorOutline();
        const inputs = outlineBeatsEditor?.querySelectorAll(".outline-beat-input");
        inputs?.[inputs.length - 1]?.focus();
      },
    });
  } else if (outlineGateTextarea && document.activeElement !== outlineGateTextarea) {
    outlineGateTextarea.value = draft.markdown || draft.baseMarkdown || "";
  }
  if (outlineGateContent) {
    outlineGateContent.textContent = draft.markdown || draft.baseMarkdown || "大纲正在整理，请稍候……";
  }
  if (saveOutlineDraftButton) {
    saveOutlineDraftButton.disabled = Boolean(draft.saving || !state.taskId);
    saveOutlineDraftButton.textContent = draft.saving ? "保存草稿中…" : "保存大纲草稿";
  }
  if (approveOutlineButton) {
    approveOutlineButton.disabled = Boolean(draft.saving || !state.taskId);
  }
  renderOutlineStatusEl(outlineGateStatus);
}

async function saveOutlineDraft() {
  if (!state.taskId || state.outlineDraft.saving) return;
  if (!validateOutlineDraftForSubmit()) return;
  const reqTaskId = state.taskId;
  const reqEpoch = activeWorkbenchEpoch;
  const reqPollRunId = activePollRunId;
  const isStale = () =>
    reqEpoch !== activeWorkbenchEpoch ||
    reqPollRunId !== activePollRunId ||
    state.taskId !== reqTaskId;

  const payload = getOutlinePayloadFromDraft();
  state.outlineDraft.saving = true;
  state.outlineDraft.statusText = "正在保存大纲草稿…";
  state.outlineDraft.statusKind = "dirty";
  renderOutlineGateEditor();
  renderInspectorOutline();

  try {
    const response = await fetch(`/api/storyagents/tasks/${encodeURIComponent(reqTaskId)}/outline`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (isStale()) return;

    const { raw, data } = await readJsonSafely(response);
    if (isStale()) return;

    if (response.status === 404) {
      state.outlineDraft.saving = false;
      handleTaskExpiredOrInvalid(
        "当前创作任务已不存在（服务可能已重启或任务已过期），请点击「新建创作」返回设置。",
      );
      return;
    }
    if (!response.ok) {
      const msg = formatApiErrorMessage(response.status, data, raw, "保存大纲草稿失败");
      state.outlineDraft.saving = false;
      state.outlineDraft.statusText = `保存失败（修改仍保留）：${msg}`;
      state.outlineDraft.statusKind = "error";
      renderOutlineGateEditor();
      renderInspectorOutline();
      addSystemMessage(`保存大纲草稿失败：${msg}`);
      return;
    }

    const savedState = data?.state && typeof data.state === "object" ? data.state : {};
    const savedOutline = typeof savedState.plot_outline === "string" ? savedState.plot_outline : payload.plot_outline;
    const savedBeats = Array.isArray(savedState.chapter_beats)
      ? savedState.chapter_beats.map((b) => String(b ?? ""))
      : Array.isArray(payload.chapter_beats)
        ? payload.chapter_beats
        : [];

    state.outlineDraft.saving = false;
    state.outlineDraft.dirty = false;
    state.outlineDraft.beatsClearedByMarkdown = false;
    state.outlineDraft.baseMarkdown = savedOutline;
    state.outlineDraft.markdown = savedOutline;
    state.outlineDraft.beats = savedBeats.slice();
    state.outlineDraft.statusText = "草稿已保存（刷新页面后仍会保留）";
    state.outlineDraft.statusKind = "saved";
    state.artifacts.outline = savedOutline;
    state.chapterBeats = savedBeats.slice();

    if (StudioState.isValidTaskStatus(data?.status)) {
      const view = StudioState.deriveTaskProgressView(data);
      state.taskStatus = view.status;
      state.pauseRequested = Boolean(data.pause_requested);
      applyTaskViewControls(view, data);
    }
    renderOutlineGateEditor();
    renderInspectorOutline();
    renderArtifactContent();
    pushLog("大纲草稿已保存", "已保存当前大纲与分章要点，确认前可继续调整。");
  } catch (error) {
    if (isStale()) return;
    state.outlineDraft.saving = false;
    state.outlineDraft.statusText = `保存失败（修改仍保留）：${error.message}`;
    state.outlineDraft.statusKind = "error";
    renderOutlineGateEditor();
    renderInspectorOutline();
    addSystemMessage(`保存大纲草稿失败：${error.message}`);
  }
}

function renderInspector() {
  if (!inspectorPanel) return;
  document.querySelectorAll(".inspector-tab").forEach((btn) => {
    const active = btn.dataset.inspectorTab === state.inspectorTab;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.querySelector("#inspector-pane-outline")?.classList.toggle("is-hidden", state.inspectorTab !== "outline");
  document.querySelector("#inspector-pane-rewrite")?.classList.toggle("is-hidden", state.inspectorTab !== "rewrite");
  document.querySelector("#inspector-pane-versions")?.classList.toggle("is-hidden", state.inspectorTab !== "versions");

  renderInspectorOutline();
  renderInspectorRewrite();
  renderInspectorVersions();
}

function renderInspectorOutline() {
  if (!inspectorBeatsEditor || !inspectorOutlineTextarea) return;
  const isAwaiting = state.taskStatus === "awaiting_outline" && Boolean(state.taskId);
  const mode = isAwaiting ? state.outlineDraft.mode : state.inspectorOutlineMode;
  const isMd = mode === "markdown";

  if (inspectorOutlineModeToggle) {
    inspectorOutlineModeToggle.textContent = isMd ? "分章要点" : "Markdown";
    inspectorOutlineModeToggle.setAttribute("aria-pressed", String(isMd));
  }
  if (inspectorOutlineHint) {
    inspectorOutlineHint.textContent = isAwaiting
      ? "当前处于待确认大纲阶段，可在此或左侧直接编辑并保存草稿。"
      : "同步展示当前故事大纲与分章要点（只读）。";
  }
  inspectorOutlineActions?.classList.toggle("is-hidden", !isAwaiting);
  if (inspectorSaveOutlineBtn) {
    inspectorSaveOutlineBtn.disabled = Boolean(state.outlineDraft.saving || !state.taskId);
    inspectorSaveOutlineBtn.textContent = state.outlineDraft.saving ? "保存草稿中…" : "保存大纲草稿";
  }
  renderOutlineStatusEl(inspectorOutlineStatus);

  const outlineMd = isAwaiting
    ? (state.outlineDraft.markdown || state.outlineDraft.baseMarkdown || "")
    : String(state.artifacts.outline || "");
  const beats = isAwaiting
    ? state.outlineDraft.beats
    : (Array.isArray(state.chapterBeats) && state.chapterBeats.length > 0
      ? state.chapterBeats
      : StudioState.parseOutlineBeats(outlineMd));

  inspectorBeatsEditor.classList.toggle("is-hidden", isMd);
  inspectorOutlineTextarea.classList.toggle("is-hidden", !isMd);
  inspectorOutlineTextarea.readOnly = !isAwaiting;

  if (!isMd) {
    buildEditableBeatList(inspectorBeatsEditor, beats, {
      readOnly: !isAwaiting,
      onChange: isAwaiting ? (idx, value, el) => handleOutlineBeatInput(idx, value, el) : null,
      onAddBeat: isAwaiting
        ? () => {
            state.outlineDraft.beats.push("");
            state.outlineDraft.beatsClearedByMarkdown = false;
            state.outlineDraft.markdown = StudioState.renderOutlineFromBeats(
              state.outlineDraft.baseMarkdown || state.outlineDraft.markdown || "",
              state.outlineDraft.beats,
            );
            state.outlineDraft.dirty = true;
            state.outlineDraft.statusText = "有未保存的大纲修改";
            state.outlineDraft.statusKind = "dirty";
            renderOutlineGateEditor();
            renderInspectorOutline();
          }
        : null,
    });
  } else if (document.activeElement !== inspectorOutlineTextarea) {
    inspectorOutlineTextarea.value = outlineMd;
  }
}

function renderRewriteDiff(originalText, rewrittenText) {
  if (!rewriteDiffView) return;
  rewriteDiffView.innerHTML = "";
  const diff = StudioState.computeLineDiff(
    String(originalText ?? ""),
    String(rewrittenText ?? ""),
    { maxCells: 250000 },
  );
  const lines = Array.isArray(diff?.lines) ? diff.lines : [];
  rewriteDiffTruncated?.classList.toggle("is-hidden", !diff?.truncated);

  if (lines.length === 0) {
    const empty = document.createElement("div");
    empty.className = "diff-line is-equal";
    empty.textContent = "未检测到文本差异。";
    rewriteDiffView.appendChild(empty);
    return;
  }

  const fragment = document.createDocumentFragment();
  lines.forEach((line) => {
    const type = line?.type === "add" || line?.type === "remove" ? line.type : "equal";
    const row = document.createElement("div");
    row.className = `diff-line is-${type}`;

    const prefix = document.createElement("span");
    prefix.className = "diff-line-prefix";
    prefix.textContent = type === "add" ? "+" : type === "remove" ? "−" : " ";

    const textEl = document.createElement("span");
    textEl.className = "diff-line-text";
    textEl.textContent = String(line?.text ?? "");

    row.appendChild(prefix);
    row.appendChild(textEl);
    fragment.appendChild(row);
  });
  rewriteDiffView.appendChild(fragment);
}

function renderInspectorRewrite() {
  if (!rewriteTargetLabel || !rewriteGenerateBtn) return;
  const hasChapters = Array.isArray(state.chapters) && state.chapters.length > 0;
  const idx = hasChapters ? Math.max(0, Math.min(state.selectedChapterIndex, state.chapters.length - 1)) : 0;
  const locked = hasChapters && isChapterLockedAt(idx);
  const hasUnsaved = StudioState.hasUnsavedChanges(state.editSave);

  rewriteTargetLabel.textContent = hasChapters ? `当前目标：第 ${idx + 1} 章` : "暂无可选章节";
  rewriteTargetLock?.classList.toggle("is-hidden", !locked);

  let disabledReason = "";
  if (!state.storyId || !state.storyVersionLoaded || !hasChapters) {
    disabledReason = "请先打开已保存且版本已同步的作品后再生成重写预览。";
  } else if (state.isGenerating || state.isContinuing) {
    disabledReason = "生成或续写进行中，暂不可重写章节。";
  } else if (hasUnsaved) {
    disabledReason = "当前有未保存的编辑修改，请先保存或重试保存后再重写。";
  } else if (locked) {
    disabledReason = "当前章节已锁定，请先解锁后再生成重写预览。";
  }

  if (rewriteDisabledReason) {
    rewriteDisabledReason.textContent = disabledReason;
    rewriteDisabledReason.classList.toggle("is-hidden", !disabledReason);
  }

  rewriteGenerateBtn.disabled = Boolean(disabledReason) || state.rewriteBusy || state.rewriteAcceptBusy;
  rewriteGenerateBtn.textContent = state.rewriteBusy ? "正在生成预览…" : "生成重写预览";
  rewriteCancelBtn?.classList.toggle("is-hidden", !state.rewriteBusy);

  const preview = getRewritePreviewPayload();
  const previewMatchesCurrent = Boolean(
    preview &&
    preview.storyId === state.storyId &&
    preview.chapterIndex === idx,
  );

  if (rewritePreviewBox) {
    rewritePreviewBox.classList.toggle("is-hidden", !previewMatchesCurrent);
  }
  if (previewMatchesCurrent) {
    const origText = preview.originalText || state.chapters[idx] || "";
    const nextText = preview.rewrittenText;
    const affectsLater = Boolean(preview.affectsLaterChapters);
    rewriteLaterWarning?.classList.toggle("is-hidden", !affectsLater);
    if (rewriteChangesSummary) {
      rewriteChangesSummary.textContent = String(
        preview.changesSummary || `第 ${idx + 1} 章重写预览已就绪`,
      );
    }
    renderRewriteDiff(origText, nextText);
    if (rewriteAcceptBtn) {
      rewriteAcceptBtn.disabled = Boolean(disabledReason) || state.rewriteBusy || state.rewriteAcceptBusy;
      rewriteAcceptBtn.textContent = state.rewriteAcceptBusy ? "应用中…" : "接受替换";
    }
  }
}

async function generateChapterRewritePreview() {
  if (state.rewriteAcceptBusy) return;
  if (!state.storyId || !state.storyVersionLoaded || !Number.isInteger(state.storyBaseChapterCount)) {
    return;
  }
  if (state.isGenerating || state.isContinuing || StudioState.hasUnsavedChanges(state.editSave)) {
    return;
  }
  const idx = state.selectedChapterIndex;
  if (isChapterLockedAt(idx)) {
    renderInspectorRewrite();
    return;
  }
  const instruction = String(rewriteInstructionInput?.value || "").trim();
  if (!instruction) {
    if (rewriteErrorEl) {
      rewriteErrorEl.textContent = "请输入重写指令后再生成预览。";
      rewriteErrorEl.classList.remove("is-hidden");
    }
    rewriteInstructionInput?.focus();
    return;
  }

  if (activeRewriteAbortController) {
    activeRewriteAbortController.abort();
  }
  const controller = new AbortController();
  activeRewriteAbortController = controller;

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const reqChapterIndex = idx;
  const reqBaseUpdatedAt = typeof state.storyUpdatedAt === "string" ? state.storyUpdatedAt : "";
  const reqBaseCount = state.storyBaseChapterCount;

  state.rewrite = StudioState.beginRewriteRequest(state.rewrite, {
    storyId: reqStoryId,
    chapterIndex: reqChapterIndex,
    baseUpdatedAt: reqBaseUpdatedAt,
    instruction,
  });
  const requestSeq = state.rewrite.requestSeq;

  state.rewriteBusy = true;
  if (rewriteErrorEl) {
    rewriteErrorEl.textContent = "";
    rewriteErrorEl.classList.add("is-hidden");
  }
  renderInspectorRewrite();

  const isStale = () =>
    controller.signal.aborted ||
    reqEpoch !== activeWorkbenchEpoch ||
    state.storyId !== reqStoryId ||
    state.selectedChapterIndex !== reqChapterIndex ||
    state.rewrite.requestSeq !== requestSeq;

  try {
    const response = await fetch(
      `/api/storyagents/stories/${encodeURIComponent(reqStoryId)}/chapters/${reqChapterIndex}/rewrite`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          instruction,
          expected_updated_at: reqBaseUpdatedAt,
          expected_chapter_count: reqBaseCount,
        }),
      },
    );
    if (isStale()) return;

    const { raw, data } = await readJsonSafely(response);
    if (isStale()) return;

    if (!response.ok) {
      const msg = formatApiErrorMessage(response.status, data, raw, "生成重写预览失败");
      const nextState = StudioState.rejectRewritePreview(state.rewrite, requestSeq, msg);
      state.rewrite = nextState;
      if (nextState.status === "error" && nextState.requestSeq === requestSeq && rewriteErrorEl) {
        rewriteErrorEl.textContent = nextState.error || msg;
        rewriteErrorEl.classList.remove("is-hidden");
      }
      pushLog("重写预览失败", msg);
      return;
    }

    if (!data || typeof data.rewritten_text !== "string") {
      const msg = "重写预览响应缺少重写正文，已保留原章节内容。";
      const nextState = StudioState.rejectRewritePreview(state.rewrite, requestSeq, msg);
      state.rewrite = nextState;
      if (nextState.status === "error" && nextState.requestSeq === requestSeq && rewriteErrorEl) {
        rewriteErrorEl.textContent = nextState.error || msg;
        rewriteErrorEl.classList.remove("is-hidden");
      }
      return;
    }

    const nextState = StudioState.resolveRewritePreview(state.rewrite, requestSeq, {
      ...data,
      base_updated_at: data.base_updated_at ?? reqBaseUpdatedAt,
    });
    state.rewrite = nextState;
    if (nextState.status === "ready" && nextState.requestSeq === requestSeq) {
      pushLog("重写预览就绪", `第 ${reqChapterIndex + 1} 章对比已生成，请确认后点击「接受替换」。`);
    }
  } catch (error) {
    if (error && error.name === "AbortError") return;
    if (isStale()) return;
    const msg = error?.message || "网络异常，生成重写预览失败";
    const nextState = StudioState.rejectRewritePreview(state.rewrite, requestSeq, msg);
    state.rewrite = nextState;
    if (nextState.status === "error" && nextState.requestSeq === requestSeq && rewriteErrorEl) {
      rewriteErrorEl.textContent = nextState.error || msg;
      rewriteErrorEl.classList.remove("is-hidden");
    }
    pushLog("重写预览失败", msg);
  } finally {
    if (activeRewriteAbortController === controller) {
      activeRewriteAbortController = null;
    }
    if (!isStale()) {
      state.rewriteBusy = false;
      renderInspectorRewrite();
    }
  }
}

async function acceptChapterRewrite() {
  const preview = getRewritePreviewPayload();
  if (!preview || state.rewriteBusy || state.rewriteAcceptBusy) return;
  const rewrittenText = preview.rewrittenText;
  if (typeof rewrittenText !== "string" || !rewrittenText) return;

  if (
    !state.storyId ||
    !state.storyVersionLoaded ||
    state.isGenerating ||
    state.isContinuing ||
    StudioState.hasUnsavedChanges(state.editSave) ||
    isActiveChapterLocked() ||
    preview.storyId !== state.storyId ||
    preview.chapterIndex !== state.selectedChapterIndex
  ) {
    renderInspectorRewrite();
    return;
  }

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const reqChapterIndex = state.selectedChapterIndex;
  const reqAcceptId = ++activeRewriteAcceptRequestId;
  const isStale = () =>
    reqAcceptId !== activeRewriteAcceptRequestId ||
    reqEpoch !== activeWorkbenchEpoch ||
    state.storyId !== reqStoryId;

  state.rewriteAcceptBusy = true;
  if (rewriteErrorEl) {
    rewriteErrorEl.textContent = "";
    rewriteErrorEl.classList.add("is-hidden");
  }
  renderInspectorRewrite();

  try {
    const response = await fetch(
      `/api/storyagents/stories/${encodeURIComponent(reqStoryId)}/chapters/${reqChapterIndex}/rewrite/accept`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          rewritten_text: rewrittenText,
          chapter_summary: String(preview.chapterSummary || ""),
          expected_updated_at: String(preview.baseUpdatedAt ?? state.storyUpdatedAt ?? ""),
          expected_chapter_count: state.storyBaseChapterCount,
        }),
      },
    );
    if (isStale()) return;

    const { raw, data } = await readJsonSafely(response);
    if (isStale()) return;

    if (!response.ok) {
      const msg = formatApiErrorMessage(response.status, data, raw, "应用重写结果失败");
      if (state.selectedChapterIndex === reqChapterIndex && rewriteErrorEl) {
        rewriteErrorEl.textContent = msg;
        rewriteErrorEl.classList.remove("is-hidden");
      }
      pushLog("应用重写失败", msg);
      return;
    }

    if (!data || !Array.isArray(data.chapters)) {
      const msg = "服务端返回的更新后存档无效，原章节未被替换。";
      if (state.selectedChapterIndex === reqChapterIndex && rewriteErrorEl) {
        rewriteErrorEl.textContent = msg;
        rewriteErrorEl.classList.remove("is-hidden");
      }
      return;
    }

    const normalized = normalizeApiResponse({ ...data, story_id: data.story_id || reqStoryId });
    applyNormalizedStory(normalized, { preserveChapterSelection: true, versionLoaded: true });
    state.editSave = StudioState.markEditSaveSuccess();
    if (state.selectedChapterIndex === reqChapterIndex) {
      clearActiveRewritePreview({ clearInstruction: true });
    }
    renderArtifactTabs();
    renderArtifactContent();
    renderSaveStatusUi();
    loadHistory();
    const note = data.affects_later_chapters
      ? `第 ${reqChapterIndex + 1} 章已替换为重写版本（旧版已留存），请自行确认后文衔接。`
      : `第 ${reqChapterIndex + 1} 章已替换为重写版本，上一版已留存在「版本记录」。`;
    pushLog("重写已应用", note);
    addSystemMessage(note);
  } catch (error) {
    if (isStale()) return;
    const msg = error?.message || "网络异常，应用重写失败";
    if (state.selectedChapterIndex === reqChapterIndex && rewriteErrorEl) {
      rewriteErrorEl.textContent = msg;
      rewriteErrorEl.classList.remove("is-hidden");
    }
    pushLog("应用重写失败", msg);
  } finally {
    if (reqAcceptId === activeRewriteAcceptRequestId) {
      state.rewriteAcceptBusy = false;
      if (!isStale()) {
        renderInspectorRewrite();
      }
    }
  }
}

function formatVersionSource(source) {
  const key = String(source || "").trim().toLowerCase();
  if (key === "rewrite") return "重写";
  if (key === "edit" || key === "manual" || key === "patch") return "编辑";
  if (key === "rollback") return "回滚前";
  return source ? String(source) : "历史版本";
}

function renderInspectorVersions() {
  if (!versionsTargetLabel || !versionsContent || !rollbackChapterBtn) return;
  const hasChapters = Array.isArray(state.chapters) && state.chapters.length > 0;
  const idx = hasChapters ? Math.max(0, Math.min(state.selectedChapterIndex, state.chapters.length - 1)) : 0;
  const locked = hasChapters && isChapterLockedAt(idx);
  const hasPrev = hasChapters && StudioState.hasChapterPreviousVersion(state.chapterPreviousVersions, idx);
  const prev = hasPrev ? state.chapterPreviousVersions[String(idx)] : null;

  versionsTargetLabel.textContent = hasChapters ? `第 ${idx + 1} 章 · 版本记录` : "暂无可选章节";
  versionsTargetLock?.classList.toggle("is-hidden", !locked);
  versionsContent.innerHTML = "";

  if (!hasPrev || !prev) {
    const empty = document.createElement("p");
    empty.className = "inspector-hint";
    empty.textContent = "本章暂无上一版本记录。通过「重写并对比」接受替换或保存编辑后，会自动保留上一版。";
    versionsContent.appendChild(empty);
  } else {
    const card = document.createElement("div");
    card.className = "version-card";

    const meta = document.createElement("div");
    meta.className = "version-meta";

    const sourceBadge = document.createElement("span");
    sourceBadge.className = "version-source-badge";
    sourceBadge.textContent = `来源：${formatVersionSource(prev.source)}`;

    const timeEl = document.createElement("span");
    timeEl.textContent = String(prev.saved_at || "时间未知");

    meta.appendChild(sourceBadge);
    meta.appendChild(timeEl);

    const rawText = String(prev.text || "");
    const snippet = rawText.length > 600 ? `${rawText.slice(0, 600)}…` : rawText;
    const snippetEl = document.createElement("pre");
    snippetEl.className = "version-snippet";
    snippetEl.textContent = snippet || "（空内容）";

    card.appendChild(meta);
    card.appendChild(snippetEl);
    versionsContent.appendChild(card);
  }

  const canRollback = Boolean(
    hasPrev &&
    state.storyId &&
    state.storyVersionLoaded &&
    !locked &&
    !state.isGenerating &&
    !state.isContinuing &&
    !StudioState.hasUnsavedChanges(state.editSave) &&
    !state.rollbackBusy,
  );
  rollbackChapterBtn.disabled = !canRollback;
  rollbackChapterBtn.textContent = state.rollbackBusy ? "恢复中…" : "恢复上一版";
}

async function rollbackActiveChapter() {
  const idx = state.selectedChapterIndex;
  if (
    !state.storyId ||
    !state.storyVersionLoaded ||
    !StudioState.hasChapterPreviousVersion(state.chapterPreviousVersions, idx) ||
    isChapterLockedAt(idx) ||
    state.isGenerating ||
    state.isContinuing ||
    StudioState.hasUnsavedChanges(state.editSave) ||
    state.rollbackBusy
  ) {
    return;
  }
  if (!window.confirm(`确定要将第 ${idx + 1} 章恢复到上一版本吗？`)) {
    return;
  }

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const reqRollbackId = ++activeRollbackRequestId;
  const isStale = () =>
    reqRollbackId !== activeRollbackRequestId ||
    reqEpoch !== activeWorkbenchEpoch ||
    state.storyId !== reqStoryId;

  state.rollbackBusy = true;
  if (versionsErrorEl) {
    versionsErrorEl.textContent = "";
    versionsErrorEl.classList.add("is-hidden");
  }
  renderInspectorVersions();

  try {
    const response = await fetch(
      `/api/storyagents/stories/${encodeURIComponent(reqStoryId)}/chapters/${idx}/rollback`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_updated_at: typeof state.storyUpdatedAt === "string" ? state.storyUpdatedAt : "",
          expected_chapter_count: state.storyBaseChapterCount,
        }),
      },
    );
    if (isStale()) return;

    const { raw, data } = await readJsonSafely(response);
    if (isStale()) return;

    if (!response.ok) {
      const msg = formatApiErrorMessage(response.status, data, raw, "恢复上一版失败");
      if (versionsErrorEl) {
        versionsErrorEl.textContent = msg;
        versionsErrorEl.classList.remove("is-hidden");
      }
      pushLog("恢复版本失败", msg);
      return;
    }

    if (!data || !Array.isArray(data.chapters)) {
      const msg = "服务端返回的恢复后存档无效，当前内容未变更。";
      if (versionsErrorEl) {
        versionsErrorEl.textContent = msg;
        versionsErrorEl.classList.remove("is-hidden");
      }
      return;
    }

    const normalized = normalizeApiResponse({ ...data, story_id: data.story_id || reqStoryId });
    applyNormalizedStory(normalized, { preserveChapterSelection: true, versionLoaded: true });
    state.editSave = StudioState.markEditSaveSuccess();
    clearActiveRewritePreview();
    renderArtifactTabs();
    renderArtifactContent();
    renderSaveStatusUi();
    loadHistory();
    pushLog("版本已恢复", `第 ${idx + 1} 章已恢复到上一版本。`);
    addSystemMessage(`第 ${idx + 1} 章已恢复到上一版本。`);
  } catch (error) {
    if (isStale()) return;
    const msg = error?.message || "网络异常，恢复上一版失败";
    if (versionsErrorEl) {
      versionsErrorEl.textContent = msg;
      versionsErrorEl.classList.remove("is-hidden");
    }
    pushLog("恢复版本失败", msg);
  } finally {
    if (reqRollbackId === activeRollbackRequestId) {
      state.rollbackBusy = false;
      if (!isStale()) {
        renderInspectorVersions();
      }
    }
  }
}

/* ---- API Flow ---- */
function normalizeApiResponse(data) {
  const hasChaptersArray = Array.isArray(data.chapters);
  const chapters = hasChaptersArray ? data.chapters : [];
  const renderedManuscript = chapters.length > 0
    ? StudioState.renderManuscriptFromChapters(chapters)
    : "";
  const rawUpdatedAt = data._updated_at;
  const updatedAt = typeof rawUpdatedAt === "string" ? rawUpdatedAt.trim() : "";
  return {
    storyId: data.story_id || data.id || null,
    updatedAt,
    baseChapterCount: hasChaptersArray ? chapters.length : null,
    lockedChapters: StudioState.normalizeLockedChapters(data.locked_chapters, chapters.length),
    chapterBeats: Array.isArray(data.chapter_beats)
      ? data.chapter_beats.map((b) => String(b ?? ""))
      : [],
    chapterPreviousVersions:
      data.chapter_previous_versions &&
      typeof data.chapter_previous_versions === "object" &&
      !Array.isArray(data.chapter_previous_versions)
        ? { ...data.chapter_previous_versions }
        : {},
    workflowMode: normalizeWorkflowMode(data.workflow_mode || data._workflow_mode),
    title: data.story_title || "《未命名故事》",
    storyBrief: data.story_brief || "",
    world: data.story_bible || "",
    characters: data.character_sheets || "",
    outline: data.plot_outline || "",
    chapter: chapters[chapters.length - 1] || data.current_chapter_draft || "",
    manuscript: renderedManuscript || data.final_manuscript || "",
    chapters,
    chapterSummaries: Array.isArray(data.chapter_summaries) ? data.chapter_summaries : [],
    continuityNotes: data.continuity_notes || "",
    targetChapterLength: Number(data.target_chapter_length || 1500),
  };
}

function applyNormalizedStory(normalized, options = {}) {
  const { preserveChapterSelection = false, versionLoaded = false } = options;
  const prevStoryId = state.storyId;
  state.storyId = normalized.storyId || state.storyId;
  state.mode = normalizeWorkflowMode(normalized.workflowMode || state.mode);
  state.title = normalized.title;
  state.chapters = Array.isArray(normalized.chapters) ? normalized.chapters.slice() : [];
  state.lockedChapters = StudioState.normalizeLockedChapters(
    normalized.lockedChapters,
    state.chapters.length,
  );
  state.chapterBeats = Array.isArray(normalized.chapterBeats)
    ? normalized.chapterBeats.slice()
    : [];
  state.chapterPreviousVersions =
    normalized.chapterPreviousVersions &&
    typeof normalized.chapterPreviousVersions === "object" &&
    !Array.isArray(normalized.chapterPreviousVersions)
      ? { ...normalized.chapterPreviousVersions }
      : {};
  if (versionLoaded) {
    state.storyVersionLoaded = true;
    state.storyUpdatedAt = typeof normalized.updatedAt === "string" ? normalized.updatedAt.trim() : "";
    state.storyBaseChapterCount = state.chapters.length;
  } else {
    state.storyVersionLoaded = false;
    state.storyUpdatedAt = null;
    state.storyBaseChapterCount = null;
  }
  state.chapterSummaries = Array.isArray(normalized.chapterSummaries)
    ? normalized.chapterSummaries.slice()
    : [];
  state.continuityNotes = normalized.continuityNotes || "";
  state.targetChapterLength = normalized.targetChapterLength || 1500;

  if (state.chapters.length > 0) {
    if (preserveChapterSelection) {
      state.selectedChapterIndex = Math.max(
        0,
        Math.min(state.selectedChapterIndex, state.chapters.length - 1),
      );
    } else {
      state.selectedChapterIndex = state.chapters.length - 1;
    }
  } else {
    state.selectedChapterIndex = 0;
  }

  if (prevStoryId !== state.storyId) {
    resetTransientChapterActionFlags();
  }
  if (prevStoryId !== state.storyId || !preserveChapterSelection) {
    clearActiveRewritePreview();
  }

  if (chapterLengthSlider && chapterLengthCount) {
    chapterLengthSlider.value = String(state.targetChapterLength);
    chapterLengthCount.textContent = `${state.targetChapterLength} 字`;
  }
  state.artifacts = {
    storyBrief: normalized.storyBrief,
    world: normalized.world,
    characters: normalized.characters,
    outline: normalized.outline,
    chapter: state.chapters[state.selectedChapterIndex] || normalized.chapter,
    manuscript: normalized.manuscript,
  };
  updateWorkflowModeUi();
}

async function fetchAndHydrateStory(storyId, options = {}) {
  const {
    switchToManuscript = false,
    preserveChapterSelection = false,
    signal = undefined,
    shouldApply = null,
  } = options;
  if (!storyId) return null;
  const response = await fetch(
    `/api/storyagents/stories/${encodeURIComponent(storyId)}`,
    signal ? { signal } : undefined,
  );
  if (shouldApply && !shouldApply()) return null;
  if (!response.ok) {
    throw new Error(`加载存档失败：HTTP ${response.status}`);
  }
  const data = await response.json();
  if (shouldApply && !shouldApply()) return null;
  invalidateEditRequests();
  const normalized = normalizeApiResponse({ ...data, story_id: data.story_id || storyId });
  setWorkflowMode(normalized.workflowMode, {
    rerenderAgents: true,
    rerenderArtifacts: false,
    preservePreview: true,
  });
  applyNormalizedStory(normalized, { preserveChapterSelection, versionLoaded: true });
  if (switchToManuscript && hasArtifactContent("manuscript")) {
    state.activeArtifact = "manuscript";
  }
  state.editSave = StudioState.markEditSaveSuccess();
  renderArtifactTabs();
  renderArtifactContent();
  renderSaveStatusUi();
  return data;
}

async function saveChaptersToServer(nextChapters) {
  if (!state.storyId) {
    const err = new Error("当前故事尚未保存到服务端，暂无法提交修改");
    state.editSave = StudioState.markEditSaveFailure(state.editSave, nextChapters, err.message);
    renderSaveStatusUi();
    throw err;
  }
  if (
    !state.storyVersionLoaded ||
    !Number.isInteger(state.storyBaseChapterCount) ||
    state.continuationSaveState === "unconfirmed"
  ) {
    const err = new Error("尚未取得可信的存档版本基线，请先重新加载最新存档后再保存修改。");
    state.editSave = StudioState.markEditSaveFailure(state.editSave, nextChapters, err.message);
    renderSaveStatusUi();
    throw err;
  }
  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const isStale = () => reqEpoch !== activeWorkbenchEpoch || state.storyId !== reqStoryId;
  const makeStaleError = () => {
    const staleErr = new Error("当前作品已切换，旧保存响应已忽略");
    staleErr.isStaleSave = true;
    return staleErr;
  };

  state.editSave = StudioState.markEditSaving(state.editSave, nextChapters);
  renderSaveStatusUi();

  try {
    const patchBody = {
      chapters: nextChapters,
      expected_updated_at: typeof state.storyUpdatedAt === "string" ? state.storyUpdatedAt : "",
      expected_chapter_count: state.storyBaseChapterCount,
    };

    const response = await fetch(`/api/storyagents/stories/${encodeURIComponent(reqStoryId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patchBody),
    });
    if (isStale()) {
      throw makeStaleError();
    }

    if (!response.ok) {
      const { raw: errRaw, data: errDataRaw } = await readJsonSafely(response);
      const errData = errDataRaw || {};
      if (isStale()) {
        throw makeStaleError();
      }
      if (response.status === 409) {
        const conflictCode = typeof errData?.code === "string" ? errData.code : "version_conflict";
        const conflictMsg = formatApiErrorMessage(
          response.status,
          errData,
          errRaw,
          "存档已被其他页面更新（例如已完成续写），为避免覆盖最新章节，已停止直接覆盖。请重新加载最新存档后再合并修改。",
        );
        const conflictErr = new Error(conflictMsg);
        conflictErr.isConflict = true;
        conflictErr.conflictCode = conflictCode;
        throw conflictErr;
      }
      throw new Error(formatApiErrorMessage(response.status, errData, errRaw, `HTTP ${response.status}`));
    }

    let saved;
    try {
      saved = await response.json();
    } catch (_) {
      if (isStale()) {
        throw makeStaleError();
      }
      throw new Error("保存响应读取中断，未能确认是否已保存，请重试。");
    }
    if (isStale()) {
      throw makeStaleError();
    }
    if (
      !saved ||
      typeof saved !== "object" ||
      !StudioState.isValidSavedStoryChapters(saved.chapters, nextChapters.length)
    ) {
      throw new Error("服务端返回的章节数据无效或不完整，请重试保存。");
    }

    const normalized = normalizeApiResponse({ ...saved, story_id: saved.story_id || reqStoryId });
    applyNormalizedStory(normalized, { preserveChapterSelection: true, versionLoaded: true });
    state.editSave = StudioState.markEditSaveSuccess();
    renderArtifactTabs();
    renderArtifactContent();
    renderSaveStatusUi();
    return saved;
  } catch (error) {
    if (error?.isStaleSave || isStale()) {
      throw error?.isStaleSave ? error : makeStaleError();
    }
    const failureOpts = error?.isConflict
      ? { isConflict: true, conflictCode: error.conflictCode || "version_conflict" }
      : {};
    state.editSave = StudioState.markEditSaveFailure(
      state.editSave,
      nextChapters,
      error.message,
      failureOpts,
    );
    renderSaveStatusUi();
    throw error;
  }
}

async function checkConflictBeforeRetry() {
  if (!state.storyId) return { canProceed: false, reloaded: false };
  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const isStale = () => reqEpoch !== activeWorkbenchEpoch || state.storyId !== reqStoryId;
  const conflictNotice =
    "存档已被其他页面更新（例如已完成续写），为避免覆盖最新章节，已停止直接覆盖。请重新加载最新存档后再合并修改。";
  let response;
  try {
    response = await fetch(`/api/storyagents/stories/${encodeURIComponent(reqStoryId)}`);
  } catch (networkErr) {
    if (isStale()) {
      return { canProceed: false, reloaded: false, stale: true };
    }
    throw networkErr;
  }
  if (isStale()) {
    return { canProceed: false, reloaded: false, stale: true };
  }
  if (!response.ok) {
    throw new Error(`检查最新存档失败：HTTP ${response.status}`);
  }
  let latest;
  try {
    latest = await response.json();
  } catch (_) {
    if (isStale()) {
      return { canProceed: false, reloaded: false, stale: true };
    }
    throw new Error("检查最新存档时响应读取中断，请稍后重试。");
  }
  if (isStale()) {
    return { canProceed: false, reloaded: false, stale: true };
  }
  const latestChapterCount = Array.isArray(latest?.chapters) ? latest.chapters.length : null;
  const latestUpdatedAt = latest?._updated_at ?? null;
  const diverged = StudioState.hasStoryVersionDiverged({
    baseUpdatedAt: state.storyUpdatedAt,
    baseChapterCount: state.storyBaseChapterCount,
    latestUpdatedAt,
    latestChapterCount,
  });
  if (!diverged) {
    return { canProceed: true, reloaded: false };
  }

  const pending = state.editSave?.pendingChapters || state.chapters;
  state.editSave = StudioState.markEditSaveFailure(
    state.editSave,
    pending,
    conflictNotice,
    { isConflict: true, conflictCode: "version_conflict" },
  );
  renderSaveStatusUi();
  pushLog("版本冲突", conflictNotice);

  const shouldReload = window.confirm(
    `${conflictNotice}\n\n点击「确定」立即重新加载最新存档（将放弃当前未保存的本地修改），点击「取消」保留当前页面文字以便手动复制合并。`,
  );
  if (isStale()) {
    return { canProceed: false, reloaded: false, stale: true };
  }
  if (shouldReload) {
    let hydrated;
    try {
      hydrated = await fetchAndHydrateStory(reqStoryId, {
        preserveChapterSelection: true,
        shouldApply: () => !isStale(),
      });
    } catch (reloadErr) {
      if (isStale()) {
        return { canProceed: false, reloaded: false, stale: true };
      }
      throw reloadErr;
    }
    if (isStale() || !hydrated) {
      return { canProceed: false, reloaded: false, stale: true };
    }
    invalidateEditRequests();
    currentEditResult = null;
    activeSelection = null;
    document.querySelector("#edit-modal-overlay")?.classList.add("is-hidden");
    pushLog("已重新加载", "已同步服务端最新存档，可在此基础上继续编辑。");
    return { canProceed: false, reloaded: true, message: conflictNotice };
  }
  return { canProceed: false, reloaded: false, message: conflictNotice };
}

async function runApiFlow(payload) {
  cancelActiveContinuation();
  invalidateEditRequests();
  setWorkflowMode(payload.mode, {
    rerenderAgents: true,
    rerenderArtifacts: true,
    resetActivityHint: true,
    preservePreview: true,
  });
  state.artifacts = {};
  state.activeArtifact = "storyBrief";
  state.selectedChapterIndex = 0;
  state.storyId = null;
  state.storyVersionLoaded = false;
  state.storyUpdatedAt = null;
  state.storyBaseChapterCount = null;
  state.lockedChapters = [];
  state.chapterBeats = [];
  state.chapterPreviousVersions = {};
  resetTransientChapterActionFlags();
  clearActiveRewritePreview({ clearInstruction: true });
  resetOutlineDraft();
  state.isGenerating = true;
  state.chapters = [];
  state.chapterSummaries = [];
  state.continuityNotes = "";
  state.editSave = StudioState.createEditSaveState();
  renderSaveStatusUi();
  switchView("studio");
  showStudioRunView(true);
  outlineGate?.classList.add("is-hidden");
  document.querySelector("#stop-button")?.classList.add("is-hidden");
  reconnectTaskButton?.classList.add("is-hidden");
  newStoryButton?.classList.add("is-hidden");
  scrollToOutput();
  setProgress(10, "正在请求生成...", "生成中");
  setRunState("请求中", "is-running");
  submitButton.disabled = true;
  submitButton.textContent = "请求后端中...";

  getActiveAgents().forEach((_, index) => {
    if (index === 0) {
      setAgentStatus(index, "等待响应", "active");
    }
  });

  try {
    const effectiveStyleRef =
      payload.styleReference ||
      StudioState.getEffectiveStyleReference(state.preview, getCurrentFormSignature());
    const response = await fetch("/api/storyagents/draft", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: payload.prompt,
        genre: payload.genre,
        tone: payload.tone,
        audience: payload.audience,
        author_style: payload.authorStyle,
        chapters: Number(payload.chapters),
        chapter_length: Number(payload.chapterLength),
        mode: payload.mode,
        style_reference: effectiveStyleRef,
      }),
    });

    if (!response.ok) {
      const raw = await response.text();
      let errData = null;
      try {
        errData = raw ? JSON.parse(raw) : null;
      } catch (_) {
        errData = null;
      }
      const detail = raw.trim().slice(0, 200);
      throw new Error(
        (errData && errData.error) ||
          (detail ? `HTTP ${response.status}: ${detail}` : `HTTP ${response.status}`),
      );
    }

    const data = await response.json();
    const normalized = normalizeApiResponse(data);
    applyNormalizedStory(normalized);
    if (hasArtifactContent("manuscript")) {
      state.activeArtifact = "manuscript";
    }

    Array.from(document.querySelectorAll(".agent-card")).forEach((card) => {
      card.classList.remove("is-active");
      card.classList.add("is-done");
      card.querySelector(".agent-status").textContent = "已返回";
    });
    pushLog("接口返回完成", "已经收到后端数据并刷新全部故事产物。");
    state.isGenerating = false;
    renderArtifactTabs();
    renderArtifactContent();
    setArtifactPanelOpen(true);
    localStorage.setItem("storyagents-h5-form", JSON.stringify(payload));
    finishProgress("小说生成完成", "创作完成");
    setRunState("已完成", "is-done");
    scrollToOutput();
  } catch (error) {
    pushLog("请求失败", `未能从后端获取结果：${error.message}`);
    failProgress("生成失败，请检查网络或稍后重试", "创作失败");
    setRunState("出错", "is-error");
  } finally {
    state.isGenerating = false;
    syncPreviewUi();
    newStoryButton?.classList.remove("is-hidden");
  }
}

/* ---- Streaming API Flow ---- */
let taskPollCancelled = false;

/* ---- Chat Message Helpers ---- */
const NODE_ICONS = {
  "Planner": "📋",
  "Outline Agent": "📝",
  "Chapter Writer": "✍️",
  "Showrunner": "🎬",
  "Worldbuilder": "🌍",
  "Character Designer": "👥",
  "Continuity Reviewer": "🔍",
};

function addChatMessage(type, name, content, options = {}) {
  const container = document.querySelector("#chat-container");
  if (!container) return;

  // Remove welcome message
  const welcome = container.querySelector(".chat-welcome");
  if (welcome) welcome.remove();

  const msg = document.createElement("div");
  msg.className = `chat-message ${type}-message`;

  const avatarIcon = type === "agent" ? (NODE_ICONS[name] || "🤖") :
                     type === "chapter" ? "📖" : "💬";
  const time = new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });

  const isLong = content.length > 500;
  const displayContent = isLong ? content.slice(0, 500) + "..." : content;

  msg.innerHTML = `
    <div class="chat-message-avatar ${type}">${avatarIcon}</div>
    <div class="chat-message-body">
      <div class="chat-message-header">
        <span class="chat-message-name">${escapeHtml(name)}</span>
        <span class="chat-message-time">${time}</span>
      </div>
      <div class="chat-message-content${isLong ? ' collapsed' : ''}">
        <pre>${escapeHtml(displayContent)}</pre>
      </div>
      ${isLong ? '<button class="chat-message-toggle" type="button">展开全文</button>' : ''}
      ${options.extra || ''}
    </div>
  `;

  // Toggle collapse
  const toggle = msg.querySelector(".chat-message-toggle");
  if (toggle) {
    toggle.addEventListener("click", () => {
      const pre = msg.querySelector(".chat-message-content pre");
      const contentDiv = msg.querySelector(".chat-message-content");
      if (contentDiv.classList.contains("collapsed")) {
        pre.textContent = content;
        contentDiv.classList.remove("collapsed");
        toggle.textContent = "收起";
      } else {
        pre.textContent = displayContent;
        contentDiv.classList.add("collapsed");
        toggle.textContent = "展开全文";
      }
    });
  }

  container.appendChild(msg);
  container.scrollTop = container.scrollHeight;
}

function addSystemMessage(content) {
  addChatMessage("system", "系统", content);
}

function clearChat() {
  const container = document.querySelector("#chat-container");
  if (!container) return;
  container.innerHTML = `
    <div class="chat-welcome">
      <div class="chat-welcome-icon">✨</div>
      <h3>欢迎使用墨神</h3>
      <p>在左侧填写创意需求，点击「开始生成」后，这里会实时显示创作过程。</p>
    </div>
  `;
}

function persistActiveTask(payload) {
  if (!state.taskId) return;
  localStorage.setItem("storyagents-active-task", JSON.stringify({
    taskId: state.taskId,
    cursor: state.taskCursor,
    mode: state.mode,
    payload,
  }));
}

function clearActiveTask() {
  localStorage.removeItem("storyagents-active-task");
  state.taskId = null;
  state.taskCursor = 0;
  state.seenEventCursor = 0;
  state.taskStatus = "idle";
  state.pauseRequested = false;
}

function clearActiveIndicators() {
  Array.from(document.querySelectorAll(".agent-card.is-active")).forEach((card) => {
    card.classList.remove("is-active");
    const badge = card.querySelector(".agent-status");
    if (badge && !card.classList.contains("is-done")) badge.textContent = "待命";
  });
  Array.from(document.querySelectorAll(".workflow-node.is-active")).forEach((nodeEl) => {
    nodeEl.classList.remove("is-active");
  });
}

function markAllAgentsDone() {
  Array.from(document.querySelectorAll(".agent-card")).forEach((card) => {
    card.classList.remove("is-active");
    card.classList.add("is-done");
    const badge = card.querySelector(".agent-status");
    if (badge) badge.textContent = "已完成";
  });
  Array.from(document.querySelectorAll(".workflow-node")).forEach((nodeEl) => {
    nodeEl.classList.remove("is-active");
    nodeEl.classList.add("is-done");
  });
}

function handleTaskExpiredOrInvalid(message) {
  activePollRunId += 1;
  taskPollCancelled = true;
  state.isGenerating = false;
  clearActiveTask();
  clearActiveIndicators();
  outlineGate?.classList.add("is-hidden");
  reconnectTaskButton?.classList.add("is-hidden");
  const stopButton = document.querySelector("#stop-button");
  if (stopButton) {
    stopButton.classList.add("is-hidden");
    stopButton.disabled = false;
  }
  newStoryButton?.classList.remove("is-hidden");
  failProgress("创作任务已过期或不存在", "任务已失效");
  setRunState("任务已失效", "is-error");
  renderArtifactContent();
  renderSaveStatusUi();
  addSystemMessage(
    message || "上次创作任务已不存在（服务可能已重启或任务已过期），请点击「新建创作」返回设置。",
  );
}

function applyTaskViewControls(view, snapshot) {
  const stopButton = document.querySelector("#stop-button");
  reconnectTaskButton?.classList.add("is-hidden");
  setProgress(view.progress, view.stage, view.progressTitle);
  setRunState(view.runStateText, view.runStateClass);

  if (view.isAwaitingOutline) {
    outlineGate?.classList.remove("is-hidden");
    syncOutlineDraftFromSnapshot(snapshot);
    stopButton?.classList.add("is-hidden");
    newStoryButton?.classList.add("is-hidden");
    clearActiveIndicators();
    return;
  }

  outlineGate?.classList.add("is-hidden");

  if (view.isPaused) {
    if (stopButton) {
      stopButton.classList.remove("is-hidden");
      stopButton.classList.add("is-paused");
      stopButton.disabled = false;
      stopButton.textContent = "继续创作";
    }
    newStoryButton?.classList.add("is-hidden");
    clearActiveIndicators();
    return;
  }

  if (view.isPausing) {
    if (stopButton) {
      stopButton.classList.remove("is-hidden", "is-paused");
      stopButton.disabled = true;
      stopButton.textContent = "等待当前步骤结束...";
    }
    newStoryButton?.classList.add("is-hidden");
    return;
  }

  if (view.isCompleted) {
    stopButton?.classList.add("is-hidden");
    newStoryButton?.classList.remove("is-hidden");
    return;
  }

  if (view.isFailed) {
    stopButton?.classList.add("is-hidden");
    newStoryButton?.classList.remove("is-hidden");
    clearActiveIndicators();
    return;
  }

  if (stopButton) {
    stopButton.classList.remove("is-hidden", "is-paused");
    stopButton.disabled = false;
    stopButton.textContent = "完成本步骤后暂停";
  }
  newStoryButton?.classList.add("is-hidden");
}

function processTaskEventLogOnly(event) {
  if (!event) return;
  StoryAgentsSSE.assertSuccessfulEvent(event);

  if (event.event === "node_complete") {
    const { data, node } = StoryAgentsSSE.getNodeEventContext(event);
    const agentName = AGENT_LIBRARY[node]?.name || node || "智能体";
    const description = getNodeDescription(node);
    addChatMessage("agent", agentName, description);
    pushLog(`${agentName} 完成`, description);

    if (data.current_chapter_draft && node === "Chapter Writer") {
      const chapterIdx = data.current_chapter_index || state.chapters.length || 1;
      addChatMessage("chapter", `第 ${chapterIdx} 章`, data.current_chapter_draft);
    }
  } else if (event.event === "story_saved") {
    if (event.data?.story_id) state.storyId = event.data.story_id;
    pushLog("存档已保存", "创作内容已写入服务端故事存档。");
    loadHistory();
  } else if (event.event === "story_complete") {
    addSystemMessage("所有章节已生成完毕。");
  }
}

function applyTaskStateSnapshot(snapshot, view) {
  const taskState = snapshot?.state;
  if (!taskState || typeof taskState !== "object") return;

  if (snapshot.story_id) state.storyId = snapshot.story_id;
  if (taskState.story_title) state.title = taskState.story_title;
  if (taskState.story_id) state.storyId = taskState.story_id;
  if (taskState.story_brief) state.artifacts.storyBrief = taskState.story_brief;
  if (taskState.story_bible) state.artifacts.world = taskState.story_bible;
  if (taskState.character_sheets) state.artifacts.characters = taskState.character_sheets;
  if (taskState.plot_outline && !(state.outlineDraft.taskId === state.taskId && state.outlineDraft.dirty)) {
    state.artifacts.outline = taskState.plot_outline;
  }
  if (
    Array.isArray(taskState.chapter_beats) &&
    !(state.outlineDraft.taskId === state.taskId && state.outlineDraft.dirty)
  ) {
    state.chapterBeats = taskState.chapter_beats.map((b) => String(b ?? ""));
  }

  const chapters = Array.isArray(taskState.chapters) ? taskState.chapters : [];
  if (chapters.length > 0) {
    state.chapters = chapters.slice();
    state.selectedChapterIndex = Math.max(
      0,
      Math.min(state.selectedChapterIndex, state.chapters.length - 1),
    );
  }
  const latestChapter =
    taskState.current_chapter_draft ||
    (state.chapters.length > 0 ? state.chapters[state.selectedChapterIndex] : "") ||
    "";
  if (latestChapter) {
    state.artifacts.chapter = latestChapter;
  }
  const renderedManuscript =
    chapters.length > 0 ? StudioState.renderManuscriptFromChapters(chapters) : "";
  if (renderedManuscript) {
    state.artifacts.manuscript = renderedManuscript;
  } else if (taskState.final_manuscript) {
    state.artifacts.manuscript = taskState.final_manuscript;
  }
  if (Array.isArray(taskState.chapter_summaries) && taskState.chapter_summaries.length > 0) {
    state.chapterSummaries = taskState.chapter_summaries.slice();
  }
  if (typeof taskState.continuity_notes === "string" && taskState.continuity_notes) {
    state.continuityNotes = taskState.continuity_notes;
  }
  if (Number(taskState.target_chapter_length) > 0) {
    state.targetChapterLength = Number(taskState.target_chapter_length);
  }

  const activeAgents = getActiveAgents();
  const nodeToAgent = getNodeToAgentMap();
  const completedNodes = Array.isArray(taskState.completed_nodes) ? taskState.completed_nodes : [];
  const completedSet = new Set(completedNodes);
  const isIdleAgentState = view.isCompleted || view.isFailed || view.isAwaitingOutline || view.isPaused;

  if (completedNodes.length > 0) {
    let highestDoneIndex = -1;
    completedNodes.forEach((node) => {
      const idx = nodeToAgent[node];
      if (idx !== undefined) {
        setAgentStatus(idx, "已完成", "done");
        if (idx > highestDoneIndex) highestDoneIndex = idx;
      }
    });

    if (!isIdleAgentState) {
      const currentNodeIdx = taskState.node ? nodeToAgent[taskState.node] : undefined;
      if (currentNodeIdx !== undefined && !completedSet.has(taskState.node)) {
        setAgentStatus(currentNodeIdx, "工作中", "active");
      } else if (highestDoneIndex >= 0 && highestDoneIndex + 1 < activeAgents.length) {
        const nextNode = activeAgents[highestDoneIndex + 1].node;
        if (!completedSet.has(nextNode)) {
          setAgentStatus(highestDoneIndex + 1, "工作中", "active");
        }
      }
    }
  } else if (taskState.node && nodeToAgent[taskState.node] !== undefined && !isIdleAgentState) {
    setAgentStatus(nodeToAgent[taskState.node], "工作中", "active");
  }

  renderArtifactTabs();
  renderArtifactContent();
}

async function pollTask(payload, pollRunId) {
  let lastStateSignature = "";

  while (state.taskId && !taskPollCancelled && pollRunId === activePollRunId) {
    const requestCursor = state.taskCursor;
    let response;
    try {
      response = await fetch(
        `/api/storyagents/tasks/${encodeURIComponent(state.taskId)}?after=${requestCursor}`,
      );
    } catch (networkErr) {
      if (pollRunId !== activePollRunId || taskPollCancelled) return;
      throw createTaskPollError(networkErr?.message || "网络连接中断", {
        httpStatus: null,
        isNetworkError: true,
      });
    }
    if (pollRunId !== activePollRunId || taskPollCancelled) return;

    if (response.status === 404) {
      handleTaskExpiredOrInvalid(
        "上次创作任务已不存在（服务可能已重启或任务已过期），请点击「新建创作」返回设置。",
      );
      return;
    }

    if (!response.ok) {
      let errData = {};
      try {
        errData = await response.json();
      } catch (_) {
        errData = {};
      }
      if (pollRunId !== activePollRunId || taskPollCancelled) return;
      throw createTaskPollError(errData?.error || `HTTP ${response.status}`, {
        httpStatus: response.status,
        isNetworkError: false,
      });
    }

    let snapshot;
    try {
      snapshot = await response.json();
    } catch (_) {
      if (pollRunId !== activePollRunId || taskPollCancelled) return;
      throw createTaskPollError("轮询响应中断", {
        httpStatus: null,
        isNetworkError: true,
      });
    }
    if (pollRunId !== activePollRunId || taskPollCancelled) return;
    if (
      !snapshot ||
      typeof snapshot !== "object" ||
      !StudioState.isValidTaskStatus(snapshot.status)
    ) {
      throw createTaskPollError("轮询返回了未知任务状态，等待重新连接", {
        httpStatus: null,
        isNetworkError: true,
      });
    }

    if (snapshot.workflow_mode) {
      const serverMode = normalizeWorkflowMode(snapshot.workflow_mode);
      if (serverMode !== state.mode) {
        setWorkflowMode(serverMode, {
          rerenderAgents: true,
          rerenderArtifacts: true,
          preservePreview: true,
        });
      }
    }

    const view = StudioState.deriveTaskProgressView(snapshot);
    state.taskStatus = view.status;
    state.pauseRequested = Boolean(snapshot.pause_requested);
    if (snapshot.story_id) {
      state.storyId = snapshot.story_id;
    }

    if (snapshot.state) {
      const nextSignature = `${view.status}:${view.phase}:${JSON.stringify(snapshot.state)}`;
      if (nextSignature !== lastStateSignature) {
        applyTaskStateSnapshot(snapshot, view);
        lastStateSignature = nextSignature;
      }
    }

    const rawEvents = Array.isArray(snapshot.events) ? snapshot.events : [];
    const deduped = StudioState.dedupeTaskEvents(rawEvents, requestCursor, state.seenEventCursor);
    state.seenEventCursor = deduped.seenCursor;
    state.taskCursor =
      typeof snapshot.next_cursor === "number"
        ? Math.max(snapshot.next_cursor, deduped.seenCursor)
        : deduped.seenCursor;

    const errorEvent = deduped.events.find((ev) => ev && ev.error);
    deduped.events.filter((ev) => !ev?.error).forEach(processTaskEventLogOnly);

    if (view.isFailed || errorEvent) {
      applyTaskViewControls(
        {
          ...view,
          isFailed: true,
          progressTitle: "创作失败",
          runStateText: "出错",
          runStateClass: "is-error",
        },
        snapshot,
      );
      clearActiveTask();
      throw createTaskPollError(snapshot.error || errorEvent?.error || "生成任务失败", {
        httpStatus: null,
        isNetworkError: false,
      });
    }

    persistActiveTask(payload);
    applyTaskViewControls(view, snapshot);

    if (view.isCompleted) {
      const completedStoryId = snapshot.story_id || state.storyId;
      if (completedStoryId) {
        try {
          await fetchAndHydrateStory(completedStoryId, {
            switchToManuscript: true,
            shouldApply: () => pollRunId === activePollRunId && !taskPollCancelled,
          });
        } catch (hydrateErr) {
          if (pollRunId !== activePollRunId || taskPollCancelled) return;
          state.storyVersionLoaded = false;
          state.storyUpdatedAt = null;
          state.storyBaseChapterCount = null;
          pushLog("存档同步提醒", `已完成创作，但刷新服务端存档失败：${hydrateErr.message}`);
        }
        if (pollRunId !== activePollRunId || taskPollCancelled) return;
      } else if (hasArtifactContent("manuscript")) {
        state.activeArtifact = "manuscript";
      }
      state.isGenerating = false;
      renderArtifactTabs();
      renderArtifactContent();
      renderSaveStatusUi();
      setArtifactPanelOpen(true);
      markAllAgentsDone();
      finishProgress(view.stage || "生成完成", view.progressTitle || "创作完成");
      setRunState("已完成", "is-done");
      localStorage.setItem("storyagents-h5-form", JSON.stringify(payload));
      clearActiveTask();
      loadHistory();
      break;
    }

    await new Promise((resolve) => window.setTimeout(resolve, 800));
  }
}

async function runApiFlowStream(
  payload,
  existingTask = null,
  { preserveViewOnReconnect = false } = {},
) {
  const isSameTaskReconnect = Boolean(
    preserveViewOnReconnect &&
    existingTask &&
    existingTask.taskId &&
    existingTask.taskId === state.taskId,
  );
  const runMode = normalizeWorkflowMode(existingTask?.mode || payload?.mode || state.mode);
  const pollRunId = ++activePollRunId;

  if (!isSameTaskReconnect) {
    cancelActiveContinuation();
    bumpWorkbenchEpoch();
    invalidateEditRequests();

    setWorkflowMode(runMode, {
      rerenderAgents: true,
      rerenderArtifacts: true,
      resetActivityHint: true,
      preservePreview: true,
    });
    state.artifacts = {};
    state.activeArtifact = "storyBrief";
    state.selectedChapterIndex = 0;
    state.storyId = null;
    state.storyVersionLoaded = false;
    state.storyUpdatedAt = null;
    state.storyBaseChapterCount = null;
    state.lockedChapters = [];
    state.chapterBeats = [];
    state.chapterPreviousVersions = {};
    resetTransientChapterActionFlags();
    clearActiveRewritePreview({ clearInstruction: true });
    resetOutlineDraft();
    state.chapters = [];
    state.chapterSummaries = [];
    state.continuityNotes = "";
    state.taskCursor = 0;
    state.seenEventCursor = 0;
    state.pauseRequested = false;
    state.editSave = StudioState.createEditSaveState();
    renderSaveStatusUi();
  }

  state.isGenerating = true;
  if (approveOutlineButton) approveOutlineButton.disabled = false;
  switchView("studio");
  showStudioRunView(true);
  outlineGate?.classList.add("is-hidden");
  reconnectTaskButton?.classList.add("is-hidden");
  newStoryButton?.classList.add("is-hidden");

  if (isSameTaskReconnect) {
    setProgress(
      Math.min(99, Math.max(progressValue, 5)),
      "正在重新连接任务...",
      "重新连接中",
    );
    setRunState("重新连接中", "is-running");
    addSystemMessage("正在重新连接后台创作任务...");
  } else {
    setProgress(5, existingTask ? "正在恢复任务状态..." : "排队中", "生成中");
    setRunState("生成中", "is-running");
    clearChat();
    addSystemMessage(existingTask ? "已恢复上次创作任务。" : "创作任务已提交，可以安全离开当前页面。");
  }
  submitButton.disabled = true;
  submitButton.textContent = "生成中...";

  const stopButton = document.querySelector("#stop-button");
  if (stopButton) {
    stopButton.classList.remove("is-hidden", "is-paused");
    stopButton.disabled = false;
    stopButton.textContent = "完成本步骤后暂停";
  }

  try {
    taskPollCancelled = false;
    if (existingTask) {
      state.taskId = existingTask.taskId;
      if (!isSameTaskReconnect) {
        state.taskCursor = 0;
        state.seenEventCursor = 0;
      }
    } else {
      const effectiveStyleRef =
        payload.styleReference ||
        StudioState.getEffectiveStyleReference(state.preview, getCurrentFormSignature());
      const response = await fetch("/api/storyagents/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: payload.prompt,
          genre: payload.genre,
          tone: payload.tone,
          audience: payload.audience,
          author_style: payload.authorStyle,
          chapters: Number(payload.chapters),
          chapter_length: Number(payload.chapterLength),
          mode: runMode,
          confirm_outline: runMode !== "quick",
          style_reference: effectiveStyleRef,
        }),
      });
      const raw = await response.text();
      let created = null;
      try {
        created = raw ? JSON.parse(raw) : null;
      } catch (_) {
        created = null;
      }
      if (!response.ok) {
        const detail = raw.trim().slice(0, 200);
        const errMsg =
          (created && created.error) ||
          (detail ? `HTTP ${response.status}: ${detail}` : `HTTP ${response.status}`);
        throw createTaskPollError(errMsg, {
          httpStatus: response.status,
          isNetworkError: false,
        });
      }
      if (!created || !created.task_id) {
        const detail = raw.trim().slice(0, 200);
        throw createTaskPollError(
          detail
            ? `创建任务响应无效（HTTP ${response.status}）: ${detail}`
            : `创建任务响应无效（HTTP ${response.status}）`,
          {
            httpStatus: response.status,
            isNetworkError: false,
          },
        );
      }
      state.taskId = created.task_id;
      state.taskCursor = 0;
      state.seenEventCursor = 0;
      persistActiveTask({ ...payload, mode: runMode });
    }
    await pollTask({ ...payload, mode: runMode }, pollRunId);
  } catch (error) {
    if (pollRunId !== activePollRunId) return;
    const hasStoredTask = Boolean(state.taskId || localStorage.getItem("storyagents-active-task"));
    const pollKind =
      error?.pollKind ||
      StudioState.classifyTaskPollError({
        httpStatus: typeof error?.httpStatus === "number" ? error.httpStatus : null,
        isNetworkError: Boolean(error?.isNetworkError || error instanceof TypeError),
      });

    clearActiveIndicators();
    outlineGate?.classList.add("is-hidden");
    stopButton?.classList.add("is-hidden");

    if (pollKind === "transient" && hasStoredTask) {
      reconnectTaskButton?.classList.remove("is-hidden");
      newStoryButton?.classList.remove("is-hidden");
      setProgress(
        Math.min(99, Math.max(progressValue, 10)),
        "网络连接中断，后台任务可能仍在运行，可点击重新连接或刷新页面恢复",
        "连接中断",
      );
      setRunState("等待重连");
      addSystemMessage("网络连接中断，后台任务可能仍在运行，可点击「重新连接」或刷新页面恢复。");
      pushLog("连接中断", `轮询暂时失败（${error.message}），已保留后台任务，可点击重新连接。`);
    } else {
      clearActiveTask();
      reconnectTaskButton?.classList.add("is-hidden");
      addSystemMessage(`生成失败：${error.message}`);
      failProgress("生成失败，请检查网络或稍后重试", "创作失败");
      setRunState("出错", "is-error");
      newStoryButton?.classList.remove("is-hidden");
    }
  } finally {
    if (pollRunId === activePollRunId) {
      state.isGenerating = false;
      renderArtifactContent();
      renderSaveStatusUi();
      syncPreviewUi();
      if (stopButton && !state.taskId) {
        stopButton.classList.add("is-hidden");
      }
    }
  }
}

function getNodeDescription(node) {
  const descriptions = {
    "Planner": "已完成故事规划，确定了标题和核心设定。",
    "Outline Agent": "已完成章节大纲规划。",
    "Chapter Writer": "已完成当前章节撰写。",
    "Showrunner": "已完成章节审核和整合。",
    "Worldbuilder": "已完成世界观设定。",
    "Character Designer": "已完成角色设计。",
    "Continuity Reviewer": "已完成连续性审核。",
  };
  return descriptions[node] || "已完成处理。";
}

/* ---- Form & Trial Preview ---- */
function readFormValues() {
  const formData = new FormData(form);
  return {
    prompt: String(formData.get("prompt") || "").trim(),
    genre: String(formData.get("genre") || "").trim(),
    tone: String(formData.get("tone") || "").trim(),
    audience: String(formData.get("audience") || "").trim(),
    authorStyle: String(formData.get("author_style") || "").trim(),
    mode: normalizeWorkflowMode(formData.get("workflow_mode") || state.mode),
    chapters: String(formData.get("chapters") || "3"),
    chapterLength: String(formData.get("chapter_length") || "1500"),
  };
}

function getCurrentFormSignature() {
  return StudioState.buildPreviewSignature(readFormValues());
}

function readForm() {
  const values = readFormValues();
  const sig = StudioState.buildPreviewSignature(values);
  return {
    ...values,
    styleReference: StudioState.getEffectiveStyleReference(state.preview, sig),
  };
}

function syncPreviewUi() {
  const currentSig = getCurrentFormSignature();
  const canConfirm = StudioState.canConfirmPreview(state.preview, currentSig);
  const effectiveRef = StudioState.getEffectiveStyleReference(state.preview, currentSig);
  const isConfirmed = Boolean(effectiveRef);
  const isLoading = state.preview.pendingRequestId !== null;

  if (stylePreview) {
    stylePreview.classList.toggle("is-confirmed", isConfirmed);
  }
  if (confirmPreviewButton) {
    confirmPreviewButton.disabled = !canConfirm || isLoading;
    confirmPreviewButton.textContent = isConfirmed ? "已确认当前风格" : "这个风格可以";
  }
  if (submitButton) {
    submitButton.disabled = !isConfirmed;
    if (isConfirmed) {
      submitButton.textContent = "确认风格，开始生成";
    } else if (state.preview.status === "invalidated") {
      submitButton.textContent = "内容已改变，请重新预览";
    } else {
      submitButton.textContent = "确认风格后开始";
    }
  }
  if (previewButton) {
    previewButton.disabled = isLoading;
    previewButton.textContent = isLoading ? "正在生成预览..." : "预览风格（约 200 字）";
  }
}

async function runStylePreview() {
  const payload = readFormValues();
  if (!payload.prompt) {
    promptInput.focus();
    return;
  }
  if (!previewButton || !stylePreview || !stylePreviewText) return;

  if (previewAbortController) {
    previewAbortController.abort();
    previewAbortController = null;
  }

  const reqSignature = StudioState.buildPreviewSignature(payload);
  const started = StudioState.beginPreviewRequest(state.preview, reqSignature);
  state.preview = started.state;
  const reqId = started.requestId;

  const controller = new AbortController();
  previewAbortController = controller;

  syncPreviewUi();
  stylePreview.classList.remove("is-hidden");
  stylePreviewText.textContent = "正在以当前工坊、题材、语气和参考作家生成约 200 字试读……";

  try {
    const response = await fetch("/api/storyagents/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        prompt: payload.prompt,
        genre: payload.genre,
        tone: payload.tone,
        audience: payload.audience,
        author_style: payload.authorStyle,
        chapters: Number(payload.chapters),
        chapter_length: Number(payload.chapterLength),
        mode: payload.mode,
      }),
    });
    const raw = await response.text();
    let data = null;
    try {
      data = raw ? JSON.parse(raw) : null;
    } catch (_) {
      data = null;
    }
    if (!response.ok) {
      const detail = raw.trim().slice(0, 200);
      throw new Error(
        (data && data.error) ||
          (detail ? `HTTP ${response.status}: ${detail}` : `HTTP ${response.status}`),
      );
    }
    if (!data || typeof data !== "object") {
      const detail = raw.trim().slice(0, 200);
      throw new Error(
        detail
          ? `预览响应无效（HTTP ${response.status}）: ${detail}`
          : `预览响应无效（HTTP ${response.status}）`,
      );
    }

    const currentSig = getCurrentFormSignature();
    const resolved = StudioState.resolvePreviewResponse(
      state.preview,
      reqId,
      reqSignature,
      currentSig,
      data.preview,
    );
    if (!resolved.applied) {
      return;
    }
    state.preview = resolved.state;
    stylePreviewText.textContent = state.preview.text || state.preview.error;
    syncPreviewUi();
  } catch (error) {
    if (error && error.name === "AbortError") {
      return;
    }
    const currentSig = getCurrentFormSignature();
    const rejected = StudioState.rejectPreviewResponse(
      state.preview,
      reqId,
      reqSignature,
      currentSig,
      error.message,
    );
    if (!rejected.applied) {
      return;
    }
    state.preview = rejected.state;
    stylePreviewText.textContent = `预览失败：${state.preview.error}`;
    syncPreviewUi();
  } finally {
    if (previewAbortController === controller) {
      previewAbortController = null;
    }
    if (state.preview.pendingRequestId === null) {
      syncPreviewUi();
    }
  }
}

function invalidatePreviewConfirmation() {
  if (previewAbortController) {
    previewAbortController.abort();
    previewAbortController = null;
  }
  const prevStatus = state.preview.status;
  state.preview = StudioState.invalidatePreview(state.preview);
  if (
    stylePreview &&
    !stylePreview.classList.contains("is-hidden") &&
    stylePreviewText &&
    (state.preview.status === "invalidated" || prevStatus === "loading")
  ) {
    stylePreviewText.textContent = "创作条件或工坊已变更，请重新试写并确认风格。";
  }
  syncPreviewUi();
}

async function restoreActiveTask({ preserveViewOnReconnect = false } = {}) {
  const raw = localStorage.getItem("storyagents-active-task");
  if (!raw) return;
  let active = null;
  try {
    active = JSON.parse(raw);
  } catch (error) {
    console.warn("本地任务记录损坏，已清除", error);
    localStorage.removeItem("storyagents-active-task");
    return;
  }
  if (!active || typeof active.taskId !== "string" || !active.taskId.trim() || !active.payload || typeof active.payload !== "object") {
    localStorage.removeItem("storyagents-active-task");
    return;
  }
  const shouldPreserveView = Boolean(
    preserveViewOnReconnect && active.taskId && active.taskId === state.taskId,
  );
  try {
    await runApiFlowStream(active.payload, active, {
      preserveViewOnReconnect: shouldPreserveView,
    });
  } catch (error) {
    console.warn("恢复创作任务失败", error);
  }
}

function hydrateStoredForm() {
  const raw = localStorage.getItem("storyagents-h5-form");
  if (!raw) {
    return;
  }
  try {
    const data = JSON.parse(raw);
    ["prompt", "genre", "tone", "audience", "authorStyle"].forEach((key) => {
      const fieldId = key === "authorStyle" ? "author-style" : key;
      const field = document.querySelector(`#${fieldId}`);
      if (typeof data[key] === "string" && field) {
        field.value = data[key];
      }
    });
    if (data.chapters) {
      chapterSlider.value = data.chapters;
      chapterCount.textContent = `${data.chapters} 章`;
    }
    if (data.chapterLength && chapterLengthSlider && chapterLengthCount) {
      chapterLengthSlider.value = data.chapterLength;
      chapterLengthCount.textContent = `${data.chapterLength} 字`;
    }
    if (data.mode) {
      setWorkflowMode(data.mode, {
        rerenderAgents: true,
        rerenderArtifacts: true,
        resetActivityHint: true,
        preservePreview: true,
      });
    } else {
      updateWorkflowModeUi();
    }
  } catch (error) {
    console.warn("保存的墨神表单解析失败", error);
  }
}

function bootstrap() {
  chapterSlider.addEventListener("input", () => {
    applyWorkshopLimits(getWorkflowConfig());
  });

  if (chapterLengthSlider && chapterLengthCount) {
    chapterLengthSlider.addEventListener("input", () => {
      applyWorkshopLimits(getWorkflowConfig());
    });
  }

  if (modeGrid) {
    modeGrid.querySelectorAll(".mode-card").forEach((card) => {
      card.addEventListener("click", () => {
        setWorkflowMode(card.dataset.mode, {
          rerenderAgents: true,
          rerenderArtifacts: true,
          resetActivityHint: true,
          invalidatePreview: true,
        });
      });
    });
  }

  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      promptInput.value = chip.dataset.prompt || "";
      invalidatePreviewConfirmation();
      promptInput.focus();
    });
  });

  const presetGrid = document.querySelector("#preset-grid");
  if (presetGrid) {
    presetGrid.querySelectorAll(".preset-card").forEach((card) => {
      card.addEventListener("click", () => {
        const presetKey = card.dataset.preset;
        const preset = STYLE_PRESETS[presetKey];
        if (!preset) return;

        document.querySelector("#genre").value = preset.genre;
        document.querySelector("#tone").value = preset.tone;
        document.querySelector("#audience").value = preset.audience;

        if (!promptInput.value.trim()) {
          promptInput.value = preset.prompt_hint;
        }
        invalidatePreviewConfirmation();

        presetGrid.querySelectorAll(".preset-card").forEach((c) => c.classList.remove("is-selected"));
        card.classList.add("is-selected");

        promptInput.focus();
      });
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = readForm();
    if (!payload.prompt) {
      promptInput.focus();
      return;
    }
    const currentSig = getCurrentFormSignature();
    const effectiveStyleRef = StudioState.getEffectiveStyleReference(state.preview, currentSig);
    if (!effectiveStyleRef) {
      stylePreview?.classList.remove("is-hidden");
      if (stylePreviewText && !stylePreviewText.textContent.trim()) {
        stylePreviewText.textContent = "请先生成约 200 字试写并确认风格，再开始正式创作。";
      }
      syncPreviewUi();
      return;
    }
    await runApiFlowStream({ ...payload, styleReference: effectiveStyleRef });
  });

  if (previewButton) {
    previewButton.addEventListener("click", runStylePreview);
  }
  retryPreviewButton?.addEventListener("click", runStylePreview);
  confirmPreviewButton?.addEventListener("click", () => {
    const currentSig = getCurrentFormSignature();
    const result = StudioState.confirmPreview(state.preview, currentSig);
    if (!result.confirmed) {
      syncPreviewUi();
      return;
    }
    state.preview = result.state;
    syncPreviewUi();
  });

  form.addEventListener("input", (event) => {
    if (event.target?.id !== "preview-button") invalidatePreviewConfirmation();
  });
  form.addEventListener("change", invalidatePreviewConfirmation);

  const stopButton = document.querySelector("#stop-button");
  if (stopButton) {
    stopButton.addEventListener("click", async () => {
      if (!state.taskId) return;
      const reqTaskId = state.taskId;
      const reqEpoch = activeWorkbenchEpoch;
      const reqPollRunId = activePollRunId;
      const isStaleControl = () =>
        reqEpoch !== activeWorkbenchEpoch ||
        reqPollRunId !== activePollRunId ||
        state.taskId !== reqTaskId;
      const action = state.taskStatus === "paused" ? "resume" : "pause";
      stopButton.disabled = true;
      try {
        const response = await fetch(`/api/storyagents/tasks/${encodeURIComponent(reqTaskId)}/${action}`, {
          method: "POST",
        });
        if (isStaleControl()) return;
        let snapshot = {};
        try {
          snapshot = await response.json();
        } catch (_) {
          snapshot = {};
        }
        if (isStaleControl()) return;
        if (response.status === 404) {
          handleTaskExpiredOrInvalid(
            "当前创作任务已不存在（服务可能已重启或任务已过期），请点击「新建创作」返回设置。",
          );
          return;
        }
        if (!response.ok) {
          addSystemMessage(`操作失败：${snapshot.error || response.status}`);
          stopButton.disabled = false;
          return;
        }
        if (!StudioState.isValidTaskStatus(snapshot?.status)) {
          addSystemMessage("操作响应异常，等待轮询同步状态。");
          stopButton.disabled = false;
          return;
        }
        const view = StudioState.deriveTaskProgressView(snapshot);
        state.taskStatus = view.status;
        state.pauseRequested = Boolean(snapshot.pause_requested);
        applyTaskViewControls(view, snapshot);
      } catch (error) {
        if (isStaleControl()) return;
        addSystemMessage(`操作失败：${error.message}`);
        stopButton.disabled = false;
      }
    });
  }

  reconnectTaskButton?.addEventListener("click", () => {
    reconnectTaskButton.classList.add("is-hidden");
    restoreActiveTask({ preserveViewOnReconnect: true });
  });

  newStoryButton?.addEventListener("click", () => {
    if (!confirmDiscardUnsavedEdits("新建创作")) {
      return;
    }
    cancelActiveContinuation();
    bumpWorkbenchEpoch();
    activePollRunId += 1;
    taskPollCancelled = true;
    state.isGenerating = false;
    state.taskStatus = "idle";
    state.pauseRequested = false;
    state.storyVersionLoaded = false;
    state.storyUpdatedAt = null;
    state.storyBaseChapterCount = null;
    state.lockedChapters = [];
    state.chapterBeats = [];
    state.chapterPreviousVersions = {};
    resetTransientChapterActionFlags();
    clearActiveRewritePreview({ clearInstruction: true });
    resetOutlineDraft();
    invalidateEditRequests();
    clearActiveTask();
    clearActiveIndicators();
    state.editSave = StudioState.createEditSaveState();
    if (approveOutlineButton) approveOutlineButton.disabled = false;
    renderSaveStatusUi();
    outlineGate?.classList.add("is-hidden");
    stopButton?.classList.add("is-hidden");
    reconnectTaskButton?.classList.add("is-hidden");
    newStoryButton.classList.add("is-hidden");
    resetProgress();
    setRunState("就绪");
    showStudioRunView(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  approveOutlineButton?.addEventListener("click", async () => {
    if (!state.taskId || state.outlineDraft.saving) return;
    if (!validateOutlineDraftForSubmit()) return;
    const reqTaskId = state.taskId;
    const reqEpoch = activeWorkbenchEpoch;
    const reqPollRunId = activePollRunId;
    const isStaleControl = () =>
      reqEpoch !== activeWorkbenchEpoch ||
      reqPollRunId !== activePollRunId ||
      state.taskId !== reqTaskId;
    const outlinePayload = getOutlinePayloadFromDraft();
    approveOutlineButton.disabled = true;
    try {
      const response = await fetch(`/api/storyagents/tasks/${encodeURIComponent(reqTaskId)}/approve-outline`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(outlinePayload),
      });
      if (isStaleControl()) return;
      const { raw, data } = await readJsonSafely(response);
      const snapshot = data || {};
      if (isStaleControl()) return;
      if (response.status === 404) {
        handleTaskExpiredOrInvalid(
          "当前创作任务已不存在（服务可能已重启或任务已过期），请点击「新建创作」返回设置。",
        );
        return;
      }
      if (!response.ok) {
        const msg = formatApiErrorMessage(response.status, snapshot, raw, "确认大纲失败");
        state.outlineDraft.statusText = `确认失败（修改仍保留）：${msg}`;
        state.outlineDraft.statusKind = "error";
        renderOutlineGateEditor();
        renderInspectorOutline();
        addSystemMessage(`确认大纲失败：${msg}`);
        return;
      }
      if (!StudioState.isValidTaskStatus(snapshot?.status)) {
        addSystemMessage("确认大纲响应异常，等待轮询同步状态。");
        return;
      }
      state.outlineDraft.dirty = false;
      state.outlineDraft.saving = false;
      state.outlineDraft.beatsClearedByMarkdown = false;
      state.outlineDraft.baseMarkdown = snapshot?.state?.plot_outline || outlinePayload.plot_outline;
      state.outlineDraft.markdown = state.outlineDraft.baseMarkdown;
      state.outlineDraft.beats = Array.isArray(snapshot?.state?.chapter_beats)
        ? snapshot.state.chapter_beats.map((b) => String(b ?? ""))
        : Array.isArray(outlinePayload.chapter_beats)
          ? outlinePayload.chapter_beats
          : [];
      state.outlineDraft.statusText = "";
      state.outlineDraft.statusKind = "";
      state.artifacts.outline = state.outlineDraft.markdown;
      state.chapterBeats = state.outlineDraft.beats.slice();
      const view = StudioState.deriveTaskProgressView(snapshot);
      state.taskStatus = view.status;
      state.pauseRequested = Boolean(snapshot.pause_requested);
      if (snapshot.state) {
        applyTaskStateSnapshot(snapshot, view);
      }
      applyTaskViewControls(view, snapshot);
    } catch (error) {
      if (isStaleControl()) return;
      state.outlineDraft.statusText = `确认失败（修改仍保留）：${error.message}`;
      state.outlineDraft.statusKind = "error";
      renderOutlineGateEditor();
      renderInspectorOutline();
      addSystemMessage(`确认大纲失败：${error.message}`);
    } finally {
      if (!isStaleControl()) {
        approveOutlineButton.disabled = Boolean(state.outlineDraft.saving || !state.taskId);
      }
    }
  });

  outlineModeToggle?.addEventListener("click", () => toggleOutlineEditorMode("gate"));
  outlineGateTextarea?.addEventListener("input", () => {
    handleOutlineMarkdownInput(outlineGateTextarea.value, outlineGateTextarea);
  });
  saveOutlineDraftButton?.addEventListener("click", saveOutlineDraft);
  inspectorOutlineModeToggle?.addEventListener("click", () => toggleOutlineEditorMode("inspector"));
  inspectorOutlineTextarea?.addEventListener("input", () => {
    if (state.taskStatus === "awaiting_outline" && state.taskId) {
      handleOutlineMarkdownInput(inspectorOutlineTextarea.value, inspectorOutlineTextarea);
    }
  });
  inspectorSaveOutlineBtn?.addEventListener("click", saveOutlineDraft);

  chapterDrawerToggle?.addEventListener("click", () => {
    if (!workbenchShell) return;
    if (isMobileWorkbench()) {
      setMobileDrawerOpen(!workbenchShell.classList.contains("is-drawer-open"));
      return;
    }
    const nextCollapsed = !workbenchShell.classList.contains("is-sidebar-collapsed");
    workbenchShell.classList.toggle("is-sidebar-collapsed", nextCollapsed);
    chapterDrawerToggle.setAttribute("aria-expanded", String(!nextCollapsed));
  });
  collapseSidebarBtn?.addEventListener("click", () => {
    if (!workbenchShell) return;
    if (isMobileWorkbench()) {
      setMobileDrawerOpen(false);
      return;
    }
    workbenchShell.classList.add("is-sidebar-collapsed");
    chapterDrawerToggle?.setAttribute("aria-expanded", "false");
  });
  chapterDrawerBackdrop?.addEventListener("click", () => setMobileDrawerOpen(false));
  window.addEventListener("resize", () => {
    if (!isMobileWorkbench()) {
      setMobileDrawerOpen(false);
    }
    syncChapterDrawerAriaExpanded();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && workbenchShell?.classList.contains("is-drawer-open")) {
      setMobileDrawerOpen(false);
    }
  });

  unlockActiveChapterBtn?.addEventListener("click", () => {
    if (isActiveChapterLocked()) {
      toggleChapterLock(state.selectedChapterIndex, false);
    }
  });

  toggleInspectorBtn?.addEventListener("click", () => {
    setInspectorOpen(!state.inspectorOpen);
  });
  closeInspectorBtn?.addEventListener("click", () => setInspectorOpen(false));
  document.querySelectorAll(".inspector-tab").forEach((tabBtn) => {
    tabBtn.addEventListener("click", () => {
      const nextTab = tabBtn.dataset.inspectorTab;
      if (nextTab) {
        state.inspectorTab = nextTab;
        renderInspector();
      }
    });
  });

  rewriteGenerateBtn?.addEventListener("click", generateChapterRewritePreview);
  rewriteCancelBtn?.addEventListener("click", () => clearActiveRewritePreview());
  rewriteDiscardBtn?.addEventListener("click", () => clearActiveRewritePreview());
  rewriteAcceptBtn?.addEventListener("click", acceptChapterRewrite);
  rollbackChapterBtn?.addEventListener("click", rollbackActiveChapter);

  if (retrySaveButton) {
    retrySaveButton.addEventListener("click", retrySavePendingChapters);
  }

  const clearChatBtn = document.querySelector("#clear-chat");
  if (clearChatBtn) {
    clearChatBtn.addEventListener("click", clearChat);
  }
  const showArtifactsBtn = document.querySelector("#show-artifacts");
  if (showArtifactsBtn) {
    showArtifactsBtn.addEventListener("click", () => {
      const panel = document.querySelector("#artifact-panel");
      if (!panel) return;
      setArtifactPanelOpen(panel.classList.contains("is-collapsed"));
    });
  }

  renderAgentCards();
  renderArtifactTabs();
  renderArtifactContent();
  renderSaveStatusUi();
  resetLog();
  resetProgress();
  updateWorkflowModeUi();
  renderModePresets();
  hydrateStoredForm();
  syncPreviewUi();
  loadHistory();
  initEditToolbar();
  document.body.dataset.bootstrap = "ready";
  openStudioFromHash();
  restoreActiveTask();
}

/* ---- History ---- */

async function loadHistory() {
  const list = document.querySelector("#history-list");
  if (!list) return;
  list.innerHTML = "<p style='color:var(--text-tertiary);font-size:0.85rem'>正在加载历史记录...</p>";
  try {
    const res = await fetch("/api/storyagents/stories");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const stories = await res.json();
    renderHistory(stories);
  } catch (e) {
    list.innerHTML = "<p style='color:var(--text-tertiary);font-size:0.85rem'>无法加载历史记录</p>";
  }
}

function renderHistory(stories) {
  const list = document.querySelector("#history-list");
  if (!stories.length) {
    list.innerHTML = "<p style='color:var(--text-tertiary);font-size:0.85rem'>还没有创作记录，快去生成一篇吧。</p>";
    return;
  }
  list.innerHTML = "";
  stories.forEach((s) => {
    const card = document.createElement("div");
    card.className = "history-card";
    card.innerHTML = `
      <div class="history-card-head">
        <h3>${escapeHtml(s.title || "未命名")}</h3>
        <span>${escapeHtml(s.created_at || "")}</span>
      </div>
      <p class="history-prompt">${escapeHtml(s.prompt || "").slice(0, 80)}</p>
      <div class="history-card-footer">
        <div class="history-meta">
          <span>${escapeHtml(s.genre || "")}</span>
          ${s.author_style ? `<span>${escapeHtml(s.author_style)}</span>` : ""}
          <span>${escapeHtml(getWorkflowConfig(s.mode || "quick").label)}</span>
          <span>${s.chapters || 0} 章</span>
        </div>
        <div class="history-actions">
          <button class="history-act-btn history-act-primary" data-action="edit" data-id="${escapeAttr(s.id)}" type="button">编辑作品</button>
          <button class="history-act-btn" data-action="view" data-id="${escapeAttr(s.id)}" type="button">查看</button>
          <button class="history-act-btn" data-action="continue" data-id="${escapeAttr(s.id)}" type="button">续写</button>
          <button class="history-act-btn" data-action="export" data-id="${escapeAttr(s.id)}" type="button">导出</button>
          <button class="history-act-btn history-act-delete" data-action="delete" data-id="${escapeAttr(s.id)}" type="button">删除</button>
        </div>
      </div>
    `;
    list.appendChild(card);
  });

  list.querySelectorAll(".history-act-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const action = btn.dataset.action;
      const id = btn.dataset.id;
      if (action === "edit") openStoryInWorkbench(id);
      else if (action === "view") loadStory(id);
      else if (action === "continue") continueStory(id);
      else if (action === "delete") deleteStory(id);
      else if (action === "export") exportStory(id);
    });
  });
}

async function openStoryInWorkbench(id) {
  if (!confirmDiscardUnsavedEdits("打开其他作品")) {
    return false;
  }
  try {
    cancelActiveContinuation();
    const myEpoch = bumpWorkbenchEpoch();
    activePollRunId += 1;
    taskPollCancelled = true;
    state.isGenerating = false;
    state.taskStatus = "idle";
    state.pauseRequested = false;
    resetTransientChapterActionFlags();
    resetOutlineDraft();
    clearActiveRewritePreview({ clearInstruction: true });
    const myPollRunId = activePollRunId;
    const myContinueRunId = activeContinueRunId;
    invalidateEditRequests();
    const hydrated = await fetchAndHydrateStory(id, {
      switchToManuscript: true,
      shouldApply: () =>
        activeWorkbenchEpoch === myEpoch &&
        activePollRunId === myPollRunId &&
        activeContinueRunId === myContinueRunId,
    });
    if (
      !hydrated ||
      activeWorkbenchEpoch !== myEpoch ||
      activePollRunId !== myPollRunId ||
      activeContinueRunId !== myContinueRunId
    ) {
      return false;
    }
    switchView("studio");
    showStudioRunView(true);
    outlineGate?.classList.add("is-hidden");
    document.querySelector("#stop-button")?.classList.add("is-hidden");
    reconnectTaskButton?.classList.add("is-hidden");
    newStoryButton?.classList.remove("is-hidden");
    setArtifactPanelOpen(true);
    markAllAgentsDone();
    const total = state.chapters.length;
    setProgress(100, total > 0 ? `已加载存档（共 ${total} 章）` : "已加载存档", state.title || "已加载作品");
    setRunState("已加载", "is-done");
    clearChat();
    addSystemMessage(
      `已从历史打开《${state.title || "未命名故事"}》（共 ${total} 章）。可在右侧「成稿」或「章节」中选中文本直接修改并保存。`,
    );
    pushLog("打开作品", `已载入《${state.title || "未命名故事"}》，可直接编辑、续写或导出。`);
    scrollToOutput();
    return true;
  } catch (error) {
    alert(`打开工作台失败：${error.message}`);
    return false;
  }
}

async function loadStory(id) {
  try {
    const res = await fetch(`/api/storyagents/stories/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error("Not found");
    const data = await res.json();

    const renderedFromChapters =
      Array.isArray(data.chapters) && data.chapters.length > 0
        ? StudioState.renderManuscriptFromChapters(data.chapters)
        : "";
    const manuscript =
      renderedFromChapters ||
      data.final_manuscript ||
      data.current_chapter_draft ||
      "暂无成稿内容。";
    const title = data.story_title || "未命名故事";

    const overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) overlay.remove();
    });

    const modal = document.createElement("div");
    modal.className = "modal";
    modal.innerHTML = `
      <div class="modal-head">
        <h2>${escapeHtml(title)}</h2>
        <button class="modal-close" type="button">&times;</button>
      </div>
      <div class="modal-body">
        <pre>${escapeHtml(manuscript)}</pre>
      </div>
      <div class="modal-footer">
        <button class="primary-button" type="button" data-action="open-workbench">打开工作台编辑</button>
        <button class="export-btn" type="button" data-action="export-txt">导出 TXT</button>
        <button class="export-btn" type="button" data-action="export-docx">导出 DOCX</button>
      </div>
    `;

    modal.querySelector(".modal-close").addEventListener("click", () => overlay.remove());
    modal.querySelector('[data-action="open-workbench"]').addEventListener("click", async () => {
      const opened = await openStoryInWorkbench(id);
      if (opened !== false) {
        overlay.remove();
      }
    });
    modal.querySelector('[data-action="export-txt"]').addEventListener("click", () => {
      const safeName = title.replace(/[\\/*?:"<>|]/g, "").slice(0, 60) || "story";
      const blob = new Blob([manuscript], { type: "text/plain;charset=utf-8" });
      triggerDownload(blob, `${safeName}.txt`);
    });
    modal.querySelector('[data-action="export-docx"]').addEventListener("click", async () => {
      const { Document, Paragraph, TextRun, Packer, HeadingLevel, AlignmentType } = docx;
      const lines = manuscript.split("\n");
      const children = [];
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) { children.push(new Paragraph({ text: "" })); continue; }
        const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)/);
        if (headingMatch) {
          const level = headingMatch[1].length === 1 ? HeadingLevel.HEADING_1
            : headingMatch[1].length === 2 ? HeadingLevel.HEADING_2
            : HeadingLevel.HEADING_3;
          children.push(new Paragraph({
            heading: level,
            alignment: level === HeadingLevel.HEADING_1 ? AlignmentType.CENTER : AlignmentType.LEFT,
            children: [new TextRun({ text: headingMatch[2], bold: true, font: "Microsoft YaHei" })],
          }));
        } else {
          children.push(new Paragraph({
            children: [new TextRun({ text: trimmed, font: "Microsoft YaHei", size: 24 })],
            spacing: { line: 360 },
          }));
        }
      }
      const doc = new Document({ sections: [{ children }] });
      const blob = await Packer.toBlob(doc);
      const safeName = title.replace(/[\\/*?:"<>|]/g, "").slice(0, 60) || "story";
      triggerDownload(blob, `${safeName}.docx`);
    });

    overlay.appendChild(modal);
    document.body.appendChild(overlay);
  } catch (e) {
    alert("加载失败：" + e.message);
  }
}

async function deleteStory(id) {
  if (!confirm("确定要删除这个故事吗？删除后无法恢复。")) return;
  try {
    const res = await fetch(`/api/storyagents/stories/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    loadHistory();
  } catch (e) {
    pushLog("删除失败", "无法删除故事：" + e.message);
  }
}

async function exportStory(id) {
  loadStory(id);
}

async function continueStory(id) {
  if (!confirmDiscardUnsavedEdits("续写")) {
    return;
  }

  cancelContinuePreflight();
  const preflightSeq = ++activeContinuePreflightSeq;
  const preflightAbort = new AbortController();
  activeContinuePreflightAbort = preflightAbort;

  let continuationMode = state.mode;
  let usedContinuations = 0;
  let existingChapterCount = null;
  try {
    const storyResponse = await fetch(
      `/api/storyagents/stories/${encodeURIComponent(id)}`,
      { signal: preflightAbort.signal },
    );
    if (preflightSeq !== activeContinuePreflightSeq) return;
    if (storyResponse.ok) {
      const storyData = await storyResponse.json();
      if (preflightSeq !== activeContinuePreflightSeq) return;
      continuationMode = normalizeWorkflowMode(
        storyData.workflow_mode || storyData._workflow_mode || continuationMode,
      );
      usedContinuations = Number(storyData._continuation_count || 0);
      if (Array.isArray(storyData.chapters)) {
        existingChapterCount = storyData.chapters.length;
      }
    }
  } catch (error) {
    if (preflightSeq !== activeContinuePreflightSeq) return;
    if (error && error.name === "AbortError") return;
    console.warn("读取故事模式失败，继续沿用当前模式。", error);
  } finally {
    if (activeContinuePreflightAbort === preflightAbort) {
      activeContinuePreflightAbort = null;
    }
  }
  if (preflightSeq !== activeContinuePreflightSeq) return;

  const limits = getWorkflowConfig(continuationMode).limits;
  if (limits.maxContinuations !== null && usedContinuations >= limits.maxContinuations) {
    alert(`${getWorkflowConfig(continuationMode).label}最多续写 ${limits.maxContinuations} 次。`);
    return;
  }
  const rangeHint = limits.maxContinuationChapters
    ? `1-${limits.maxContinuationChapters}`
    : "任意正整数";
  const suggested = Math.min(limits.maxContinuationChapters || 3, 3);
  const continueChapters = prompt(`请输入续写章节数（${rangeHint}）：`, String(suggested));
  if (!continueChapters) return;

  const chapters = parseInt(continueChapters, 10);
  if (
    isNaN(chapters) ||
    chapters < 1 ||
    (limits.maxContinuationChapters !== null && chapters > limits.maxContinuationChapters)
  ) {
    alert(limits.maxContinuationChapters
      ? `请输入有效的章节数（1-${limits.maxContinuationChapters}）`
      : "请输入大于 0 的章节数");
    return;
  }

  const expectedMinChapters =
    existingChapterCount === null ? null : existingChapterCount + chapters;

  // Switch to studio view and bind this continuation run to a monotonic run id + AbortController
  cancelActiveContinuation();
  bumpWorkbenchEpoch();
  const myContinueRunId = ++activeContinueRunId;
  const controller = new AbortController();
  activeContinueAbortController = controller;

  activePollRunId += 1;
  taskPollCancelled = true;
  state.isGenerating = false;
  invalidateEditRequests();
  activeSelection = null;
  currentEditResult = null;
  document.querySelector("#edit-toolbar")?.classList.add("is-hidden");
  document.querySelector("#edit-modal-overlay")?.classList.add("is-hidden");
  state.isContinuing = true;
  state.continuationSaveState = "saving";
  setWorkflowMode(continuationMode, {
    rerenderAgents: true,
    rerenderArtifacts: true,
    resetActivityHint: true,
    preservePreview: true,
  });
  switchView("studio");
  showStudioRunView(true);
  outlineGate?.classList.add("is-hidden");
  document.querySelector("#stop-button")?.classList.add("is-hidden");
  reconnectTaskButton?.classList.add("is-hidden");
  newStoryButton?.classList.add("is-hidden");
  state.storyId = id;
  state.storyVersionLoaded = false;
  state.storyUpdatedAt = null;
  state.storyBaseChapterCount = null;
  state.lockedChapters = [];
  state.chapterBeats = [];
  state.chapterPreviousVersions = {};
  resetTransientChapterActionFlags();
  clearActiveRewritePreview({ clearInstruction: true });
  resetOutlineDraft();
  state.artifacts = {};
  state.activeArtifact = "storyBrief";
  state.selectedChapterIndex = 0;
  state.chapters = [];
  state.chapterSummaries = [];
  state.continuityNotes = "";
  state.editSave = StudioState.createEditSaveState();
  renderSaveStatusUi();

  const initialView = StudioState.deriveContinuationProgressView(null, [], chapters, false);
  setProgress(initialView.progress, initialView.stage, initialView.progressTitle);
  setRunState("续写中", "is-running");

  clearChat();
  addSystemMessage(`开始续写故事，计划新增 ${chapters} 章。`);
  pushLog("开始续写", `正在续写故事，计划生成 ${chapters} 章...`);

  try {
    const response = await fetch("/api/storyagents/continue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        story_id: id,
        continue_chapters: chapters,
        mode: continuationMode,
      }),
    });
    if (myContinueRunId !== activeContinueRunId) return;

    if (!response.ok) {
      const raw = await response.text();
      if (myContinueRunId !== activeContinueRunId) return;
      let errData = null;
      try {
        errData = raw ? JSON.parse(raw) : null;
      } catch (_) {
        errData = null;
      }
      const detail = raw.trim().slice(0, 200);
      throw new Error(
        (errData && errData.error) ||
          (detail ? `HTTP ${response.status}: ${detail}` : `HTTP ${response.status}`),
      );
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const completedNodes = [];
    let storySaved = false;
    let storyCompleteSeen = false;
    let savedStoryId = id;

    while (true) {
      const { done, value } = await reader.read();
      if (myContinueRunId !== activeContinueRunId) return;
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        if (myContinueRunId !== activeContinueRunId) return;
        if (!line.startsWith("data:")) continue;

        let event;
        try {
          event = StoryAgentsSSE.parseEventLine(line);
        } catch (parseError) {
          console.warn("SSE parse error:", parseError);
          continue;
        }
        if (!event) continue;
        StoryAgentsSSE.assertSuccessfulEvent(event);

        if (event.event === "node_complete") {
          const { data, node } = StoryAgentsSSE.getNodeEventContext(event);
          if (node) completedNodes.push(node);

          const agentIndex = getNodeToAgentMap()[node];
          if (agentIndex !== undefined) {
            setAgentStatus(agentIndex, "已完成", "done");
            const nextIndex = agentIndex + 1;
            if (nextIndex < getActiveAgents().length) {
              setAgentStatus(nextIndex, "工作中", "active");
            }
          }

          if (data.story_title) state.title = data.story_title;
          if (data.story_id) {
            state.storyId = data.story_id;
            savedStoryId = data.story_id;
          }
          if (data.current_chapter_draft) state.artifacts.chapter = data.current_chapter_draft;
          if (Array.isArray(data.chapters) && data.chapters.length > 0) {
            state.chapters = data.chapters.slice();
            state.artifacts.manuscript =
              StudioState.renderManuscriptFromChapters(data.chapters) || data.final_manuscript || "";
          }
          if (Array.isArray(data.chapter_summaries)) {
            state.chapterSummaries = data.chapter_summaries.slice();
          }
          if (typeof data.continuity_notes === "string" && data.continuity_notes) {
            state.continuityNotes = data.continuity_notes;
          }

          const contView = StudioState.deriveContinuationProgressView(
            data,
            completedNodes,
            data.target_chapters || chapters,
            false,
          );
          setProgress(contView.progress, contView.stage, contView.progressTitle);

          const agentName = AGENT_LIBRARY[node]?.name || node;
          const desc = getNodeDescription(node);
          addChatMessage("agent", agentName, desc);
          if (data.current_chapter_draft && node === "Chapter Writer") {
            const chapterIdx = data.current_chapter_index || state.chapters.length || 1;
            addChatMessage("chapter", `续写第 ${chapterIdx} 章`, data.current_chapter_draft);
          }
          pushLog(`${agentName} 完成`, desc);
          renderArtifactTabs();
          renderArtifactContent();
        }

        if (event.event === "story_complete") {
          storyCompleteSeen = true;
          markAllAgentsDone();
          if (!storySaved) {
            setProgress(95, `已完成 ${chapters}/${chapters} 章 · 正在保存存档`, "正在续写");
          }
          pushLog("续写完成", "所有续写章节已生成完毕，正在同步存档。");
        }

        if (event.event === "story_saved") {
          storySaved = true;
          savedStoryId = event.data?.story_id || savedStoryId || id;
          await fetchAndHydrateStory(savedStoryId, {
            switchToManuscript: true,
            signal: controller.signal,
            shouldApply: () => myContinueRunId === activeContinueRunId,
          });
          if (myContinueRunId !== activeContinueRunId) return;
          state.isContinuing = false;
          state.continuationSaveState = "idle";
          renderArtifactContent();
          renderSaveStatusUi();
          setArtifactPanelOpen(true);
          markAllAgentsDone();
          const doneView = StudioState.deriveContinuationProgressView(null, completedNodes, chapters, true);
          setProgress(doneView.progress, doneView.stage, doneView.progressTitle);
          setRunState("已完成", "is-done");
          addSystemMessage("续写存档已同步完成，可直接编辑或导出。");
          loadHistory();
        }
      }
    }

    if (myContinueRunId !== activeContinueRunId) return;

    if (!storySaved) {
      let verifiedChapterCount = null;
      if (storyCompleteSeen) {
        try {
          const verifyResponse = await fetch(
            `/api/storyagents/stories/${encodeURIComponent(savedStoryId)}`,
            { signal: controller.signal },
          );
          if (myContinueRunId !== activeContinueRunId) return;
          if (verifyResponse.ok) {
            const verified = await verifyResponse.json();
            if (myContinueRunId !== activeContinueRunId) return;
            if (Array.isArray(verified?.chapters)) {
              verifiedChapterCount = verified.chapters.length;
            }
          }
        } catch (verifyErr) {
          if (myContinueRunId !== activeContinueRunId) return;
          console.warn("校验续写存档失败", verifyErr);
        }
      }

      const completion = StudioState.evaluateContinuationCompletion({
        storySaved,
        storyCompleteSeen,
        verifiedChapterCount,
        expectedMinChapters,
      });

      if (completion.confirmed) {
        await fetchAndHydrateStory(savedStoryId, {
          switchToManuscript: true,
          signal: controller.signal,
          shouldApply: () => myContinueRunId === activeContinueRunId,
        });
        if (myContinueRunId !== activeContinueRunId) return;
        state.isContinuing = false;
        state.continuationSaveState = "idle";
        renderArtifactContent();
        renderSaveStatusUi();
        setArtifactPanelOpen(true);
        markAllAgentsDone();
        const doneView = StudioState.deriveContinuationProgressView(null, completedNodes, chapters, true);
        setProgress(doneView.progress, doneView.stage, doneView.progressTitle);
        setRunState("已完成", "is-done");
        loadHistory();
      } else {
        state.continuationSaveState = "unconfirmed";
        clearActiveIndicators();
        failProgress(
          "续写流已结束，但未确认存档保存成功，请检查历史记录或重试。",
          "续写未确认保存",
        );
        setRunState("保存未确认", "is-error");
        renderSaveStatusUi();
        newStoryButton?.classList.remove("is-hidden");
        const detailReason =
          completion.reason === "unknown_baseline"
            ? "续写前未能确认原始章节数且未收到存档保存确认，无法核实是否保存成功，请检查历史记录或重试。"
            : "续写流已结束，但未收到存档保存确认且服务端章节数未增长，请检查历史记录或重试。";
        pushLog("保存未确认", detailReason);
        addSystemMessage("续写流已结束，但未确认存档保存成功，请检查历史记录或重试。");
      }
    }
  } catch (error) {
    if (myContinueRunId !== activeContinueRunId) return;
    if (error && error.name === "AbortError") return;
    state.continuationSaveState = "unconfirmed";
    clearActiveIndicators();
    pushLog("续写失败", `续写失败：${error.message}`);
    failProgress("续写失败，请检查网络或稍后重试", "续写失败");
    setRunState("出错", "is-error");
    renderSaveStatusUi();
  } finally {
    if (activeContinueAbortController === controller) {
      activeContinueAbortController = null;
    }
    if (myContinueRunId === activeContinueRunId) {
      const wasContinuing = state.isContinuing;
      state.isContinuing = false;
      if (wasContinuing) {
        renderArtifactContent();
      }
      renderSaveStatusUi();
      newStoryButton?.classList.remove("is-hidden");
    }
  }
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function escapeAttr(str) {
  return escapeHtml(String(str ?? ""))
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/* ---- Chapter Selection & Edit Toolbar ---- */
let activeSelection = null;
let currentEditResult = null;

function captureChapterSelection() {
  if (
    !StudioState.canEditChapters({
      storyId: state.storyId,
      isContinuing: state.isContinuing,
      isGenerating: state.isGenerating,
      chapters: state.chapters,
      storyVersionLoaded: state.storyVersionLoaded,
      continuationSaveState: state.continuationSaveState,
    })
  ) {
    return null;
  }
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {
    return null;
  }
  const range = selection.getRangeAt(0);
  const rawText = selection.toString();
  if (!rawText || !rawText.trim()) {
    return null;
  }

  const findChapterEl = (node) => {
    const el = node && node.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
    return el ? el.closest(".artifact-chapter-text") : null;
  };
  const startChapterEl = findChapterEl(range.startContainer);
  const endChapterEl = findChapterEl(range.endContainer);
  if (!startChapterEl || startChapterEl !== endChapterEl) {
    return null;
  }

  const chapterIndex = Number(startChapterEl.dataset.chapterIndex);
  if (!Number.isInteger(chapterIndex) || chapterIndex < 0 || chapterIndex >= state.chapters.length) {
    return null;
  }

  const preRange = range.cloneRange();
  preRange.selectNodeContents(startChapterEl);
  preRange.setEnd(range.startContainer, range.startOffset);
  const startOffset = preRange.toString().length;
  const endOffset = startOffset + rawText.length;

  const chapterText = String(state.chapters[chapterIndex] ?? "");
  if (chapterText.slice(startOffset, endOffset) !== rawText) {
    return null;
  }

  return {
    chapterIndex,
    startOffset,
    endOffset,
    text: rawText,
    rect: range.getBoundingClientRect(),
    isLocked: isChapterLockedAt(chapterIndex),
  };
}

function positionEditToolbar(toolbar, rect) {
  toolbar.classList.remove("is-hidden");
  const toolbarWidth = toolbar.offsetWidth || 320;
  const toolbarHeight = toolbar.offsetHeight || 48;
  const viewportWidth = window.innerWidth || document.documentElement.clientWidth || 1024;
  const desiredLeft = rect.left + rect.width / 2 - toolbarWidth / 2;
  const clampedLeft = Math.max(10, Math.min(desiredLeft, viewportWidth - toolbarWidth - 10));
  const desiredTop = rect.top + window.scrollY - toolbarHeight - 10;
  const clampedTop = Math.max(window.scrollY + 10, desiredTop);
  toolbar.style.left = `${clampedLeft}px`;
  toolbar.style.top = `${clampedTop}px`;
}

function initEditToolbar() {
  const toolbar = document.querySelector("#edit-toolbar");
  const editModalOverlay = document.querySelector("#edit-modal-overlay");
  const editModalClose = document.querySelector("#edit-modal-close");
  const editCancelBtn = document.querySelector("#edit-cancel-btn");
  const editApplyBtn = document.querySelector("#edit-apply-btn");

  if (!toolbar) return;

  const handleSelectionCheck = (target) => {
    const contentEl = document.querySelector("#artifact-content");
    if (!contentEl || !contentEl.contains(target)) {
      if (!toolbar.contains(target)) {
        toolbar.classList.add("is-hidden");
      }
      return;
    }

    const captured = captureChapterSelection();
    if (captured) {
      activeSelection = captured;
      const locked = Boolean(captured.isLocked);
      editToolbarLockedNote?.classList.toggle("is-hidden", !locked);
      toolbar.querySelectorAll(".edit-btn[data-action]").forEach((actionBtn) => {
        actionBtn.disabled = locked;
      });
      positionEditToolbar(toolbar, captured.rect);
    } else if (!toolbar.contains(target)) {
      toolbar.classList.add("is-hidden");
    }
  };

  document.addEventListener("mouseup", (e) => {
    handleSelectionCheck(e.target);
  });

  document.addEventListener("touchend", (e) => {
    const target = e.target;
    window.setTimeout(() => handleSelectionCheck(target), 20);
  });

  toolbar.querySelectorAll(".edit-btn[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (
        !StudioState.canEditChapters({
          storyId: state.storyId,
          isContinuing: state.isContinuing,
          isGenerating: state.isGenerating,
          chapters: state.chapters,
          storyVersionLoaded: state.storyVersionLoaded,
          continuationSaveState: state.continuationSaveState,
        })
      ) {
        toolbar.classList.add("is-hidden");
        return;
      }
      const action = btn.dataset.action;
      if (!activeSelection) return;

      if (isChapterLockedAt(activeSelection.chapterIndex)) {
        pushLog("章节已锁定", `第 ${activeSelection.chapterIndex + 1} 章已锁定，请先解锁后再编辑。`);
        editToolbarLockedNote?.classList.remove("is-hidden");
        btn.disabled = true;
        return;
      }

      const selectionSnapshot = { ...activeSelection };
      toolbar.classList.add("is-hidden");

      const requestSeq = ++activeEditRequestSeq;
      const editCtx = StudioState.createEditRequestContext({
        requestSeq,
        storyId: state.storyId,
        chapterIndex: selectionSnapshot.chapterIndex,
        originalChapterText: state.chapters[selectionSnapshot.chapterIndex],
      });

      if (action === "manual") {
        showEditResultModal(
          selectionSnapshot,
          {
            edited_text: selectionSnapshot.text,
            changes_summary: `第 ${selectionSnapshot.chapterIndex + 1} 章 · 直接编辑选中片段`,
          },
          "manual",
          editCtx,
        );
        return;
      }

      pushLog("编辑中", `正在对第 ${selectionSnapshot.chapterIndex + 1} 章选中内容进行${getActionName(action)}...`);

      try {
        const response = await fetch("/api/storyagents/edit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: selectionSnapshot.text,
            action,
            story_id: state.storyId,
            chapter_index: selectionSnapshot.chapterIndex,
          }),
        });

        const { raw, data } = await readJsonSafely(response);
        if (!response.ok) {
          throw new Error(formatApiErrorMessage(response.status, data, raw, `HTTP ${response.status}`));
        }
        if (!data || typeof data !== "object") {
          throw new Error("编辑接口返回了无效数据。");
        }

        const result = data;
        if (
          !StudioState.isEditRequestStillValid(editCtx, {
            activeRequestSeq: activeEditRequestSeq,
            currentStoryId: state.storyId,
            currentChapters: state.chapters,
            isContinuing: state.isContinuing,
            isGenerating: state.isGenerating,
          })
        ) {
          return;
        }
        showEditResultModal(selectionSnapshot, result, action, editCtx);
      } catch (error) {
        if (
          !StudioState.isEditRequestStillValid(editCtx, {
            activeRequestSeq: activeEditRequestSeq,
            currentStoryId: state.storyId,
            currentChapters: state.chapters,
            isContinuing: state.isContinuing,
            isGenerating: state.isGenerating,
          })
        ) {
          return;
        }
        pushLog("编辑失败", `编辑操作失败：${error.message}`);
        addSystemMessage(`编辑失败：${error.message}`);
      }
    });
  });

  const closeBtn = toolbar.querySelector(".edit-btn-close");
  if (closeBtn) {
    closeBtn.addEventListener("click", () => {
      toolbar.classList.add("is-hidden");
    });
  }

  const closeModal = () => {
    editModalOverlay?.classList.add("is-hidden");
    editModalError?.classList.add("is-hidden");
  };

  editModalClose?.addEventListener("click", closeModal);
  editCancelBtn?.addEventListener("click", closeModal);

  if (editApplyBtn) {
    editApplyBtn.addEventListener("click", async () => {
      editApplyBtn.disabled = true;
      try {
        const ok = await applyEditResult();
        if (ok) {
          closeModal();
        }
      } finally {
        editApplyBtn.disabled = false;
      }
    });
  }
}

function showEditResultModal(selection, result, action, editCtx = null) {
  const overlay = document.querySelector("#edit-modal-overlay");
  const actionLabel = document.querySelector("#edit-action-label");
  const changesSummary = document.querySelector("#edit-changes-summary");
  const resultText = document.querySelector("#edit-result-text");
  const originalText = document.querySelector("#edit-original-text");

  if (!overlay) return;

  currentEditResult = {
    selection,
    baseChapters: state.chapters.slice(),
    original: selection.text,
    result,
    action,
    editCtx:
      editCtx ||
      StudioState.createEditRequestContext({
        requestSeq: activeEditRequestSeq,
        storyId: state.storyId,
        chapterIndex: selection.chapterIndex,
        originalChapterText: state.chapters[selection.chapterIndex],
      }),
    hasAppliedToState: false,
  };

  actionLabel.textContent = getActionName(action);
  changesSummary.textContent =
    result.changes_summary || `第 ${selection.chapterIndex + 1} 章`;
  resultText.value = result.edited_text ?? selection.text;
  originalText.textContent = selection.text;
  if (editModalError) {
    editModalError.textContent = "";
    editModalError.classList.add("is-hidden");
  }

  overlay.classList.remove("is-hidden");
  resultText.focus();
}

async function applyEditResult() {
  if (!currentEditResult || !currentEditResult.selection) return false;

  if (
    !StudioState.canEditChapters({
      storyId: state.storyId,
      isContinuing: state.isContinuing,
      isGenerating: state.isGenerating,
      chapters: state.chapters,
      storyVersionLoaded: state.storyVersionLoaded,
      continuationSaveState: state.continuationSaveState,
    })
  ) {
    if (editModalError) {
      editModalError.textContent = state.isContinuing
        ? "续写进行中，暂不可编辑正文，请等待续写完成后再修改。"
        : state.isGenerating
          ? "创作完成并保存存档后即可选中文字编辑。"
          : state.storyId && (!state.storyVersionLoaded || state.continuationSaveState === "unconfirmed")
            ? "尚未同步到最新服务端存档，请从历史重新打开该作品后再编辑。"
            : "创作完成并保存存档后即可选中文字编辑。";
      editModalError.classList.remove("is-hidden");
    }
    return false;
  }

  const resultInput = document.querySelector("#edit-result-text");
  const editedText = resultInput ? resultInput.value : "";
  const { selection, baseChapters, editCtx, hasAppliedToState } = currentEditResult;

  if (isChapterLockedAt(selection.chapterIndex)) {
    if (editModalError) {
      editModalError.textContent = `第 ${selection.chapterIndex + 1} 章已锁定，请先解锁后再保存修改。`;
      editModalError.classList.remove("is-hidden");
    }
    return false;
  }

  if (typeof editedText !== "string") return false;

  if (!hasAppliedToState) {
    const valid = StudioState.isEditRequestStillValid(editCtx, {
      activeRequestSeq: activeEditRequestSeq,
      currentStoryId: state.storyId,
      currentChapters: state.chapters,
      isContinuing: state.isContinuing,
      isGenerating: state.isGenerating,
    });
    if (!valid) {
      if (editModalError) {
        editModalError.textContent = "当前作品或章节已变化，请关闭弹窗并重新选中文本后再修改";
        editModalError.classList.remove("is-hidden");
      }
      return false;
    }
  } else {
    const curStoryId = state.storyId != null ? String(state.storyId) : null;
    if (
      !editCtx ||
      activeEditRequestSeq !== editCtx.requestSeq ||
      editCtx.storyId !== curStoryId
    ) {
      if (editModalError) {
        editModalError.textContent = "当前作品或章节已变化，请关闭弹窗并重新选中文本后再修改";
        editModalError.classList.remove("is-hidden");
      }
      return false;
    }
  }

  let editOutcome;
  try {
    editOutcome = StudioState.applyChapterRangeEdit(
      baseChapters,
      selection.chapterIndex,
      selection.startOffset,
      selection.endOffset,
      editedText,
    );
  } catch (rangeErr) {
    if (editModalError) {
      editModalError.textContent =
        rangeErr instanceof RangeError
          ? `无法定位编辑区间：${rangeErr.message}`
          : rangeErr.message;
      editModalError.classList.remove("is-hidden");
    }
    return false;
  }

  state.chapters = editOutcome.chapters;
  state.selectedChapterIndex = editOutcome.editedChapterIndex;
  state.artifacts.chapter = state.chapters[state.selectedChapterIndex] || "";
  state.artifacts.manuscript = editOutcome.finalManuscript;
  currentEditResult.hasAppliedToState = true;
  renderArtifactContent();

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const isStale = () => reqEpoch !== activeWorkbenchEpoch || state.storyId !== reqStoryId;

  try {
    if (state.editSave?.isConflict) {
      state.editSave = StudioState.markEditSaveFailure(
        state.editSave,
        editOutcome.chapters,
        state.editSave.error || "存档版本存在冲突，正在核对最新存档。",
        {
          isConflict: true,
          conflictCode: state.editSave.conflictCode || "version_conflict",
        },
      );
      renderSaveStatusUi();
      const check = await checkConflictBeforeRetry();
      if (check.stale || isStale()) {
        return false;
      }
      if (!check.canProceed) {
        if (!check.reloaded && editModalError) {
          editModalError.textContent = check.message || "存档已存在版本冲突，请重新加载最新存档后再修改。";
          editModalError.classList.remove("is-hidden");
        }
        return false;
      }
    }
    await saveChaptersToServer(editOutcome.chapters);
    if (isStale()) {
      return false;
    }
    invalidateEditRequests();
    activeSelection = null;
    currentEditResult = null;
    if (editModalError) {
      editModalError.textContent = "";
      editModalError.classList.add("is-hidden");
    }
    loadHistory();
    pushLog("编辑完成", `第 ${selection.chapterIndex + 1} 章修改已保存，全文与摘要已同步。`);
    return true;
  } catch (error) {
    if (error?.isStaleSave || isStale()) {
      return false;
    }
    pushLog("保存失败", `修改已保留在页面中但保存失败：${error.message}`);
    if (editModalError) {
      editModalError.textContent = error?.isConflict
        ? error.message
        : `保存失败（修改已保留，可在此重试或关闭后点击「重试保存」）：${error.message}`;
      editModalError.classList.remove("is-hidden");
    }
    return false;
  }
}

async function retrySavePendingChapters() {
  if (state.isContinuing || state.isGenerating) {
    pushLog("暂不可保存", state.isContinuing ? "续写进行中，暂不可提交正文修改。" : "创作生成中，暂不可提交正文修改。");
    return;
  }
  const pending = state.editSave?.pendingChapters;
  if (!Array.isArray(pending) || pending.length === 0) return;

  const reqEpoch = activeWorkbenchEpoch;
  const reqStoryId = state.storyId;
  const isStale = () => reqEpoch !== activeWorkbenchEpoch || state.storyId !== reqStoryId;

  try {
    if (state.editSave?.isConflict) {
      const check = await checkConflictBeforeRetry();
      if (check.stale || isStale()) {
        return;
      }
      if (!check.canProceed) {
        return;
      }
    }
    await saveChaptersToServer(pending);
    if (isStale()) {
      return;
    }
    invalidateEditRequests();
    currentEditResult = null;
    activeSelection = null;
    loadHistory();
    pushLog("保存成功", "待保存的章节修改已成功写入服务端存档。");
  } catch (error) {
    if (error?.isStaleSave || isStale()) {
      return;
    }
    pushLog("重试保存失败", `保存仍然失败：${error.message}`);
  }
}

function getActionName(action) {
  const names = {
    manual: "直接修改",
    rewrite: "重写",
    expand: "扩写",
    compress: "缩写",
    polish: "润色",
  };
  return names[action] || action;
}

const refreshHistoryBtn = document.querySelector("#refresh-history");
if (refreshHistoryBtn) {
  refreshHistoryBtn.addEventListener("click", loadHistory);
}

try {
  bootstrap();
  initScrollAnimations();
  initInkTrail();
} catch (error) {
  console.error(error);
  document.body.dataset.bootstrap = "failed";
  const banner = document.createElement("div");
  banner.className = "boot-error";
  banner.textContent = `前端启动失败：${error.message}`;
  document.body.prepend(banner);
}

/* A restrained ink-wash trail for pointer users; touch devices stay untouched. */
function initInkTrail() {
  if (window.matchMedia("(pointer: coarse), (prefers-reduced-motion: reduce)").matches) return;

  const layer = document.createElement("div");
  layer.className = "ink-cursor-layer";
  layer.setAttribute("aria-hidden", "true");
  document.body.appendChild(layer);

  let lastX = 0;
  let lastY = 0;
  let lastStamp = 0;
  let sample = 0;

  document.addEventListener("pointermove", (event) => {
    if (event.pointerType && event.pointerType !== "mouse") return;
    const now = performance.now();
    if (now - lastStamp < 34) return;
    const distance = Math.hypot(event.clientX - lastX, event.clientY - lastY);
    if (distance < 7) return;
    lastX = event.clientX;
    lastY = event.clientY;
    lastStamp = now;

    const blot = document.createElement("i");
    blot.className = `ink-cursor-blot${sample++ % 5 === 0 ? " is-deep" : ""}`;
    blot.style.left = `${event.clientX}px`;
    blot.style.top = `${event.clientY}px`;
    blot.style.setProperty("--ink-scale", (0.7 + Math.random() * 0.75).toFixed(2));
    blot.style.setProperty("--ink-rotate", `${Math.round(Math.random() * 160 - 80)}deg`);
    layer.appendChild(blot);
    window.setTimeout(() => blot.remove(), 800);

    while (layer.childElementCount > 24) layer.firstElementChild.remove();
  }, { passive: true });
}

/* ---- Scroll Animations (Apple-style) ---- */
function initScrollAnimations() {
  // Enable animations only when JS is ready
  document.body.classList.add("anim-ready");

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target); // Only animate once
        }
      });
    },
    { threshold: 0.1, rootMargin: "0px 0px -40px 0px" }
  );

  function observeElements(container) {
    const selector = ".anim-fade-up, .anim-scale-in, .anim-blur-in, .anim-slide-left, .anim-slide-right";
    const elements = container
      ? container.querySelectorAll(selector)
      : document.querySelectorAll(selector);
    elements.forEach((el) => observer.observe(el));
  }

  // Observe all elements on load
  observeElements();

  // Trigger animations for elements already in viewport (like homepage)
  setTimeout(() => {
    const homeElements = document.querySelectorAll(
      "#view-home .anim-fade-up, #view-home .anim-scale-in, #view-home .anim-blur-in, #view-home .anim-slide-left, #view-home .anim-slide-right"
    );
    homeElements.forEach((el) => el.classList.add("is-visible"));
  }, 100);

  // Re-observe when switching views
  const originalSwitchView = switchView;
  switchView = function (viewName) {
    originalSwitchView(viewName);
    setTimeout(() => {
      // Reset animations for the new view
      const view = document.querySelector(`#view-${viewName}`);
      if (!view) return;

      view.querySelectorAll(
        ".anim-fade-up, .anim-scale-in, .anim-blur-in, .anim-slide-left, .anim-slide-right"
      ).forEach((el) => {
        el.classList.remove("is-visible");
      });

      // Trigger animations after a brief delay
      setTimeout(() => {
        view.querySelectorAll(
          ".anim-fade-up, .anim-scale-in, .anim-blur-in, .anim-slide-left, .anim-slide-right"
        ).forEach((el) => {
          el.classList.add("is-visible");
        });
      }, 50);
    }, 50);
  };
}
/* GSAP enhances the interface when it is available; core flows remain dependency-free. */
(() => {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const enabled = () => window.gsap && !reduced;

  const playHomeIntro = () => {
    if (!enabled()) return;
    const tl = window.gsap.timeline({ defaults: { ease: "power3.out" } });
    tl.fromTo(".topbar", { y: -20, autoAlpha: 0 }, { y: 0, autoAlpha: 1, duration: 0.55 })
      .fromTo("#view-home .home-copy > *", { y: 28, autoAlpha: 0 }, { y: 0, autoAlpha: 1, duration: 0.7, stagger: 0.09 }, "<0.1")
      .fromTo("#view-home .showcase-pane-main", { y: 32, rotation: 1.5, autoAlpha: 0 }, { y: 0, rotation: 0, autoAlpha: 1, duration: 0.85 }, "<0.12")
      .fromTo("#view-home .showcase-pane-float", { y: 22, autoAlpha: 0 }, { y: 0, autoAlpha: 1, duration: 0.55, stagger: 0.12 }, "<0.35")
      .to(".ambient-orb", { x: (i) => (i - 1) * 14, y: (i) => (i - 1) * -8, duration: 1.5, stagger: 0.08, ease: "sine.inOut" }, "<");
  };

  const enterView = (viewName) => {
    if (!enabled()) return;
    const view = document.querySelector(`#view-${viewName}`);
    if (!view) return;
    const targets = [...view.querySelectorAll(".glass-panel, .view-header, .history-card")].filter(
      (el) => !el.classList.contains("is-hidden") && !el.classList.contains("is-collapsed") && !el.closest(".is-hidden"),
    );
    if (!targets.length) return;
    window.gsap.killTweensOf(targets);
    window.gsap.fromTo(
      targets,
      { y: 18, opacity: 0 },
      { y: 0, opacity: 1, duration: 0.42, stagger: 0.05, ease: "power2.out", clearProps: "transform,opacity,visibility" },
    );
  };

  const init = () => {
    if (!enabled()) return;
    playHomeIntro();
    document.querySelectorAll(".primary-button").forEach((button) => {
      button.addEventListener("pointermove", (event) => {
        const rect = button.getBoundingClientRect();
        window.gsap.to(button, { x: (event.clientX - rect.left - rect.width / 2) * 0.08, y: (event.clientY - rect.top - rect.height / 2) * 0.08, duration: 0.24, ease: "power2.out", overwrite: "auto" });
      });
      button.addEventListener("pointerleave", () => window.gsap.to(button, { x: 0, y: 0, duration: 0.42, ease: "elastic.out(1, 0.45)", overwrite: "auto" }));
    });
  };

  const originalSwitchView = switchView;
  switchView = function motionAwareSwitchView(viewName) {
    originalSwitchView(viewName);
    enterView(viewName);
  };
  window.MoShenMotion = { enterView };
  init();
})();
