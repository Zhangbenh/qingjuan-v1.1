<script setup lang="ts">
import { computed, ref, watch } from "vue";
import BarChart from "../../shared/components/BarChart.vue";
import BlocksView from "../questions/BlocksView.vue";
import AnswerDisplay from "../grading/AnswerDisplay.vue";
import { questionLabels } from "../questions/types";
import { answerLabels, gradingLabels } from "../tasks/model";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import { useTaskContext } from "../tasks/detail-flow";
import TaskOverviewPage from "../tasks/TaskOverviewPage.vue";
import { useLiveSession } from "../session";
import { learningListTarget } from "../learning/memory";
import QuestionPerformanceChart from "./QuestionPerformanceChart.vue";
import QuestionPerformanceDialog from "./QuestionPerformanceDialog.vue";
import StudentScoresView from "./StudentScoresView.vue";
import { useAnalytics } from "./flow";
import { cellLabel } from "./model";
import type { ResultCell, ResultRow } from "./types";
const f = useAnalytics();
const session = useLiveSession();
const { task, availability } = useTaskContext();
const detailsOpen = ref(false);
const questionDialogOpen = ref(false);
const selectedQuestionId = ref<string>();
const selectedStudentId = ref<string>();
const questions = computed(() => f.overview.value?.questions ?? []);
const questionIndex = computed(() => questions.value.findIndex(question => question.paperItemId === selectedQuestionId.value));
const selectedQuestion = computed(() => questions.value[questionIndex.value]);
const questionContent = computed(() => f.paper.value?.items.find(item => item.paperItemId === selectedQuestionId.value)?.content);
const showingInspector = computed(() => f.location.value.view === "matrix" && !!f.location.value.answerId);
const groupLabel = computed(() => { const count = f.task.value?.questions.length ?? 0, start = (f.questionPage.value - 1) * 20 + 1; return `第${start}—${Math.min(start + 19, count)}题 / 共${count}题`; });
const matrixRows = computed(() => {
  const start = (f.questionPage.value - 1) * 20;
  return f.results.value?.items.map(row => ({
    ...row,
    visibleCells: row.cells.slice(start, start + f.visibleColumns.value.length),
  })) ?? [];
});
const matrixLegend = [
  { tone: "full", label: "满分" },
  { tone: "partial", label: "部分得分" },
  { tone: "zero", label: "0分" },
  { tone: "pending", label: "待阅" },
  { tone: "empty", label: "未交" },
];

function scoreTone(cell: ResultCell, fullScore: number) {
  if (cell.gradingState === "pending") return "score-pending";
  if (cell.score === 0) return "score-zero";
  return cell.score === fullScore ? "score-full" : "score-partial";
}

function matrixStatus(row: ResultRow) {
  return row.answerStatus === "submitted" ? gradingLabels[row.gradingStatus] : answerLabels[row.answerStatus];
}

function openQuestion(id: string) {
  selectedQuestionId.value = id;
  questionDialogOpen.value = true;
  void f.loadPaper();
}

function stepQuestion(direction: -1 | 1) {
  const next = questions.value[questionIndex.value + direction];
  if (next) openQuestion(next.paperItemId);
}

