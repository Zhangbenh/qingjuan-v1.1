<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import PageHeading from "../../../shared/components/PageHeading.vue";
import SubjectSelect from "../../SubjectSelect.vue";
import { withReturnTo } from "../../navigation/return-to";
import { formatBeijing } from "../../tasks/timing";
import LearningNavigation from "../LearningNavigation.vue";
import ScoreBandBars from "../cohort/ScoreBandBars.vue";
import WeakKnowledgeList from "../cohort/WeakKnowledgeList.vue";
import { rangeDays } from "./location";
import { useGradeAnalysis } from "./flow";

const f = useGradeAnalysis();
const route = useRoute();
const location = computed(() => f.location());
const days = computed(() => rangeDays(location.value.from, location.value.to));
const years = computed(() => {
  const found = f.data.value?.options.schoolYears ?? [];
  return found.includes(f.form.schoolYear) || !f.form.schoolYear ? found : [f.form.schoolYear, ...found];
});
const grades = computed(() => f.data.value?.options.gradesByYear[f.form.schoolYear] ?? (f.form.gradeLevel ? [f.form.gradeLevel] : []));
const percent = (value: number | null | undefined) => value === null || value === undefined ? "—" : `${value}%`;
const signed = (value: number | null) => value === null ? "—" : `${value > 0 ? "+" : ""}${value}`;
function classLink(classId: string) {
  const scope = location.value;
  return withReturnTo({ path: `/live/teacher/learning/classes/${classId}`, query: { subject: scope.subject, from: scope.from, to: scope.to } }, route);
}
</script>
<template>
  <section class="cohort-page grade-analysis" data-testid="live-grade-analysis">
    <PageHeading title="学情分析" description="先看年级共性薄弱知识点，再看班级对比和任务覆盖。" />
    <LearningNavigation active="grades" />
    <form class="cohort-filters" @submit.prevent="f.search">
      <label>学年
        <el-select v-model="f.form.schoolYear" aria-label="分析学年">
          <el-option v-if="!years.length" :value="f.form.schoolYear" :label="f.form.schoolYear || '正在读取学年'" />
          <el-option v-for="year in years" :key="year" :value="year" :label="year" />
        </el-select>
      </label>
      <label>年级
        <el-select v-model="f.form.gradeLevel" aria-label="分析年级">
          <el-option v-if="!grades.length" :value="0" disabled label="正在读取年级" />
          <el-option v-for="grade in grades" :key="grade" :value="grade" :label="`${grade} 年级`" />
        </el-select>
      </label>
      <label class="subject-label">学科
        <SubjectSelect v-model="f.form.subject" mode="entry" aria-label="分析学科" />
      </label>
      <label>开始日期
        <el-date-picker v-model="f.form.fromDay" aria-label="分析开始日期" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" />
      </label>
      <label>结束日期
        <el-date-picker v-model="f.form.toDay" aria-label="分析结束日期" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" />
      </label>
      <div class="archive-toggle">
        <el-checkbox v-model="f.form.commonPapersOnly" aria-label="仅对比同卷任务">仅对比同卷任务</el-checkbox>
      </div>
      <div class="filter-actions">
        <el-button native-type="submit" type="primary" :loading="f.loading.value">查询</el-button>
        <el-button :loading="f.loading.value" @click="f.load">刷新</el-button>
      </div>
    </form>
    <p v-if="location.subject" class="range-note">{{ location.schoolYear }} · {{ location.gradeLevel || "年级待定" }} 年级 · {{ location.subject }} · {{ days.fromDay }} 至 {{ days.toDay }}。只统计正式评分，待阅不记为 0 分。未任教班级只显示班级汇总。</p>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" />
    <el-skeleton v-if="f.loading.value && !f.data.value" :rows="6" animated />
    <template v-if="f.data.value">
      <p class="coverage-banner" data-testid="grade-coverage">{{ f.data.value.coverage.summary }}</p>
      <p class="as-of">统计时间 {{ formatBeijing(f.data.value.asOf) }}</p>
      <div class="summary-grid" data-testid="grade-summary">
        <article><span>覆盖班级</span><strong>{{ f.data.value.coverage.classes.length }}</strong></article>
        <article><span>已阅任务</span><strong>{{ f.data.value.coverage.gradedTaskCount }}</strong></article>
        <article><span>已阅答卷</span><strong>{{ f.data.value.coverage.gradedSubmissionCount }}</strong></article>
        <article><span>{{ f.data.value.scope.commonPapersOnly ? "共同试卷" : "任务" }}</span><strong>{{ f.data.value.scope.commonPapersOnly ? f.data.value.coverage.commonPaperCount : f.data.value.coverage.taskCount }}</strong></article>
        <article><span>提交率</span><strong>{{ percent(f.data.value.coverage.averageSubmissionRate) }}</strong></article>
        <article><span>年级均分</span><strong>{{ percent(f.data.value.coverage.averageScoreRate) }}</strong></article>
      </div>

      <section class="cohort-block" data-testid="grade-weak-knowledge">
        <h2>年级共性薄弱知识点</h2>
        <p class="block-note">按年级得分率从低到高排列。全年级共性薄弱和个别班偏弱会分开标出，每条下面是各班得分率。</p>
        <WeakKnowledgeList :nodes="f.data.value.knowledge" :view="location.knowledgeView" :unclassified-count="f.data.value.knowledgeCoverage.unclassifiedAnswers" @update:view="f.setView" @select="() => undefined" />
      </section>

      <section class="cohort-block" data-testid="grade-classes">
        <h2>同年级班级横向对比</h2>
        <p class="block-note">年级均分是各班均分的等权平均。任教班级可以进入班级分析；其他班级只保留汇总，不能打开学生名单。</p>
        <ul class="class-list">
          <li v-for="row in f.data.value.classes" :key="row.classId" class="class-card">
            <router-link v-if="row.canViewClassAnalysis" class="class-name" :to="classLink(row.classId)">{{ row.className }}</router-link>
            <span v-else class="class-name plain">{{ row.className }}</span>
            <span><small>在班</small>{{ row.activeStudentCount }}</span>
            <span><small>均分</small>{{ percent(row.averageScoreRate) }}</span>
            <span><small>相对年级</small>{{ signed(row.deltaFromGrade) }}</span>
            <span><small>提交率</small>{{ percent(row.submissionRate) }}</span>
            <span><small>高分率</small>{{ percent(row.highScoreRate) }}</span>
            <span><small>需关注</small>{{ row.attentionCount }}</span>
            <ScoreBandBars :bands="row.scoreBands" />
          </li>
          <li v-if="!f.data.value.classes.length" class="task-empty">这个学年和年级没有在用班级。</li>
        </ul>
      </section>

      <section class="cohort-block" data-testid="grade-tasks">
        <h2>年级任务覆盖明细</h2>
        <p class="block-note">这里列出当前统计实际计入的任务。打开「仅对比同卷任务」后，可以核对哪些试卷被多个班共同完成。</p>
        <ul class="task-list">
          <li v-for="task in f.data.value.tasks" :key="task.taskId">
            <strong>{{ task.title }}</strong>
            <span>{{ task.paperTitle }}</span>
            <span>{{ formatBeijing(task.publishedAt) }}</span>
            <span>完成班级 {{ task.gradedClassCount }}/{{ task.classCount }}</span>
            <span>得分率 {{ percent(task.averageScoreRate) }}</span>
          </li>
          <li v-if="!f.data.value.tasks.length" class="task-empty">此范围没有计入的任务。</li>
        </ul>
      </section>
    </template>
  </section>
