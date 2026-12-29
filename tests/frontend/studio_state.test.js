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
  normalizeLockedChapters,
  isChapterLocked,
  hasChapterPreviousVersion,
  parseOutlineBeats,
  renderOutlineFromBeats,
  computeLineDiff,
  createRewriteState,
  beginRewriteRequest,
  resolveRewritePreview,
  rejectRewritePreview,
  clearRewritePreview,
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

test("22. [v2.1] normalizeLockedChapters & isChapterLocked filter invalid types, booleans, negatives, out-of-range, and deduplicate/sort", () => {
  assert.deepEqual(
    normalizeLockedChapters([2, 0, true, false, -1, 1.5, "1", null, undefined, NaN, Infinity, 2, 5, 10], 5),
    [0, 2],
  );
  // Numeric sorting (not lexicographical) when chapterCount is null/undefined
  assert.deepEqual(
    normalizeLockedChapters([10, 2, 0, true, false, -3, 2, 1], null),
    [0, 1, 2, 10],
  );
  assert.deepEqual(normalizeLockedChapters([10, 2], undefined), [2, 10]);
  assert.deepEqual(normalizeLockedChapters([0, 1], 0), []);
  assert.deepEqual(normalizeLockedChapters(null, 3), []);
  assert.deepEqual(normalizeLockedChapters("0,1", 3), []);

  // isChapterLocked rejects booleans and invalid indices
  assert.equal(isChapterLocked([true, false, 2], 0), false);
  assert.equal(isChapterLocked([true, false, 2], 1), false);
  assert.equal(isChapterLocked([true, 2], true), false);
  assert.equal(isChapterLocked([0, 2], 2), true);
  assert.equal(isChapterLocked([0, 2], -1), false);
  assert.equal(isChapterLocked(null, 0), false);
});

test("23. [v2.1] hasChapterPreviousVersion checks object entry and non-empty .text string", () => {
  const prev = {
    "0": { text: "旧版本正文", updated_at: "2026-01-01T00:00:00Z" },
    "1": { text: "   \n\t  " },
    "2": { text: "" },
    "3": { text: 12345 },
    "4": null,
  };

  assert.equal(hasChapterPreviousVersion(prev, 0), true);
  assert.equal(hasChapterPreviousVersion(prev, 1), false);
  assert.equal(hasChapterPreviousVersion(prev, 2), false);
  assert.equal(hasChapterPreviousVersion(prev, 3), false);
  assert.equal(hasChapterPreviousVersion(prev, 4), false);
  assert.equal(hasChapterPreviousVersion(prev, 5), false);
  assert.equal(hasChapterPreviousVersion(prev, -1), false);
  assert.equal(hasChapterPreviousVersion(prev, true), false);
  assert.equal(hasChapterPreviousVersion(null, 0), false);
  assert.equal(hasChapterPreviousVersion([{ text: "array" }], 0), false);
});

