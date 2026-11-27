<script setup lang="ts">
import { computed } from "vue";
import type { QuestionAnalysis } from "./types";

const props = defineProps<{ questions: QuestionAnalysis[]; submitted: number }>();
const emit = defineEmits<{ select: [paperItemId: string] }>();
const ticks = [100, 75, 50, 25, 0];
const states = [
  { key: "rated", label: "已交均已评" },
  { key: "grading", label: "阅卷中" },
  { key: "missing", label: "暂无得分率" },
] as const;

const columns = computed(() => props.questions.map(({ paperItemId, order, rate, gradedCount }) => {
  const state = rate === null ? states[2] : gradedCount < props.submitted ? states[1] : states[0];
  const number = `第${order}题`;
  const score = rate === null ? "暂无" : `${rate}%`;
  const progress = props.submitted === 0 ? "暂无提交" : rate === null ? "尚无正式评分" : state.label;
  return { paperItemId, number, rate, state: state.key, label: `${number} · 得分率 ${score} · 已评 ${gradedCount}/${props.submitted} · ${progress}` };
}));
</script>

<template>
  <figure class="question-performance" aria-label="各题得分率" data-testid="question-performance-chart">
    <template v-if="columns.length">
      <figcaption class="chart-caption">
        <span><strong>得分率</strong> · 点击柱子或题号查看本题明细</span>
        <div class="chart-legend">
          <span v-for="state in states" :key="state.key">
            <i :class="state.key" aria-hidden="true" />{{ state.label }}
          </span>
        </div>
      </figcaption>
      <div class="chart-layout">
        <div class="chart-axis" aria-hidden="true">
          <span v-for="tick in ticks" :key="tick" :style="{ top: `${100 - tick}%` }">{{ tick }}%</span>
        </div>
        <div class="chart-scroll">
          <div class="chart-plot" :style="{ '--columns': columns.length }">
            <button
              v-for="column in columns"
              :key="column.paperItemId"
              type="button"
              class="question-column"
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
.chart-legend,
.chart-legend > span {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 13px;
}
.chart-caption { justify-content: space-between; margin-bottom: 6px; color: #546c74; font-size: 12px; }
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
.chart-scroll { min-width: 0; overflow-x: auto; padding: var(--plot-top) 1px 4px; }
.chart-plot {
  position: relative;
  display: grid;
  grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
  min-width: calc(48px * var(--columns));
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
