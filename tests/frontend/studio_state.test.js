"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const {
  VALID_TASK_STATUSES,
  isValidTaskStatus,
  isValidSavedStoryChapters,
  normalizeChapterText,
  renderManuscriptFromChapters,
  applyChapterRangeEdit,
  buildPreviewSignature,
  createPreviewState,
  beginPreviewRequest,
  invalidatePreview,
  resolvePreviewResponse,
  rejectPreviewResponse,
  canConfirmPreview,
  confirmPreview,
  getEffectiveStyleReference,
  deriveTaskProgressView,
  deriveContinuationProgressView,
  evaluateContinuationCompletion,
  classifyTaskPollError,
  dedupeTaskEvents,
  createEditSaveState,
  markEditSaving,
  markEditSaveSuccess,
  markEditSaveFailure,
  hasUnsavedChanges,
  canEditChapters,
  hasStoryVersionDiverged,
  deriveSaveStatusBadge,
  createEditRequestContext,
  isEditRequestStillValid,
} = require("../../storyagents/h5/studio_state.js");

test("1. duplicate sentence in Ch 1 and Ch 3: exact offset edit mutates only Ch 1 and keeps manuscript canonical", () => {
  const repeated = "桌上放着一把红钥匙。";
  const originalChapters = [
    `雨夜降临。${repeated}他推门而入。`,
    "第二章里没有这把钥匙，只有停摆的钟表。",
    `黎明之前。${repeated}她决定离开。`,
  ];

  const startOffset = originalChapters[0].indexOf("红钥匙");
  const endOffset = startOffset + "红钥匙".length;

  const result = applyChapterRangeEdit(originalChapters, 0, startOffset, endOffset, "蓝钥匙");

  // Input array must not be mutated
  assert.equal(originalChapters[0], `雨夜降临。${repeated}他推门而入。`);

  // Only Ch 1 changed; Ch 2 and Ch 3 untouched
  assert.equal(result.editedChapterIndex, 0);
  assert.equal(result.chapters[0], "雨夜降临。桌上放着一把蓝钥匙。他推门而入。");
  assert.equal(result.chapters[1], originalChapters[1]);
  assert.equal(result.chapters[2], originalChapters[2]);
  assert.ok(result.chapters[2].includes("红钥匙"));

  // finalManuscript matches renderManuscriptFromChapters(result.chapters)
  assert.equal(result.finalManuscript, renderManuscriptFromChapters(result.chapters));
  assert.ok(result.finalManuscript.includes("# Chapter 1\n\n雨夜降临。桌上放着一把蓝钥匙。他推门而入。"));
  assert.ok(result.finalManuscript.includes("# Chapter 3\n\n黎明之前。桌上放着一把红钥匙。她决定离开。"));
});

test("1b. normalizeChapterText & renderManuscriptFromChapters mirror backend formatting.py", () => {
  assert.equal(normalizeChapterText("# Chapter 1\n\n正文第一段\r\n第二段"), "正文第一段\n第二段");
  assert.equal(normalizeChapterText("## 第 2 章：风暴\n\n风起云涌。"), "风起云涌。");
  assert.equal(normalizeChapterText("   "), "");

  const rendered = renderManuscriptFromChapters([
    "# Chapter 1\n\n第一章内容",
    "   ",
    "第三章\n\n第三章内容",
  ]);
  assert.equal(rendered, "# Chapter 1\n\n第一章内容\n\n# Chapter 3\n\n第三章内容");

  assert.throws(() => applyChapterRangeEdit(["abc"], 2, 0, 1, "x"), RangeError);
  assert.throws(() => applyChapterRangeEdit(["abc"], 0, 2, 5, "x"), RangeError);
});

test("2. unsaved edit preservation & retry state transition on save failure -> retry -> success", () => {
  const editedChapters = ["蓝钥匙打开了门。", "第二章保持不变。"];

  let editSave = createEditSaveState();
  assert.equal(editSave.saveStatus, "saved");
  assert.equal(editSave.unsavedChanges, false);
  assert.equal(editSave.pendingChapters, null);

  // Attempt 1: saving -> fails
  editSave = markEditSaving(editSave, editedChapters);
  assert.equal(editSave.saveStatus, "saving");
  assert.equal(editSave.unsavedChanges, true);
  assert.deepEqual(editSave.pendingChapters, editedChapters);

  editSave = markEditSaveFailure(editSave, editedChapters, "HTTP 503");
  assert.equal(editSave.saveStatus, "unsaved");
  assert.equal(editSave.unsavedChanges, true);
  assert.equal(editSave.saveError, "HTTP 503");
  assert.deepEqual(editSave.pendingChapters, editedChapters);

  // Retry: saving -> succeeds
  editSave = markEditSaving(editSave, editSave.pendingChapters);
  assert.equal(editSave.saveStatus, "saving");
  assert.equal(editSave.saveError, "");
  assert.deepEqual(editSave.pendingChapters, editedChapters);

  editSave = markEditSaveSuccess();
  assert.equal(editSave.saveStatus, "saved");
  assert.equal(editSave.unsavedChanges, false);
  assert.equal(editSave.pendingChapters, null);
  assert.equal(editSave.saveError, "");
});

