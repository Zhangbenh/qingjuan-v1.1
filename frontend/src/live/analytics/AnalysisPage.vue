<script setup lang="ts">
import { computed, nextTick, onScopeDispose, provide, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { validId } from "../papers/model";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import { useTaskContext } from "../tasks/detail-flow";
import TaskOverviewPage from "../tasks/TaskOverviewPage.vue";
import { useLiveSession } from "../session";
import { learningListTarget } from "../learning/memory";
import { resolveReturnTo, withReturnTo } from "../navigation/return-to";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import StudentAnswerDetail from "../learning/students/StudentAnswerDetail.vue";
import QuestionPerformanceChart from "./QuestionPerformanceChart.vue";
import QuestionPerformanceDialog from "./QuestionPerformanceDialog.vue";
import StudentQuestionMatrix from "./StudentQuestionMatrix.vue";
import StudentScoresView from "./StudentScoresView.vue";
import { useAnalytics } from "./flow";
import { analysisQuery } from "./location";
import { pendingAnalysisReturn, rememberAnalysisReturn, settleAnalysisReturn, type AnalysisReturnMemory } from "./return-memory";
import { nextRestoreAction } from "./return-restore";
import { analysisStudentLinkKey, studentAnalysisTarget, type AnalysisReturnOrigin } from "./student-link";
const f = useAnalytics();
const route = useRoute();
const session = useLiveSession();
const { task, availability } = useTaskContext();
const highlightId = ref("");
const questionScroll = ref<number>();
const returnMemory = ref<AnalysisReturnMemory | null>(null);
let restoreStopped = false;
let restoring = false;
let scoreGaveUp = false;
let detailGaveUp = false;
let highlightTimer: ReturnType<typeof setTimeout> | undefined;

function captureScrolls() {
  const read = (selector: string, axis: "scrollTop" | "scrollLeft") => document.querySelector<HTMLElement>(selector)?.[axis] ?? 0;
  return {
    window: window.scrollY || document.documentElement.scrollTop || 0,
    scores: read("[data-testid='student-scores-scroll']", "scrollTop"),
    matrix: read("[data-testid='matrix-scroll']", "scrollTop"),
    questions: read("[data-testid='question-performance-scroll']", "scrollLeft"),
  };
}
function rememberStudent(taskStudentId: string, origin: AnalysisReturnOrigin) {
  const current = task.value;
  if (!current || !validId(taskStudentId)) return;
  rememberAnalysisReturn({
    taskId: current.taskId,
    location: analysisQuery(f.location.value),
    focusTaskStudentId: taskStudentId,
    origin,
    scrolls: captureScrolls(),
    scorePages: Math.max(1, f.loadedScorePages.value),
    detailPages: Math.max(1, f.loadedDetailPages.value),
    pending: true,
  });
}
provide(analysisStudentLinkKey, {
  to(studentId) {
    const current = task.value;
    if (!current) return "/live/teacher/learning/students";
    return withReturnTo(studentAnalysisTarget({
      studentId,
      subject: current.subject,
      publishedAt: current.publishedAt,
      serverTime: session.state?.serverTime ?? new Date().toISOString(),
      taskId: current.taskId,
      taskTitle: current.title,
      location: f.location.value,
    }), route);
  },
  remember: rememberStudent,
});
function applyReturn(memory: AnalysisReturnMemory) {
  const write = () => {
    document.querySelector<HTMLElement>("[data-testid='student-scores-scroll']")?.scrollTo({ top: memory.scrolls.scores });
    document.querySelector<HTMLElement>("[data-testid='matrix-scroll']")?.scrollTo({ top: memory.scrolls.matrix });
    const questions = document.querySelector<HTMLElement>("[data-testid='question-performance-scroll']");
    if (questions) questions.scrollLeft = memory.scrolls.questions;
    window.scrollTo(0, memory.scrolls.window);
  };
  write();
  requestAnimationFrame(write);
  if (memory.origin === "dialog" || memory.origin === "inspector") {
    document.querySelector<HTMLElement>(`[data-return-student="${CSS.escape(memory.focusTaskStudentId)}"]`)?.scrollIntoView({ block: "center" });
  }
  highlightId.value = memory.focusTaskStudentId;
  settleAnalysisReturn(memory);
  clearTimeout(highlightTimer);
  highlightTimer = setTimeout(() => { if (highlightId.value === memory.focusTaskStudentId) highlightId.value = ""; }, 3200);
}
async function stepRestore() {
  const memory = returnMemory.value;
  const current = task.value;
  if (!memory || restoreStopped || restoring || current?.taskId !== memory.taskId) return;
  const action = nextRestoreAction({
    scoresReady: !!f.results.value,
    scoresLoading: f.scoresLoading.value,
    scoresHasMore: f.scoresHasMore.value,
    scoreBlocked: !!f.scoreError.value || scoreGaveUp,
    scorePagesLoaded: f.loadedScorePages.value,
    scoreHasFocus: !!f.results.value?.items.some(row => row.taskStudentId === memory.focusTaskStudentId),
    detailsReady: !!f.details.value || !!f.detailError.value,
    detailsLoading: f.detailLoading.value,
    detailsHasMore: f.detailsHasMore.value,
    detailBlocked: !!f.detailError.value || detailGaveUp,
    detailPagesLoaded: f.loadedDetailPages.value,
    detailHasFocus: !!f.details.value?.items.some(row => row.taskStudentId === memory.focusTaskStudentId),
    targetScorePages: memory.scorePages,
    targetDetailPages: memory.detailPages,
  });
  if (action === "wait") return;
  if (action === "load-scores" || action === "load-details") {
    restoring = true;
    const before = action === "load-scores" ? f.loadedScorePages.value : f.loadedDetailPages.value;
    try {
      if (action === "load-scores") await f.loadMoreScores();
      else await f.loadMoreDetails();
    } finally { restoring = false; }
    const after = action === "load-scores" ? f.loadedScorePages.value : f.loadedDetailPages.value;
    if (after === before) {
      if (action === "load-scores") scoreGaveUp = true;
      else detailGaveUp = true;
    }
    void stepRestore();
    return;
  }
  restoreStopped = true;
  returnMemory.value = null;
  await nextTick();
  applyReturn(memory);
}
watch(() => [task.value?.taskId, JSON.stringify(route.query)] as const, () => {
  const id = task.value?.taskId;
  highlightId.value = "";
  clearTimeout(highlightTimer);
  if (!id) return;
  const pending = pendingAnalysisReturn(id, route.query);
  questionScroll.value = pending?.scrolls.questions;
  if (!pending) return;
  returnMemory.value = pending;
  restoreStopped = false;
  scoreGaveUp = false;
  detailGaveUp = false;
  void stepRestore();
}, { immediate: true });
watch(() => [f.results.value, f.scoresLoading.value, f.scoresHasMore.value, f.scoreError.value, f.loadedScorePages.value, f.details.value, f.detailLoading.value, f.detailsHasMore.value, f.detailError.value, f.loadedDetailPages.value], () => { void stepRestore(); });
onScopeDispose(() => clearTimeout(highlightTimer));
const detailsOpen = ref(false);
const questionDialogOpen = ref(false);
const selectedQuestionId = ref<string>();
const questions = f.sortedQuestions;
const questionIndex = computed(() => questions.value.findIndex(question => question.paperItemId === selectedQuestionId.value));
const selectedQuestion = computed(() => questions.value[questionIndex.value]);
const questionContent = computed(() => f.paper.value?.items.find(item => item.paperItemId === selectedQuestionId.value)?.content);
const showingInspector = computed(() => !!f.location.value.answerId);
const analysisBack = computed(() => {
  const fallback = learningListTarget(session.principalKey);
  const fallbackPath = `${fallback.path}${Object.keys(fallback.query).length ? `?${new URLSearchParams(fallback.query)}` : ""}`;
  return resolveReturnTo(route.query, { to: fallbackPath, label: "← 返回任务选择" }, route.path);
});

function openQuestion(id: string) {
  selectedQuestionId.value = id;
  questionDialogOpen.value = true;
  void f.loadPaper();
}

function stepQuestion(direction: -1 | 1) {
  const next = questions.value[questionIndex.value + direction];
  if (next) openQuestion(next.paperItemId);
}

watch([() => session.workspaceEpoch, () => task.value?.taskId, () => f.location.value.classId], () => {
  questionDialogOpen.value = false;
  selectedQuestionId.value = undefined;
});
</script>
<template>
  <section class="live-analysis-page" data-testid="live-analysis-page">
    <header v-if="task" class="analysis-header" data-testid="live-analysis-heading">
      <div class="analysis-header-row">
        <div class="analysis-title">
          <TeacherBackLink :to="analysisBack.to" compact data-testid="return-contextual">{{ analysisBack.label }}</TeacherBackLink>
          <h1 :title="task.title">{{ task.title }}</h1>
        </div>
        <div class="analysis-header-actions">
          <el-select :model-value="f.location.value.classId ?? ''" aria-label="分析班级" placeholder="全部固定班级" size="small" @change="f.changeClass">
            <el-option label="全部固定班级" value="" />
            <el-option v-for="group in task.classes" :key="group.classId" :label="group.name" :value="group.classId" />
          </el-select>
          <el-button size="small" @click="detailsOpen = true">任务详情</el-button>
          <el-dropdown trigger="click" placement="bottom-end" @command="f.load">
            <el-button size="small">更多</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="refresh" :disabled="f.loading.value">刷新分析</el-dropdown-item>
              </el-dropdown-menu>
              <div class="analysis-menu-note">
                <div v-if="f.overview.value">分布与逐题表现计算于 {{ formatBeijing(f.overview.value.asOf) }}</div>
                <div v-if="f.results.value">学生得分计算于 {{ formatBeijing(f.results.value.asOf) }}</div>
                <div>范围使用发布时固定名单。仅正式评分参与统计。</div>
              </div>
            </template>
          </el-dropdown>
        </div>
      </div>
      <div class="analysis-header-row analysis-summary-row">
        <span v-if="f.overview.value" class="analysis-progress" data-testid="live-analysis-stats">
          已交 <strong>{{ f.overview.value.stats.submitted }}/{{ f.overview.value.stats.expected }}</strong> ·
          已阅 <strong>{{ f.overview.value.stats.graded }}/{{ f.overview.value.stats.submitted }}</strong>
        </span>
        <router-link :to="f.gradingTarget()" class="analysis-link">进入阅卷</router-link>
      </div>
    </header>
    <div v-if="f.failures.value.length" class="analysis-alert">
      <el-alert v-for="failure in f.failures.value" :key="failure.section" :title="`${failure.section}：${failure.message}`" type="error" :closable="false">
        <span v-if="failure.asOf">当前保留上次结果（计算于 {{ formatBeijing(failure.asOf) }}）。</span>
      </el-alert>
      <el-button link type="primary" :disabled="f.loading.value" @click="f.load">重试读取分析</el-button>
    </div>
    <el-skeleton v-if="f.loading.value && !f.overview.value && !f.results.value" :rows="7" animated />
    <el-card v-if="task && (f.overview.value || f.results.value)" shadow="never" class="analysis-card">
      <StudentScoresView :results="f.results.value ?? undefined" :full-score="task.paper.fullScore"
        :distribution="f.overview.value?.distribution" :summary="f.overview.value?.stats"
        :sort="f.location.value.scoreSort" :highlight-id="highlightId" :has-more="f.scoresHasMore.value" :loading-more="f.scoresLoading.value"
        :load-error="f.scoreError.value"
        @sort-change="sort => f.navigate({ scoreSort: sort === 'number' ? undefined : sort, page: 1, answerId: undefined })"
        @load-more="f.loadMoreScores" />
    </el-card>
    <template v-if="f.overview.value">
      <el-card shadow="never" class="analysis-card">
        <h2 class="performance-heading">逐题表现</h2>
        <QuestionPerformanceChart :questions="questions" :submitted="f.overview.value.stats.submitted"
          :sort="f.location.value.questionSort" :restore-scroll-left="questionScroll" :initial-index="f.location.value.questionSort ? 0 : (f.location.value.questionPage - 1) * 20"
          @sort-change="sort => f.navigate({ questionSort: sort === 'paper' ? undefined : sort, questionPage: 1 })" @select="openQuestion" />
      </el-card>
      <QuestionPerformanceDialog
        v-model="questionDialogOpen"
        :task="task ?? undefined"
        :class-id="f.location.value.classId"
        :question="selectedQuestion"
        :content="questionContent"
        :submitted="f.overview.value.stats.submitted"
        :loading="f.paperLoading.value"
        :error="f.paperError.value"
        :has-previous="questionIndex > 0"
        :has-next="questionIndex < questions.length - 1"
        :grading-target="selectedQuestion ? f.gradingTarget(selectedQuestion) : undefined"
        @step="stepQuestion"
        @retry="f.loadPaper"
      />
    </template>
    <el-card v-if="task && (f.details.value || f.detailError.value)" shadow="never" class="analysis-card">
      <StudentQuestionMatrix v-if="f.details.value" :results="f.details.value" :full-score="task.paper.fullScore" :highlight-id="highlightId"
        :selected-student-id="f.location.value.matrixDisplay === 'table' ? f.selection.value?.row.taskStudentId : undefined"
        :selected-question-id="f.location.value.matrixDisplay === 'table' ? f.selection.value?.cell.paperItemId : undefined"
        :has-more="f.detailsHasMore.value" :loading-more="f.detailLoading.value" :load-error="f.detailError.value" :inspect-disabled="!f.detailsCurrent.value"
        :sort="f.location.value.detailSort" @sort-change="sort => f.navigate({ detailSort: sort === 'number' ? undefined : sort, answerId: undefined })"
        @inspect="(row, cell) => f.openAnswer(row, cell, 'table')" @load-more="f.loadMoreDetails" />
      <template v-else>
        <h2>成绩明细</h2>
        <el-alert :title="f.detailError.value" type="error" :closable="false">
          <el-button link type="primary" @click="f.loadMoreDetails">重试读取成绩明细</el-button>
        </el-alert>
      </template>
    </el-card>
    <el-dialog v-if="task" v-model="detailsOpen" title="任务详情" width="min(760px, calc(100% - 32px))" top="6vh" append-to-body destroy-on-close>
      <div class="analysis-task-details">
        <div class="analysis-detail-title"><h2>{{ task.title }}</h2><el-tag v-if="availability" size="small" :type="availability === 'active' ? 'success' : 'info'">{{ availabilityLabels[availability] }}</el-tag></div>
        <p class="analysis-note">{{ task.paperTitle }} · {{ task.subject }} · {{ task.progress.questionCount }}题 · {{ task.paper.fullScore }}分 · {{ formatBeijing(task.publishedAt) }}发布</p>
        <TaskOverviewPage read-only />
      </div>
    </el-dialog>
    <el-drawer :model-value="showingInspector" title="只读答案核查" size="min(900px, calc(100vw - 48px))" destroy-on-close @update:model-value="(open: boolean) => { if (!open) f.navigate({ answerId: undefined }); }">
      <div data-testid="live-analysis-inspector" class="analysis-inspector">
        <el-skeleton v-if="f.answerLoading.value || !f.selection.value && f.inspectionLoading.value" :rows="8" animated />
        <el-alert v-if="f.answerError.value || f.inspectionError.value || !f.inspectionTarget.value && !f.inspectionLoading.value" :title="f.answerError.value || f.inspectionError.value || '该答案不在当前页和班级范围，请返回成绩明细重新选择。'" type="error" :closable="false"><el-button v-if="f.inspectionTarget.value || f.inspectionError.value" link type="primary" @click="f.retryInspection">重试读取答案</el-button></el-alert>
        <StudentAnswerDetail
          v-if="f.answer.value"
          :answer="f.answer.value"
          :grading-target="f.gradingTarget()"
          show-student-context
          show-draft-note
        />
      </div>
    </el-drawer>
  </section>
</template>
<style scoped>
.live-analysis-page { min-width: 0; max-width: 100%; }
.analysis-header { display: grid; gap: 8px; padding-bottom: 10px; border-bottom: 1px solid #dfe7e5; }
.analysis-header-row,
.analysis-title,
.analysis-header-actions { display: flex; align-items: center; gap: 12px; }
.analysis-header-row { justify-content: space-between; min-height: 28px; }
.analysis-summary-row { justify-content: flex-end; }
.analysis-title { min-width: 0; }
.analysis-title h1 { margin: 0; font-size: 19px; line-height: 1.4; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.analysis-header-actions { flex-shrink: 0; }
.analysis-header-actions .el-select { width: 152px; }
.analysis-header :deep(.teacher-back-link) { white-space: nowrap; }
.analysis-progress { color: #546c74; font-size: 13px; font-variant-numeric: tabular-nums; }
.analysis-progress strong { color: #315c57; }
.analysis-menu-note { max-width: 270px; border-top: 1px solid #dfe7e5; padding: 8px 12px; font-size: 12px; line-height: 1.6; color: #546c74; }
.analysis-task-details { max-height: 74vh; overflow-y: auto; }
.analysis-detail-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; overflow-wrap: anywhere; }
.performance-heading { margin-bottom: 12px; }
.analysis-card :deep(.el-card__body) { min-width: 0; padding: 16px; }
.analysis-note{font-size:12px;color:#71878f;line-height:1.75}
.analysis-note{margin:12px 0}.analysis-alert{margin:16px 0}
.analysis-card { margin: 20px 0; min-width: 0; }
h2 { font-size: 17px; margin: 0; color: #294b47; }
.analysis-link { color: #0f766e; display: inline-flex; padding: 6px 0; }
.analysis-inspector { min-width: 0; container-type: inline-size; }
@media (max-width: 1023px) {
  .analysis-header,
  .analysis-header-row,
  .analysis-title,
  .analysis-header-actions {
    min-width: 0;
    max-width: 100%;
  }
  .analysis-header-row,
  .analysis-title,
  .analysis-header-actions { flex-wrap: wrap; align-items: flex-start; }
  .analysis-title { flex: 1 1 12rem; }
  .analysis-title h1 {
    flex: 1 1 8rem;
    min-width: 0;
    overflow: visible;
    text-overflow: clip;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .analysis-header-actions { flex-shrink: 1; }
  .analysis-header-actions :deep(.el-select) { max-width: 100%; }
}
@media (max-width: 767px) {
  .analysis-title h1 { font-size: 17px; }
}
</style>
