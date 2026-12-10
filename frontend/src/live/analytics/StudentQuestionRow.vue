<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { answerLabels, gradingLabels } from "../tasks/model";
import { cellLabel, formatHundredScore } from "./model";
import StudentNameLink from "./StudentNameLink.vue";
import type { ResultCell, ResultQuestionHeader, ResultRow } from "./types";

const props = defineProps<{ row: ResultRow; questions: ResultQuestionHeader[]; fullScore: number; selectedQuestionId?: string; inspectDisabled?: boolean; highlighted?: boolean }>();
const emit = defineEmits<{ inspect: [row: ResultRow, cell: ResultCell] }>();
const scroller = ref<HTMLElement>();
const viewportWidth = ref(0);
const scrollLeft = ref(0);
const isDragging = ref(false);
const overscan = 8;
const dragThreshold = 5;
let pointerStart: { id: number; x: number; scrollLeft: number } | undefined;
let ignoreMouseClick = false;

const status = computed(() => props.row.answerStatus === "submitted"
  ? gradingLabels[props.row.gradingStatus]
  : answerLabels[props.row.answerStatus]);
const total = computed(() => formatHundredScore(props.row.totalScore, props.fullScore));
const cellWidth = computed(() => Math.max(22, Math.min(30, Math.floor(viewportWidth.value / Math.max(1, props.questions.length)))));
const stripWidth = computed(() => props.questions.length * cellWidth.value);
const canDrag = computed(() => stripWidth.value > viewportWidth.value);
const first = computed(() => Math.max(0, Math.floor(scrollLeft.value / cellWidth.value) - overscan));
const end = computed(() => Math.min(props.questions.length, Math.ceil((scrollLeft.value + viewportWidth.value) / cellWidth.value) + overscan));
const cells = computed(() => props.questions.slice(first.value, end.value).map((question, index) => {
  const cell = props.row.cells[first.value + index]!;
  const rate = cell.score !== null && question.fullScore > 0 ? cell.score / question.fullScore : undefined;
  const converted = formatHundredScore(cell.score, question.fullScore);
  const description = cellLabel(cell, converted ?? "—");
  const score = cell.score === null ? description
    : `${converted === null ? "" : `百分制 ${converted} · `}原始 ${cell.score} / ${question.fullScore}分${cell.answerState === "unanswered" ? " · 未作答" : ""}`;
  return { question, cell, rate, tone: scoreTone(cell, rate), description, score };
}));

function scoreTone(cell: ResultCell, rate: number | undefined) {
  if (!cell.answerId) return "score-empty";
  if (cell.gradingState === "pending") return "score-pending";
  if (cell.score === 0) return "score-zero";
  if (rate === undefined || rate >= 1) return "score-full";
  if (rate >= 0.8) return "score-partial score-high";
  return rate >= 0.6 ? "score-partial score-mid" : "score-partial score-low";
}

function readScroll() {
  if (scroller.value) scrollLeft.value = scroller.value.scrollLeft;
}

function startDrag(event: PointerEvent) {
  if (event.pointerType !== "mouse" || event.button !== 0) return;
  ignoreMouseClick = false;
  if (!scroller.value || !canDrag.value) return;
  pointerStart = { id: event.pointerId, x: event.clientX, scrollLeft: scroller.value.scrollLeft };
}

function moveDrag(event: PointerEvent) {
  const element = scroller.value;
  if (!element || pointerStart?.id !== event.pointerId) return;
  if (!(event.buttons & 1)) {
    endDrag(event);
    return;
  }
  const distance = event.clientX - pointerStart.x;
  if (!isDragging.value) {
    if (Math.abs(distance) < dragThreshold) return;
    element.setPointerCapture(event.pointerId);
    isDragging.value = true;
  }
  event.preventDefault();
  element.scrollLeft = pointerStart.scrollLeft - distance;
  readScroll();
}

