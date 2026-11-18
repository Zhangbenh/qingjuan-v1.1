<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useLiveSession } from "../session";
import { LiveApiError, liveErrorMessage, StaleSessionError } from "../http";
import type { QuestionRecognition } from "../questions/types";
import { clearPendingRun, readPendingRun, savePendingRun } from "./pending-run";
import { useRecognitionApi } from "./api";
import { answerSourceLabels } from "./types";
import RecognitionImage from "./RecognitionImage.vue";
import RecognitionQualityPanel from "./RecognitionQualityPanel.vue";
import { issueRegions, openQualityIssues, qualityLabels } from "./quality";
import type { QualityIssue, QualityReviewInput, QualityRegion } from "./types";
const props = defineProps<{ context: QuestionRecognition; updatedAt: string; dirty: boolean; disabled: boolean; qualityReview: QualityReviewInput; readonly?: boolean }>();
const emit = defineEmits<{ apply: [ids?: string[]]; refresh: []; crop: []; locate: [issue: QualityIssue, scroll: boolean]; qualitySave: []; 'update:qualityReview': [value: QualityReviewInput] }>();
const api = useRecognitionApi(), session = useLiveSession(), selected = ref<string[]>([]), error = ref(""), busy = ref(false), notice = ref("");
const stale = computed(() => !!props.context.basedOnUpdatedAt && props.context.basedOnUpdatedAt !== props.updatedAt);
const selectedIssue = ref<QualityIssue | null>(null), selectedRegion = ref(""), sourceFrame = ref<HTMLElement | null>(null);
const activeReviewMode = ref<"knowledge" | "quality">("knowledge");
const activeRegionIds = computed(() => selectedIssue.value ? issueRegions(selectedIssue.value, props.context.quality?.regions ?? []).map((r) => r.id) : selectedRegion.value ? [selectedRegion.value] : []);
function locate(issue: QualityIssue) { selectedIssue.value = issue; emit("locate", issue, true); }
async function source(issue: QualityIssue) { selectedIssue.value = issue; emit("locate", issue, false); await nextTick(); sourceFrame.value?.scrollIntoView({ behavior: "smooth", block: "center" }); sourceFrame.value?.focus({ preventScroll: true }); }
function region(region: QualityRegion) { const issue = props.context.quality?.issues.find((i) => issueRegions(i, props.context.quality?.regions ?? []).some((r) => r.id === region.id)); if (issue) locate(issue); else { selectedIssue.value = null; selectedRegion.value = region.id; if (region.field && region.kind !== "candidate") emit("locate", { id: region.id, code: "SOURCE_REGION", field: region.field, location: region.location, message: region.label, severity: "warning", requiresEdit: false, state: "open" }, true); } }
let alive = true, timer: ReturnType<typeof setTimeout> | undefined, owner = session.principalKey;
watch(() => props.context.suggestions, () => { selected.value = (props.context.suggestions ?? []).map((s) => s.pointId); }, { immediate: true });
async function waitForJob() {
  if (!alive || session.principalKey !== owner) return;
  try { const job = await api.get(props.context.jobId); if (!alive || session.principalKey !== owner) return; if (["queued", "running"].includes(job.status)) { timer = setTimeout(() => void waitForJob(), 3000); return; } busy.value = false; const item = job.items.find((value) => value.itemKey === props.context.itemKey); if (job.status === "failed" || item?.status === "failed") { error.value = item?.error?.message || "本次复核未完成，请在来源任务查看失败原因；已保存题目仍保留。"; notice.value = ""; } else notice.value = activeReviewMode.value === "quality" ? "原图复核已返回，请查看质量问题；新建议需主动采用，当前输入未被覆盖。" : "新建议已返回，请核对后主动采用。"; emit("refresh"); }
  catch (failure) { busy.value = false; if (!(failure instanceof StaleSessionError)) error.value = `任务状态尚未确认，请在来源任务中核对。${liveErrorMessage(failure)}`; }
}
async function requestReview(mode: "knowledge" | "quality") {
  if (props.disabled || props.dirty || busy.value) return;
  busy.value = true; error.value = ""; notice.value = ""; owner = session.principalKey; activeReviewMode.value = mode;
  try { const job = await api.get(props.context.jobId); const command = readPendingRun(owner, job.id) ?? { requestId: crypto.randomUUID(), mode, expectedUpdatedAt: job.updatedAt, itemKeys: [props.context.itemKey] }; if (command.mode !== mode || command.itemKeys?.[0] !== props.context.itemKey) throw new Error("另一个识别请求待核对，请先进入来源任务处理。"); savePendingRun(owner, job.id, command); await api.run(job.id, command.requestId, command.mode, command.expectedUpdatedAt, command.itemKeys); clearPendingRun(owner, job.id); notice.value = mode === "quality" ? "正在对照原图复核已保存内容，纠正建议不会覆盖人工输入。" : "正在按已保存的当前题目重新推荐，输入不会被覆盖。"; void waitForJob(); }
  catch (failure) { busy.value = false; if (!(failure instanceof StaleSessionError)) { if (failure instanceof LiveApiError && failure.status >= 400 && failure.status < 500) clearPendingRun(owner, props.context.jobId); error.value = liveErrorMessage(failure); } }
}
onUnmounted(() => { alive = false; if (timer) clearTimeout(timer); });
</script>
<template>
  <el-card shadow="never" class="recognition-context">
    <div class="context-heading"><h2>原图与AI建议</h2><router-link :to="`/live/teacher/questions/recognitions/${context.jobId}`">来源任务</router-link></div>
    <p class="muted">{{ context.fileName }} · 点击原图可放大；AI建议须人工核对。</p>
    <div ref="sourceFrame" tabindex="-1"><RecognitionImage :job-id="context.jobId" :file-id="context.fileId" :alt="context.fileName" :regions="context.quality?.regions" :active-region-ids="activeRegionIds" :has-selection="!!selectedIssue" @region="region" /></div><el-button :disabled="disabled" class="crop-button" @click="emit('crop')">从原图重新裁图／放入选项</el-button>
    <p>答案来源：{{ context.answerSource ? answerSourceLabels[context.answerSource] : '待确定' }}</p>
    <el-alert v-for="(warning, i) in context.warnings" :key="i" :title="warning" type="warning" :closable="false" />
    <el-alert v-if="context.error" :title="context.error.message" type="warning" :closable="false" />
    <el-alert v-if="stale" title="建议基于旧题目版本，请保存当前输入后重新推荐。" type="warning" :closable="false" />
    <details v-if="context.visualObservations?.length" class="visual-observations"><summary>图片观察（仅供教师校对）</summary><p v-for="observation in context.visualObservations" :key="observation.id">{{ observation.location === 'stem' ? '题干图' : observation.location.replace('option:', '选项 ') }}：{{ observation.text }}</p></details>
    <p v-if="context.knowledgeDiagnostics?.rejected?.length" class="muted">{{ context.knowledgeDiagnostics.rejected.length }}条建议未通过编号或依据检查，可在来源任务中核对。</p>
    <RecognitionQualityPanel v-if="!readonly" :quality="context.quality" :model-value="qualityReview" :disabled="disabled" :dirty="dirty" :busy="busy" @update:model-value="emit('update:qualityReview', $event)" @locate="locate" @source="source" @recheck="requestReview('quality')" @save="emit('qualitySave')" />
    <details v-if="context.suggestedQuality && context.latestResult" class="proposal-quality"><summary>最新建议的检查情况（尚未采用）</summary><p>{{ qualityLabels[context.suggestedQuality.status] }}</p><p class="muted">这些记录只对应新建议。当前草稿的质量状态以“内容质量检查”为准，载入后仍需保存并核对。</p><ul v-if="openQualityIssues(context.suggestedQuality).length"><li v-for="issue in openQualityIssues(context.suggestedQuality)" :key="issue.id">{{ issue.message }}</li></ul></details>
    <h3>知识点建议</h3>
    <el-checkbox-group v-model="selected" :disabled="disabled || dirty || stale">
      <div v-for="suggestion in context.suggestions" :key="suggestion.pointId" class="suggestion"><el-checkbox :value="suggestion.pointId">{{ suggestion.name }}</el-checkbox><p>{{ suggestion.reason }}</p><blockquote v-if="suggestion.evidence">{{ suggestion.evidenceSource === 'visual_observation' ? '图片观察依据' : '原文依据' }}：{{ suggestion.evidence }}</blockquote></div>
    </el-checkbox-group>
    <p v-if="!context.suggestions.length" class="muted">暂无可用推荐，可在题目表单中手工选择。</p>
    <div class="context-actions"><el-button :disabled="disabled || dirty || stale || !selected.length" @click="emit('apply', selected)">采用所选知识点</el-button><el-button :loading="busy" :disabled="disabled || dirty || busy" @click="requestReview('knowledge')">重新推荐知识点</el-button><el-button v-if="context.latestResult" :disabled="disabled || dirty || stale" @click="emit('apply')">载入最新识别建议</el-button></div>
    <p v-if="dirty" class="muted">请先保存或放弃当前输入，再使用AI建议。</p>
    <el-alert v-if="notice" :title="notice" type="info" :closable="false" /><el-alert v-if="error" :title="error" type="warning" :closable="false" />
  </el-card>
</template>
<style scoped>.recognition-context { margin-bottom: 20px; }.crop-button { margin-top: 12px; }.visual-observations { margin: 12px 0; font-size: 13px; line-height: 1.8; }.context-heading,.context-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }.context-heading { justify-content: space-between; }.context-heading a { color: #0f766e; }.context-heading h2 { margin: 0; }.suggestion { padding: 10px 0; border-bottom: 1px solid #e2e9eb; }.suggestion p,blockquote { margin: 6px 0; line-height: 1.7; overflow-wrap: anywhere; }blockquote { padding-left: 12px; border-left: 3px solid #c5dcd6; color: #61777c; }.context-actions { margin: 14px 0; }.el-alert { margin-top: 10px; }</style>
