<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute } from "vue-router";
import PageHeading from "../../../shared/components/PageHeading.vue";
import SubjectSelect from "../../SubjectSelect.vue";
import { resolveReturnTo, withReturnTo } from "../../navigation/return-to";
import { formatBeijing } from "../../tasks/timing";
import LearningNavigation from "../LearningNavigation.vue";
import ScoreBandBars from "../cohort/ScoreBandBars.vue";
import ScoreTrendChart from "../cohort/ScoreTrendChart.vue";
import WeakKnowledgeList from "../cohort/WeakKnowledgeList.vue";
import { flagLabels, knowledgePath, sortStudents } from "../cohort/knowledge";
import { rangeDays } from "./location";
import { useClassAnalysis } from "./flow";

const f = useClassAnalysis();
const route = useRoute();
const sortKey = ref<"rate" | "missing" | "delta" | "name">("rate");
const percent = (value: number | null | undefined) => value === null || value === undefined ? "—" : `${value}%`;
const days = computed(() => rangeDays(f.location.value.from, f.location.value.to));
const students = computed(() => sortStudents(f.data.value?.students ?? [], sortKey.value));
const selected = computed(() => f.data.value?.knowledge.find(node => node.nodeId === f.location.value.pointId && node.nodeType === "point"));
const detail = computed(() => {
  const current = f.data.value?.knowledgeDetail;
  return current?.pointId === f.location.value.pointId ? current : null;
});
const contextualReturn = computed(() => f.location.value.returnTo ? resolveReturnTo(route.query, { to: "/live/teacher/learning/grades", label: "← 返回年级分析" }, route.path) : null);
function studentLink(studentId: string) {
  const scope = f.location.value;
  return withReturnTo({ path: `/live/teacher/learning/students/${studentId}`, query: { subject: scope.subject, from: scope.from, to: scope.to } }, route);
}
function taskLink(taskId: string) {
  return withReturnTo(`/live/teacher/tasks/${taskId}/analysis?classId=${f.location.value.classId}`, route);
}
function onClassChange(classId: string | number | boolean | undefined) {
  if (typeof classId === "string" && classId) void f.chooseClass(classId);
}
</script>
<template>
  <section class="cohort-page class-analysis" data-testid="live-class-analysis">
    <router-link v-if="contextualReturn" :to="contextualReturn.to" class="back-link" data-testid="return-contextual">{{ contextualReturn.label }}</router-link>
    <PageHeading title="学情分析" description="先看全班共性薄弱知识点，再看变化、分层和历次任务。" />
    <LearningNavigation active="classes" />
    <form class="cohort-filters" @submit.prevent="f.search">
      <label>班级
        <el-select :model-value="f.location.value.classId" aria-label="分析班级" @change="onClassChange">
          <el-option v-if="!f.classes.value.length" value="" disabled label="正在读取班级" />
          <el-option v-for="item in f.classes.value" :key="item.id" :value="item.id" :label="`${item.schoolYear} ${item.name}${item.status === 'archived' ? '（已归档）' : ''}`" />
          <el-option v-if="f.location.value.classId && !f.classes.value.some(item => item.id === f.location.value.classId)" :value="f.location.value.classId" :label="f.data.value?.classroom.name || '当前班级'" />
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
      <div v-if="f.isAdmin.value" class="archive-toggle">
        <el-checkbox v-model="f.form.includeArchived" aria-label="包含已归档班级">包含已归档班级</el-checkbox>
      </div>
      <div class="filter-actions">
        <el-button native-type="submit" type="primary" :loading="f.loading.value">查询</el-button>
        <el-button :loading="f.loading.value" @click="f.load">刷新</el-button>
      </div>
    </form>
    <p v-if="f.location.value.subject" class="range-note">{{ f.location.value.subject }} · {{ days.fromDay }} 至 {{ days.toDay }}。只统计正式评分，待阅不记为 0 分。</p>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" />
    <el-skeleton v-if="f.loading.value && !f.data.value" :rows="6" animated />
    <template v-if="f.data.value">
      <p class="as-of">统计时间 {{ formatBeijing(f.data.value.asOf) }} · {{ f.data.value.classroom.name }} · 在班 {{ f.data.value.classroom.studentCount }} 人</p>
      <div class="summary-grid" data-testid="class-summary">
        <article><span>任务</span><strong>{{ f.data.value.coverage.taskCount }}</strong></article>
        <article><span>已交 / 应交</span><strong>{{ f.data.value.coverage.submitted }}/{{ f.data.value.coverage.assigned }}</strong></article>
        <article><span>已阅</span><strong>{{ f.data.value.coverage.graded }}</strong></article>
        <article><span>待阅</span><strong>{{ f.data.value.coverage.pending }}</strong></article>
        <article><span>提交率</span><strong>{{ percent(f.data.value.coverage.averageSubmissionRate) }}</strong></article>
        <article><span>班级均分</span><strong>{{ percent(f.data.value.coverage.averageScoreRate) }}</strong></article>
      </div>

      <section class="cohort-block" data-testid="class-weak-knowledge">
        <h2>全班共性薄弱知识点</h2>
        <p class="block-note">按得分率从低到高排列。点一个知识点可查看相关题目和得分较低的学生。</p>
        <WeakKnowledgeList
          :nodes="f.data.value.knowledge"
          :view="f.location.value.knowledgeView"
          :unclassified-count="f.data.value.knowledgeCoverage.unclassifiedAnswers"
          :selected-id="f.location.value.pointId"
          @update:view="f.setView"
          @select="f.selectPoint"
        />
        <div v-if="detail && selected" class="point-detail" data-testid="class-point-detail">
          <h3>{{ selected.name }}</h3>
          <p v-if="knowledgePath(f.data.value.knowledge, selected)">{{ knowledgePath(f.data.value.knowledge, selected) }}</p>
          <div class="detail-grid">
            <div>
              <h4>相关题目</h4>
              <ul v-if="detail.questions.length">
                <li v-for="question in detail.questions" :key="question.paperItemId"><span>第 {{ question.order }} 题 {{ question.stem || "（无题干）" }}</span><b>{{ percent(question.rate) }}</b><small>已评 {{ question.answerCount }} · 失分 {{ question.missCount }}</small></li>
              </ul>
              <p v-else>此知识点暂无已评作答。</p>
            </div>
            <div>
              <h4>得分较低的学生</h4>
              <ul v-if="detail.students.length">
                <li v-for="student in detail.students" :key="student.studentId"><router-link :to="studentLink(student.studentId)">{{ student.name }}</router-link><b>{{ percent(student.rate) }}</b><small>已评 {{ student.answerCount }}</small></li>
              </ul>
              <p v-else>暂无学生明细。</p>
            </div>
          </div>
        </div>
      </section>

      <section class="cohort-block" data-testid="class-trend">
        <h2>班级变化趋势与分数段分布</h2>
        <div class="trend-layout">
          <div>
            <ScoreTrendChart v-if="f.data.value.tasks.length" :items="f.data.value.tasks" />
            <p v-else>此范围暂无已发布任务。</p>
          </div>
          <ScoreBandBars :bands="f.data.value.coverage.scoreBands" />
        </div>
        <p class="block-note">折线是每次任务的已阅均分。分数段按学生个人均分统计，没有完整已阅成绩的学生不进入分数段。</p>
      </section>

      <section class="cohort-block" data-testid="class-students">
        <div class="block-heading">
          <h2>学生分层与需关注名单</h2>
          <div class="view-switch" role="group" aria-label="学生排序">
            <button type="button" :aria-pressed="sortKey === 'rate'" @click="sortKey = 'rate'">均分</button>
            <button type="button" :aria-pressed="sortKey === 'missing'" @click="sortKey = 'missing'">缺交</button>
            <button type="button" :aria-pressed="sortKey === 'delta'" @click="sortKey = 'delta'">变化</button>
            <button type="button" :aria-pressed="sortKey === 'name'" @click="sortKey = 'name'">姓名</button>
          </div>
        </div>
        <ul class="person-list">
          <li v-for="student in students" :key="student.studentId" class="person-card">
            <router-link class="person-name" :to="studentLink(student.studentId)">{{ student.name }}</router-link>
            <span><small>学号</small>{{ student.number }}</span>
            <span><small>均分</small>{{ percent(student.averageScoreRate) }}</span>
            <span><small>已阅</small>{{ student.gradedTaskCount }}</span>
            <span><small>未交</small>{{ student.unsubmittedCount }}</span>
            <span><small>变化</small>{{ student.delta === null ? "—" : `${student.delta > 0 ? "+" : ""}${student.delta}` }}</span>
            <span class="flags"><i v-for="flag in student.flags" :key="flag">{{ flagLabels[flag] }}</i></span>
          </li>
        </ul>
      </section>

      <section class="cohort-block" data-testid="class-tasks">
        <h2>班级历次任务明细</h2>
        <ul class="task-list">
          <li v-for="task in f.data.value.tasks" :key="task.taskId">
            <router-link :to="taskLink(task.taskId)">{{ task.title }}</router-link>
            <span>{{ formatBeijing(task.publishedAt) }}</span>
            <span>得分率 {{ percent(task.averageScoreRate) }}</span>
            <span>提交率 {{ percent(task.submissionRate) }}</span>
            <span>已阅 {{ task.gradedCount }}/{{ task.assignedCount }}</span>
          </li>
          <li v-if="!f.data.value.tasks.length" class="task-empty">此范围没有分配给该班的任务。</li>
        </ul>
      </section>
    </template>
  </section>
