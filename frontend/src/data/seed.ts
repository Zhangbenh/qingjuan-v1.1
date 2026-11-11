import type {
  Answer,
  Attempt,
  DemoState,
  Grade,
  Paper,
  PaperItem,
  Question,
  Student,
  Task,
} from "../domain/types";

const now = "2026-11-06T08:00:00.000Z";
const option = (values: string[]) =>
  values.map((text, index) => ({ id: String.fromCharCode(65 + index), text }));
const q = (
  id: string,
  type: Question["type"],
  stem: string,
  reference: Answer,
  score: number,
  extra: Partial<Question> = {},
): Question => ({
  id,
  type,
  stem,
  reference,
  defaultScore: score,
  options: [],
  blanks: 1,
  rubric: "结合题目要求，根据答案的科学性和完整性评分。",
  tags: ["科学探究"],
  mediaIds: [],
  ...extra,
});

export function createSeed(): DemoState {
  const questions: Question[] = [
    q(
      "q-single-1",
      "single",
      "比较不同纸张的吸水性，实验中应只改变哪一个条件？",
      "A",
      10,
      { options: option(["纸张种类", "水的体积", "纸张大小", "浸水时间"]) },
    ),
    q(
      "q-single-2",
      "single",
      "用温度计测量水温时，正确的读数方法是？",
      "B",
      10,
      {
        options: option([
          "取出后立即读数",
          "视线与液柱顶端齐平",
          "从上向下看液柱",
          "紧贴容器底部测量",
        ]),
      },
    ),
    q(
      "q-multiple-1",
      "multiple",
      "下列哪些做法有助于获得可靠的实验结果？",
      ["A", "C"],
      10,
      {
        options: option([
          "重复实验",
          "只保留符合猜想的数据",
          "如实记录现象",
          "随意改变多个条件",
        ]),
      },
    ),
    q(
      "q-multiple-2",
      "multiple",
      "观察植物生长时，可以作为记录内容的有哪些？",
      ["A", "B", "D"],
      10,
      {
        options: option([
          "植株高度",
          "叶片数量",
          "观察者最喜欢的颜色",
          "观察日期",
        ]),
      },
    ),
    q(
      "q-judge-1",
      "judge",
      "实验结果与原来的猜想不同，也应如实记录。",
      "true",
      5,
    ),
    q(
      "q-judge-2",
      "judge",
      "只做一次实验，就一定能得到可靠的结论。",
      "false",
      5,
    ),
    q(
      "q-blank-1",
      "blank",
      "水蒸发时，由液态变成什么状态？这个过程需要吸收还是放出热量？",
      ["气态", "吸收"],
      10,
      { blanks: 2, rubric: "每空 5 分；同义且科学准确的表达可得分。" },
    ),
    q(
      "q-blank-2",
      "blank",
      "为了公平比较两种纸的吸水性，应保持纸张的大小和水量怎样？",
      ["相同"],
      10,
      { rubric: "表达出保持其他条件相同，得 10 分。" },
    ),
    q(
      "q-essay-1",
      "essay",
      "设计一个比较两种纸张吸水性的实验。请说明改变的条件、保持相同的条件，以及如何记录结果。",
      "只改变纸张种类；纸张大小、水量、浸泡时间等保持相同；测量或记录吸水量，重复实验并比较结果。",
      15,
      {
        rubric:
          "改变条件明确 4 分；控制条件合理 5 分；记录与重复实验方法 6 分。",
      },
    ),
    q(
      "q-essay-2",
      "essay",
      "实验中发现三次测量结果差异很大，你会怎样处理？请说明理由。",
      "核查仪器和操作条件，如实保留记录；寻找误差来源后补充重复测量，依据多次结果分析，不随意删去不符合猜想的数据。",
      15,
      { rubric: "如实保留数据 5 分；核查原因 5 分；补充验证并说明理由 5 分。" },
    ),
  ];
  const makePaper = (id: string, title: string, scale: number): Paper => ({
    id,
    title,
    description:
      "围绕科学探究方法、实验记录与证据分析的课堂练习。请认真阅读题目，完成后检查并提交。",
    updatedAt: now,
    items: questions.map((v) => ({
      ...structuredClone(v),
      id: `${id}-${v.id}`,
      sourceId: v.id,
      score: v.defaultScore * scale,
    })),
  });
  const papers = [
    makePaper("paper-100", "科学探究 · 单元综合练习", 1),
    makePaper("paper-60", "科学探究 · 课堂诊断", 0.6),
  ];
  const names = [
    "林沐言",
    "陈知夏",
    "周星禾",
    "李一诺",
    "王思齐",
    "赵予安",
    "许清越",
    "孙明澈",
    "吴书宁",
    "郑子墨",
    "何若溪",
    "沈景行",
  ];
  const students: Student[] = names.map((name, i) => ({
    id: `student-${i + 1}`,
    name,
    number: `2026${String(i + 1).padStart(3, "0")}`,
    classId: i < 6 ? "class-1" : "class-2",
  }));
  const tasks: Task[] = [
    {
      id: "task-open",
      title: "科学探究 · 单元检测",
      instructions:
        "请独立完成。选择题直接选择；填空与简答请用文字作答。完成后检查遗漏题目，再确认交卷。",
      paper: structuredClone(papers[0]!),
      classIds: ["class-1", "class-2"],
      roster: structuredClone(students),
      status: "open",
      publishedAt: now,
    },
    {
      id: "task-closed",
      title: "科学探究 · 课堂诊断（已结束）",
      instructions: "课堂诊断练习，任务已结束，已提交记录可供阅卷和分析。",
      paper: structuredClone(papers[1]!),
      classIds: ["class-1"],
      roster: structuredClone(students.filter((v) => v.classId === "class-1")),
      status: "closed",
      publishedAt: "2026-11-04T08:00:00.000Z",
    },
  ];
  const attempts: Attempt[] = [];
  const grades: Grade[] = [];
  const add = (
    task: Task,
    student: Student,
    mode: "full" | "pending" | "zero" | "draft",
    ratio = 1,
  ) => {
    const answers: Record<string, Answer> = {};
    for (const item of task.paper.items)
      answers[item.id] =
        mode === "zero"
          ? item.type === "multiple"
            ? []
            : item.type === "blank"
              ? Array(item.blanks).fill("")
              : ""
          : structuredClone(item.reference);
    if (mode === "draft") {
      const ids = Object.keys(answers);
      for (const id of ids.slice(3)) delete answers[id];
    }
    const attempt: Attempt = {
      id: `attempt-${task.id}-${student.id}`,
      taskId: task.id,
      studentId: student.id,
      answers,
      status: mode === "draft" ? "draft" : "submitted",
      startedAt: now,
      savedAt: now,
      ...(mode === "draft" ? {} : { submittedAt: now }),
    };
    attempts.push(attempt);
    if (mode === "draft") return;
    for (const item of task.paper.items) {
      const objective = ["single", "multiple", "judge"].includes(item.type);
      if (mode === "pending" && !objective) continue;
      grades.push({
        attemptId: attempt.id,
        questionId: item.id,
        score:
          mode === "zero"
            ? 0
            : Math.round(item.score * (objective ? 1 : ratio) * 100) / 100,
        comment: objective ? "" : "已结合评分说明完成批阅。",
        savedAt: now,
        source: objective ? "auto" : "teacher",
      });
    }
  };
  add(tasks[0]!, students[0]!, "full", 0.8);
  add(tasks[0]!, students[1]!, "pending");
  add(tasks[0]!, students[2]!, "zero");
  add(tasks[0]!, students[3]!, "draft");
  add(tasks[0]!, students[6]!, "full", 0.6);
  add(tasks[0]!, students[7]!, "pending");
  for (const [i, student] of tasks[1]!.roster.entries())
    add(tasks[1]!, student, i === 2 ? "zero" : "full", 0.5 + i * 0.08);
  return {
    schemaVersion: 1,
    questions,
    papers,
    classes: [
      {
        id: "class-1",
        name: "五年级一班",
        description: "科学课堂 · 6 名演示学生",
      },
      {
        id: "class-2",
        name: "五年级二班",
        description: "科学课堂 · 6 名演示学生",
      },
    ],
    students,
    tasks,
    attempts,
    grades,
    gradeDrafts: [],
  };
}
