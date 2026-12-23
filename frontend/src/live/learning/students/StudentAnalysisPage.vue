<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";
import { formatBeijing } from "../../tasks/timing";
import { answerLabels } from "../../tasks/model";
import { useStudentAnalysis } from "./flow";
import { rangeDays, scopeError } from "./location";
import LineChart from "./LineChart.vue";
import KnowledgePerformancePanel from "./KnowledgePerformancePanel.vue";
import KnowledgePerformanceTable from "./KnowledgePerformanceTable.vue";
import StudentAnswerInspector from "./StudentAnswerInspector.vue";
import StudentClassSwitcher from "./StudentClassSwitcher.vue";
import StudentPointAnswerDrawer from "./StudentPointAnswerDrawer.vue";
import { ancestorNames } from "./knowledge-performance";
import SubjectSelect from "../../SubjectSelect.vue";
import { sourceTaskId } from "../../analytics/student-link";
import type { LearningClass, StudentLearningTask, StudentPointAnswerMode, StudentPointAnswerTarget } from "./types";
const f = useStudentAnalysis();
const sourcePaperId = computed(() => sourceTaskId(f.paperReturn.value));
function isSourcePaper(id: string) { return !!sourcePaperId.value && id.toLowerCase() === sourcePaperId.value.toLowerCase(); }
function sourceRowClass({ row }: { row: StudentLearningTask }) { return isSourcePaper(row.taskId) ? "is-source-paper" : ""; }
const percent = (value: number | null) => value === null ? '—' : `${value}%`;
const student = computed(() => f.data.value?.student);
const classroom = computed(() => student.value?.currentClass ?? student.value?.historicalClass);
const switcherClass = shallowRef<LearningClass | null>(null);
watch(classroom, group => {
  if (group) switcherClass.value = group;
}, { immediate: true });
const scopeDays = computed(() => rangeDays(f.location.value.from, f.location.value.to));
const filterExpanded = ref(false);
const mustChooseScope = computed(() => !!scopeError(f.location.value));
const visibleSwitcherClass = computed(() => mustChooseScope.value ? null : switcherClass.value);
const filtersOpen = computed(() => filterExpanded.value || mustChooseScope.value);
const recentGradedCount = computed(() => Math.min(f.trend.value.length, 3));
const reviewView = ref<"points" | "losses">("points");
const showingLossPoints = computed(() => reviewView.value === "losses");
const reviewItems = computed(() => showingLossPoints.value
  ? f.reviewLossPoints.value.map(point => ({ ...point, score: `失分 ${point.lostScore} 分`, detail: `${point.lossCount} 题次失分` }))
  : f.reviewFocus.value.map(point => ({ ...point, score: `${point.rate}%`, detail: `已评 ${point.answerCount} 题次` })));
