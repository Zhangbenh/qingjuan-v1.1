<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import KnowledgeSelector from "../knowledge/KnowledgeSelector.vue";
import { useKnowledgeApi } from "../knowledge/api";
import { groupTags } from "../knowledge/types";
import DraftDecision from "../roster/DraftDecision.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import ImportReviewDetail from "./ImportReviewDetail.vue";
import { useImportJob } from "./flow";
import { useImportReview, type ReviewRow } from "./review-flow";
import { freshReviewSuggestions } from "./review-model";
import { importJobPending, importJobStatusLabel, importJobWaitingForProvider, importMatchingPaused, importMatchingPending, importMatchingStatusLabel, importQuestionState, type ImportItemStatus } from "./types";
import { useLiveSession } from "../session";
import { resolveReturnTo } from "../navigation/return-to";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";

const route = useRoute(), router = useRouter();
const session = useLiveSession();
const importBack = computed(() => resolveReturnTo(route.query, { to: "/live/teacher/questions/imports", label: "← 导入批次" }, route.path));
const { job, loading, saving, error, notice, paused, busy, pendingRun, load, run } = useImportJob();
const waitingForProvider = computed(() => !!job.value && importJobWaitingForProvider(job.value));
const review = useImportReview(job, { onSaved: load });
const knowledgeApi = useKnowledgeApi();
let knowledgeRequest: ReturnType<typeof knowledgeApi.list> | undefined;
let knowledgeController: AbortController | undefined;
function loadKnowledgeCatalog() {
  if (knowledgeRequest) return knowledgeRequest;
  knowledgeController = new AbortController();
  const request = knowledgeApi.list(knowledgeController.signal);
  knowledgeRequest = request;
  void request.catch(() => { if (knowledgeRequest === request) knowledgeRequest = undefined; });
  return request;
}
function clearKnowledgeCatalog() {
  knowledgeController?.abort();
  knowledgeController = undefined;
  knowledgeRequest = undefined;
}
watch([() => session.scopeEpoch, () => job.value?.id], clearKnowledgeCatalog);
onUnmounted(clearKnowledgeCatalog);
const pageElement = ref<HTMLElement | null>(null);
const questionElements = new Map<string, HTMLElement>();
let positionSequence = 0, alive = true;
const positionScope = () => JSON.stringify([session.principalKey, session.workspaceEpoch, job.value?.id]);
function setQuestionElement(key: string, element: unknown) {
  if (element instanceof HTMLElement) questionElements.set(key, element);
  else questionElements.delete(key);
}
function positionIntent(key: string) {
  const keys = filteredRows.value.map((row) => row.key), index = keys.indexOf(key);
  return { ticket: ++positionSequence, scope: positionScope(), location: route.fullPath,
    keys: [key, ...keys.slice(index + 1), ...keys.slice(0, index).reverse()] };
}
type PositionIntent = ReturnType<typeof positionIntent>;
function positionCurrent(intent: PositionIntent) {
  return alive && intent.ticket === positionSequence && intent.scope === positionScope() && intent.location === route.fullPath && !paused.value;
}
async function showPosition(intent: PositionIntent, correction = false) {
  await nextTick();
  await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  if (!positionCurrent(intent)) return;
  const card = intent.keys.map((key) => questionElements.get(key)).find((element) => element?.isConnected);
  const target = correction ? card?.querySelector<HTMLElement>(".review-correction > summary") : card?.querySelector<HTMLElement>(".review-card-heading");
  const element = target ?? pageElement.value?.querySelector<HTMLElement>("h1");
  if (!element) return;
  const headerBottom = document.querySelector<HTMLElement>(".live-topbar")?.getBoundingClientRect().bottom ?? 72;
  window.scrollTo({ top: Math.max(0, window.scrollY + element.getBoundingClientRect().top - headerBottom - 16), behavior: "instant" });
}
async function finishEdit(intent: PositionIntent, key: string) {
  if (!positionCurrent(intent)) return;
  if (expanded.value === key) {
    await setQuery({ reviewItem: undefined });
    intent.location = route.fullPath;
  }
  await showPosition(intent);
}
watch(positionScope, () => { positionSequence++; });
onUnmounted(() => { alive = false; positionSequence++; questionElements.clear(); });
const views = ["all", "draft", "attention", "failed", "confirmed"] as const;
type View = typeof views[number];
const currentView = computed<View>(() => typeof route.query.reviewView === "string" && views.includes(route.query.reviewView as View) ? route.query.reviewView as View : "all");
const search = ref("");
watch(() => route.query.reviewSearch, (value) => { search.value = typeof value === "string" ? value.slice(0, 200) : ""; }, { immediate: true });
const expanded = computed(() => typeof route.query.reviewItem === "string" ? route.query.reviewItem : "");
function suggestions(row: ReviewRow) { return row.detail?.importMatching?.suggestions ?? row.item.suggestions; }
function warnings(row: ReviewRow) { return [...new Set([...(row.detail?.importMatching?.warnings ?? []), ...row.item.warnings])]; }
function status(row: ReviewRow) { return row.detail?.status ?? row.item.questionStatus; }
function needsMatchingReview(row: ReviewRow) { return status(row) === "draft" && row.item.status === "matched" && !!row.detail && !row.selectedIds.length; }
function matchingReviewHint(row: ReviewRow) {
  if (row.stale) return "建议已过期，请手工选择。";
  const warning = warnings(row)[0];
  return warning && warning.length <= 80 ? warning : "请核对建议或手工选择。";
}
function attention(row: ReviewRow) { return status(row) === "draft" && !!(needsMatchingReview(row) || warnings(row).length || row.stale || row.item.error || row.error || row.uncertain); }
function canAdopt(row: ReviewRow) {
  return !paused.value && !saving.value && !row.loading && !row.saving && !row.uncertain && !row.conflict && !row.contentDirty
    && !!row.detail?.allowedActions.includes("edit") && freshReviewSuggestions(row.detail, row.item);
}
function matches(row: ReviewRow, view: View) {
  if (view === "all") return true;
  if (view === "draft") return status(row) === "draft";
  if (view === "attention") return attention(row);
  if (view === "failed") return status(row) === "draft" && (row.item.status === "failed" || !!row.error);
  return status(row) === "active" || status(row) === "archived";
}
const counts = computed(() => Object.fromEntries(views.map((view) => [view, review.rows.value.filter((row) => matches(row, view)).length])) as Record<View, number>);
const dirtyCount = computed(() => review.rows.value.filter((row) => row.dirty).length);
const labels: Record<View, string> = { all: "全部", draft: "待校对", attention: "有疑点", failed: "失败", confirmed: "已确认" };
function stem(row: ReviewRow) { return (row.form ?? row.detail)?.content.stem.filter((block) => block.type === "text").map((block) => block.text).join("\n") ?? ""; }
const filteredRows = computed(() => {
  const query = typeof route.query.reviewSearch === "string" ? route.query.reviewSearch.trim().toLocaleLowerCase() : "";
  return review.rows.value.filter((row) => matches(row, currentView.value) && (!query || [row.item.sourceNumber, row.key, stem(row), ...pointNames(row).map((p) => p.path)].join(" ").toLocaleLowerCase().includes(query)));
});
async function setQuery(values: Record<string, string | undefined>) { await router.replace({ query: { ...route.query, ...values } }); }
async function selectView(value: string | number | boolean | undefined) { if (typeof value === "string" && views.includes(value as View)) { positionSequence++; await setQuery({ reviewView: value === "all" ? undefined : value }); } }
async function applySearch() { positionSequence++; await setQuery({ reviewSearch: search.value.trim().slice(0, 200) || undefined }); }
async function toggle(row: ReviewRow) {
  const opening = expanded.value !== row.key, intent = positionIntent(row.key);
  await setQuery({ reviewItem: opening ? row.key : undefined });
  intent.location = route.fullPath;
  await showPosition(intent, opening);
}
async function saveQuestion(row: ReviewRow) {
  const intent = positionIntent(row.key);
  if (await review.save(row.key)) await finishEdit(intent, row.key);
}
function pointNames(row: ReviewRow) {
  if (!row.selectedIds.length) return [];
  const names = new Map(row.selectedGroups.points.map((p) => [p.id, p.name]));
  row.detail?.content.knowledgeGroups?.points.forEach((p) => { if (!names.has(p.id)) names.set(p.id, p.name); });
  const proposed = new Map(suggestions(row).map((s) => [s.knowledgePointId, s]));
  return row.selectedIds.map((id, index) => ({ id, name: names.get(id) ?? proposed.get(id)?.path.at(-1) ?? `知识点${index + 1}`, path: proposed.get(id)?.path.join(" / ") ?? names.get(id) ?? "已选知识点" }));
}
function canConfirm(row: ReviewRow) {
  if (status(row) !== "draft" || !row.detail || !row.detail.allowedActions.includes("activate") || !row.detail.allowedActions.includes("edit") || row.loading || row.saving || row.uncertain || row.conflict || paused.value || saving.value) return false;
  return row.selectedIds.length > 0 && !(row.selectionMode === "suggestion" && row.stale && !row.contentDirty);
}
async function confirmQuestion(row: ReviewRow) {
  if (!canConfirm(row)) return;
  const intent = positionIntent(row.key);
  if (await review.confirm(row.key)) await finishEdit(intent, row.key);
}
function confirmHint(row: ReviewRow) {
  if (status(row) === "active" || status(row) === "archived") return "已完成校对，题目编号保持不变。";
  if (row.uncertain) return "保存结果待核对，请展开更改区处理。";
  if (row.conflict) return "题目已有新版本，请展开核对。";
  if (row.selectionMode === "suggestion" && row.stale && !row.contentDirty) return "建议已过期，请手工校对知识点。";
  if (!row.selectedIds.length) return "请选择知识点后确认。";
  return row.dirty ? "确认时保存当前题面和知识点。" : row.automaticIds ? "已默认匹配知识点，核对无误即可确认。" : "题面与知识点无误，点击即可确认。";
}
function emptyPointHint(status: ImportItemStatus, matchingAvailable: boolean) {
  if (importMatchingPaused(status, matchingAvailable)) return "可先手工选择知识点。";
  if (status === "queued" && waitingForProvider.value) return "可先手工选择知识点。";
  return importMatchingPending(status) ? "等待匹配，也可以手工选择。" : "尚未选择知识点。";
}
async function rematch(row: ReviewRow) {
  try {
    await ElMessageBox.confirm("重新匹配会调用AI生成新建议，保留当前题面和已选择的知识点。继续？", "重新匹配知识点", { confirmButtonText: "重新匹配", cancelButtonText: "取消", closeOnClickModal: false });
    await run("rematch", [row.key]);
  } catch { /* cancelled */ }
}
</script>
<template>
  <section ref="pageElement" class="import-job-page">
    <TeacherBackLink :to="importBack.to" data-testid="return-contextual">{{ importBack.label }}</TeacherBackLink>
    <PageHeading title="导入批次校对" :description="job ? `${job.book.subject} · ${job.book.gradeLevel}年级 · ${job.book.name} · 直接看题，逐题确认` : '读取导入与匹配进度'">
      <template #actions>
        <el-tag v-if="dirtyCount" type="warning">{{ dirtyCount }}题有未保存修改</el-tag>
        <el-tag v-if="job" effect="plain" :type="waitingForProvider || importMatchingPaused(job.status, job.matchingAvailable) ? 'warning' : undefined">{{ importJobStatusLabel(job) }}</el-tag>
        <el-button :aria-busy="loading" :disabled="loading || paused || saving || review.saving.value" @click="load()">刷新进度</el-button>
        <el-button v-if="job?.failedCount && !importJobPending(job) && !pendingRun" :disabled="busy || review.saving.value || !job.matchingAvailable" :loading="saving" @click="run('retry_failed')">重试失败匹配</el-button>
      </template>
    </PageHeading>
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" @close="notice = ''" />
    <el-alert v-if="error" :title="error" :type="pendingRun ? 'warning' : 'error'" :closable="false"><el-button v-if="pendingRun" link :disabled="busy" @click="run(pendingRun.action, pendingRun.importKeys, true)">使用原请求重试</el-button></el-alert>
    <template v-if="job">
      <div class="import-job-metrics" aria-label="导入校对汇总">
        <span>共 <strong>{{ job.questionCount }}</strong> 题</span><span>已匹配 <strong>{{ job.matchedCount }}</strong></span><span>待校对 <strong>{{ job.draftCount }}</strong></span><span>已确认 <strong>{{ job.activeCount }}</strong></span>
      </div>
      <el-alert v-if="!job.matchingAvailable" title="AI匹配服务暂不可用；草稿已经保存，可手工选择知识点并确认。服务恢复后可点击「刷新进度」查看。" type="warning" :closable="false" />
      <el-alert v-if="job.error" :title="job.error.message" type="warning" :closable="false" />
      <div class="review-toolbar">
        <el-radio-group :model-value="currentView" aria-label="审核范围" size="small" @update:model-value="selectView"><el-radio-button v-for="view in views" :key="view" :value="view">{{ labels[view] }} {{ counts[view] }}</el-radio-button></el-radio-group>
        <form class="review-search" @submit.prevent="applySearch"><el-input v-model="search" placeholder="搜索题号、题干或知识点" aria-label="审核题目搜索" clearable maxlength="200" /><el-button native-type="submit">搜索</el-button></form>
      </div>
      <div class="review-question-list" data-testid="import-review-summary">
        <article v-for="row in filteredRows" :key="row.key" :ref="(element) => setQuestionElement(row.key, element)" class="review-question-card" :class="{ confirmed: status(row) === 'active' || status(row) === 'archived' }" :data-import-key="row.key" :aria-label="`第${row.item.sourceNumber ?? row.key}题校对`">
          <header class="review-card-heading">
            <h2>第 {{ row.item.sourceNumber ?? '—' }} 题</h2>
            <div class="review-card-state"><el-tag :type="status(row) === 'active' ? 'success' : status(row) === 'draft' ? 'warning' : 'info'" size="small">{{ importQuestionState({ ...row.item, questionStatus: status(row) }) }}</el-tag><span>{{ row.item.status === 'queued' && waitingForProvider ? '恢复后继续匹配' : importMatchingStatusLabel(row.item.status, job.matchingAvailable) }}</span><el-tag v-if="warnings(row).length" type="warning" size="small">{{ warnings(row).length }}条疑点</el-tag><el-tag v-if="row.stale && status(row) === 'draft'" type="warning" size="small">建议过期</el-tag><el-tag v-if="row.dirty" type="info" size="small">未保存</el-tag></div>
          </header>
          <div class="review-card-body">
            <div class="review-content">
              <div class="review-question">
                <QuestionPreview v-if="row.form || row.detail" :question="(row.form ?? row.detail)!" :assets="row.assets" :score-text="row.scoreInput" show-reference hide-knowledge lazy-images />
                <p v-else role="status" class="review-loading">{{ row.loading ? '正在读取完整题目…' : '题目暂不可读取，请展开更改重试。' }}</p>
              </div>
              <details class="review-correction" :open="expanded === row.key">
                <summary @click.prevent="toggle(row)">{{ expanded === row.key ? '收起更改' : '需要更改' }}</summary>
                <template v-if="expanded === row.key">
                  <ImportReviewDetail :row="row" :disabled="paused || saving" :review="review" @save="saveQuestion(row)" />
                  <div class="expanded-extra-actions"><el-button v-if="row.error && row.dirty && !row.uncertain" link type="warning" :disabled="row.saving || paused" @click="review.discard(row.key)">放弃修改并重读</el-button><el-button v-if="row.item.questionStatus === 'draft' && !importJobPending(job) && !pendingRun" link :disabled="busy || review.saving.value || !job.matchingAvailable" @click="rematch(row)">重新匹配知识点</el-button></div>
                </template>
              </details>
            </div>
            <aside class="review-side" aria-label="本题知识点与确认">
              <div v-if="status(row) === 'draft' && row.form" class="review-knowledge-edit">
                <h3>修改知识点</h3>
                <KnowledgeSelector v-model="row.form.content.knowledgePointIds" :groups="row.form.content.knowledgeGroups"
                  :selected-labels="pointNames(row)" :subject="row.form.content.subject" :book-id="job.bookId"
                  :disabled="paused || saving || row.loading || row.saving || row.uncertain || row.conflict || !row.detail?.allowedActions.includes('edit')"
                  :load-catalog="loadKnowledgeCatalog" compact
                  @groups-change="(groups) => { if (row.form) { row.form.content.knowledgeGroups = groups; row.form.content.knowledgeTags = groupTags(groups); } }" />
              </div>
              <div class="review-decision">
                <template v-if="needsMatchingReview(row)">
                  <el-tag size="small" effect="light" type="warning">待核对</el-tag>
                  <p class="review-manual-hint">{{ matchingReviewHint(row) }}</p>
                  <div v-if="suggestions(row).length && !row.stale" class="review-candidate-list">
                    <div class="review-point-heading">AI 建议</div>
                    <div class="review-point-tags"><el-tag v-for="point in suggestions(row)" :key="point.knowledgePointId" :title="point.path.join(' / ')" size="small" effect="plain" type="info">{{ point.path.at(-1) }}</el-tag></div>
                    <el-button link type="primary" :disabled="!canAdopt(row)" @click="review.applySuggested(row.key)">采用建议</el-button>
                  </div>
                </template>
                <template v-else>
                  <div class="review-point-heading">{{ row.automaticIds ? '默认匹配的知识点' : row.dirty ? '当前知识点' : '已保存的知识点' }}</div>
                  <div class="review-point-tags"><el-tag v-for="point in pointNames(row)" :key="point.id" :title="point.path" size="small" effect="plain" type="success">{{ point.name }}</el-tag><p v-if="!row.selectedIds.length" class="muted">{{ emptyPointHint(row.item.status, job.matchingAvailable) }}</p></div>
                </template>
                <el-button v-if="status(row) === 'draft'" type="primary" class="confirm-question" :disabled="!canConfirm(row)" :loading="row.saving" @click="confirmQuestion(row)">确认此题</el-button>
                <el-button v-else class="confirm-question" type="success" plain disabled>{{ status(row) === 'active' || status(row) === 'archived' ? '已确认' : '题目已丢弃' }}</el-button>
                <p class="review-confirm-hint">{{ confirmHint(row) }}</p>
                <p v-if="row.error || row.item.error" class="row-feedback item-error" role="alert">{{ row.error || row.item.error?.message }}</p><p v-else-if="row.notice" class="row-feedback" role="status">{{ row.notice }}</p>
              </div>
            </aside>
          </div>

        </article>
        <p v-if="!filteredRows.length" class="empty-review">{{ loading ? '正在读取题目…' : '没有符合条件的题目。' }}</p>
      </div>
      <p class="review-footer">显示 {{ filteredRows.length }} / {{ job.questionCount }} 题。题面、答案与知识点无误时，点击“确认此题”。</p>
    </template>
    <p v-else-if="loading" role="status">正在读取批次…</p>
    <DraftDecision :model-value="review.guard.visible.value" @choose="review.guard.settle" />
  </section>
