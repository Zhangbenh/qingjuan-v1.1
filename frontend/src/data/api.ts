import type { FrontendApi } from "./contracts";
import type {
  Answer,
  Attempt,
  DemoState,
  Grade,
  GradeDraft,
  Paper,
  PaperItem,
  Question,
  StudentTask,
  Task,
} from "../domain/types";
import { fullScore, uid } from "../domain/types";
import { analyze, collectionFor } from "./analysis";
import {
  mutateState,
  putMedia,
  readMedia,
  readState,
  resetDatabase,
} from "./db";

/** Development-only controls. No transport or backend behavior is implied. */
export const demoControls = { delayMs: 160, failNextWrite: false };
let generation = 0;
const listeners = new Set<() => void>();
const channel =
  typeof window !== "undefined" && typeof BroadcastChannel !== "undefined"
    ? new BroadcastChannel("qingjuan-demo-changes")
    : undefined;
function notifySubscribers() {
  for (const fn of listeners) {
    try {
      fn();
    } catch {
      /* A view observer cannot turn a committed save into a rejected operation. */
    }
  }
}
channel?.addEventListener("message", (event) => {
  if (event.data?.type === "reset") generation++;
  notifySubscribers();
});
export function subscribeChanges(callback: () => void) {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
}
function notify(type: "changed" | "reset" = "changed") {
  notifySubscribers();
  channel?.postMessage({ type });
}
const wait = () =>
  new Promise<void>((resolve) =>
    setTimeout(resolve, Math.max(0, demoControls.delayMs)),
  );