watch([() => f.location.value.view, () => f.location.value.classId], () => {
  questionDialogOpen.value = false;
  selectedQuestionId.value = undefined;
});
watch([
  () => session.workspaceEpoch, () => task.value?.taskId, () => f.location.value.view,
  () => f.location.value.classId, () => f.location.value.page, () => f.location.value.pageSize,
], () => { selectedStudentId.value = undefined; }, { flush: "sync" });
watch(() => f.selection.value?.row.taskStudentId, id => {
  if (id && f.location.value.matrixDisplay !== "table") selectedStudentId.value = id;
}, { immediate: true });
</script>
<template>
  <section class="live-analysis-page" data-testid="live-analysis-page">
    <header v-if="task" class="analysis-header" data-testid="live-analysis-heading">
      <div class="analysis-header-row">
        <div class="analysis-title">
          <router-link :to="learningListTarget(session.principalKey)" class="analysis-link">← 返回任务选择</router-link>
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
                <div>{{ f.asOf.value ? `计算于 ${formatBeijing(f.asOf.value)}` : '等待读取本次统计' }}</div>
                <div>范围使用发布时固定名单。仅正式评分参与统计。</div>
              </div>
            </template>
          </el-dropdown>
        </div>
      </div>
      <div class="analysis-header-row">
        <el-radio-group :model-value="f.location.value.view" aria-label="分析视图" size="small" @change="(value: unknown) => f.changeView(value === 'matrix' ? 'matrix' : 'overview')">
          <el-radio-button value="overview">统计概览</el-radio-button>
          <el-radio-button value="matrix">成绩矩阵</el-radio-button>
        </el-radio-group>
        <div class="analysis-header-actions">
          <span v-if="f.location.value.view === 'overview' && f.overview.value" class="analysis-progress" data-testid="live-analysis-stats">
            已交 <strong>{{ f.overview.value.stats.submitted }}/{{ f.overview.value.stats.expected }}</strong> ·
            已阅 <strong>{{ f.overview.value.stats.graded }}/{{ f.overview.value.stats.submitted }}</strong>
          </span>
          <router-link :to="f.gradingTarget()" class="analysis-link">进入阅卷</router-link>
        </div>
      </div>
    </header>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="analysis-alert"><span v-if="f.asOf.value">当前保留上次结果（计算于 {{ formatBeijing(f.asOf.value) }}）。</span><el-button link type="primary" @click="f.load">重试读取分析</el-button></el-alert>
    <el-skeleton v-if="f.loading.value && !f.asOf.value" :rows="7" animated />
    <template v-if="f.location.value.view === 'overview' && f.overview.value">
      <el-card shadow="never" class="analysis-card">
        <div class="section-heading"><div><h2>本次成绩</h2><p>纳入完整已阅 {{ f.overview.value.stats.graded }} 份 · 满分 {{ f.overview.value.stats.fullScore }} 分</p></div><div class="score-metrics"><span>平均分 <b>{{ f.overview.value.stats.average ?? '—' }}</b></span><span>最高分 <b>{{ f.overview.value.stats.max ?? '—' }}</b></span><span>最低分 <b>{{ f.overview.value.stats.min ?? '—' }}</b></span></div></div>
        <el-empty v-if="!f.overview.value.stats.graded" description="暂无完整已阅答卷" :image-size="64" />
        <BarChart v-else :labels="f.overview.value.distribution.map(band => band.label)" :values="f.overview.value.distribution.map(band => band.count)" title="完整已阅答卷成绩分布" />
        <p class="analysis-note">分段按满分的20%划分，左侧分数包含、右侧分数不包含；最后一段包含满分。</p>
      </el-card>
      <el-card shadow="never" class="analysis-card">
        <div class="performance-heading">
          <h2>逐题表现</h2>
          <div v-if="f.questionPages.value > 1" class="performance-pagination">
            <span>{{ groupLabel }}</span>
            <el-pagination :current-page="f.questionPage.value" :page-size="20" :total="questions.length" layout="prev, pager, next" aria-label="题目分组" @current-change="(page: number) => f.navigate({ questionPage: page })" />
          </div>
        </div>
        <QuestionPerformanceChart :questions="f.visibleQuestions.value" :submitted="f.overview.value.stats.submitted" @select="openQuestion" />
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
    <el-card v-if="task && f.location.value.view === 'matrix' && f.results.value" shadow="never" class="analysis-card matrix-card">
      <StudentScoresView :results="f.results.value" :full-score="task.paper.fullScore" :selected-id="selectedStudentId"
        @select="id => { selectedStudentId = id; }" @inspect="f.openAnswer" />
      <section class="matrix-details" aria-labelledby="matrix-details-title" data-testid="live-analysis-matrix">
        <div class="matrix-toolbar">
          <h2 id="matrix-details-title">成绩明细</h2>
          <ul class="matrix-legend" aria-label="成绩标记">
            <li v-for="{ tone, label } in matrixLegend" :key="tone" :class="'score-' + tone">
              <i aria-hidden="true" />{{ label }}
            </li>
          </ul>
          <div class="matrix-question-range">
            <strong v-if="f.results.value.questions.length">{{ groupLabel }}</strong>
            <el-pagination v-if="f.questionPages.value > 1" size="small" :current-page="f.questionPage.value" :page-size="20" :total="f.results.value.questions.length" layout="prev, pager, next" aria-label="题目分组" @current-change="(page: number) => f.navigate({ questionPage: page })" />
          </div>
        </div>
        <el-table :data="matrixRows" max-height="clamp(320px, calc(100dvh - 330px), 840px)" border stripe row-key="taskStudentId" empty-text="该范围暂无固定接收学生" class="result-table">
          <el-table-column label="学生" width="132" fixed="left">
            <template #default="{ row }">
              <strong class="matrix-student-name" :title="row.student.name">{{ row.student.name }}</strong>
              <div class="matrix-student-meta" :title="`${row.student.className} · ${row.student.number}`">{{ row.student.className }} · {{ row.student.number }}</div>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="66" fixed="left" align="center">
            <template #default="{ row }">
              <span class="matrix-status" :class="`status-${row.gradingStatus}`">{{ matrixStatus(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="总分" width="58" fixed="left" align="center">
            <template #header><span title="整卷完整已阅后显示总分">总分</span></template>
            <template #default="{ row }">
              <strong v-if="row.totalScore !== null" class="matrix-total">{{ row.totalScore }}</strong>
              <span v-else class="matrix-total-empty" :title="matrixStatus(row)">—</span>
            </template>
          </el-table-column>
          <el-table-column v-for="(column, index) in f.visibleColumns.value" :key="column.paperItemId" :label="`第${column.order}题`" min-width="76" align="center">
            <template #header>
              <div class="matrix-column-heading">
                <strong>第{{ column.order }}题</strong>
                <small>满分 {{ column.fullScore }}</small>
              </div>
            </template>
            <template #default="{ row }">
              <button v-if="row.visibleCells[index]?.answerId" type="button" class="result-cell"
                :class="scoreTone(row.visibleCells[index], column.fullScore)"
                :aria-label="`${row.student.name} 第${column.order}题 ${cellLabel(row.visibleCells[index])}`"
                :title="cellLabel(row.visibleCells[index])"
                @click="f.openAnswer(row, row.visibleCells[index], 'table')">
                <span>{{ row.visibleCells[index].score === null ? '待阅' : `${row.visibleCells[index].score}分` }}</span>
                <span v-if="row.visibleCells[index].score !== null && column.fullScore > 0" class="matrix-score-track" aria-hidden="true">
                  <i :style="{ width: `${row.visibleCells[index].score / column.fullScore * 100}%` }" />
                </span>
                <small v-if="row.visibleCells[index].answerState === 'unanswered'">未作答</small>
              </button>
              <span v-else class="matrix-unsubmitted score-empty" title="尚未提交">未交</span>
            </template>
          </el-table-column>
        </el-table>
      </section>
      <el-pagination class="student-pagination" :current-page="f.location.value.page" :page-size="f.location.value.pageSize" :page-sizes="[...new Set([f.location.value.pageSize,20,50,100])].sort((a,b)=>a-b)" :total="f.results.value.total" layout="total, sizes, prev, pager, next" aria-label="学生分页" @current-change="(page: number) => f.navigate({ page, answerId: undefined })" @size-change="(pageSize: number) => f.navigate({ page: 1, pageSize, answerId: undefined })" />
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
        <p class="analysis-note">本窗口只核查已提交答案，不保存或放弃评分草稿。</p>
        <el-skeleton v-if="f.answerLoading.value" :rows="8" animated />
        <el-alert v-if="f.answerError.value || !f.selection.value && !f.loading.value" :title="f.answerError.value || '该答案不在当前页和班级范围，请返回成绩视图重新选择。'" type="error" :closable="false"><el-button v-if="f.selection.value" link type="primary" @click="f.inspect">重试读取答案</el-button></el-alert>
        <template v-if="f.answer.value">
          <div class="inspector-heading"><div><h2>{{ f.answer.value.student.name }} · 第{{ f.answer.value.order }}题</h2><p>{{ f.answer.value.student.number }} · {{ f.answer.value.student.className }} · {{ questionLabels[f.answer.value.question.questionType] }}</p></div><router-link :to="f.gradingTarget()" class="el-button el-button--primary">进入阅卷</router-link></div>
          <div class="inspector-comparison"><section><h3>学生作答</h3><AnswerDisplay :question="f.answer.value.question" :value="f.answer.value.answerContent" /></section><section><h3>参考答案</h3><AnswerDisplay :question="f.answer.value.question" :value="f.answer.value.question.referenceAnswer" /></section></div>
          <div class="confirmed-grade"><span>正式得分 <b>{{ f.answer.value.score === null ? '待阅' : `${f.answer.value.score} / ${f.answer.value.fullScore}分` }}</b></span><p><strong>正式评语</strong><br>{{ f.answer.value.score === null ? '尚未确认评分' : f.answer.value.comment || '暂无正式评语' }}</p><p v-if="f.answer.value.gradingDraft" class="analysis-note">该题另有已保存评分草稿，不计入以上正式成绩。</p></div>
          <el-collapse><el-collapse-item title="查看完整题干与评分说明" name="question"><BlocksView :blocks="f.answer.value.question.stem" lazy-images /><div v-for="option in f.answer.value.question.options" :key="option.id" class="option-distribution"><strong>{{ option.id }}</strong><BlocksView :blocks="option.content" lazy-images /></div><h3>评分说明</h3><p class="rubric">{{ f.answer.value.question.rubric || '暂无评分说明' }}</p></el-collapse-item></el-collapse>
        </template>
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
.analysis-title { min-width: 0; }
.analysis-title h1 { margin: 0; font-size: 19px; line-height: 1.4; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.analysis-header-actions { flex-shrink: 0; }
.analysis-header-actions .el-select { width: 152px; }
.analysis-header .analysis-link { white-space: nowrap; font-size: 13px; }
.analysis-progress { color: #546c74; font-size: 13px; font-variant-numeric: tabular-nums; }
.analysis-progress strong { color: #315c57; }
.analysis-menu-note { max-width: 270px; border-top: 1px solid #dfe7e5; padding: 8px 12px; font-size: 12px; line-height: 1.6; color: #546c74; }
.analysis-task-details { max-height: 74vh; overflow-y: auto; }
.analysis-detail-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; overflow-wrap: anywhere; }
.performance-heading, .performance-pagination { display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap; }
.performance-heading { justify-content: space-between; margin-bottom: 12px; }
.performance-pagination { color: #536a72; font-size: 13px; }
.performance-pagination :deep(.el-pagination) { margin-top: 0; }
.matrix-details { margin-top: 16px; border-top: 1px solid #e1e9e7; padding-top: 12px; }
.matrix-toolbar, .matrix-legend, .matrix-question-range { display: flex; align-items: center; flex-wrap: wrap; }
.matrix-toolbar { gap: 6px 14px; margin-bottom: 8px; }
.matrix-toolbar h2 { white-space: nowrap; }
.matrix-legend { list-style: none; gap: 5px 14px; padding: 0; margin: 0; }
.matrix-legend li { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; color: var(--score-ink); font-size: 12px; }
.matrix-legend i { width: 10px; height: 10px; border: 1px solid var(--score-ink); border-radius: 2px; background: var(--score-bg); }
.matrix-question-range { gap: 6px 10px; margin-left: auto; color: #536a72; font-size: 12px; }
.matrix-question-range strong { font-weight: 600; }
.matrix-question-range :deep(.el-pagination) { margin-top: 0; }
.matrix-card :deep(.el-card__body) { min-width: 0; padding: 16px; }
.result-table { width: 100%; max-width: 100%; --el-table-header-bg-color: #f2f6f6; --el-table-row-hover-bg-color: #edf6f4; }
.result-table :deep(.el-table__cell) { padding: 3px 0; }
.result-table :deep(th.el-table__cell), .result-table :deep(td.el-table__cell) { height: 36px; }
.result-table :deep(.cell) { padding: 0 6px; line-height: 1.3; }
.matrix-student-name, .matrix-student-meta { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.matrix-student-name, .matrix-total, .matrix-column-heading strong { color: #294b47; font-size: 13px; }
.matrix-student-meta { color: #647c83; font-size: 11px; }
.matrix-total { font-weight: 700; font-variant-numeric: tabular-nums; }
.matrix-total-empty, .matrix-column-heading small { color: #647c83; }
.matrix-column-heading { display: grid; gap: 2px; padding: 2px 0; }
.matrix-column-heading strong, .matrix-column-heading small { white-space: nowrap; }
.matrix-column-heading small { font-size: 11px; font-weight: 400; font-variant-numeric: tabular-nums; }
.matrix-status { display: inline-block; padding: 1px 5px; border-radius: 4px; background: #eef2f3; color: #556970; font-size: 11px; white-space: nowrap; }
.matrix-status.status-graded { background: #e7f3eb; color: #276148; }
.matrix-status.status-pending { background: #fff2d6; color: #78500d; }
.score-full { --score-bg: #e3f3e9; --score-ink: #215b43; }
.score-partial { --score-bg: #e9f0fa; --score-ink: #344f75; }
.score-zero { --score-bg: #fae9e6; --score-ink: #923e35; }
.score-pending { --score-bg: #fff2d6; --score-ink: #78500d; }
.score-empty { --score-bg: #eef2f3; --score-ink: #556970; }
.result-cell, .matrix-unsubmitted { display: inline-grid; box-sizing: border-box; width: 100%; min-height: 26px; align-content: center; gap: 1px; border-radius: 4px; padding: 2px 4px; background: var(--score-bg); color: var(--score-ink); text-align: center; white-space: nowrap; }
.result-cell { border: 1px solid transparent; cursor: pointer; font: inherit; font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
.result-cell:hover { border-color: currentColor; }
.result-cell:focus-visible { outline: 2px solid currentColor; outline-offset: -2px; }
.result-cell small, .matrix-unsubmitted { font-size: 11px; font-weight: 400; }
.matrix-score-track { height: 4px; margin: 1px 2px 0; overflow: hidden; border-radius: 2px; background: color-mix(in srgb, currentColor 16%, transparent); }
.matrix-score-track i { display: block; height: 100%; border-radius: inherit; background: currentColor; }
.student-pagination { justify-content: flex-end; margin-top: 12px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
.analysis-note,.section-heading p{font-size:12px;color:#71878f;line-height:1.75}
.analysis-note{margin:12px 0}.analysis-alert{margin:16px 0}
.analysis-card{margin:20px 0;min-width:0}.section-heading{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}h2{font-size:17px;margin:0;color:#294b47}h3{font-size:14px;margin:0 0 14px}.section-heading p{margin:8px 0}.score-metrics{display:flex;gap:22px;font-size:13px;color:#71878f}.score-metrics b{font-size:22px;color:#315c57;margin-left:7px}.option-distribution{display:flex;gap:12px;align-items:flex-start;margin:12px 0}.option-distribution :deep(.blocks-view){flex:1}.option-distribution>span{white-space:nowrap}.analysis-link{color:#0f766e;display:inline-flex;padding:6px 0}.inspector-heading{display:flex;align-items:center;justify-content:space-between;gap:20px;margin:16px 0 24px}.inspector-heading p{font-size:13px;color:#71878f}.inspector-comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.inspector-comparison section{background:#f6f9f8;border:1px solid #e0e8e6;border-radius:8px;padding:20px;min-width:0}.inspector-comparison h3{color:#0f766e}.confirmed-grade{margin:24px 0;font-size:14px;line-height:1.9;white-space:pre-wrap}.confirmed-grade b{font-size:22px;color:#0f766e;margin-left:12px}.rubric{white-space:pre-wrap;line-height:1.8}.analysis-inspector{min-width:0}@media(max-width:1280px){.score-metrics{gap:16px}}
@media (max-width: 760px) {
  .analysis-header-row { flex-wrap: wrap; }
  .analysis-header-actions { max-width: 100%; flex-wrap: wrap; }
  .analysis-title h1 { font-size: 17px; }
}
</style>
