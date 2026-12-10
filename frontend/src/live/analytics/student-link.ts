import type { InjectionKey } from "vue";
import type { RouteLocationRaw } from "vue-router";
import { analysisQuery as paperQuery } from "./location";
import type { AnalysisLocation } from "./types";
import { analysisQuery, paperTitleParam, rangeCoveringPublication, studentListPath } from "../learning/students/location";
import { validId } from "../papers/model";

export type AnalysisReturnOrigin = "scores" | "matrix" | "dialog" | "inspector" | "losses";
export interface AnalysisStudentLink {
  to: (studentId: string) => RouteLocationRaw;
  remember: (taskStudentId: string, origin: AnalysisReturnOrigin) => void;
}
export const analysisStudentLinkKey: InjectionKey<AnalysisStudentLink> = Symbol("analysis-student-link");

export function sourceTaskId(paperReturn?: string) {
  if (!paperReturn) return "";
  const match = /^\/live\/teacher\/tasks\/([0-9a-f-]{36})\/analysis(?:\?|$)/i.exec(paperReturn);
  return match && validId(match[1]) ? match[1] : "";
}

export function studentAnalysisTarget(input: {
  studentId: string;
  subject: string;
  publishedAt: string;
  serverTime: string;
  taskId: string;
  taskTitle: string;
  location: AnalysisLocation;
}): { path: string; query?: Record<string, string> } {
  if (!validId(input.studentId)) return { path: studentListPath };
  const subject = input.subject.trim();
  const paperTitle = paperTitleParam(input.taskTitle);
  const search = paperQuery(input.location);
  const paperReturn = `/live/teacher/tasks/${input.taskId}/analysis${Object.keys(search).length ? `?${new URLSearchParams(search)}` : ""}`;
  return {
    path: `${studentListPath}/${input.studentId}`,
    query: analysisQuery({
      subject,
      ...rangeCoveringPublication(input.publishedAt, input.serverTime),
      page: 1,
      pageSize: 20,
      knowledgeView: "unit",
      knowledgePage: 1,
      paperReturn,
      ...(paperTitle ? { paperTitle } : {}),
    }),
  };
}
