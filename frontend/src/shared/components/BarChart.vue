<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from "vue";
import { init, use, type EChartsType } from "echarts/core";
import { BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
use([BarChart, GridComponent, TooltipComponent, CanvasRenderer]);
const props = defineProps<{
  labels: string[];
  values: (number | null)[];
  percent?: boolean;
  color?: string;
  title?: string;
}>();
const root = ref<HTMLDivElement>();
let chart: EChartsType | undefined, observer: ResizeObserver | undefined;
function render() {
  chart?.setOption(
    {
      animationDuration: 300,
      grid: { top: 24, right: 20, bottom: 34, left: 44 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (v: unknown) =>
          v === null ? "暂无数据" : `${v}${props.percent ? "%" : " 人"}`,
      },
      xAxis: {
        type: "category",
        data: props.labels,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: "#dbe4e7" } },
        axisLabel: { color: "#78868c", fontSize: 11 },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: props.percent ? 100 : undefined,
        minInterval: props.percent ? undefined : 1,
        axisLabel: {
          color: "#8b969c",
          formatter: props.percent ? "{value}%" : "{value}",
        },
        splitLine: { lineStyle: { color: "#f0f3f5", type: "dashed" } },
      },
      series: [
        {
          type: "bar",
          data: props.values,
          barMaxWidth: 40,
          itemStyle: {
            color: props.color || "#18847b",
            borderRadius: [3, 3, 0, 0],
          },
        },
      ],
    },
    true,
  );
}
watch(() => [props.labels, props.values], render, { deep: true });
onMounted(() => {
  chart = init(root.value!);
  render();
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(root.value!);
});
onUnmounted(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>
<template>
  <div
    ref="root"
    class="bar-chart"
    role="img"
    :aria-label="title || '统计图'"
  />
</template>
<style scoped>
.bar-chart {
  height: 255px;
  width: 100%;
  min-width: 0;
}
</style>
