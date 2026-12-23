<script setup lang="ts">
import { computed, provide, watch } from "vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import PaperPreview from "../papers/PaperPreview.vue";
import { useTaskDetail, taskContext } from "./detail-flow";
import { availabilityLabels, formatBeijing } from "./timing";
import { gradingEntry } from "./grading-entry";
import { useLiveSession } from "../session";
import { learningListTarget } from "../learning/memory";
import { analysisReturnPath } from "../grading/analysis-return";
import { studentAnalysisReturnPath } from "../grading/student-analysis-return";
import { keepReturnTo, resolveReturnTo } from "../navigation/return-to";
const f = useTaskDetail();
const session = useLiveSession();
provide(taskContext, { task: f.task, load: f.load, availability: f.availability });
const isGrading = computed(() => f.route.meta.liveGrading === true);
const isAnalysis = computed(() => f.route.meta.liveAnalysis === true);
watch(isAnalysis, (active) => { if (active) f.preview.value = false; }, { immediate: true });
const entry = computed(() => {
  if (!f.task.value) return null;
  const item = gradingEntry(f.task.value);
  return { ...item, target: { ...item.target, query: keepReturnTo({ ...(item.target.query as Record<string, string>) }, f.route.query) } };
});
const taskId = computed(() => String(f.route.params.taskId ?? ""));
const hasAnalysisReturn = computed(() => !!analysisReturnPath(taskId.value, f.route.query));
const hasStudentAnalysisReturn = computed(() => !hasAnalysisReturn.value && !!studentAnalysisReturnPath(taskId.value, f.route.query));
const contextualReturn = computed(() => {
  if (isAnalysis.value) {
    const fallback = learningListTarget(session.principalKey);
    const fallbackPath = `${fallback.path}${Object.keys(fallback.query).length ? `?${new URLSearchParams(fallback.query)}` : ""}`;
    return resolveReturnTo(f.route.query, { to: fallbackPath, label: "← 返回任务选择" }, f.route.path);
  }
  return resolveReturnTo(f.route.query, { to: "/live/teacher/tasks", label: isGrading.value ? "← 全部任务" : "← 全部试卷任务" }, f.route.path);
});
const showTaskBack = computed(() => {
  if (isGrading.value && (hasAnalysisReturn.value || hasStudentAnalysisReturn.value)) return false;
  return true;
});
function tabQuery() {
  return keepReturnTo(f.route.query.classId ? { classId: String(f.route.query.classId) } : {}, f.route.query);
}
function manageTask(action: string) {
  if (action === "refresh") void f.load();
  if (action === "preview") f.preview.value = true;
  if (action === "close") void f.closeTask();
}
</script>
<template>
  <section class="live-task-detail" :class="{ 'task-is-grading': isGrading }">
    <router-link v-if="isAnalysis && !f.task.value" :to="contextualReturn.to" class="task-back" data-testid="return-contextual">{{ contextualReturn.label }}</router-link>
    <div v-else-if="isGrading" class="grading-task-heading">
      <div class="grading-task-title"><router-link v-if="showTaskBack" :to="contextualReturn.to" class="task-back" data-testid="return-contextual">{{ contextualReturn.label }}</router-link><h1 :title="f.task.value?.title">{{ f.task.value?.title || '教师阅卷' }}</h1></div>
      <div class="grading-task-management">
        <el-tag v-if="f.task.value" :type="f.availability.value === 'active' ? 'success' : 'info'">{{ availabilityLabels[f.availability.value!] }}</el-tag>
        <el-dropdown trigger="click" placement="bottom-end" @command="manageTask">
          <el-button :disabled="f.closing.value">更多操作</el-button>
          <template #dropdown><el-dropdown-menu>
            <el-dropdown-item command="refresh" :disabled="f.loading.value || f.closing.value">刷新任务</el-dropdown-item>
            <el-dropdown-item command="preview" :disabled="!f.task.value || f.loading.value || f.closing.value">查看任务试卷</el-dropdown-item>
            <el-dropdown-item v-if="f.task.value?.status === 'open'" command="close" divided :disabled="f.loading.value || f.closing.value || f.closeUncertain.value" class="task-close-action">结束整个任务</el-dropdown-item>
          </el-dropdown-menu></template>
        </el-dropdown>
      </div>
    </div>
    <template v-else-if="!isAnalysis">
      <router-link :to="contextualReturn.to" class="task-back" data-testid="return-contextual">{{ contextualReturn.label }}</router-link>
      <PageHeading :title="f.task.value?.title || '试卷任务'" description="围绕固定试卷与接收名单跟进本次发布。" class="task-detail-heading">
        <template #actions>
          <el-tag v-if="f.task.value" :type="f.availability.value === 'active' ? 'success' : 'info'">{{ availabilityLabels[f.availability.value!] }}</el-tag>
          <router-link v-if="entry?.available" :to="entry.target" class="el-button el-button--primary task-grade-entry">{{ entry.label }}</router-link>
          <el-button v-else-if="entry" disabled>暂无可阅答卷</el-button>
          <el-button :disabled="f.closing.value" :loading="f.loading.value" @click="f.load">刷新任务</el-button>
          <el-button v-if="f.task.value" :disabled="f.loading.value || f.closing.value" @click="f.preview.value = true">查看任务试卷</el-button>
          <el-button v-if="f.task.value?.status === 'open'" type="warning" plain :loading="f.closing.value" :disabled="f.loading.value || f.closeUncertain.value" @click="f.closeTask">结束整个任务</el-button>
        </template>
      </PageHeading>
    </template>
    <el-alert v-if="f.notice.value" :title="f.notice.value" type="success" :closable="false" class="task-alert" />
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="task-alert"><el-button link type="primary" :disabled="f.closing.value" @click="f.load">重新读取任务</el-button></el-alert>
    <el-skeleton v-if="f.loading.value && !f.task.value" :rows="6" animated />
    <template v-if="f.task.value">
      <p v-if="!isGrading && !isAnalysis" class="muted task-context">{{ f.task.value.paperTitle }} · {{ f.task.value.subject }} · {{ f.task.value.progress.questionCount }}题 · {{ f.task.value.paper.fullScore }}分 · {{ formatBeijing(f.task.value.publishedAt) }}发布</p>
      <nav v-if="!isAnalysis" class="live-task-tabs" aria-label="本次任务页面">
        <router-link :to="{ path: `/live/teacher/tasks/${f.task.value.taskId}/overview`, query: tabQuery() }">任务概览</router-link>
        <router-link :to="{ path: `/live/teacher/tasks/${f.task.value.taskId}/collection`, query: tabQuery() }">收卷名单</router-link>
        <router-link :to="{ path: `/live/teacher/tasks/${f.task.value.taskId}/grading`, query: tabQuery() }">教师阅卷</router-link>
        <router-link :to="{ path: `/live/teacher/tasks/${f.task.value.taskId}/analysis`, query: tabQuery() }">分析</router-link>
      </nav>
      <router-view v-slot="{ Component }"><component :is="Component" :key="String(f.route.params.taskId)" /></router-view>
    </template>
    <el-dialog v-if="!isAnalysis" v-model="f.preview.value" title="任务试卷预览" width="min(900px, calc(100% - 64px))"><div v-loading="f.previewLoading.value"><el-alert v-if="f.previewError.value" :title="f.previewError.value" type="error" :closable="false"><el-button link type="primary" @click="f.loadPreview">重试读取任务试卷</el-button></el-alert><PaperPreview v-if="f.previewDraft.value" :draft="f.previewDraft.value" :page="f.previewPage.value" @page="(page) => f.previewPage.value = page" /></div></el-dialog>
  </section>
