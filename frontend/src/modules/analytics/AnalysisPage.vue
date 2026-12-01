<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  questionLabels,
  isAnswered,
  type QuestionType,
} from "../../domain/types";
import { useResource } from "../../shared/composables/useResource";
import BarChart from "../../shared/components/BarChart.vue";
import { loadAnalysis } from "./flows";
const labelOf = (type: QuestionType) => questionLabels[type];
const route = useRoute(),
  router = useRouter(),
  resource = useResource(() =>
    loadAnalysis(
      String(route.params.taskId),
      String(route.query.classId || "") || undefined,
    ),
  );
watch(() => [route.params.taskId, route.query.classId], resource.reload);
const classId = computed({
    get: () => String(route.query.classId || ""),
    set: (v) =>
      router.replace({ query: { ...route.query, classId: v || undefined } }),
  }),
  tab = ref("questions");
const analysis = computed(() => resource.data.value?.analysis),
  stats = computed(() => analysis.value?.stats);
const oneDecimal = (value: number | null | undefined) =>
  value == null ? "—" : Number(value.toFixed(1));
function inspect(attemptId: string, questionId?: string) {
  router.push({
    path: `/demo/teacher/tasks/${route.params.taskId}/grading`,
    query: {
      classId: classId.value || undefined,
      attemptId,
      questionId,
      filter: "all",
      mode: "student",
    },
  });
}
function inspectQuestion(questionId: string) {
  router.push({
    path: `/demo/teacher/tasks/${route.params.taskId}/grading`,
    query: {
      classId: classId.value || undefined,
      questionId,
      filter: "all",
      mode: "question",
    },
  });
}
</script>
<template>
  <div class="analysis-page">
    <el-alert
      v-if="resource.error.value"
      type="error"
      :title="resource.error.value"
      ><el-button link @click="resource.reload">重试</el-button></el-alert
    >
    <div class="toolbar">
      <el-select
        v-model="classId"
        clearable
        placeholder="全部班级"
        aria-label="分析班级"
        ><el-option
          v-for="c in resource.data.value?.classes.filter((c) =>
            resource.data.value?.task.classIds.includes(c.id),
          )"
          :key="c.id"
          :label="c.name"
          :value="c.id" /></el-select
      ><span class="spacer" /><span class="muted"
        >统计依据：本机已确认的作答与评分</span
      ><el-button :loading="resource.loading.value" @click="resource.reload"
        >刷新分析</el-button
      >
    </div>
    <el-skeleton
      v-if="resource.loading.value && !analysis"
      :rows="6"
      animated
    /><template v-if="analysis && stats"
      ><div class="metric-grid">
        <div class="metric-card">
          <div class="metric-label">平均得分</div>
          <div class="metric-value" data-testid="analysis-average">
            {{ oneDecimal(stats.average)
            }}<small>/ {{ stats.fullScore }} 分</small>
          </div>
          <div class="metric-note">仅纳入完整已阅 {{ stats.graded }} 份</div>
        </div>
        <div class="metric-card">
          <div class="metric-label">最高 / 最低分</div>
          <div class="metric-value range-score">
            {{ oneDecimal(stats.max) }}<small>/</small
            >{{ oneDecimal(stats.min) }}
          </div>
          <div class="metric-note">未阅试卷不计入成绩</div>
        </div>
        <div class="metric-card">
          <div class="metric-label">已完成批阅</div>
          <div class="metric-value">
            {{ stats.graded }}<small>/ {{ stats.submitted }} 份已提交</small>
          </div>
          <div class="metric-note">
            待阅 {{ stats.pending }} 份 · 应交 {{ stats.expected }} 份
          </div>
        </div>
        <div class="metric-card">
          <div class="metric-label">收卷比例</div>
          <div class="metric-value">
            {{
              stats.expected
                ? Math.round((stats.submitted / stats.expected) * 100)
                : 0
            }}<small>%</small>
          </div>
          <div class="metric-note">
            已交 {{ stats.submitted }} / 应交 {{ stats.expected }} 份
          </div>
        </div>
      </div>
      <div class="two-column chart-row">
        <section class="panel">
          <div class="panel-header">
            <h2>成绩分布</h2>
            <small>已阅 {{ stats.graded }} 份 · 按满分换算</small>
          </div>
          <BarChart
            v-if="stats.graded"
            :labels="analysis.distribution.map((d) => d.label)"
            :values="analysis.distribution.map((d) => d.count)"
            title="完整已阅试卷成绩分布"
          />
          <div v-else class="chart-empty">
            完成至少一份试卷批阅后显示成绩分布。
          </div>
        </section>
        <section class="panel">
          <div class="panel-header">
            <h2>各题得分率</h2>
            <small>每题仅统计已评分答案</small>
          </div>
          <BarChart
            v-if="analysis.questions.some((q) => q.gradedCount)"
            :labels="analysis.questions.map((_, i) => `第${i + 1}题`)"
            :values="
              analysis.questions.map((q) =>
                q.rate == null ? null : Number(q.rate.toFixed(1)),
              )
            "
            percent
            title="各题已评分答案得分率"
            color="#82aa9d"
          />
          <div v-else class="chart-empty">暂无已确认评分的题目。</div>
        </section>
      </div>
      <section class="panel detail-panel">
        <div class="panel-header">
          <h2>从统计回到具体作答</h2>
          <small>点击题目或得分，进入答案核查</small>
        </div>
        <el-tabs v-model="tab"
          ><el-tab-pane label="题目表现" name="questions"
            ><el-table :data="analysis.questions" empty-text="暂无题目数据"
              ><el-table-column label="题目" min-width="300"
                ><template #default="{ row, $index }"
                  ><button
                    class="text-link question-link"
                    @click="inspectQuestion(row.question.id)"
                  >
                    第 {{ $index + 1 }} 题 · {{ row.question.stem }}
                  </button>
                  <div class="table-subtitle">
                    {{ labelOf(row.question.type) }} · 满分
                    {{ row.question.score }} 分
                  </div></template
                ></el-table-column
              ><el-table-column
                label="已评分人数"
                width="110"
                prop="gradedCount"
              /><el-table-column label="平均得分" width="100"
                ><template #default="{ row }">{{
                  oneDecimal(row.average)
                }}</template></el-table-column
              ><el-table-column label="得分率" width="95"
                ><template #default="{ row }">{{
                  row.rate == null ? "—" : `${oneDecimal(row.rate)}%`
                }}</template></el-table-column
              ><el-table-column label="正确率" width="95"
                ><template #default="{ row }">{{
                  row.correctRate == null
                    ? "—"
                    : `${oneDecimal(row.correctRate)}%`
                }}</template></el-table-column
              ><el-table-column
                label="未作答"
                width="80"
                prop="unanswered"
              /><el-table-column label="查看" width="90" fixed="right"
                ><template #default="{ row }"
                  ><el-button
                    link
                    type="primary"
                    @click="inspectQuestion(row.question.id)"
                    >题目作答</el-button
                  ></template
                ></el-table-column
              ></el-table
            >
            <div class="option-distributions">
              <details
                v-for="(row, i) in analysis.questions.filter(
                  (q) => Object.keys(q.optionCounts).length,
                )"
                :key="row.question.id"
              >
                <summary>
                  选择分布 · {{ row.question.stem.slice(0, 36) }}
                </summary>
                <div class="option-counts">
                  <span
                    v-for="(count, option) in row.optionCounts"
                    :key="option"
                    >{{
                      option === "true"
                        ? "正确"
                        : option === "false"
                          ? "错误"
                          : option
                    }}
                    <b>{{ count }}</b> 人</span
                  >
                </div>
              </details>
            </div></el-tab-pane
          ><el-tab-pane label="学生 × 题目明细" name="matrix"
            ><div class="matrix-wrapper">
              <table class="result-matrix">
                <thead>
                  <tr>
                    <th class="student-column">学生</th>
                    <th>总分</th>
                    <th
                      v-for="(q, i) in resource.data.value?.task.paper.items ||
                      []"
                      :key="q.id"
                    >
                      <button @click="inspectQuestion(q.id)" :title="q.stem">
                        第 {{ i + 1 }} 题<small>{{ q.score }} 分</small>
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in analysis.rows" :key="row.student.id">
                    <td class="student-column">
                      <b>{{ row.student.name }}</b
                      ><small>{{ row.student.number }}</small>
                    </td>
                    <td>
                      <button
                        v-if="row.attempt?.status === 'submitted'"
                        @click="inspect(row.attempt.id)"
                      >
                        <span
                          :class="{ 'pending-cell': row.totalScore === null }"
                          >{{
                            row.totalScore === null ? "待阅" : row.totalScore
                          }}</span
                        ></button
                      ><span v-else class="muted">{{
                        row.attempt ? "答题中" : "未提交"
                      }}</span>
                    </td>
                    <td
                      v-for="q in resource.data.value?.task.paper.items || []"
                      :key="q.id"
                    >
                      <button
                        v-if="row.attempt?.status === 'submitted'"
                        @click="inspect(row.attempt.id, q.id)"
                        :title="`${row.student.name} · ${q.stem}`"
                      >
                        <template v-if="resource.data.value"
                          ><span
                            v-if="!isAnswered(row.attempt.answers[q.id])"
                            class="matrix-unanswered"
                            >未作答 · </span
                          ><span
                            :class="{
                              'pending-cell': !resource.data.value.entries.find(
                                (e) =>
                                  e.attempt.id === row.attempt?.id &&
                                  e.question.id === q.id,
                              )?.grade,
                            }"
                            >{{
                              resource.data.value.entries.find(
                                (e) =>
                                  e.attempt.id === row.attempt?.id &&
                                  e.question.id === q.id,
                              )?.grade?.score ?? "待阅"
                            }}</span
                          ></template
                        ></button
                      ><span v-else class="muted">—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div></el-tab-pane
          ></el-tabs
        >
        <p class="screen-note">
          待阅不等于零分。未作答人数以已提交作答为范围；填空与简答展示得分率，不推断长期掌握程度。
        </p>
      </section></template
    >
  </div>
