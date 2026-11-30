<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { answerLabels, gradingLabels } from "../tasks/model";
import { cellLabel } from "./model";
import type { ResultCell, ResultRow, TaskResultsPage } from "./types";

const props = defineProps<{ results: TaskResultsPage; selectedQuestionId?: string }>();
const emit = defineEmits<{ inspect: [row: ResultRow, cell: ResultCell] }>();
const studentWidth = 150;
const minCellWidth = 11;
const maxCellWidth = 30;
const overscan = 8;
const legend = [
  { tone: "zero", label: "0%" },
  { tone: "low", label: "<60%" },
  { tone: "mid", label: "60–<80%" },
  { tone: "high", label: "80–<100%" },
  { tone: "full", label: "100%" },
  { tone: "pending", label: "待阅" },
  { tone: "empty", label: "未交" },
];
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 2 });
const scroller = ref<HTMLElement>();
const viewportWidth = ref(0);
const scrollLeft = ref(0);
const questionCount = computed(() => props.results.questions.length);
const plotWidth = computed(() => Math.max(0, viewportWidth.value - studentWidth));
const cellWidth = computed(() => Math.max(minCellWidth, Math.min(maxCellWidth, Math.floor(plotWidth.value / Math.max(questionCount.value, 1)))));
const first = computed(() => Math.max(0, Math.floor(scrollLeft.value / cellWidth.value) - overscan));
const end = computed(() => Math.min(questionCount.value, Math.ceil((scrollLeft.value + plotWidth.value) / cellWidth.value) + overscan));
const visibleQuestions = computed(() => props.results.questions.slice(first.value, end.value));
const beforeWidth = computed(() => first.value * cellWidth.value);
const afterWidth = computed(() => (questionCount.value - end.value) * cellWidth.value);
const tableWidth = computed(() => studentWidth + questionCount.value * cellWidth.value);
const visibleRows = computed(() => props.results.items.map(row => ({
  row,
  status: row.answerStatus === "submitted" ? gradingLabels[row.gradingStatus] : answerLabels[row.answerStatus],
  cells: visibleQuestions.value.map((question, index) => {
    const cell = row.cells[first.value + index]!;
    const rate = cell.score !== null && question.fullScore > 0 ? cell.score / question.fullScore : undefined;
    const state = cellLabel(cell);
    return {
      cell,
      question,
      rate,
      tone: scoreTone(cell, rate),
      label: `${row.student.name} 第${question.order}题 ${state}`,
      title: cell.score === null ? state : `${cell.score} / ${question.fullScore}分${rate === undefined ? "" : ` · ${percent.format(rate)}`}${cell.answerState === "unanswered" ? " · 未作答" : ""}`,
    };
  }),
})));

function scoreTone(cell: ResultCell, rate: number | undefined) {
  if (!cell.answerId) return "score-empty";
  if (cell.gradingState === "pending") return "score-pending";
  if (cell.score === 0) return "score-zero";
  if (rate === undefined || rate >= 1) return "score-full";
  if (rate >= 0.8) return "score-partial score-high";
  return rate >= 0.6 ? "score-partial score-mid" : "score-partial score-low";
}

function measure() {
  if (!scroller.value) return;
  viewportWidth.value = scroller.value.clientWidth;
  scrollLeft.value = scroller.value.scrollLeft;
}

