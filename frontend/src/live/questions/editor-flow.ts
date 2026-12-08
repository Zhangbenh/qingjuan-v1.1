import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useDraftGuard } from "../roster/draft-guard";
import { useKnowledgeApi } from "../knowledge/api";
import { groupTags, groupsForPoints } from "../knowledge/types";
import { canAddKnowledgeNode } from "../knowledge/picker-model";
import { matchingContentSignature, matchingIsStale } from "../question-imports/matching-model";
import type { MatchingReview } from "../question-imports/types";
import { useQuestionApi } from "./api";
import { knowledgeEditorQuery, knowledgeReturnFromQuery, knowledgeReturnLocation } from "./knowledge-return";
import { importReviewLocation } from "./import-return";
import { allBlocks, clone, filterQuery, filtersFromQuery, imageCount, imageKey, newQuestion, serializeDraft, validateQuestion, validateDraftQuestion, validateScoreText, mayHaveWritten } from "./model";
import { validateImageFile } from "./image-validation";
import { RECOGNITION_ARCHIVED } from "../recognitions/archive";
import { emptyQualityReview, qualityBlocksActivation, qualityReviewChanged, qualityReviewCommand, validateQualityReview, openQualityIssues } from "../recognitions/quality";
import type { QualityReviewInput } from "../recognitions/types";
import { neutralCropName, placeCropBlock, type RecognitionCrop } from "../recognitions/crop";
import type { DraftBlock, QuestionDetail, QuestionType, MediaAsset, MediaUpload, ImageChoice, IncompleteQuestion } from "./types";

