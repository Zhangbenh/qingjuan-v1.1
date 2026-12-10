<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useDragScroll } from "./drag-scroll";
import type { QuestionAnalysis, QuestionResultSort } from "./types";

const props = defineProps<{
  questions: QuestionAnalysis[];
  submitted: number;
  sort?: QuestionResultSort;
  initialIndex?: number;
  restoreScrollLeft?: number;
}>();
const emit = defineEmits<{ select: [paperItemId: string]; "sort-change": [sort: QuestionResultSort] }>();
const scroller = ref<HTMLElement>();
const viewportWidth = ref(0);
const scrollLeft = ref(0);
const { dragging, dragEvents, stopDragClick } = useDragScroll(scroller, "x");
const ticks = [100, 75, 50, 25, 0];
const states = [
  { key: "rated", label: "已交均已评" },
  { key: "grading", label: "阅卷中" },
  { key: "missing", label: "暂无得分率" },
] as const;

const count = computed(() => props.questions.length);
const columnWidth = computed(() => Math.max(46, viewportWidth.value / Math.max(1, Math.min(20, count.value))));
const plotWidth = computed(() => count.value * columnWidth.value);
const canDrag = computed(() => plotWidth.value - viewportWidth.value > 1);
const overscan = 8;
const first = computed(() => Math.max(0, Math.floor(scrollLeft.value / columnWidth.value) - overscan));
const last = computed(() => Math.min(count.value, Math.ceil((scrollLeft.value + viewportWidth.value) / columnWidth.value) + overscan));
const columns = computed(() => props.questions.slice(first.value, last.value).map(({ paperItemId, order, rate, gradedCount }) => {
  const state = rate === null ? states[2] : gradedCount < props.submitted ? states[1] : states[0];
  const number = `第${order}题`;
  const score = rate === null ? "暂无" : `${rate}%`;
  const progress = props.submitted === 0 ? "暂无提交" : rate === null ? "尚无正式评分" : state.label;
  return { paperItemId, order, number, rate, state: state.key, label: `${number} · 得分率 ${score} · 已评 ${gradedCount}/${props.submitted} · ${progress}` };
}));

function measureScroll() {
  if (scroller.value) scrollLeft.value = scroller.value.scrollLeft;
}

