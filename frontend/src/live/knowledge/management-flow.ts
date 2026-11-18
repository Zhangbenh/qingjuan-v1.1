import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useDraftGuard } from "../roster/draft-guard";
import { useQuestionApi } from "../questions/api";
import { knowledgeEditorQuery } from "../questions/knowledge-return";
import { mayHaveWritten } from "../questions/model";
import type { QuestionDetail, QuestionPage, QuestionSummary } from "../questions/types";
import { useKnowledgeApi } from "./api";
import { ancestorIds, draftBody, draftForNode, draftMutable, managementLocation, managementQuery, mutableNode, newNodeDraft, nodeLabels, treeForNodes, validateNodeDraft, type ManagementQuery } from "./management-model";
import type { KnowledgeNode, KnowledgeNodeType, KnowledgeUsage } from "./types";

export function useKnowledgeManagement() {
  const route = useRoute(), router = useRouter(), session = useLiveSession();
  const api = useKnowledgeApi(), questionsApi = useQuestionApi(), owner = session.principalKey;
  const query = computed(() => managementQuery(route.query));
  const catalog = shallowRef<KnowledgeNode[]>([]), canManage = ref(false), catalogLoading = ref(false), catalogError = ref("");
  const selected = shallowRef<KnowledgeNode | null>(null), usage = shallowRef<KnowledgeUsage | null>(null);
  const detailLoading = ref(false), detailError = ref(""), usageError = ref(""), notice = ref("");
  const questions = shallowRef<QuestionPage | null>(null), questionsLoading = ref(false), questionsError = ref("");
  const preview = shallowRef<QuestionDetail | null>(null), previewLoading = ref(false), previewError = ref(""), previewOpen = ref(false);
  const editor = ref<"create" | "edit" | null>(null), editingNode = shallowRef<KnowledgeNode | null>(null);
  const draft = reactive(newNodeDraft()), baseline = ref("");
  const editorError = ref(""), editorErrorCode = ref(""), saving = ref(false), uncertain = ref(false), uncertainChecked = ref(false);
  const search = reactive({ keyword: query.value.keyword, availability: query.value.availability });
  const questionSearch = reactive({ keyword: query.value.questionKeyword, status: query.value.questionStatus });
  const signature = () => JSON.stringify(draft);
  const dirty = computed(() => !!editor.value && signature() !== baseline.value);
  const disabled = computed(() => saving.value || session.busy || session.checking || !!session.error || !canManage.value || uncertain.value);
  const nodes = computed(() => new Map(catalog.value.map((node) => [node.id, node])));
  const tree = computed(() => treeForNodes(catalog.value, query.value.keyword, query.value.availability));
  const expandedIds = computed(() => [...new Set([...catalog.value.filter((node) => node.nodeType === "book").map((node) => node.id), ...ancestorIds(query.value.nodeId, catalog.value), ...(query.value.keyword ? catalog.value.filter((node) => node.nodeType !== "point").map((node) => node.id) : [])])]);
  const selectedPath = computed(() => selected.value ? ancestorIds(selected.value.id, catalog.value).map((id) => nodes.value.get(id)!).filter(Boolean) : []);
  const parent = computed(() => draft.parentId ? nodes.value.get(draft.parentId) : null);
  const inactiveAncestor = computed(() => [...selectedPath.value].reverse().find((node) => node.id !== selected.value?.id && node.status === "inactive"));
  let catalogSequence = 0, detailSequence = 0, questionSequence = 0, previewSequence = 0;
  let catalogController: AbortController | undefined, detailController: AbortController | undefined, questionController: AbortController | undefined, previewController: AbortController | undefined;
  let alive = true;
  const ready = () => alive && !!session.user && !session.checking && !session.error && session.principalKey === owner;

  function closeEditor() { editor.value = null; editingNode.value = null; editorError.value = ""; editorErrorCode.value = ""; uncertain.value = false; uncertainChecked.value = false; }
  const guard = useDraftGuard(dirty, saving, () => save(), closeEditor);
  onBeforeRouteUpdate(async (to, from) => JSON.stringify(to.query) === JSON.stringify(from.query) || !editor.value || await guard.allow());

  async function updateQuery(patch: Partial<ManagementQuery>) {
    if (!(await guard.allow())) return;
    await router.replace({ path: "/live/teacher/knowledge", query: managementLocation({ ...query.value, ...patch }) });
  }
  async function loadCatalog() {
    if (!ready()) return;
    catalogController?.abort(); const controller = new AbortController(); catalogController = controller; const ticket = ++catalogSequence;
    catalogLoading.value = true; catalogError.value = "";
    try {
      const result = await api.list(controller.signal);
      if (ticket !== catalogSequence) return;
      catalog.value = result.items; canManage.value = result.permissions?.canManage === true;
      if (uncertain.value) uncertainChecked.value = true;
      if (!editor.value && !saving.value && !route.query.nodeId && !query.value.nodeId) {
        const first = result.items.filter((node) => node.nodeType === "book").sort((a, b) => a.sortOrder - b.sortOrder || a.id.localeCompare(b.id))[0];
        if (first) await router.replace({ query: managementLocation({ ...query.value, nodeId: first.id }) });
      }
    } catch (failure) {
      if (ticket === catalogSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) catalogError.value = liveErrorMessage(failure);
    } finally { if (ticket === catalogSequence) catalogLoading.value = false; }
  }
  async function loadSelected() {
    if (!ready()) return;
    detailController?.abort(); const controller = new AbortController(); detailController = controller; const ticket = ++detailSequence, id = query.value.nodeId;
    selected.value = null; usage.value = null; detailError.value = ""; usageError.value = ""; detailLoading.value = false;
    if (!id) { if (route.query.nodeId) detailError.value = "目录编号无效，请在左侧重新选择。"; return; }
    detailLoading.value = true;
    const [record, counts] = await Promise.allSettled([api.get(id, controller.signal), api.usage(id, controller.signal)]);
    if (ticket !== detailSequence || controller.signal.aborted || query.value.nodeId !== id) return;
    if (record.status === "fulfilled") selected.value = record.value;
    else if (!(record.reason instanceof StaleSessionError)) detailError.value = liveErrorMessage(record.reason);
    if (counts.status === "fulfilled") usage.value = counts.value;
    else if (!(counts.reason instanceof StaleSessionError)) usageError.value = liveErrorMessage(counts.reason);
    detailLoading.value = false;
  }
  async function loadQuestions() {
    questionController?.abort(); const controller = new AbortController(); questionController = controller; const ticket = ++questionSequence;
    questions.value = null; questionsError.value = ""; questionsLoading.value = false;
    if (!ready() || query.value.tab !== "questions" || !query.value.nodeId) return;
    questionsLoading.value = true;
    try {
      const result = await questionsApi.list({ page: query.value.questionPage, pageSize: 20, keyword: query.value.questionKeyword, status: query.value.questionStatus, knowledgeNodeIds: [query.value.nodeId], knowledgeMatch: "any" }, controller.signal);
      if (ticket === questionSequence) questions.value = result;
    } catch (failure) {
      if (ticket === questionSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) questionsError.value = liveErrorMessage(failure);
    } finally { if (ticket === questionSequence) questionsLoading.value = false; }
  }
  async function selectNode(node: KnowledgeNode) { await updateQuery({ nodeId: node.id, questionPage: 1 }); }
  async function setTab(value: string | number) { if (value === "info" || value === "questions") await updateQuery({ tab: value }); }
  async function searchTree() { await updateQuery({ keyword: search.keyword, availability: search.availability }); }
  async function searchQuestions() { await updateQuery({ questionKeyword: questionSearch.keyword, questionStatus: questionSearch.status, questionPage: 1 }); }
  async function questionPage(page: number) { await updateQuery({ questionPage: page }); }
  function initDraft(value: ReturnType<typeof newNodeDraft>) { Object.assign(draft, value); baseline.value = signature(); editorError.value = ""; editorErrorCode.value = ""; uncertain.value = false; uncertainChecked.value = false; }
  async function beginEdit() {
    if (!selected.value || disabled.value || !(await guard.allow())) return;
    editingNode.value = selected.value; initDraft(draftForNode(selected.value)); editor.value = "edit";
  }
  async function beginCreate(type?: KnowledgeNodeType) {
    if (disabled.value || !(await guard.allow())) return;
    const current = selected.value;
    const kind = type ?? (current ? ({ book: "unit", unit: "lesson", lesson: "point", point: "point" } as const)[current.nodeType] : "book");
    const parentId = kind === "book" ? null : current?.nodeType === "point" ? current.parentId : current?.id ?? null;
    if (kind !== "book" && !parentId) return;
    const siblings = catalog.value.filter((node) => node.parentId === parentId);
    initDraft(newNodeDraft(kind, parentId, Math.min(2_147_483_647, Math.max(0, ...siblings.map((node) => node.sortOrder)) + 1)));
    editingNode.value = null; editor.value = "create";
  }
  async function save() {
    if (disabled.value || !editor.value) return false;
    editorError.value = validateNodeDraft(draft, catalog.value, editingNode.value?.id);
    if (editorError.value) return false;
    const mode = editor.value, record = editingNode.value, body = mode === "create" ? draftBody(draft) : draftMutable(draft);
    if (mode === "edit" && (!record || !record.updatedAt)) { editorError.value = "编辑令牌缺失，请重新读取目录。"; return false; }
    saving.value = true; editorErrorCode.value = "";
    try {
      const result = mode === "create" ? await api.create(draftBody(draft)) : await api.update(record!.id, body, record!.updatedAt!);
      baseline.value = signature(); closeEditor(); selected.value = result; notice.value = "目录已保存。";
      await loadCatalog();
      if (!guard.pending.value && query.value.nodeId !== result.id) await router.replace({ query: managementLocation({ ...query.value, nodeId: result.id, questionPage: 1 }) });
      await loadSelected(); await loadQuestions(); return true;
    } catch (failure) {
      if (!alive || session.principalKey !== owner) return false;
      editorError.value = liveErrorMessage(failure); editorErrorCode.value = failure instanceof LiveApiError ? failure.code : "";
      if (mayHaveWritten(failure)) { uncertain.value = true; uncertainChecked.value = false; editorError.value = "保存结果尚未确认。请先重新读取目录核对，不要直接重复保存。"; }
      return false;
    } finally { saving.value = false; }
  }
  async function reloadEditor() {
    if (!editingNode.value || saving.value) return;
    try { await ElMessageBox.confirm("读取最新节点将放弃当前抽屉中未保存的修改。", "读取最新目录", { confirmButtonText: "读取最新", cancelButtonText: "继续编辑", closeOnClickModal: false }); }
    catch { return; }
    try { const result = await api.get(editingNode.value.id); editingNode.value = result; initDraft(draftForNode(result)); await loadCatalog(); await loadSelected(); }
    catch (failure) { editorError.value = liveErrorMessage(failure); }
  }
  function acknowledgeUncertain() { if (uncertainChecked.value) { uncertain.value = false; uncertainChecked.value = false; editorError.value = "请核对目录中是否已经存在刚才的内容，再决定是否保存。"; } }
  async function beforeClose(done: () => void) { if (await guard.allow()) done(); }
  async function toggleStatus() {
    if (!selected.value || disabled.value || !(await guard.allow())) return;
    const id = selected.value.id, requested = selected.value.status === "active" ? "inactive" : "active";
    saving.value = true; detailError.value = ""; let patchStarted = false;
    try {
      const [record, counts] = await Promise.all([api.get(id), api.usage(id)]);
      if (!ready() || query.value.nodeId !== id) return;
      if (record.updatedAt !== counts.nodeUpdatedAt) throw new Error("目录在读取期间已更新，请重新读取后操作。");
      if (record.status === requested) { notice.value = "目录状态已更新，请核对最新内容。"; await loadCatalog(); await loadSelected(); return; }
      const total = counts.catalogQuestions?.total ?? counts.myQuestions.total;
      const explanation = requested === "inactive"
        ? `停用“${record.name}”后，覆盖的${counts.coveredPointCount}个具体知识点将不能新增选择。${counts.catalogQuestions ? "全库" : "我的"}关联题目共${total}道（含归档，按题去重）。已有题目关联和历史试卷保留。统计时间：${formatTime(counts.asOf)}。`
        : `确认启用“${record.name}”？启用父级不会自动启用单独停用的子节点。${record.parentId && !nodes.value.get(record.parentId)?.effectiveActive ? "其上级当前不可用，启用后仍不能新增选择。" : "整条上级链启用后，具体知识点才可新增选择。"}`;
      try { await ElMessageBox.confirm(explanation, requested === "inactive" ? "停用目录" : "启用目录", { confirmButtonText: requested === "inactive" ? "确认停用" : "确认启用", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); }
      catch { return; }
      if (!ready() || query.value.nodeId !== id) return;
      patchStarted = true;
      await api.update(id, { ...mutableNode(record), status: requested }, record.updatedAt!);
      notice.value = requested === "inactive" ? "目录已停用，原有关联与历史试卷保留。" : "目录已启用。";
      await loadCatalog(); await loadSelected(); await loadQuestions();
    } catch (failure) {
      if (!alive || session.principalKey !== owner || failure instanceof StaleSessionError && !patchStarted) return;
      detailError.value = patchStarted && mayHaveWritten(failure) ? "启停结果尚未确认，请先读取最新节点核对，不要重复提交。" : liveErrorMessage(failure);
    } finally { saving.value = false; }
  }
  async function openPreview(id: string) {
    previewController?.abort(); const controller = new AbortController(); previewController = controller; const ticket = ++previewSequence;
    previewOpen.value = true; preview.value = null; previewLoading.value = true; previewError.value = "";
    try { const result = await questionsApi.get(id, controller.signal); if (ticket === previewSequence) preview.value = result; }
    catch (failure) { if (ticket === previewSequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) previewError.value = liveErrorMessage(failure); }
    finally { if (ticket === previewSequence) previewLoading.value = false; }
  }
  function closePreview() { previewSequence++; previewController?.abort(); previewOpen.value = false; preview.value = null; }
  async function editQuestion(row: QuestionSummary | QuestionDetail) {
    if (!(await guard.allow())) return;
    await router.push({ path: `/live/teacher/questions/${row.id}/edit`, query: knowledgeEditorQuery({ ...query.value, tab: "questions", nodeId: selected.value!.id }) });
  }
  async function copyId() {
    if (!selected.value) return;
    try { await navigator.clipboard.writeText(selected.value.id); notice.value = "知识点编号已复制。"; }
    catch { detailError.value = "浏览器暂不允许复制，请选中下方编号手工复制。"; }
  }
  const formatTime = (time?: string) => time ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(time)) : "—";
  watch(() => JSON.stringify(route.query), () => { Object.assign(search, { keyword: query.value.keyword, availability: query.value.availability }); Object.assign(questionSearch, { keyword: query.value.questionKeyword, status: query.value.questionStatus }); });
  watch(() => JSON.stringify([query.value.nodeId, session.user?.id, session.checking, session.error, session.scopeEpoch]), () => { if (ready()) void loadSelected(); }, { immediate: true });
  watch(() => JSON.stringify([query.value.nodeId, query.value.tab, query.value.questionPage, query.value.questionKeyword, query.value.questionStatus, session.user?.id, session.checking, session.error]), () => { if (ready()) void loadQuestions(); }, { immediate: true });
  watch(() => JSON.stringify([session.user?.id, session.checking, session.error, session.scopeEpoch]), () => {
    if (session.principalKey !== owner) { catalog.value = []; canManage.value = false; selected.value = null; usage.value = null; questions.value = null; closeEditor(); closePreview(); }
    else if (ready()) void loadCatalog();
  }, { immediate: true });
  onUnmounted(() => { alive = false; catalogSequence++; detailSequence++; questionSequence++; previewSequence++; [catalogController, detailController, questionController, previewController].forEach((controller) => controller?.abort()); });
  return { route, query, catalog, nodes, canManage, catalogLoading, catalogError, selected, usage, detailLoading, detailError, usageError, notice, tree, expandedIds, selectedPath, inactiveAncestor,
    questions, questionsLoading, questionsError, questionSearch, preview, previewLoading, previewError, previewOpen, editor, editingNode, draft, dirty, editorError, editorErrorCode, saving, disabled, uncertain, uncertainChecked, search, parent, guard,
    loadCatalog, loadSelected, loadQuestions, selectNode, setTab, searchTree, searchQuestions, questionPage, beginCreate, beginEdit, save, reloadEditor, acknowledgeUncertain, beforeClose, toggleStatus, openPreview, closePreview, editQuestion, copyId, formatTime, nodeLabels };
}
