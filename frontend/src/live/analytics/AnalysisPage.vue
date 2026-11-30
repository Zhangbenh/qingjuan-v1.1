<script setup lang="ts">
import { computed, ref, watch } from "vue";
import BlocksView from "../questions/BlocksView.vue";
import AnswerDisplay from "../grading/AnswerDisplay.vue";
import { questionLabels } from "../questions/types";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import { useTaskContext } from "../tasks/detail-flow";
import TaskOverviewPage from "../tasks/TaskOverviewPage.vue";
import { useLiveSession } from "../session";
import { learningListTarget } from "../learning/memory";
import QuestionPerformanceChart from "./QuestionPerformanceChart.vue";
import QuestionPerformanceDialog from "./QuestionPerformanceDialog.vue";
import StudentQuestionMatrix from "./StudentQuestionMatrix.vue";
import StudentScoresView from "./StudentScoresView.vue";
import { useAnalytics } from "./flow";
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
const showingInspector = computed(() => !!f.location.value.answerId);
const groupLabel = computed(() => {
  const start = (f.questionPage.value - 1) * 20 + 1;
  return `第${start}—${Math.min(start + 19, questions.value.length)}题 / 共${questions.value.length}题`;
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
watch([
  () => session.workspaceEpoch, () => task.value?.taskId,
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
        :distribution="f.overview.value?.distribution" :selected-id="selectedStudentId"
        @select="id => { selectedStudentId = id; }" @inspect="f.openAnswer" />
      <el-pagination v-if="f.results.value" class="student-pagination" :current-page="f.location.value.page" :page-size="f.location.value.pageSize" :page-sizes="[...new Set([f.location.value.pageSize,20,50,100])].sort((a,b)=>a-b)" :total="f.results.value.total" layout="total, sizes, prev, pager, next" aria-label="学生分页" @current-change="(page: number) => f.navigate({ page, answerId: undefined })" @size-change="(pageSize: number) => f.navigate({ page: 1, pageSize, answerId: undefined })" />
    </el-card>
    <template v-if="f.overview.value">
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
    <el-card v-if="f.details.value || f.detailError.value" shadow="never" class="analysis-card">
      <StudentQuestionMatrix v-if="f.details.value" :results="f.details.value"
        :selected-student-id="f.location.value.matrixDisplay === 'table' ? f.selection.value?.row.taskStudentId : undefined"
        :selected-question-id="f.location.value.matrixDisplay === 'table' ? f.selection.value?.cell.paperItemId : undefined"
        :has-more="f.detailsHasMore.value" :loading-more="f.detailLoading.value" :load-error="f.detailError.value"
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
        <p class="analysis-note">本窗口只核查已提交答案，不保存或放弃评分草稿。</p>
        <el-skeleton v-if="f.answerLoading.value || !f.selection.value && f.inspectionLoading.value" :rows="8" animated />
        <el-alert v-if="f.answerError.value || f.inspectionError.value || !f.selection.value && !f.inspectionLoading.value" :title="f.answerError.value || f.inspectionError.value || '该答案不在当前页和班级范围，请返回成绩明细重新选择。'" type="error" :closable="false"><el-button v-if="f.selection.value || f.inspectionError.value" link type="primary" @click="f.retryInspection">重试读取答案</el-button></el-alert>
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
.analysis-summary-row { justify-content: flex-end; }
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
.analysis-card :deep(.el-card__body) { min-width: 0; padding: 16px; }
.student-pagination { justify-content: flex-end; margin-top: 12px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
.analysis-note{font-size:12px;color:#71878f;line-height:1.75}
.analysis-note{margin:12px 0}.analysis-alert{margin:16px 0}
.analysis-card{margin:20px 0;min-width:0}h2{font-size:17px;margin:0;color:#294b47}h3{font-size:14px;margin:0 0 14px}.option-distribution{display:flex;gap:12px;align-items:flex-start;margin:12px 0}.option-distribution :deep(.blocks-view){flex:1}.option-distribution>span{white-space:nowrap}.analysis-link{color:#0f766e;display:inline-flex;padding:6px 0}.inspector-heading{display:flex;align-items:center;justify-content:space-between;gap:20px;margin:16px 0 24px}.inspector-heading p{font-size:13px;color:#71878f}.inspector-comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.inspector-comparison section{background:#f6f9f8;border:1px solid #e0e8e6;border-radius:8px;padding:20px;min-width:0}.inspector-comparison h3{color:#0f766e}.confirmed-grade{margin:24px 0;font-size:14px;line-height:1.9;white-space:pre-wrap}.confirmed-grade b{font-size:22px;color:#0f766e;margin-left:12px}.rubric{white-space:pre-wrap;line-height:1.8}.analysis-inspector{min-width:0}
@media (max-width: 760px) {
  .analysis-header-row { flex-wrap: wrap; }
  .analysis-header-actions { max-width: 100%; flex-wrap: wrap; }
  .analysis-title h1 { font-size: 17px; }
}
</style>
