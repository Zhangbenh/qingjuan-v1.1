import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage, mayHaveWritten } from "../http";
import { validSchoolYear } from "../class-filters";
import { useRosterApi } from "./api";
import { useDraftGuard } from "./draft-guard";
import { charLength, validatePassword, validateStudent, validateMoveTarget } from "./validation";
import { DEFAULT_SUBJECT, subjectWriteError } from "../subjects";
import type { ClassSummary } from "../types";
import type { ClassDetail, Page, StudentBasic, StudentRead, StudentDetail, TeachersResult, TeacherCandidate, TeacherInput } from "./types";

export const CANDIDATE_PAGE_SIZE = 20;
// The select's own debounce stays 0; this wait is the one the remote search uses.
export const CANDIDATE_SEARCH_DELAY = 300;

type Editor = "rename" | "newStudent" | "editStudent" | "password" | "move" | "teachers" | null;
export function useClassWorkspace() {
  const api = useRosterApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const classId = computed(() => String(route.params.classId));
  const classroom = shallowRef<ClassDetail | null>(null), students = shallowRef<Page<StudentBasic> | null>(null), teachers = shallowRef<TeachersResult | null>(null);
  const student = shallowRef<StudentRead | null>(null), editingStudent = shallowRef<StudentRead | null>(null);
  const loading = ref(false), saving = ref(false), studentLoading = ref(false), error = ref(""), editorError = ref(""), editorErrorCode = ref(""), notice = ref("");
  const refreshAfterSaveFailed = ref(false);
  const detailRefreshNeededId = ref("");
  const editor = ref<Editor>(null), baseline = ref(""), classToken = ref("");
  const form = reactive({ name: "", loginName: "", identityNumber: "", status: "active" as "active" | "disabled", password: "", confirmation: "", mode: "transfer", targetYear: "", targetClassId: "" });
  const teacherDraft = ref<(TeacherInput & { name: string })[]>([]);
  const candidateId = ref(""), candidateSubject = ref(""), candidatePage = ref(1), candidates = shallowRef<Page<TeacherCandidate> | null>(null), candidateError = ref(""), candidateLoading = ref(false), candidateLoadingMore = ref(false);
  let candidateTimer: ReturnType<typeof setTimeout> | undefined, loadedKeyword: string | null = null, pendingKeyword: string | null = null;
  const assignedPairs = computed(() => new Set(teacherDraft.value.map((row) => `${row.teacherId}:${row.subject.trim()}`)));
  const candidateOptions = computed(() => (candidates.value?.items ?? []).map((person) => {
    const listed = assignedPairs.value.has(`${person.id}:${candidateSubject.value.trim()}`);
    return { id: person.id, name: person.name, disabled: listed, label: listed ? `${person.name}（已在列表）` : person.name };
  }));
  function clearInvalidCandidate() {
    const id = candidateId.value;
    if (!id) return;
    const present = (candidates.value?.items ?? []).some((item) => item.id === id);
    if (!present || assignedPairs.value.has(`${id}:${candidateSubject.value.trim()}`)) candidateId.value = "";
  }
  watch(candidateSubject, clearInvalidCandidate);
  watch(teacherDraft, clearInvalidCandidate, { deep: true });
  const targetKeyword = ref(""), targetPage = ref(1), targets = shallowRef<Page<ClassSummary> | null>(null), targetError = ref("");
  let loadSequence = 0, studentSequence = 0, candidateSequence = 0, targetSequence = 0;
  let controller: AbortController | undefined;
  watch(() => form.targetYear, () => { targetSequence++; targets.value = null; form.targetClassId = ""; }, { flush: "sync" });
  const tab = computed(() => route.query.tab === "teachers" ? "teachers" : "students");
  const integer = (value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) => typeof value === "string" && /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
  const rosterFilters = computed(() => ({ page: integer(route.query.page, 1), pageSize: integer(route.query.pageSize, 20, 100), keyword: typeof route.query.keyword === "string" ? route.query.keyword.slice(0, 100) : "", status: (route.query.status === "active" || route.query.status === "disabled" ? route.query.status : "all") as "active" | "disabled" | "all" }));
  const search = reactive({ keyword: "", status: "all" as "active" | "disabled" | "all" });
  watch(rosterFilters, (value) => Object.assign(search, value), { immediate: true });
  const can = (action: ClassSummary["allowedActions"][number]) => classroom.value?.allowedActions.includes(action) ?? false;
  const canManageStudent = computed(() => can("manageRoster") && student.value?.canManage === true && !studentLoading.value && detailRefreshNeededId.value !== student.value?.id);
  const canResetStudent = computed(() => can("resetStudentPassword") && student.value?.canResetPassword === true && !studentLoading.value && detailRefreshNeededId.value !== student.value?.id);
  const serialized = () => editor.value === "teachers" ? JSON.stringify({ rows: teacherDraft.value, candidateId: candidateId.value, subject: candidateSubject.value }) : JSON.stringify(form);
  const dirty = computed(() => !!editor.value && serialized() !== baseline.value);
  function discard() { editor.value = null; form.password = ""; form.confirmation = ""; editorError.value = ""; editorErrorCode.value = ""; editingStudent.value = null; candidateId.value = ""; candidateSubject.value = ""; if (candidateTimer) { clearTimeout(candidateTimer); candidateTimer = undefined; } candidateSequence++; candidateLoading.value = false; candidateLoadingMore.value = false; }
  const guard = useDraftGuard(dirty, computed(() => saving.value && session.busy), save, discard);
  onBeforeRouteUpdate(async () => guard.allow());

  function showFailure(failure: unknown, inEditor = false) {
    if (failure instanceof StaleSessionError) return;
    if (inEditor) { editorError.value = liveErrorMessage(failure); editorErrorCode.value = failure instanceof LiveApiError ? failure.code : ""; }
    else error.value = liveErrorMessage(failure);
    if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { discard(); student.value = null; void load(); }
  }
  async function load() {
    if (session.user?.role !== "teacher" || session.checking || session.error) return;
    controller?.abort(); controller = new AbortController(); const signal = controller.signal, ticket = ++loadSequence;
    loading.value = true; error.value = "";
    try {
      const record = await api.getClass(classId.value, signal);
      if (ticket !== loadSequence) return;
      classroom.value = record;
      if (editor.value && ((editor.value === "teachers" && !record.allowedActions.includes("manageTeachers")) || (editor.value === "rename" && !record.allowedActions.includes("edit")) || (editor.value === "password" && !record.allowedActions.includes("resetStudentPassword")) || (["newStudent", "editStudent", "move"].includes(editor.value) && !record.allowedActions.includes("manageRoster")))) discard();
      const results = await Promise.allSettled([api.listStudents(classId.value, rosterFilters.value, signal), api.getTeachers(classId.value, signal)]);
      if (ticket !== loadSequence) return;
      if (results[0].status === "fulfilled") students.value = results[0].value; else throw results[0].reason;
      if (results[1].status === "fulfilled") teachers.value = results[1].value; else throw results[1].reason;
      const detailId = detailRefreshNeededId.value, detailTicket = studentSequence;
      if (detailId) {
        try {
          const fresh = await api.getStudent(classId.value, detailId, signal);
          if (ticket !== loadSequence) return;
          if (detailTicket === studentSequence && student.value?.id === detailId) student.value = fresh;
          if (detailRefreshNeededId.value === detailId) detailRefreshNeededId.value = "";
        } catch (failure) {
          if (ticket !== loadSequence || signal.aborted) return;
          if (!(failure instanceof LiveApiError) || failure.code !== "RESOURCE_NOT_FOUND") throw failure;
          if (detailTicket === studentSequence && student.value?.id === detailId) {
            studentSequence++; student.value = null; void updateQuery({ studentId: undefined });
          }
          if (detailRefreshNeededId.value === detailId) detailRefreshNeededId.value = "";
          refreshAfterSaveFailed.value = false;
          notice.value = "操作已成功，学生的在班关系已变化。当前班级和名单已更新，请从名单重新选择。";
        }
      }
      if (refreshAfterSaveFailed.value) { notice.value = "已保存，页面已重新加载。"; refreshAfterSaveFailed.value = false; }
    } catch (failure) {
      if (!signal.aborted && ticket === loadSequence && !(failure instanceof StaleSessionError)) {
        error.value = liveErrorMessage(failure);
        if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { classroom.value = null; students.value = null; teachers.value = null; student.value = null; detailRefreshNeededId.value = ""; discard(); }
      }
    } finally { if (ticket === loadSequence) loading.value = false; }
  }
  async function readStudent(id: string) {
    if (detailRefreshNeededId.value && detailRefreshNeededId.value !== id) detailRefreshNeededId.value = "";
    const ticket = ++studentSequence;
    studentLoading.value = true;
    try {
      const result = await api.getStudent(classId.value, id);
      if (ticket === studentSequence) {
        student.value = result;
        if (editor.value === "password" ? !result.canResetPassword : !result.canManage && editingStudent.value) discard();
      }
    }
    catch (failure) { if (ticket === studentSequence) { student.value = null; showFailure(failure); } }
    finally { if (ticket === studentSequence) studentLoading.value = false; }
  }
  watch(() => JSON.stringify([classId.value, session.scopeEpoch, session.user?.id, rosterFilters.value]), load, { immediate: true });
  watch(() => JSON.stringify([route.query.studentId, session.user?.id, session.scopeEpoch]), () => {
    if (!session.user || session.checking || session.error) return;
    if (typeof route.query.studentId === "string") void readStudent(route.query.studentId); else student.value = null;
  }, { immediate: true });
  onUnmounted(() => { loadSequence++; studentSequence++; candidateSequence++; targetSequence++; controller?.abort(); if (candidateTimer) clearTimeout(candidateTimer); form.password = ""; form.confirmation = ""; });
  function updateQuery(patch: Record<string, string | undefined>) { return router.replace({ query: { ...route.query, ...patch } }); }
  async function openStudent(id: string) { if (await guard.allow()) { if (route.query.studentId === id) await readStudent(id); else await updateQuery({ studentId: id }); } }
  async function closeStudent() { if (await guard.allow()) { studentSequence++; studentLoading.value = false; student.value = null; detailRefreshNeededId.value = ""; await updateQuery({ studentId: undefined }); } }
  async function changeTab(value: string | number) { if (await guard.allow()) await updateQuery({ tab: value === "teachers" ? "teachers" : undefined, studentId: undefined }); }
  async function searchStudents() { const previous = route.fullPath; await updateQuery({ keyword: search.keyword || undefined, status: search.status, page: "1" }); if (previous === route.fullPath) await load(); }
  async function begin(value: Exclude<Editor, null>) {
    if (!(await guard.allow())) return;
    editor.value = value; editorError.value = ""; editorErrorCode.value = "";
    Object.assign(form, { name: "", loginName: "", identityNumber: "", status: "active", password: "", confirmation: "", mode: "transfer", targetYear: classroom.value?.schoolYear ?? "", targetClassId: "" });
    classToken.value = classroom.value?.updatedAt ?? "";
    if (value === "rename") form.name = classroom.value?.name ?? "";
    if (value === "password") {
      if (!student.value?.canResetPassword) { discard(); return; }
      editingStudent.value = student.value;
      Object.assign(form, { name: student.value.name, loginName: student.value.loginName ?? "", identityNumber: student.value.identityNumber, status: student.value.status });
    }
    if (["editStudent", "move"].includes(value)) {
      if (!student.value?.canManage) { discard(); return; }
      editingStudent.value = { ...student.value };
      Object.assign(form, { name: student.value.name, loginName: student.value.loginName, identityNumber: student.value.identityNumber, status: student.value.status });
    }
    if (value === "teachers") {
      loadedKeyword = null; pendingKeyword = null; candidates.value = null; candidatePage.value = 1; candidateId.value = ""; candidateSubject.value = DEFAULT_SUBJECT;
      teacherDraft.value = (teachers.value?.teachers ?? []).map(({ teacherId, name, subject }) => ({ teacherId, name, subject }));
      classToken.value = teachers.value?.classUpdatedAt ?? "";
      void loadCandidatesNow();
    }
    baseline.value = serialized();
    if (value === "move") { targetKeyword.value = ""; targetPage.value = 1; void loadTargets(); }
  }
  async function confirm(message: string, title: string) {
    try { await ElMessageBox.confirm(message, title, { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return true; }
    catch { return false; }
  }
  async function save(): Promise<boolean> {
    if (!editor.value || saving.value) return false;
    const mode = editor.value;
    const owner = session.principalKey, workspace = session.workspaceEpoch, sourceClassId = classId.value;
    const sameWorkspace = () => session.principalKey === owner && session.workspaceEpoch === workspace && classId.value === sourceClassId;
    editorError.value = ""; editorErrorCode.value = "";
    if (mode === "rename" && (!form.name.trim() || charLength(form.name.trim()) > 80)) editorError.value = "班级名称须为1–80个字符。";
    if (mode === "newStudent" || mode === "editStudent") editorError.value = validateStudent(form);
    if (mode === "newStudent" || mode === "password") editorError.value ||= validatePassword(form.password, form.confirmation);
    if (mode === "move") {
      const target = targets.value?.items.find((item) => item.id === form.targetClassId);
      if (classroom.value) editorError.value = validateMoveTarget(classroom.value, target, form.targetYear, form.mode);
    }
    if (mode === "teachers") {
      if (candidateId.value || candidateSubject.value !== DEFAULT_SUBJECT) editorError.value = "请先把所选教师和学科添加到列表，或恢复未选择的新增行。";
      const keys = teacherDraft.value.map((x) => `${x.teacherId}:${x.subject.trim()}`);
      const subjectError = teacherDraft.value.map((x) => subjectWriteError(x.subject)).find(Boolean);
      if (subjectError) editorError.value = subjectError;
      if (new Set(keys).size !== keys.length) editorError.value = "同一教师和学科不能重复。";
      if (teacherDraft.value.length > 100) editorError.value = "任教配置最多100项。";
    }
    if (editorError.value) return false;
    if (mode === "teachers" && teacherDraft.value.length === 0 && !(await confirm("保存后将结束全部当前任教关系，是否继续？", "清空任教配置"))) return false;
    if (mode === "editStudent" && form.status === "disabled" && editingStudent.value?.status === "active" && !(await confirm("停用后学生不能登录，旧登录将失效；在班关系及历史答卷保留。", "停用学生账号"))) return false;
    if (!sameWorkspace()) return false;
    saving.value = true;
    try {
      if (mode === "rename") classroom.value = await api.renameClass(classId.value, form.name.trim(), classToken.value);
      if (mode === "newStudent") student.value = await api.createStudent(classId.value, { name: form.name.trim(), loginName: form.loginName, identityNumber: form.identityNumber.trim(), initialPassword: form.password });
      if (mode === "editStudent" && editingStudent.value && "updatedAt" in editingStudent.value) student.value = await api.updateStudent(classId.value, editingStudent.value.id, { name: form.name.trim(), loginName: form.loginName, identityNumber: form.identityNumber.trim(), status: form.status, expectedUpdatedAt: editingStudent.value.updatedAt });
      if (mode === "password" && editingStudent.value) { await api.resetPassword(classId.value, editingStudent.value.id, form.password); detailRefreshNeededId.value = editingStudent.value.id; }
      if (mode === "move" && editingStudent.value && "membershipId" in editingStudent.value) {
        if (form.mode === "transfer") await api.transfer(classId.value, editingStudent.value.id, editingStudent.value.membershipId, form.targetClassId);
        else await api.continueStudent(form.targetClassId, editingStudent.value.id, editingStudent.value.membershipId);
        student.value = null;
      }
      if (mode === "teachers") teachers.value = await api.saveTeachers(classId.value, teacherDraft.value.map(({ teacherId, subject }) => ({ teacherId, subject: subject.trim() })), classToken.value);
      discard();
      notice.value = mode === "password" ? "密码已重置，学生旧登录已失效。系统不会回显密码。" : "已保存。";
      refreshAfterSaveFailed.value = false;
      // A confirmed write is complete even if the following read fails.
      await load();
      if (error.value) { refreshAfterSaveFailed.value = true; notice.value = "已保存，但页面刷新失败。请重试读取，不必重复保存。"; }
      if (mode === "move") void updateQuery({ studentId: undefined });
      if (mode === "newStudent" && student.value) void updateQuery({ studentId: student.value.id });
      return true;
    } catch (failure) {
      if (!sameWorkspace()) return false;
      if (mode === "newStudent" && mayHaveWritten(failure)) editorError.value = "新建结果尚未确认，输入已保留。请先刷新名单核对姓名、学号及账号，再决定是否重试；不要重复新建。";
      else showFailure(failure, true);
      return false;
    }
    finally { saving.value = false; }
  }
  async function reloadEditor() {
    if (!(await confirm("重新加载将放弃当前未保存的输入。", "读取最新资料"))) return;
    const mode = editor.value, id = student.value?.id; discard(); await load();
    if (id) await readStudent(id);
    if (mode) await begin(mode);
  }
  async function toggleStudent() {
    if (!student.value?.canManage || !(await guard.allow())) return;
    const record = student.value;
    const status = record.status === "active" ? "disabled" : "active";
    if (!(await confirm(status === "disabled" ? "停用后学生不能登录，旧登录失效；仍保留在籍关系。" : "启用后可重新登录，旧会话不会恢复。", status === "disabled" ? "停用学生账号" : "启用学生账号"))) return;
    saving.value = true;
    try { student.value = await api.updateStudent(classId.value, record.id, { status, expectedUpdatedAt: record.updatedAt }); notice.value = "账号状态已保存。"; await load(); if (error.value) notice.value = "状态已保存，但列表刷新失败。"; }
    catch (failure) { showFailure(failure); }
    finally { saving.value = false; }
  }
  async function leaveStudent() {
    if (!student.value?.canManage || !(await guard.allow())) return;
    const record = student.value;
    if (!(await confirm("离班会结束当前关系，保留账号与历史答卷；之后不能从此页面自行认领回来。需调整班级请使用转班或续班。", "办理离班"))) return;
    saving.value = true;
    try { await api.leave(classId.value, record.id, record.membershipId); student.value = null; notice.value = "已办理离班。"; await load(); void updateQuery({ studentId: undefined }); if (error.value) notice.value = "离班已完成，但名单刷新失败。"; }
    catch (failure) { showFailure(failure); }
    finally { saving.value = false; }
  }
  async function archive() {
    if (!(await guard.allow()) || !classroom.value || !(await confirm("归档后班级只读，历史任务与关系保留。", "归档空班级"))) return;
    saving.value = true;
    try { classroom.value = await api.archiveClass(classId.value, classroom.value.updatedAt); notice.value = "班级已归档。"; await load(); if (error.value) notice.value = "归档已完成，但刷新失败。"; }
    catch (failure) { showFailure(failure); }
    finally { saving.value = false; }
  }
  function searchCandidates(raw: string) {
    const keyword = raw.trim().slice(0, 100);
    if (candidateTimer) clearTimeout(candidateTimer);
    candidateTimer = undefined;
    if (!keyword) { void replaceCandidates(""); return; }
    candidateTimer = setTimeout(() => { candidateTimer = undefined; void replaceCandidates(keyword); }, CANDIDATE_SEARCH_DELAY);
  }
  function loadCandidatesNow(raw = "") {
    if (candidateTimer) { clearTimeout(candidateTimer); candidateTimer = undefined; }
    return replaceCandidates(raw.trim().slice(0, 100));
  }
  async function replaceCandidates(keyword: string) {
    if (keyword === loadedKeyword && candidates.value && candidateError.value === "") return;
    if (keyword === pendingKeyword && candidateLoading.value) return;
    const ticket = ++candidateSequence, sourceClassId = classId.value;
    pendingKeyword = keyword; candidateLoadingMore.value = false; candidateLoading.value = true; candidateError.value = "";
    try {
      const result = await api.candidates(sourceClassId, { page: 1, pageSize: CANDIDATE_PAGE_SIZE, keyword });
      if (ticket !== candidateSequence || sourceClassId !== classId.value) return;
      candidates.value = result; candidatePage.value = 1; loadedKeyword = keyword; clearInvalidCandidate();
    } catch (failure) {
      if (ticket === candidateSequence && sourceClassId === classId.value) candidateError.value = liveErrorMessage(failure);
    } finally {
      if (ticket === candidateSequence) { candidateLoading.value = false; if (pendingKeyword === keyword) pendingKeyword = null; }
    }
  }
  async function loadMoreCandidates() {
    const current = candidates.value;
    if (loadedKeyword === null || !current || candidateLoading.value || candidateLoadingMore.value || current.items.length >= current.total) return;
    const ticket = candidateSequence, keyword = loadedKeyword, next = candidatePage.value + 1, sourceClassId = classId.value;
    candidateLoadingMore.value = true;
    try {
      const result = await api.candidates(sourceClassId, { page: next, pageSize: CANDIDATE_PAGE_SIZE, keyword });
      if (ticket !== candidateSequence || sourceClassId !== classId.value || loadedKeyword !== keyword) return;
      const base = candidates.value;
      if (!base || result.items.length === 0) return;
      const seen = new Set(base.items.map((item) => item.id));
      const items = [...base.items];
      for (const item of result.items) if (!seen.has(item.id)) items.push(item);
      candidates.value = { ...result, items, page: next }; candidatePage.value = next;
    } catch (failure) {
      if (ticket === candidateSequence && sourceClassId === classId.value) candidateError.value = liveErrorMessage(failure);
    } finally {
      if (ticket === candidateSequence) candidateLoadingMore.value = false;
    }
  }
  function onCandidateEnd(direction: string) { if (direction === "bottom") void loadMoreCandidates(); }
  function addTeacher() {
    const selected = candidates.value?.items.find((x) => x.id === candidateId.value);
    const subjectError = subjectWriteError(candidateSubject.value);
    const listed = !!selected && assignedPairs.value.has(`${selected.id}:${candidateSubject.value.trim()}`);
    if (!selected || subjectError || listed) { editorError.value = subjectError || "请选择教师并选择任教学科。"; if (listed) candidateId.value = ""; return; }
    teacherDraft.value.push({ teacherId: selected.id, name: selected.name, subject: candidateSubject.value.trim() }); candidateId.value = ""; candidateSubject.value = DEFAULT_SUBJECT; editorError.value = "";
  }
  async function loadTargets(page = 1) {
    targetPage.value = page; targetError.value = ""; form.targetClassId = ""; targets.value = null; const ticket = ++targetSequence;
    if (!validSchoolYear(form.targetYear) || (form.mode === "join" && form.targetYear <= (classroom.value?.schoolYear ?? ""))) { targets.value = null; targetError.value = "续班的目标学年须晚于当前学年，且填写连续的两个年份。"; return; }
    const requestedYear = form.targetYear, sourceClassId = classId.value;
    try { const result = await api.listClasses({ page, pageSize: 20, keyword: targetKeyword.value, schoolYear: requestedYear, scope: "managed", status: "active" }); if (ticket === targetSequence && requestedYear === form.targetYear && sourceClassId === classId.value) targets.value = result; }
    catch (failure) { if (ticket === targetSequence) targetError.value = liveErrorMessage(failure); }
  }
  function moveModeChanged() {
    const year = classroom.value?.schoolYear ?? "";
    form.targetYear = form.mode === "transfer" ? year : `${Number(year.slice(0, 4)) + 1}-${Number(year.slice(5)) + 1}`;
    void loadTargets();
  }
  const title = computed(() => ({ rename: "修改班级名称", newStudent: "新增学生", editStudent: "编辑学生资料", password: "重置学生密码", move: "调整学生班级", teachers: "编辑任教配置" })[editor.value ?? "rename"]);
    return { router, loading, error, notice, classroom, session, can, saving, begin, archive, tab, changeTab, search, searchStudents, students, openStudent, rosterFilters, updateQuery, teachers, editor, editorError, editorErrorCode, reloadEditor, teacherDraft, candidateError, candidateId, candidateOptions, candidateSubject, candidateLoading, searchCandidates, onCandidateEnd, loadMoreCandidates, addTeacher, guard, save, student, studentLoading, closeStudent, canManageStudent, canResetStudent, toggleStudent, leaveStudent, title, form, moveModeChanged, targetKeyword, loadTargets, targetError, targets, classId, targetPage, load, detailRefreshNeededId };
}
