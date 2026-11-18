import { complete } from "./model";
import type { AnswerEntry } from "./memory";
import type { AnswerValue, StudentQuestion } from "./types";

export type AnswerProgress = "empty" | "partial" | "complete";
export type AnswerSaveState = "idle" | "dirty" | "saving" | "saved" | "error" | "unknown" | "conflict";

export const progressLabels: Record<AnswerProgress, string> = {
  empty: "未答", partial: "未完成", complete: "已答",
};
export const saveStateLabels: Record<AnswerSaveState, string> = {
  idle: "尚无修改", dirty: "等待保存", saving: "正在保存", saved: "已保存",
  error: "保存失败", unknown: "保存待核对", conflict: "答案冲突",
};

/** Answer content, rather than a visit or a server version, determines completion. */
export function answerProgress(question: StudentQuestion, value: AnswerValue): AnswerProgress {
  if (complete(question, value)) return "complete";
  const hasContent = Array.isArray(value) ? value.some(item => item.trim().length > 0) : value.trim().length > 0;
  return hasContent ? "partial" : "empty";
}

/** Saving and answering are separate dimensions, including an in-flight save. */
export function answerSaveState(entry: AnswerEntry | undefined): AnswerSaveState {
  if (!entry) return "idle";
  if (entry.conflict) return "conflict";
  if (entry.saving) return "saving";
  if (entry.unknown) return "unknown";
  if (entry.error) return "error";
  if (entry.revision !== entry.savedRevision) return "dirty";
  return entry.version > 0 ? "saved" : "idle";
}

export interface AutoAdvanceContext {
  question: StudentQuestion | undefined;
  value: AnswerValue;
  allowed: boolean;
  hasNext: boolean;
}

/** Only an unanswered single/judge question at the start of this visit may advance. */
export function createAnswerAutoAdvance(
  context: () => AutoAdvanceContext,
  advance: () => void,
  delay = 400,
) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let generation = 0;
  let questionId: string | undefined;
  let eligible = false;
  let alive = true;

  function cancel() {
    generation++;
    if (timer !== undefined) clearTimeout(timer);
    timer = undefined;
  }
  function enter() {
    cancel();
    const current = context();
    questionId = current.question?.paperItemId;
    eligible = !!current.question && ["single", "judge"].includes(current.question.questionType)
      && answerProgress(current.question, current.value) === "empty";
  }
  function changed() {
    cancel();
    const current = context();
    if (!alive || !eligible || !current.question || current.question.paperItemId !== questionId
      || !current.allowed || !current.hasNext || !complete(current.question, current.value)) return;
    const ticket = generation;
    timer = setTimeout(() => {
      timer = undefined;
      const latest = context();
      if (alive && ticket === generation && latest.question && latest.question.paperItemId === questionId
        && latest.allowed && latest.hasNext && complete(latest.question, latest.value)) advance();
    }, delay);
  }
  function dispose() { alive = false; cancel(); }
  return { enter, changed, cancel, dispose };
}
