import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useDraftGuard } from "../roster/draft-guard";
import { useQuestionApi } from "../questions/api";
import { allBlocks, imageCount, imageKey, mayHaveWritten, validateQuestion } from "../questions/model";
import { validateImageFile } from "../questions/image-validation";
import type { DraftBlock, ImageChoice, MediaAsset, MediaUpload, QuestionDetail, QuestionPage, QuestionType } from "../questions/types";
import { usePaperApi } from "./api";
import { assertPaperDetail, assertPaperSave, draftFromPaper, itemFromQuestion, newPaper, paperFilters, paperQuery, paperTotal, serializePaper, validId, validatePaper } from "./model";
import type { DraftPaperItem, PaperDetail } from "./types";

export function usePaperEditor() {
  const api = usePaperApi(), questions = useQuestionApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const owner = session.principalKey, draft = reactive(newPaper()), assets = reactive<Record<string, MediaAsset>>({});
  const detail = shallowRef<PaperDetail | null>(null), baseline = ref(""), baselineUpdatedAt = ref(""), confirmedId = ref("");
  const loading = ref(false), saving = ref(false), error = ref(""), errorCode = ref(""), notice = ref(""), readFailed = ref(false), committed = ref(false), unavailable = ref(false);
  const leavingToPublish = ref(false);
  const uncertainAction = ref<"" | "save" | "copy" | "archive" | "delete">("");
  const confirmedCopyId = ref("");
  const id = computed(() => typeof route.params.paperId === "string" ? route.params.paperId : "");
  const effectiveId = computed(() => confirmedId.value || id.value), isNew = computed(() => !effectiveId.value);
  const signature = () => JSON.stringify([draft, subjectInput.value]);
  const dirty = computed(() => signature() !== baseline.value);
  const retainedCreateDraft = computed(() => !unavailable.value && uncertainAction.value === "save" && loadedId === "new" && !!confirmedId.value && !detail.value);
  const showDraft = computed(() => !unavailable.value && (isNew.value || detail.value?.id === effectiveId.value || retainedCreateDraft.value));
  const readonly = computed(() => !isNew.value && !retainedCreateDraft.value && (!detail.value || detail.value.status !== "draft" || !detail.value.allowedActions.includes("edit")));
  const uncertain = computed(() => !!uncertainAction.value);
  const disabled = computed(() => readonly.value || loading.value || saving.value || readFailed.value || uncertain.value);
  const selectedKey = ref(""), blankControlKey = ref(0), subjectInput = ref(""), moveTarget = ref("");
  const selected = computed(() => draft.items.find((item) => item.key === selectedKey.value) ?? null);
  const total = computed(() => paperTotal(draft));
  const previewMode = computed(() => route.query.view === "preview");
  const previewPage = computed(() => { const raw = route.query.previewPage; return typeof raw === "string" && /^[1-9][0-9]*$/.test(raw) ? Math.max(1, Math.min(Number(raw), Math.ceil(draft.items.length / 10) || 1)) : 1; });
  const blankPage = computed(() => { const raw = route.query.blankPage; const page = typeof raw === "string" && /^[1-9][0-9]*$/.test(raw) ? Number(raw) : 1; return Math.max(1, Math.min(Math.ceil((selected.value?.question.content.blankCount ?? 0) / 20) || 1, page)); });
  const blankIndices = computed(() => Array.from({ length: Math.min(20, Math.max(0, (selected.value?.question.content.blankCount ?? 0) - (blankPage.value - 1) * 20)) }, (_, i) => (blankPage.value - 1) * 20 + i));
  const choices = computed<ImageChoice[]>(() => {
    const values = new Map<string, DraftBlock>();
    if (selected.value) allBlocks(selected.value.question).filter((b) => b.type === "image").forEach((b) => values.set(imageKey(b), b));
    return [...values].filter(([key]) => key).map(([key, block], index) => ({ key, block, label: `本题图片${index + 1}` }));
  });
  const allPaperBlocks = () => draft.items.flatMap((item) => allBlocks(item.question));
  let alive = true, sequence = 0, loadedId = "", skipRouteId = "", lastRawId = id.value, assetNumber = 0, itemNumber = 0;
  let controller: AbortController | undefined, canonicalTimer: ReturnType<typeof setTimeout> | undefined;
  let changingSubject = false, actionPending = false, addingChosen = false;
  const uploaded = new WeakMap<File, MediaUpload>();
  async function confirm(message: string, title: string) {
    try { await ElMessageBox.confirm(message, title, { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return true; }
    catch { return false; }
  }
  function clearAssets() { Object.values(assets).forEach((asset) => { if (asset.previewUrl) URL.revokeObjectURL(asset.previewUrl); }); Object.keys(assets).forEach((key) => delete assets[key]); }
  function syncSelection() {
    const wanted = typeof route.query.itemId === "string" ? route.query.itemId : "";
    const byQuery = draft.items.find((item) => item.paperItemId === wanted || item.key === wanted);
    selectedKey.value = byQuery?.key ?? (draft.items.some((item) => item.key === selectedKey.value) ? selectedKey.value : draft.items[0]?.key ?? "");
  }
  function apply(record: PaperDetail, keys: Map<string, string> = new Map()) {
    clearAssets(); detail.value = record; confirmedId.value = record.id;
    Object.assign(draft, draftFromPaper(record, keys)); subjectInput.value = draft.subject;
    baseline.value = signature(); baselineUpdatedAt.value = record.updatedAt; loadedId = record.id;
    readFailed.value = false; unavailable.value = false;
    if (uncertainAction.value !== "copy" || confirmedCopyId.value === record.id) { uncertainAction.value = ""; confirmedCopyId.value = ""; }
    syncSelection();
  }
  function discard() {
    if (detail.value) apply(detail.value);
    else { clearAssets(); Object.assign(draft, newPaper()); subjectInput.value = ""; baseline.value = signature(); selectedKey.value = ""; }
    error.value = ""; errorCode.value = "";
  }
  const guard = useDraftGuard(dirty, computed(() => saving.value && !committed.value), () => save(false), discard);
  const listLocation = computed(() => ({ path: "/live/teacher/papers", query: paperQuery(paperFilters(route.query)) }));
  function editorQuery() { return { ...paperQuery(paperFilters(route.query)), ...(selected.value ? { itemId: selected.value.paperItemId ?? selected.value.key } : {}), ...(route.query.view ? { view: route.query.view } : {}), ...(route.query.previewPage ? { previewPage: route.query.previewPage } : {}), ...(route.query.blankPage ? { blankPage: route.query.blankPage } : {}) }; }
  async function canonicalLocation() {
    if (!confirmedId.value) return;
    if (id.value !== confirmedId.value) skipRouteId = confirmedId.value;
    await router.replace({ path: `/live/teacher/papers/${confirmedId.value}/edit`, query: editorQuery() });
  }
  watch(() => JSON.stringify([confirmedId.value, id.value, saving.value, session.busy, session.checking, guard.pending.value, session.principalKey, uncertain.value, dirty.value, leavingToPublish.value]), () => {
    if (canonicalTimer) clearTimeout(canonicalTimer);
    if (!confirmedId.value || confirmedId.value === id.value || saving.value || session.busy || session.checking || guard.pending.value || dirty.value || uncertain.value || leavingToPublish.value || session.principalKey !== owner) return;
    canonicalTimer = setTimeout(() => { if (alive && !saving.value && !session.busy && !guard.pending.value && !dirty.value && !uncertain.value && !leavingToPublish.value && session.user && session.principalKey === owner) void canonicalLocation(); }, 0);
  });
  watch(() => allPaperBlocks().filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey).join("|"), () => {
    const used = new Set(allPaperBlocks().filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey));
    Object.keys(assets).filter((key) => !used.has(key)).forEach((key) => { if (assets[key]!.previewUrl) URL.revokeObjectURL(assets[key]!.previewUrl); delete assets[key]; });
  });
  onBeforeRouteUpdate(async (to, from) => {
    if (to.params.paperId === from.params.paperId || to.params.paperId === confirmedId.value && !dirty.value) return true;
    return guard.allow();
  });
  async function load(afterSave = false, replaceDraft = false) {
    if (!session.user || session.checking || session.error) return;
    if (isNew.value) {
      if (!loadedId) { Object.assign(draft, newPaper()); subjectInput.value = ""; baseline.value = signature(); loadedId = "new"; }
      return;
    }
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, wanted = effectiveId.value;
    loading.value = true; error.value = ""; errorCode.value = "";
    try {
      const result = await api.get(wanted, abort.signal); assertPaperDetail(result);
      if (result.id !== wanted) throw new LiveApiError(200, "INVALID_RESPONSE", "试卷读取响应对象不正确，请停止写入并重新读取核对。");
      if (ticket !== sequence || effectiveId.value !== wanted) return;
      // A background identity check must not rebase either content or action tokens of a dirty draft.
      if (replaceDraft || !dirty.value || loadedId !== wanted) apply(result);
      readFailed.value = false;
      if (afterSave) notice.value = "整卷已保存并重新读取。";
    } catch (failure) {
      if (ticket !== sequence || abort.signal.aborted || failure instanceof StaleSessionError) return;
      if (uncertainAction.value === "delete" && failure instanceof LiveApiError && failure.code === "RESOURCE_NOT_FOUND") {
        uncertainAction.value = ""; baseline.value = signature(); detail.value = null; await router.push(listLocation.value); return;
      }
      error.value = afterSave ? `整卷已保存，但重新读取失败。${liveErrorMessage(failure)}请只重试读取。` : liveErrorMessage(failure);
      errorCode.value = failure instanceof LiveApiError ? failure.code : ""; readFailed.value = true;
      if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { detail.value = null; unavailable.value = true; clearAssets(); }
    } finally { if (ticket === sequence) loading.value = false; }
  }
  watch(() => JSON.stringify([id.value, session.user?.id, session.scopeEpoch]), () => {
    if (lastRawId !== id.value && id.value !== confirmedId.value) { confirmedId.value = ""; detail.value = null; loadedId = ""; uncertainAction.value = ""; readFailed.value = false; unavailable.value = false; clearAssets(); }
    lastRawId = id.value;
    if (skipRouteId && skipRouteId === id.value && session.user) { skipRouteId = ""; syncSelection(); return; }
    void load();
  }, { immediate: true });
  watch(() => route.query.itemId, syncSelection);
  async function ensureOwner() {
    if (session.checking || !session.state) await session.ensureSession();
    if (!alive || session.principalKey !== owner || !session.user || session.error) throw new StaleSessionError();
  }
  function selectItem(item: DraftPaperItem) { selectedKey.value = item.key; return router.replace({ query: { ...route.query, itemId: item.paperItemId ?? item.key, blankPage: undefined } }); }
  async function changeSubject() {
    if (changingSubject || disabled.value) return;
    changingSubject = true;
    try {
      const next = subjectInput.value.trim();
      if (next === draft.subject) { subjectInput.value = draft.subject; return; }
      if (!next || Array.from(next).length > 64) { error.value = "试卷学科须为1–64个字符。"; subjectInput.value = draft.subject; return; }
      if (draft.items.length && !(await confirm("更换学科会清空本地卷内题目，之后需要重新选题；保存整卷前不会修改服务器试卷。", "更换试卷学科"))) { subjectInput.value = draft.subject; return; }
      if (disabled.value) return;
      pickerSequence++; pickerOpen.value = false; pickerData.value = null; pickerPreview.value = null;
      draft.subject = next; subjectInput.value = next; draft.items = []; selectedKey.value = ""; clearAssets();
      await router.replace({ query: { ...route.query, itemId: undefined, blankPage: undefined } });
    } finally { changingSubject = false; }
  }
  function moveItem(index: number, delta: number) { if (disabled.value || index + delta < 0 || index + delta >= draft.items.length) return; const item = draft.items.splice(index, 1)[0]; if (item) draft.items.splice(index + delta, 0, item); }
  function moveTo() {
    const item = selected.value; if (!item || disabled.value) return;
    if (!/^[1-9][0-9]*$/.test(moveTarget.value) || Number(moveTarget.value) > draft.items.length) { error.value = `请输入1–${draft.items.length}的题号。`; return; }
    draft.items.splice(draft.items.indexOf(item), 1); draft.items.splice(Number(moveTarget.value) - 1, 0, item); moveTarget.value = "";
  }
  async function removeItem(index: number) {
    const item = draft.items[index]; if (!item || disabled.value || !(await confirm(`移除第${index + 1}题？整卷保存后才从服务器试卷移除，题库原题保留。`, "移除卷内题目"))) return;
    if (disabled.value || !draft.items.includes(item)) return;
    draft.items.splice(draft.items.indexOf(item), 1);
    if (selectedKey.value === item.key) { const next = draft.items[Math.min(index, draft.items.length - 1)]; if (next) await selectItem(next); else { selectedKey.value = ""; await router.replace({ query: { ...route.query, itemId: undefined } }); } }
  }
  async function addFiles(blocks: DraftBlock[], files: File[]) {
    const item = selected.value; if (!item) return;
    for (const file of files) {
      if (disabled.value || !draft.items.includes(item)) return;
      if (blocks.length >= 200 || imageCount(item.question) >= 4) { error.value = "每题最多四张不同图片，每组最多200个内容块。"; return; }
      const key = `paper-image-${++assetNumber}`;
      assets[key] = { key, file, previewUrl: "", status: "validating", error: "" }; blocks.push({ type: "image", mediaId: "", assetKey: key, alt: "" });
      try {
        await validateImageFile(file);
        if (!alive || session.principalKey !== owner || !allPaperBlocks().some((b) => b.type === "image" && "assetKey" in b && b.assetKey === key)) continue;
        assets[key]!.previewUrl = URL.createObjectURL(file); assets[key]!.status = "ready";
      } catch (failure) { if (alive && assets[key]) { assets[key]!.status = "failed"; assets[key]!.error = liveErrorMessage(failure); } }
    }
  }
  async function retryAsset(key: string) {
    const asset = assets[key]; if (!asset || saving.value) return;
    if (asset.status === "uncertain" && !(await confirm("再次上传可能产生未引用的重复文件，请先核对上次结果。确认重试？", "重新上传图片"))) return;
    try { await validateImageFile(asset.file); asset.status = "ready"; asset.error = ""; }
    catch (failure) { asset.status = "failed"; asset.error = liveErrorMessage(failure); }
  }
  async function uploadAssets() {
    const keys = [...new Set(allPaperBlocks().filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey))];
    for (const key of keys) {
      const asset = assets[key]; if (!asset) throw new Error("图片草稿已失效，请重新选择。");
      if (asset.status === "uncertain") throw new Error("图片上传结果尚未确认，请先确认后重试该图片。");
      await ensureOwner(); let result = uploaded.get(asset.file);
      if (!result) {
        asset.status = "uploading";
        try { result = await questions.upload(asset.file); uploaded.set(asset.file, result); }
        catch (failure) { asset.status = mayHaveWritten(failure) ? "uncertain" : "failed"; asset.error = liveErrorMessage(failure); throw failure; }
      }
      if (!alive || session.principalKey !== owner) throw new StaleSessionError();
      asset.mediaId = result.mediaId; asset.status = "uploaded"; asset.error = "";
      allPaperBlocks().forEach((block) => { if (block.type === "image" && "assetKey" in block && block.assetKey === key) block.mediaId = result!.mediaId; });
    }
  }
  async function save(updateLocation = true): Promise<boolean> {
    if (disabled.value) return false;
    if (subjectInput.value.trim() !== draft.subject) { error.value = "请先确认试卷学科变更，再保存整卷。"; return false; }
    error.value = validatePaper(draft, assets, true, baselineUpdatedAt.value); errorCode.value = "";
    if (error.value) return false;
    saving.value = true; committed.value = false; let phase: "upload" | "paper" = "upload";
    try {
      await uploadAssets(); await ensureOwner(); error.value = validatePaper(draft, {}, false, baselineUpdatedAt.value); if (error.value) return false;
      const body = serializePaper(draft), priorId = effectiveId.value;
      phase = "paper";
      const result = priorId ? await api.update(priorId, body, baselineUpdatedAt.value) : await api.create(body);
      if (!alive || session.principalKey !== owner) throw new StaleSessionError();
      // Retain a confirmed parent ID even if child mapping validation fails. Never POST the same draft again.
      if (!priorId && validId(result?.paper?.id)) confirmedId.value = result.paper.id;
      assertPaperSave(result, body, priorId || undefined);
      const keys = new Map(draft.items.filter((item) => item.paperItemId).map((item) => [item.paperItemId!, item.key]));
      result.itemIdMap.forEach((mapping) => keys.set(mapping.paperItemId, mapping.clientItemKey));
      apply(result.paper, keys); committed.value = true; notice.value = "整卷已保存。";
      if (updateLocation) { await canonicalLocation(); await load(true); }
      return true;
    } catch (failure) {
      error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : "";
      if (phase === "paper" && mayHaveWritten(failure)) { uncertainAction.value = "save"; error.value = "整卷保存结果尚未确认，输入已保留。请先读取试卷或另开列表核对，不要重复创建或保存。"; }
      return false;
    } finally { saving.value = false; }
  }
  async function reload() {
    if (dirty.value && !(await confirm("读取服务器试卷将放弃整卷未保存修改和未提交图片。", "读取最新试卷"))) return;
    // Preserve the target ID, uncertainty kind, draft and old token until a complete read actually succeeds.
    await load(false, true);
  }
  async function allowWriteAgain() {
    if (uncertainAction.value === "copy") {
      if (await confirm("请先在试卷列表核对是否已经生成副本。只有确认未成功后才允许再次复制，重复操作可能生成多份试卷。", "核对复制结果")) { uncertainAction.value = ""; error.value = "请核对后主动再次操作。"; }
    } else if (!effectiveId.value && await confirm("请先在试卷列表核对名称与学科，确认没有创建成功后才能再次新建。", "核对新建结果")) { uncertainAction.value = ""; error.value = "输入已保留，请核对后主动保存。"; }
  }
  async function action(kind: "copy" | "archive" | "delete") {
    if (actionPending || !detail.value || saving.value || loading.value || readFailed.value || uncertain.value || !detail.value.allowedActions.includes(kind)) return;
    actionPending = true;
    try {
      if (kind !== "delete" && !(await guard.allow())) return;
      const record = detail.value; if (!record) return;
      const messages = { copy: ["复制保存的完整试卷，生成新的草稿和卷内编号。", "复制试卷"], archive: ["归档后只读且不能恢复，需要修改时只能复制成新草稿。历史内容与图片保留。", "归档试卷"], delete: ["永久删除这份未发布草稿及其卷内题目，并丢弃本地未保存修改，不能撤销。删除前不会保存本地修改；题库和图片文件保留。", "删除试卷草稿"] };
      if (!(await confirm(messages[kind][0]!, messages[kind][1]!))) return;
      saving.value = true; committed.value = false; error.value = "";
      try {
        await ensureOwner();
        if (kind === "delete") {
          const result = await api.remove(record.id, record.updatedAt);
          if (result.paperId !== record.id || result.deleted !== true) throw new LiveApiError(200, "INVALID_RESPONSE", "删除结果不完整");
          committed.value = true; baseline.value = signature(); await router.push(listLocation.value); return;
        }
        const result = kind === "copy" ? await api.copy(record.id, record.updatedAt) : await api.archive(record.id, record.updatedAt);
        if (!alive || session.principalKey !== owner) throw new StaleSessionError();
        if (kind === "copy" && validId(result?.id) && result.id !== record.id) { confirmedCopyId.value = result.id; confirmedId.value = result.id; }
        assertPaperDetail(result);
        if (kind === "archive" && (result.id !== record.id || result.status !== "archived")) throw new LiveApiError(200, "INVALID_RESPONSE", "归档响应对象或状态不正确");
        if (kind === "copy" && (result.id === record.id || result.status !== "draft" || result.items.some((item) => record.items.some((old) => old.paperItemId === item.paperItemId)))) throw new LiveApiError(200, "INVALID_RESPONSE", "副本编号不正确");
        apply(result); committed.value = true; notice.value = kind === "copy" ? "已复制为新草稿。" : "试卷已归档，不能恢复。";
        await canonicalLocation(); await load(true);
      } catch (failure) {
        error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : "";
        if (mayHaveWritten(failure)) { uncertainAction.value = kind; error.value = kind === "copy" ? "复制结果尚未确认，请先另开试卷列表核对，不要重复复制。" : "操作结果尚未确认，请只读取最新试卷核对，不要重复操作。"; }
      } finally { saving.value = false; }
    } finally { actionPending = false; }
  }
  async function publishPaper() {
    if (leavingToPublish.value || saving.value || loading.value || readFailed.value || uncertain.value || detail.value?.status === "archived") return;
    leavingToPublish.value = true;
    try {
      if (!(await guard.allow())) return;
      // Save/discard decides the complete workspace first; publishing always uses the confirmed server paper.
      const record = detail.value;
      if (!record || !effectiveId.value || record.id !== effectiveId.value || !record.questionCount || record.status === "archived") { error.value = "请先保存一份非空且未归档的试卷，再发布任务。"; return; }
      await router.push({ path: "/live/teacher/tasks/new", query: { paperId: record.id } });
    } finally { leavingToPublish.value = false; }
  }
  async function changeType(value: QuestionType) {
    const item = selected.value; if (!item || disabled.value || value === item.question.content.questionType || !(await confirm("切换题型会重置选项、空位与参考答案，题干保留，只影响本卷。", "切换卷内题型"))) return;
    if (disabled.value || !draft.items.includes(item)) return;
    const c = item.question.content; c.questionType = value; c.options = value === "single" || value === "multiple" ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: "" }] })) : [];
    c.blankCount = value === "blank" ? 1 : 0; c.referenceAnswer = value === "multiple" ? [] : value === "blank" ? [""] : value === "judge" ? "true" : "";
  }
  async function changeBlankCount(value: number | undefined) {
    const item = selected.value; if (!item || disabled.value) return;
    const count = Math.max(1, Math.min(999, Math.floor(value || 1))), c = item.question.content;
    if (count < c.blankCount && !(await confirm("减少空位会移除后面空位的参考答案。", "减少空位"))) { blankControlKey.value++; return; }
    if (!draft.items.includes(item) || disabled.value) return;
    const old = Array.isArray(c.referenceAnswer) ? c.referenceAnswer : []; c.blankCount = count; c.referenceAnswer = Array.from({ length: count }, (_, index) => old[index] ?? "");
  }
  function addOption() { const c = selected.value?.question.content; if (!c || disabled.value) return; const id = Array.from({ length: 20 }, (_, i) => String.fromCharCode(65 + i)).find((id) => !c.options.some((o) => o.id === id)); if (id && c.options.length < 20) c.options.push({ id, content: [{ type: "text", text: "" }] }); }
  async function removeOption(index: number) {
    const item = selected.value, c = item?.question.content, option = c?.options[index]; if (!item || !c || !option || disabled.value || c.options.length <= 2) return;
    if ((Array.isArray(c.referenceAnswer) ? c.referenceAnswer.includes(option.id) : c.referenceAnswer === option.id) && !(await confirm("该选项被参考答案引用，移除后会清除对应答案。", "移除被引用选项"))) return;
    if (disabled.value || !draft.items.includes(item)) return;
    c.options.splice(c.options.indexOf(option), 1); c.referenceAnswer = Array.isArray(c.referenceAnswer) ? c.referenceAnswer.filter((id) => id !== option.id) : c.referenceAnswer === option.id ? "" : c.referenceAnswer;
  }
  function moveOption(index: number, delta: number) { const c = selected.value?.question.content; if (!c || disabled.value) return; const option = c.options.splice(index, 1)[0]; if (option) c.options.splice(index + delta, 0, option); }
  function blankGroup(page: number) { return router.replace({ query: { ...route.query, blankPage: String(page) } }); }
  function setPreview(value: boolean) { return router.replace({ query: { ...route.query, view: value ? "preview" : undefined } }); }
  function setPreviewPage(page: number) { return router.replace({ query: { ...route.query, previewPage: String(page) } }); }

  const pickerOpen = ref(false), pickerLoading = ref(false), pickerAdding = ref(false), pickerError = ref("");
  const pickerForm = reactive({ keyword: "", questionType: "", knowledgeNodeIds: [] as string[], knowledgeMatch: "any" as "any" | "all", page: 1 });
  const pickerData = shallowRef<QuestionPage | null>(null), pickerPreview = shallowRef<QuestionDetail | null>(null);
  const pickerSelectedIds = ref<string[]>([]);
  let pickerSequence = 0, pickerController: AbortController | undefined;
  async function loadPicker() {
    if (!pickerOpen.value || disabled.value || !draft.subject) return;
    pickerController?.abort(); const abort = new AbortController(); pickerController = abort; const ticket = ++pickerSequence, subject = draft.subject;
    pickerLoading.value = true; pickerError.value = ""; pickerPreview.value = null;
    try {
      const result = await questions.list({ page: pickerForm.page, pageSize: 10, keyword: pickerForm.keyword.slice(0, 100), status: "active", subject, ...(pickerForm.questionType ? { questionType: pickerForm.questionType as QuestionType } : {}), ...(pickerForm.knowledgeNodeIds.length ? { knowledgeNodeIds: pickerForm.knowledgeNodeIds, knowledgeMatch: pickerForm.knowledgeMatch } : {}) }, abort.signal);
      if (ticket === pickerSequence && draft.subject === subject) pickerData.value = result;
    } catch (failure) { if (ticket === pickerSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) pickerError.value = liveErrorMessage(failure); }
    finally { if (ticket === pickerSequence) pickerLoading.value = false; }
  }
  async function openPicker() {
    if (disabled.value) return;
    if (!draft.subject) { error.value = "请先设置试卷学科，再从同学科题库选题。"; return; }
    pickerOpen.value = true; pickerForm.page = 1; pickerSelectedIds.value = []; await loadPicker();
  }
  function closePicker() { pickerOpen.value = false; pickerSequence++; pickerController?.abort(); pickerLoading.value = false; pickerPreview.value = null; }
  function togglePicker(id: string, checked: boolean) { pickerSelectedIds.value = checked ? [...new Set([...pickerSelectedIds.value, id])] : pickerSelectedIds.value.filter((value) => value !== id); }
  async function addChosen(ids: string[]) {
    if (addingChosen || disabled.value || pickerAdding.value || !pickerOpen.value) return;
    addingChosen = true;
    try {
      const wanted = [...new Set(ids)]; if (!wanted.length) return;
      if (wanted.length + draft.items.length > 999) { pickerError.value = "整卷最多999题，请减少本次选择。"; return; }
      const subject = draft.subject, ticket = pickerSequence;
      if (wanted.some((id) => draft.items.some((item) => item.sourceQuestionId === id)) && !(await confirm("所选来源题已经在本卷中。再次加入会形成独立副本，确认继续？", "重复来源题"))) return;
      if (disabled.value || ticket !== pickerSequence || subject !== draft.subject || !pickerOpen.value) return;
      pickerAdding.value = true; pickerError.value = "";
      try {
        // Read all full records first. Any failed or changed source leaves the draft and selection untouched.
        const records = await Promise.all(wanted.map((id) => questions.get(id)));
        if (!alive || session.principalKey !== owner || ticket !== pickerSequence || subject !== draft.subject || !pickerOpen.value) return;
        if (disabled.value || records.some((record, index) => record.id !== wanted[index] || record.content.subject !== subject || record.status !== "active" || validateQuestion(record))) throw new Error("部分题目读取失败，或学科、状态、内容已变化。本次没有加入任何题目，请重新查询核对。");
        const items = records.map((record) => itemFromQuestion(record, `new-item-${Date.now()}-${++itemNumber}`));
        draft.items.push(...items); pickerSelectedIds.value = []; await selectItem(items[0]!);
        notice.value = `已将${items.length}道题目副本加入本卷。整卷保存后生效。`;
      } catch (failure) { if (!(failure instanceof StaleSessionError)) pickerError.value = liveErrorMessage(failure); }
      finally { pickerAdding.value = false; }
    } finally { addingChosen = false; }
  }
  async function chooseQuestion(questionId: string, previewOnly = false) {
    if (!previewOnly) return addChosen([questionId]);
    if (disabled.value || pickerAdding.value || !pickerOpen.value) return;
    const ticket = pickerSequence, subject = draft.subject; pickerAdding.value = true; pickerError.value = "";
    try { const record = await questions.get(questionId); if (alive && ticket === pickerSequence && subject === draft.subject && pickerOpen.value) pickerPreview.value = record; }
    catch (failure) { if (!(failure instanceof StaleSessionError)) pickerError.value = liveErrorMessage(failure); }
    finally { pickerAdding.value = false; }
  }
  watch(() => JSON.stringify([session.scopeEpoch, session.user?.id]), () => { if (pickerOpen.value && session.user && !session.checking) void loadPicker(); });
  onUnmounted(() => { alive = false; sequence++; pickerSequence++; controller?.abort(); pickerController?.abort(); if (canonicalTimer) clearTimeout(canonicalTimer); clearAssets(); });
  return { publishPaper, route, draft, detail, assets, subjectInput, selected, selectedKey, moveTarget, moveTo, total, choices, dirty, showDraft, readonly, disabled, isNew, effectiveId, loading, saving, error, errorCode, notice, readFailed, uncertain, uncertainAction, blankPage, blankIndices, blankControlKey, previewMode, previewPage, setPreviewPage, listLocation, guard, load, save, reload, allowWriteAgain, action, selectItem, changeSubject, moveItem, removeItem, addFiles, retryAsset, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, setPreview, pickerOpen, pickerLoading, pickerAdding, pickerError, pickerForm, pickerData, pickerPreview, pickerSelectedIds, togglePicker, addChosen, loadPicker, openPicker, closePicker, chooseQuestion };
}