test("3. stale trial preview: A starts, form changes to B or mode switches, A returns/errors -> ignored; B confirms", () => {
  const formA = {
    mode: "quick",
    prompt: "雾夜港口失踪案",
    genre: "悬疑 / 推理",
    tone: "冷峻",
    audience: "成年向",
    authorStyle: "yu_hua",
    chapters: "3",
    chapterLength: "1500",
  };
  const formB = {
    ...formA,
    prompt: "海底记忆档案馆",
  };
  const sigA = buildPreviewSignature(formA);
  const sigB = buildPreviewSignature(formB);
  assert.notEqual(sigA, sigB);

  let preview = createPreviewState();
  const reqA = beginPreviewRequest(preview, sigA);
  preview = reqA.state;
  assert.equal(canConfirmPreview(preview, sigA), false);

  // User edits prompt from A to B while A is still in flight
  preview = invalidatePreview(preview);
  assert.equal(preview.status, "invalidated");
  assert.equal(canConfirmPreview(preview, sigB), false);

  // Stale response A arrives -> must be completely ignored
  const staleOk = resolvePreviewResponse(preview, reqA.requestId, sigA, sigB, "试写样例 A");
  assert.equal(staleOk.applied, false);
  assert.equal(staleOk.state, preview);
  assert.equal(canConfirmPreview(staleOk.state, sigB), false);
  assert.equal(getEffectiveStyleReference(staleOk.state, sigB), "");

  // Stale error A arrives -> must also be completely ignored
  const staleErr = rejectPreviewResponse(preview, reqA.requestId, sigA, sigB, "network timeout");
  assert.equal(staleErr.applied, false);
  assert.equal(staleErr.state, preview);
  assert.equal(preview.status, "invalidated");

  // Now user triggers trial preview for B
  const reqB = beginPreviewRequest(preview, sigB);
  preview = reqB.state;
  assert.equal(canConfirmPreview(preview, sigB), false);

  const okB = resolvePreviewResponse(preview, reqB.requestId, sigB, sigB, "试写样例 B：海底灯光微弱。");
  assert.equal(okB.applied, true);
  preview = okB.state;
  assert.equal(canConfirmPreview(preview, sigB), true);

  // Confirm B
  const confirmed = confirmPreview(preview, sigB);
  assert.equal(confirmed.confirmed, true);
  preview = confirmed.state;
  assert.equal(getEffectiveStyleReference(preview, sigB), "试写样例 B：海底灯光微弱。");

  // Switching studio mode invalidates confirmation immediately
  const sigStandard = buildPreviewSignature({ ...formB, mode: "standard" });
  assert.notEqual(sigB, sigStandard);
  assert.equal(getEffectiveStyleReference(preview, sigStandard), "");
  preview = invalidatePreview(preview);
  assert.equal(canConfirmPreview(preview, sigStandard), false);
  assert.equal(getEffectiveStyleReference(preview, sigStandard), "");
});