test("24. [v2.1] parseOutlineBeats & renderOutlineFromBeats support English/Chinese/standalone headings and round-trip cleanly", () => {
  assert.deepEqual(parseOutlineBeats(""), []);
  assert.deepEqual(parseOutlineBeats("   \n  "), []);
  assert.deepEqual(parseOutlineBeats(null), []);

  // Standard outline with preamble + ## Chapter Beats
  const outline = [
    "## Logline",
    "一名钟表匠在雨夜寻找失落的红钥匙。",
    "",
    "## Act Structure",
    "三幕式结构：起、承、转合。",
    "",
    "## Chapter Beats",
    "",
    "### Chapter 1: 雾夜来客",
    "- Objective: 引出失窃事件",
    "- Conflict: 匿名委托人隐瞒真相",
    "",
    "### Chapter 2: 停摆的座钟",
    "- Objective: 追踪暗门线索",
    "- Ending Hook: 钟声在午夜自行响起",
  ].join("\n");

  const beats = parseOutlineBeats(outline);
  assert.equal(beats.length, 2);
  assert.equal(
    beats[0],
    "Chapter 1: 雾夜来客\nObjective: 引出失窃事件\nConflict: 匿名委托人隐瞒真相",
  );
  assert.equal(
    beats[1],
    "Chapter 2: 停摆的座钟\nObjective: 追踪暗门线索\nEnding Hook: 钟声在午夜自行响起",
  );

  // Round-trip preserves preamble, avoids duplicating Chapter N:, and is idempotent
  const rerendered = renderOutlineFromBeats(outline, beats);
  assert.equal(rerendered, outline);
  assert.deepEqual(parseOutlineBeats(rerendered), beats);

  // Chinese headings (### 第N章...) and standalone Chapter N: sections
  const chineseBeats = parseOutlineBeats(
    "## Chapter Beats\n\n### 第1章：旧书店失火\n主线推进。\n\n### 第 2 章 灰烬中的信\n发现线索。",
  );
  assert.equal(chineseBeats.length, 2);
  assert.ok(chineseBeats[0].startsWith("第1章：旧书店失火"));
  assert.ok(chineseBeats[1].startsWith("第 2 章 灰烬中的信"));

  const standaloneBeats = parseOutlineBeats(
    "Chapter 1: First Contact\nOpening beat.\n\nChapter 2: Fallout\nSecond beat.",
  );
  assert.deepEqual(standaloneBeats, [
    "Chapter 1: First Contact\nOpening beat.",
    "Chapter 2: Fallout\nSecond beat.",
  ]);

  // Prefer ## Chapter Beats section even if preamble mentions Chapter 1:
  const withPreambleMention = [
    "## Logline",
    "Chapter 1: mentioned in logline summary.",
    "",
    "## Chapter Beats",
    "### Chapter 1: Actual Beat",
    "Details here.",
  ].join("\n");
  assert.deepEqual(parseOutlineBeats(withPreambleMention), [
    "Chapter 1: Actual Beat\nDetails here.",
  ]);

  // renderOutlineFromBeats handles plain titles, missing headers, bullet-only beats, and empty beats
  const customRendered = renderOutlineFromBeats("## Logline\nTest logline", [
    "Chapter 9: Reordered Title\n- Objective: X",
    "Plain First Line\n- Objective: Y",
    "- Objective: Bullet Only",
    "### Chapter 4",
  ]);
  assert.equal(
    customRendered,
    [
      "## Logline",
      "Test logline",
      "",
      "## Chapter Beats",
      "",
      "### Chapter 1: Reordered Title",
      "- Objective: X",
      "",
      "### Chapter 2: Plain First Line",
      "- Objective: Y",
      "",
      "### Chapter 3",
      "- Objective: Bullet Only",
      "",
      "### Chapter 4",
    ].join("\n"),
  );

  // Empty beats returns trimmed original outline
  assert.equal(renderOutlineFromBeats("  ## Logline\nKeep me  ", []), "## Logline\nKeep me");
});

test("25. [v2.1] computeLineDiff handles equal/add/remove, CRLF normalization, and maxCells fallback truncation", () => {
  // Empty inputs
  assert.deepEqual(computeLineDiff("", ""), { lines: [], truncated: false });
  assert.deepEqual(computeLineDiff("", "a\nb"), {
    lines: [
      { type: "add", text: "a" },
      { type: "add", text: "b" },
    ],
    truncated: false,
  });
  assert.deepEqual(computeLineDiff("a\nb", ""), {
    lines: [
      { type: "remove", text: "a" },
      { type: "remove", text: "b" },
    ],
    truncated: false,
  });

  // CRLF normalized & exact LCS diff
  const lcsRes = computeLineDiff("L1\r\nL2\r\nL3\r\nL4", "L1\nL2-edited\nL2b\nL3\nL4\nL5");
  assert.equal(lcsRes.truncated, false);
  assert.deepEqual(lcsRes.lines, [
    { type: "equal", text: "L1" },
    { type: "remove", text: "L2" },
    { type: "add", text: "L2-edited" },
    { type: "add", text: "L2b" },
    { type: "equal", text: "L3" },
    { type: "equal", text: "L4" },
    { type: "add", text: "L5" },
  ]);

  // Safety guard fallback when beforeLines.length * afterLines.length > maxCells
  const before = ["head", "mid-a1", "shared-mid", "mid-a2", "tail"].join("\n");
  const after = ["head", "mid-b1", "shared-mid", "mid-b2", "tail"].join("\n");
  // 5 * 5 = 25 > 10 -> triggers prefix/suffix fallback
  const fallbackRes = computeLineDiff(before, after, { maxCells: 10 });
  assert.equal(fallbackRes.truncated, true);
  assert.deepEqual(fallbackRes.lines, [
    { type: "equal", text: "head" },
    { type: "remove", text: "mid-a1" },
    { type: "remove", text: "shared-mid" },
    { type: "remove", text: "mid-a2" },
    { type: "add", text: "mid-b1" },
    { type: "add", text: "shared-mid" },
    { type: "add", text: "mid-b2" },
    { type: "equal", text: "tail" },
  ]);
});