async function beforeWrite() {
  await wait();
  if (demoControls.failNextWrite) {
    demoControls.failNextWrite = false;
    throw new Error("模拟保存失败：当前输入仍保留，请重试。");
  }
}
async function read<T>(get: (state: DemoState) => T): Promise<T> {
  await wait();
  return structuredClone(get(await readState()));
}
async function write<T>(change: (state: DemoState) => T): Promise<T> {
  const startedGeneration = generation;
  await beforeWrite();
  if (startedGeneration !== generation)
    throw new Error("演示数据已经重置，请重新读取后再操作。");
  let changed = false;
  const result = await mutateState((state) => {
    const previous = JSON.stringify(state);
    const output = change(state);
    changed = JSON.stringify(state) !== previous;
    return output;
  });
  if (changed) notify();
  return result;
}
// Draft autosaves and explicit confirmations for the same answer preserve invocation order.
// This prevents a delayed older autosave from recreating a draft after confirmation.
const gradeQueues = new Map<string, Promise<void>>();
function queueGrade<T>(
  attemptId: string,
  questionId: string,
  operation: () => Promise<T>,
): Promise<T> {
  const key = `${attemptId}:${questionId}`,
    startedGeneration = generation;
  const previous = gradeQueues.get(key) ?? Promise.resolve();
  const result = previous
    .catch(() => undefined)
    .then(() => {
      if (startedGeneration !== generation)
        throw new Error("演示数据已经重置，请重新读取后再操作。");
      return operation();
    });
  const finished = result.then(
    () => undefined,
    () => undefined,
  );
  gradeQueues.set(key, finished);
  void finished.then(() => {
    if (gradeQueues.get(key) === finished) gradeQueues.delete(key);
  });
  return result;
}
const now = () => new Date().toISOString();
const required = (text: string, message: string) => {
  if (!text?.trim()) throw new Error(message);
};
function findTask(state: DemoState, id: string): Task {
  const task = state.tasks.find((t) => t.id === id);
  if (!task) throw new Error("未找到这次试卷任务。");
  return task;
}
function authorizedTask(
  state: DemoState,
  taskId: string,
  studentId: string,
): Task {
  const task = findTask(state, taskId);
  if (!task.roster.some((s) => s.id === studentId))
    throw new Error("这份试卷没有分配给当前学生。");
  return task;
}
function findPaper(state: DemoState, id: string): Paper {
  const paper = state.papers.find((p) => p.id === id);
  if (!paper) throw new Error("未找到这份试卷。");
  return paper;
}
function upsert<T extends { id: string }>(list: T[], value: T) {
  const index = list.findIndex((v) => v.id === value.id);
  if (index < 0) list.push(structuredClone(value));
  else list[index] = structuredClone(value);
}
function validateQuestion(q: Question) {
  required(q.stem, "请填写题目内容。");
  if (!["single", "multiple", "judge", "blank", "essay"].includes(q.type))
    throw new Error("不支持这种题型。");
  if (!Number.isFinite(q.defaultScore) || q.defaultScore <= 0)
    throw new Error("题目默认分值必须大于零。");
  if (q.mediaIds.length > 4) throw new Error("每道题最多添加四张图片。");
  if (q.type === "single" || q.type === "multiple") {
    if (q.options.length < 2 || q.options.some((o) => !o.text.trim() || !o.id))
      throw new Error("选择题至少需要两个完整选项。");
    if (new Set(q.options.map((o) => o.id)).size !== q.options.length)
      throw new Error("选项标识不能重复。");
    const refs = Array.isArray(q.reference) ? q.reference : [q.reference];
    if (!refs.length || refs.some((a) => !q.options.some((o) => o.id === a)))
      throw new Error("请选择有效的参考答案。");
    if (new Set(refs).size !== refs.length)
      throw new Error("参考答案不能包含重复选项。");
    if (q.type === "single" && typeof q.reference !== "string")
      throw new Error("单选题只能设置一个参考答案。");
    if (q.type === "multiple" && !Array.isArray(q.reference))
      throw new Error("多选题参考答案需要使用选项集合。");
  }
  if (
    q.type === "judge" &&
    (typeof q.reference !== "string" ||
      !["true", "false"].includes(q.reference))
  )
    throw new Error("请设置判断题的参考答案。");
  if (
    q.type === "blank" &&
    (!Number.isInteger(q.blanks) ||
      q.blanks < 1 ||
      !Array.isArray(q.reference) ||
      q.reference.length !== q.blanks ||
      q.reference.some((v) => typeof v !== "string" || !v.trim()))
  )
    throw new Error("填空数量与有效参考答案数量需要一致。");
  if (
    q.type === "essay" &&
    (typeof q.reference !== "string" || !q.reference.trim())
  )
    throw new Error("简答题参考答案需要填写文字。");
}
function validatePaper(paper: Paper) {
  required(paper.title, "请填写试卷名称。");
  if (!paper.items.length) throw new Error("请先为试卷添加题目。");
  if (new Set(paper.items.map((q) => q.id)).size !== paper.items.length)
    throw new Error("卷内题目标识不能重复。");
  for (const item of paper.items) {
    validateQuestion(item);
    if (!Number.isFinite(item.score) || item.score <= 0)
      throw new Error("每道题的分值必须大于零。");
  }
}
function studentProjection(
  state: DemoState,
  task: Task,
  studentId: string,
): StudentTask {
  return {
    id: task.id,
    title: task.title,
    instructions: task.instructions,
    status: task.status,
    publishedAt: task.publishedAt,
    fullScore: fullScore(task.paper),
    questions: task.paper.items.map((q) => ({
      id: q.id,
      type: q.type,
      stem: q.stem,
      options: structuredClone(q.options),
      blanks: q.blanks,
      mediaIds: [...q.mediaIds],
      score: q.score,
    })),
    attempt: state.attempts.find(
      (a) => a.taskId === task.id && a.studentId === studentId,
    ),
  };
}
function newAttempt(taskId: string, studentId: string): Attempt {
  return {
    id: uid("attempt"),
    taskId,
    studentId,
    answers: {},
    status: "draft",
    startedAt: now(),
    savedAt: now(),
  };
}
function validateAnswers(task: Task, answers: Record<string, Answer>) {
  for (const [questionId, answer] of Object.entries(answers)) {
    const question = task.paper.items.find((q) => q.id === questionId);
    if (!question) throw new Error("答案中包含不属于本次试卷的题目。");
    const array = Array.isArray(answer);
    if (
      array
        ? answer.some((a) => typeof a !== "string")
        : typeof answer !== "string"
    )
      throw new Error("答案格式不正确。");
    if (question.type === "multiple") {
      if (
        !array ||
        answer.some((v) => !question.options.some((o) => o.id === v)) ||
        new Set(answer).size !== answer.length
      )
        throw new Error("多选题答案包含无效或重复选项。");
    } else if (question.type === "blank") {
      if (!array || answer.length !== question.blanks)
        throw new Error("填空题答案数量不正确。");
    } else {
      if (array) throw new Error("这道题需要一个文字答案。");
      if (
        question.type === "single" &&
        answer &&
        !question.options.some((o) => o.id === answer)
      )
        throw new Error("单选题答案包含无效选项。");
      if (
        question.type === "judge" &&
        answer &&
        !["true", "false"].includes(answer)
      )
        throw new Error("判断题答案格式不正确。");
    }
  }
}
function exactAnswer(question: PaperItem, answer: Answer | undefined) {
  if (question.type === "multiple")
    return (
      Array.isArray(answer) &&
      Array.isArray(question.reference) &&
      answer.length === question.reference.length &&
      [...answer]
        .sort()
        .every((v, i) => v === [...question.reference].sort()[i])
    );
  return typeof answer === "string" && answer === question.reference;
}
function gradeContext(state: DemoState, attemptId: string, questionId: string) {
  const attempt = state.attempts.find((a) => a.id === attemptId);
  if (!attempt || attempt.status !== "submitted")
    throw new Error("只能批阅已经提交的作答。");
  const question = findTask(state, attempt.taskId).paper.items.find(
    (q) => q.id === questionId,
  );
  if (!question) throw new Error("评分题目不属于这份作答。");
  return { attempt, question };
}
function validateScore(score: number, question: PaperItem) {
  if (!Number.isFinite(score) || score < 0 || score > question.score)
    throw new Error(`得分需要在 0 至 ${question.score} 分之间。`);
}