test("4. single-chapter progress from snapshot: Planner 15% (not 95%), Outline 25%, Writer ~61%, Saving 95%, Completed 100%", () => {
  // Canonical snapshot fields from backend
  const plannerView = deriveTaskProgressView({
    status: "running",
    phase: "planning",
    stage: "策划中",
    progress: 15,
    completed_chapters: 0,
    current_chapter: 0,
    target_chapters: 1,
    state: { completed_nodes: ["Planner"], chapters: [] },
  });
  assert.equal(plannerView.progress, 15);
  assert.equal(plannerView.stage, "策划中");
  assert.equal(plannerView.phase, "planning");
  assert.equal(plannerView.isCompleted, false);

  // Even without top-level progress/phase (legacy/partial snapshot), Planner NEVER jumps to 95%
  const plannerFallback = deriveTaskProgressView({
    status: "running",
    state: {
      completed_nodes: ["Planner"],
      chapters: [],
      current_chapter_index: 1,
      target_chapters: 1,
    },
  });
  assert.equal(plannerFallback.progress, 15);
  assert.equal(plannerFallback.stage, "策划中");

  // Awaiting outline
  const outlineView = deriveTaskProgressView({
    status: "awaiting_outline",
    awaiting_outline: true,
    phase: "awaiting_outline",
    stage: "待确认大纲",
    progress: 25,
    completed_chapters: 0,
    current_chapter: 0,
    target_chapters: 1,
    state: { completed_nodes: ["Planner", "Outline Agent"], plot_outline: "第一章大纲" },
  });
  assert.equal(outlineView.progress, 25);
  assert.equal(outlineView.stage, "待确认大纲");
  assert.equal(outlineView.isAwaitingOutline, true);

  // Writer done (fallback check + canonical check)
  const writerFallback = deriveTaskProgressView({
    status: "running",
    target_chapters: 1,
    completed_chapters: 0,
    current_chapter: 1,
    state: {
      completed_nodes: ["Planner", "Outline Agent", "Chapter Writer"],
      current_chapter_draft: "第一章正文草稿",
      chapters: [],
      target_chapters: 1,
    },
  });
  assert.equal(writerFallback.progress, 61);
  assert.equal(writerFallback.stage, "正在写第 1/1 章");
  assert.equal(writerFallback.phase, "writing");

  // Saving (not yet 100%)
  const savingView = deriveTaskProgressView({
    status: "running",
    phase: "saving",
    stage: "已完成 1/1 章 · 正在保存存档",
    progress: 95,
    completed_chapters: 1,
    current_chapter: 1,
    target_chapters: 1,
    state: { chapters: ["第一章定稿"], showrunner_status: "Complete" },
  });
  assert.equal(savingView.progress, 95);
  assert.equal(savingView.phase, "saving");
  assert.equal(savingView.isCompleted, false);

  // Completed (saved) -> 100%
  const completedView = deriveTaskProgressView({
    status: "completed",
    phase: "completed",
    stage: "已完成 1/1 章",
    progress: 100,
    completed_chapters: 1,
    current_chapter: 1,
    target_chapters: 1,
    story_id: "story-123",
    state: { chapters: ["第一章定稿"] },
  });
  assert.equal(completedView.progress, 100);
  assert.equal(completedView.stage, "已完成 1/1 章");
  assert.equal(completedView.isCompleted, true);

  // Continuation progress also never jumps to 95% on Planner
  const contPlanner = deriveContinuationProgressView(
    { node: "Planner", current_chapter_index: 1, target_chapters: 1 },
    ["Planner"],
    1,
    false,
  );
  assert.equal(contPlanner.progress, 15);
  const contWriter = deriveContinuationProgressView(
    { node: "Chapter Writer", current_chapter_index: 1, target_chapters: 1 },
    ["Planner", "Outline Agent", "Chapter Writer"],
    1,
    false,
  );
  assert.equal(contWriter.progress, 61);
  const contSaving = deriveContinuationProgressView(
    { node: "Showrunner", showrunner_status: "Complete", chapters: ["新章"] },
    ["Planner", "Outline Agent", "Chapter Writer", "Showrunner"],
    1,
    false,
  );
  assert.equal(contSaving.progress, 95);
  const contSaved = deriveContinuationProgressView(null, ["Showrunner"], 1, true);
  assert.equal(contSaved.progress, 100);
});

test("5. pause states distinguish pause requested while running vs actually paused", () => {
  const pausingView = deriveTaskProgressView({
    status: "running",
    phase: "writing",
    stage: "正在写第 1/3 章",
    progress: 48,
    pause_requested: true,
    completed_chapters: 0,
    current_chapter: 1,
    target_chapters: 3,
  });
  assert.equal(pausingView.isPausing, true);
  assert.equal(pausingView.isPaused, false);
  assert.equal(pausingView.stage, "等待当前步骤结束");
  assert.equal(pausingView.runStateText, "等待当前步骤结束");

  const pausedView = deriveTaskProgressView({
    status: "paused",
    phase: "paused",
    stage: "已暂停",
    progress: 55,
    pause_requested: true,
    completed_chapters: 1,
    current_chapter: 1,
    target_chapters: 3,
  });
  assert.equal(pausedView.isPausing, false);
  assert.equal(pausedView.isPaused, true);
  assert.equal(pausedView.stage, "已暂停");
  assert.equal(pausedView.runStateText, "已暂停");
});