</template>
<style scoped>
.cohort-page { min-width: 0; max-width: 100%; }
.back-link { display: inline-block; margin-bottom: 12px; color: #0f766e; }
.cohort-filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr)); gap: 12px; align-items: end; min-width: 0; margin-bottom: 12px; }
.cohort-filters > label { display: grid; gap: 4px; min-width: 0; color: #365955; font-size: 13px; }
.cohort-filters :deep(.el-date-editor), .cohort-filters :deep(.el-select) { width: 100%; max-width: 100%; min-width: 0; }
.cohort-filters .archive-toggle { display: flex; flex-flow: row nowrap; align-items: center; gap: 8px; min-height: 32px; width: max-content; max-width: 100%; justify-self: start; align-self: end; }
.cohort-filters .archive-toggle :deep(.el-checkbox) { display: inline-flex; flex-flow: row nowrap; align-items: center; gap: 0; height: 32px; margin: 0; white-space: nowrap; }
.cohort-filters .archive-toggle :deep(.el-checkbox__label) { line-height: 32px; padding-left: 8px; }
.filter-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.range-note, .block-note, .as-of { color: #5d7478; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr)); gap: 8px; margin: 12px 0; }
.summary-grid article { min-width: 0; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; background: #f7fbfa; }
.summary-grid span { display: block; color: #6b8286; font-size: 12px; }
.summary-grid strong { font-size: 20px; color: #134e4a; overflow-wrap: anywhere; }
.cohort-block { min-width: 0; margin-top: 22px; }
.cohort-block h2 { margin: 0 0 6px; font-size: 18px; color: #134e4a; }
.block-heading { display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; align-items: center; }
.view-switch { display: flex; flex-wrap: wrap; gap: 6px; }
.view-switch button { min-height: 32px; border: 1px solid #d5e3e0; background: #fff; border-radius: 999px; padding: 0 10px; }
.view-switch button[aria-pressed="true"] { background: #0f766e; color: #fff; border-color: #0f766e; }
.trend-layout { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 16px; min-width: 0; }
.point-detail, .person-card, .task-list li { min-width: 0; overflow-wrap: anywhere; }
.point-detail { margin-top: 12px; padding: 12px; border: 1px solid #d7e6e2; border-radius: 12px; background: #f8fbfa; }
.detail-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 12px; }
.detail-grid ul, .person-list, .task-list { list-style: none; margin: 0; padding: 0; }
.detail-grid li, .task-list li { display: grid; gap: 2px 12px; padding: 8px 0; border-bottom: 1px solid #e6efed; }
.person-list { display: grid; gap: 8px; }
.person-card { display: grid; grid-template-columns: minmax(0, 1.4fr) repeat(5, minmax(0, .8fr)) minmax(0, 1.2fr); gap: 6px 10px; align-items: center; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; }
.person-card small { display: block; color: #6b8286; font-size: 11px; }
.person-name { font-weight: 700; color: #0f766e; overflow-wrap: anywhere; }
.flags { display: flex; flex-wrap: wrap; gap: 4px; }
.flags i { font-style: normal; font-size: 12px; color: #9f1239; background: #fff1f2; border-radius: 999px; padding: 1px 6px; }
.task-list li { grid-template-columns: minmax(0, 1.6fr) repeat(4, minmax(0, .8fr)); align-items: center; }
.task-list a { color: #0f766e; font-weight: 650; overflow-wrap: anywhere; }
@media (max-width: 1023px) {
  .trend-layout, .person-card, .task-list li { grid-template-columns: 1fr 1fr; }
  .person-name, .task-list a { grid-column: 1 / -1; }
}
@media (max-width: 767px) {
  .cohort-page { padding-bottom: 24px; }
  .person-card, .task-list li, .trend-layout { grid-template-columns: 1fr; }
}
</style>
