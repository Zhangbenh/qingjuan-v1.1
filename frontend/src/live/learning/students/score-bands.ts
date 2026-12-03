import type { RecentScore } from "./types";

export const scoreBands = [
  { minimum: 85, tone: "strong", label: "85%–100%" },
  { minimum: 70, tone: "steady", label: "70%–<85%" },
  { minimum: 60, tone: "fair", label: "60%–<70%" },
  { minimum: 0, tone: "low", label: "低于 60%" },
] as const;

export function scoreTone(rate: number | null) {
  return rate === null ? "empty" : scoreBands.find(band => rate >= band.minimum)?.tone;
}

const emptyLabels = {
  pending: "待阅",
  unsubmitted: "未提交",
  no_task: "暂无近期任务",
};

export function recentScoreLabel(recent: RecentScore) {
  return recent.status === "graded" ? `${recent.scoreRate}%` : emptyLabels[recent.status];
}