test("6. event deduplication on refresh/replay never duplicates already-seen events", () => {
  const e0 = { event: "node_complete", data: { node: "Planner" } };
  const e1 = { event: "node_complete", data: { node: "Outline Agent" } };
  const e2 = { event: "node_complete", data: { node: "Chapter Writer" } };

  // First poll from cursor 0
  const first = dedupeTaskEvents([e0, e1], 0, 0);
  assert.deepEqual(first.events, [e0, e1]);
  assert.equal(first.seenCursor, 2);

  // Replay poll from cursor 0 containing e0, e1, e2 -> only e2 is returned
  const replay = dedupeTaskEvents([e0, e1, e2], 0, first.seenCursor);
  assert.deepEqual(replay.events, [e2]);
  assert.equal(replay.seenCursor, 3);

  // Exact duplicate replay from cursor 0 -> empty list
  const duplicate = dedupeTaskEvents([e0, e1, e2], 0, replay.seenCursor);
  assert.deepEqual(duplicate.events, []);
  assert.equal(duplicate.seenCursor, 3);

  // Incremental poll from cursor 3 with no new events -> empty list
  const empty = dedupeTaskEvents([], 3, replay.seenCursor);
  assert.deepEqual(empty.events, []);
  assert.equal(empty.seenCursor, 3);
});

test("7. single-line chapter heading prefix is preserved and multi-chapter continuation Showrunner does not over-count", () => {
  // Mirrors backend formatting.py: single-line chapters starting with chapter heading stay intact
  assert.equal(normalizeChapterText("第一章：旧书店失火。"), "第一章：旧书店失火。");
  assert.equal(
    renderManuscriptFromChapters(["第一章：旧书店失火。", "第二章：顾宁拍到可疑背影。"]),
    "# Chapter 1\n\n第一章：旧书店失火。\n\n# Chapter 2\n\n第二章：顾宁拍到可疑背影。",
  );

  // Multi-chapter continuation: after Showrunner approves Ch 1 of 2, current_chapter_index is already 2
  const contMid = deriveContinuationProgressView(
    {
      node: "Showrunner",
      showrunner_status: "Continue",
      current_chapter_index: 2,
      target_chapters: 2,
      chapters: ["旧一", "旧二", "旧三", "新一"],
    },
    ["Planner", "Outline Agent", "Chapter Writer", "Showrunner"],
    2,
    false,
  );
  assert.equal(contMid.progress, 59);
  assert.equal(contMid.stage, "已完成 1/2 章 · 正在写第 2/2 章");
});

test("8. [P2-6] applyChapterRangeEdit rejects emptying an entire chapter (empty or whitespace only)", () => {
  assert.throws(
    () => applyChapterRangeEdit(["abc", "def"], 0, 0, 3, ""),
    /章节正文不能为空/,
  );
  assert.throws(
    () => applyChapterRangeEdit(["abc", "def"], 0, 0, 3, "   \n\t  "),
    /章节正文不能为空/,
  );

  // Partial deletion that leaves non-empty body is still allowed
  const ok = applyChapterRangeEdit(["abc", "def"], 0, 0, 2, "");
  assert.deepEqual(ok.chapters, ["c", "def"]);
});

test("9. [P1-1] hasUnsavedChanges guards unsaved or saving edits cleanly", () => {
  let editSave = createEditSaveState();
  assert.equal(hasUnsavedChanges(editSave), false);
  assert.equal(hasUnsavedChanges(null), false);

  editSave = markEditSaving(editSave, ["新内容"]);
  assert.equal(hasUnsavedChanges(editSave), true);

  editSave = markEditSaveFailure(editSave, ["新内容"], "HTTP 503");
  assert.equal(hasUnsavedChanges(editSave), true);

  editSave = markEditSaveSuccess();
  assert.equal(hasUnsavedChanges(editSave), false);
});

test("10. [P1-2] evaluateContinuationCompletion requires story_saved or verified chapter growth", () => {
  // Case 1: story_saved received -> confirmed
  const savedRes = evaluateContinuationCompletion({
    storySaved: true,
    storyCompleteSeen: true,
    verifiedChapterCount: 0,
    expectedMinChapters: 4,
  });
  assert.equal(savedRes.confirmed, true);
  assert.equal(savedRes.reason, "story_saved");

  // Case 2: missing story_saved with story_complete & grown archive -> confirmed via verified_chapters
  const verifiedRes = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: true,
    verifiedChapterCount: 5,
    expectedMinChapters: 5,
  });
  assert.equal(verifiedRes.confirmed, true);
  assert.equal(verifiedRes.reason, "verified_chapters");

  // Case 3: missing story_saved with un-grown archive -> unconfirmed failure
  const unGrownRes = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: true,
    verifiedChapterCount: 3,
    expectedMinChapters: 5,
  });
  assert.equal(unGrownRes.confirmed, false);
  assert.equal(unGrownRes.reason, "archive_not_updated");

  // Case 4: empty/truncated SSE stream (no story_complete, no story_saved) -> unconfirmed failure
  const emptyStreamRes = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: false,
    verifiedChapterCount: 0,
    expectedMinChapters: 5,
  });
  assert.equal(emptyStreamRes.confirmed, false);
  assert.equal(emptyStreamRes.reason, "stream_incomplete");
});

