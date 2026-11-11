import { api } from "../../data/api";
export const loadTaskList = async () => {
  const [tasks, classes] = await Promise.all([
    api.listTasks(),
    api.listClasses(),
  ]);
  const summaries = await Promise.all(
    tasks.map(async (task) => ({
      task,
      analysis: await api.getAnalysis(task.id),
    })),
  );
  return { tasks, classes, summaries };
};
export const loadTask = (taskId: string) => api.getTask(taskId);
export const loadTaskOverview = async (taskId: string, classId?: string) => {
  const [task, analysis, classes] = await Promise.all([
    api.getTask(taskId),
    api.getAnalysis(taskId, classId),
    api.listClasses(),
  ]);
  return { task, analysis, classes };
};
export const loadCollection = async (taskId: string, classId?: string) => {
  const [task, rows, classes] = await Promise.all([
    api.getTask(taskId),
    api.getCollection(taskId, classId),
    api.listClasses(),
  ]);
  return { task, rows, classes };
};
export const finishTask = (taskId: string) => api.closeTask(taskId);