</template>
<style scoped>
.import-job-page { display:grid;gap:18px;min-width:0; }.import-job-page :deep(.page-heading) { margin-bottom:0; }.import-job-page :deep(.heading-actions) { flex-wrap:wrap;justify-content:flex-end; }
.import-job-metrics { display:flex;gap:16px 30px;flex-wrap:wrap;align-items:center;color:#738985;font-size:13px; }.import-job-metrics strong { color:#294b44;font-size:18px;margin:0 4px; }
.review-toolbar { display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;padding:14px 16px;background:white;border:1px solid #dfe9e4;border-radius:8px; }.review-search { display:flex;gap:8px;flex:0 1 340px;min-width:240px; }
.review-question-list { display:grid;gap:24px;min-width:0; }.review-question-card { background:#fff;border:1px solid #dfe8e3;border-radius:10px;min-width:0;overflow:clip; }.review-question-card.confirmed { border-color:#bfd8cb; }.review-card-heading { display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;padding:17px 24px;border-bottom:1px solid #e8eeeb;background:#fbfcfb; }.review-card-heading h2 { margin:0;font-size:17px;color:#2d4c44; }.review-card-state { display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:#7f928a; }
.review-card-body { display:grid;grid-template-columns:minmax(0,1fr) 250px;gap:28px;padding:24px;align-items:start; }.review-content,.review-question { min-width:0; }.review-question :deep(.real-question-preview) { display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 14px; }.review-question :deep(.real-question-preview > .preview-heading),.review-question :deep(.real-question-preview > .blocks-view),.review-question :deep(.real-question-preview > .reference-panel),.review-question :deep(.real-question-preview > .muted) { grid-column:1/-1; }.review-question :deep(.preview-option) { min-width:0;margin:4px 0 10px;align-items:start; }.review-question :deep(.reference-panel) { margin-top:12px;padding:14px 16px; }.review-question :deep(.reference-panel h3) { margin:0 0 6px;font-size:13px;color:#5a7468; }.review-question :deep(.reference-panel p) { margin:0 0 14px; }.review-question :deep(.reference-panel p:last-child) { margin-bottom:0; }.review-question :deep(.preview-heading) { margin-bottom:16px;font-size:13px; }.review-question :deep(.question-image img) { max-height:280px; }.review-question :deep(.block-text) { font-size:16px;line-height:1.8; }
.review-side { position:sticky;top:calc(var(--live-header-height,72px) + 16px);display:grid;gap:12px;min-width:0; }
.review-knowledge-edit { min-width:0;padding:12px 14px;background:#fff;border:1px solid #dfe9e4;border-radius:8px; }
.review-knowledge-edit h3 { margin:0 0 8px;color:#294b44;font-size:13px; }
.review-manual-hint { margin:8px 0 0; font-size:12px; color:#6b8276; line-height:1.7; }
.review-candidate-list { margin-top:12px; }
.review-candidate-list .review-point-heading { margin-bottom:6px; }
.review-candidate-list .el-button { margin-top:8px; }
.review-decision { min-width:0;padding:18px;border:1px solid #e2ebe5;background:#f7faf8;border-radius:8px; }.review-point-heading { font-size:12px;color:#6b8276;margin-bottom:12px; }.review-point-tags { display:flex;flex-wrap:wrap;align-items:flex-start;gap:7px;max-height:min(45vh,360px);overflow-y:auto;scrollbar-gutter:stable; }.review-point-tags .el-tag { max-width:100%;height:auto;min-height:24px;white-space:normal;line-height:1.7;padding:3px 7px; }.review-point-tags :deep(.el-tag__content) { white-space:normal;overflow-wrap:anywhere; }.confirm-question { width:100%;margin:18px 0 0;height:36px; }.review-confirm-hint { font-size:12px;color:#7c9083;line-height:1.8;margin:10px 0 0; }.row-feedback { font-size:12px;line-height:1.8;color:#548574;overflow-wrap:anywhere;margin:12px 0 0; }.item-error { color:#b44438; }.muted { color:#7b9084;font-size:13px;margin:0;line-height:1.8; }.review-loading { color:#7b9084;padding:24px 0; }
.review-correction { border-top:1px solid #edf1ee;margin-top:18px; }.review-correction > summary { padding:12px 0;color:#5a8071;font-size:13px;display:flex;justify-content:flex-end;align-items:center;gap:6px;cursor:pointer;user-select:none;list-style:none; }.review-correction > summary::before { content:'▸';color:#7c988a; }.review-correction[open] > summary::before { content:'▾'; }.review-correction > summary::-webkit-details-marker { display:none; }.review-correction[open] > summary { background:#f7faf8; }.expanded-extra-actions { background:#f7faf9;padding:0 18px 18px;display:flex;gap:18px;flex-wrap:wrap; }.expanded-extra-actions .el-button { margin:0; }.empty-review { padding:40px 20px;text-align:center;color:#81958e; }.review-footer { color:#81958e;font-size:12px;line-height:1.8;margin:0; }
@media(max-width:1200px){.review-search { flex:1 1 280px; }.review-card-body { grid-template-columns:minmax(0,1fr) 220px;gap:20px;padding:20px; }.review-decision { padding:14px; }}
@media(max-width:900px){.review-card-body { grid-template-columns:minmax(0,1fr); }.review-side { position:static; }.review-question :deep(.real-question-preview) { grid-template-columns:minmax(0,1fr); }.review-question :deep(.preview-option) { grid-column:1/-1; }}
</style>