test("26. [v2.1] rewrite request state transitions & stale cancellation via superseding or clearRewritePreview", () => {
  let rw = createRewriteState();
  assert.deepEqual(rw, {
    requestSeq: 0,
    pendingRequestId: null,
    status: "idle",
    storyId: null,
    chapterIndex: null,
    baseUpdatedAt: null,
    instruction: "",
    originalText: "",
    rewrittenText: "",
    changesSummary: "",
    chapterSummary: "",
    affectsLaterChapters: false,
    laterChapterCount: 0,
    error: "",
  });

  // Request 1 starts
  rw = beginRewriteRequest(rw, {
    storyId: "story-1",
    chapterIndex: 1,
    baseUpdatedAt: "2026-01-01T00:00:00Z",
    instruction: "加强悬疑氛围",
  });
  const req1 = rw.pendingRequestId;
  assert.equal(req1, 1);
  assert.equal(rw.requestSeq, 1);
  assert.equal(rw.status, "loading");
  assert.equal(rw.storyId, "story-1");
  assert.equal(rw.chapterIndex, 1);

  // Request 2 supersedes request 1 before req1 finishes
  rw = beginRewriteRequest(rw, {
    storyId: "story-1",
    chapterIndex: 1,
    baseUpdatedAt: "2026-01-01T00:00:00Z",
    instruction: "改成第一人称",
  });
  const req2 = rw.pendingRequestId;
  assert.equal(req2, 2);
  assert.equal(rw.requestSeq, 2);

  // Stale resolve and stale reject for req1 are ignored (unchanged copy returned)
  const afterStaleResolve = resolveRewritePreview(rw, req1, {
    originalText: "old",
    rewrittenText: "stale rewrite",
  });
  assert.deepEqual(afterStaleResolve, rw);
  assert.notEqual(afterStaleResolve, rw);
  assert.equal(afterStaleResolve.status, "loading");

  const afterStaleReject = rejectRewritePreview(rw, req1, "stale timeout");
  assert.deepEqual(afterStaleReject, rw);
  assert.notEqual(afterStaleReject, rw);
  assert.equal(afterStaleReject.status, "loading");

  // Matching resolve for req2 succeeds
  rw = resolveRewritePreview(rw, req2, {
    originalText: "原文内容",
    rewrittenText: "我推开了那扇门。",
    changesSummary: "调整为第一人称视角",
    chapterSummary: "主角潜入钟表店",
    affectsLaterChapters: true,
    laterChapterCount: 3,
    baseUpdatedAt: "2026-01-01T00:05:00Z",
  });
  assert.equal(rw.status, "ready");
  assert.equal(rw.pendingRequestId, null);
  assert.equal(rw.requestSeq, 2);
  assert.equal(rw.originalText, "原文内容");
  assert.equal(rw.rewrittenText, "我推开了那扇门。");
  assert.equal(rw.changesSummary, "调整为第一人称视角");
  assert.equal(rw.chapterSummary, "主角潜入钟表店");
  assert.equal(rw.affectsLaterChapters, true);
  assert.equal(rw.laterChapterCount, 3);
  assert.equal(rw.baseUpdatedAt, "2026-01-01T00:05:00Z");
  assert.equal(rw.error, "");

  // Request 3 starts, then user cancels via clearRewritePreview -> req3 becomes stale
  rw = beginRewriteRequest(rw, {
    storyId: "story-1",
    chapterIndex: 2,
    baseUpdatedAt: "2026-01-01T00:05:00Z",
    instruction: "精简对话",
  });
  const req3 = rw.pendingRequestId;
  assert.equal(req3, 3);
  assert.equal(rw.rewrittenText, "");

  rw = clearRewritePreview(rw);
  assert.equal(rw.status, "idle");
  assert.equal(rw.pendingRequestId, null);
  assert.equal(rw.requestSeq, 3); // Monotonic!
  assert.equal(rw.rewrittenText, "");

  // Late response or error from req3 is ignored after clearRewritePreview
  assert.deepEqual(
    resolveRewritePreview(rw, req3, { originalText: "x", rewrittenText: "y" }),
    rw,
  );
  assert.deepEqual(rejectRewritePreview(rw, req3, "boom"), rw);

  // Request 4 starts (seq becomes 4) and fails cleanly
  rw = beginRewriteRequest(rw, {
    storyId: "story-2",
    chapterIndex: 0,
    baseUpdatedAt: null,
    instruction: "重写开头",
  });
  assert.equal(rw.requestSeq, 4);
  assert.equal(rw.pendingRequestId, 4);

  rw = rejectRewritePreview(rw, 4, "HTTP 502");
  assert.equal(rw.status, "error");
  assert.equal(rw.pendingRequestId, null);
  assert.equal(rw.error, "HTTP 502");
});

