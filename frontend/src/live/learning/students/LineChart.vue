<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { init, use, type EChartsType } from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { formatBeijing } from "../../tasks/timing";
import type { StudentLearningTask } from "./types";
use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);
const props = defineProps<{ items: StudentLearningTask[] }>();
const root = ref<HTMLDivElement>(); let chart: EChartsType | undefined, observer: ResizeObserver | undefined;
function render() {
  chart?.setOption({
    animationDuration: 200,
    grid: { top: 20, right: 24, bottom: 60, left: 50 },
    tooltip: { trigger: "axis", renderMode: "richText", formatter: (params: unknown) => {
      const index = Array.isArray(params) ? (params[0] as { dataIndex?: number } | undefined)?.dataIndex : undefined;
      const item = index === undefined ? null : props.items[index];
      return item ? `${item.title}\n${formatBeijing(item.publishedAt)}\n${item.scoreRate === null ? item.answerStatus === "submitted" ? "整卷待阅" : "尚未提交" : `${item.totalScore} / ${item.fullScore}分 · ${item.scoreRate}%`}` : "";
    } },
    xAxis: { type: "category", boundaryGap: false, data: props.items.map(item => `${formatBeijing(item.publishedAt).slice(5, 10)} · ${item.title}`), axisLabel: { color: "#71878f", fontSize: 11, width: 110, overflow: "truncate", rotate: props.items.length > 7 ? 20 : 0 }, axisLine: { lineStyle: { color: "#dbe4e7" } } },
    yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%", color: "#71878f" }, splitLine: { lineStyle: { color: "#edf2f1", type: "dashed" } } },
    series: [{ type: "line", data: props.items.map(item => item.scoreRate), connectNulls: false, symbolSize: 8, lineStyle: { color: "#0f766e", width: 2 }, itemStyle: { color: "#0f766e" } }],
  }, true);
}
watch(() => props.items, render, { deep: true });
onMounted(() => { chart = init(root.value!); render(); observer = new ResizeObserver(() => chart?.resize()); observer.observe(root.value!); });
onUnmounted(() => { observer?.disconnect(); chart?.dispose(); });
</script>
<template><div ref="root" class="student-trend-chart" role="img" aria-label="当前任务页完整已阅得分率变化，未交和待阅留空" :data-score-rates="JSON.stringify(items.map(item => item.scoreRate))" data-testid="student-learning-trend" /></template>
<style scoped>.student-trend-chart{height:290px;width:100%;min-width:0}</style>