test("11. [P1-4] classifyTaskPollError distinguishes expired (404), transient (5xx/network), and fatal (4xx)", () => {
  assert.equal(classifyTaskPollError({ httpStatus: 404, isNetworkError: false }), "expired");
  assert.equal(classifyTaskPollError({ httpStatus: 500, isNetworkError: false }), "transient");
  assert.equal(classifyTaskPollError({ httpStatus: 503, isNetworkError: false }), "transient");
  assert.equal(classifyTaskPollError({ httpStatus: null, isNetworkError: true }), "transient");
  assert.equal(classifyTaskPollError({ httpStatus: 400, isNetworkError: false }), "fatal");
  assert.equal(classifyTaskPollError({ httpStatus: 403, isNetworkError: false }), "fatal");
});

test("12. [P2-9] async edit request context is invalidated by story switch, chapter mutation, seq bump, or continuation", () => {
  const ctx = createEditRequestContext({
    requestSeq: 7,
    storyId: "story-A",
    chapterIndex: 0,
    originalChapterText: "第一章原文。",
  });

  // Matching state -> valid
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 7,
      currentStoryId: "story-A",
      currentChapters: ["第一章原文。", "第二章原文。"],
      isContinuing: false,
    }),
    true,
  );

  // Switching story A -> B invalidates
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 7,
      currentStoryId: "story-B",
      currentChapters: ["第一章原文。"],
      isContinuing: false,
    }),
    false,
  );

  // Mutating chapter text invalidates
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 7,
      currentStoryId: "story-A",
      currentChapters: ["第一章已被修改。", "第二章原文。"],
      isContinuing: false,
    }),
    false,
  );

  // Bumping activeRequestSeq invalidates
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 8,
      currentStoryId: "story-A",
      currentChapters: ["第一章原文。"],
      isContinuing: false,
    }),
    false,
  );

  // Ongoing continuation invalidates
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 7,
      currentStoryId: "story-A",
      currentChapters: ["第一章原文。"],
      isContinuing: true,
    }),
    false,
  );
});

test("13. [P2-8 & P2-10] progressTitle stays synced across all task and continuation states", () => {
  const planning = deriveTaskProgressView({ status: "running", phase: "planning", progress: 15 });
  assert.equal(planning.progressTitle, "生成中");

  const awaiting = deriveTaskProgressView({ status: "awaiting_outline", awaiting_outline: true, progress: 25 });
  assert.equal(awaiting.progressTitle, "待确认大纲");
  assert.equal(awaiting.stage, "待确认大纲");

  const awaitingWithPause = deriveTaskProgressView({
    status: "awaiting_outline",
    awaiting_outline: true,
    pause_requested: true,
    progress: 25,
  });
  assert.equal(awaitingWithPause.progressTitle, "待确认大纲");
  assert.equal(awaitingWithPause.stage, "待确认大纲（确认后将保持暂停）");

  const pausing = deriveTaskProgressView({
    status: "running",
    phase: "writing",
    pause_requested: true,
    progress: 48,
  });
  assert.equal(pausing.progressTitle, "等待暂停");

  const paused = deriveTaskProgressView({
    status: "paused",
    phase: "paused",
    progress: 55,
  });
  assert.equal(paused.progressTitle, "已暂停");

  const completed = deriveTaskProgressView({
    status: "completed",
    phase: "completed",
    progress: 100,
    target_chapters: 2,
  });
  assert.equal(completed.progressTitle, "创作完成");

  const failed = deriveTaskProgressView({
    status: "failed",
    phase: "failed",
    progress: 20,
  });
  assert.equal(failed.progressTitle, "创作失败");

  const contPlanning = deriveContinuationProgressView(null, [], 2, false);
  assert.equal(contPlanning.progressTitle, "正在续写");

  const contWriting = deriveContinuationProgressView(
    { node: "Chapter Writer", current_chapter_index: 1 },
    ["Planner", "Outline Agent", "Chapter Writer"],
    2,
    false,
  );
  assert.equal(contWriting.progressTitle, "正在续写");

  const contSaved = deriveContinuationProgressView(null, ["Showrunner"], 2, true);
  assert.equal(contSaved.progressTitle, "续写完成");

  const contFailed = deriveContinuationProgressView({ status: "failed", error: "boom" }, [], 2, false);
  assert.equal(contFailed.progressTitle, "续写失败");
});

