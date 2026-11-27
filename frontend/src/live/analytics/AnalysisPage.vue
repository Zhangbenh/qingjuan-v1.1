<script setup lang="ts">
import { computed, ref } from "vue";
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
import { useAnalytics } from "./flow";
import { cellLabel, stemSummary } from "./model";
import type { QuestionAnalysis, ResultRow } from "./types";
const f = useAnalytics();
const session = useLiveSession();
const { task, availability } = useTaskContext();
const detailsOpen = ref(false);
const showingInspector = computed(() => f.location.value.view === "matrix" && !!f.location.value.answerId);
const groupLabel = computed(() => { const count = f.task.value?.questions.length ?? 0, start = (f.questionPage.value - 1) * 20 + 1; return `第${start}—${Math.min(start + 19, count)}题 / 共${count}题`; });
function expanded(row: QuestionAnalysis, rows: QuestionAnalysis[]) { if (rows.includes(row) && ["single", "multiple"].includes(row.questionType)) void f.loadPaper(); }
const cellFor = (row: ResultRow, id: string) => row.cells.find(cell => cell.paperItemId === id)!;
const optionsFor = (id: string) => f.paper.value?.items.find(item => item.paperItemId === id)?.content.options ?? [];
const percent = (value: number | null) => value === null ? "—" : `${value}%`;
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
        <div class="section-heading"><div><h2>逐题表现</h2><p>每题按本题正式评分计算，显示有效人数；客观题满分率表示已评分答案中获满分的比例。</p></div></div>
        <div class="question-group"><strong>{{ groupLabel }}</strong><el-pagination :current-page="f.questionPage.value" :page-size="20" :total="f.task.value?.questions.length ?? 0" layout="prev, pager, next" aria-label="题目分组" @current-change="(page: number) => f.navigate({ questionPage: page })" /></div>
        <BarChart :labels="f.visibleQuestions.value.map(question => `第${question.order}题`)" :values="f.visibleQuestions.value.map(question => question.rate)" percent title="各题得分率" />
        <el-table :data="f.visibleQuestions.value" row-key="paperItemId" empty-text="暂无题目数据" @expand-change="expanded">
          <el-table-column type="expand" width="42"><template #default="{ row }"><div class="question-expanded"><h3>第{{ row.order }}题 · 冻结题面</h3><BlocksView :blocks="row.stem" lazy-images /><template v-if="Object.keys(row.optionCounts).length"><h3>选项人数（全部已交答案）</h3><p class="analysis-note">多选分别计入每个选项，总和可能超过已交人数。</p><el-alert v-if="f.paperError.value" :title="f.paperError.value" type="error" :closable="false"><el-button link type="primary" @click="f.loadPaper">重试读取选项</el-button></el-alert><div v-loading="f.paperLoading.value"><div v-for="(count, id) in row.optionCounts" :key="id" class="option-distribution"><strong>{{ row.questionType === 'judge' ? id === 'true' ? '正确' : '错误' : id }}</strong><BlocksView v-if="optionsFor(row.paperItemId).find(option => option.id === id)" :blocks="optionsFor(row.paperItemId).find(option => option.id === id)!.content" lazy-images /><span>{{ count }}人</span></div></div></template><router-link :to="f.gradingTarget(row)" class="analysis-link">查看本题答卷 →</router-link></div></template></el-table-column>
          <el-table-column label="题目" min-width="210"><template #default="{ row }"><strong>第{{ row.order }}题 · {{ questionLabels[row.questionType as keyof typeof questionLabels] }}</strong><p class="stem-summary">{{ stemSummary(row.stem) }}</p></template></el-table-column>
          <el-table-column prop="fullScore" label="满分" width="75" /><el-table-column prop="gradedCount" label="已评分人数" width="105" />
          <el-table-column label="平均分" width="85"><template #default="{ row }">{{ row.average ?? '—' }}</template></el-table-column><el-table-column label="得分率" width="90"><template #default="{ row }">{{ percent(row.rate) }}</template></el-table-column><el-table-column label="客观题满分率" width="120"><template #default="{ row }">{{ percent(row.correctRate) }}</template></el-table-column><el-table-column prop="unanswered" label="未作答人数" width="105" /><el-table-column label="核查" width="110"><template #default="{ row }"><router-link :to="f.gradingTarget(row)" class="analysis-link">本题答卷</router-link></template></el-table-column>
        </el-table>
      </el-card>
    </template>
    <el-card v-if="f.location.value.view === 'matrix' && f.results.value" shadow="never" class="analysis-card matrix-card" data-testid="live-analysis-matrix">
      <div class="section-heading"><div><h2>学生 × 题目成绩矩阵</h2><p>总分仅在整卷完整已阅后显示。点击已交答案先只读核查，需要改分时再进入阅卷。</p></div></div>
      <div class="question-group"><strong>{{ groupLabel }}</strong><el-pagination :current-page="f.questionPage.value" :page-size="20" :total="f.results.value.questions.length" layout="prev, pager, next" aria-label="题目分组" @current-change="(page: number) => f.navigate({ questionPage: page })" /></div>
      <el-table :data="f.results.value.items" :height="560" border row-key="taskStudentId" empty-text="该范围暂无固定接收学生" class="result-table">
        <el-table-column label="学生（发布快照）" width="160" fixed="left"><template #default="{ row }"><strong>{{ row.student.name }}</strong><p class="student-secondary">{{ row.student.number }} · {{ row.student.className }}</p></template></el-table-column>
        <el-table-column label="状态" width="105" fixed="left"><template #default="{ row }"><span>{{ answerLabels[row.answerStatus as keyof typeof answerLabels] }}</span><p class="student-secondary">{{ gradingLabels[row.gradingStatus as keyof typeof gradingLabels] }}</p></template></el-table-column>
        <el-table-column label="总分" width="85" fixed="left"><template #default="{ row }"><b>{{ row.totalScore !== null ? row.totalScore : row.answerStatus === 'submitted' ? '待阅' : '—' }}</b></template></el-table-column>
        <el-table-column v-for="column in f.visibleColumns.value" :key="column.paperItemId" :label="`第${column.order}题 / ${column.fullScore}分`" width="132" align="center"><template #default="{ row }"><button v-if="cellFor(row,column.paperItemId).answerId" class="result-cell" :class="{ 'cell-pending':cellFor(row,column.paperItemId).gradingState === 'pending', 'cell-zero':cellFor(row,column.paperItemId).score === 0 }" :aria-label="`${row.student.name} 第${column.order}题 ${cellLabel(cellFor(row,column.paperItemId))}`" @click="f.openAnswer(row, cellFor(row,column.paperItemId))">{{ cellLabel(cellFor(row,column.paperItemId)) }}</button><span v-else class="not-submitted">尚未提交</span></template></el-table-column>
      </el-table>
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
        <el-alert v-if="f.answerError.value || !f.selection.value && !f.loading.value" :title="f.answerError.value || '该答案不在当前页和班级范围，请返回矩阵重新选择。'" type="error" :closable="false"><el-button v-if="f.selection.value" link type="primary" @click="f.inspect">重试读取答案</el-button></el-alert>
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
.analysis-note,.section-heading p,.student-secondary,.stem-summary{font-size:12px;color:#71878f;line-height:1.75}
.analysis-note{margin:12px 0}.analysis-alert{margin:16px 0}
.analysis-card{margin:20px 0;min-width:0}.section-heading{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}h2{font-size:17px;margin:0;color:#294b47}h3{font-size:14px;margin:0 0 14px}.section-heading p{margin:8px 0}.score-metrics{display:flex;gap:22px;font-size:13px;color:#71878f}.score-metrics b{font-size:22px;color:#315c57;margin-left:7px}.question-group{display:flex;justify-content:space-between;align-items:center;gap:16px;margin:16px 0;flex-wrap:wrap;font-size:13px}.question-expanded{padding:20px 32px;background:#f8faf9}.option-distribution{display:flex;gap:12px;align-items:flex-start;margin:12px 0}.option-distribution :deep(.blocks-view){flex:1}.option-distribution>span{white-space:nowrap}.analysis-link{color:#0f766e;display:inline-flex;padding:6px 0}.stem-summary{margin:6px 0 0;overflow-wrap:anywhere}.student-secondary{margin:6px 0 0;overflow-wrap:anywhere}.result-cell{background:transparent;border:1px solid transparent;border-radius:4px;color:#0f766e;cursor:pointer;padding:8px 5px;font-size:13px;white-space:normal;line-height:1.6}.result-cell:hover{border-color:#a1c7c2;background:#edf7f4}.result-cell:focus-visible{outline:2px solid #0f766e;outline-offset:2px}.result-cell.cell-pending{color:#a16207}.result-cell.cell-zero{font-weight:600}.not-submitted{color:#9aa8ab;font-size:12px}.student-pagination{justify-content:flex-end;margin-top:20px;max-width:100%;overflow-x:auto;padding-bottom:5px}.result-table{width:100%;max-width:100%}.matrix-card:deep(.el-card__body){min-width:0}.inspector-heading{display:flex;align-items:center;justify-content:space-between;gap:20px;margin:16px 0 24px}.inspector-heading p{font-size:13px;color:#71878f}.inspector-comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.inspector-comparison section{background:#f6f9f8;border:1px solid #e0e8e6;border-radius:8px;padding:20px;min-width:0}.inspector-comparison h3{color:#0f766e}.confirmed-grade{margin:24px 0;font-size:14px;line-height:1.9;white-space:pre-wrap}.confirmed-grade b{font-size:22px;color:#0f766e;margin-left:12px}.rubric{white-space:pre-wrap;line-height:1.8}.analysis-inspector{min-width:0}@media(max-width:1280px){.score-metrics{gap:16px}}
@media (max-width: 760px) {
  .analysis-header-row { flex-wrap: wrap; }
  .analysis-header-actions { max-width: 100%; flex-wrap: wrap; }
  .analysis-title h1 { font-size: 17px; }
}
</style>