test("27. [v2.1 review] renderOutlineFromBeats preserves suffix after ## Chapter Beats and stops at # / ## headings", () => {
  const withContinuityAppendix = [
    "## Logline",
    "钟表匠调查失窃案。",
    "",
    "## Chapter Beats",
    "",
    "### Chapter 1: 雨夜来访",
    "- 委托人敲门。",
    "",
    "### Chapter 2: 钟楼线索",
    "- 找到暗格。",
    "",
    "## Continuity Appendix",
    "- 红钥匙一直藏在袖口。",
    "- 钟楼午夜停止。",
  ].join("\n");

  const parsed = parseOutlineBeats(withContinuityAppendix);
  assert.deepEqual(parsed, [
    "Chapter 1: 雨夜来访\n委托人敲门。",
    "Chapter 2: 钟楼线索\n找到暗格。",
  ]);

  const updated = renderOutlineFromBeats(withContinuityAppendix, [
    "Chapter 1: 暴雨来访\n委托人带伤敲门。",
    "Chapter 2: 地下钟室\n找到铜钥匙。",
  ]);
  assert.equal(
    updated,
    [
      "## Logline",
      "钟表匠调查失窃案。",
      "",
      "## Chapter Beats",
      "",
      "### Chapter 1: 暴雨来访",
      "- 委托人带伤敲门。",
      "",
      "### Chapter 2: 地下钟室",
      "- 找到铜钥匙。",
      "",
      "## Continuity Appendix",
      "- 红钥匙一直藏在袖口。",
      "- 钟楼午夜停止。",
    ].join("\n"),
  );

  // Supports optional colon on ## Chapter Beats: and stops at level-1 # Appendix
  const withColonAndH1Stop = [
    "## Premise",
    "核心前提。",
    "",
    "## Chapter Beats:",
    "###Chapter 1: 无空格标题",
    "* 星号要点",
    "• 圆点要点",
    "- 短横要点",
    "",
    "### 第2章：中文标题",
    "- 第二章推进。",
    "",
    "# Appendix",
    "### Chapter 99: Not a beat",
    "- 附录内容不应被解析或丢失。",
  ].join("\n");

  assert.deepEqual(parseOutlineBeats(withColonAndH1Stop), [
    "Chapter 1: 无空格标题\n星号要点\n圆点要点\n短横要点",
    "第2章：中文标题\n第二章推进。",
  ]);
  assert.deepEqual(parseOutlineBeats(withColonAndH1Stop, 1), [
    "Chapter 1: 无空格标题\n星号要点\n圆点要点\n短横要点",
  ]);
  assert.equal(parseOutlineBeats(withColonAndH1Stop, 0).length, 2);

  const rerenderedH1 = renderOutlineFromBeats(withColonAndH1Stop, [
    "Chapter 1: 新标题\n- 修订要点",
  ]);
  assert.equal(
    rerenderedH1,
    [
      "## Premise",
      "核心前提。",
      "",
      "## Chapter Beats",
      "",
      "### Chapter 1: 新标题",
      "- 修订要点",
      "",
      "# Appendix",
      "### Chapter 99: Not a beat",
      "- 附录内容不应被解析或丢失。",
    ].join("\n"),
  );

  // Chinese no-space heading and bare Chapter/第N章 headings match Python formatting.py
  assert.deepEqual(
    parseOutlineBeats("## Chapter Beats:\n###Chapter 1\n- Opening\n###第2章\n- Next"),
    ["Chapter 1\nOpening", "第2章\nNext"],
  );
});
