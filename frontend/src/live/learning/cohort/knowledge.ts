import { ancestorNames } from "../students/knowledge-performance";
import type { ClassStudent, CohortKnowledgeNode, KnowledgeView } from "./types";

export const viewLabels: Record<KnowledgeView, string> = { unit: "单元", lesson: "课时", point: "知识点" };
export const flagLabels = {
  attention: "需关注",
  "low-average": "均分偏低",
  missing: "缺交偏多",
  declining: "近期下滑",
} as const;
export const weaknessLabels = {
  "grade-wide": "全年级共性薄弱",
  "class-specific": "个别班偏弱",
  stable: "整体稳定",
} as const;

export function weakRows(nodes: CohortKnowledgeNode[], view: KnowledgeView) {
  return nodes
    .filter(node => node.nodeType === view)
    .sort((a, b) => a.rate - b.rate || b.answerCount - a.answerCount || a.name.localeCompare(b.name, "zh") || a.nodeId.localeCompare(b.nodeId));
}

export function knowledgePath(nodes: CohortKnowledgeNode[], node: CohortKnowledgeNode) {
  return ancestorNames(nodes, node).slice(-2).join(" / ");
}

export function sortStudents(rows: ClassStudent[], key: "rate" | "missing" | "delta" | "name") {
  const copy = [...rows];
  copy.sort((a, b) => {
    if (key === "name") return a.name.localeCompare(b.name, "zh") || a.number.localeCompare(b.number);
    if (key === "missing") return b.unsubmittedCount - a.unsubmittedCount || (a.averageScoreRate ?? 101) - (b.averageScoreRate ?? 101);
    if (key === "delta") return (a.delta ?? 101) - (b.delta ?? 101) || (a.averageScoreRate ?? 101) - (b.averageScoreRate ?? 101);
    return (a.averageScoreRate ?? 101) - (b.averageScoreRate ?? 101) || b.unsubmittedCount - a.unsubmittedCount || a.number.localeCompare(b.number);
  });
  return copy;
}