const knowledgeMapOpen = ref(false);
const pointAnswerTarget = ref<StudentPointAnswerTarget | null>(null);
const initialKnowledgeNode = computed(() => {
  const scope = f.location.value;
  return scope.knowledgeNode || (scope.knowledgeView !== "unit" || scope.knowledgePage > 1 ? f.knowledgeNode.value : undefined);
});
async function applyFilters() {
  if (await f.search()) filterExpanded.value = false;
}
async function switchStudent(id: string) {
  await f.switchStudent(id);
  if (id === f.studentId.value) window.scrollTo({ top: 0 });
}
function openPointAnswers(pointId: string, mode: StudentPointAnswerMode) {
  const data = f.data.value;
  const node = data?.knowledge.find(node => node.nodeId === pointId && node.nodeType === "point");
  if (!data || !node || mustChooseScope.value) return;
  pointAnswerTarget.value = {
    ...data.scope,
    pointId,
    name: node.name,
    path: ancestorNames(data.knowledge, node).join(" / "),
    mode,
  };
}
function selectTablePoint(nodeId: string) {
  void f.selectKnowledge(nodeId);
  openPointAnswers(nodeId, "all");
}
watch(f.studentId, () => {
  knowledgeMapOpen.value = false;
  filterExpanded.value = false;
  reviewView.value = "points";
}, { flush: "sync" });
watch(
  [f.studentId, () => f.location.value.subject, () => f.location.value.from, () => f.location.value.to],
  () => { pointAnswerTarget.value = null; },
  { flush: "sync" },
);
</script>
<template>
  <section class="student-analysis" data-testid="live-student-analysis">
    <router-link v-if="f.paperReturn.value" :to="f.paperReturn.value" class="paper-return" data-testid="return-paper-analysis">← 返回《{{ f.paperTitle.value || '试卷' }}》分析</router-link>
    <router-link v-else-if="f.contextualReturn.value && f.location.value.returnTo" :to="f.contextualReturn.value.to" class="paper-return" data-testid="return-contextual">{{ f.contextualReturn.value.label }}</router-link>
    <header class="profile-bar" data-testid="student-profile-header">
      <div class="profile-identity">
        <router-link v-if="!f.paperReturn.value && !f.location.value.returnTo" :to="f.listTarget.value" class="back-link">← 返回学生选择</router-link>
        <h1>{{ student?.name ?? '学生个人分析' }}</h1>
        <span v-if="classroom" class="profile-class">{{ classroom.name }}{{ student?.identitySource === 'history' ? '（历史）' : '' }}</span>
      </div>
      <div class="profile-actions">
        <span v-if="!mustChooseScope" class="profile-range">{{ f.location.value.subject }} · {{ scopeDays.fromDay }} 至 {{ scopeDays.toDay }}</span>
        <el-button v-if="!mustChooseScope" aria-controls="student-analysis-filters" :aria-expanded="filtersOpen" @click="filterExpanded = !filterExpanded">筛选</el-button>
        <el-button :loading="f.loading.value && f.taskPageMatches.value" aria-label="刷新学生分析" @click="f.load">刷新</el-button>
      </div>
    </header>
    <div class="analysis-layout" :class="{ 'has-switcher': visibleSwitcherClass }">
      <StudentClassSwitcher
        v-if="visibleSwitcherClass"
        class="analysis-switcher"
        :classroom="visibleSwitcherClass"
        :student-id="f.studentId.value"
        :subject="f.location.value.subject"
        @select="switchStudent"
      />
      <div class="analysis-pane">
        <el-card v-if="filtersOpen" id="student-analysis-filters" shadow="never" class="scope-card">
          <form class="analysis-filters" @submit.prevent="applyFilters">
            <el-form-item label="分析学科" required><SubjectSelect v-model="f.form.subject" mode="entry" aria-label="分析学科" placeholder="选择学科" /></el-form-item>
            <el-form-item label="开始日期（北京）"><el-date-picker v-model="f.form.fromDay" aria-label="分析开始日期" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" placeholder="开始日期" /></el-form-item>
            <el-form-item label="结束日期（含当天，北京）"><el-date-picker v-model="f.form.toDay" aria-label="分析结束日期" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" placeholder="结束日期" /></el-form-item>
            <el-button type="primary" native-type="submit" :loading="f.loading.value">查询学情</el-button>
          </form>
        </el-card>
        <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="analysis-error"><span v-if="f.data.value">显示上次结果（{{ formatBeijing(f.data.value.asOf) }}）。</span><el-button v-if="!mustChooseScope" link type="primary" @click="f.load">重试读取学生分析</el-button></el-alert>
        <el-skeleton v-if="f.loading.value && !f.data.value" :rows="7" animated class="analysis-skeleton" />
        <template v-if="f.data.value">
          <div class="profile-overview" data-testid="student-profile-overview">
            <el-card class="recent-results" shadow="never" data-testid="student-recent-results">
              <div class="section-heading">
                <h2>近期成绩</h2>
                <span v-if="f.trend.value.length > recentGradedCount" class="note">图中显示最近 {{ f.trend.value.length }} 份已阅成绩</span>
              </div>
              <div class="recent-average">
                <strong data-testid="student-recent-average">{{ percent(f.data.value.recent.averageRate) }}</strong>
                <span v-if="recentGradedCount">最近 {{ recentGradedCount }} 份已阅的平均得分率</span>
              </div>
              <p v-if="f.trend.value.some(item => isSourcePaper(item.taskId))" class="source-paper-note">图中较大的点是刚查看的试卷。</p>
              <LineChart v-if="f.trend.value.length" :items="f.trend.value" :active-task-id="sourcePaperId" />
              <p v-else class="overview-empty">{{ f.data.value.stats.pending ? '已交答卷待阅，暂无整卷成绩。' : '此范围暂无完整已阅答卷。' }}</p>
            </el-card>
            <el-card class="review-focus" shadow="never" data-testid="student-review-focus">
              <div class="section-heading">
                <h2>优先复习</h2>
                <div class="review-switch" role="group" aria-label="优先复习视图">
                  <button type="button" :aria-pressed="reviewView === 'points'" @click="reviewView = 'points'">薄弱考点</button>
                  <button type="button" :aria-pressed="showingLossPoints" @click="reviewView = 'losses'">近期失分点</button>
                </div>
              </div>
              <p class="review-scope">{{ showingLossPoints ? '最近 3 份有正式评分的答卷' : '得分率低于 80%' }}</p>
              <ul v-if="reviewItems.length" :key="reviewView" class="review-points">
                <li v-for="point in reviewItems" :key="point.nodeId">
                  <button
                    type="button"
                    class="review-point"
                    aria-haspopup="dialog"
                    :data-testid="showingLossPoints ? 'student-recent-loss-point' : 'student-review-point'"
                    @click="openPointAnswers(point.nodeId, showingLossPoints ? 'recent-losses' : 'all')"
                  >
                    <span>
                      <strong>{{ point.name }}</strong>
                      <span v-if="point.path" class="review-path">{{ point.path }}</span>
                    </span>
                    <span class="point-score">
                      <strong>{{ point.score }}</strong>
                      <span>{{ point.detail }}</span>
                    </span>
                  </button>
                </li>
              </ul>
              <p v-else-if="showingLossPoints" class="overview-empty">此范围暂无可归类的近期失分点。</p>
              <p v-else class="overview-empty">{{ f.data.value.knowledgeCoverage.classifiedAnswers ? '此范围暂无薄弱考点。' : '此范围暂无按考点归类的已评分作答。' }}</p>
            </el-card>
          </div>
          <div class="analysis-details">
            <div class="analysis-detail-columns" data-testid="student-analysis-detail-columns">
              <KnowledgePerformanceTable
                id="student-knowledge-performance"
                :subject="f.location.value.subject"
                :nodes="f.data.value.knowledge"
                :selected-id="initialKnowledgeNode"
                :unclassified-count="f.data.value.knowledgeCoverage.unclassifiedAnswers"
                @select="selectTablePoint"
                @show-map="knowledgeMapOpen = true"
              />
              <el-card shadow="never" class="task-details" data-testid="student-learning-tasks">
                <div class="section-heading"><h2>任务明细</h2></div>
                <div class="task-summary" data-testid="student-learning-stats">
                  <span>已分配 <strong data-testid="student-metric-assigned">{{ f.data.value.stats.assigned }}</strong></span>
                  <span>已交卷 <strong data-testid="student-metric-submitted">{{ f.data.value.stats.submitted }}</strong></span>
                  <span>待阅 <strong data-testid="student-metric-pending">{{ f.data.value.stats.pending }}</strong></span>
                  <span>已阅 <strong data-testid="student-metric-graded">{{ f.data.value.stats.graded }}</strong></span>
                  <span>已阅均分 <strong data-testid="student-metric-average">{{ percent(f.data.value.stats.averageRate) }}</strong></span>
                </div>
                <p v-if="!f.taskPageMatches.value && !f.loading.value" class="note">当前显示上次读取的任务第 {{ f.data.value.page }} 页。</p>
                <el-table
                  v-loading="f.loading.value"
                  :data="f.data.value.items"
                  row-key="taskId"
                  :row-class-name="sourceRowClass"
                  :max-height="460"
                  class="task-table"
                  empty-text="此范围暂无任务"
                  aria-label="学生历次任务"
                >
                  <el-table-column label="任务">
                    <template #default="{ row }">
                      <strong :data-task-id="row.taskId" :title="row.title" class="task-name">{{ row.title }}</strong>
                      <span v-if="isSourcePaper(row.taskId)" class="source-paper-tag" data-testid="source-paper-tag">刚查看的试卷</span>
                      <p v-if="row.paperTitle !== row.title" :title="row.paperTitle" class="task-paper">{{ row.paperTitle }}</p>
                      <p class="task-meta task-times">
                        <span :title="`发布时间 ${formatBeijing(row.publishedAt)}`">{{ formatBeijing(row.publishedAt).slice(0, 10) }} · {{ row.student.className }}</span>
                        <span v-if="row.submittedAt" :title="formatBeijing(row.submittedAt)">提交于 {{ formatBeijing(row.submittedAt).slice(5, 16) }}</span>
                      </p>
                    </template>
                  </el-table-column>
                  <el-table-column label="成绩与答卷" width="106" align="right">
                    <template #default="{ row }">
                      <div class="task-result">
                        <strong v-if="row.scoreRate !== null" class="task-rate">{{ percent(row.scoreRate) }}</strong>
                        <span v-else class="task-status">{{ row.answerStatus === 'submitted' ? '待阅' : answerLabels[row.answerStatus as keyof typeof answerLabels] }}</span>
                        <span v-if="row.totalScore !== null" class="task-meta">{{ row.totalScore }} / {{ row.fullScore }} 分</span>
                        <span v-else-if="row.answerStatus === 'submitted'" class="task-meta">{{ row.gradedCount }} / {{ row.questionCount }} 题已评</span>
                        <el-button v-if="row.answerStatus === 'submitted'" :disabled="!f.taskPageMatches.value" link type="primary" @click="f.openSubmission(row)">查看答卷</el-button>
                        <span v-else class="task-meta">未提交</span>
                      </div>
                    </template>
                  </el-table-column>
                </el-table>
                <el-pagination
                  v-if="f.data.value.total"
                  class="task-pagination"
                  :current-page="f.location.value.page"
                  :page-size="f.location.value.pageSize"
                  :page-sizes="[20, 50, 100]"
                  :pager-count="5"
                  :total="f.data.value.total"
                  layout="sizes, prev, pager, next"
                  @current-change="(page: number) => f.page(page)"
                  @size-change="(size: number) => f.page(1, size)"
                />
              </el-card>
            </div>
          </div>
        </template>
      </div>
    </div>
    <el-dialog
      v-if="f.data.value"
      v-model="knowledgeMapOpen"
      title="知识导图"
      width="min(1160px, calc(100vw - 32px))"
      top="8vh"
      append-to-body
      destroy-on-close
    >
      <KnowledgePerformancePanel
        :subject="f.location.value.subject"
        :nodes="f.data.value.knowledge"
        :selected-id="f.knowledgeNode.value"
        :initial-node-id="initialKnowledgeNode"
        :unclassified-count="f.data.value.knowledgeCoverage.unclassifiedAnswers"
        @select="f.selectKnowledge"
        @point-answers="openPointAnswers($event, 'all')"
      />
    </el-dialog>
    <el-drawer class="student-answer-drawer" :model-value="f.inspectorOpen.value" title="学生答卷核查（只读）" size="min(1040px, 100%)" :destroy-on-close="true" @close="f.closeInspector">
      <StudentAnswerInspector
        :submission="f.submission.value"
        :answer="f.answer.value"
        :active-answer-id="f.location.value.answerId"
        :loading="f.answerLoading.value || !f.taskPageMatches.value && f.loading.value"
        :error="f.answerError.value || (!f.taskPageMatches.value ? f.error.value : '')"
        :grading-target="f.gradingTarget()"
        @select="f.chooseAnswer"
        @retry="f.taskPageMatches.value ? f.inspect() : f.load()"
      />
    </el-drawer>
    <StudentPointAnswerDrawer :target="pointAnswerTarget" @close="pointAnswerTarget = null" />
  </section>
