import type { TeacherAnswer } from "../../grading/types";

type AnswerScore = Pick<TeacherAnswer, "score" | "fullScore">;
type ReviewAnswer = AnswerScore & Pick<TeacherAnswer, "answerContent">;
export type AnswerReviewStatus = "correct" | "wrong" | "partial" | "unanswered" | "pending";

export const answerReviewLabels: Record<AnswerReviewStatus, string> = {
  correct: "正确",
  wrong: "错误",
  partial: "部分得分",
  unanswered: "未作答",
  pending: "待阅",
};

export function isReviewLoss({ score, fullScore }: AnswerScore) {
  return score !== null && score < fullScore;
}

export function answerReviewStatus(answer: ReviewAnswer): AnswerReviewStatus {
  const values = Array.isArray(answer.answerContent) ? answer.answerContent : [answer.answerContent];
  return pointAnswerStatus({ ...answer, hasAnswer: values.some(value => !!value.trim()) });
}

export function pointAnswerStatus(answer: AnswerScore & { hasAnswer: boolean }): AnswerReviewStatus {
  if (!answer.hasAnswer) return "unanswered";
  if (answer.score === null) return "pending";
  if (!isReviewLoss(answer)) return "correct";
  return answer.score === 0 ? "wrong" : "partial";
}