function endDrag(event: PointerEvent) {
  if (pointerStart?.id !== event.pointerId) return;
  const element = scroller.value;
  pointerStart = undefined;
  if (isDragging.value) {
    ignoreMouseClick = true;
    isDragging.value = false;
  }
  if (element?.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
}

function leaveStrip(event: PointerEvent) {
  if (!isDragging.value) endDrag(event);
}

function stopDragClick(event: MouseEvent) {
  if (!ignoreMouseClick || event.detail === 0) return;
  ignoreMouseClick = false;
  event.preventDefault();
  event.stopPropagation();
}

watch(scroller, (element, _, onCleanup) => {
  if (!element) return;
  const measure = () => {
    viewportWidth.value = element.clientWidth;
    readScroll();
  };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(element);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

watch([() => props.selectedQuestionId, viewportWidth], ([id, width]) => {
  const element = scroller.value;
  if (!id || !width || !element) return;
  const index = props.questions.findIndex(question => question.paperItemId === id);
  if (index < 0) return;
  const left = index * cellWidth.value;
  if (left < element.scrollLeft || left + cellWidth.value > element.scrollLeft + width) {
    element.scrollLeft = left - (width - cellWidth.value) / 2;
    readScroll();
  }
}, { flush: "post" });
</script>

<template>
  <li class="matrix-student-row" :class="{ 'is-return-focus': highlighted }" data-testid="matrix-student-row" :data-return-student="row.taskStudentId">
    <div class="matrix-identity">
      <div class="matrix-student-label" :title="`${row.student.name} · ${row.student.className} · ${row.student.number}`">
        <StudentNameLink class="matrix-student-name" :student-id="row.student.studentId" :task-student-id="row.taskStudentId" origin="matrix">{{ row.student.name }}</StudentNameLink>
        <small>{{ row.student.className }} · {{ row.student.number }}</small>
      </div>
      <strong v-if="row.totalScore !== null" class="matrix-total" data-testid="matrix-total-score"
        :title="`${total === null ? '' : `百分制总分 ${total} · `}原始 ${row.totalScore} / ${fullScore}分`">{{ total ?? '—' }}</strong>
      <span v-else class="matrix-status" :class="`status-${row.gradingStatus}`">{{ status }}</span>
    </div>
    <div ref="scroller" class="questions-scroll" :class="{ 'can-drag': canDrag, 'is-dragging': isDragging }"
      data-testid="student-question-scroll" role="group" :aria-label="`${row.student.name}的题目得分`"
      :tabindex="canDrag ? 0 : undefined" @scroll.passive="readScroll" @pointerdown="startDrag" @pointermove="moveDrag"
      @pointerup="endDrag" @pointercancel="endDrag" @lostpointercapture="endDrag" @pointerleave="leaveStrip" @click.capture="stopDragClick">
      <div class="questions-strip" :style="{ width: stripWidth + 'px', paddingInlineStart: first * cellWidth + 'px', '--cell-width': cellWidth + 'px' }">
        <div v-for="{ question, cell, rate, tone, description, score } in cells" :key="question.paperItemId"
          class="matrix-question" :class="{ 'matrix-decade': question.order > 1 && question.order % 10 === 1 }"
          :data-question-order="question.order">
          <button v-if="cell.answerId" type="button" class="result-cell" :class="tone" :disabled="inspectDisabled"
            :data-score-rate="rate === undefined ? undefined : rate * 100"
            :aria-label="`${row.student.name} 第${question.order}题 ${description}`" :title="`第${question.order}题 · ${score}`"
            @click="emit('inspect', row, cell)">{{ question.order }}</button>
          <span v-else class="matrix-unsubmitted score-empty" role="img" :aria-label="`第${question.order}题 未交`"
            :title="`第${question.order}题 · 未交`">{{ question.order }}</span>
        </div>
      </div>
    </div>
  </li>
</template>

<style scoped>
.matrix-student-row {
  display: grid;
  grid-template-columns: clamp(110px, 20%, 150px) minmax(0, 1fr);
  align-items: center;
  min-height: 36px;
  border-bottom: 1px solid #ebf0ee;
  font-size: 12px;
}
.matrix-student-row:hover { background: #f3f8f6; }
.matrix-student-row.is-return-focus { animation: analysis-return-flash 3.2s ease; }
@keyframes analysis-return-flash {
  0%, 72% { background: #ffe08a; }
  100% { background: transparent; }
}
.matrix-identity {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 5px;
  align-items: center;
  min-width: 0;
  padding: 1px 6px 1px 8px;
  border-right: 1px solid #e3ebe8;
}
.matrix-student-label strong, .matrix-student-label :deep(.matrix-student-name), .matrix-student-label small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.matrix-student-label strong, .matrix-total { color: #294b47; }
.matrix-student-label small { color: #617981; font-size: 10px; font-weight: 400; }
.matrix-total { font-variant-numeric: tabular-nums; white-space: nowrap; }
.matrix-status { color: #556970; font-size: 10px; white-space: nowrap; }
.matrix-status.status-pending { color: #78500d; }
.questions-scroll { min-width: 0; overflow-x: auto; overflow-y: hidden; scrollbar-width: none; user-select: none; }
.questions-scroll::-webkit-scrollbar { display: none; }
.questions-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.questions-scroll.can-drag, .questions-scroll.can-drag .result-cell { cursor: grab; }
.questions-scroll.is-dragging, .questions-scroll.is-dragging .result-cell { cursor: grabbing; }
.questions-strip { display: flex; box-sizing: border-box; padding-block: 5px; }
.matrix-question { flex: 0 0 var(--cell-width); box-sizing: border-box; min-width: 0; padding: 0 1px; }
.matrix-decade { border-left: 1px solid #c8d9d5; }
.result-cell, .matrix-unsubmitted {
  display: grid;
  place-items: center;
  box-sizing: border-box;
  width: 100%;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 2px;
  background: var(--score-color);
  color: var(--score-text, #243a38);
  font: 600 10px/1 system-ui, sans-serif;
  font-variant-numeric: tabular-nums;
}
.result-cell { cursor: pointer; }
.result-cell:hover, .result-cell:focus-visible { outline: 2px solid #183c35; outline-offset: -2px; }
</style>
