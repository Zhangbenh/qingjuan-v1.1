import { describe, expect, it, vi, afterEach } from "vitest";
import { answerProgress, answerSaveState, createAnswerAutoAdvance, type AutoAdvanceContext } from "../src/live/student/answer-interaction";
import type { AnswerEntry } from "../src/live/student/memory";
import type { StudentQuestion } from "../src/live/student/types";
import { draft, sid } from "./student-support";
const question = (type: StudentQuestion["questionType"] = "single"): StudentQuestion => ({ ...draft().questions[1]!, questionType: type, blankCount: type === "blank" ? 2 : 0 });
const entry = (change: Partial<AnswerEntry> = {}): AnswerEntry => ({ value: "", saved: "", version: 0, answerId: null, revision: 0, savedRevision: 0, saving: false, unknown: false, error: "", conflict: null, sent: null, ...change });
afterEach(() => vi.useRealTimers());
describe("答题卡按真实内容区分进度与保存", () => {
  it("单选与判断的false分别正确表达已答", () => {
    expect(answerProgress(question(), "")).toBe("empty"); expect(answerProgress(question(), "A")).toBe("complete"); expect(answerProgress(question("judge"), "false")).toBe("complete");
  });
  it("多选清空后恢复未答", () => {
    expect(answerProgress(question("multiple"), ["A", "B"])).toBe("complete"); expect(answerProgress(question("multiple"), [])).toBe("empty");
  });
  it("填空区分未答、未完成、已答，纯空白不计入", () => {
    const q = question("blank"); expect(answerProgress(q, ["", "  "])).toBe("empty"); expect(answerProgress(q, ["水", " "])).toBe("partial"); expect(answerProgress(q, ["水", "温度"])).toBe("complete"); expect(answerProgress(q, ["", ""])).toBe("empty");
  });
  it("简答以非空白内容完成，单纯浏览不算作答", () => {
    expect(answerProgress(question("essay"), " \n ")).toBe("empty"); expect(answerProgress(question("essay"), "保持温度不变")).toBe("complete");
  });
  it("有服务端版本的空答案仍未答，不能用保存过替代作答过", () => {
    const e = entry({ version: 2, answerId: sid(8) }); expect(answerSaveState(e)).toBe("saved"); expect(answerProgress(question(), e.value)).toBe("empty");
  });
  it("未修改、待保存、在途保存和未知结果分别表示", () => {
    expect(answerSaveState(undefined)).toBe("idle"); expect(answerSaveState(entry())).toBe("idle"); expect(answerSaveState(entry({ revision: 1 }))).toBe("dirty"); expect(answerSaveState(entry({ revision: 1, unknown: true, saving: true }))).toBe("saving"); expect(answerSaveState(entry({ revision: 1, unknown: true }))).toBe("unknown");
  });
  it("失败与冲突不会被旧保存版本掩盖", () => {
    expect(answerSaveState(entry({ version: 3, error: "保存失败" }))).toBe("error"); expect(answerSaveState(entry({ version: 3, conflict: { paperItemId: sid(4), answerId: sid(5), version: 4, answerContent: "B" } }))).toBe("conflict");
  });
  it("未知结果伴随提示文字时仍标待核对，不误报成确定保存失败", () => {
    expect(answerSaveState(entry({ unknown: true, error: "保存结果尚未确认，请核对" }))).toBe("unknown");
    expect(answerSaveState(entry({ unknown: true, saving: true, error: "上次结果待确认" }))).toBe("saving");
  });
});
describe("首次未答的单选判断自动前进", () => {
  function setup(change: Partial<AutoAdvanceContext> = {}) {
    vi.useFakeTimers(); const state: AutoAdvanceContext = { question: question(), value: "", allowed: true, hasNext: true, ...change }; const advance = vi.fn(); const controller = createAnswerAutoAdvance(() => state, advance); controller.enter(); return { state, advance, controller };
  }
  it("保留400毫秒选中效果再自动前进", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); vi.advanceTimersByTime(399); expect(advance).not.toHaveBeenCalled(); vi.advanceTimersByTime(1); expect(advance).toHaveBeenCalledTimes(1);
  });
  it("判断false同样自动前进", () => {
    const { state, advance, controller } = setup({ question: question("judge") }); state.value = "false"; controller.changed(); vi.advanceTimersByTime(400); expect(advance).toHaveBeenCalledTimes(1);
  });
  it("快速改选重置倒计时，以最后选择为准", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); vi.advanceTimersByTime(350); state.value = "B"; controller.changed(); vi.advanceTimersByTime(399); expect(advance).not.toHaveBeenCalled(); vi.advanceTimersByTime(1); expect(advance).toHaveBeenCalledTimes(1); expect(state.value).toBe("B");
  });
  it("回看已有答案再改选仍停留本题", () => {
    const { state, advance, controller } = setup({ value: "A" }); state.value = "B"; controller.changed(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
  it.each(["multiple", "blank", "essay"] as const)("%s不猜测完成时机", type => {
    const { state, advance, controller } = setup({ question: question(type), value: type === "essay" ? "" : [] }); state.value = type === "essay" ? "原因" : type === "blank" ? ["水", "温度"] : ["A", "B"]; controller.changed(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
  it("最后一题不自动前进或提交", () => {
    const { state, advance, controller } = setup({ hasNext: false }); state.value = "A"; controller.changed(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
  it("手动切题或取消立即作废旧定时器", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); controller.cancel(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
  it("进入另一题后旧定时器失效，新题可独立自动前进", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); state.question = { ...question(), paperItemId: sid(99) }; state.value = ""; controller.enter(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled(); state.value = "B"; controller.changed(); vi.advanceTimersByTime(400); expect(advance).toHaveBeenCalledTimes(1);
  });
  it("截止、核验、交卷检查等禁止状态在触发时重新判断", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); state.allowed = false; vi.advanceTimersByTime(400); expect(advance).not.toHaveBeenCalled(); state.allowed = true; vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
  it("对象变化后尚未建立新访问也拒绝旧跳转", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); state.question = { ...question(), paperItemId: sid(88) }; vi.advanceTimersByTime(400); expect(advance).not.toHaveBeenCalled();
  });
  it("销毁后不恢复自动前进", () => {
    const { state, advance, controller } = setup(); state.value = "A"; controller.changed(); controller.dispose(); controller.enter(); controller.changed(); vi.advanceTimersByTime(1000); expect(advance).not.toHaveBeenCalled();
  });
});