</template>
<style scoped>
.cohort-page { min-width: 0; max-width: 100%; }
.cohort-filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr)); gap: 12px; align-items: end; min-width: 0; margin-bottom: 12px; }
.cohort-filters > label { display: grid; gap: 4px; min-width: 0; color: #365955; font-size: 13px; }
.cohort-filters :deep(.el-date-editor), .cohort-filters :deep(.el-select) { width: 100%; max-width: 100%; min-width: 0; }
.cohort-filters .archive-toggle { display: flex; flex-flow: row nowrap; align-items: center; gap: 8px; min-height: 32px; width: max-content; max-width: 100%; justify-self: start; align-self: end; }
.cohort-filters .archive-toggle :deep(.el-checkbox) { display: inline-flex; flex-flow: row nowrap; align-items: center; gap: 0; height: 32px; margin: 0; white-space: nowrap; }
.cohort-filters .archive-toggle :deep(.el-checkbox__label) { line-height: 32px; padding-left: 8px; }
.filter-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.range-note, .block-note, .as-of, .coverage-banner { color: #5d7478; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.coverage-banner { margin: 0; padding: 10px 12px; border: 1px solid #d7e6e2; border-radius: 10px; background: #f4faf8; color: #134e4a; }
.summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr)); gap: 8px; margin: 12px 0; }
.summary-grid article { min-width: 0; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; background: #f7fbfa; }
.summary-grid span { display: block; color: #6b8286; font-size: 12px; }
.summary-grid strong { font-size: 20px; color: #134e4a; overflow-wrap: anywhere; }
.cohort-block { min-width: 0; margin-top: 22px; }
.cohort-block h2 { margin: 0 0 6px; font-size: 18px; color: #134e4a; }
.class-list, .task-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.class-card, .task-list li { min-width: 0; overflow-wrap: anywhere; }
.class-card { display: grid; grid-template-columns: minmax(0, 1.4fr) repeat(6, minmax(0, .7fr)); gap: 8px 10px; align-items: center; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; }
.class-card :deep(.score-bands) { grid-column: 1 / -1; min-width: 0; }
.class-name { font-weight: 700; overflow-wrap: anywhere; }
a.class-name { color: #0f766e; }
.class-name.plain { color: #134e4a; }
.class-card small { display: block; color: #6b8286; font-size: 11px; }
.task-list li { display: grid; grid-template-columns: minmax(0, 1.8fr) repeat(4, minmax(0, .8fr)); gap: 4px 12px; align-items: center; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; }
.task-list strong { color: #134e4a; overflow-wrap: anywhere; }
.task-empty { color: #5d7478; }
@media (max-width: 1023px) {
  .class-card, .task-list li { grid-template-columns: 1fr 1fr; }
  .class-name, .task-list strong { grid-column: 1 / -1; }
}
@media (max-width: 767px) {
  .cohort-page { padding-bottom: 24px; }
  .class-card, .task-list li { grid-template-columns: 1fr; }
}
</style>