</template>
<style scoped>
.chart-row {
  margin-bottom: 24px;
}
.chart-row .panel {
  padding-bottom: 10px;
}
.chart-row .panel-header h2 {
  font-size: 14px;
}
.chart-empty {
  height: 255px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #9aabb0;
  font-size: 12px;
}
.range-score {
  font-size: 27px;
}
.range-score > small {
  font-size: 20px;
  margin: 0 12px;
}
.question-link {
  text-align: left;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.matrix-wrapper {
  overflow: auto;
  max-width: 100%;
  border: 1px solid #edf1f3;
  border-radius: 5px;
}
.result-matrix {
  border-collapse: separate;
  border-spacing: 0;
  min-width: 100%;
  font-size: 12px;
  text-align: center;
  white-space: nowrap;
}
.result-matrix th {
  background: #f7fafb;
  color: #7e969d;
  font-size: 11px;
  font-weight: 500;
  height: 56px;
  min-width: 92px;
  border-bottom: 1px solid #e6edef;
  padding: 10px 14px;
}
.result-matrix td {
  height: 64px;
  border-bottom: 1px solid #edf2f4;
  padding: 10px 14px;
}
.result-matrix .student-column {
  position: sticky;
  left: 0;
  text-align: left;
  background: #fff;
  min-width: 130px;
  border-right: 1px solid #edf1f3;
  z-index: 1;
}
.result-matrix th.student-column {
  background: #f7fafb;
}
.result-matrix button {
  background: none;
  border: 0;
  color: #0f766e;
  font-size: 11px;
  padding: 5px;
}
.result-matrix small {
  display: block;
  font-size: 9px;
  color: #9baab0;
  margin-top: 5px;
}
.result-matrix b {
  font-weight: 500;
}
.pending-cell {
  color: #b89658;
}
.matrix-cell-label {
  font-size: 10px;
  color: #6c9b8c;
}
.option-distributions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 16px;
}
.option-distributions details {
  font-size: 10px;
  padding: 10px 12px;
  border: 1px solid #edf1f3;
  border-radius: 5px;
  color: #849ba1;
  max-width: 100%;
}
.option-distributions summary {
  cursor: pointer;
}
.option-counts {
  display: flex;
  gap: 18px;
  margin-top: 12px;
}
.option-counts b {
  color: #3d6c64;
  font-size: 12px;
}
</style>
