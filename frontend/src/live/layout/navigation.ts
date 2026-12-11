import { Collection, DataAnalysis, Document, Files, House, Notebook, School, Share, User } from "@element-plus/icons-vue";
import { teacherHome } from "../home";

/** Product navigation stays stable as real service modules are connected. */
export const teacherNavigation = [
  { id: "workbench", label: "工作台", icon: House, path: teacherHome },
  { id: "tasks", label: "试卷任务", icon: Collection, path: "/live/teacher/tasks" },
  { id: "questions", label: "题库", icon: Document, path: "/live/teacher/questions" },
  { id: "knowledge", label: "知识点管理", icon: Share, path: "/live/teacher/knowledge" },
  { id: "papers", label: "我的试卷", icon: Files, path: "/live/teacher/papers" },
  { id: "classes", label: "班级", icon: School, path: "/live/teacher/classes" },
  { id: "learning", label: "学情分析", icon: DataAnalysis, path: "/live/teacher/learning/tasks" },
  { id: "teachers", label: "教师账号", icon: User, path: "/live/teacher/admin/teachers", adminOnly: true },
  { id: "audit", label: "操作记录", icon: Notebook, path: "/live/teacher/admin/audit", adminOnly: true },
] as const;

export function visibleTeacherNavigation(isAdmin: boolean) {
  return teacherNavigation.filter((item) => !("adminOnly" in item && item.adminOnly) || isAdmin);
}

export function activeTeacherNavigation(path: string, navigation?: unknown) {
  if (path.startsWith("/live/teacher/") && typeof navigation === "string") {
    const section = teacherNavigation.find((item) => item.id === navigation && "path" in item);
    if (section) return section;
  }
  // A nested workspace must win over its parent path, regardless of menu order.
  return teacherNavigation.filter((item) => path === item.path || path.startsWith(`${item.path}/`))
    .sort((left, right) => right.path.length - left.path.length)[0];
}
