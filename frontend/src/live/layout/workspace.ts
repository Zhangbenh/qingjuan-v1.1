/** Mount only pages belonging to the confirmed principal, including while a check is pending. */
export function canRenderLiveWorkspace(isPublic: boolean, isTeacherRoute: boolean, principalKey: string | null, isStudentRoute = false) {
  if (isPublic) return true;
  if (!principalKey) return false;
  return (!isTeacherRoute || principalKey.endsWith(":teacher")) && (!isStudentRoute || principalKey.endsWith(":student"));
}
