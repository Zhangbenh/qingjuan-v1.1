import { computed, onUnmounted, reactive, watch, type Ref } from "vue";
import { onBeforeRouteUpdate } from "vue-router";
import { ElMessageBox } from "element-plus";
import { LiveApiError, StaleSessionError, liveErrorMessage, mayHaveWritten } from "../http";
import { useLiveSession } from "../session";
import { useQuestionApi } from "../questions/api";
import { allBlocks, clone, imageCount, serializeDraft, validateDraftQuestion, validateQuestion, validateScoreText } from "../questions/model";
import { validateImageFile } from "../questions/image-validation";
import type { DraftBlock, DraftQuestionBody, IncompleteQuestion, MediaAsset, MediaUpload, QuestionDetail, QuestionType } from "../questions/types";
import { emptyKnowledgeGroups, groupTags, validKnowledgeId, type KnowledgeGroups } from "../knowledge/types";
import { useDraftGuard } from "../roster/draft-guard";
import type { ImportJob, ImportJobItem, MatchingReview } from "./types";
import { autoFillReviewSuggestions, freshReviewSuggestions, reviewItemFingerprint, reviewSelectionStale, sameReviewPoints } from "./review-model";
import { matchingContentSignature } from "./matching-model";

export interface ReviewRow {
  key: string; item: ImportJobItem; detail: QuestionDetail | null;
  form: IncompleteQuestion | null; scoreInput: string; assets: Record<string, MediaAsset>;
  blankPage: number; blankControlKey: number; contentDirty: boolean;
  loading: boolean; saving: boolean; error: string; notice: string;
  selectedIds: string[]; selectedGroups: KnowledgeGroups;
  selectionMode: "saved" | "suggestion" | "manual";
  automaticIds: string[] | null;
  dirty: boolean; stale: boolean; uncertain: boolean; conflict: boolean;
}
interface InternalRow extends ReviewRow { review: MatchingReview | null; requestedStamp: string; readVersion: number; manualOverride: boolean }
interface ReviewOptions { onSaved?: () => Promise<unknown> | unknown }
class UploadFailure extends Error {}
function stable(value: unknown): string {
  return JSON.stringify(value, (_key, item) => item && typeof item === "object" && !Array.isArray(item) ? Object.fromEntries(Object.keys(item).sort().map((key) => [key, item[key]])) : item);
}

