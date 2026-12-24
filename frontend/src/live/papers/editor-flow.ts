import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useDraftGuard } from "../roster/draft-guard";
import { useQuestionApi } from "../questions/api";
import { useKnowledgeApi } from "../knowledge/api";
import { knowledgePath } from "../knowledge/ordering";
import type { KnowledgeNode } from "../knowledge/types";
import { allBlocks, clone, imageCount, imageKey, mayHaveWritten, validateQuestion, validateScoreText } from "../questions/model";
import { validateImageFile } from "../questions/image-validation";
import type { DraftBlock, ImageChoice, MediaAsset, MediaUpload, QuestionDetail, QuestionSummary, QuestionType } from "../questions/types";
import { usePaperApi } from "./api";
import { assertPaperDetail, assertPaperSave, draftFromPaper, itemFromQuestion, newPaper, paperFilters, paperQuery, paperTotal, serializePaper, validId, validatePaper, validatePaperItemExplanation } from "./model";
import type { AutoAssemblyDrawItem, DraftPaperItem, PaperDetail } from "./types";
import { subjectWriteError } from "../subjects";

export interface PaperInfo { title: string; subject: string; description: string; gradeLevel?: number | null }

function paperInfoErrorMessage(info: unknown) {
  if (!info || typeof info !== "object" || !("title" in info) || typeof info.title !== "string" || !info.title.trim() || Array.from(info.title.trim()).length > 200) return "试卷名称须为1–200个字符。";
  const subject = "subject" in info && typeof info.subject === "string" ? info.subject : "";
  const subjectError = subjectWriteError(subject);
  if (subjectError) return subjectError;
  if (!("description" in info) || typeof info.description !== "string" || Array.from(info.description).length > 10000) return "试卷说明不能超过10000个字符。";
  if ("gradeLevel" in info && info.gradeLevel != null && !(typeof info.gradeLevel === "number" && Number.isInteger(info.gradeLevel) && info.gradeLevel >= 1 && info.gradeLevel <= 12)) return "试卷年级须为1–12年级，或不选。";
  return "";
}