test("14. [R2-2] evaluateContinuationCompletion rejects unknown baseline when story_saved was not received", () => {
  // Unknown baseline (null) + story_complete + verifiedChapterCount: 3 -> MUST NOT guess success
  const unknownBaseline = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: true,
    verifiedChapterCount: 3,
    expectedMinChapters: null,
  });
  assert.equal(unknownBaseline.confirmed, false);
  assert.equal(unknownBaseline.reason, "unknown_baseline");

  // Unknown baseline without story_complete -> still unknown_baseline
  const unknownNoComplete = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: false,
    verifiedChapterCount: 0,
    expectedMinChapters: null,
  });
  assert.equal(unknownNoComplete.confirmed, false);
  assert.equal(unknownNoComplete.reason, "unknown_baseline");

  // Invalid / non-integer verifiedChapterCount -> cannot confirm
  const nonIntVerified = evaluateContinuationCompletion({
    storySaved: false,
    storyCompleteSeen: true,
    verifiedChapterCount: null,
    expectedMinChapters: 4,
  });
  assert.equal(nonIntVerified.confirmed, false);
  assert.equal(nonIntVerified.reason, "archive_not_updated");

  // Explicit story_saved still confirms even if pre-flight baseline GET failed
  const explicitSaved = evaluateContinuationCompletion({
    storySaved: true,
    storyCompleteSeen: true,
    verifiedChapterCount: null,
    expectedMinChapters: null,
  });
  assert.equal(explicitSaved.confirmed, true);
  assert.equal(explicitSaved.reason, "story_saved");
});

test("15. [R2-4] canEditChapters blocks editing when unsaved, generating, continuing, or empty", () => {
  const chapters = ["第一章正文。"];

  // Initial generation in progress (storyId is null)
  assert.equal(
    canEditChapters({ storyId: null, isContinuing: false, isGenerating: false, chapters }),
    false,
  );
  // Active generation running even if storyId appeared before hydration completed
  assert.equal(
    canEditChapters({ storyId: "s1", isContinuing: false, isGenerating: true, chapters }),
    false,
  );
  // Active continuation running
  assert.equal(
    canEditChapters({ storyId: "s1", isContinuing: true, isGenerating: false, chapters }),
    false,
  );
  // No chapters yet
  assert.equal(
    canEditChapters({ storyId: "s1", isContinuing: false, isGenerating: false, chapters: [] }),
    false,
  );
  // Unloaded version baseline -> blocked even if storyId & chapters exist
  assert.equal(
    canEditChapters({ storyId: "s1", isContinuing: false, isGenerating: false, chapters }),
    false,
  );
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: false,
      continuationSaveState: "idle",
    }),
    false,
  );
  // Unconfirmed continuation -> blocked even if storyVersionLoaded were true
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: true,
      continuationSaveState: "unconfirmed",
    }),
    false,
  );
  // Saved story + verified version baseline + idle + chapters present -> editable
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: true,
      continuationSaveState: "idle",
    }),
    true,
  );

  // Also verify isEditRequestStillValid blocks when isGenerating is true
  const ctx = createEditRequestContext({
    requestSeq: 3,
    storyId: "s1",
    chapterIndex: 0,
    originalChapterText: "第一章正文。",
  });
  assert.equal(
    isEditRequestStillValid(ctx, {
      activeRequestSeq: 3,
      currentStoryId: "s1",
      currentChapters: chapters,
      isContinuing: false,
      isGenerating: true,
    }),
    false,
  );
});

