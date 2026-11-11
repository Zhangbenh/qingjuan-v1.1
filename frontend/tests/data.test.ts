import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, demoControls, subscribeChanges } from "../src/data/api";
import { fullScore } from "../src/domain/types";
import { closeDatabase } from "../src/data/db";

beforeEach(async () => {
  demoControls.delayMs = 0;
  demoControls.failNextWrite = false;
  await api.reset();
});
afterEach(() => vi.restoreAllMocks());

describe("本机模拟数据契约", () => {
  it("提供五种题型、两班、100 分与非 100 分样卷", async () => {
    expect(new Set((await api.listQuestions()).map((q) => q.type)).size).toBe(
      5,
    );
    expect(await api.listClasses()).toHaveLength(2);
    expect((await api.listPapers()).map(fullScore)).toEqual([100, 60]);
  });
  it("返回独立副本，修改题库不会修改组卷或任务快照", async () => {
    const question = (await api.listQuestions())[0]!;
    const original = question.stem;
    question.stem = "已经修改的题库题干";
    await api.saveQuestion(question);
    expect((await api.getPaper("paper-100")).items[0]!.stem).toBe(original);
    const paper = await api.getPaper("paper-100");
    paper.title = "新名称";
    paper.items[0]!.stem = "试卷内修改";
    await api.savePaper(paper);
    expect((await api.getTask("task-open")).paper.items[0]!.stem).toBe(
      original,
    );
    const task = await api.getTask("task-open");
    task.roster.length = 0;
    expect((await api.getTask("task-open")).roster).toHaveLength(12);
  });
  it("发布固定学生与试卷快照，同一模板发布任务互相隔离", async () => {
    const input = {
      title: "新发布",
      instructions: "测试说明",
      paperId: "paper-100",
      classIds: ["class-1"],
    };
    const one = await api.publishTask(input);
    const two = await api.publishTask(input);
    expect(one.id).not.toBe(two.id);
    await api.saveStudent({
      id: "student-new",
      name: "新增学生",
      number: "2099999",
      classId: "class-1",
    });
    expect((await api.getTask(one.id)).roster).toHaveLength(6);
    await api.saveAnswers(one.id, "student-1", {
      [one.paper.items[0]!.id]: "B",
    });
    expect(
      (await api.getStudentTask(two.id, "student-1")).attempt,
    ).toBeUndefined();
  });
  it("并发开始作答仍只有一份记录", async () => {
    const [one, two] = await Promise.all([
      api.startAttempt("task-open", "student-5"),
      api.startAttempt("task-open", "student-5"),
    ]);
    expect(one.id).toBe(two.id);
    expect(
      (await api.getCollection("task-open")).filter(
        (r) => r.student.id === "student-5" && r.attempt,
      ),
    ).toHaveLength(1);
  });
  it("学生数据不包含参考答案、评分标准、其他学生作答或名单", async () => {
    const task = await api.getStudentTask("task-open", "student-2");
    expect(task.attempt?.studentId).toBe("student-2");
    expect(task).not.toHaveProperty("roster");
    expect(task.questions[0]).not.toHaveProperty("reference");
    expect(task.questions[0]).not.toHaveProperty("rubric");
    expect(task.questions[0]).not.toHaveProperty("tags");
    await expect(
      api.getStudentTask("task-closed", "student-7"),
    ).rejects.toThrow("没有分配");
  });
  it("学生身份展示只读取本人资料副本，无效身份明确报错", async () => {
    const profile = await api.getStudentProfile("student-4");
    expect(profile).toEqual({
      id: "student-4",
      name: "李一诺",
      number: "2026004",
      classId: "class-1",
    });
    expect(Array.isArray(profile)).toBe(false);
    expect(Object.keys(profile).sort()).toEqual([
      "classId",
      "id",
      "name",
      "number",
    ]);
    profile.name = "仅修改调用者副本";
    expect((await api.getStudentProfile("student-4")).name).toBe("李一诺");
    await expect(api.getStudentProfile("not-a-student")).rejects.toThrow(
      "重新选择身份",
    );
  });
  it("保存失败不写入，后续重试成功", async () => {
    const task = await api.getStudentTask("task-open", "student-5");
    const id = task.questions[0]!.id;
    demoControls.failNextWrite = true;
    await expect(
      api.saveAnswers(task.id, "student-5", { [id]: "A" }),
    ).rejects.toThrow("模拟保存失败");
    expect(
      (await api.getStudentTask(task.id, "student-5")).attempt,
    ).toBeUndefined();
    await api.saveAnswers(task.id, "student-5", { [id]: "A" });
    expect(
      (await api.getStudentTask(task.id, "student-5")).attempt?.answers[id],
    ).toBe("A");
  });
  it("任务结束保留已存草稿并拒绝继续写入或交卷", async () => {
    const previous = (await api.getStudentTask("task-open", "student-4"))
      .attempt!;
    await api.closeTask("task-open");
    await expect(api.saveAnswers("task-open", "student-4", {})).rejects.toThrow(
      "任务已结束",
    );
    await expect(api.submitAttempt("task-open", "student-4")).rejects.toThrow(
      "任务已结束",
    );
    expect(
      (await api.getStudentTask("task-open", "student-4")).attempt?.answers,
    ).toEqual(previous.answers);
  });
  it("提交幂等，客观题完全匹配，人工题待阅", async () => {
    const task = await api.getStudentTask("task-open", "student-5");
    const single = task.questions.find((q) => q.type === "single")!,
      multiple = task.questions.find((q) => q.type === "multiple")!,
      judge = task.questions.find((q) => q.type === "judge")!;
    await api.saveAnswers(task.id, "student-5", {
      [single.id]: "A",
      [multiple.id]: ["C", "A"],
      [judge.id]: "true",
    });
    const first = await api.submitAttempt(task.id, "student-5");
    const second = await api.submitAttempt(task.id, "student-5");
    expect(first.id).toBe(second.id);
    expect(first.submittedAt).toBe(second.submittedAt);
    const entries = (await api.getGradeEntries(task.id)).filter(
      (v) => v.student.id === "student-5",
    );
    expect(entries.filter((v) => v.grade)).toHaveLength(6);
    expect(
      entries.find((v) => v.question.id === multiple.id)?.grade?.score,
    ).toBe(multiple.score);
    expect(
      entries
        .filter((v) => ["blank", "essay"].includes(v.question.type))
        .every((v) => !v.grade),
    ).toBe(true);
    await expect(api.saveAnswers(task.id, "student-5", {})).rejects.toThrow(
      "已经提交",
    );
  });
  it("评分草稿不改变统计，保存确认评分才消除待阅项", async () => {
    const before = await api.getAnalysis("task-open");
    const entry = (await api.getGradeEntries("task-open")).find(
      (v) => v.student.id === "student-2" && !v.grade,
    )!;
    await api.saveGradeDraft({
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: 7,
      comment: "草稿",
    });
    expect((await api.getAnalysis("task-open")).stats).toEqual(before.stats);
    expect(
      (await api.getGradeEntries("task-open")).find(
        (v) =>
          v.attempt.id === entry.attempt.id &&
          v.question.id === entry.question.id,
      )?.draft?.comment,
    ).toBe("草稿");
    const pendingBefore = (await api.getGradeEntries("task-open")).filter(
      (v) => !v.grade,
    ).length;
    await api.saveGrade({
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: 7,
      comment: "确认",
    });
    const after = await api.getGradeEntries("task-open");
    expect(after.filter((v) => !v.grade)).toHaveLength(pendingBefore - 1);
    expect(
      after.find(
        (v) =>
          v.attempt.id === entry.attempt.id &&
          v.question.id === entry.question.id,
      )?.draft,
    ).toBeUndefined();
  });
  it("无效评分与错误对象被拒绝，不误存给其他学生", async () => {
    const entry = (await api.getGradeEntries("task-open")).find(
      (v) => v.student.id === "student-2" && !v.grade,
    )!;
    await expect(
      api.saveGrade({
        attemptId: entry.attempt.id,
        questionId: entry.question.id,
        score: 999,
        comment: "",
      }),
    ).rejects.toThrow("得分需要");
    await expect(
      api.saveGrade({
        attemptId: entry.attempt.id,
        questionId: "wrong-question",
        score: 1,
        comment: "",
      }),
    ).rejects.toThrow("不属于");
    const draft = await api.startAttempt("task-open", "student-5");
    await expect(
      api.saveGrade({
        attemptId: draft.id,
        questionId: entry.question.id,
        score: 1,
        comment: "",
      }),
    ).rejects.toThrow("已经提交");
  });
  it("待阅不是零分，统计仅包含完整已阅作答，班级过滤一致", async () => {
    const report = await api.getAnalysis("task-open");
    expect(report.stats).toMatchObject({
      expected: 12,
      submitted: 5,
      pending: 2,
      graded: 3,
      average: 56.67,
      fullScore: 100,
      min: 0,
      max: 90,
    });
    expect(
      report.rows.find((v) => v.student.id === "student-2")?.totalScore,
    ).toBeNull();
    expect(
      report.rows.find((v) => v.student.id === "student-3")?.totalScore,
    ).toBe(0);
    expect(report.distribution.reduce((s, v) => s + v.count, 0)).toBe(
      report.stats.graded,
    );
    const classOne = await api.getAnalysis("task-open", "class-1");
    expect(classOne.stats).toMatchObject({
      expected: 6,
      submitted: 3,
      graded: 2,
      pending: 1,
      average: 45,
    });
    expect(classOne.rows.every((v) => v.student.classId === "class-1")).toBe(
      true,
    );
    const small = await api.getAnalysis("task-closed");
    expect(small.stats.fullScore).toBe(60);
    expect(small.distribution[4]!.label).toBe("48–60 分");
  });
  it("选项统计仅用于客观题，包含零频选项；比率使用 0 至 100 的百分数", async () => {
    const report = await api.getAnalysis("task-open");
    const single = report.questions.find(
      (v) => v.question.sourceId === "q-single-1",
    )!;
    expect(single.optionCounts).toEqual({ A: 4, B: 0, C: 0, D: 0 });
    expect(single.rate).toBe(80);
    expect(single.correctRate).toBe(80);
    const multiple = report.questions.find(
      (v) => v.question.sourceId === "q-multiple-1",
    )!;
    expect(multiple.optionCounts).toEqual({ A: 4, B: 0, C: 4, D: 0 });
    expect(
      report.questions.find((v) => v.question.sourceId === "q-judge-1")!
        .optionCounts,
    ).toEqual({ true: 4, false: 0 });
    const blank = report.questions.find(
      (v) => v.question.sourceId === "q-blank-1",
    )!;
    expect(blank.optionCounts).toEqual({});
    expect(blank.rate).toBe(46.67);
    expect(blank.correctRate).toBeNull();
    expect(
      report.questions
        .filter((v) => v.question.type === "essay")
        .every((v) => Object.keys(v.optionCounts).length === 0),
    ).toBe(true);
  });
  it("题干图片以 Blob 保存，重置后清理图片和用户修改", async () => {
    const blob = new Blob(["test image"], { type: "image/png" });
    const id = await api.saveMedia(blob);
    const saved = await api.getMedia(id);
    expect(saved?.type).toBe("image/png");
    expect(await saved?.text()).toBe("test image");
    await expect(
      api.saveMedia(new Blob(["svg"], { type: "image/svg+xml" })),
    ).rejects.toThrow("仅支持");
    await expect(
      api.saveMedia(
        new Blob([new Uint8Array(5 * 1024 * 1024 + 1)], { type: "image/png" }),
      ),
    ).rejects.toThrow("5MB");
    await api.saveClass({ id: "new-class", name: "新班级", description: "" });
    await api.reset();
    expect(await api.getMedia(id)).toBeUndefined();
    expect(await api.listClasses()).toHaveLength(2);
  });
  it("字段校验拒绝重复学号、不正确答案形状及无效分值", async () => {
    await expect(
      api.saveStudent({
        id: "new",
        number: "2026001",
        name: "另一个学生",
        classId: "class-1",
      }),
    ).rejects.toThrow("学号");
    const task = await api.getStudentTask("task-open", "student-5");
    const multiple = task.questions.find((q) => q.type === "multiple")!;
    await expect(
      api.saveAnswers(task.id, "student-5", { [multiple.id]: "A,C" }),
    ).rejects.toThrow("多选题");
    const question = (await api.listQuestions())[0]!;
    await expect(
      api.saveQuestion({ ...question, defaultScore: 0 }),
    ).rejects.toThrow("分值");
    const choice = (await api.listQuestions()).find(
      (v) => v.type === "multiple",
    )!;
    await expect(
      api.saveQuestion({ ...choice, reference: ["A", "A"] }),
    ).rejects.toThrow("重复选项");
    const judge = (await api.listQuestions()).find((v) => v.type === "judge")!;
    await expect(
      api.saveQuestion({ ...judge, reference: ["true"] }),
    ).rejects.toThrow("判断题");
  });
  it("异步保存固定调用时输入，不随调用者后续修改而变化", async () => {
    demoControls.delayMs = 15;
    const question = (await api.listQuestions())[0]!;
    question.stem = "提交时题干";
    question.options[0]!.text = "提交时选项";
    const saving = api.saveQuestion(question);
    question.stem = "稍后编辑的题干";
    question.options[0]!.text = "稍后编辑的选项";
    const saved = await saving;
    expect(saved.stem).toBe("提交时题干");
    expect(saved.options[0]!.text).toBe("提交时选项");
    const task = await api.getStudentTask("task-open", "student-5"),
      id = task.questions[0]!.id;
    const answers = { [id]: "A" };
    const savingAnswers = api.saveAnswers(task.id, "student-5", answers);
    answers[id] = "B";
    expect((await savingAnswers).answers[id]).toBe("A");
  });
  it("较早的慢速草稿保存不会在确认评分后重新出现", async () => {
    const entry = (await api.getGradeEntries("task-open")).find(
      (v) => v.student.id === "student-2" && !v.grade,
    )!;
    demoControls.delayMs = 30;
    const draft = api.saveGradeDraft({
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: 2,
      comment: "较早草稿",
    });
    await new Promise((resolve) => setTimeout(resolve, 5));
    demoControls.delayMs = 0;
    const confirmed = api.saveGrade({
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: 8,
      comment: "最终评分",
    });
    await Promise.all([draft, confirmed]);
    const current = (await api.getGradeEntries("task-open")).find(
      (v) =>
        v.attempt.id === entry.attempt.id &&
        v.question.id === entry.question.id,
    )!;
    expect(current.grade?.score).toBe(8);
    expect(current.grade?.comment).toBe("最终评分");
    expect(current.draft).toBeUndefined();
  });
  it("草稿保存失败不会阻塞后续确认评分", async () => {
    const entry = (await api.getGradeEntries("task-open")).find(
      (v) => v.student.id === "student-2" && !v.grade,
    )!;
    demoControls.failNextWrite = true;
    const results = await Promise.allSettled([
      api.saveGradeDraft({
        attemptId: entry.attempt.id,
        questionId: entry.question.id,
        score: 2,
        comment: "草稿",
      }),
      api.saveGrade({
        attemptId: entry.attempt.id,
        questionId: entry.question.id,
        score: 6,
        comment: "确认",
      }),
    ]);
    expect(results.map((v) => v.status)).toEqual(["rejected", "fulfilled"]);
    expect(
      (await api.getGradeEntries("task-open")).find(
        (v) =>
          v.attempt.id === entry.attempt.id &&
          v.question.id === entry.question.id,
      )?.grade?.score,
    ).toBe(6);
  });
  it("空白人工题仍待阅，教师确认零分后才能计入完整成绩", async () => {
    await api.submitAttempt("task-open", "student-5");
    const before = await api.getCollection("task-open");
    expect(
      before.find((v) => v.student.id === "student-5")?.totalScore,
    ).toBeNull();
    const manual = (await api.getGradeEntries("task-open")).filter(
      (v) => v.student.id === "student-5" && !v.grade,
    );
    expect(manual).toHaveLength(4);
    expect(
      manual.every((v) => v.attempt.answers[v.question.id] === undefined),
    ).toBe(true);
    for (const entry of manual)
      await api.saveGrade({
        attemptId: entry.attempt.id,
        questionId: entry.question.id,
        score: 0,
        comment: "未作答，确认零分",
      });
    expect(
      (await api.getCollection("task-open")).find(
        (v) => v.student.id === "student-5",
      )?.totalScore,
    ).toBe(0);
    expect((await api.getAnalysis("task-open")).stats.graded).toBe(4);
  });
  it("移动学生班级不改变旧任务范围，新发布使用新名单", async () => {
    const student = (await api.listStudents()).find(
      (v) => v.id === "student-4",
    )!;
    await api.saveStudent({ ...student, classId: "class-2" });
    expect(
      (await api.getCollection("task-open", "class-1")).map(
        (v) => v.student.id,
      ),
    ).toContain(student.id);
    expect(
      (await api.getCollection("task-open", "class-2")).map(
        (v) => v.student.id,
      ),
    ).not.toContain(student.id);
    const task = await api.publishTask({
      title: "按新名单发布",
      instructions: "",
      paperId: "paper-100",
      classIds: ["class-1", "class-2", "class-1"],
    });
    expect(task.roster).toHaveLength(12);
    expect(task.classIds).toHaveLength(2);
    expect(task.roster.find((v) => v.id === student.id)?.classId).toBe(
      "class-2",
    );
  });
  it("真实存储写入异常中止事务，不保留部分修改", async () => {
    const failure = vi
      .spyOn(IDBObjectStore.prototype, "put")
      .mockImplementationOnce(() => {
        throw new DOMException("quota", "QuotaExceededError");
      });
    await expect(
      api.saveClass({
        id: "should-rollback",
        name: "不应保存",
        description: "",
      }),
    ).rejects.toThrow("本机存储空间");
    failure.mockRestore();
    expect(
      (await api.listClasses()).some((v) => v.id === "should-rollback"),
    ).toBe(false);
  });
  it("重置时图片清理失败会同时回滚记录和图片", async () => {
    const mediaId = await api.saveMedia(
      new Blob(["preserved"], { type: "image/png" }),
    );
    await api.saveClass({
      id: "preserved-class",
      name: "应保留的班级",
      description: "",
    });
    const failure = vi
      .spyOn(IDBObjectStore.prototype, "clear")
      .mockImplementationOnce(() => {
        throw new DOMException("failure", "UnknownError");
      });
    await expect(api.reset()).rejects.toThrow("原有记录仍然保留");
    failure.mockRestore();
    expect(
      (await api.listClasses()).some((v) => v.id === "preserved-class"),
    ).toBe(true);
    expect(await (await api.getMedia(mediaId))?.text()).toBe("preserved");
  });
  it("连接关闭重开后仍保留 Blob 和业务记录", async () => {
    const mediaId = await api.saveMedia(
      new Blob(["persisted across reopen"], { type: "image/webp" }),
    );
    await api.saveClass({
      id: "persisted-class",
      name: "持续保留",
      description: "",
    });
    await closeDatabase();
    expect(await (await api.getMedia(mediaId))?.text()).toBe(
      "persisted across reopen",
    );
    expect(
      (await api.listClasses()).some((v) => v.id === "persisted-class"),
    ).toBe(true);
  });
  it("重置取消此前仍在等待的评分和图片写入", async () => {
    const entry = (await api.getGradeEntries("task-open")).find(
      (v) => v.student.id === "student-2" && !v.grade,
    )!;
    demoControls.delayMs = 30;
    const draft = api.saveGradeDraft({
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: 2,
      comment: "过时草稿",
    });
    const image = api.saveMedia(new Blob(["stale"], { type: "image/png" }));
    const checkedDraft = expect(draft).rejects.toThrow("已经重置"),
      checkedImage = expect(image).rejects.toThrow("已经重置");
    await new Promise((resolve) => setTimeout(resolve, 5));
    demoControls.delayMs = 0;
    await api.reset();
    await Promise.all([checkedDraft, checkedImage]);
    expect(
      (await api.getGradeEntries("task-open")).find(
        (v) =>
          v.attempt.id === entry.attempt.id &&
          v.question.id === entry.question.id,
      )?.draft,
    ).toBeUndefined();
  });
  it("重置后旧的非样例作答标识不能继续写入评分", async () => {
    const submitted = await api.submitAttempt("task-open", "student-5");
    const task = await api.getTask("task-open");
    await api.reset();
    await expect(
      api.saveGrade({
        attemptId: submitted.id,
        questionId: task.paper.items[0]!.id,
        score: 0,
        comment: "旧页面",
      }),
    ).rejects.toThrow("已经提交");
  });
  it("视图订阅者异常不能把已经提交的保存报告为失败", async () => {
    const unsubscribe = subscribeChanges(() => {
      throw new Error("模拟页面观察者异常");
    });
    try {
      await expect(
        api.saveClass({
          id: "observer-class",
          name: "观察者测试班",
          description: "",
        }),
      ).resolves.toMatchObject({ id: "observer-class" });
      expect(
        (await api.listClasses()).some((v) => v.id === "observer-class"),
      ).toBe(true);
    } finally {
      unsubscribe();
    }
  });
});