watch(scroller, (element, _, onCleanup) => {
  if (!element) {
    viewportWidth.value = 0;
    scrollLeft.value = 0;
    return;
  }
  const measure = () => {
    viewportWidth.value = element.clientWidth;
    measureScroll();
  };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(element);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

watch([() => props.initialIndex, () => props.sort, viewportWidth, () => props.restoreScrollLeft], ([index, sort, width, held], [previousIndex, previousSort, previousWidth]) => {
  const element = scroller.value;
  if (!element || !width) return;
  if (held != null && !previousWidth) {
    element.scrollLeft = held;
    measureScroll();
    return;
  }
  if (previousWidth && index === previousIndex && sort === previousSort) return;
  element.scrollLeft = Math.max(0, Math.min(count.value - 1, index ?? 0)) * columnWidth.value;
  measureScroll();
}, { flush: "post" });
</script>

<template>
  <figure class="question-performance" aria-label="各题得分率" data-testid="question-performance-chart">
    <template v-if="count">
      <figcaption class="chart-caption">
        <span><strong>得分率</strong> · 点击柱子或题号查看本题明细</span>
        <div class="chart-options">
          <div class="chart-legend">
            <span v-for="state in states" :key="state.key">
              <i :class="state.key" aria-hidden="true" />{{ state.label }}
            </span>
          </div>
          <select class="chart-sort" aria-label="逐题表现排序" :value="sort ?? 'paper'"
            @change="emit('sort-change', ($event.target as HTMLSelectElement).value as QuestionResultSort)">
            <option value="paper">按题号</option>
            <option value="rate_asc">得分率从低到高</option>
            <option value="rate_desc">得分率从高到低</option>
          </select>
        </div>
      </figcaption>
      <div class="chart-layout">
        <div class="chart-axis" aria-hidden="true">
          <span v-for="tick in ticks" :key="tick" :style="{ top: `${100 - tick}%` }">{{ tick }}%</span>
        </div>
        <div ref="scroller" class="chart-scroll" :class="{ 'is-scrollable': canDrag, 'is-dragging': dragging }"
          data-testid="question-performance-scroll" role="region" aria-label="逐题得分率图" tabindex="0"
          @scroll.passive="measureScroll" v-on="dragEvents" @click.capture="stopDragClick">
          <div class="chart-plot" :style="{ width: plotWidth + 'px', paddingInlineStart: first * columnWidth + 'px', '--column-width': columnWidth + 'px' }">
            <button
              v-for="column in columns"
              :key="column.paperItemId"
              type="button"
              class="question-column"
              :data-question-order="column.order"
              aria-haspopup="dialog"
              :aria-label="column.label"
              :title="column.label"
              @click="emit('select', column.paperItemId)"
            >
              <span class="bar-slot" aria-hidden="true">
                <span
                  class="question-bar"
                  :class="[column.state, { zero: column.rate === 0 }]"
                  :style="{ '--rate': `${column.rate ?? 0}%` }"
                  data-testid="question-performance-bar"
                >
                  <span v-if="column.rate === 0" class="zero-label">0%</span>
                </span>
              </span>
              <span class="question-number">{{ column.number }}</span>
            </button>
          </div>
        </div>
      </div>
      <p v-if="canDrag" class="chart-scroll-hint">左右拖动查看更多题目</p>
    </template>
    <p v-else class="chart-empty">暂无题目数据</p>
  </figure>
</template>

<style scoped>
.question-performance {
  --plot-height: 166px;
  --plot-top: 9px;
  --rated-color: #27837a;
  --grading-color: #bbdbd6;
  --grading-border: #79afa7;
  --missing-border: #809895;
  min-width: 0;
  max-width: 100%;
  margin: 14px 0;
}
.chart-caption,
.chart-options,
.chart-legend,
.chart-legend > span {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 13px;
}
.chart-caption { justify-content: space-between; margin-bottom: 6px; color: #546c74; font-size: 12px; }
.chart-sort { min-height: 28px; padding-inline: 8px; border: 1px solid #dce8e4; border-radius: 5px; color: #315c57; background: #fff; font: inherit; }
.chart-legend > span { gap: 5px; white-space: nowrap; }
.chart-legend i { display: inline-block; width: 11px; height: 9px; border-radius: 2px; }
.chart-layout { display: grid; grid-template-columns: 36px minmax(0, 1fr); gap: 8px; }
.chart-axis {
  position: relative;
  height: var(--plot-height);
  margin-top: var(--plot-top);
  color: #546c74;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.chart-axis > span { position: absolute; right: 0; transform: translateY(-50%); }
.chart-scroll { min-width: 0; overflow: auto hidden; padding: var(--plot-top) 0 4px; user-select: none; }
.chart-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.chart-scroll.is-scrollable { cursor: grab; }
.chart-scroll.is-dragging, .chart-scroll.is-dragging button { cursor: grabbing; }
.chart-scroll-hint { margin: 4px 0 0 44px; color: #546c74; font-size: 12px; }
.chart-plot {
  position: relative;
  display: flex;
  box-sizing: border-box;
}
.chart-plot::before {
  content: "";
  position: absolute;
  inset: 0 0 auto;
  height: var(--plot-height);
  border-top: 1px solid #e3ecea;
  background: repeating-linear-gradient(to top, #e3ecea 0 1px, transparent 1px 25%);
  pointer-events: none;
}
.question-column {
  position: relative;
  flex: 0 0 var(--column-width);
  display: grid;
  grid-template-rows: var(--plot-height) 26px;
  justify-items: center;
  min-width: 0;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #315c57;
  cursor: pointer;
  font: inherit;
}
.question-column:hover { background: #196e6410; color: #0f766e; }
.question-column:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.bar-slot { display: flex; align-items: flex-end; justify-content: center; width: 100%; height: 100%; }
.question-bar {
  position: relative;
  display: block;
  width: min(55%, 38px);
  height: var(--rate);
  min-height: 2px;
  border-radius: 4px 4px 0 0;
}
.rated { background: var(--rated-color); }
.grading { border: 1px solid var(--grading-border); background: var(--grading-color); }
.missing { border: 1px dashed var(--missing-border); background: #f6faf9; }
.question-bar.zero { height: 3px; }
.zero-label { position: absolute; right: 0; bottom: 5px; left: 0; color: #315c57; font-size: 10px; }
.question-bar.missing { width: min(45%, 27px); height: 10px; margin-bottom: 2px; border-radius: 3px; }
.question-number { align-self: center; font-size: 11px; font-weight: 600; white-space: nowrap; }
.chart-empty { padding: 18px 0; color: #546c74; font-size: 13px; text-align: center; }
</style>
