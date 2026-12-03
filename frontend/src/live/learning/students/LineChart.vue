<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { init, use, type EChartsType } from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { formatBeijing } from "../../tasks/timing";
import type { StudentRecentGrade } from "./types";
use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);
const props = defineProps<{ items: StudentRecentGrade[] }>();
const root = ref<HTMLDivElement>(); let chart: EChartsType | undefined, observer: ResizeObserver | undefined;
function render() {
  const dates = new Map(props.items.map(item => [item.taskId, formatBeijing(item.publishedAt).slice(5, 10)]));
  chart?.setOption({
    animationDuration: 200,
    grid: { top: 14, right: 18, bottom: 32, left: 48 },
    tooltip: { trigger: "axis", renderMode: "richText", formatter: (params: unknown) => {
      const index = Array.isArray(params) ? (params[0] as { dataIndex?: number } | undefined)?.dataIndex : undefined;
      const item = index === undefined ? null : props.items[index];
      return item ? `${item.title}\n${formatBeijing(item.publishedAt)}\n${item.totalScore} / ${item.fullScore}分 · ${item.scoreRate}%` : "";
    } },
    xAxis: { type: "category", boundaryGap: true, data: props.items.map(item => item.taskId), axisLabel: { formatter: (taskId: string) => dates.get(taskId) ?? "", color: "#526a72", fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: "#dbe4e7" } } },
    yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%", color: "#71878f" }, splitLine: { lineStyle: { color: "#edf2f1", type: "dashed" } } },
    series: [{ type: "line", data: props.items.map(item => item.scoreRate), connectNulls: false, symbolSize: 8, lineStyle: { color: "#0f766e", width: 2 }, itemStyle: { color: "#0f766e" } }],
  }, true);
}
watch(() => JSON.stringify(props.items), render);
onMounted(() => { chart = init(root.value!); render(); observer = new ResizeObserver(() => chart?.resize()); observer.observe(root.value!); });
onUnmounted(() => { observer?.disconnect(); chart?.dispose(); });
</script>
<template><div ref="root" class="student-trend-chart" role="img" :aria-label="`最近已阅成绩，按发布时间排列，${items.map(item => `${item.title} ${item.scoreRate}%`).join('、')}`" :data-score-rates="JSON.stringify(items.map(item => item.scoreRate))" data-testid="student-learning-trend" /></template>
<style scoped>.student-trend-chart{height:205px;width:100%;min-width:0}</style>