export function useQuestionEditor() {
  const api = useQuestionApi(), knowledge = useKnowledgeApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const owner = session.principalKey;
  const draft = reactive<IncompleteQuestion>(newQuestion()), assets = reactive<Record<string, MediaAsset>>({});
  const detail = shallowRef<QuestionDetail | null>(null), baseline = ref("");
  const qualityReview = reactive<QualityReviewInput>(emptyQualityReview());
  const baselineUpdatedAt = ref("");
  const matchingBaseline = ref(""), matchingReview = shallowRef<MatchingReview | null>(null), matchingAdoptedIds = ref("");
  const scoreInput = ref("5"), knownCreatedId = ref("");
  const loading = ref(false), saving = ref(false), error = ref(""), errorCode = ref(""), notice = ref(""), readFailed = ref(false), uncertain = ref(false);
  const committed = ref(false), blankControlKey = ref(0);
  const id = computed(() => typeof route.params.questionId === "string" ? route.params.questionId : "");
  const effectiveId = computed(() => id.value || knownCreatedId.value);
  const knowledgeReturn = computed(() => knowledgeReturnFromQuery(route.query));
  const editorQuery = () => {
    if (knowledgeReturn.value) return knowledgeEditorQuery(knowledgeReturn.value);
    if (route.query.bank === "browse") return { bank: "browse" };
    return filterQuery({ ...filtersFromQuery(route.query), ...(detail.value?.status === "draft" ? { status: "draft" as const, page: 1 } : {}) });
  };
  const isNew = computed(() => !effectiveId.value);
  const signature = () => JSON.stringify([draft, scoreInput.value, qualityReview]);
  const dirty = computed(() => signature() !== baseline.value);
  const matchingStale = computed(() => !!detail.value?.importMatching && matchingIsStale(detail.value.importMatching, baselineUpdatedAt.value, matchingBaseline.value, matchingContentSignature(draft, scoreInput.value)));
  const matchingBookId = computed(() => detail.value?.status === "draft" ? detail.value.importMatching?.bookId : undefined);
  const readonly = computed(() => !isNew.value && (!detail.value || detail.value.status === "archived" || !detail.value.allowedActions.includes("edit")));
  const disabled = computed(() => readonly.value || saving.value || loading.value || readFailed.value || uncertain.value);
  const qualityBlocked = computed(() => !RECOGNITION_ARCHIVED && detail.value?.status === "draft" && !!detail.value.recognition && qualityBlocksActivation(detail.value.recognition.quality));
  const canActivateQuality = computed(() => !qualityBlocked.value || qualityReviewChanged(qualityReview) && !validateQualityReview(qualityReview, detail.value?.recognition?.quality) && !openQualityIssues(detail.value?.recognition?.quality).some((issue) => issue.requiresEdit && issue.severity === "blocking"));
  function updateQualityReview(value: QualityReviewInput) { Object.assign(qualityReview, { ...value, expectedRevision: qualityReview.expectedRevision || detail.value?.recognition?.quality?.revision || "" }); }
  const choices = computed<ImageChoice[]>(() => {
    const values = new Map<string, DraftBlock>();
    allBlocks(draft).filter((b) => b.type === "image").forEach((b) => values.set(imageKey(b), b));
    return [...values].filter(([key]) => key).map(([key, block], index) => ({ key, block, label: `图片${index + 1}${block.type === 'image' && block.alt ? ` · ${block.alt}` : ''}` }));
  });
  const blankPage = computed(() => { const raw = route.query.blankPage; const page = typeof raw === "string" && /^[1-9][0-9]*$/.test(raw) ? Number(raw) : 1; return Math.max(1, Math.min(Math.ceil((draft.content.blankCount ?? 0) / 20) || 1, page)); });
  const blankIndices = computed(() => Array.from({ length: Math.min(20, Math.max(0, (draft.content.blankCount ?? 0) - (blankPage.value - 1) * 20)) }, (_, i) => (blankPage.value - 1) * 20 + i));
  let alive = true, sequence = 0, loadedId = "", skipRouteId = "", assetNumber = 0;
  let controller: AbortController | undefined;
  let lastRawId = id.value, canonicalTimer: ReturnType<typeof setTimeout> | undefined;
  const uploaded = new WeakMap<File, MediaUpload>();
  watch(() => JSON.stringify([...draft.content.knowledgePointIds].sort()), (value) => {
    if (matchingReview.value && value !== matchingAdoptedIds.value) matchingReview.value = null;
  }, { flush: "sync" });
  function clearAssets() { Object.values(assets).forEach((asset) => { if (asset.previewUrl) URL.revokeObjectURL(asset.previewUrl); }); Object.keys(assets).forEach((key) => delete assets[key]); }
  function apply(record: QuestionDetail) {
    clearAssets(); detail.value = record; Object.assign(draft, clone({ content: record.content, defaultScore: record.defaultScore }));
    draft.content.explanation ??= "";
    if (!id.value) knownCreatedId.value = record.id;
    scoreInput.value = record.defaultScore === null ? "" : String(record.defaultScore);
    Object.assign(qualityReview, emptyQualityReview(record.recognition?.quality?.revision));
    baseline.value = signature(); loadedId = record.id; readFailed.value = false; uncertain.value = false;
    baselineUpdatedAt.value = record.updatedAt;
    matchingBaseline.value = matchingContentSignature(draft, scoreInput.value); matchingReview.value = null; matchingAdoptedIds.value = "";
  }
  function discard() {
    if (detail.value) apply(detail.value);
    else { clearAssets(); Object.assign(draft, newQuestion()); scoreInput.value = "5"; Object.assign(qualityReview, emptyQualityReview()); baseline.value = signature(); }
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
        void router.replace({ path: `/live/teacher/questions/${knownCreatedId.value}/edit`, query: editorQuery() });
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
      if (!loadedId) { Object.assign(draft, newQuestion()); scoreInput.value = "5"; baseline.value = signature(); loadedId = "new"; }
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
  async function addCrop(crop: RecognitionCrop): Promise<boolean> {
    if (RECOGNITION_ARCHIVED || disabled.value || !detail.value?.recognition) return false;
    const prior = signature(), questionId = effectiveId.value;
    try {
      await validateImageFile(crop.file);
      if (!alive || session.principalKey !== owner || disabled.value || effectiveId.value !== questionId) return false;
      if (signature() !== prior) { error.value = "题目输入已变化，请重新选择裁图位置；当前输入保留。"; return false; }
      const key = `local-image-${++assetNumber}`;
      const block: DraftBlock = { type: "image", mediaId: "", assetKey: key, alt: neutralCropName(crop.target) };
      const previewUrl = URL.createObjectURL(crop.file);
      const problem = placeCropBlock(draft, crop.target, crop.replacement, block);
      if (problem) { URL.revokeObjectURL(previewUrl); error.value = problem; return false; }
      assets[key] = { key, file: crop.file, previewUrl, status: "ready", error: "" };
      notice.value = "裁图已放入对应位置，请核对预览并保存草稿。"; error.value = "";
      return true;
    } catch (failure) { if (alive && session.principalKey === owner) error.value = liveErrorMessage(failure); return false; }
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
  async function save(updateLocation = true, asDraft = detail.value?.status === "draft"): Promise<boolean> {
    if (disabled.value) return false;
    if (matchingReview.value && matchingStale.value) { error.value = "题面已变化，先前采用的AI建议已过期。请保存题面后重新匹配，或改为人工校对知识点；当前输入保留。"; return false; }
    if (!RECOGNITION_ARCHIVED && detail.value?.status === "draft" && detail.value.recognition) { error.value = validateQualityReview(qualityReview, detail.value.recognition.quality); if (error.value) return false; }
    error.value = asDraft && !scoreInput.value.trim() ? "" : validateScoreText(scoreInput.value); if (error.value) return false;
    draft.defaultScore = !scoreInput.value.trim() ? null : Number(scoreInput.value);
    error.value = asDraft ? validateDraftQuestion(draft, assets, true) : validateQuestion(draft, assets, true); errorCode.value = "";
    if (error.value) return false;
    saving.value = true; committed.value = false;
    let phase: "upload" | "question" = "upload";
    try {
      await uploadAssets(); await ensureOwner();
      error.value = asDraft ? validateDraftQuestion(draft) : validateQuestion(draft); if (error.value) return false;
      const body = serializeDraft(draft);
      if (matchingReview.value) body.knowledgeMatchingReview = { ...matchingReview.value };
      if (!RECOGNITION_ARCHIVED && detail.value?.status === "draft" && detail.value.recognition) {
        const review = qualityReviewCommand(qualityReview, detail.value.recognition.quality);
        if (review) body.qualityReview = review;
      }
      const priorId = effectiveId.value; const token = baselineUpdatedAt.value;
      phase = "question";
      const result = priorId ? await api.update(priorId, body, token!) : await api.create({ ...body, ...(asDraft ? { status: "draft" as const } : {}) });
      if (!alive || session.principalKey !== owner) throw new StaleSessionError();
      apply(result); notice.value = result.status === "draft" ? "草稿已保存，确认可用前不会进入组卷。" : "已保存。";
      committed.value = true;
      if (!id.value && updateLocation) {
        skipRouteId = result.id;
        await router.replace({ path: `/live/teacher/questions/${result.id}/edit`, query: { ...editorQuery(), ...(route.query.blankPage ? { blankPage: route.query.blankPage } : {}) } });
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
    if (record.status === "draft" || !record.allowedActions.includes(next === "archived" ? "archive" : "restore")) return;
    if (!(await confirm(next === "archived" ? "归档后只读，已有试卷副本与图片引用保留。" : "恢复后可以继续编辑。", next === "archived" ? "归档题目" : "恢复题目"))) return;
    saving.value = true; committed.value = false; error.value = "";
    try { await ensureOwner(); const result = await api.status(record.id, next, record.updatedAt); apply(result); notice.value = next === "archived" ? "题目已归档，只读。" : "题目已恢复。"; committed.value = true; await load(true); }
    catch (failure) { error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : ""; if (mayHaveWritten(failure)) { readFailed.value = true; error.value = "状态变更结果尚未确认，请只重新读取题目核对。"; } }
    finally { saving.value = false; }
  }
  async function activate() {
    if (!detail.value || detail.value.status !== "draft" || disabled.value) return;
    if (!canActivateQuality.value) { error.value = "还有未处理的质量问题，请对照原图修正并保存核对记录。"; return; }
    if (!(await confirm("确认已经核对题干、选项、参考答案和知识点？系统会先保存草稿，再完整检查；通过后同一道题可用于组卷。", "确认为可用"))) return;
    if (!(await save(false, true))) return;
    const record = detail.value!;
    if (!RECOGNITION_ARCHIVED && record.recognition && qualityBlocksActivation(record.recognition.quality)) { error.value = "草稿已保存，仍有待处理的质量问题；处理后才能确认为可用。"; return; }
    saving.value = true; error.value = "";
    try { await ensureOwner(); const result = await api.status(record.id, "active", record.updatedAt); apply(result); notice.value = "题目已确认为可用，题号保持不变。"; }
    catch (failure) { error.value = liveErrorMessage(failure); errorCode.value = failure instanceof LiveApiError ? failure.code : ""; if (mayHaveWritten(failure)) { readFailed.value = true; error.value = "确认结果尚未收到，请只重新读取题目核对。"; } }
    finally { saving.value = false; }
  }
  async function deleteDraft() {
    const record = detail.value;
    if (!record || record.status !== "draft" || saving.value || loading.value) return;
    if (!(await confirm("删除这份草稿？当前未保存修改一并放弃，题库中的这份草稿将被删除。", "删除草稿"))) return;
    saving.value = true; error.value = "";
    try { await ensureOwner(); await api.delete(record.id, baselineUpdatedAt.value); baseline.value = signature(); committed.value = true; await router.push(listLocation.value); }
    catch (failure) { error.value = liveErrorMessage(failure); if (mayHaveWritten(failure)) { readFailed.value = true; error.value = "删除结果尚未收到，请重新读取或在题库核对，不要重复操作。"; } }
    finally { saving.value = false; }
  }
  async function applySuggestions(ids?: string[]) {
    if (RECOGNITION_ARCHIVED || disabled.value || !detail.value?.recognition) return;
    if (dirty.value) { error.value = "当前有未保存修改，请先保存或放弃，再主动采用AI建议。"; return; }
    if (detail.value.recognition.basedOnUpdatedAt && detail.value.recognition.basedOnUpdatedAt !== baselineUpdatedAt.value) { error.value = "建议基于旧题目版本，请保存当前题目后重新推荐。"; return; }
    const source = detail.value.recognition;
    const currentId = effectiveId.value, token = baselineUpdatedAt.value;
    const suggestion = ids ? clone(draft) : source.latestResult && clone(source.latestResult);
    if (!suggestion) { error.value = "没有可载入的识别建议。"; return; }
    if (ids) suggestion.content.knowledgePointIds = [...new Set(ids)];
    try {
      const invalid = validateDraftQuestion(suggestion); if (invalid) { error.value = `AI建议无法作为草稿采用：${invalid}`; return; }
      const result = await knowledge.list();
      if (!alive || session.principalKey !== owner || effectiveId.value !== currentId || baselineUpdatedAt.value !== token || dirty.value) return;
      const groups = groupsForPoints(suggestion.content.knowledgePointIds, new Map(result.items.map((node) => [node.id, node])));
      suggestion.content.knowledgeGroups = groups; suggestion.content.knowledgeTags = groupTags(groups);
      Object.assign(draft, suggestion); scoreInput.value = draft.defaultScore === null ? "" : String(draft.defaultScore);
      notice.value = ids ? "知识点建议已载入当前输入，仍需保存。" : "新识别建议已载入，核对并保存后才会更新草稿。";
    } catch (failure) { if (alive && session.principalKey === owner && !(failure instanceof StaleSessionError)) error.value = `暂未采用建议，当前输入保留。${liveErrorMessage(failure)}`; }
  }
  async function applyMatchingSuggestions(ids: string[]) {
    const context = detail.value?.importMatching;
    if (!context || disabled.value || detail.value?.status !== "draft") return;
    if (matchingStale.value || !context.runId || !context.basedOnUpdatedAt) { error.value = "这份知识点建议已过期，请先保存当前题面并重新匹配；也可在本册目录中手工选择。"; return; }
    const unique = [...new Set(ids)];
    if (!unique.length || unique.length > 20 || unique.some((id) => !context.suggestions.some((s) => s.knowledgePointId === id))) { error.value = "请选择1—20个当前建议。"; return; }
    if (draft.content.knowledgePointIds.length && !(await confirm("采用将替换当前知识点选择，题面和答案保持。采用后仍须保存草稿。", "采用知识点建议"))) return;
    const wanted = effectiveId.value, token = baselineUpdatedAt.value, prior = signature();
    if (context.basedOnUpdatedAt !== token || detail.value?.importMatching?.runId !== context.runId) { error.value = "题目或匹配建议已变化，当前输入保留，请重新核对建议。"; return; }
    try {
      const result = await knowledge.list();
      if (!alive || session.principalKey !== owner || effectiveId.value !== wanted || baselineUpdatedAt.value !== token || signature() !== prior || matchingStale.value || detail.value?.importMatching?.runId !== context.runId) return;
      const nodes = new Map(result.items.map((n) => [n.id, n]));
      const rules = { filterMode: false, subject: draft.content.subject, bookId: context.bookId, availableIds: new Set(nodes.keys()) };
      if (unique.some((id) => !canAddKnowledgeNode(id, nodes, rules))) { error.value = "部分建议已停用、缺失或不在本册，未采用。请重新匹配或手工选择。"; return; }
      const groups = groupsForPoints(unique, nodes);
      matchingAdoptedIds.value = JSON.stringify([...unique].sort());
      draft.content.knowledgePointIds = unique; draft.content.knowledgeGroups = groups; draft.content.knowledgeTags = groupTags(groups);
      matchingReview.value = { runId: context.runId, basedOnUpdatedAt: context.basedOnUpdatedAt };
      notice.value = "知识点建议已填入当前表单，尚未保存。请核对后保存草稿或确认为可用。"; error.value = "";
    } catch (failure) { if (alive && session.principalKey === owner && !(failure instanceof StaleSessionError)) error.value = `未采用建议，输入保留。${liveErrorMessage(failure)}`; }
  }
  async function manualMatching() {
    if (!matchingReview.value || disabled.value) return;
    if (!(await confirm("由你人工核对并确定当前知识点选择，不再按旧AI建议提交。确认已经检查当前题面与本册知识点？", "改为人工校对"))) return;
    matchingReview.value = null; matchingAdoptedIds.value = ""; error.value = ""; notice.value = "已改为人工校对；请核对知识点后保存。";
  }
  async function changeType(value: QuestionType) {
    if (value === draft.content.questionType) return;
    if (!(await confirm("切换题型会重置当前选项、空位和参考答案，题干与其他信息保留。", "切换题型"))) return;
    draft.content.questionType = value;
    draft.content.options = value === "single" || value === "multiple" ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: "" }] })) : [];
    draft.content.blankCount = value === "blank" ? 1 : 0;
    draft.content.referenceAnswer = value === "multiple" ? [] : value === "blank" ? [""] : value === "judge" ? null : "";
  }
  async function changeBlankCount(value: number | undefined) {
    const count = Math.max(1, Math.min(999, Math.floor(value || 1)));
    if (count < (draft.content.blankCount ?? 0) && !(await confirm("减少空位会移除后面空位的参考答案。", "减少空位"))) { blankControlKey.value++; return; }
    const previous = Array.isArray(draft.content.referenceAnswer) ? draft.content.referenceAnswer : [];
    draft.content.blankCount = count; draft.content.referenceAnswer = Array.from({ length: count }, (_, index) => previous[index] ?? "");
  }
  function addOption() { const ids = new Set(draft.content.options.map((o) => o.id)); const id = Array.from({ length: 20 }, (_, i) => String.fromCharCode(65 + i)).find((id) => !ids.has(id)); if (id && draft.content.options.length < 20) draft.content.options.push({ id, content: [{ type: "text", text: "" }] }); }
  async function removeOption(index: number) {
    const item = draft.content.options[index]; if (!item || (!isNew.value && detail.value?.status !== "draft" && draft.content.options.length <= 2)) return;
    const referenced = Array.isArray(draft.content.referenceAnswer) ? draft.content.referenceAnswer.includes(item.id) : draft.content.referenceAnswer === item.id;
    if (referenced && !(await confirm(`选项${item.id}被参考答案引用，移除后会同时清除对应答案。`, "移除被引用选项"))) return;
    if (!alive || session.principalKey !== owner) return;
    const removed = draft.content.options.splice(index, 1)[0]; if (!removed) return;
    if (Array.isArray(draft.content.referenceAnswer)) draft.content.referenceAnswer = draft.content.referenceAnswer.filter((id) => id !== removed.id); else if (draft.content.referenceAnswer === removed.id) draft.content.referenceAnswer = "";
  }
  function moveOption(index: number, delta: number) { const item = draft.content.options.splice(index, 1)[0]; if (item) draft.content.options.splice(index + delta, 0, item); }
  function blankGroup(page: number) { return router.replace({ query: { ...route.query, blankPage: String(page) } }); }
  const listLocation = computed(() => detail.value?.importMatching && route.query.importJobId === detail.value.importMatching.jobId ? importReviewLocation(detail.value.importMatching.jobId, route.query) : knowledgeReturn.value ? knowledgeReturnLocation(knowledgeReturn.value) : { path: "/live/teacher/questions", query: editorQuery() });
  const listLabel = computed(() => detail.value?.importMatching && route.query.importJobId === detail.value.importMatching.jobId ? "导入批次校对" : knowledgeReturn.value ? "知识点管理" : detail.value?.status === "draft" && route.query.bank !== "browse" ? "题库草稿" : "我的题库");
  onUnmounted(() => { alive = false; sequence++; controller?.abort(); if (canonicalTimer) clearTimeout(canonicalTimer); clearAssets(); });
  return { route, draft, detail, matchingStale, matchingBookId, matchingReview, applyMatchingSuggestions, manualMatching, qualityReview, qualityBlocked, canActivateQuality, updateQualityReview, assets, choices, scoreInput, effectiveId, dirty, loading, saving, error, errorCode, notice, readFailed, uncertain, isNew, readonly, disabled, blankPage, blankIndices, blankControlKey, listLocation, listLabel, guard, load, save, reload, allowCreateAgain, setStatus, activate, deleteDraft, applySuggestions, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, addFiles, addCrop, retryAsset };
}
