import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useDraftGuard } from "../roster/draft-guard";
import { useQuestionApi } from "./api";
import { allBlocks, clone, filterQuery, filtersFromQuery, imageCount, imageKey, newQuestion, serialize, validateQuestion, validateScoreText, mayHaveWritten } from "./model";
import { validateImageFile } from "./image-validation";
import type { DraftBlock, QuestionDetail, QuestionType, MediaAsset, MediaUpload, ImageChoice } from "./types";

export function useQuestionEditor() {
  const api = useQuestionApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const owner = session.principalKey;
  const draft = reactive(newQuestion()), assets = reactive<Record<string, MediaAsset>>({});
  const detail = shallowRef<QuestionDetail | null>(null), tagsInput = ref(""), baseline = ref("");
  const baselineUpdatedAt = ref("");
  const scoreInput = ref("5"), knownCreatedId = ref("");
  const loading = ref(false), saving = ref(false), error = ref(""), errorCode = ref(""), notice = ref(""), readFailed = ref(false), uncertain = ref(false);
  const committed = ref(false), blankControlKey = ref(0);
  const id = computed(() => typeof route.params.questionId === "string" ? route.params.questionId : "");
  const effectiveId = computed(() => id.value || knownCreatedId.value);
  const isNew = computed(() => !effectiveId.value);
  const signature = () => JSON.stringify([draft, tagsInput.value, scoreInput.value]);
  const dirty = computed(() => signature() !== baseline.value);
  const readonly = computed(() => !isNew.value && (!detail.value || detail.value.status === "archived" || !detail.value.allowedActions.includes("edit")));
  const disabled = computed(() => readonly.value || saving.value || loading.value || readFailed.value || uncertain.value);
  const choices = computed<ImageChoice[]>(() => {
    const values = new Map<string, DraftBlock>();
    allBlocks(draft).filter((b) => b.type === "image").forEach((b) => values.set(imageKey(b), b));
    return [...values].filter(([key]) => key).map(([key, block], index) => ({ key, block, label: `图片${index + 1}${block.type === 'image' && block.alt ? ` · ${block.alt}` : ''}` }));
  });
  const blankPage = computed(() => { const raw = route.query.blankPage; const page = typeof raw === "string" && /^[1-9][0-9]*$/.test(raw) ? Number(raw) : 1; return Math.max(1, Math.min(Math.ceil(draft.content.blankCount / 20) || 1, page)); });
  const blankIndices = computed(() => Array.from({ length: Math.min(20, Math.max(0, draft.content.blankCount - (blankPage.value - 1) * 20)) }, (_, i) => (blankPage.value - 1) * 20 + i));
  let alive = true, sequence = 0, loadedId = "", skipRouteId = "", assetNumber = 0;
  let controller: AbortController | undefined;
  let lastRawId = id.value, canonicalTimer: ReturnType<typeof setTimeout> | undefined;
  const uploaded = new WeakMap<File, MediaUpload>();
  function clearAssets() { Object.values(assets).forEach((asset) => { if (asset.previewUrl) URL.revokeObjectURL(asset.previewUrl); }); Object.keys(assets).forEach((key) => delete assets[key]); }
  function apply(record: QuestionDetail) {
    clearAssets(); detail.value = record; Object.assign(draft, clone({ content: record.content, defaultScore: record.defaultScore }));
    if (!id.value) knownCreatedId.value = record.id;
    scoreInput.value = String(record.defaultScore);
    tagsInput.value = record.content.knowledgeTags.join("、"); baseline.value = signature(); loadedId = record.id; readFailed.value = false; uncertain.value = false;
    baselineUpdatedAt.value = record.updatedAt;
  }
  function discard() {
    if (detail.value) apply(detail.value);
    else { clearAssets(); Object.assign(draft, newQuestion()); tagsInput.value = ""; scoreInput.value = "5"; baseline.value = signature(); }
    error.value = ""; errorCode.value = ""; uncertain.value = false;
  }
  const guard = useDraftGuard(dirty, computed(() => saving.value && !committed.value), () => save(false), discard);
  watch(() => JSON.stringify([knownCreatedId.value, id.value, saving.value, session.busy, session.checking, guard.pending.value, session.principalKey]), () => {
    if (canonicalTimer) clearTimeout(canonicalTimer);
    if (!knownCreatedId.value || id.value || saving.value || session.busy || session.checking || guard.pending.value || dirty.value || session.principalKey !== owner) return;
    // Run only after the save/exit guard has settled. A failed logout must not leave a created record writable as a new POST.
    canonicalTimer = setTimeout(() => {
      if (alive && knownCreatedId.value && !id.value && !saving.value && !session.busy && !guard.pending.value && !dirty.value && session.user && session.principalKey === owner && route.path === "/live/teacher/questions/new") {
        skipRouteId = knownCreatedId.value;
        void router.replace({ path: `/live/teacher/questions/${knownCreatedId.value}/edit`, query: filterQuery(filtersFromQuery(route.query)) });
      }
    }, 0);
  });
  watch(() => allBlocks(draft).filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey).join("|"), () => {
    const used = new Set(allBlocks(draft).filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey));
    Object.keys(assets).filter((key) => !used.has(key)).forEach((key) => { if (assets[key]!.previewUrl) URL.revokeObjectURL(assets[key]!.previewUrl); delete assets[key]; });
  });
  onBeforeRouteUpdate(async (to, from) => {
    if (to.params.questionId === from.params.questionId) return true;
    if (to.params.questionId === detail.value?.id && !dirty.value) return true;
    return guard.allow();
  });
  async function confirm(message: string, title: string) { try { await ElMessageBox.confirm(message, title, { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return true; } catch { return false; } }
  async function load(afterSave = false) {
    if (!session.user || session.checking || session.error) return;
    if (isNew.value) {
      if (!loadedId) { Object.assign(draft, newQuestion()); tagsInput.value = ""; scoreInput.value = "5"; baseline.value = signature(); loadedId = "new"; }
      return;
    }
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, wanted = effectiveId.value;
    loading.value = true; error.value = ""; errorCode.value = "";
    try {
      const result = await api.get(wanted, abort.signal);
      if (ticket !== sequence || effectiveId.value !== wanted) return;
      if (dirty.value && loadedId === wanted) detail.value = result;
      else apply(result);
      readFailed.value = false;
      if (afterSave) notice.value = "已保存并重新读取。";
    } catch (failure) {
      if (ticket !== sequence || abort.signal.aborted || failure instanceof StaleSessionError) return;
      error.value = afterSave ? `已保存，但重新读取失败。${liveErrorMessage(failure)}请只重试读取。` : liveErrorMessage(failure);
      errorCode.value = failure instanceof LiveApiError ? failure.code : "";
      readFailed.value = true;
      if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { detail.value = null; clearAssets(); }
    } finally { if (ticket === sequence) loading.value = false; }
  }
  watch(() => JSON.stringify([id.value, session.user?.id, session.scopeEpoch]), () => {
    if (lastRawId && !id.value) { knownCreatedId.value = ""; detail.value = null; loadedId = ""; clearAssets(); }
    lastRawId = id.value;
    if (skipRouteId && skipRouteId === id.value && session.user) { skipRouteId = ""; return; }
    void load();
  }, { immediate: true });
  async function ensureOwner() {
    if (session.checking || !session.state) await session.ensureSession();
    if (!alive || session.principalKey !== owner || !session.user || session.error) throw new StaleSessionError();
  }
  async function addFiles(blocks: DraftBlock[], files: File[]) {
    for (const file of files) {
      if (disabled.value) return;
      if (blocks.length >= 200 || imageCount(draft) >= 4) { error.value = "题干和所有选项最多四张不同图片，每组最多200个内容块。"; return; }
      const key = `local-image-${++assetNumber}`;
      const asset: MediaAsset = { key, file, previewUrl: "", status: "validating", error: "" };
      assets[key] = asset; blocks.push({ type: "image", mediaId: "", assetKey: key, alt: "" });
      try {
        await validateImageFile(file);
        if (!alive || session.principalKey !== owner || !allBlocks(draft).some((b) => b.type === "image" && "assetKey" in b && b.assetKey === key)) continue;
        assets[key]!.previewUrl = URL.createObjectURL(file); assets[key]!.status = "ready";
      } catch (failure) { if (alive && assets[key]) { assets[key]!.status = "failed"; assets[key]!.error = liveErrorMessage(failure); } }
    }
  }
  async function retryAsset(key: string) {
    const asset = assets[key]; if (!asset || saving.value) return;
    if (asset.status === "uncertain" && !(await confirm("上次上传结果尚未确认，再次上传可能产生未引用的重复文件。确认需要重试？", "重新上传图片"))) return;
    try { await validateImageFile(asset.file); asset.status = "ready"; asset.error = ""; }
    catch (failure) { asset.status = "failed"; asset.error = liveErrorMessage(failure); }
  }
  async function uploadAssets() {
    const keys = [...new Set(allBlocks(draft).filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey))];
    for (const key of keys) {
      const asset = assets[key]; if (!asset) throw new Error("图片草稿已失效，请重新选择。");
      if (asset.status === "uncertain") throw new Error("图片上传结果尚未确认，请先确认后重试该图片。");
      await ensureOwner();
      let result = uploaded.get(asset.file);
      if (!result) {
        asset.status = "uploading";
        try { result = await api.upload(asset.file); uploaded.set(asset.file, result); }
        catch (failure) {
          asset.status = mayHaveWritten(failure) ? "uncertain" : "failed";
          asset.error = liveErrorMessage(failure); throw failure;
        }
      }
      if (!alive || session.principalKey !== owner) throw new StaleSessionError();
      asset.mediaId = result.mediaId; asset.status = "uploaded"; asset.error = "";
      allBlocks(draft).forEach((b) => { if (b.type === "image" && "assetKey" in b && b.assetKey === key) b.mediaId = result!.mediaId; });
    }
  }
  async function save(updateLocation = true): Promise<boolean> {
    if (disabled.value) return false;
    error.value = validateScoreText(scoreInput.value); if (error.value) return false;
    draft.defaultScore = Number(scoreInput.value);
    draft.content.knowledgeTags = tagsInput.value.split(/[、,，]/).map((t) => t.trim()).filter(Boolean);
    error.value = validateQuestion(draft, assets, true); errorCode.value = "";
    if (error.value) return false;
    saving.value = true; committed.value = false;
    let phase: "upload" | "question" = "upload";
    try {
      await uploadAssets(); await ensureOwner();
      error.value = validateQuestion(draft); if (error.value) return false;
      const body = serialize(draft); const priorId = effectiveId.value; const token = baselineUpdatedAt.value;
      phase = "question";
      const result = priorId ? await api.update(priorId, body, token!) : await api.create(body);
      if (!alive || session.principalKey !== owner) throw new StaleSessionError();
      apply(result); notice.value = "已保存。";
      committed.value = true;
      if (!id.value && updateLocation) {
        skipRouteId = result.id;
        await router.replace({ path: `/live/teacher/questions/${result.id}/edit`, query: { ...filterQuery(filtersFromQuery(route.query)), ...(route.query.blankPage ? { blankPage: route.query.blankPage } : {}) } });
      }
      if (updateLocation) await load(true);
      return true;
    } catch (failure) {
      error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : "";
      if (phase === "question" && mayHaveWritten(failure)) {
        uncertain.value = true;
        error.value = "保存结果尚未确认。输入已保留，请先在题库核对学科、题型和题干，再决定是否继续；不要重复创建或保存。";
      } else if (failure instanceof StaleSessionError) error.value = "登录状态正在变化，本次输入仍保留；请核对身份和图片上传结果后再继续。";
      return false;
    } finally { saving.value = false; }
  }
  async function reload() {
    if (dirty.value && !(await confirm("读取服务器内容将放弃当前未保存修改，包括未提交的图片选择。", "读取最新题目"))) return;
    if (detail.value) discard();
    readFailed.value = false; uncertain.value = false; await load();
  }
  async function allowCreateAgain() {
    if (!isNew.value) { await reload(); return; }
    if (await confirm("仅在已经核对题库、确认没有创建成功后继续。再次创建可能产生重复题目。", "已核对新建结果")) { uncertain.value = false; error.value = "请核对保留的输入，再主动保存。"; }
  }
  async function setStatus() {
    if (!detail.value || saving.value || loading.value) return;
    if (!(await guard.allow())) return;
    const record = detail.value!; const next = record.status === "active" ? "archived" : "active";
    if (!record.allowedActions.includes(next === "archived" ? "archive" : "restore")) return;
    if (!(await confirm(next === "archived" ? "归档后只读，已有试卷副本与图片引用保留。" : "恢复后可以继续编辑。", next === "archived" ? "归档题目" : "恢复题目"))) return;
    saving.value = true; committed.value = false; error.value = "";
    try { await ensureOwner(); const result = await api.status(record.id, next, record.updatedAt); apply(result); notice.value = next === "archived" ? "题目已归档，只读。" : "题目已恢复。"; committed.value = true; await load(true); }
    catch (failure) { error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : ""; if (mayHaveWritten(failure)) { readFailed.value = true; error.value = "状态变更结果尚未确认，请只重新读取题目核对。"; } }
    finally { saving.value = false; }
  }
  async function changeType(value: QuestionType) {
    if (value === draft.content.questionType) return;
    if (!(await confirm("切换题型会重置当前选项、空位和参考答案，题干与其他信息保留。", "切换题型"))) return;
    draft.content.questionType = value;
    draft.content.options = value === "single" || value === "multiple" ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: "" }] })) : [];
    draft.content.blankCount = value === "blank" ? 1 : 0;
    draft.content.referenceAnswer = value === "multiple" ? [] : value === "blank" ? [""] : value === "judge" ? "true" : "";
  }
  async function changeBlankCount(value: number | undefined) {
    const count = Math.max(1, Math.min(999, Math.floor(value || 1)));
    if (count < draft.content.blankCount && !(await confirm("减少空位会移除后面空位的参考答案。", "减少空位"))) { blankControlKey.value++; return; }
    const previous = Array.isArray(draft.content.referenceAnswer) ? draft.content.referenceAnswer : [];
    draft.content.blankCount = count; draft.content.referenceAnswer = Array.from({ length: count }, (_, index) => previous[index] ?? "");
  }
  function addOption() { const ids = new Set(draft.content.options.map((o) => o.id)); const id = Array.from({ length: 20 }, (_, i) => String.fromCharCode(65 + i)).find((id) => !ids.has(id)); if (id && draft.content.options.length < 20) draft.content.options.push({ id, content: [{ type: "text", text: "" }] }); }
  async function removeOption(index: number) {
    const item = draft.content.options[index]; if (!item || draft.content.options.length <= 2) return;
    const referenced = Array.isArray(draft.content.referenceAnswer) ? draft.content.referenceAnswer.includes(item.id) : draft.content.referenceAnswer === item.id;
    if (referenced && !(await confirm(`选项${item.id}被参考答案引用，移除后会同时清除对应答案。`, "移除被引用选项"))) return;
    if (!alive || session.principalKey !== owner) return;
    const removed = draft.content.options.splice(index, 1)[0]; if (!removed) return;
    if (Array.isArray(draft.content.referenceAnswer)) draft.content.referenceAnswer = draft.content.referenceAnswer.filter((id) => id !== removed.id); else if (draft.content.referenceAnswer === removed.id) draft.content.referenceAnswer = "";
  }
  function moveOption(index: number, delta: number) { const item = draft.content.options.splice(index, 1)[0]; if (item) draft.content.options.splice(index + delta, 0, item); }
  function blankGroup(page: number) { return router.replace({ query: { ...route.query, blankPage: String(page) } }); }
  const listLocation = computed(() => ({ path: "/live/teacher/questions", query: filterQuery(filtersFromQuery(route.query)) }));
  onUnmounted(() => { alive = false; sequence++; controller?.abort(); if (canonicalTimer) clearTimeout(canonicalTimer); clearAssets(); });
  return { route, draft, detail, assets, choices, tagsInput, scoreInput, effectiveId, dirty, loading, saving, error, errorCode, notice, readFailed, uncertain, isNew, readonly, disabled, blankPage, blankIndices, blankControlKey, listLocation, guard, load, save, reload, allowCreateAgain, setStatus, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, addFiles, retryAsset };
}