export const api: FrontendApi = {
  listQuestions: () => read((s) => s.questions),
  saveQuestion: async (q) => {
    q = structuredClone(q);
    return write((s) => {
      validateQuestion(q);
      const value = { ...q, id: q.id || uid("question") };
      upsert(s.questions, value);
      return value;
    });
  },
  deleteQuestion: (id) =>
    write((s) => {
      s.questions = s.questions.filter((q) => q.id !== id);
    }),
  listPapers: () => read((s) => s.papers),
  getPaper: (id) => read((s) => findPaper(s, id)),
  savePaper: async (paper) => {
    paper = structuredClone(paper);
    return write((s) => {
      validatePaper(paper);
      const value = {
        ...paper,
        id: paper.id || uid("paper"),
        updatedAt: now(),
      };
      upsert(s.papers, value);
      return value;
    });
  },
  deletePaper: (id) =>
    write((s) => {
      s.papers = s.papers.filter((p) => p.id !== id);
    }),
  listClasses: () => read((s) => s.classes),
  saveClass: async (c) => {
    c = structuredClone(c);
    return write((s) => {
      required(c.name, "请填写班级名称。");
      if (
        s.classes.some((v) => v.id !== c.id && v.name.trim() === c.name.trim())
      )
        throw new Error("已经存在同名班级。");
      const value = { ...c, name: c.name.trim(), id: c.id || uid("class") };
      upsert(s.classes, value);
      return value;
    });
  },
  listStudents: () => read((s) => s.students),
  saveStudent: async (student) => {
    student = structuredClone(student);
    return write((s) => {
      required(student.name, "请填写学生姓名。");
      required(student.number, "请填写学号。");
      if (!s.classes.some((c) => c.id === student.classId))
        throw new Error("请选择有效班级。");
      if (
        s.students.some(
          (v) =>
            v.id !== student.id && v.number.trim() === student.number.trim(),
        )
      )
        throw new Error("该学号已被其他学生使用。");
      const value = {
        ...student,
        name: student.name.trim(),
        number: student.number.trim(),
        id: student.id || uid("student"),
      };
      upsert(s.students, value);
      return value;
    });
  },
  deleteStudent: (id) =>
    write((s) => {
      if (s.tasks.some((t) => t.roster.some((v) => v.id === id)))
        throw new Error("这名学生已经关联发布任务，请保留记录以便核查作答。");
      s.students = s.students.filter((v) => v.id !== id);
    }),
  listTasks: () => read((s) => s.tasks),
  getTask: (id) => read((s) => findTask(s, id)),
  publishTask: async (input) => {
    input = structuredClone(input);
    return write((s) => {
      required(input.title, "请填写任务名称。");
      const paper = findPaper(s, input.paperId);
      validatePaper(paper);
      const classIds = [...new Set(input.classIds)];
      if (
        !classIds.length ||
        classIds.some((id) => !s.classes.some((c) => c.id === id))
      )
        throw new Error("请选择有效的目标班级。");
      const roster = s.students.filter((v) => classIds.includes(v.classId));
      if (!roster.length)
        throw new Error("目标班级还没有学生，请先维护学生名单。");
      const task: Task = {
        id: uid("task"),
        title: input.title.trim(),
        instructions: input.instructions,
        paper: structuredClone(paper),
        classIds,
        roster: structuredClone(roster),
        status: "open",
        publishedAt: now(),
      };
      s.tasks.unshift(task);
      return task;
    });
  },
  closeTask: (id) =>
    write((s) => {
      findTask(s, id).status = "closed";
    }),
  getCollection: (id, classId) =>
    read((s) => collectionFor(s, findTask(s, id), classId)),
  getAnalysis: (id, classId) =>
    read((s) => analyze(s, findTask(s, id), classId)),
  getStudentProfile: (studentId) =>
    read((s) => {
      const student = s.students.find((v) => v.id === studentId);
      if (!student) throw new Error("未找到当前演示学生，请重新选择身份。");
      return student;
    }),
  listStudentTasks: (studentId) =>
    read((s) =>
      s.tasks
        .filter((t) => t.roster.some((v) => v.id === studentId))
        .map((t) => studentProjection(s, t, studentId)),
    ),
  getStudentTask: (taskId, studentId) =>
    read((s) =>
      studentProjection(s, authorizedTask(s, taskId, studentId), studentId),
    ),
  startAttempt: (taskId, studentId) =>
    write((s) => {
      const task = authorizedTask(s, taskId, studentId);
      const existing = s.attempts.find(
        (a) => a.taskId === taskId && a.studentId === studentId,
      );
      if (existing) return existing;
      if (task.status === "closed")
        throw new Error("任务已结束，不能开始新的作答。");
      const attempt = newAttempt(taskId, studentId);
      s.attempts.push(attempt);
      return attempt;
    }),
  saveAnswers: async (taskId, studentId, answers) => {
    answers = structuredClone(answers);
    return write((s) => {
      const task = authorizedTask(s, taskId, studentId);
      if (task.status === "closed")
        throw new Error(
          "任务已结束，不能继续保存或提交。当前输入仍保留在页面中。",
        );
      let attempt = s.attempts.find(
        (a) => a.taskId === taskId && a.studentId === studentId,
      );
      if (attempt?.status === "submitted")
        throw new Error("这份作答已经提交，不能继续修改。");
      validateAnswers(task, answers);
      if (!attempt) {
        attempt = newAttempt(taskId, studentId);
        s.attempts.push(attempt);
      }
      attempt.answers = structuredClone(answers);
      attempt.savedAt = now();
      return attempt;
    });
  },
  submitAttempt: (taskId, studentId) =>
    write((s) => {
      const task = authorizedTask(s, taskId, studentId);
      let attempt = s.attempts.find(
        (a) => a.taskId === taskId && a.studentId === studentId,
      );
      if (attempt?.status === "submitted") return attempt;
      if (task.status === "closed")
        throw new Error("任务已结束，草稿仍然保留，但尚未提交。");
      if (!attempt) {
        attempt = newAttempt(taskId, studentId);
        s.attempts.push(attempt);
      }
      attempt.status = "submitted";
      attempt.submittedAt = now();
      attempt.savedAt = now();
      for (const question of task.paper.items) {
        if (!["single", "multiple", "judge"].includes(question.type)) continue;
        const grade: Grade = {
          attemptId: attempt.id,
          questionId: question.id,
          score: exactAnswer(question, attempt.answers[question.id])
            ? question.score
            : 0,
          comment: "",
          savedAt: now(),
          source: "auto",
        };
        s.grades.push(grade);
      }
      return attempt;
    }),
  getGradeEntries: (taskId, classId) =>
    read((s) => {
      const task = findTask(s, taskId);
      return task.roster
        .filter((student) => !classId || student.classId === classId)
        .flatMap((student) => {
          const attempt = s.attempts.find(
            (a) =>
              a.taskId === taskId &&
              a.studentId === student.id &&
              a.status === "submitted",
          );
          if (!attempt) return [];
          return task.paper.items.map((question) => ({
            attempt,
            student,
            question,
            grade: s.grades.find(
              (g) => g.attemptId === attempt.id && g.questionId === question.id,
            ),
            draft: s.gradeDrafts.find(
              (g) => g.attemptId === attempt.id && g.questionId === question.id,
            ),
          }));
        });
    }),
  saveGrade: (input) => {
    const snapshot = structuredClone(input);
    return queueGrade(snapshot.attemptId, snapshot.questionId, () =>
      write((s) => {
        const input = snapshot;
        const { question } = gradeContext(s, input.attemptId, input.questionId);
        validateScore(input.score, question);
        const grade: Grade = { ...input, savedAt: now(), source: "teacher" };
        const index = s.grades.findIndex(
          (g) =>
            g.attemptId === input.attemptId &&
            g.questionId === input.questionId,
        );
        if (index < 0) s.grades.push(grade);
        else s.grades[index] = grade;
        s.gradeDrafts = s.gradeDrafts.filter(
          (g) =>
            !(
              g.attemptId === input.attemptId &&
              g.questionId === input.questionId
            ),
        );
        return grade;
      }),
    );
  },
  saveGradeDraft: (input) => {
    const snapshot = structuredClone(input);
    return queueGrade(snapshot.attemptId, snapshot.questionId, () =>
      write((s) => {
        const input = snapshot;
        const { question } = gradeContext(s, input.attemptId, input.questionId);
        if (input.score !== null) validateScore(input.score, question);
        const draft: GradeDraft = { ...input, savedAt: now() };
        const index = s.gradeDrafts.findIndex(
          (g) =>
            g.attemptId === input.attemptId &&
            g.questionId === input.questionId,
        );
        if (index < 0) s.gradeDrafts.push(draft);
        else s.gradeDrafts[index] = draft;
        return draft;
      }),
    );
  },
  discardGradeDraft: (attemptId, questionId) =>
    queueGrade(attemptId, questionId, () =>
      write((s) => {
        s.gradeDrafts = s.gradeDrafts.filter(
          (g) => !(g.attemptId === attemptId && g.questionId === questionId),
        );
      }),
    ),
  saveMedia: async (file) => {
    const startedGeneration = generation;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type))
      throw new Error("图片仅支持 PNG、JPEG 或 WebP 格式。");
    if (file.size > 5 * 1024 * 1024) throw new Error("每张图片不能超过 5MB。");
    if (!file.size) throw new Error("图片文件为空。");
    await beforeWrite();
    if (startedGeneration !== generation)
      throw new Error("演示数据已经重置，请重新添加图片。");
    const id = uid("media");
    await putMedia(id, file);
    notify();
    return id;
  },
  getMedia: async (id) => {
    await wait();
    return readMedia(id);
  },
  reset: async () => {
    generation++;
    await beforeWrite();
    await resetDatabase();
    notify("reset");
  },
};
