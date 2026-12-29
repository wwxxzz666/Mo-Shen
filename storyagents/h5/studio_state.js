(function exposeStoryAgentsStudioState(globalScope) {
  "use strict";

  const CHAPTER_HEADING_RE =
    /^\s{0,3}#{0,3}\s*(?:chapter\s+\d+(?=$|[^0-9A-Za-z_\u4e00-\u9fff])|第\s*[0-9一二三四五六七八九十百千]+\s*章(?=$|[^0-9A-Za-z_\u4e00-\u9fff])).*$/i;

  const VALID_MODES = new Set(["quick", "standard", "deep"]);
  const VALID_TASK_STATUSES = [
    "queued",
    "running",
    "awaiting_outline",
    "paused",
    "completed",
    "failed",
  ];
  const VALID_TASK_STATUS_SET = new Set(VALID_TASK_STATUSES);

  function normalizeMode(mode) {
    return VALID_MODES.has(mode) ? mode : "quick";
  }

  function isValidTaskStatus(status) {
    return typeof status === "string" && VALID_TASK_STATUS_SET.has(status);
  }

  function isValidSavedStoryChapters(savedChapters, expectedCount) {
    return Boolean(
      Number.isInteger(expectedCount) &&
      expectedCount > 0 &&
      Array.isArray(savedChapters) &&
      savedChapters.length === expectedCount &&
      savedChapters.every((ch) => typeof ch === "string" && normalizeChapterText(ch).length > 0),
    );
  }

  /**
   * Mirrors storyagents/orchestration/formatting.py:normalize_chapter_text
   */
  function normalizeChapterText(text) {
    const value = String(text ?? "").replace(/\r\n/g, "\n").trim();
    if (!value) {
      return "";
    }
    const lines = value.split("\n");
    while (lines.length > 0 && !lines[0].trim()) {
      lines.shift();
    }
    if (lines.length > 1 && CHAPTER_HEADING_RE.test(lines[0].trim())) {
      lines.shift();
    }
    while (lines.length > 0 && !lines[0].trim()) {
      lines.shift();
    }
    return lines.join("\n").trim();
  }

  /**
   * Mirrors storyagents/orchestration/formatting.py:render_manuscript
   */
  function renderManuscriptFromChapters(chapters) {
    if (!Array.isArray(chapters)) {
      return "";
    }
    const rendered = [];
    for (let index = 0; index < chapters.length; index += 1) {
      const body = normalizeChapterText(chapters[index]);
      if (body) {
        rendered.push(`# Chapter ${index + 1}\n\n${body}`);
      }
    }
    return rendered.join("\n\n");
  }

  /**
   * Replaces strictly the character range [startOffset, endOffset) in chapters[chapterIndex].
   * Never mutates the input array and never searches across chapters.
   */
  function applyChapterRangeEdit(chapters, chapterIndex, startOffset, endOffset, replacementText) {
    if (!Array.isArray(chapters)) {
      throw new TypeError("chapters must be an array");
    }
    if (!Number.isInteger(chapterIndex) || chapterIndex < 0 || chapterIndex >= chapters.length) {
      throw new RangeError(`chapterIndex out of range: ${chapterIndex}`);
    }
    const target = String(chapters[chapterIndex] ?? "");
    if (
      !Number.isInteger(startOffset) ||
      !Number.isInteger(endOffset) ||
      startOffset < 0 ||
      endOffset < startOffset ||
      endOffset > target.length
    ) {
      throw new RangeError(
        `Invalid selection range [${startOffset}, ${endOffset}] for chapter length ${target.length}`,
      );
    }

    const nextChapters = chapters.slice();
    const replacement = String(replacementText ?? "");
    const nextChapter =
      target.slice(0, startOffset) + replacement + target.slice(endOffset);
    if (!normalizeChapterText(nextChapter)) {
      throw new Error("章节正文不能为空，无法通过局部编辑清空整章。");
    }
    nextChapters[chapterIndex] = nextChapter;

    return {
      chapters: nextChapters,
      finalManuscript: renderManuscriptFromChapters(nextChapters),
      editedChapterIndex: chapterIndex,
    };
  }

  /* ---- Trial Preview Request Binding & Staleness ---- */

  function buildPreviewSignature(formValues) {
    const src = formValues && typeof formValues === "object" ? formValues : {};
    return JSON.stringify({
      mode: normalizeMode(src.mode),
      prompt: String(src.prompt ?? "").trim(),
      genre: String(src.genre ?? "").trim(),
      tone: String(src.tone ?? "").trim(),
      audience: String(src.audience ?? "").trim(),
      authorStyle: String(src.authorStyle ?? src.author_style ?? "").trim(),
      chapters: String(src.chapters ?? "").trim(),
      chapterLength: String(src.chapterLength ?? src.chapter_length ?? "").trim(),
    });
  }

  function createPreviewState() {
    return {
      requestSeq: 0,
      pendingRequestId: null,
      pendingSignature: "",
      signature: "",
      text: "",
      confirmed: false,
      confirmedSignature: "",
      confirmedText: "",
      status: "idle",
      error: "",
    };
  }

  function beginPreviewRequest(prevState, signature) {
    const base = prevState || createPreviewState();
    const nextReqId = (base.requestSeq || 0) + 1;
    const sig = String(signature ?? "");
    return {
      requestId: nextReqId,
      state: {
        requestSeq: nextReqId,
        pendingRequestId: nextReqId,
        pendingSignature: sig,
        signature: "",
        text: "",
        confirmed: false,
        confirmedSignature: "",
        confirmedText: "",
        status: "loading",
        error: "",
      },
    };
  }

  function invalidatePreview(prevState) {
    const base = prevState || createPreviewState();
    const hadActivity = Boolean(
      base.confirmed ||
      base.text ||
      base.pendingRequestId !== null ||
      base.status === "error" ||
      base.status === "invalidated",
    );
    return {
      requestSeq: (base.requestSeq || 0) + 1,
      pendingRequestId: null,
      pendingSignature: "",
      signature: "",
      text: "",
      confirmed: false,
      confirmedSignature: "",
      confirmedText: "",
      status: hadActivity ? "invalidated" : "idle",
      error: "",
    };
  }

  function resolvePreviewResponse(prevState, reqId, reqSignature, currentSignature, previewText) {
    const base = prevState || createPreviewState();
    const sig = String(reqSignature ?? "");
    const curSig = String(currentSignature ?? "");

    if (
      reqId !== base.requestSeq ||
      reqId !== base.pendingRequestId ||
      sig !== curSig ||
      sig !== base.pendingSignature
    ) {
      return { state: base, applied: false };
    }

    const trimmed = String(previewText ?? "").trim();
    if (!trimmed) {
      return {
        applied: true,
        state: {
          ...base,
          pendingRequestId: null,
          pendingSignature: "",
          signature: "",
          text: "",
          confirmed: false,
          confirmedSignature: "",
          confirmedText: "",
          status: "error",
          error: "预览没有返回内容，请再试一次。",
        },
      };
    }

    return {
      applied: true,
      state: {
        ...base,
        pendingRequestId: null,
        pendingSignature: "",
        signature: sig,
        text: trimmed,
        confirmed: false,
        confirmedSignature: "",
        confirmedText: "",
        status: "ready",
        error: "",
      },
    };
  }

  function rejectPreviewResponse(prevState, reqId, reqSignature, currentSignature, errorMessage) {
    const base = prevState || createPreviewState();
    const sig = String(reqSignature ?? "");
    const curSig = String(currentSignature ?? "");

    if (
      reqId !== base.requestSeq ||
      reqId !== base.pendingRequestId ||
      sig !== curSig ||
      sig !== base.pendingSignature
    ) {
      return { state: base, applied: false };
    }

    return {
      applied: true,
      state: {
        ...base,
        pendingRequestId: null,
        pendingSignature: "",
        signature: "",
        text: "",
        confirmed: false,
        confirmedSignature: "",
        confirmedText: "",
        status: "error",
        error: String(errorMessage || "预览失败"),
      },
    };
  }

  function canConfirmPreview(prevState, currentSignature) {
    const base = prevState || createPreviewState();
    const curSig = String(currentSignature ?? "");
    return Boolean(
      base.pendingRequestId === null &&
      base.text &&
      base.signature &&
      base.signature === curSig,
    );
  }

  function confirmPreview(prevState, currentSignature) {
    const base = prevState || createPreviewState();
    const curSig = String(currentSignature ?? "");
    if (!canConfirmPreview(base, curSig)) {
      return { state: base, confirmed: false };
    }
    return {
      confirmed: true,
      state: {
        ...base,
        confirmed: true,
        confirmedSignature: curSig,
        confirmedText: base.text,
        status: "confirmed",
      },
    };
  }

  function getEffectiveStyleReference(prevState, currentSignature) {
    const base = prevState || createPreviewState();
    const curSig = String(currentSignature ?? "");
    if (
      base.confirmed &&
      base.confirmedSignature &&
      base.confirmedSignature === curSig &&
      base.confirmedText
    ) {
      return base.confirmedText;
    }
    return "";
  }

  /* ---- Unified Snapshot Progress & View State ---- */

  function countNonEmptyChapters(chapters) {
    if (!Array.isArray(chapters)) return 0;
    let count = 0;
    for (let i = 0; i < chapters.length; i += 1) {
      if (normalizeChapterText(chapters[i])) {
        count += 1;
      }
    }
    return count;
  }

  function deriveFallbackProgress(phase, status, completedNodes, completedChapters, targetChapters, taskState) {
    if (status === "completed") return 100;
    if (phase === "saving") return 95;
    if (status === "awaiting_outline" || phase === "awaiting_outline") return 25;
    if (phase === "queued") return 5;

    const nodes = Array.isArray(completedNodes) ? completedNodes : [];
    const hasDraft = Boolean(taskState && taskState.current_chapter_draft);
    const writingStarted =
      phase === "writing" ||
      completedChapters > 0 ||
      hasDraft ||
      nodes.includes("Chapter Writer") ||
      nodes.includes("Continuity Reviewer") ||
      nodes.includes("Showrunner");

    if (writingStarted) {
      const target = Math.max(1, targetChapters);
      const slice = 67 / target;
      let val = 25 + (Math.min(completedChapters, target) / target) * 67;
      if (completedChapters < target) {
        if (nodes.includes("Continuity Reviewer") && taskState && taskState.node === "Continuity Reviewer") {
          val += 0.78 * slice;
        } else if (hasDraft || nodes.includes("Chapter Writer")) {
          val += 0.54 * slice;
        }
      }
      return Math.min(92, Math.max(25, Math.round(val)));
    }

    if (nodes.includes("Outline Agent")) return 25;
    if (nodes.includes("Character Designer")) return 22;
    if (nodes.includes("Worldbuilder")) return 18;
    if (nodes.includes("Planner")) return 15;
    if (status === "failed") return 12;
    return 8;
  }

  function deriveTaskProgressView(snapshot) {
    const snap = snapshot && typeof snapshot === "object" ? snapshot : {};
    const taskState = snap.state && typeof snap.state === "object" ? snap.state : {};
    const completedNodes = Array.isArray(taskState.completed_nodes)
      ? taskState.completed_nodes
      : [];

    const status = String(snap.status || "queued");
    const pauseRequested = Boolean(snap.pause_requested);
    const isCompleted = status === "completed";
    const isFailed = status === "failed";
    const isPaused = status === "paused";
    const isPausing = Boolean(pauseRequested && (status === "running" || status === "queued"));
    const isAwaitingOutline = Boolean(
      !isCompleted &&
      !isFailed &&
      !isPaused &&
      (status === "awaiting_outline" || snap.awaiting_outline),
    );

    const targetChapters = Math.max(
      1,
      Number(snap.target_chapters ?? taskState.target_chapters) || 1,
    );

    const completedChapters =
      typeof snap.completed_chapters === "number" && Number.isFinite(snap.completed_chapters)
        ? Math.max(0, Math.min(targetChapters, Math.floor(snap.completed_chapters)))
        : Math.min(targetChapters, countNonEmptyChapters(taskState.chapters));

    const writingEvidence = Boolean(
      completedChapters > 0 ||
      taskState.current_chapter_draft ||
      completedNodes.includes("Chapter Writer") ||
      completedNodes.includes("Continuity Reviewer") ||
      completedNodes.includes("Showrunner"),
    );

    let phase = typeof snap.phase === "string" && snap.phase.trim() ? snap.phase.trim() : "";
    if (!phase) {
      if (isCompleted) phase = "completed";
      else if (isFailed) phase = "failed";
      else if (isAwaitingOutline) phase = "awaiting_outline";
      else if (completedChapters >= targetChapters && (taskState.showrunner_status === "Complete" || completedNodes.includes("Showrunner"))) {
        phase = "saving";
      } else if (writingEvidence) {
        phase = "writing";
      } else if (completedNodes.length > 0 || status === "running") {
        phase = "planning";
      } else {
        phase = "queued";
      }
    }

    let currentChapter = 0;
    if (typeof snap.current_chapter === "number" && Number.isFinite(snap.current_chapter)) {
      currentChapter = Math.max(0, Math.min(targetChapters, Math.floor(snap.current_chapter)));
    } else if (phase === "writing") {
      currentChapter = Math.min(
        targetChapters,
        Math.max(1, Number(taskState.current_chapter_index) || completedChapters + 1),
      );
    } else if (phase === "saving" || phase === "completed") {
      currentChapter = targetChapters;
    }

    let progress;
    if (typeof snap.progress === "number" && Number.isFinite(snap.progress)) {
      progress = Math.max(0, Math.min(100, Math.round(snap.progress)));
      if (!isCompleted && progress >= 100) {
        progress = 99;
      }
    } else {
      progress = deriveFallbackProgress(
        phase,
        status,
        completedNodes,
        completedChapters,
        targetChapters,
        taskState,
      );
    }

    let stage = "";
    if (isAwaitingOutline) {
      stage =
        typeof snap.stage === "string" && snap.stage.trim()
          ? snap.stage.trim()
          : pauseRequested
            ? "待确认大纲（确认后将保持暂停）"
            : "待确认大纲";
    } else if (isPausing) {
      stage = "等待当前步骤结束";
    } else if (isPaused) {
      stage =
        typeof snap.stage === "string" && snap.stage.trim()
          ? snap.stage.trim()
          : "已暂停";
    } else if (typeof snap.stage === "string" && snap.stage.trim()) {
      stage = snap.stage.trim();
    } else if (isCompleted) {
      stage = `已完成 ${targetChapters}/${targetChapters} 章`;
    } else if (isFailed) {
      stage = "创作失败";
    } else if (phase === "saving") {
      stage = `已完成 ${completedChapters}/${targetChapters} 章 · 正在保存存档`;
    } else if (phase === "writing") {
      const ch = Math.max(1, currentChapter || completedChapters || 1);
      if (completedChapters > 0 && ch > completedChapters) {
        stage = `已完成 ${completedChapters}/${targetChapters} 章 · 正在写第 ${ch}/${targetChapters} 章`;
      } else {
        stage = `正在写第 ${ch}/${targetChapters} 章`;
      }
    } else if (phase === "planning") {
      stage = "策划中";
    } else {
      stage = "排队中";
    }

    let progressTitle = "生成中";
    let runStateText = "生成中";
    let runStateClass = "is-running";
    if (isCompleted) {
      progressTitle = "创作完成";
      runStateText = "已完成";
      runStateClass = "is-done";
    } else if (isFailed) {
      progressTitle = "创作失败";
      runStateText = "出错";
      runStateClass = "is-error";
    } else if (isPaused) {
      progressTitle = "已暂停";
      runStateText = "已暂停";
      runStateClass = "";
    } else if (isAwaitingOutline) {
      progressTitle = "待确认大纲";
      runStateText = "待确认大纲";
      runStateClass = "";
    } else if (isPausing) {
      progressTitle = "等待暂停";
      runStateText = "等待当前步骤结束";
      runStateClass = "is-running";
    } else if (phase === "saving") {
      progressTitle = "生成中";
      runStateText = "保存中";
      runStateClass = "is-running";
    }

    return {
      status,
      progress,
      progressTitle,
      stage,
      phase,
      runStateText,
      runStateClass,
      isPausing,
      isPaused,
      isAwaitingOutline,
      isCompleted,
      isFailed,
      completedChapters,
      currentChapter,
      targetChapters,
    };
  }

  function deriveContinuationProgressView(eventData, completedNodes, targetChapters, storySaved) {
    const target = Math.max(1, Number(targetChapters) || 1);
    if (storySaved) {
      return {
        progress: 100,
        progressTitle: "续写完成",
        stage: `续写完成（共 ${target} 章）`,
        phase: "completed",
      };
    }

    const data = eventData && typeof eventData === "object" ? eventData : null;
    const nodes = Array.isArray(completedNodes) ? completedNodes : [];
    if (data && (data.status === "failed" || data.error)) {
      return {
        progress: 12,
        progressTitle: "续写失败",
        stage: "续写失败",
        phase: "failed",
      };
    }
    if (!data) {
      return {
        progress: 5,
        progressTitle: "正在续写",
        stage: "正在准备续写...",
        phase: "planning",
      };
    }

    const node = String(data.node || "");
    if (node === "Showrunner" && data.showrunner_status === "Complete") {
      return {
        progress: 95,
        progressTitle: "正在续写",
        stage: `已完成 ${target}/${target} 章 · 正在保存存档`,
        phase: "saving",
      };
    }

    if (
      node === "Chapter Writer" ||
      node === "Continuity Reviewer" ||
      node === "Showrunner"
    ) {
      const chIdx = Math.max(
        1,
        Math.min(target, Number(data.current_chapter_index) || 1),
      );
      const slice = 67 / target;
      let rawProgress;
      let stage;
      if (node === "Showrunner") {
        if (data.showrunner_status === "Continue") {
          const completedInBatch = Math.max(0, Math.min(target - 1, chIdx - 1));
          rawProgress = 25 + (completedInBatch / target) * 67;
          stage = `已完成 ${completedInBatch}/${target} 章 · 正在写第 ${completedInBatch + 1}/${target} 章`;
        } else if (data.showrunner_status === "Revise") {
          const completedInBatch = Math.max(0, Math.min(target - 1, chIdx - 1));
          rawProgress = 25 + (completedInBatch / target) * 67 + 0.4 * slice;
          stage = `正在修订第 ${Math.min(target, completedInBatch + 1)}/${target} 章`;
        } else {
          rawProgress = 25 + (chIdx / target) * 67;
          stage =
            chIdx < target
              ? `已完成 ${chIdx}/${target} 章 · 正在写第 ${chIdx + 1}/${target} 章`
              : `已完成 ${chIdx}/${target} 章 · 正在整理存档`;
        }
      } else if (node === "Continuity Reviewer") {
        rawProgress = 25 + ((chIdx - 1) / target) * 67 + 0.78 * slice;
        stage = `正在审校第 ${chIdx}/${target} 章`;
      } else {
        rawProgress = 25 + ((chIdx - 1) / target) * 67 + 0.54 * slice;
        stage = `正在续写第 ${chIdx}/${target} 章`;
      }
      return {
        progress: Math.min(92, Math.max(25, Math.round(rawProgress))),
        progressTitle: "正在续写",
        stage,
        phase: "writing",
      };
    }

    if (node === "Outline Agent" || nodes.includes("Outline Agent")) {
      return {
        progress: 25,
        progressTitle: "正在续写",
        stage: "续写大纲已规划，准备写作",
        phase: "planning",
      };
    }
    if (node === "Character Designer" || nodes.includes("Character Designer")) {
      return { progress: 22, progressTitle: "正在续写", stage: "续写策划中", phase: "planning" };
    }
    if (node === "Worldbuilder" || nodes.includes("Worldbuilder")) {
      return { progress: 18, progressTitle: "正在续写", stage: "续写策划中", phase: "planning" };
    }
    if (node === "Planner" || nodes.includes("Planner")) {
      return { progress: 15, progressTitle: "正在续写", stage: "续写策划中", phase: "planning" };
    }
    return { progress: 8, progressTitle: "正在续写", stage: "续写策划中", phase: "planning" };
  }

  function evaluateContinuationCompletion(params) {
    const input = params && typeof params === "object" ? params : {};
    const storySaved = Boolean(input.storySaved);
    const storyCompleteSeen = Boolean(input.storyCompleteSeen);
    const expectedMin = input.expectedMinChapters;
    const verifiedCount = input.verifiedChapterCount;

    if (storySaved) {
      return { confirmed: true, reason: "story_saved" };
    }
    if (!Number.isInteger(expectedMin) || expectedMin <= 0) {
      return { confirmed: false, reason: "unknown_baseline" };
    }
    if (!storyCompleteSeen) {
      return { confirmed: false, reason: "stream_incomplete" };
    }
    if (Number.isInteger(verifiedCount) && verifiedCount >= expectedMin) {
      return { confirmed: true, reason: "verified_chapters" };
    }
    return {
      confirmed: false,
      reason: "archive_not_updated",
    };
  }

  function classifyTaskPollError(errorInfo) {
    const info = errorInfo && typeof errorInfo === "object" ? errorInfo : {};
    const status =
      typeof info.httpStatus === "number" && Number.isFinite(info.httpStatus)
        ? info.httpStatus
        : null;
    const isNetworkError = Boolean(info.isNetworkError);

    if (status === 404) {
      return "expired";
    }
    if (isNetworkError || (status !== null && status >= 500 && status < 600)) {
      return "transient";
    }
    return "fatal";
  }

  /* ---- Event Deduplication ---- */

  function dedupeTaskEvents(events, baseCursor, seenCursor) {
    const list = Array.isArray(events) ? events : [];
    const base = Math.max(0, Number(baseCursor) || 0);
    const seen = Math.max(0, Number(seenCursor) || 0);
    const unseen = [];
    for (let i = 0; i < list.length; i += 1) {
      const globalIndex = base + i;
      if (globalIndex >= seen) {
        unseen.push(list[i]);
      }
    }
    return {
      events: unseen,
      seenCursor: Math.max(seen, base + list.length),
    };
  }

  /* ---- Unsaved Edit & Retry State ---- */

  function createEditSaveState() {
    return {
      saveStatus: "saved",
      unsavedChanges: false,
      pendingChapters: null,
      saveError: "",
      isConflict: false,
      conflictCode: "",
    };
  }

  function markEditSaving(prevState, pendingChapters) {
    const base = prevState || createEditSaveState();
    const chaptersCopy = Array.isArray(pendingChapters)
      ? pendingChapters.slice()
      : Array.isArray(base.pendingChapters)
        ? base.pendingChapters.slice()
        : null;
    return {
      saveStatus: "saving",
      unsavedChanges: true,
      pendingChapters: chaptersCopy,
      saveError: "",
      isConflict: Boolean(base.isConflict),
      conflictCode: String(base.conflictCode || ""),
    };
  }

  function markEditSaveSuccess() {
    return {
      saveStatus: "saved",
      unsavedChanges: false,
      pendingChapters: null,
      saveError: "",
      isConflict: false,
      conflictCode: "",
    };
  }

  function markEditSaveFailure(prevState, pendingChapters, errorMessage, options = {}) {
    const base = prevState || createEditSaveState();
    const opts = options && typeof options === "object" ? options : {};
    const chaptersCopy = Array.isArray(pendingChapters)
      ? pendingChapters.slice()
      : Array.isArray(base.pendingChapters)
        ? base.pendingChapters.slice()
        : null;
    const isConflict =
      opts.isConflict !== undefined ? Boolean(opts.isConflict) : Boolean(base.isConflict);
    const conflictCode =
      opts.conflictCode !== undefined
        ? String(opts.conflictCode || "")
        : isConflict
          ? String(base.conflictCode || "")
          : "";
    return {
      saveStatus: "unsaved",
      unsavedChanges: true,
      pendingChapters: chaptersCopy,
      saveError: String(errorMessage || "保存失败"),
      isConflict,
      conflictCode,
    };
  }

  function hasUnsavedChanges(editSaveState) {
    if (!editSaveState || typeof editSaveState !== "object") {
      return false;
    }
    return Boolean(
      editSaveState.unsavedChanges ||
      editSaveState.saveStatus === "unsaved" ||
      editSaveState.saveStatus === "saving",
    );
  }

  function canEditChapters(params) {
    const input = params && typeof params === "object" ? params : {};
    return Boolean(
      input.storyId &&
      !input.isContinuing &&
      !input.isGenerating &&
      input.storyVersionLoaded === true &&
      input.continuationSaveState !== "unconfirmed" &&
      Array.isArray(input.chapters) &&
      input.chapters.length > 0,
    );
  }

  function hasStoryVersionDiverged(params) {
    const input = params && typeof params === "object" ? params : {};
    const baseUpdatedAt =
      input.baseUpdatedAt !== null && input.baseUpdatedAt !== undefined && String(input.baseUpdatedAt).trim() !== ""
        ? String(input.baseUpdatedAt).trim()
        : null;
    const latestUpdatedAt =
      input.latestUpdatedAt !== null && input.latestUpdatedAt !== undefined && String(input.latestUpdatedAt).trim() !== ""
        ? String(input.latestUpdatedAt).trim()
        : null;
    const baseCount = Number.isInteger(input.baseChapterCount) ? input.baseChapterCount : null;
    const latestCount = Number.isInteger(input.latestChapterCount) ? input.latestChapterCount : null;

    if (latestCount === null) {
      return true;
    }
    if (baseCount !== null && latestCount !== baseCount) {
      return true;
    }
    if (baseUpdatedAt !== latestUpdatedAt) {
      return true;
    }
    return false;
  }

  function deriveSaveStatusBadge(params) {
    const input = params && typeof params === "object" ? params : {};
    const storyId = input.storyId || null;
    const chapters = Array.isArray(input.chapters) ? input.chapters : [];
    const editSave = input.editSave && typeof input.editSave === "object"
      ? input.editSave
      : createEditSaveState();
    const isContinuing = Boolean(input.isContinuing);
    const continuationSaveState = String(input.continuationSaveState || "idle");

    if (isContinuing || continuationSaveState === "saving") {
      return {
        visible: true,
        stateClass: "is-saving",
        text: "续写保存中…",
        showRetry: false,
        retryDisabled: true,
        title: "续写进行中，正在等待服务端保存最新存档",
      };
    }

    const editStatus = editSave.saveStatus || editSave.status || "saved";
    if (editStatus === "saving") {
      return {
        visible: true,
        stateClass: "is-saving",
        text: "保存中…",
        showRetry: false,
        retryDisabled: true,
        title: "",
      };
    }

    if (editStatus === "unsaved" || editSave.unsavedChanges) {
      const isConflict = Boolean(editSave.isConflict);
      return {
        visible: true,
        stateClass: "is-unsaved",
        text: isConflict ? "版本冲突 · 未保存" : "未保存",
        showRetry: true,
        retryDisabled: false,
        title:
          editSave.saveError ||
          (isConflict
            ? "存档已在其他页面更新，点击重试前将检查最新版本"
            : "保存失败，请点击重试保存"),
      };
    }

    if (continuationSaveState === "unconfirmed") {
      return {
        visible: true,
        stateClass: "is-unsaved",
        text: "续写未确认保存",
        showRetry: false,
        retryDisabled: true,
        title: "续写流已结束，但未确认存档保存成功，请检查历史记录或重试",
      };
    }

    if (storyId && chapters.length > 0) {
      return {
        visible: true,
        stateClass: "is-saved",
        text: "已保存",
        showRetry: false,
        retryDisabled: false,
        title: "",
      };
    }

    return {
      visible: false,
      stateClass: "",
      text: "",
      showRetry: false,
      retryDisabled: false,
      title: "",
    };
  }

  /* ---- Async Edit Request Binding ---- */

  function createEditRequestContext(params) {
    const src = params && typeof params === "object" ? params : {};
    return {
      requestSeq: Number(src.requestSeq) || 0,
      storyId: src.storyId != null ? String(src.storyId) : null,
      chapterIndex: Number.isInteger(src.chapterIndex) ? src.chapterIndex : -1,
      originalChapterText: String(src.originalChapterText ?? ""),
    };
  }

  function isEditRequestStillValid(ctx, current) {
    if (!ctx || typeof ctx !== "object") {
      return false;
    }
    const cur = current && typeof current === "object" ? current : {};
    if (cur.isContinuing || cur.isGenerating) {
      return false;
    }
    if (Number(cur.activeRequestSeq) !== ctx.requestSeq) {
      return false;
    }
    const curStoryId = cur.currentStoryId != null ? String(cur.currentStoryId) : null;
    if (ctx.storyId !== curStoryId) {
      return false;
    }
    if (!Array.isArray(cur.currentChapters)) {
      return false;
    }
    if (
      !Number.isInteger(ctx.chapterIndex) ||
      ctx.chapterIndex < 0 ||
      ctx.chapterIndex >= cur.currentChapters.length
    ) {
      return false;
    }
    return String(cur.currentChapters[ctx.chapterIndex] ?? "") === ctx.originalChapterText;
  }

  /* ---- v2.1 Chapter Locks, Previous Versions, Outline Beats, Diff & Rewrite State ---- */

  const CHAPTER_BEATS_SECTION_RE = /^\s{0,3}##\s+chapter\s+beats\s*:?\s*$/i;
  const MAJOR_HEADING_RE = /^\s{0,3}#{1,2}\s+\S/;
  const OUTLINE_BEAT_HEADING_RE =
    /^\s{0,3}(?:#{2,6}\s*(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)(?:\s*[:：\-—.\s].*)?|(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)\s*(?:[:：\-—].*|$))\s*$/i;
  const BEAT_PREFIX_RE =
    /^(?:chapter\s+\d+|第\s*[0-9一二三四五六七八九十百千]+\s*章)(?:\s*[:：\-—]\s*(.*)|\s+(.*)|\s*)?$/i;
  const BULLET_PREFIX_RE = /^\s*[-*•]\s+/;

  function normalizeOutlineText(text) {
    return String(text ?? "")
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n")
      .trim();
  }

  function normalizeLockedChapters(locked, chapterCount) {
    if (!Array.isArray(locked)) {
      return [];
    }
    const hasBound = chapterCount !== null && chapterCount !== undefined;
    const bound = hasBound
      ? Number.isInteger(chapterCount)
        ? chapterCount
        : typeof chapterCount === "number" && Number.isFinite(chapterCount)
          ? Math.floor(chapterCount)
          : 0
      : Infinity;

    if (bound <= 0) {
      return [];
    }

    const unique = new Set();
    for (let i = 0; i < locked.length; i += 1) {
      const item = locked[i];
      if (typeof item === "boolean" || !Number.isInteger(item)) {
        continue;
      }
      if (item >= 0 && item < bound) {
        unique.add(item);
      }
    }
    return Array.from(unique).sort((a, b) => a - b);
  }

  function isChapterLocked(locked, index) {
    if (typeof index === "boolean" || !Number.isInteger(index) || index < 0) {
      return false;
    }
    return normalizeLockedChapters(locked).includes(index);
  }

  function hasChapterPreviousVersion(previousVersions, index) {
    if (
      !previousVersions ||
      typeof previousVersions !== "object" ||
      Array.isArray(previousVersions)
    ) {
      return false;
    }
    if (typeof index === "boolean" || !Number.isInteger(index) || index < 0) {
      return false;
    }
    const entry = previousVersions[String(index)];
    return Boolean(
      entry &&
      typeof entry === "object" &&
      typeof entry.text === "string" &&
      entry.text.trim().length > 0,
    );
  }

  function extractChapterBeatsScope(normalizedText) {
    const lines = normalizedText.split("\n");
    let startIdx = -1;
    for (let i = 0; i < lines.length; i += 1) {
      if (CHAPTER_BEATS_SECTION_RE.test(lines[i])) {
        startIdx = i;
        break;
      }
    }
    if (startIdx === -1) {
      return {
        hasBeatsSection: false,
        preamble: "",
        body: normalizedText,
        suffix: "",
      };
    }
    let endIdx = lines.length;
    for (let i = startIdx + 1; i < lines.length; i += 1) {
      if (MAJOR_HEADING_RE.test(lines[i])) {
        endIdx = i;
        break;
      }
    }
    const preamble = lines.slice(0, startIdx).join("\n").trimEnd();
    const body = lines.slice(startIdx + 1, endIdx).join("\n").trim();
    const suffix = lines.slice(endIdx).join("\n").trim();
    return {
      hasBeatsSection: true,
      preamble,
      body,
      suffix,
    };
  }

  function parseOutlineBeats(plotOutlineText, targetChapters = null) {
    const normalized = normalizeOutlineText(plotOutlineText);
    if (!normalized) {
      return [];
    }
    const { body } = extractChapterBeatsScope(normalized);
    if (!body) {
      return [];
    }
    const lines = body.split("\n");
    const beats = [];
    let current = [];

    for (let i = 0; i < lines.length; i += 1) {
      const stripped = lines[i].trim();
      if (!stripped) {
        continue;
      }
      if (OUTLINE_BEAT_HEADING_RE.test(stripped)) {
        if (current.length > 0) {
          beats.push(current.join("\n"));
          current = [];
        }
        const headingText = stripped.replace(/^#{1,6}\s*/, "").trim();
        if (headingText) {
          current.push(headingText);
        }
      } else if (current.length > 0) {
        const itemText = stripped.replace(BULLET_PREFIX_RE, "").trim();
        if (itemText) {
          current.push(itemText);
        }
      }
    }
    if (current.length > 0) {
      beats.push(current.join("\n"));
    }

    if (
      targetChapters !== null &&
      targetChapters !== undefined &&
      typeof targetChapters !== "boolean" &&
      Number.isInteger(targetChapters) &&
      targetChapters > 0
    ) {
      return beats.slice(0, targetChapters);
    }
    return beats;
  }

  function renderOutlineFromBeats(plotOutlineText, beats) {
    const normalizedOutline = normalizeOutlineText(plotOutlineText);
    const cleanBeats = Array.isArray(beats)
      ? beats.map((b) => normalizeOutlineText(b)).filter(Boolean)
      : [];

    if (cleanBeats.length === 0) {
      return normalizedOutline;
    }

    let preamble = "";
    let suffix = "";
    if (normalizedOutline) {
      const scope = extractChapterBeatsScope(normalizedOutline);
      if (scope.hasBeatsSection) {
        preamble = scope.preamble.trim();
        suffix = scope.suffix.trim();
      } else {
        const lines = normalizedOutline.split("\n");
        let firstBeatLine = -1;
        for (let i = 0; i < lines.length; i += 1) {
          if (OUTLINE_BEAT_HEADING_RE.test(lines[i].trim())) {
            firstBeatLine = i;
            break;
          }
        }
        preamble =
          firstBeatLine === -1
            ? normalizedOutline
            : lines.slice(0, firstBeatLine).join("\n").trim();
      }
    }

    const renderedBeats = cleanBeats.map((beat, index) => {
      const rawLines = beat
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      const firstLine = rawLines[0];
      const chapterNum = index + 1;

      if (BULLET_PREFIX_RE.test(firstLine)) {
        const bulletLines = rawLines
          .map((line) => line.replace(BULLET_PREFIX_RE, "").trim())
          .filter(Boolean)
          .map((line) => `- ${line}`);
        return [`### Chapter ${chapterNum}`, ...bulletLines].join("\n");
      }

      const withoutHashes = firstLine.replace(/^#{1,6}\s*/, "").trim();
      const prefixMatch = BEAT_PREFIX_RE.exec(withoutHashes);
      let heading;
      if (prefixMatch) {
        const title = (prefixMatch[1] || prefixMatch[2] || "").trim();
        heading = title
          ? `### Chapter ${chapterNum}: ${title}`
          : `### Chapter ${chapterNum}`;
      } else {
        heading = `### Chapter ${chapterNum}: ${withoutHashes}`;
      }

      const restLines = rawLines
        .slice(1)
        .map((line) => line.replace(BULLET_PREFIX_RE, "").trim())
        .filter(Boolean)
        .map((line) => `- ${line}`);
      return [heading, ...restLines].join("\n");
    });

    const beatsSection = `## Chapter Beats\n\n${renderedBeats.join("\n\n")}`;
    return [preamble, beatsSection, suffix].filter(Boolean).join("\n\n");
  }

  function splitDiffLines(text) {
    const normalized = String(text ?? "").replace(/\r\n/g, "\n");
    if (normalized === "") {
      return [];
    }
    return normalized.split("\n");
  }

  function computePrefixSuffixFallbackDiff(beforeLines, afterLines) {
    const m = beforeLines.length;
    const n = afterLines.length;
    let prefix = 0;
    while (prefix < m && prefix < n && beforeLines[prefix] === afterLines[prefix]) {
      prefix += 1;
    }
    let suffix = 0;
    while (
      suffix < m - prefix &&
      suffix < n - prefix &&
      beforeLines[m - 1 - suffix] === afterLines[n - 1 - suffix]
    ) {
      suffix += 1;
    }

    const lines = [];
    for (let i = 0; i < prefix; i += 1) {
      lines.push({ type: "equal", text: beforeLines[i] });
    }
    for (let i = prefix; i < m - suffix; i += 1) {
      lines.push({ type: "remove", text: beforeLines[i] });
    }
    for (let j = prefix; j < n - suffix; j += 1) {
      lines.push({ type: "add", text: afterLines[j] });
    }
    for (let i = m - suffix; i < m; i += 1) {
      lines.push({ type: "equal", text: beforeLines[i] });
    }
    return { lines, truncated: true };
  }

  function computeLineDiff(beforeText, afterText, options) {
    const beforeLines = splitDiffLines(beforeText);
    const afterLines = splitDiffLines(afterText);
    const m = beforeLines.length;
    const n = afterLines.length;

    const opts = options && typeof options === "object" ? options : {};
    const maxCells =
      typeof opts.maxCells === "number" && Number.isFinite(opts.maxCells) && opts.maxCells >= 0
        ? opts.maxCells
        : 250000;

    if (m * n > maxCells) {
      return computePrefixSuffixFallbackDiff(beforeLines, afterLines);
    }

    const stride = n + 1;
    const dp = new Int32Array((m + 1) * stride);
    for (let i = m - 1; i >= 0; i -= 1) {
      const rowOffset = i * stride;
      const nextRowOffset = (i + 1) * stride;
      const bLine = beforeLines[i];
      for (let j = n - 1; j >= 0; j -= 1) {
        if (bLine === afterLines[j]) {
          dp[rowOffset + j] = 1 + dp[nextRowOffset + j + 1];
        } else {
          const down = dp[nextRowOffset + j];
          const right = dp[rowOffset + j + 1];
          dp[rowOffset + j] = down >= right ? down : right;
        }
      }
    }

    const lines = [];
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (beforeLines[i] === afterLines[j]) {
        lines.push({ type: "equal", text: beforeLines[i] });
        i += 1;
        j += 1;
      } else if (dp[(i + 1) * stride + j] >= dp[i * stride + j + 1]) {
        lines.push({ type: "remove", text: beforeLines[i] });
        i += 1;
      } else {
        lines.push({ type: "add", text: afterLines[j] });
        j += 1;
      }
    }
    while (i < m) {
      lines.push({ type: "remove", text: beforeLines[i] });
      i += 1;
    }
    while (j < n) {
      lines.push({ type: "add", text: afterLines[j] });
      j += 1;
    }

    return { lines, truncated: false };
  }

  function createRewriteState() {
    return {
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
    };
  }

  function beginRewriteRequest(rewriteState, params) {
    const base =
      rewriteState && typeof rewriteState === "object"
        ? rewriteState
        : createRewriteState();
    const input = params && typeof params === "object" ? params : {};
    const nextSeq = (Number.isInteger(base.requestSeq) ? base.requestSeq : 0) + 1;

    return {
      requestSeq: nextSeq,
      pendingRequestId: nextSeq,
      status: "loading",
      storyId: input.storyId != null ? String(input.storyId) : null,
      chapterIndex: Number.isInteger(input.chapterIndex) ? input.chapterIndex : null,
      baseUpdatedAt: input.baseUpdatedAt != null ? String(input.baseUpdatedAt) : null,
      instruction: String(input.instruction ?? ""),
      originalText: "",
      rewrittenText: "",
      changesSummary: "",
      chapterSummary: "",
      affectsLaterChapters: false,
      laterChapterCount: 0,
      error: "",
    };
  }

  function resolveRewritePreview(rewriteState, requestSeq, payload) {
    const base =
      rewriteState && typeof rewriteState === "object"
        ? rewriteState
        : createRewriteState();

    if (
      base.pendingRequestId === null ||
      requestSeq !== base.pendingRequestId ||
      requestSeq !== base.requestSeq
    ) {
      return { ...base };
    }

    const p = payload && typeof payload === "object" ? payload : {};
    const rawCount = p.laterChapterCount ?? p.later_chapter_count ?? 0;
    const parsedCount = Number.isInteger(rawCount)
      ? Math.max(0, rawCount)
      : Number.isFinite(Number(rawCount))
        ? Math.max(0, Math.floor(Number(rawCount)))
        : 0;
    const nextBaseUpdatedAt = p.baseUpdatedAt ?? p.base_updated_at ?? p.updated_at;

    return {
      ...base,
      pendingRequestId: null,
      status: "ready",
      baseUpdatedAt:
        nextBaseUpdatedAt !== undefined
          ? nextBaseUpdatedAt != null
            ? String(nextBaseUpdatedAt)
            : null
          : base.baseUpdatedAt,
      originalText: String(p.originalText ?? p.original_text ?? ""),
      rewrittenText: String(p.rewrittenText ?? p.rewritten_text ?? ""),
      changesSummary: String(p.changesSummary ?? p.changes_summary ?? ""),
      chapterSummary: String(p.chapterSummary ?? p.chapter_summary ?? ""),
      affectsLaterChapters: Boolean(p.affectsLaterChapters ?? p.affects_later_chapters),
      laterChapterCount: parsedCount,
      error: "",
    };
  }

  function rejectRewritePreview(rewriteState, requestSeq, errorMessage) {
    const base =
      rewriteState && typeof rewriteState === "object"
        ? rewriteState
        : createRewriteState();

    if (
      base.pendingRequestId === null ||
      requestSeq !== base.pendingRequestId ||
      requestSeq !== base.requestSeq
    ) {
      return { ...base };
    }

    return {
      ...base,
      pendingRequestId: null,
      status: "error",
      error: String(errorMessage || "重写预览失败"),
    };
  }

  function clearRewritePreview(rewriteState) {
    const base =
      rewriteState && typeof rewriteState === "object"
        ? rewriteState
        : createRewriteState();
    const keepSeq = Number.isInteger(base.requestSeq) ? base.requestSeq : 0;
    return {
      ...createRewriteState(),
      requestSeq: keepSeq,
    };
  }

  const api = {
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
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  globalScope.StoryAgentsStudioState = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
