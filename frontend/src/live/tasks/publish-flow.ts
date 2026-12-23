import { computed, inject, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { registerExitCheck } from "../roster/draft-guard";
import { useRosterApi } from "../roster/api";
import { usePaperApi } from "../papers/api";
import { assertPaperDetail, draftFromPaper, validId } from "../papers/model";
import { mayHaveWritten } from "../questions/model";
import type { ClassSummary } from "../types";
import type { StudentBasic } from "../roster/types";
import type { PaperDetail, PaperSummary } from "../papers/types";
import { readReturnTo } from "../navigation/return-to";
import { useTaskApi } from "./api";
import { assertPublishResult, assertTaskDetail, normalizePublish } from "./model";
import { clearPending, readPending, writePending } from "./pending";
import { beijingInput, timingFromForm, timingSummary } from "./timing";
import type { PendingPublish, PublishBody, TaskDetail } from "./types";
export interface PublishClass extends ClassSummary { subjectEligible: boolean; qualificationError?: string }
export interface SelectedStudent { id: string; name: string; identityNumber: string; classId: string }
export type AudienceMode = "class" | "students";
const MAX_STUDENTS = 500;

export function usePublishTask() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useTaskApi(), papers = usePaperApi(), roster = useRosterApi();
  const ownerId = session.user?.id ?? "", owner = session.principalKey;
  const form = reactive({ paperId: "", title: "", instructions: "", opensAt: "", closesAt: "", timeLimitMinutes: "" }), initial = JSON.stringify(form);
  const paper = shallowRef<PaperDetail | null>(null), pending = shallowRef<PendingPublish | null>(null), confirmed = shallowRef<TaskDetail | null>(null);
  const error = ref(""), errorCode = ref(""), notice = ref(""), loadingPaper = ref(false), sending = ref(false), checkingResult = ref(false), conflict = ref(false), storageError = ref(false), preview = ref(false), previewPage = ref(1);
  const paperOptions = shallowRef<PaperSummary[]>([]), paperKeyword = ref(""), paperPage = ref(1), paperTotal = ref(0), paperLoading = ref(false);
  const classes = shallowRef<PublishClass[]>([]), classTotal = ref(0), classLoading = ref(false), classError = ref("");
  const classFilters = reactive({ page: 1, keyword: "", schoolYear: "", gradeLevel: undefined as number | undefined });
  const selected = reactive<Record<string, PublishClass>>({});
  const selectedClasses = computed(() => Object.values(selected));
  const audience = ref<AudienceMode>("class");
  const selectedStudents = reactive<Record<string, SelectedStudent>>({});
  // Per class: page, last SUBMITTED keyword and last known total. The total is kept so the pager never sees 0 while a page loads.
  const rosterViews = reactive<Record<string, { page: number; keyword: string; total: number }>>({});
  const activeClassId = ref("");
  const selectedStudentList = computed(() => Object.values(selectedStudents).sort((a, b) => a.identityNumber.localeCompare(b.identityNumber, "zh") || a.id.localeCompare(b.id)));
  const recipientGroups = computed(() => {
    const groups = selectedClasses.value.map((c) => ({ classId: c.id, name: c.name, students: selectedStudentList.value.filter((student) => student.classId === c.id) }));
    const loose = selectedStudentList.value.filter((student) => !groups.some((group) => group.students.some((item) => item.id === student.id)));
    if (loose.length) groups.push({ classId: "", name: "待核对", students: loose });
    return groups;
  });
  const emptyClassMessage = computed(() => {
    if (audience.value !== "students" || !selectedClasses.value.length || selectedStudentList.value.some((student) => !student.classId)) return "";
    const missing = selectedClasses.value.filter((c) => !selectedStudentList.value.some((student) => student.classId === c.id));
    return missing.length ? `${missing.map((c) => c.name).join("、")}还没有选择学生。每个已选班级至少选择一人，或取消该班。` : "";
  });
  const studentRows = shallowRef<StudentBasic[]>([]), studentTotal = ref(0), studentLoading = ref(false), studentError = ref("");
  const studentFilters = reactive({ page: 1, keyword: "" });
  const expected = computed(() => selectedClasses.value.reduce((sum, c) => sum + c.eligibleStudentCount, 0));
  const timingText = computed(() => { try { return timingSummary(pending.value?.body ?? timingFromForm(form)); } catch { return "请核对时间格式与时长。"; } });
  const dirty = computed(() => JSON.stringify(form) !== initial || selectedClasses.value.length > 0 || audience.value === "students" || selectedStudentList.value.length > 0);
  const frozen = computed(() => !!pending.value || sending.value || checkingResult.value || !!confirmed.value || storageError.value);
  const previewDraft = computed(() => paper.value ? draftFromPaper(paper.value) : null);
  const studentLimitMessage = computed(() => audience.value === "students" && selectedStudentList.value.length > MAX_STUDENTS ? `最多 ${MAX_STUDENTS} 人，已选 ${selectedStudentList.value.length} 人。请取消部分学生后再发布。` : "");
  const canPublish = computed(() => !frozen.value && !loadingPaper.value && !conflict.value && !!paper.value && paper.value.questionCount > 0 && paper.value.status !== "archived" && !!form.title.trim() && selectedClasses.value.length > 0 && (audience.value === "class" || selectedStudentList.value.length > 0 && selectedStudentList.value.length <= MAX_STUDENTS && !emptyClassMessage.value));
  let alive = true, paperSequence = 0, classSequence = 0, optionSequence = 0, studentSequence = 0, initializing = true, skipLeave = false, choosingPaper = false, publishConfirmPending = false;
  let paperController: AbortController | undefined, classController: AbortController | undefined, studentController: AbortController | undefined;
  async function confirm(message: string, title: string, confirmButtonText = "确认") {
    try { await ElMessageBox.confirm(message, title, { confirmButtonText, cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return true; } catch { return false; }
  }
  function viewFor(classId: string) { rosterViews[classId] ??= { page: 1, keyword: "", total: 0 }; return rosterViews[classId]!; }
  function clearStudents() {
    Object.keys(selectedStudents).forEach((id) => delete selectedStudents[id]);
    Object.keys(rosterViews).forEach((id) => delete rosterViews[id]);
    activeClassId.value = ""; studentRows.value = []; studentTotal.value = 0; studentFilters.page = 1; studentFilters.keyword = ""; studentError.value = "";
  }
  function clearSelection() { Object.keys(selected).forEach((id) => delete selected[id]); clearStudents(); }
  function sameOwner() { return alive && session.principalKey === owner && session.user?.id === ownerId && !session.error && !session.checking; }
  async function ensureOwner() { if (session.checking || !session.state) await session.ensureSession(); if (!sameOwner()) throw new StaleSessionError(); }
  async function loadPaperOptions() {
    if (!sameOwner() || frozen.value) return;
    const ticket = ++optionSequence; paperLoading.value = true;
    try { const result = await papers.list({ page: paperPage.value, pageSize: 20, keyword: paperKeyword.value, status: "all" }); if (ticket === optionSequence && sameOwner()) { paperOptions.value = result.items; paperTotal.value = result.total; } }
    catch (failure) { if (ticket === optionSequence && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === optionSequence) paperLoading.value = false; }
  }
  async function loadPaper(id = form.paperId, explicit = false) {
    if (!id || !sameOwner() || pending.value || confirmed.value) return;
    paperController?.abort(); const controller = new AbortController(); paperController = controller; const ticket = ++paperSequence;
    loadingPaper.value = true; error.value = ""; errorCode.value = "";
    try {
      const result = await papers.get(id, controller.signal); assertPaperDetail(result);
      if (result.id !== id || result.createdBy !== ownerId) throw new LiveApiError(200, "INVALID_RESPONSE", "试卷响应对象不匹配，请重新读取。");
      if (!sameOwner() || ticket !== paperSequence || form.paperId !== id) return;
      if (paper.value && !explicit) return; // Background session verification never advances the publication token.
      const previous = paper.value;
      paper.value = result; conflict.value = false;
      if (!form.title || form.title === previous?.title) form.title = result.title;
      if (previous && previous.subject !== result.subject) clearSelection();
      if (result.status === "archived" || !result.items.length) error.value = result.status === "archived" ? "归档试卷不能新发布，请先复制为新草稿。" : "空试卷不能发布，请先完成组卷。";
      await loadClasses();
    } catch (failure) { if (ticket === paperSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) { error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : ""; } }
    finally { if (ticket === paperSequence) loadingPaper.value = false; }
  }
  async function choosePaper(id: string) {
    if (choosingPaper || frozen.value || id === form.paperId) return;
    choosingPaper = true;
    try {
      if (selectedClasses.value.length && !(await confirm("更换试卷会清空已选择的班级，再按新试卷学科核对任教资格。任务名称和说明保留。", "更换发布试卷"))) return;
      if (!sameOwner() || frozen.value) return;
      clearSelection(); paper.value = null; classes.value = []; conflict.value = false; form.paperId = id;
      const returnTo = readReturnTo(route.query);
      await router.replace({ query: { paperId: id, ...(returnTo ? { returnTo } : {}) } }); await loadPaper(id, true);
    } finally { choosingPaper = false; }
  }
  async function rereadPaper() {
    if (frozen.value || !form.paperId || !(await confirm("将重新读取服务器最新试卷并更新发布核对版本。名称、说明和可继续使用的班级选择保留，请重新核对后主动发布。", "重新核对试卷"))) return;
    await loadPaper(form.paperId, true);
    if (!error.value) notice.value = "已读取最新试卷，请重新预览并核对发布范围。";
  }
  async function qualifyClasses(items: ClassSummary[], subject: string, signal?: AbortSignal) {
    const values: PublishClass[] = [];
    // At most 20 classes on a page, and at most 100 restored ids; batches stay bounded.
    for (let offset = 0; offset < items.length; offset += 4) {
      const batch = await Promise.all(items.slice(offset, offset + 4).map(async (c) => {
        try { const assignments = await roster.getTeachers(c.id, signal); return { ...c, subjectEligible: assignments.classId === c.id && assignments.teachers.some((t) => t.teacherId === ownerId && t.subject === subject) }; }
        catch (failure) { if (signal?.aborted || failure instanceof StaleSessionError) throw failure; return { ...c, subjectEligible: false, qualificationError: "任教资格读取失败，请刷新核对" }; }
      }));
      values.push(...batch);
    }
    return values;
  }
  async function selectClassesById(classIds: string[]) {
    if (!paper.value || !sameOwner()) return;
    const missing = classIds.filter((id) => !classes.value.some((item) => item.id === id) && !selected[id]);
    if (!missing.length) return;
    const subject = paper.value.subject;
    const found: ClassSummary[] = [];
    for (let offset = 0; offset < missing.length; offset += 4) {
      const batch = await Promise.all(missing.slice(offset, offset + 4).map(async (id) => {
        try { const detail = await roster.getClass(id); return detail.id === id ? detail : null; }
        catch (failure) { if (failure instanceof StaleSessionError) throw failure; return null; }
      }));
      batch.forEach((item) => { if (item) found.push(item); });
    }
    if (!sameOwner() || paper.value.subject !== subject) return;
    const qualified = await qualifyClasses(found, subject);
    if (!sameOwner() || paper.value?.subject !== subject) return;
    qualified.forEach((item) => { selected[item.id] = item; });
    if (found.length !== missing.length) classError.value = "有已选班级不在当前列表页，且按编号读取失败。请翻页或刷新后再核对。";
  }
  async function loadClasses() {
    if (!paper.value || !sameOwner() || frozen.value) return;
    classController?.abort(); const controller = new AbortController(); classController = controller; const ticket = ++classSequence, subject = paper.value.subject;
    classLoading.value = true; classError.value = ""; classes.value = [];
    try {
      if (classFilters.schoolYear && !/^\d{4}-\d{4}$/.test(classFilters.schoolYear)) throw new Error("学年格式如2026-2027。");
      const result = await roster.listClasses({ page: classFilters.page, pageSize: 20, keyword: classFilters.keyword, status: "active", scope: "teaching", ...(classFilters.schoolYear ? { schoolYear: classFilters.schoolYear } : {}), ...(classFilters.gradeLevel ? { gradeLevel: classFilters.gradeLevel } : {}) }, controller.signal);
      const values = await qualifyClasses(result.items, subject, controller.signal);
      if (!sameOwner() || ticket !== classSequence || paper.value?.subject !== subject) return;
      classes.value = values; classTotal.value = result.total;
      values.forEach((c) => { if (selected[c.id]) selected[c.id] = c; });
    } catch (failure) { if (ticket === classSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) classError.value = liveErrorMessage(failure); }
    finally { if (ticket === classSequence) classLoading.value = false; }
  }
  function classReason(c: PublishClass) {
    return c.qualificationError || (!c.subjectEligible ? "当前没有本卷学科任教关系" : c.eligibleStudentCount < 1 ? "没有正常在籍学生" : selectedClasses.value.length >= 100 && !selected[c.id] ? "最多选择100个班级" : selectedClasses.value.length && selectedClasses.value[0]!.schoolYear !== c.schoolYear ? "一次发布仅能选择同一学年" : "");
  }
  function classTag(c: PublishClass) {
    if (audience.value !== "students") return `${c.name} · ${c.eligibleStudentCount}人`;
    const count = selectedStudentList.value.filter((student) => student.classId === c.id).length;
    return count ? `${c.name} · 已选 ${count} 人` : `${c.name} · 尚未选人`;
  }
  function classNeedsStudents(c: PublishClass) {
    return audience.value === "students" && !selectedStudentList.value.some((student) => !student.classId) && !selectedStudentList.value.some((student) => student.classId === c.id);
  }
  function removeClassStudents(classId: string) {
    Object.values(selectedStudents).forEach((student) => { if (student.classId === classId) delete selectedStudents[student.id]; });
    delete rosterViews[classId];
    if (activeClassId.value !== classId) return;
    studentRows.value = []; studentTotal.value = 0; studentError.value = ""; activeClassId.value = "";
    const next = selectedClasses.value[0]?.id ?? "";
    if (next) showClassRoster(next);
  }
  function toggleClass(c: PublishClass, checked: boolean) {
    if (frozen.value) return;
    if (!checked) { delete selected[c.id]; if (audience.value === "students") removeClassStudents(c.id); return; }
    const failure = classReason(c); if (failure) { classError.value = failure; return; }
    selected[c.id] = c;
    if (audience.value !== "students") return;
    viewFor(c.id);
    if (!activeClassId.value) showClassRoster(c.id);
  }
  function setAudience(next: AudienceMode) {
    if (frozen.value || next === audience.value) return;
    if (next === "class") { audience.value = "class"; clearStudents(); return; }
    audience.value = "students";
    const first = selectedClasses.value[0]?.id ?? "";
    if (first) showClassRoster(first);
  }
  function showClassRoster(classId: string) {
    if (frozen.value || audience.value !== "students" || !selected[classId]) return;
    const switching = activeClassId.value !== classId;
    if (switching && activeClassId.value) viewFor(activeClassId.value).page = studentFilters.page;
    activeClassId.value = classId;
    const next = viewFor(classId);
    // Page and total are set together so the pager never clamps a remembered page 2 against a total of 0.
    studentFilters.page = next.page; studentFilters.keyword = next.keyword; studentTotal.value = next.total;
    // Rows belong to one class: never show the previous class's students under another class.
    if (switching) studentRows.value = [];
    void loadStudents(classId);
  }
  // Commits the typed keyword (search button / Enter) and returns to page 1. Page turns never commit it.
  function searchStudents() {
    if (frozen.value || audience.value !== "students" || !activeClassId.value) return Promise.resolve();
    viewFor(activeClassId.value).keyword = studentFilters.keyword; studentFilters.page = 1;
    return loadStudents();
  }
  async function loadStudents(classId = activeClassId.value) {
    if (audience.value !== "students" || !classId || !selected[classId] || !sameOwner() || frozen.value) return;
    const view = viewFor(classId);
    view.page = studentFilters.page;
    studentController?.abort(); const controller = new AbortController(); studentController = controller; const ticket = ++studentSequence;
    // Keep the current rows and total while loading: clearing the total makes the pager jump back to page 1.
    studentLoading.value = true; studentError.value = "";
    try {
      const result = await roster.listStudents(classId, { page: view.page, pageSize: 20, keyword: view.keyword, status: "active" }, controller.signal);
      if (!sameOwner() || ticket !== studentSequence || audience.value !== "students" || activeClassId.value !== classId) return;
      studentRows.value = result.items; studentTotal.value = result.total; view.total = result.total;
    } catch (failure) { if (ticket === studentSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) { studentRows.value = []; studentError.value = liveErrorMessage(failure); } }
    finally { if (ticket === studentSequence) studentLoading.value = false; }
  }
  function toggleStudent(row: StudentBasic, checked: boolean) {
    if (frozen.value || row.status !== "active") return;
    if (!checked) { delete selectedStudents[row.id]; return; }
    selectedStudents[row.id] = { id: row.id, name: row.name, identityNumber: row.identityNumber, classId: row.classId };
  }
  async function resolveStudentLabels(classId: string) {
    const missing = () => Object.values(selectedStudents).some((student) => !student.name || !student.classId);
    if (audience.value !== "students" || !missing()) return;
    let page = 1, total = 1;
    while ((page - 1) * 100 < total && missing() && page <= 20) {
      const result = await roster.listStudents(classId, { page, pageSize: 100, keyword: "", status: "active" });
      total = result.total;
      result.items.forEach((row) => {
        const current = selectedStudents[row.id];
        if (current && (!current.name || !current.classId)) selectedStudents[row.id] = { id: row.id, name: current.name || row.name, identityNumber: current.identityNumber || row.identityNumber, classId: current.classId || classId };
      });
      page += 1;
    }
  }
  async function restoreEditablePublish(body: PublishBody) {
    if (body.studentIds?.length) audience.value = "students";
    if (!paper.value) await loadPaper(body.paperId, true); else await loadClasses();
    body.classIds.forEach((id) => { const found = classes.value.find((item) => item.id === id) ?? selected[id]; if (found) selected[found.id] = found; });
    await selectClassesById(body.classIds);
    const placed = new Map((body.studentClasses ?? []).map((item) => [item.studentId, item.classId]));
    body.studentIds?.forEach((id) => { if (!selectedStudents[id]) selectedStudents[id] = { id, name: "", identityNumber: "", classId: placed.get(id) ?? "" }; });
    if (audience.value !== "students") return;
    for (const classId of body.classIds) { if (selected[classId]) await resolveStudentLabels(classId); }
    const first = body.classIds.find((id) => selected[id]);
    if (first) showClassRoster(first);
  }
  function validate() {
    if (!paper.value || paper.value.id !== form.paperId || paper.value.createdBy !== ownerId) return "请先读取并核对试卷。";
    if (paper.value.status === "archived" || !paper.value.items.length) return "请选择非空且未归档的试卷。";
    try { timingFromForm(form); } catch (failure) { return liveErrorMessage(failure); }
    if (!form.title.trim() || Array.from(form.title.trim()).length > 200) return "任务名称须为1–200个字符。";
    if (Array.from(form.instructions).length > 10000) return "任务说明不能超过10000个字符。";
    if (!selectedClasses.value.length || selectedClasses.value.length > 100 || new Set(selectedClasses.value.map((c) => c.schoolYear)).size !== 1 || selectedClasses.value.some((c) => c.status !== "active" || !c.subjectEligible || !!c.qualificationError || c.eligibleStudentCount < 1)) return "请核对同学年、同学科且有正常在籍学生的班级。";
    if (audience.value === "students" && emptyClassMessage.value) return emptyClassMessage.value;
    if (audience.value === "students" && selectedStudentList.value.some((student) => !student.classId || !selected[student.classId])) return "还有学生没有对上已选班级，请重新核对后再发布。";
    if (audience.value === "students" && (!selectedStudentList.value.length || selectedStudentList.value.length > MAX_STUDENTS)) return "请至少选择一名学生，且一次不超过500人。";
    return "";
  }
  async function openTask(task: Pick<TaskDetail, "taskId"> | null = confirmed.value ?? (pending.value?.phase === "confirmed" ? { taskId: pending.value.body.requestId } : null)) {
    if (!task) return;
    skipLeave = true;
    try {
      const expectedPath = `/live/teacher/tasks/${task.taskId}/overview`;
      const returnTo = readReturnTo(route.query);
      const result = await router.push(returnTo ? { path: expectedPath, query: { returnTo } } : expectedPath);
      if (result || session.principalKey !== owner || session.user?.id !== ownerId || router.currentRoute.value.path !== expectedPath) throw new Error("任务已发布，页面跳转未完成，请使用打开任务重试。");
      clearPending(ownerId);
    } catch (failure) { error.value = `任务已发布。${liveErrorMessage(failure)}`; }
    finally { skipLeave = false; }
  }
  function acceptTask(task: TaskDetail) {
    confirmed.value = task;
    if (pending.value) {
      pending.value = { ...pending.value, phase: "confirmed", taskId: task.taskId };
      try { writePending(pending.value); } catch { notice.value = "任务已发布；本标签页的恢复记录更新失败，请保留任务编号并打开任务。"; }
    }
    error.value = ""; errorCode.value = "";
  }
  async function sendFrozen(firstAttempt = false) {
    const record = pending.value; if (!record || record.phase === "confirmed" || sending.value || checkingResult.value || confirmed.value) return;
    let resumeExpired: PublishBody | null = null, resumeScope: PublishBody | null = null;
    sending.value = true; error.value = "";
    try {
      await ensureOwner(); const result = await api.publish(record.body); await ensureOwner(); assertPublishResult(result, record.body, ownerId);
      acceptTask(result.task); notice.value = result.replayed ? "已核对原发布结果，没有重复建立任务。" : "任务已发布，接收名单已固定。";
      await openTask(result.task);
    } catch (failure) {
      if (confirmed.value) { error.value = `任务已发布，请打开任务。${liveErrorMessage(failure)}`; return; }
      error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : "";
      if (failure instanceof LiveApiError && failure.code === "PUBLISH_WINDOW_EXPIRED") {
        if (sameOwner() && pending.value?.body.requestId === record.body.requestId && pending.value.phase === "pending") {
          try { if (clearPending(ownerId, record.body.requestId)) { pending.value = null; conflict.value = false; resumeExpired = record.body; error.value = "发布窗口已截止，服务器确认原请求未建立任务。设置已保留；请调整时间，再主动确认新发布。"; } }
          catch { storageError.value = true; error.value = "发布窗口已截止，但恢复记录暂不能安全更新。请保留原编号，恢复存储后核对。"; }
        }
      }
      else if (failure instanceof LiveApiError && failure.code === "SCOPE_CONFLICT" && sameOwner() && pending.value?.body.requestId === record.body.requestId && pending.value.phase === "pending") {
        const kept = record.body;
        try { if (clearPending(ownerId, record.body.requestId)) { pending.value = null; conflict.value = false; resumeScope = kept; error.value = "接收范围未通过核对，本次没有发布。已保留班级和学生选择，请核对后重新确认。"; } }
        catch { storageError.value = true; error.value = "接收范围未通过核对，但恢复记录暂不能安全更新。请保留原编号，恢复存储后核对。"; }
      }
      else if (mayHaveWritten(failure)) error.value = "发布结果尚未确认，原编号和参数已保留。请核对结果，或主动使用同一请求重试；不要另建发布。";
      else if (failure instanceof LiveApiError && failure.code === "UPDATE_CONFLICT") {
        conflict.value = true;
        if (firstAttempt) { clearPending(ownerId); pending.value = null; }
      }
      else if (firstAttempt && failure instanceof LiveApiError && failure.code !== "PUBLISH_REQUEST_CONFLICT") {
        // A definitive first-attempt refusal committed no task. Keep the preview token and form, never rebase silently.
        clearPending(ownerId); pending.value = null;
      }
    } finally {
      sending.value = false;
      if (resumeExpired && sameOwner() && !pending.value && form.paperId === resumeExpired.paperId) {
        const message = error.value;
        await restoreEditablePublish(resumeExpired);
        if (sameOwner() && !pending.value && form.paperId === resumeExpired.paperId) {
          if (error.value !== message && error.value) error.value = `${message} 重新读取试卷失败：${error.value}`; else error.value = message;
          notice.value = selectedClasses.value.length ? "原请求已明确拒绝。请重新核对试卷、时间和接收范围，再主动发布。" : "原请求已明确拒绝，时间和任务信息保留。请重新预览试卷、选择班级并调整时间，再主动发布。";
        }
      }
      if (resumeScope && sameOwner() && !pending.value) {
        const message = error.value;
        await restoreEditablePublish(resumeScope);
        if (sameOwner() && !pending.value) error.value = error.value && error.value !== message ? `${message} 重新读取失败：${error.value}` : message;
      }
    }
  }
  async function publish() {
    if (publishConfirmPending || frozen.value || conflict.value || loadingPaper.value) return;
    publishConfirmPending = true;
    try {
    error.value = validate(); if (error.value) return;
    const grouped = selectedClasses.value.map((c) => `${c.name}：${selectedStudentList.value.filter((student) => student.classId === c.id).map((student) => `${student.name}（${student.identityNumber}）`).join("、")}`).join("。");
    const recipientText = audience.value === "students" ? `${selectedClasses.value.length}个班的${selectedStudentList.value.length}名学生。${grouped}。服务器会按每个学生当前在籍班级复核，名单和班级对不上则整次不发布，不会改人数` : `${selectedClasses.value.length}个班级，当前预计${expected.value}名学生。服务器将按提交时有效名单固定范围`;
    if (!(await confirm(`将“${form.title.trim()}”发布给${recipientText}。${timingSummary(timingFromForm(form))}。草稿试卷会同时锁定。`, "确认发布任务", "确认发布"))) return;
    if (frozen.value || !sameOwner()) return;
    error.value = validate(); if (error.value) return;
    const body = normalizePublish({ ...timingFromForm(form), requestId: crypto.randomUUID(), paperId: paper.value!.id, expectedPaperUpdatedAt: paper.value!.updatedAt, classIds: selectedClasses.value.map((c) => c.id), ...(audience.value === "students" ? { studentIds: selectedStudentList.value.map((student) => student.id), studentClasses: selectedStudentList.value.map((student) => ({ studentId: student.id, classId: student.classId })) } : {}), title: form.title, instructions: form.instructions });
    const record: PendingPublish = { version: 2, ownerId, body, phase: "pending" };
    try { writePending(record); pending.value = record; }
    catch { storageError.value = true; error.value = "无法保存本标签页的发布恢复记录，尚未发送请求。请允许会话存储后刷新重试。"; return; }
    await sendFrozen(true);
    } finally { publishConfirmPending = false; }
  }
  async function checkResult() {
    const record = pending.value; if (!record || sending.value || checkingResult.value) return;
    checkingResult.value = true; error.value = "";
    try { await ensureOwner(); const result = await api.get(record.body.requestId); await ensureOwner(); assertTaskDetail(result, record.body.requestId, ownerId); assertPublishResult({ task: result, replayed: true }, record.body, ownerId); acceptTask(result); notice.value = "原任务已找到，请打开任务继续。"; }
    catch (failure) { error.value = failure instanceof LiveApiError && failure.code === "RESOURCE_NOT_FOUND" ? "暂未查到任务，仍可能有发布请求在处理中。请保留原编号，主动以同一请求重试。" : liveErrorMessage(failure); }
    finally { checkingResult.value = false; }
  }
  async function retry() { if (!pending.value || pending.value.phase === "confirmed" || conflict.value || sending.value || checkingResult.value || confirmed.value || !(await confirm("将原请求编号、试卷版本、班级、指定学生、名称、说明和时间设置原样重试。服务器会核对已有结果，避免重复建立任务。", "重试原发布请求", "同一请求重试"))) return; await sendFrozen(); }
  async function recheckPendingVersion() {
    const record = pending.value;
    if (!record || record.phase === "confirmed" || sending.value || checkingResult.value || !conflict.value) return;
    checkingResult.value = true; error.value = "";
    try {
      await ensureOwner(); const result = await papers.get(record.body.paperId); await ensureOwner(); assertPaperDetail(result);
      if (result.id !== record.body.paperId || result.createdBy !== ownerId) throw new LiveApiError(200, "INVALID_RESPONSE", "试卷响应对象不匹配");
      if (result.status === "archived" || !result.questionCount) throw new Error("原试卷当前不能新发布。原请求编号继续保留，请先核对原任务结果。");
      paper.value = result; preview.value = true;
      if (!(await confirm("已读取最新试卷供预览。仅更换原请求中的试卷核对时间，原请求编号、班级、指定学生、名称、说明和时间设置全部保持。确认后仍需主动重试，已有任务不会被修改。", "重新确认原请求的试卷版本"))) return;
      await ensureOwner();
      const next: PendingPublish = { ...record, body: { ...record.body, expectedPaperUpdatedAt: result.updatedAt } };
      writePending(next); pending.value = next; conflict.value = false; notice.value = "原请求已重新核对试卷版本，请预览确认后主动使用同一请求重试。";
    } catch (failure) { error.value = liveErrorMessage(failure); }
    finally { checkingResult.value = false; }
  }
  async function allowLeave() {
    if (skipLeave || confirmed.value || !dirty.value && !pending.value || session.principalKey !== owner) return true;
    if (sending.value || checkingResult.value || session.checking || session.error) return false;
    try { await ElMessageBox.confirm(pending.value ? "离开不会取消可能已发出的发布。原请求恢复记录继续保留，可回到发布页核对；不会自动再发布。" : "离开将放弃尚未发布的设置，不会自动发布任务。", "离开发布设置", { confirmButtonText: "放弃设置并离开", cancelButtonText: "继续填写", closeOnClickModal: false, type: "warning" }); return true; } catch { return false; }
  }
  const unregister = inject(registerExitCheck, undefined)?.(allowLeave); onBeforeRouteLeave(allowLeave);
  const unload = (event: BeforeUnloadEvent) => { if (!confirmed.value && (dirty.value || pending.value)) { event.preventDefault(); event.returnValue = ""; } };
  if (typeof window !== "undefined") window.addEventListener("beforeunload", unload);
  async function initialize() {
    if (!sameOwner() || !initializing) return;
    initializing = false;
    try {
      const stored = readPending(ownerId);
      if (stored) { pending.value = stored; Object.assign(form, { paperId: stored.body.paperId, title: stored.body.title, instructions: stored.body.instructions, opensAt: beijingInput(stored.body.opensAt), closesAt: beijingInput(stored.body.closesAt), timeLimitMinutes: stored.body.timeLimitMinutes === null ? "" : String(stored.body.timeLimitMinutes) }); notice.value = "已恢复本标签页尚待核对的发布请求，请先核对原结果。"; await checkResult(); return; }
    } catch { storageError.value = true; error.value = "发布恢复记录不可读取或已损坏，尚未发送新请求。请先在任务列表核对；恢复会话存储后再操作。"; return; }
    const id = typeof route.query.paperId === "string" && validId(route.query.paperId) ? route.query.paperId : "";
    if (id) { form.paperId = id; await loadPaper(id, true); }
    await loadPaperOptions();
  }
  watch(() => JSON.stringify([session.user?.id, session.scopeEpoch]), () => { if (initializing) void initialize(); else if (sameOwner() && paper.value && !frozen.value) void loadClasses(); }, { immediate: true });
  onUnmounted(() => { alive = false; paperSequence++; classSequence++; optionSequence++; studentSequence++; paperController?.abort(); classController?.abort(); studentController?.abort(); unregister?.(); if (typeof window !== "undefined") window.removeEventListener("beforeunload", unload); });
  return { route, form, paper, pending, confirmed, error, errorCode, notice, loadingPaper, sending, checkingResult, conflict, storageError, preview, previewPage, paperOptions, paperKeyword, paperPage, paperTotal, paperLoading, classes, classTotal, classLoading, classError, classFilters, selectedClasses, audience, activeClassId, recipientGroups, emptyClassMessage, selectedStudentList, studentRows, studentTotal, studentLoading, studentError, studentFilters, expected, timingText, dirty, frozen, previewDraft, canPublish, loadPaperOptions, choosePaper, rereadPaper, loadClasses, loadStudents, searchStudents, studentLimitMessage, classReason, classTag, classNeedsStudents, toggleClass, setAudience, showClassRoster, toggleStudent, publish, checkResult, retry, recheckPendingVersion, openTask };
}