test("16. [R2-1] markEditSaveFailure preserves isConflict flag and hasStoryVersionDiverged guards retries", () => {
  const pending = ["第一章修改稿", "第二章原文"];
  let editSave = createEditSaveState();
  assert.equal(editSave.isConflict, false);

  // Ordinary network failure -> isConflict stays false
  editSave = markEditSaveFailure(editSave, pending, "HTTP 503");
  assert.equal(editSave.isConflict, false);
  assert.equal(editSave.saveStatus, "unsaved");

  // 409 conflict failure -> isConflict becomes true
  editSave = markEditSaveFailure(editSave, pending, "版本冲突", {
    isConflict: true,
    conflictCode: "version_conflict",
  });
  assert.equal(editSave.isConflict, true);
  assert.equal(editSave.conflictCode, "version_conflict");

  // Subsequent markEditSaving + transient error preserves isConflict so retry never silently downgrades
  editSave = markEditSaving(editSave, pending);
  assert.equal(editSave.isConflict, true);
  editSave = markEditSaveFailure(editSave, pending, "网络超时");
  assert.equal(editSave.isConflict, true);
  assert.equal(editSave.conflictCode, "version_conflict");

  // Success clears conflict flag cleanly
  editSave = markEditSaveSuccess();
  assert.equal(editSave.isConflict, false);
  assert.equal(editSave.conflictCode, "");

  // Divergence detection: chapter count grew (e.g. continued on another tab)
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "2026-01-01T10:00:00Z",
      baseChapterCount: 2,
      latestUpdatedAt: "2026-01-01T10:05:00Z",
      latestChapterCount: 3,
    }),
    true,
  );

  // Divergence detection: _updated_at changed with same chapter count (edited on another tab)
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "2026-01-01T10:00:00Z",
      baseChapterCount: 2,
      latestUpdatedAt: "2026-01-01T10:02:00Z",
      latestChapterCount: 2,
    }),
    true,
  );

  // Divergence detection: same version after transient story_locked cleared -> safe to retry
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "2026-01-01T10:00:00Z",
      baseChapterCount: 2,
      latestUpdatedAt: "2026-01-01T10:00:00Z",
      latestChapterCount: 2,
    }),
    false,
  );

  // Unknown server chapters -> conservatively treated as diverged
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "2026-01-01T10:00:00Z",
      baseChapterCount: 2,
      latestUpdatedAt: "2026-01-01T10:00:00Z",
      latestChapterCount: null,
    }),
    true,
  );
});

test("17. [R2-6] deriveSaveStatusBadge reflects continuation saving/unconfirmed, conflict, and saved states", () => {
  const chapters = ["第一章", "第二章"];

  // Continuation actively running -> "续写保存中…", retry hidden, never "已保存"
  const contRunning = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: createEditSaveState(),
    isContinuing: true,
    continuationSaveState: "saving",
  });
  assert.equal(contRunning.visible, true);
  assert.equal(contRunning.stateClass, "is-saving");
  assert.equal(contRunning.text, "续写保存中…");
  assert.equal(contRunning.showRetry, false);

  // Continuation ended without confirmation -> "续写未确认保存", retry hidden, never "已保存"
  const contUnconfirmed = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: createEditSaveState(),
    isContinuing: false,
    continuationSaveState: "unconfirmed",
  });
  assert.equal(contUnconfirmed.visible, true);
  assert.equal(contUnconfirmed.stateClass, "is-unsaved");
  assert.equal(contUnconfirmed.text, "续写未确认保存");
  assert.equal(contUnconfirmed.showRetry, false);

  // Edit saving -> "保存中…"
  const editSaving = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaving(createEditSaveState(), chapters),
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(editSaving.visible, true);
  assert.equal(editSaving.stateClass, "is-saving");
  assert.equal(editSaving.text, "保存中…");
  assert.equal(editSaving.showRetry, false);

  // Edit failed (non-conflict) -> "未保存" + retry visible
  const editUnsaved = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaveFailure(createEditSaveState(), chapters, "HTTP 503"),
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(editUnsaved.visible, true);
  assert.equal(editUnsaved.stateClass, "is-unsaved");
  assert.equal(editUnsaved.text, "未保存");
  assert.equal(editUnsaved.showRetry, true);

  // Edit failed with 409 conflict -> "版本冲突 · 未保存" + retry visible
  const editConflict = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaveFailure(createEditSaveState(), chapters, "版本冲突", {
      isConflict: true,
      conflictCode: "version_conflict",
    }),
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(editConflict.visible, true);
  assert.equal(editConflict.stateClass, "is-unsaved");
  assert.equal(editConflict.text, "版本冲突 · 未保存");
  assert.equal(editConflict.showRetry, true);

  // Also supports editSave.status shorthand
  const shorthandConflict = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: { status: "unsaved", isConflict: true },
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(shorthandConflict.text, "版本冲突 · 未保存");
  assert.equal(shorthandConflict.showRetry, true);

  // Idle + saved + storyId + chapters -> "已保存"
  const saved = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: createEditSaveState(),
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(saved.visible, true);
  assert.equal(saved.stateClass, "is-saved");
  assert.equal(saved.text, "已保存");
  assert.equal(saved.showRetry, false);

  // No storyId -> hidden
  const hidden = deriveSaveStatusBadge({
    storyId: null,
    chapters,
    editSave: createEditSaveState(),
    isContinuing: false,
    continuationSaveState: "idle",
  });
  assert.equal(hidden.visible, false);
});