</template>
<style scoped>
:global(body:has(.student-analysis)) {
  min-width: 0;
}
.student-analysis {
  container: student-analysis-layout / inline-size;
  --analysis-columns: minmax(0, 3fr) minmax(320px, 2fr);
  --analysis-gap: 16px;
}
.analysis-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
  gap: var(--analysis-gap);
}
.analysis-pane {
  container: student-analysis / inline-size;
  min-width: 0;
}
@container student-analysis-layout (min-width: 670px) {
  .analysis-layout.has-switcher {
    grid-template-columns: minmax(190px, 220px) minmax(0, 1fr);
  }
  .analysis-switcher {
    position: sticky;
    top: 88px;
  }
}
.student-analysis,
.student-analysis :deep(.el-card__body) {
  min-width: 0;
}
.profile-bar,
.profile-identity,
.profile-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.profile-bar {
  justify-content: space-between;
  margin-bottom: 16px;
}
.profile-identity h1 {
  margin: 0;
  color: #263e43;
  font-size: 24px;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.paper-return {
  display: flex;
  align-items: center;
  width: fit-content;
  max-width: 100%;
  margin: 0 0 12px;
  padding: 8px 12px;
  border: 1px solid #c7dfd9;
  border-radius: 6px;
  background: #f3faf7;
  color: #0f766e;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.paper-return:hover { background: #e7f5f0; }
.paper-return:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.source-paper-note { margin: 4px 0 0; color: #8a5a00; font-size: 12px; }
.source-paper-tag {
  display: inline-block;
  margin-left: 8px;
  padding: 0 6px;
  border-radius: 4px;
  background: #fff3bf;
  color: #8a5a00;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.6;
  vertical-align: 1px;
}
.task-table :deep(.is-source-paper) { --el-table-tr-bg-color: #fff8e8; }
.task-table :deep(.is-source-paper td) { background: #fff8e8; }
.back-link {
  color: #0f766e;
  font-size: 13px;
  margin-right: 4px;
}
.profile-class,
.profile-range {
  color: #526a72;
  font-size: 13px;
}
.profile-actions :deep(.el-button) {
  margin-left: 0;
}
.scope-card,
.analysis-error {
  margin-bottom: 16px;
}
.analysis-filters {
  display: grid;
  grid-template-columns: minmax(130px,1fr) minmax(160px,1fr) minmax(160px,1fr) auto;
  align-items: end;
  gap: 12px;
}
.analysis-filters .el-form-item {
  margin: 0;
  display: block;
}
.analysis-filters :deep(.el-form-item__label) {
  display: block;
  height: auto;
  line-height: 1.5;
  margin-bottom: 6px;
}
.analysis-filters :deep(.el-date-editor) {
  width: 100%;
}
.profile-overview,
.analysis-detail-columns {
  display: grid;
  grid-template-columns: var(--analysis-columns);
  gap: var(--analysis-gap);
}
.profile-overview > .el-card,
.task-details {
  min-width: 0;
  border-color: #dfe8e5;
  border-radius: 8px;
}
.profile-overview :deep(.el-card__body),
.task-details :deep(.el-card__body) {
  padding: 16px;
}
.recent-results,
.recent-results :deep(.el-card__body) {
  display: flex;
  flex-direction: column;
}
.recent-results :deep(.el-card__body),
.recent-results :deep(.student-trend-chart) {
  flex-grow: 1;
}
.recent-average {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  margin: 8px 0 2px;
}
.recent-average strong {
  color: #0b685e;
  font-size: 30px;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.recent-average span,
.overview-empty {
  color: #526a72;
  font-size: 13px;
}
.overview-empty {
  margin: 12px 0 0;
}
.review-switch {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border: 1px solid #dbe8e4;
  border-radius: 6px;
  background: #f4f8f7;
}
.review-switch button {
  border: 0;
  border-radius: 4px;
  padding: 5px 9px;
  background: transparent;
  color: #526a72;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.review-switch button[aria-pressed="true"] {
  background: #dfefe9;
  color: #0b685e;
  font-weight: 600;
}
.review-switch button:focus-visible {
  outline: 2px solid #0f766e;
}
.review-scope {
  margin: 6px 0 0;
  color: #526a72;
  font-size: 12px;
}
.review-points {
  list-style: none;
  max-block-size: min(480px, 62vh);
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-gutter: stable;
  padding: 0;
  margin: 8px 0 0;
}
.review-points li {
  border-top: 1px solid #e4ecea;
}
.review-point {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px 14px;
  border: 0;
  padding: 8px 6px;
  border-radius: 4px;
  background: transparent;
  text-align: left;
  color: #294b47;
  font: inherit;
  font-size: 14px;
  cursor: pointer;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.review-point:hover {
  background: #edf6f2;
}
.review-point:focus-visible {
  outline: 2px solid #0f766e;
  outline-offset: -2px;
}
.review-path,
.point-score span {
  color: #526a72;
  font-size: 12px;
}
.review-path {
  display: block;
  margin: 3px 0 0;
}
.point-score {
  display: grid;
  justify-items: end;
  color: #864c33;
  white-space: nowrap;
}
.point-score strong {
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}
.analysis-details {
  margin-top: var(--analysis-gap);
}
.analysis-detail-columns {
  align-items: start;
}
:global(.student-answer-drawer .el-drawer__header) {
  margin-bottom: 0;
  padding-block: 12px;
  border-bottom: 1px solid #e5eeea;
}
:global(.student-answer-drawer .el-drawer__body) {
  padding-block: 16px;
}
#student-knowledge-performance {
  align-self: stretch;
  scroll-margin-top: 84px;
}
.note {
  font-size: 12px;
  line-height: 1.8;
  color: #657e86;
  overflow-wrap: anywhere;
}
.section-heading {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  min-block-size: 32px;
  gap: 8px 16px;
}
h2 {
  font-size: 17px;
  color: #294b47;
  margin: 0;
}
.task-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 7px 10px;
  border-radius: 6px;
  background: #f4f8f6;
  color: #526a72;
  font-size: 13px;
  margin: 8px 0 10px;
}
.task-summary span {
  white-space: nowrap;
}
.task-summary strong {
  color: #294b47;
}
.task-table :deep(.el-table__cell) {
  vertical-align: top;
}
.task-table {
  --el-table-header-bg-color: #eef5f1;
  --el-table-header-text-color: #35544f;
  --el-table-border-color: #e1ebe7;
  border: 1px solid #e1ebe7;
  border-radius: 7px;
}
.task-name, .task-paper {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
}
.task-name {
  -webkit-line-clamp: 2;
  color: #294b47;
  line-height: 1.5;
}
.task-paper {
  -webkit-line-clamp: 1;
}
.task-paper, .task-meta {
  margin: 3px 0 0;
  color: #657e86;
  font-size: 12px;
  line-height: 1.5;
}
.task-times {
  display: flex;
  flex-wrap: wrap;
  gap: 1px 10px;
}
.task-result {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.task-rate {
  color: #0b685e;
  font-variant-numeric: tabular-nums;
}
.task-status {
  color: #526a72;
}
.task-result :deep(.el-button) {
  margin-top: 5px;
  min-height: 26px;
}
.task-pagination {
  margin-top: 12px;
  flex-wrap: wrap;
  row-gap: 6px;
  justify-content: flex-end;
  max-width: 100%;
}
@container student-analysis (max-width: 750px) {
  .profile-overview,
  .analysis-detail-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container student-analysis (max-width: 680px) {
  .analysis-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container student-analysis (max-width: 360px) {
  .analysis-filters {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
