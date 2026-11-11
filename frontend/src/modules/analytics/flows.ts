import { api } from "../../data/api";
export async function loadAnalysis(taskId: string, classId?: string) {
  const [analysis, task, classes, entries] = await Promise.all([
    api.getAnalysis(taskId, classId),
    api.getTask(taskId),
    api.listClasses(),
    api.getGradeEntries(taskId, classId),
  ]);
  return { analysis, task, classes, entries };
}