watch(scroller, (element, _, onCleanup) => {
  if (!element) return;
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(element);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

watch([() => props.selectedQuestionId, plotWidth], ([id, width]) => {
  const element = scroller.value;
  if (!id || !width || !element) return;
  const index = props.results.questions.findIndex(question => question.paperItemId === id);
  if (index < 0) return;
  const left = index * cellWidth.value;
  if (left < element.scrollLeft || left + cellWidth.value > element.scrollLeft + width) {
    element.scrollLeft = left - (width - cellWidth.value) / 2;
    measure();
  }
}, { flush: "post" });
</script>

<template>
  <section class="matrix-details" aria-labelledby="matrix-details-title" data-testid="live-analysis-matrix">
    <header class="matrix-toolbar">
      <h2 id="matrix-details-title">成绩明细</h2>
      <ul class="matrix-legend" aria-label="成绩标记">
        <li v-for="{ tone, label } in legend" :key="tone">
          <i :class="`score-${tone}`" aria-hidden="true" />{{ label }}
        </li>
      </ul>
      <span v-if="questionCount" class="matrix-count">共 {{ questionCount }} 题</span>
    </header>
    <el-empty v-if="!results.items.length" description="该范围暂无固定接收学生" :image-size="52" />
    <div v-else ref="scroller" class="matrix-scroll" data-testid="matrix-scroll" tabindex="0" aria-label="逐题得分率矩阵" @scroll.passive="measure">
      <table class="matrix-grid" :style="{ width: `${tableWidth}px` }" :aria-colcount="questionCount + 1">
        <colgroup>
          <col :style="{ width: `${studentWidth}px` }" />
          <col v-if="beforeWidth" :style="{ width: `${beforeWidth}px` }" />
          <col v-for="question in visibleQuestions" :key="question.paperItemId" :style="{ width: `${cellWidth}px` }" />
          <col v-if="afterWidth" :style="{ width: `${afterWidth}px` }" />
        </colgroup>
        <thead>
          <tr>
            <th class="matrix-student" scope="col" aria-colindex="1">学生 <span>总分 / 状态</span></th>
            <th v-if="beforeWidth" aria-hidden="true" />
            <th v-for="(question, index) in visibleQuestions" :key="question.paperItemId" scope="col"
              :aria-colindex="first + index + 2" :aria-label="`第${question.order}题`" :title="`第${question.order}题 · 满分 ${question.fullScore}分`"
              :class="{ 'matrix-decade': question.order > 1 && question.order % 10 === 1 }">
              <span v-if="cellWidth >= 22 || question.order === 1 || question.order % 5 === 0 || question.order === questionCount && questionCount % 5 >= 2"
                class="matrix-question-tick">{{ question.order }}</span>
            </th>
            <th v-if="afterWidth" aria-hidden="true" />
          </tr>
        </thead>
        <tbody>
          <tr v-for="{ row, status, cells } in visibleRows" :key="row.taskStudentId">
            <th class="matrix-student" scope="row" aria-colindex="1">
              <div class="matrix-identity">
                <div class="matrix-student-label" :title="`${row.student.name} · ${row.student.className} · ${row.student.number}`">
                  <strong>{{ row.student.name }}</strong>
                  <small>{{ row.student.className }} · {{ row.student.number }}</small>
                </div>
                <strong v-if="row.totalScore !== null" class="matrix-total" :title="`总分 ${row.totalScore}分`">{{ row.totalScore }}分</strong>
                <span v-else class="matrix-status" :class="`status-${row.gradingStatus}`">{{ status }}</span>
              </div>
            </th>
            <td v-if="beforeWidth" aria-hidden="true" />
            <td v-for="({ cell, question, rate, tone, label, title }, index) in cells" :key="question.paperItemId"
              :aria-colindex="first + index + 2" :class="{ 'matrix-decade': question.order > 1 && question.order % 10 === 1 }">
              <button v-if="cell.answerId" type="button" class="result-cell" :class="tone"
                :data-score-rate="rate === undefined ? undefined : rate * 100"
                :aria-label="label" :title="`第${question.order}题 · ${title}`" @click="emit('inspect', row, cell)" />
              <span v-else class="matrix-unsubmitted score-empty" role="img" aria-label="未交" :title="`第${question.order}题 · 未交`" />
            </td>
            <td v-if="afterWidth" aria-hidden="true" />
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.matrix-details { margin-top: 16px; border-top: 1px solid #e1e9e7; padding-top: 12px; }
.matrix-toolbar, .matrix-legend { display: flex; align-items: center; flex-wrap: wrap; }
.matrix-toolbar { gap: 6px 14px; margin-bottom: 8px; }
.matrix-toolbar h2 { margin: 0; color: #294b47; font-size: 17px; white-space: nowrap; }
.matrix-legend { list-style: none; gap: 5px 10px; padding: 0; margin: 0; }
.matrix-legend li { display: inline-flex; align-items: center; gap: 4px; color: #536a72; font-size: 11px; white-space: nowrap; }
.matrix-legend i { width: 10px; height: 10px; border: 1px solid #173e3824; border-radius: 2px; background: var(--score-color); }
.matrix-count { margin-left: auto; color: #536a72; font-size: 12px; white-space: nowrap; }
.matrix-scroll { max-width: 100%; max-height: clamp(300px, 62dvh, 650px); overflow: auto; border-top: 1px solid #e3ebe8; }
.matrix-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.matrix-grid { table-layout: fixed; border-spacing: 0; font-size: 12px; }
.matrix-grid th, .matrix-grid td { box-sizing: border-box; padding: 0 1px; border-bottom: 1px solid #ebf0ee; }
.matrix-grid thead th { position: sticky; top: 0; z-index: 2; height: 28px; background: #f1f6f4; color: #52696e; text-align: center; font-weight: 600; font-variant-numeric: tabular-nums; }
.matrix-grid thead th:has(.matrix-question-tick) { z-index: 3; }
.matrix-question-tick { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); line-height: 1; }
.matrix-grid th.matrix-student { position: sticky; left: 0; z-index: 1; padding: 0 6px 0 8px; border-right: 1px solid #e3ebe8; background: #fff; text-align: left; }
.matrix-grid thead th.matrix-student { z-index: 4; background: #f1f6f4; }
.matrix-grid thead .matrix-student span { float: right; font-size: 10px; }
.matrix-grid tbody tr { height: 34px; }
.matrix-grid tbody tr:hover td, .matrix-grid tbody tr:hover .matrix-student { background: #f3f8f6; }
.matrix-grid .matrix-decade { border-left: 1px solid #c8d9d5; }
.matrix-identity { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 5px; align-items: center; }
.matrix-student-label strong, .matrix-student-label small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.matrix-student-label strong, .matrix-total { color: #294b47; }
.matrix-student-label small { color: #617981; font-size: 10px; font-weight: 400; }
.matrix-total { font-variant-numeric: tabular-nums; white-space: nowrap; }
.matrix-status { color: #556970; font-size: 10px; font-weight: 400; white-space: nowrap; }
.matrix-status.status-pending { color: #78500d; }
.result-cell, .matrix-unsubmitted { display: block; box-sizing: border-box; width: 100%; height: 23px; padding: 0; border: 0; border-radius: 2px; background: var(--score-color); }
.result-cell { cursor: pointer; }
.result-cell:hover, .result-cell:focus-visible { outline: 2px solid #183c35; outline-offset: -2px; }
.score-zero { --score-color: #e58d85; }
.score-low { --score-color: #edcc83; }
.score-mid { --score-color: #a8d4b8; }
.score-high { --score-color: #61ad90; }
.score-full { --score-color: #217c61; }
.score-pending { --score-color: #e7deef; }
.score-pending:is(button, i) { background-image: repeating-linear-gradient(-45deg, transparent 0 3px, #84709965 3px 4px); }
.score-empty { --score-color: #edf1f2; }
</style>