/** Polling owns match metadata; only explicit teacher operations change local choices. */
export function useImportReview(job: Readonly<Ref<ImportJob | null>>, options: ReviewOptions = {}) {
  const session = useLiveSession(), api = useQuestionApi();
  const records = reactive<Record<string, InternalRow>>({});
  const rows = computed<ReviewRow[]>(() => (job.value?.items ?? []).map((item) => records[item.importKey]).filter((row): row is InternalRow => !!row));
  const paused = computed(() => session.checking || !!session.error || !session.user);
  const dirty = computed(() => rows.value.some((row) => row.dirty));
  const saving = computed(() => rows.value.some((row) => row.saving));
  let alive = true, generation = 0, active = 0, applying = 0, assetNumber = 0;
  let uploaded = new WeakMap<File, MediaUpload>();
  let queue: string[] = [];
  const queued = new Set<string>(), loadingTokens = new Map<string, symbol>();
  const controllers = new Map<symbol, AbortController>();
  const scope = () => JSON.stringify([session.principalKey, session.workspaceEpoch, job.value?.id]);
  const sameScope = (wanted: string, ticket: number) => alive && generation === ticket && scope() === wanted;
  function clear() {
    generation++; controllers.forEach((controller) => controller.abort());
    uploaded = new WeakMap<File, MediaUpload>();
    queue = []; queued.clear(); loadingTokens.clear();
    Object.values(records).forEach(clearAssets);
    Object.keys(records).forEach((key) => delete records[key]);
  }
  function clearAssets(row: ReviewRow) {
    Object.values(row.assets).forEach((asset) => { if (asset.previewUrl) URL.revokeObjectURL(asset.previewUrl); });
    Object.keys(row.assets).forEach((key) => delete row.assets[key]);
  }
  function scoreText(detail: QuestionDetail) { return detail.defaultScore === null ? "" : String(detail.defaultScore); }
  function refreshFlags(row: InternalRow) {
    row.contentDirty = !!row.detail && !!row.form && matchingContentSignature(row.form, row.scoreInput) !== matchingContentSignature(row.detail, scoreText(row.detail));
    const defaultOnly = row.automaticIds !== null && sameReviewPoints(row.selectedIds, row.automaticIds);
    row.dirty = !!row.detail && (row.contentDirty || !defaultOnly && !sameReviewPoints(row.selectedIds, row.detail.content.knowledgePointIds));
    row.stale = row.contentDirty || reviewSelectionStale(row.detail, row.item, row.review);
  }
  function apply(row: InternalRow, detail: QuestionDetail, preserve = false) {
    applying++;
    try {
      row.detail = detail;
      if (!preserve) {
        clearAssets(row); row.form = clone({ content: detail.content, defaultScore: detail.defaultScore }); row.scoreInput = scoreText(detail);
        row.blankPage = 1; row.blankControlKey++;
        row.selectedIds = [...detail.content.knowledgePointIds];
        row.selectedGroups = clone(detail.content.knowledgeGroups ?? emptyKnowledgeGroups());
        row.selectionMode = "saved"; row.review = null; row.conflict = false; row.automaticIds = null; row.manualOverride = false;
        if (!detail.content.knowledgePointIds.length && autoFillReviewSuggestions(detail, row.item)) {
          const ids = detail.importMatching!.suggestions.map((suggestion) => suggestion.knowledgePointId);
          if (ids.length > 0 && ids.length <= 20 && ids.every(validKnowledgeId) && new Set(ids).size === ids.length) {
            row.selectedIds = [...ids]; row.form.content.knowledgePointIds = [...ids]; row.automaticIds = [...ids];
            delete row.form.content.knowledgeGroups; delete row.form.content.knowledgeTags; row.selectedGroups = emptyKnowledgeGroups();
            row.selectionMode = "suggestion"; row.review = { runId: detail.importMatching!.runId!, basedOnUpdatedAt: detail.importMatching!.basedOnUpdatedAt! };
          }
        }
      }
    } finally { applying--; }
    refreshFlags(row);
  }
  function checked(detail: QuestionDetail, row: InternalRow, selectedJob: ImportJob, expectedStatus?: "draft" | "active") {
    if (!detail || !["draft", "active", "archived"].includes(detail.status) || (expectedStatus && detail.status !== expectedStatus) || typeof detail.updatedAt !== "string" || !/^\d{4}-\d{2}-\d{2}T.+Z$/.test(detail.updatedAt) || !Number.isFinite(Date.parse(detail.updatedAt)) || !detail.content || !Array.isArray(detail.content.knowledgePointIds) || !Array.isArray(detail.content.stem) || !Array.isArray(detail.content.options) || !Array.isArray(detail.allowedActions)) throw new LiveApiError(200, "INVALID_RESPONSE", "题目保存或确认响应不完整，请只重新读取核对。 ");
    if (detail.id !== row.item.questionId || detail.importMatching?.jobId !== selectedJob.id || detail.importMatching.bookId !== selectedJob.bookId || detail.importMatching.importKey !== row.key) throw new LiveApiError(200, "INVALID_RESPONSE", "题目与当前导入批次不一致，请重新读取核对。");
    return detail;
  }
  function enqueue(key: string, force = false) {
    const row = records[key];
    if (!row || !row.item.questionId || row.saving || row.loading || queued.has(key) || loadingTokens.has(key)) return;
    const stamp = reviewItemFingerprint(row.item);
    if (!force && row.requestedStamp === stamp) return;
    queue.push(key); queued.add(key); pump();
  }
  function pump() {
    if (!alive || paused.value || !job.value) return;
    while (active < 4 && queue.length) {
      const key = queue.shift()!; queued.delete(key);
      const row = records[key];
      if (!row || !row.item.questionId || row.saving || row.loading || loadingTokens.has(key)) continue;
      active++; row.loading = true;
      const wanted = scope(), ticket = generation, selectedJob = job.value, readVersion = ++row.readVersion;
      const stamp = reviewItemFingerprint(row.item); row.requestedStamp = stamp;
      const controller = new AbortController(), controllerKey = Symbol(); controllers.set(controllerKey, controller); loadingTokens.set(key, controllerKey);
      void api.get(row.item.questionId, controller.signal).then((record) => {
        if (!sameScope(wanted, ticket) || records[key] !== row || row.readVersion !== readVersion) return;
        const detail = checked(record, row, selectedJob);
        if (row.uncertain) return;
        if ((row.dirty || row.manualOverride) && row.detail && row.detail.updatedAt !== detail.updatedAt) {
          row.conflict = true; row.error = "题目已由其他操作修改，当前选择已保留。请核对后放弃选择并重读，避免覆盖新内容。"; row.stale = true; return;
        }
        apply(row, detail, row.dirty || row.manualOverride); if (!row.uncertain) row.error = "";
      }).catch((failure) => {
        if (!sameScope(wanted, ticket) || records[key] !== row || row.readVersion !== readVersion) return;
        if (failure instanceof StaleSessionError || controller.signal.aborted) row.requestedStamp = "";
        else row.error = `题目读取失败。${liveErrorMessage(failure)}`;
      }).finally(() => {
        controllers.delete(controllerKey); active--;
        if (loadingTokens.get(key) === controllerKey) loadingTokens.delete(key);
        if (sameScope(wanted, ticket) && records[key] === row && row.readVersion === readVersion) {
          row.loading = false;
          if (!paused.value && (row.requestedStamp === "" || reviewItemFingerprint(row.item) !== row.requestedStamp)) enqueue(key, true);
        }
        pump();
      });
    }
  }
  watch(() => scope(), clear, { flush: "sync" });
  watch(() => JSON.stringify([job.value?.id, job.value?.items.map((item) => [item.importKey, reviewItemFingerprint(item)]) ?? []]), () => {
    if (!job.value) return;
    for (const item of job.value.items) {
      let row = records[item.importKey];
      if (!row) row = records[item.importKey] = { key: item.importKey, item, detail: null, form: null, scoreInput: "", assets: {}, blankPage: 1, blankControlKey: 0, contentDirty: false, loading: false, saving: false, error: "", notice: "", selectedIds: [], selectedGroups: emptyKnowledgeGroups(), selectionMode: "saved", dirty: false, stale: false, uncertain: false, conflict: false, review: null, requestedStamp: "", readVersion: 0, automaticIds: null, manualOverride: false };
      row.item = item;
      if (!item.questionId) { if (!row.dirty) { clearAssets(row); row.detail = null; row.form = null; row.selectedIds = []; } continue; }
      refreshFlags(row); enqueue(item.importKey);
    }
  }, { immediate: true });
  // Pure form controls edit the local copy; polling only updates the server baseline.
  watch(() => rows.value.map((row) => [row.key, row.form, row.scoreInput]), () => {
    if (applying) return;
    for (const row of Object.values(records)) {
      if (!row.form) continue;
      const ids = row.form.content.knowledgePointIds;
      if (!sameReviewPoints(ids, row.selectedIds)) {
        row.selectedIds = [...ids]; row.selectionMode = "manual"; row.review = null; row.automaticIds = null; row.manualOverride = true;
      }
      if (row.form.content.knowledgeGroups) row.selectedGroups = clone(row.form.content.knowledgeGroups);
      const used = new Set(allBlocks(row.form).filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey));
      Object.keys(row.assets).filter((key) => !used.has(key)).forEach((key) => { if (row.assets[key]!.previewUrl) URL.revokeObjectURL(row.assets[key]!.previewUrl); delete row.assets[key]; });
      refreshFlags(row);
    }
  }, { deep: true, flush: "sync" });
  watch(() => [session.checking, session.error, session.user?.id, session.scopeEpoch], () => {
    if (paused.value) { controllers.forEach((controller) => controller.abort()); return; }
    for (const row of Object.values(records)) if (!row.detail || !row.requestedStamp) enqueue(row.key, true);
    pump();
  });

  function editable(row: InternalRow | undefined) {
    return !!row && !!job.value && !paused.value && !row.loading && !row.saving && !row.uncertain && !row.conflict && row.item.questionStatus === "draft" && row.detail?.status === "draft" && row.detail.allowedActions.includes("edit");
  }
  function selectManual(key: string, ids: string[], groups?: KnowledgeGroups): boolean {
    const row = records[key]; if (!editable(row)) return false;
    if (ids.length > 20 || new Set(ids).size !== ids.length || ids.some((id) => !validKnowledgeId(id))) { row.error = "请选择最多20个不重复的有效具体知识点。"; return false; }
    row.selectedIds = [...ids]; if (groups) row.selectedGroups = clone(groups);
    if (row.form) { row.form.content.knowledgePointIds = [...ids]; if (groups) { row.form.content.knowledgeGroups = clone(groups); row.form.content.knowledgeTags = groupTags(groups); } }
    row.selectionMode = "manual"; row.review = null; row.automaticIds = null; row.manualOverride = true; row.error = ""; row.notice = ""; refreshFlags(row); return true;
  }
  function applySuggested(key: string, ids?: string[]): boolean {
    const row = records[key]; if (!editable(row)) return false;
    if (row.contentDirty || !freshReviewSuggestions(row.detail, row.item)) { row.error = "题面已修改或这份建议已过期，请手工校对知识点。"; return false; }
    const context = row.detail!.importMatching!;
    const selected = ids ?? context.suggestions.map((suggestion) => suggestion.knowledgePointId);
    if (!selected.length || selected.length > 20 || new Set(selected).size !== selected.length || selected.some((id) => !context.suggestions.some((suggestion) => suggestion.knowledgePointId === id))) { row.error = "请选择当前建议中的有效知识点。"; return false; }
    row.selectedIds = [...selected]; row.selectionMode = "suggestion"; row.review = { runId: context.runId!, basedOnUpdatedAt: context.basedOnUpdatedAt! }; row.automaticIds = null; row.manualOverride = true;
    if (row.form) {
      row.form.content.knowledgePointIds = [...selected];
      if (!sameReviewPoints(selected, row.form.content.knowledgeGroups?.points.map((point) => point.id) ?? [])) {
        delete row.form.content.knowledgeGroups; delete row.form.content.knowledgeTags; row.selectedGroups = emptyKnowledgeGroups();
      }
    }
    row.selectionMode = "suggestion"; row.review = { runId: context.runId!, basedOnUpdatedAt: context.basedOnUpdatedAt! };
    row.error = ""; row.notice = "已放入本页选择，尚未保存。"; refreshFlags(row); return true;
  }
  function markManual(key: string): boolean {
    const row = records[key]; if (!editable(row) || !row.selectedIds.length) return false;
    row.selectionMode = "manual"; row.review = null; row.automaticIds = null; row.manualOverride = true; row.error = ""; row.notice = "已按当前知识点人工校对，请保存或确认此题。"; refreshFlags(row); return true;
  }
  function setScore(key: string, value: string) { const row = records[key]; if (!editable(row) || !row.form) return; row.scoreInput = value; row.form.defaultScore = value.trim() && Number.isFinite(Number(value)) ? Number(value) : null; }
  async function approveChange(row: InternalRow, message: string, title: string) {
    const wanted = scope(), ticket = generation;
    try { await ElMessageBox.confirm(message, title, { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning", closeOnClickModal: false }); return sameScope(wanted, ticket) && records[row.key] === row && editable(row); }
    catch { return false; }
  }
  async function changeType(key: string, value: QuestionType) {
    const row = records[key]; if (!editable(row) || !row.form || value === row.form.content.questionType) return;
    if (!(await approveChange(row, "切换题型会重置选项、空位和参考答案，题干与其他信息保留。", "切换题型"))) return;
    row.form.content.questionType = value;
    row.form.content.options = value === "single" || value === "multiple" ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: "" }] })) : [];
    row.form.content.blankCount = value === "blank" ? 1 : 0;
    row.form.content.referenceAnswer = value === "multiple" ? [] : value === "blank" ? [""] : value === "judge" ? null : "";
    row.blankPage = 1;
  }
  async function changeBlankCount(key: string, value: number | undefined) {
    const row = records[key]; if (!editable(row) || !row.form) return;
    const count = Math.max(1, Math.min(999, Math.floor(value || 1)));
    if (count < (row.form.content.blankCount ?? 0) && !(await approveChange(row, "减少空位会移除后面的参考答案。", "减少空位"))) { row.blankControlKey++; return; }
    const previous = Array.isArray(row.form.content.referenceAnswer) ? row.form.content.referenceAnswer : [];
    row.form.content.blankCount = count; row.form.content.referenceAnswer = Array.from({ length: count }, (_, index) => previous[index] ?? "");
    row.blankPage = Math.min(row.blankPage, Math.ceil(count / 20));
  }
  function addOption(key: string) {
    const row = records[key]; if (!editable(row) || !row.form) return;
    const ids = new Set(row.form.content.options.map((option) => option.id));
    const id = Array.from({ length: 20 }, (_, index) => String.fromCharCode(65 + index)).find((id) => !ids.has(id));
    if (id && row.form.content.options.length < 20) row.form.content.options.push({ id, content: [{ type: "text", text: "" }] });
  }
  async function removeOption(key: string, index: number) {
    const row = records[key]; if (!editable(row) || !row.form) return;
    const option = row.form.content.options[index]; if (!option) return;
    const answer = row.form.content.referenceAnswer;
    if ((Array.isArray(answer) ? answer.includes(option.id) : answer === option.id) && !(await approveChange(row, `选项${option.id}被参考答案引用，移除后同时清除对应答案。`, "移除选项"))) return;
    if (row.form.content.options[index] !== option) return;
    row.form.content.options.splice(index, 1);
    if (Array.isArray(row.form.content.referenceAnswer)) row.form.content.referenceAnswer = row.form.content.referenceAnswer.filter((id) => id !== option.id);
    else if (row.form.content.referenceAnswer === option.id) row.form.content.referenceAnswer = "";
  }
  function moveOption(key: string, index: number, delta: number) {
    const row = records[key]; if (!editable(row) || !row.form || index + delta < 0 || index + delta >= row.form.content.options.length) return;
    const option = row.form.content.options.splice(index, 1)[0]; if (option) row.form.content.options.splice(index + delta, 0, option);
  }
  function blankGroup(key: string, page: number) { const row = records[key]; if (row?.form) row.blankPage = Math.max(1, Math.min(Math.ceil((row.form.content.blankCount ?? 0) / 20) || 1, page)); }
  // Returning from a native picker may trigger /me verification. Receiving a
  // local File is safe for the same workspace; uploads still require editable().
  function acceptsLocalFiles(row: InternalRow | undefined, blocks: DraftBlock[]) {
    return !!row && records[row.key] === row && !!row.form && row.detail?.status === "draft" && row.item.questionStatus === "draft" && row.detail.allowedActions.includes("edit") && session.principalKey === `${row.detail.createdBy}:teacher` && !row.saving && !row.uncertain && !row.conflict && [row.form.content.stem, ...row.form.content.options.map((option) => option.content)].includes(blocks);
  }
  async function addFiles(key: string, blocks: DraftBlock[], files: File[]) {
    const row = records[key]; if (!acceptsLocalFiles(row, blocks) || !row?.form) return;
    const wanted = scope(), ticket = generation;
    for (const file of files) {
      if (!sameScope(wanted, ticket) || !acceptsLocalFiles(row, blocks)) return;
      if (blocks.length >= 200 || imageCount(row.form) >= 4) { row.error = "题干和全部选项最多四张不同图片，每组最多200个内容块。"; return; }
      const assetKey = `review-image-${++assetNumber}`;
      row.assets[assetKey] = { key: assetKey, file, previewUrl: "", status: "validating", error: "" };
      blocks.push({ type: "image", mediaId: "", assetKey, alt: "" });
      try {
        await validateImageFile(file);
        if (!sameScope(wanted, ticket) || !acceptsLocalFiles(row, blocks) || !row.assets[assetKey]) continue;
        row.assets[assetKey]!.previewUrl = URL.createObjectURL(file); row.assets[assetKey]!.status = "ready";
      } catch (failure) { if (sameScope(wanted, ticket) && row.assets[assetKey]) { row.assets[assetKey]!.status = "failed"; row.assets[assetKey]!.error = liveErrorMessage(failure); } }
    }
  }
  async function retryAsset(key: string, assetKey: string) {
    const row = records[key], asset = row?.assets[assetKey]; if (!editable(row) || !asset) return;
    if (asset.status === "uncertain" && !(await approveChange(row, "上次图片上传结果尚未确认，重试可能产生未引用的重复文件。确认重试？", "重新上传图片"))) return;
    const wanted = scope(), ticket = generation;
    try { await validateImageFile(asset.file); if (sameScope(wanted, ticket) && row.assets[assetKey] === asset) { asset.status = "ready"; asset.error = ""; } }
    catch (failure) { if (sameScope(wanted, ticket) && row.assets[assetKey] === asset) { asset.status = "failed"; asset.error = liveErrorMessage(failure); } }
  }
  async function uploadAssets(row: InternalRow, wanted: string, ticket: number) {
    const keys = [...new Set(allBlocks(row.form!).filter((b) => b.type === "image" && "assetKey" in b).map((b) => (b as { assetKey: string }).assetKey))];
    for (const key of keys) {
      const asset = row.assets[key]; if (!asset) throw new UploadFailure("图片草稿已失效，请重新选择。 ");
      if (asset.status === "uncertain") throw new UploadFailure("图片上传结果尚未确认，请核对后主动重试该图片。 ");
      if (!sameScope(wanted, ticket) || paused.value) throw new UploadFailure("登录状态正在核验，恢复后再保存。 ");
      let result = asset.mediaId ? undefined : uploaded.get(asset.file);
      if (!asset.mediaId && !result) {
        asset.status = "uploading";
        try {
          result = await api.upload(asset.file);
          if (!sameScope(wanted, ticket)) throw new StaleSessionError();
          const expectedSuffix = `/api/v1/media/${result?.mediaId}/content`;
          if (!result || !validKnowledgeId(result.mediaId) || !["image/png", "image/jpeg", "image/webp"].includes(result.mimeType) || result.mimeType !== asset.file.type || !Number.isSafeInteger(result.sizeBytes) || result.sizeBytes !== asset.file.size || typeof result.originalName !== "string" || !result.originalName || typeof result.contentUrl !== "string" || !result.contentUrl.startsWith("/") || result.contentUrl.startsWith("//") || !result.contentUrl.endsWith(expectedSuffix) || typeof result.createdAt !== "string" || !Number.isFinite(Date.parse(result.createdAt))) throw new LiveApiError(200, "INVALID_RESPONSE", "图片上传响应不完整，请核对结果后主动重试。 ");
          uploaded.set(asset.file, result);
        }
        catch (failure) { if (sameScope(wanted, ticket)) { asset.status = mayHaveWritten(failure) ? "uncertain" : "failed"; asset.error = liveErrorMessage(failure); } throw new UploadFailure(liveErrorMessage(failure)); }
      }
      if (!sameScope(wanted, ticket) || paused.value) throw new UploadFailure("登录状态正在核验，恢复后再保存。 ");
      asset.mediaId = asset.mediaId || result!.mediaId; asset.status = "uploaded"; asset.error = "";
      allBlocks(row.form!).forEach((block) => { if (block.type === "image" && "assetKey" in block && block.assetKey === key) block.mediaId = asset.mediaId!; });
    }
  }
  function validate(row: InternalRow, complete = false) {
    const problem = row.scoreInput.trim() ? validateScoreText(row.scoreInput) : "";
    if (problem) return problem;
    const value = { ...row.form!, defaultScore: row.scoreInput.trim() ? Number(row.scoreInput) : null };
    return complete ? validateQuestion(value, row.assets, true) : validateDraftQuestion(value, row.assets, true);
  }
  function body(row: InternalRow): DraftQuestionBody {
    const form = row.form!;
    return { ...serializeDraft({ content: { ...form.content, knowledgePointIds: [...row.selectedIds] }, defaultScore: row.scoreInput.trim() ? Number(row.scoreInput) : null }), ...(row.selectionMode === "suggestion" && row.review ? { knowledgeMatchingReview: { ...row.review } } : {}) };
  }
  async function refreshBatch(row: InternalRow, wanted: string, ticket: number) {
    try { await options.onSaved?.(); }
    catch { if (sameScope(wanted, ticket)) row.notice += " 批次统计刷新失败，已保存结果不受影响，可刷新进度。"; }
  }
  async function persist(row: InternalRow, wanted: string, ticket: number) {
    const problem = validate(row);
    if (problem) { row.error = problem; return false; }
    if (row.selectionMode === "suggestion" && row.stale) { row.error = "题面已变化或建议已过期；请展开后按当前知识点人工校对，或重新选择知识点。"; return false; }
    await uploadAssets(row, wanted, ticket);
    if (!sameScope(wanted, ticket) || paused.value) throw new UploadFailure("登录状态正在核验，恢复后再保存。 ");
    const request = body(row), finalProblem = validateDraftQuestion(request);
    if (finalProblem) { row.error = finalProblem; return false; }
    const response = await api.update(row.detail!.id, request, row.detail!.updatedAt);
    if (!sameScope(wanted, ticket)) return false;
    const result = checked(response, row, job.value!, "draft");
    apply(row, result); row.uncertain = false; row.error = ""; row.notice = "题目与知识点已保存至草稿，尚未确认为可用。"; return true;
  }
  function writeFailure(row: InternalRow, failure: unknown, saved: boolean) {
    if (failure instanceof UploadFailure) { row.error = `图片尚未完成上传，题目输入已保留。${failure.message}`; }
    else if (mayHaveWritten(failure)) { row.uncertain = true; row.error = `${saved ? "知识点已保存；确认" : "保存"}结果尚未确认。请只点击“核对结果”读取，不要重复提交。`; }
    else { row.error = `${saved ? "知识点已保存至草稿，但确认未完成。" : ""}${liveErrorMessage(failure)}`; if (failure instanceof LiveApiError && failure.status === 409) row.conflict = true; }
    refreshFlags(row);
  }
  async function save(key: string): Promise<boolean> {
    const row = records[key]; if (!editable(row)) return false;
    if (row.contentDirty && row.selectionMode === "suggestion") markManual(key);
    if (!row.dirty) return true;
    const wanted = scope(), ticket = generation; row.readVersion++; row.saving = true; row.error = ""; row.notice = "";
    try { const saved = await persist(row, wanted, ticket); if (saved) await refreshBatch(row, wanted, ticket); return saved; }
    catch (failure) { if (sameScope(wanted, ticket)) writeFailure(row, failure, false); return false; }
    finally { if (sameScope(wanted, ticket)) { row.saving = false; enqueue(key); } }
  }
  async function confirm(key: string): Promise<boolean> {
    const row = records[key]; if (!editable(row) || !row.detail?.allowedActions.includes("activate")) return false;
    if (row.contentDirty && row.selectionMode === "suggestion") markManual(key);
    const problem = validate(row, true);
    if (problem) { row.error = problem; return false; }
    const wanted = scope(), ticket = generation; row.readVersion++; let saved = false;
    row.saving = true; row.error = ""; row.notice = "";
    try {
      if (row.dirty || row.selectionMode === "suggestion") { if (!(await persist(row, wanted, ticket))) return false; saved = true; }
      if (!sameScope(wanted, ticket)) return false;
      const response = await api.status(row.detail!.id, "active", row.detail!.updatedAt);
      if (!sameScope(wanted, ticket)) return false;
      const result = checked(response, row, job.value!, "active");
      apply(row, result); row.item = { ...row.item, questionStatus: "active" }; row.error = ""; row.uncertain = false; row.notice = "已确认为可用，可在题库中组卷。";
      await refreshBatch(row, wanted, ticket); return true;
    } catch (failure) { if (sameScope(wanted, ticket)) writeFailure(row, failure, saved); return false; }
    finally { if (sameScope(wanted, ticket)) { row.saving = false; enqueue(key); } }
  }
  async function reconcile(key: string): Promise<boolean> {
    const row = records[key]; if (!row || !row.item.questionId || paused.value || row.saving || row.loading) return false;
    const wanted = scope(), ticket = generation; row.readVersion++; row.loading = true;
    try {
      const response = await api.get(row.item.questionId);
      if (!sameScope(wanted, ticket)) return false;
      const result = checked(response, row, job.value!);
      const requested = body(row); delete requested.knowledgeMatchingReview;
      const equal = stable(requested) === stable(serializeDraft(result));
      if (!equal && row.dirty && result.updatedAt !== row.detail?.updatedAt) {
        row.error = "服务器内容已变化，当前选择仍保留。请核对后放弃选择并重读，避免覆盖其他修改。"; row.conflict = true; row.uncertain = false; return false;
      }
      const preserveSelection = !equal && row.dirty;
      apply(row, result, preserveSelection); row.uncertain = false; row.error = "";
      row.item = { ...row.item, questionStatus: result.status };
      row.notice = result.status === "active" ? "已核对：该题已经可用。" : equal ? "已核对：知识点已保存为草稿，可以继续确认。" : preserveSelection ? "已读取服务器当前版本，原选择保留，请核对后操作。" : "已读取服务器当前版本，请核对后操作。";
      await refreshBatch(row, wanted, ticket); return true;
    } catch (failure) { if (sameScope(wanted, ticket)) row.error = `核对失败，当前选择保留。${liveErrorMessage(failure)}`; return false; }
    finally { if (sameScope(wanted, ticket)) { row.loading = false; enqueue(key); } }
  }
  function retry(key: string) { enqueue(key, true); }
  function discard(key: string) { const row = records[key]; if (!row || row.saving || paused.value) return; if (row.detail) apply(row, row.detail); row.uncertain = false; row.conflict = false; row.error = ""; row.requestedStamp = ""; enqueue(key, true); }
  function discardAll() { Object.values(records).forEach((row) => { if (row.detail) apply(row, row.detail); row.error = ""; }); }
  async function saveAll() { for (const row of rows.value.filter((row) => row.dirty)) if (!(await save(row.key))) return false; return !dirty.value; }
  const guard = useDraftGuard(dirty, saving, saveAll, discardAll);
  onBeforeRouteUpdate((to, from) => to.params.jobId === from.params.jobId ? true : guard.allow());
  onUnmounted(() => { alive = false; clear(); });
  return { rows, dirty, saving, paused, guard, retry, applySuggested, selectManual, markManual, setScore, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, addFiles, retryAsset, save, confirm, reconcile, discard };
}
