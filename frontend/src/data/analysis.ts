import { fullScore, isAnswered } from "../domain/types";
import type { Analysis, CollectionRow, DemoState, Task } from "../domain/types";

const round = (n: number) => Math.round(n * 100) / 100;
export function collectionFor(
  state: DemoState,
  task: Task,
  classId?: string,
): CollectionRow[] {
  return task.roster
    .filter((s) => !classId || s.classId === classId)
    .map((student) => {
      const attempt = state.attempts.find(
        (a) => a.taskId === task.id && a.studentId === student.id,
      );
      const grades =
        attempt?.status === "submitted"
          ? state.grades.filter((g) => g.attemptId === attempt.id)
          : [];
      const validGrades = task.paper.items
        .map((q) => grades.find((g) => g.questionId === q.id))
        .filter((g) => g !== undefined);
      return {
        student,
        attempt,
        gradedCount: validGrades.length,
        totalQuestions: task.paper.items.length,
        totalScore:
          attempt?.status === "submitted" &&
          validGrades.length === task.paper.items.length
            ? round(validGrades.reduce((sum, g) => sum + g.score, 0))
            : null,
      };
    });
}
export function analyze(
  state: DemoState,
  task: Task,
  classId?: string,
): Analysis {
  const rows = collectionFor(state, task, classId);
  const submitted = rows.filter((r) => r.attempt?.status === "submitted");
  const totals = submitted
    .filter((r) => r.totalScore !== null)
    .map((r) => r.totalScore!);
  const maxScore = fullScore(task.paper);
  const questions = task.paper.items.map((question) => {
    const scored = submitted.flatMap((row) => {
      const grade = state.grades.find(
        (g) => g.attemptId === row.attempt!.id && g.questionId === question.id,
      );
      return grade
        ? [{ grade, answer: row.attempt!.answers[question.id] }]
        : [];
    });
    const sum = scored.reduce((s, v) => s + v.grade.score, 0);
    const optionIds =
      question.type === "judge"
        ? ["true", "false"]
        : ["single", "multiple"].includes(question.type)
          ? question.options.map((option) => option.id)
          : [];
    const optionCounts: Record<string, number> = Object.fromEntries(
      optionIds.map((id) => [id, 0]),
    );
    if (optionIds.length)
      for (const row of submitted) {
        const answer = row.attempt!.answers[question.id];
        for (const option of Array.isArray(answer)
          ? answer
          : answer
            ? [answer]
            : [])
          if (Object.hasOwn(optionCounts, option)) optionCounts[option]++;
      }
    return {
      question,
      gradedCount: scored.length,
      average: scored.length ? round(sum / scored.length) : null,
      rate:
        scored.length && question.score > 0
          ? round((sum / (scored.length * question.score)) * 100)
          : null,
      correctRate:
        ["single", "multiple", "judge"].includes(question.type) && scored.length
          ? round(
              (scored.filter((v) => v.grade.score === question.score).length /
                scored.length) *
                100,
            )
          : null,
      unanswered: submitted.filter(
        (r) => !isAnswered(r.attempt!.answers[question.id]),
      ).length,
      optionCounts,
    };
  });
  const distribution = Array.from({ length: 5 }, (_, i) => ({
    label: `${round((maxScore * i) / 5)}–${round((maxScore * (i + 1)) / 5)} 分`,
    count: totals.filter(
      (v) =>
        v >= (maxScore * i) / 5 &&
        (i === 4 ? v <= maxScore : v < (maxScore * (i + 1)) / 5),
    ).length,
  }));
  return {
    rows,
    questions,
    distribution,
    stats: {
      expected: rows.length,
      submitted: submitted.length,
      pending: submitted.length - totals.length,
      graded: totals.length,
      average: totals.length
        ? round(totals.reduce((s, v) => s + v, 0) / totals.length)
        : null,
      max: totals.length ? Math.max(...totals) : null,
      min: totals.length ? Math.min(...totals) : null,
      fullScore: maxScore,
    },
  };
}
