<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { init, use, type EChartsType } from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { formatBeijing } from "../../tasks/timing";
import type { ClassTask } from "./types";
use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);
const props = defineProps<{ items: ClassTask[] }>();
const root = ref<HTMLDivElement>();
let chart: EChartsType | undefined;
let observer: ResizeObserver | undefined;
const percent = (value: number | null) => value === null ? "暂无" : `${value}%`;
function render() {
  const dates = new Map(props.items.map(item => [item.taskId, formatBeijing(item.publishedAt).slice(5, 10)]));
  chart?.setOption({
    animationDuration: 200,
    grid: { top: 16, right: 12, bottom: 28, left: 42, containLabel: false },
    tooltip: { trigger: "axis", renderMode: "richText", formatter: (params: unknown) => {
      const index = Array.isArray(params) ? (params[0] as { dataIndex?: number } | undefined)?.dataIndex : undefined;
      const item = index === undefined ? null : props.items[index];
      return item ? `${item.title}\n${formatBeijing(item.publishedAt)}\n得分率 ${percent(item.averageScoreRate)}\n提交率 ${percent(item.submissionRate)}` : "";
    } },
    xAxis: { type: "category", boundaryGap: true, data: props.items.map(item => item.taskId), axisLabel: { formatter: (taskId: string) => dates.get(taskId) ?? "", color: "#526a72", fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: "#dbe4e7" } } },
    yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%", color: "#71878f", fontSize: 11 }, splitLine: { lineStyle: { color: "#edf2f1", type: "dashed" } } },
    series: [{ type: "line", data: props.items.map(item => item.averageScoreRate), connectNulls: false, symbolSize: 8, lineStyle: { color: "#0f766e", width: 2 }, itemStyle: { color: "#0f766e" } }],
  }, true);
}
watch(() => JSON.stringify(props.items), render);
onMounted(() => { chart = init(root.value!); render(); observer = new ResizeObserver(() => chart?.resize()); observer.observe(root.value!); });
onUnmounted(() => { observer?.disconnect(); chart?.dispose(); });
</script>
<template>
  <div ref="root" class="cohort-trend-chart" role="img" :aria-label="`班级历次得分率，${items.map(item => `${item.title} ${percent(item.averageScoreRate)}`).join('、')}`" data-testid="class-score-trend" />
</template>
<style scoped>
.cohort-trend-chart { width: 100%; min-width: 0; height: 220px; overflow: hidden; }
</style>
