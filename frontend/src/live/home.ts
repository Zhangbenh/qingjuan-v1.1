export const teacherHome = "/live/teacher/workbench";
export const studentHome = "/live/student/tasks";

/** All real-service entry points share the same role home. */
export function liveHome(role: "teacher" | "student") {
  return role === "teacher" ? teacherHome : studentHome;
}
