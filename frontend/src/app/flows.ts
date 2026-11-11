import { api, demoControls } from "../data/api";
import type { DemoIdentity } from "../domain/types";
export const loadDemoPeople = () =>
  Promise.all([api.listStudents(), api.listClasses()]).then(
    ([students, classes]) => ({ students, classes }),
  );
export const loadShellProfile = (identity: DemoIdentity | null) =>
  identity?.role === "student" && identity.studentId
    ? api.getStudentProfile(identity.studentId)
    : Promise.resolve(null);
export const resetDemo = () => api.reset();
export const controls = demoControls;