export function usePaperEditor() {
  const api = usePaperApi(), questions = useQuestionApi(), knowledge = useKnowledgeApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const owner = session.principalKey, draft = reactive(newPaper());
  const paperAssets = reactive<Record<string, MediaAsset>>({}), itemAssets = reactive<Record<string, MediaAsset>>({});
  const assets = computed(() => ({ ...paperAssets, ...itemAssets }));
  const detail = shallowRef<PaperDetail | null>(null), baseline = ref(""), baselineUpdatedAt = ref(""), confirmedId = ref("");
  const loading = ref(false), saving = ref(false), error = ref(""), errorCode = ref(""), notice = ref(""), readFailed = ref(false), committed = ref(false), unavailable = ref(false);
  const readOnlyOnLastRead = ref(false);
  const leavingToPublish = ref(false);
  const uncertainAction = ref<"" | "save" | "copy" | "archive" | "delete">("");
  const confirmedCopyId = ref("");
  const id = computed(() => typeof route.params.paperId === "string" ? route.params.paperId : "");
  const effectiveId = computed(() => confirmedId.value || id.value), isNew = computed(() => !effectiveId.value);
  const signature = () => JSON.stringify(draft);
  const dirty = computed(() => signature() !== baseline.value);
  const retainedCreateDraft = computed(() => !unavailable.value && uncertainAction.value === "save" && loadedId === "new" && !!confirmedId.value && !detail.value);
  const showDraft = computed(() => !unavailable.value && (isNew.value || detail.value?.id === effectiveId.value || retainedCreateDraft.value));
  const readonly = computed(() => !isNew.value && !retainedCreateDraft.value && (readOnlyOnLastRead.value || !detail.value || detail.value.status !== "draft" || !detail.value.allowedActions.includes("edit")));
  const uncertain = computed(() => !!uncertainAction.value);
  const disabled = computed(() => readonly.value || loading.value || saving.value || readFailed.value || uncertain.value);
  const selectedKey = ref(""), blankControlKey = ref(0), moveTarget = ref("");
  const selected = computed(() => draft.items.find((item) => item.key === selectedKey.value) ?? null);
  const paperInfoError = ref(""), itemEditError = ref("");
  const editingItem = ref<DraftPaperItem | null>(null), itemBlankPage = ref(1);
  let editTarget: { item: DraftPaperItem; paperId: string; routeId: string } | null = null;
  const pickerAdding = ref(false), pickerError = ref(""), pickerNotice = ref("");
  const openAutoAssembly = ref(false);
  const pickerSelected = ref<QuestionSummary[]>([]);
  const pickerPreview = shallowRef<QuestionDetail | null>(null), pickerPreviewLoading = ref(false), pickerPreviewError = ref("");
  const inPaperQuestionNumbers = computed(() => {
    const numbers = new Map<string, number[]>();
    draft.items.forEach(({ sourceQuestionId }, index) => {
      if (!sourceQuestionId) return;
      const existing = numbers.get(sourceQuestionId);
      if (existing) existing.push(index + 1);
      else numbers.set(sourceQuestionId, [index + 1]);
    });
    return numbers;
  });
  const total = computed(() => paperTotal(draft));
  const previewMode = computed(() => route.query.view === "preview");
  const previewPage = computed(() => { const raw = route.query.previewPage; return typeof raw === "string" && /^[1-9][0-9]*$/.test(raw) ? Math.max(1, Math.min(Number(raw), Math.ceil(draft.items.length / 10) || 1)) : 1; });
  const blankPage = computed(() => Math.max(1, Math.min(Math.ceil((editingItem.value?.question.content.blankCount ?? 0) / 20) || 1, itemBlankPage.value)));
  const blankIndices = computed(() => Array.from({ length: Math.min(20, Math.max(0, (editingItem.value?.question.content.blankCount ?? 0) - (blankPage.value - 1) * 20)) }, (_, i) => (blankPage.value - 1) * 20 + i));
  const choices = computed<ImageChoice[]>(() => {
    const values = new Map<string, DraftBlock>();
    if (editingItem.value) allBlocks(editingItem.value.question).filter((b) => b.type === "image").forEach((b) => values.set(imageKey(b), b));
    return [...values].filter(([key]) => key).map(([key, block], index) => ({ key, block, label: `本题图片${index + 1}` }));
  });
  const allPaperBlocks = () => draft.items.flatMap((item) => allBlocks(item.question));
  const assetKeys = (blocks: DraftBlock[]) => new Set(blocks.flatMap((block) => "assetKey" in block ? [block.assetKey] : []));
  let alive = true, sequence = 0, loadedId = "", skipRouteId = "", lastRawId = id.value, assetNumber = 0, itemNumber = 0;
  let controller: AbortController | undefined, canonicalTimer: ReturnType<typeof setTimeout> | undefined;
  let pickerAddController: AbortController | undefined, pickerPreviewController: AbortController | undefined;
  let changingInfo = false, actionPending = false;
  const uploaded = new WeakMap<File, MediaUpload>();
  async function confirm(message: string, title: string) {
    try { await ElMessageBox.confirm(message, title, { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return true; }
    catch { return false; }
  }
  function releaseAsset(records: Record<string, MediaAsset>, key: string) {
    const url = records[key]?.previewUrl;
    if (url && (records !== itemAssets || url !== paperAssets[key]?.previewUrl)) URL.revokeObjectURL(url);
    delete records[key];
  }
  function clearAssets() {
    cancelItemEdit();
    Object.keys(paperAssets).forEach((key) => releaseAsset(paperAssets, key));
  }
  function syncSelection() {
    const wanted = typeof route.query.itemId === "string" ? route.query.itemId : "";
    const byQuery = draft.items.find((item) => item.paperItemId === wanted || item.key === wanted);
    selectedKey.value = byQuery?.key ?? (draft.items.some((item) => item.key === selectedKey.value) ? selectedKey.value : draft.items[0]?.key ?? "");
  }
  const paperItemKeys = () => new Map(draft.items.filter((item) => item.paperItemId).map((item) => [item.paperItemId!, item.key]));
  function apply(record: PaperDetail, keys: Map<string, string> = new Map()) {
    if (loadedId && loadedId !== "new" && loadedId !== record.id) resetPicker();
    clearAssets(); detail.value = record; confirmedId.value = record.id;
    Object.assign(draft, draftFromPaper(record, keys));
    baseline.value = signature(); baselineUpdatedAt.value = record.updatedAt; loadedId = record.id;
    readFailed.value = false; unavailable.value = false; readOnlyOnLastRead.value = false;
    if (uncertainAction.value !== "copy" || confirmedCopyId.value === record.id) { uncertainAction.value = ""; confirmedCopyId.value = ""; }
    syncSelection();
  }
  function discard() {
    resetPicker();
    if (detail.value) {
      const latestReadWasReadonly = readOnlyOnLastRead.value;
      apply(detail.value);
      readOnlyOnLastRead.value = latestReadWasReadonly;
    }
    else { clearAssets(); Object.assign(draft, newPaper()); baseline.value = signature(); selectedKey.value = ""; }
    error.value = ""; errorCode.value = "";
  }
  const guard = useDraftGuard(dirty, computed(() => saving.value && !committed.value), () => save(false), discard,
    // The first save switches route records while keeping this editor open.
    (target) => !!skipRouteId && detail.value?.id === skipRouteId && target.path === `/live/teacher/papers/${skipRouteId}/edit`
      && session.principalKey === owner && !dirty.value && !uncertain.value);
  const listLocation = computed(() => ({ path: "/live/teacher/papers", query: paperQuery(paperFilters(route.query)) }));
  function editorQuery() { return { ...paperQuery(paperFilters(route.query)), ...(selected.value ? { itemId: selected.value.paperItemId ?? selected.value.key } : {}), ...(route.query.view ? { view: route.query.view } : {}), ...(route.query.previewPage ? { previewPage: route.query.previewPage } : {}), ...(route.query.blankPage ? { blankPage: route.query.blankPage } : {}) }; }
  async function canonicalLocation() {
    const targetId = confirmedId.value;
    if (!targetId) return;
    if (id.value !== targetId) skipRouteId = targetId;
    try {
      await router.replace({ path: `/live/teacher/papers/${targetId}/edit`, query: editorQuery() });
    } finally {
      if (skipRouteId === targetId) skipRouteId = "";
    }
  }
  watch(() => JSON.stringify([confirmedId.value, id.value, saving.value, session.busy, session.checking, guard.pending.value, session.principalKey, uncertain.value, dirty.value, leavingToPublish.value]), () => {
    if (canonicalTimer) clearTimeout(canonicalTimer);
    if (!confirmedId.value || confirmedId.value === id.value || saving.value || session.busy || session.checking || guard.pending.value || dirty.value || uncertain.value || leavingToPublish.value || session.principalKey !== owner) return;
    canonicalTimer = setTimeout(() => { if (alive && !saving.value && !session.busy && !guard.pending.value && !dirty.value && !uncertain.value && !leavingToPublish.value && session.user && session.principalKey === owner) void canonicalLocation(); }, 0);
  });
  watch(() => assetKeys(allPaperBlocks()), (used) => {
    Object.keys(paperAssets).filter((key) => !used.has(key)).forEach((key) => releaseAsset(paperAssets, key));
  });
  watch(() => assetKeys(editingItem.value ? allBlocks(editingItem.value.question) : []), (used) => {
    Object.keys(itemAssets).filter((key) => !used.has(key)).forEach((key) => releaseAsset(itemAssets, key));
  });
  onBeforeRouteUpdate(async (to, from) => {
    if (to.params.paperId === from.params.paperId || to.params.paperId === confirmedId.value && !dirty.value) return true;
    return guard.allow();
  });
  async function load(afterSave = false, replaceDraft = false) {
    if (!session.user || session.checking || session.error) return;
    if (isNew.value) {
      if (!loadedId) {
        Object.assign(draft, newPaper());
        baseline.value = signature();
        loadedId = "new";
        const history = router.options.history.state;
        const info: unknown = history.qingjuanNewPaper;
        if (route.path === "/live/teacher/papers/new" && owner && history.qingjuanNewPaperOwner === owner && !paperInfoErrorMessage(info)) {
          setPaperInfo(info as PaperInfo);
          openAutoAssembly.value = history.qingjuanNewPaperAuto === true;
        }
      }
      return;
    }
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, wanted = effectiveId.value;
    loading.value = true; error.value = ""; errorCode.value = "";
    try {
      const result = await api.get(wanted, abort.signal); assertPaperDetail(result);
      if (result.id !== wanted) throw new LiveApiError(200, "INVALID_RESPONSE", "试卷读取响应对象不正确，请停止写入并重新读取核对。");
      if (ticket !== sequence || effectiveId.value !== wanted) return;
      // A background identity check must not rebase either content or action tokens of a dirty draft.
      if (replaceDraft) resetPicker();
      readOnlyOnLastRead.value = result.status !== "draft" || !result.allowedActions.includes("edit");
      if (readOnlyOnLastRead.value) { cancelItemEdit(); resetPicker(); }
      if (replaceDraft || loadedId !== wanted || !dirty.value && !editingItem.value) {
        apply(result, loadedId === wanted ? paperItemKeys() : undefined);
      }
      readFailed.value = false;
      if (afterSave) notice.value = "整卷已保存并重新读取。";
    } catch (failure) {
      if (ticket !== sequence || abort.signal.aborted || failure instanceof StaleSessionError) return;
      if (uncertainAction.value === "delete" && failure instanceof LiveApiError && failure.code === "RESOURCE_NOT_FOUND") {
        uncertainAction.value = ""; baseline.value = signature(); detail.value = null; await router.push(listLocation.value); return;
      }
      error.value = afterSave ? `整卷已保存，但重新读取失败。${liveErrorMessage(failure)}请只重试读取。` : liveErrorMessage(failure);
      errorCode.value = failure instanceof LiveApiError ? failure.code : ""; readFailed.value = true;
      if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { detail.value = null; unavailable.value = true; clearAssets(); resetPicker(); }
    } finally { if (ticket === sequence) loading.value = false; }
  }
  watch(() => JSON.stringify([id.value, session.user?.id, session.scopeEpoch]), () => {
    if (lastRawId !== id.value && id.value !== confirmedId.value) { confirmedId.value = ""; detail.value = null; loadedId = ""; uncertainAction.value = ""; readFailed.value = false; unavailable.value = false; readOnlyOnLastRead.value = false; clearAssets(); resetPicker(); }
    lastRawId = id.value;
    if (skipRouteId && skipRouteId === id.value && session.user) { skipRouteId = ""; syncSelection(); return; }
    void load();
  }, { immediate: true });
  watch(() => route.query.itemId, syncSelection);
  async function ensureOwner() {
    if (session.checking || !session.state) await session.ensureSession();
    if (!alive || session.principalKey !== owner || !session.user || session.error) throw new StaleSessionError();
  }
  const canEditPaper = () => alive && !disabled.value && session.principalKey === owner && !!session.user && !session.checking && !session.error;
  function selectItem(item: DraftPaperItem) { selectedKey.value = item.key; return router.replace({ query: { ...route.query, itemId: item.paperItemId ?? item.key, blankPage: undefined } }); }
  function setPaperInfo(info: PaperInfo) {
    const subject = info.subject.trim();
    if (draft.subject !== subject) {
      clearAssets();
      draft.items = [];
      selectedKey.value = "";
      moveTarget.value = "";
    }
    Object.assign(draft, { title: info.title.trim(), subject, description: info.description, gradeLevel: info.gradeLevel ?? null });
  }
  async function applyPaperInfo(info: PaperInfo): Promise<boolean> {
    if (changingInfo || !canEditPaper()) return false;
    paperInfoError.value = paperInfoErrorMessage(info);
    if (paperInfoError.value) return false;
    const next = { ...info }, target = effectiveId.value, epoch = session.scopeEpoch;
    const changingSubject = next.subject.trim() !== draft.subject;
    changingInfo = true;
    try {
      if (changingSubject && draft.items.length && !(await confirm("更换学科会清空本地卷内题目，之后需要重新选题；保存整卷前不会修改服务器试卷。", "更换试卷学科"))) return false;
      if (!canEditPaper() || target !== effectiveId.value || epoch !== session.scopeEpoch) return false;
      setPaperInfo(next);
      await dropSelectionsOutsideGrade();
      if (changingSubject && (route.query.itemId || route.query.blankPage)) await router.replace({ query: { ...route.query, itemId: undefined, blankPage: undefined } });
      return true;
    } finally { changingInfo = false; }
  }
  function openItemEditor(item: DraftPaperItem) {
    if (!canEditPaper() || editingItem.value || !draft.items.includes(item)) return;
    const target = draft.items.find(({ key }) => key === item.key)!;
    void selectItem(target);
    editTarget = { item: target, paperId: effectiveId.value, routeId: id.value };
    editingItem.value = clone(target);
    itemBlankPage.value = 1;
    blankControlKey.value++;
    itemEditError.value = "";
  }
  function cancelItemEdit() {
    editTarget = null;
    editingItem.value = null;
    itemEditError.value = "";
    Object.keys(itemAssets).forEach((key) => releaseAsset(itemAssets, key));
  }
  function currentItemEdit(item: DraftPaperItem) {
    return alive && session.principalKey === owner && editingItem.value === item && !!editTarget &&
      editTarget.paperId === effectiveId.value && (editTarget.routeId === id.value || editTarget.paperId === id.value) && draft.items.includes(editTarget.item);
  }
  function finishItemEdit(): boolean {
    const item = editingItem.value, target = editTarget?.item;
    if (!item || !target || !currentItemEdit(item) || !canEditPaper()) return false;
    const questionOwnsExplanation = Boolean(item.explanationFromQuestion || item.question.content.explanation?.trim());
    itemEditError.value = validateScoreText(item.scoreInput).replace("默认分值", "本卷分值") || (questionOwnsExplanation ? "" : validatePaperItemExplanation(item.explanation)) || validateQuestion(
      { content: item.question.content, defaultScore: Number(item.scoreInput) },
      assets.value,
      true,
      Boolean(item.paperItemId) && item.legacyKnowledge && item.question.content.knowledgePointIds.length === 0,
    );
    if (itemEditError.value) return false;
    for (const key of assetKeys(allBlocks(item.question))) {
      if (itemAssets[key]) {
        paperAssets[key] = itemAssets[key]!;
        delete itemAssets[key];
      }
    }
    target.question = clone({ ...item.question, defaultScore: Number(item.scoreInput) });
    target.scoreInput = item.scoreInput;
    target.explanation = questionOwnsExplanation ? undefined : item.explanation;
    target.explanationFromQuestion = questionOwnsExplanation ? true : undefined;
    cancelItemEdit();
    return true;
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
    if (editTarget?.item === item) cancelItemEdit();
    draft.items.splice(draft.items.indexOf(item), 1);
    if (selectedKey.value === item.key) { const next = draft.items[Math.min(index, draft.items.length - 1)]; if (next) await selectItem(next); else { selectedKey.value = ""; await router.replace({ query: { ...route.query, itemId: undefined } }); } }
  }
  async function addFiles(blocks: DraftBlock[], files: File[]) {
    const item = editingItem.value; if (!item || !canEditPaper()) return;
    for (const file of files) {
      if (!currentItemEdit(item) || !canEditPaper() || ![item.question.content.stem, ...item.question.content.options.map((option) => option.content)].includes(blocks)) return;
      if (blocks.length >= 200 || imageCount(item.question) >= 4) { itemEditError.value = "每题最多四张不同图片，每组最多200个内容块。"; return; }
      const key = `paper-image-${++assetNumber}`;
      itemAssets[key] = { key, file, previewUrl: "", status: "validating", error: "" }; blocks.push({ type: "image", mediaId: "", assetKey: key, alt: "" });
      const current = () => currentItemEdit(item) && !!itemAssets[key] && assetKeys(allBlocks(item.question)).has(key);
      try {
        await validateImageFile(file);
        if (!current()) continue;
        itemAssets[key]!.previewUrl = URL.createObjectURL(file); itemAssets[key]!.status = "ready";
      } catch (failure) { if (current()) { itemAssets[key]!.status = "failed"; itemAssets[key]!.error = liveErrorMessage(failure); } }
    }
  }
  async function retryAsset(key: string) {
    const item = editingItem.value, asset = assets.value[key];
    if (!item || !asset || !canEditPaper() || !assetKeys(allBlocks(item.question)).has(key)) return;
    const current = () => currentItemEdit(item) && assetKeys(allBlocks(item.question)).has(key);
    if (asset.status === "uncertain" && !(await confirm("再次上传可能产生未引用的重复文件，请先核对上次结果。确认重试？", "重新上传图片"))) return;
    if (!current() || !canEditPaper()) return;
    itemAssets[key] = { ...asset, status: "validating", error: "" };
    const staged = itemAssets[key]!;
    try {
      await validateImageFile(staged.file);
      if (!current() || itemAssets[key] !== staged) return;
      staged.previewUrl ||= URL.createObjectURL(staged.file);
      staged.status = "ready";
    } catch (failure) {
      if (current() && itemAssets[key] === staged) { staged.status = "failed"; staged.error = liveErrorMessage(failure); }
    }
  }
  async function uploadAssets() {
    const keys = [...new Set(allPaperBlocks().filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey))];
    for (const key of keys) {
      const asset = paperAssets[key]; if (!asset) throw new Error("图片草稿已失效，请重新选择。");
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
    error.value = validatePaper(draft, paperAssets, true, baselineUpdatedAt.value); errorCode.value = "";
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
      const keys = paperItemKeys();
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
      await router.push({ path: "/live/teacher/tasks/new", query: { paperId: record.id, returnTo: route.fullPath } });
    } finally { leavingToPublish.value = false; }
  }
  async function changeType(value: QuestionType) {
    const item = editingItem.value; if (!item || !canEditPaper() || value === item.question.content.questionType || !(await confirm("切换题型会重置选项、空位与参考答案，题干保留，只影响本卷。", "切换卷内题型"))) return;
    if (!canEditPaper() || !currentItemEdit(item)) return;
    const c = item.question.content; c.questionType = value; c.options = value === "single" || value === "multiple" ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: "" }] })) : [];
    c.blankCount = value === "blank" ? 1 : 0; c.referenceAnswer = value === "multiple" ? [] : value === "blank" ? [""] : value === "judge" ? "true" : "";
  }
  async function changeBlankCount(value: number | undefined) {
    const item = editingItem.value; if (!item || !canEditPaper()) return;
    const count = Math.max(1, Math.min(999, Math.floor(value || 1))), c = item.question.content;
    if (count < c.blankCount && !(await confirm("减少空位会移除后面空位的参考答案。", "减少空位"))) { blankControlKey.value++; return; }
    if (!currentItemEdit(item) || !canEditPaper()) return;
    const old = Array.isArray(c.referenceAnswer) ? c.referenceAnswer : []; c.blankCount = count; c.referenceAnswer = Array.from({ length: count }, (_, index) => old[index] ?? "");
  }
  function addOption() { const c = editingItem.value?.question.content; if (!c || !canEditPaper()) return; const id = Array.from({ length: 20 }, (_, i) => String.fromCharCode(65 + i)).find((id) => !c.options.some((o) => o.id === id)); if (id && c.options.length < 20) c.options.push({ id, content: [{ type: "text", text: "" }] }); }
  async function removeOption(index: number) {
    const item = editingItem.value, c = item?.question.content, option = c?.options[index]; if (!item || !c || !option || !canEditPaper() || c.options.length <= 2) return;
    if ((Array.isArray(c.referenceAnswer) ? c.referenceAnswer.includes(option.id) : c.referenceAnswer === option.id) && !(await confirm("该选项被参考答案引用，移除后会清除对应答案。", "移除被引用选项"))) return;
    if (!canEditPaper() || !currentItemEdit(item) || !c.options.includes(option)) return;
    c.options.splice(c.options.indexOf(option), 1); c.referenceAnswer = Array.isArray(c.referenceAnswer) ? c.referenceAnswer.filter((id) => id !== option.id) : c.referenceAnswer === option.id ? "" : c.referenceAnswer;
  }
  function moveOption(index: number, delta: number) { const c = editingItem.value?.question.content; if (!c || !canEditPaper()) return; const option = c.options.splice(index, 1)[0]; if (option) c.options.splice(index + delta, 0, option); }
  function blankGroup(page: number) { itemBlankPage.value = page; }
  function setPreview(value: boolean) { return router.replace({ query: { ...route.query, view: value ? "preview" : undefined } }); }
  function setPreviewPage(page: number) { return router.replace({ query: { ...route.query, previewPage: String(page) } }); }

  const canUsePicker = () => canEditPaper() && !paperInfoErrorMessage(draft);
  function stopPickerAdd() {
    pickerAddController?.abort();
    pickerAddController = undefined;
    pickerAdding.value = false;
  }
  function closePickerPreview() {
    pickerPreviewController?.abort();
    pickerPreviewController = undefined;
    pickerPreview.value = null;
    pickerPreviewError.value = "";
    pickerPreviewLoading.value = false;
  }
  function resetPicker() {
    stopPickerAdd();
    closePickerPreview();
    pickerSelected.value = [];
    pickerError.value = "";
    pickerNotice.value = "";
  }
  function togglePicker(row: QuestionSummary, checked: boolean) {
    if (!canUsePicker() || pickerAdding.value) return;
    if (!checked) pickerSelected.value = pickerSelected.value.filter(({ id }) => id !== row.id);
    else if (row.status === "active" && row.subject === draft.subject && !pickerSelected.value.some(({ id }) => id === row.id)) pickerSelected.value.push(row);
  }
  async function readPickerQuestion(row: QuestionSummary, subject: string, signal: AbortSignal) {
    const record = await questions.get(row.id, signal);
    if (record?.id !== row.id) throw new Error("返回的题目编号有误，请重新读取。");
    if (record.status !== "active") throw new Error("题目当前不可用于组卷，请重新查询核对。");
    if (record.content?.subject !== subject) throw new Error("题目学科与试卷不一致，请重新查询核对。");
    if (!questionMatchesPaperGrade(record)) throw new Error("题目不属于本试卷年级，请重新查询核对。");
    return record;
  }
  function questionMatchesPaperGrade(record: { content?: { knowledgeGroups?: { books?: { gradeLevel?: number | null }[] }; knowledgePointIds?: string[] } }) {
    const grade = draft.gradeLevel;
    if (grade == null) return true;
    const books = record.content?.knowledgeGroups?.books ?? [];
    if (books.length) return books.some((book) => book.gradeLevel === grade);
    return false;
  }
  async function dropSelectionsOutsideGrade() {
    const grade = draft.gradeLevel;
    if (grade == null || !pickerSelected.value.length) return;
    let nodes: Map<string, KnowledgeNode> | undefined;
    const kept: QuestionSummary[] = [];
    for (const row of pickerSelected.value) {
      const books = row.knowledgeGroups?.books ?? [];
      if (books.length) {
        if (books.some((book) => book.gradeLevel === grade)) kept.push(row);
        continue;
      }
      if (!nodes) {
        const listed = await knowledge.list();
        nodes = new Map(listed.items.map((node) => [node.id, node]));
      }
      const inGrade = (row.knowledgePointIds ?? []).some((id) => knowledgePath(id, nodes!).some((node) => node.nodeType === "book" && node.gradeLevel === grade));
      if (inGrade) kept.push(row);
    }
    pickerSelected.value = kept;
  }
  async function addChosen(rows: QuestionSummary[]) {
    if (!canUsePicker() || pickerAdding.value || !rows.length) return;
    const wanted = new Map(rows.map((row) => [row.id, row]));
    const subject = draft.subject, abort = new AbortController();
    const current = () => pickerAddController === abort && canUsePicker() && draft.subject === subject;
    const fits = () => wanted.size + draft.items.length <= 999;
    const limitMessage = "整卷最多999题，请减少本次选择。";
    pickerAddController = abort;
    pickerAdding.value = true;
    pickerError.value = "";
    pickerNotice.value = "";
    try {
      if (!fits()) { pickerError.value = limitMessage; return; }
      const hasDuplicate = [...wanted.keys()].some((id) => inPaperQuestionNumbers.value.has(id));
      if (hasDuplicate && !(await confirm("所选来源题已经在本卷中。再次加入会形成独立副本，确认继续？", "重复来源题"))) return;
      if (!current()) return;
      const records = await Promise.all([...wanted.values()].map(async (row, index) => {
        try {
          const record = await readPickerQuestion(row, subject, abort.signal);
          const problem = validateQuestion(record);
          if (problem) throw new Error(problem);
          return record;
        } catch (failure) {
          if (failure instanceof StaleSessionError) throw failure;
          const name = Array.from(row.stemPreview.trim()).slice(0, 48).join("") || "图片题";
          const reason = failure instanceof TypeError ? "题目内容格式有误，请重新查询核对。" : liveErrorMessage(failure);
          throw new Error(`所选第${index + 1}题「${name}」未能读取或校验。${reason}本次没有加入任何题目，已保留勾选。`);
        }
      }));
      if (!current()) return;
      if (!fits()) { pickerError.value = limitMessage; return; }
      const firstNumber = draft.items.length + 1;
      const items = records.map((record) => itemFromQuestion(record, `new-item-${Date.now()}-${++itemNumber}`));
      draft.items.push(...items);
      pickerSelected.value = pickerSelected.value.filter(({ id }) => !wanted.has(id));
      const numbers = items.length === 1 ? `第${firstNumber}题` : `第${firstNumber}–${draft.items.length}题`;
      pickerNotice.value = `已加入本卷${numbers}。`;
      notice.value = `已将${items.length}道题目副本加入本卷。整卷保存后生效。`;
      // Local insertion is complete before the editor mirrors selection to the URL.
      stopPickerAdd();
      await selectItem(items[0]!);
    } catch (failure) {
      if (current() && !(failure instanceof StaleSessionError)) pickerError.value = liveErrorMessage(failure);
    } finally {
      if (pickerAddController === abort) stopPickerAdd();
    }
  }
  async function addAssembled(rows: AutoAssemblyDrawItem[], scoreEach: string) {
    if (!canUsePicker() || pickerAdding.value || !rows.length) return;
    const scoreError = validateScoreText(scoreEach).replace("默认分值", "每题分值");
    if (scoreError) { pickerError.value = scoreError; return; }
    const wanted = rows.filter((row) => !inPaperQuestionNumbers.value.has(row.questionId));
    if (!wanted.length) { pickerError.value = "抽出的题目已经在本卷中，没有加入新题。"; return; }
    const subject = draft.subject, abort = new AbortController();
    const current = () => pickerAddController === abort && canUsePicker() && draft.subject === subject;
    pickerAddController = abort;
    pickerAdding.value = true;
    pickerError.value = "";
    pickerNotice.value = "";
    try {
      if (wanted.length + draft.items.length > 999) { pickerError.value = "整卷最多999题，请减少本次选择。"; return; }
      const records = await Promise.all(wanted.map(async (row, index) => {
        try {
          const record = await questions.get(row.questionId, abort.signal);
          if (record?.id !== row.questionId) throw new Error("返回的题目编号有误，请重新读取。");
          if (record.status !== "active") throw new Error("题目当前不可用于组卷，请重新查询核对。");
          if (record.content?.subject !== subject) throw new Error("题目学科与试卷不一致，请重新查询核对。");
          if (!questionMatchesPaperGrade(record)) throw new Error("题目不属于本试卷年级，请重新查询核对。");
          const problem = validateQuestion(record);
          if (problem) throw new Error(problem);
          return record;
        } catch (failure) {
          if (failure instanceof StaleSessionError) throw failure;
          const name = Array.from((row.stemPreview || "").trim()).slice(0, 48).join("") || "图片题";
          const reason = failure instanceof TypeError ? "题目内容格式有误，请重新查询核对。" : liveErrorMessage(failure);
          throw new Error(`抽出的第${index + 1}题「${name}」未能读取或校验。${reason}本次没有加入任何题目。`);
        }
      }));
      if (!current()) return;
      const firstNumber = draft.items.length + 1;
      const items = records.map((record) => {
        const item = itemFromQuestion(record, `new-item-${Date.now()}-${++itemNumber}`);
        item.scoreInput = scoreEach;
        item.question.defaultScore = Number(scoreEach);
        return item;
      });
      draft.items.push(...items);
      const numbers = items.length === 1 ? `第${firstNumber}题` : `第${firstNumber}–${draft.items.length}题`;
      pickerNotice.value = `已加入本卷${numbers}。`;
      notice.value = `已将${items.length}道题目副本加入本卷。整卷保存后生效。`;
      stopPickerAdd();
      await selectItem(items[0]!);
    } catch (failure) {
      if (current() && !(failure instanceof StaleSessionError)) pickerError.value = liveErrorMessage(failure);
    } finally {
      if (pickerAddController === abort) stopPickerAdd();
    }
  }
  async function previewQuestion(row: QuestionSummary) {
    if (!canUsePicker() || pickerAdding.value) return;
    closePickerPreview();
    const subject = draft.subject, abort = new AbortController();
    const current = () => pickerPreviewController === abort && canUsePicker() && draft.subject === subject;
    pickerPreviewController = abort;
    pickerPreviewLoading.value = true;
    try {
      const record = await readPickerQuestion(row, subject, abort.signal);
      if (current()) pickerPreview.value = record;
    } catch (failure) {
      if (current() && !(failure instanceof StaleSessionError)) pickerPreviewError.value = liveErrorMessage(failure);
    } finally {
      if (pickerPreviewController === abort) {
        pickerPreviewController = undefined;
        pickerPreviewLoading.value = false;
      }
    }
  }
  watch(() => draft.subject, resetPicker, { flush: "sync" });
  watch(() => [session.scopeEpoch, session.principalKey, session.checking, session.error] as const, () => {
    if (session.principalKey !== owner) { resetPicker(); clearAssets(); return; }
    if (pickerAdding.value) {
      stopPickerAdd();
      pickerError.value = "登录状态已变化，本次选题读取已中断，请重新加入。";
    }
    if (pickerPreviewLoading.value) closePickerPreview();
  }, { flush: "sync" });
  onUnmounted(() => { alive = false; sequence++; controller?.abort(); resetPicker(); if (canonicalTimer) clearTimeout(canonicalTimer); clearAssets(); });
  return { publishPaper, route, draft, detail, assets, applyPaperInfo, paperInfoError, editingItem, itemEditError, openItemEditor, finishItemEdit, cancelItemEdit, selected, selectedKey, moveTarget, moveTo, total, choices, dirty, showDraft, readonly, disabled, isNew, effectiveId, loading, saving, error, errorCode, notice, readFailed, uncertain, uncertainAction, blankPage, blankIndices, blankControlKey, previewMode, previewPage, setPreviewPage, listLocation, guard, load, save, reload, allowWriteAgain, action, selectItem, moveItem, removeItem, addFiles, retryAsset, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, setPreview, pickerAdding, pickerError, pickerNotice, pickerSelected, pickerPreview, pickerPreviewLoading, pickerPreviewError, inPaperQuestionNumbers, togglePicker, addChosen, addAssembled, previewQuestion, closePickerPreview, openAutoAssembly };
}