</template>
<style scoped>
.live-task-detail { min-width: 0; }
.task-back { color: #0f766e; display: inline-block; margin-bottom: 12px; }
.task-alert { margin: 20px 0; }
.task-context { font-size: 13px; line-height: 1.8; }
.task-detail-heading :deep(.heading-actions) { justify-content: flex-end; padding-top: 4px; max-width: 660px; }
.task-detail-heading :deep(h1) { overflow-wrap: anywhere; }
.task-grade-entry { margin: 0; }
.live-task-tabs { display: flex; gap: 28px; border-bottom: 1px solid #dfe7e5; margin: 24px 0; }
.live-task-tabs a { padding: 0 0 16px; color: #71878f; }
.live-task-tabs .router-link-active { color: #0f766e; border-bottom: 2px solid #0f766e; }
.grading-task-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; min-height: 40px; }
.grading-task-title { display: flex; align-items: center; gap: 18px; min-width: 0; }
.grading-task-title .task-back { margin: 0; font-size: 12px; white-space: nowrap; }
.grading-task-title h1 { font-size: 18px; line-height: 1.5; margin: 0; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.grading-task-management { display: flex; align-items: center; gap: 12px; flex-shrink: 0; }
.task-close-action { color: #b45309; }
.task-is-grading { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.task-is-grading > :not(.real-grading-page) { flex-shrink: 0; }
.task-is-grading .live-task-tabs { margin: 8px 0 12px; }
.task-is-grading .live-task-tabs a { padding-bottom: 8px; font-size: 12px; }
.task-is-grading .task-alert { margin: 8px 0; }
@media(max-width:1280px) { .task-detail-heading { flex-wrap: wrap; }.task-detail-heading :deep(.heading-actions) { max-width: 100%; justify-content: flex-start; } }
@media (max-width: 1023px) {
  .live-task-tabs { gap: 16px; overflow-x: auto; }
  .live-task-tabs a { flex: 0 0 auto; min-height: 44px; display: inline-flex; align-items: center; }
  .grading-task-heading { flex-wrap: wrap; align-items: flex-start; }
  .grading-task-title { flex-wrap: wrap; gap: 8px; }
  .grading-task-title h1 { white-space: normal; }
  .grading-task-management .el-button { min-height: 44px; }
}
@media (max-width: 767px) {
  .task-is-grading .grading-task-heading { flex-wrap: nowrap; align-items: center; gap: 8px; }
  .task-is-grading .grading-task-title { flex-wrap: nowrap; gap: 8px; }
  .task-is-grading .grading-task-title h1 { white-space: nowrap; font-size: 16px; }
  .task-is-grading .grading-task-management { gap: 6px; }
  .task-is-grading .live-task-tabs { margin: 4px 0 6px; gap: 12px; }
  .task-is-grading { display: block; flex: none; min-height: auto; overflow: visible; }
}
</style>