test("18. [R3-1 & R3-2] canEditChapters enforces verified baseline & hasStoryVersionDiverged handles legacy empty _updated_at", () => {
  const chapters = ["第一章正文。", "第二章正文。"];

  // Verified versionLoaded === true + idle -> editable
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: true,
      continuationSaveState: "idle",
    }),
    true,
  );

  // Missing or false storyVersionLoaded -> blocked
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: false,
      continuationSaveState: "idle",
    }),
    false,
  );

  // continuationSaveState === "unconfirmed" -> blocked
  assert.equal(
    canEditChapters({
      storyId: "s1",
      isContinuing: false,
      isGenerating: false,
      chapters,
      storyVersionLoaded: true,
      continuationSaveState: "unconfirmed",
    }),
    false,
  );

  // Legacy archive ("") vs updated archive ("2026-...") -> diverged
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "",
      baseChapterCount: 2,
      latestUpdatedAt: "2026-04-01T12:00:00Z",
      latestChapterCount: 2,
    }),
    true,
  );

  // Legacy archive ("") vs still-legacy archive ("") with same chapter count -> not diverged
  assert.equal(
    hasStoryVersionDiverged({
      baseUpdatedAt: "",
      baseChapterCount: 2,
      latestUpdatedAt: "",
      latestChapterCount: 2,
    }),
    false,
  );
});

test("19. [R3-5] isValidSavedStoryChapters strictly validates element types, non-empty content, and exact count", () => {
  assert.equal(isValidSavedStoryChapters(["第一章正文。", "第二章正文。"], 2), true);
  assert.equal(isValidSavedStoryChapters([null], 1), false);
  assert.equal(isValidSavedStoryChapters(["   "], 1), false);
  assert.equal(isValidSavedStoryChapters(["第一章正文。", "   \n\t "], 2), false);
  assert.equal(isValidSavedStoryChapters(["a"], 2), false);
  assert.equal(isValidSavedStoryChapters(["a", "b"], 1), false);
  assert.equal(isValidSavedStoryChapters([], 0), false);
  assert.equal(isValidSavedStoryChapters(null, 1), false);
  assert.equal(isValidSavedStoryChapters([123], 1), false);
});

test("20. [R3-6] isValidTaskStatus accepts only the 6 backend status enum values", () => {
  assert.deepEqual(VALID_TASK_STATUSES, [
    "queued",
    "running",
    "awaiting_outline",
    "paused",
    "completed",
    "failed",
  ]);
  for (const status of VALID_TASK_STATUSES) {
    assert.equal(isValidTaskStatus(status), true);
  }
  assert.equal(isValidTaskStatus("unknown"), false);
  assert.equal(isValidTaskStatus(""), false);
  assert.equal(isValidTaskStatus(null), false);
  assert.equal(isValidTaskStatus(undefined), false);
  assert.equal(isValidTaskStatus("RUNNING"), false);
});

test("21. [R3-8] deriveSaveStatusBadge never lets continuationSaveState=unconfirmed mask unsaved/saving edits", () => {
  const chapters = ["第一章", "第二章"];

  const unsavedMaskedCheck = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaveFailure(createEditSaveState(), chapters, "HTTP 503"),
    isContinuing: false,
    continuationSaveState: "unconfirmed",
  });
  assert.equal(unsavedMaskedCheck.visible, true);
  assert.equal(unsavedMaskedCheck.stateClass, "is-unsaved");
  assert.equal(unsavedMaskedCheck.text, "未保存");
  assert.equal(unsavedMaskedCheck.showRetry, true);
  assert.equal(unsavedMaskedCheck.retryDisabled, false);

  const conflictMaskedCheck = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaveFailure(createEditSaveState(), chapters, "版本冲突", {
      isConflict: true,
      conflictCode: "version_conflict",
    }),
    isContinuing: false,
    continuationSaveState: "unconfirmed",
  });
  assert.equal(conflictMaskedCheck.text, "版本冲突 · 未保存");
  assert.equal(conflictMaskedCheck.showRetry, true);

  const savingMaskedCheck = deriveSaveStatusBadge({
    storyId: "s1",
    chapters,
    editSave: markEditSaving(createEditSaveState(), chapters),
    isContinuing: false,
    continuationSaveState: "unconfirmed",
  });
  assert.equal(savingMaskedCheck.text, "保存中…");
  assert.equal(savingMaskedCheck.stateClass, "is-saving");
  assert.equal(savingMaskedCheck.showRetry, false);
});
