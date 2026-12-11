<script setup lang="ts">
import { computed, ref, watch } from "vue";
import StudentQuestionRow from "./StudentQuestionRow.vue";
import type { ResultCell, ResultRow, StudentResultSort, TaskResultsPage } from "./types";

const props = defineProps<{
  results: Pick<TaskResultsPage, "questions" | "items" | "total">;
  fullScore: number;
  selectedStudentId?: string;
  selectedQuestionId?: string;
  hasMore?: boolean;
  loadingMore?: boolean;
  loadError?: string;
  sort?: StudentResultSort;
  inspectDisabled?: boolean;
  highlightId?: string;
}>();
const emit = defineEmits<{ inspect: [row: ResultRow, cell: ResultCell]; "load-more": []; "sort-change": [sort: StudentResultSort] }>();
const legend = [
  { tone: "zero", label: "0%" },
  { tone: "low", label: "<60%" },
  { tone: "mid", label: "60–<80%" },
  { tone: "high", label: "80–<100%" },
  { tone: "full", label: "100%" },
  { tone: "pending", label: "待阅" },
  { tone: "empty", label: "未交" },
];
const scroller = ref<HTMLElement>();
const sentinel = ref<HTMLElement>();
const questionCount = computed(() => props.results.questions.length);
const shouldObserve = computed(() => props.hasMore && !props.loadingMore && !props.loadError);

watch([scroller, sentinel, shouldObserve], ([root, target, active], _, onCleanup) => {
  if (!root || !target || !active) return;
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) emit("load-more");
  }, { root, rootMargin: "0px 0px 120px 0px" });
  observer.observe(target);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });
</script>

<template>
  <section class="matrix-details" aria-labelledby="matrix-details-title" data-testid="live-analysis-matrix">
    <header class="matrix-toolbar">
      <h2 id="matrix-details-title">成绩明细</h2>
      <ul class="matrix-legend" aria-label="成绩标记">
        <li v-for="{ tone, label } in legend" :key="tone">
          <i :class="'score-' + tone" aria-hidden="true" />{{ label }}
        </li>
      </ul>
      <div class="matrix-range">
        <span class="matrix-drag-hint">每行可左右拖动</span>
        <span>百分制</span>
        <span v-if="questionCount">共 {{ questionCount }} 题</span>
        <select aria-label="成绩明细排序" :value="sort ?? 'number'"
          @change="emit('sort-change', ($event.target as HTMLSelectElement).value as StudentResultSort)">
          <option value="number">按学号</option>
          <option value="score_asc">总分从低到高</option>
          <option value="score_desc">总分从高到低</option>
        </select>
      </div>
    </header>
    <el-empty v-if="!results.items.length && !hasMore && !loadingMore && !loadError" description="该范围暂无固定接收学生" :image-size="52" />
    <div v-else ref="scroller" class="matrix-scroll" data-testid="matrix-scroll" role="region" tabindex="0" aria-label="逐题得分率">
      <ol class="matrix-list" role="list">
        <StudentQuestionRow v-for="row in results.items" :key="row.taskStudentId" :row="row"
          :questions="results.questions" :full-score="fullScore" :inspect-disabled="inspectDisabled"
          :highlighted="highlightId === row.taskStudentId"
          :selected-question-id="selectedStudentId === row.taskStudentId ? selectedQuestionId : undefined"
          @inspect="(student, cell) => emit('inspect', student, cell)" />
      </ol>
      <div v-if="hasMore || loadingMore || loadError" ref="sentinel" class="matrix-load-status">
        <template v-if="loadError">
          <span>{{ loadError }}</span>
          <el-button link type="primary" @click="emit('load-more')">重试</el-button>
        </template>
        <span v-else-if="loadingMore" role="status">正在加载更多学生</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.matrix-toolbar, .matrix-legend { display: flex; align-items: center; flex-wrap: wrap; }
.matrix-toolbar { gap: 6px 14px; margin-bottom: 8px; }
.matrix-toolbar h2 { margin: 0; color: #294b47; font-size: 17px; white-space: nowrap; }
.matrix-legend { list-style: none; gap: 5px 10px; padding: 0; margin: 0; }
.matrix-legend li { display: inline-flex; align-items: center; gap: 4px; color: #536a72; font-size: 11px; white-space: nowrap; }
.matrix-legend i { width: 10px; height: 10px; border: 1px solid #173e3824; border-radius: 2px; background: var(--score-color); }
.matrix-range { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; margin-left: auto; color: #536a72; font-size: 12px; white-space: nowrap; }
.matrix-range select { max-width: 100%; padding: 3px 5px; border: 1px solid #d6e1de; border-radius: 4px; color: #385962; background: #fff; font: inherit; }
.matrix-drag-hint { display: none; }
.matrix-details:has(.can-drag) .matrix-drag-hint { display: inline; }
.matrix-scroll { max-width: 100%; max-height: clamp(300px, 62dvh, 650px); overflow: hidden auto; overflow-anchor: none; border-top: 1px solid #e3ebe8; }
.matrix-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.matrix-list { list-style: none; margin: 0; padding: 0; }
.matrix-load-status { min-height: 1px; text-align: center; color: #536a72; font-size: 12px; }
.matrix-load-status:has(span) { padding: 6px 0; }
.matrix-load-status .el-button { margin-left: 8px; }
.matrix-details :deep(.score-zero) { --score-color: #e58d85; }
.matrix-details :deep(.score-low) { --score-color: #edcc83; }
.matrix-details :deep(.score-mid) { --score-color: #a8d4b8; }
.matrix-details :deep(.score-high) { --score-color: #61ad90; }
.matrix-details :deep(.score-full) { --score-color: #217c61; --score-text: #fff; }
.matrix-details :deep(.score-pending) { --score-color: #e7deef; background-image: repeating-linear-gradient(-45deg, transparent 0 3px, #84709965 3px 4px); }
.matrix-details :deep(.score-empty) { --score-color: #edf1f2; }
</style>
