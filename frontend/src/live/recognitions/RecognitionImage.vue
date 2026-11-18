<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import type { QualityRegion } from "./types";
import { validRegionBox } from "./quality";
import { useRecognitionApi } from "./api";
const props = defineProps<{ jobId: string; fileId: string; alt?: string; regions?: QualityRegion[]; activeRegionIds?: string[]; hasSelection?: boolean }>();
const emit = defineEmits<{ region: [value: QualityRegion] }>();
const frame = ref<HTMLElement | null>(null), frameWidth = ref(0), naturalWidth = ref(0), naturalHeight = ref(0), showRegions = ref(false);
let observer: ResizeObserver | undefined;
const visibleRegions = computed(() => (props.regions ?? []).filter((region) => validRegionBox(region.bbox)));
const overlayStyle = computed(() => { if (!naturalWidth.value || !naturalHeight.value || !frameWidth.value) return {}; const scale = Math.min(frameWidth.value / naturalWidth.value, 320 / naturalHeight.value), width = naturalWidth.value * scale, height = naturalHeight.value * scale; return { width: `${width}px`, height: `${height}px`, left: `${(frameWidth.value - width) / 2}px`, top: `${(320 - height) / 2}px` }; });
function imageLoaded(event: Event) { const node = event.target as HTMLImageElement; naturalWidth.value = node.naturalWidth; naturalHeight.value = node.naturalHeight; if (frame.value) frameWidth.value = frame.value.clientWidth; }
watch(() => props.activeRegionIds?.join('|'), (value) => { if (value) showRegions.value = true; });
onMounted(() => { if (frame.value) frameWidth.value = frame.value.clientWidth; if (typeof ResizeObserver !== 'undefined') { observer = new ResizeObserver(() => { if (frame.value) frameWidth.value = frame.value.clientWidth; }); if (frame.value) observer.observe(frame.value); } });
const session = useLiveSession(), api = useRecognitionApi(), url = ref(""), error = ref(""), loading = ref(false);
let controller: AbortController | undefined, sequence = 0;
function clear() { if (url.value) URL.revokeObjectURL(url.value); url.value = ""; }
async function load() {
  controller?.abort(); sequence++; clear(); error.value = ""; loading.value = false;
  if (!session.user || session.checking || session.error) return;
  const abort = new AbortController(); controller = abort; const ticket = ++sequence;
  loading.value = true;
  try { const blob = await api.file(props.jobId, props.fileId, abort.signal); if (ticket === sequence && !abort.signal.aborted) url.value = URL.createObjectURL(blob); }
  catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
  finally { if (ticket === sequence) loading.value = false; }
}
watch(() => [props.jobId, props.fileId, session.principalKey, session.scopeEpoch, session.checking, session.error, session.user?.id], () => void load(), { immediate: true });
onUnmounted(() => { sequence++; controller?.abort(); observer?.disconnect(); clear(); });
</script>
<template>
  <div class="recognition-source-image" v-loading="loading">
    <div ref="frame" class="source-frame">
      <el-image v-if="url" :src="url" :alt="alt || '原始题图'" :preview-src-list="[url]" preview-teleported fit="contain" @load="imageLoaded" />
      <p v-else-if="!error" class="muted">正在读取原图…</p>
      <svg v-if="url && showRegions && naturalWidth && visibleRegions.length" class="source-region-overlay" :style="overlayStyle" :viewBox="`0 0 ${naturalWidth} ${naturalHeight}`" aria-label="原图来源区域">
        <g v-for="(region, index) in visibleRegions" :key="region.id" role="button" tabindex="0" :aria-label="`原图区域 ${region.label}${region.kind === 'candidate' ? '（候选区域，并非精确定位）' : ''}`" :class="{ selected: activeRegionIds?.includes(region.id), candidate: region.kind === 'candidate' }" @click.stop="emit('region', region)" @keydown.enter.prevent="emit('region', region)" @keydown.space.prevent="emit('region', region)">
          <rect :x="region.bbox![0] * naturalWidth" :y="region.bbox![1] * naturalHeight" :width="(region.bbox![2] - region.bbox![0]) * naturalWidth" :height="(region.bbox![3] - region.bbox![1]) * naturalHeight" vector-effect="non-scaling-stroke" />
          <text :font-size="12 / Math.min(frameWidth / naturalWidth, 320 / naturalHeight)" :x="region.bbox![0] * naturalWidth + 3" :y="Math.min(naturalHeight - 2, region.bbox![1] * naturalHeight + 14 / Math.min(frameWidth / naturalWidth, 320 / naturalHeight))">{{ index + 1 }}</text>
          <title>{{ region.label }}</title>
        </g>
      </svg>
    </div>
    <el-checkbox v-if="visibleRegions.length" v-model="showRegions" class="region-toggle">显示来源区域（点击问题可高亮）</el-checkbox>
    <p v-if="showRegions && visibleRegions.some((region) => region.kind === 'candidate')" class="muted">虚线框是供核对的候选区域，并非问题的精确位置。</p>
    <p v-if="(hasSelection || activeRegionIds?.length) && !visibleRegions.some((region) => activeRegionIds?.includes(region.id))" class="muted">该项尚无可靠的精确位置，请核对整张原图。</p>
    <el-alert v-if="error" :title="error" type="warning" :closable="false"><el-button link @click="load">重新读取图片</el-button></el-alert>
  </div>
</template>
<style scoped>
.recognition-source-image { min-height: 90px; width: 100%; }.source-frame { position: relative; width: 100%; min-height: 90px; }.el-image { width: 100%; height: 320px; max-height: 320px; }:deep(.el-image__inner) { max-height: 320px; object-fit: contain; }.source-region-overlay { position: absolute; pointer-events: none; overflow: visible; }.source-region-overlay g { pointer-events: auto; cursor: pointer; }.source-region-overlay rect { fill: #0f766e0b; stroke: #0f766e; stroke-width: 1; }.source-region-overlay g.candidate rect { stroke-dasharray: 5 4; }.source-region-overlay g.selected rect { fill: #f5b84033; stroke: #b96c0c; stroke-width: 3; }.source-region-overlay g:focus { outline: none; }.source-region-overlay g:focus rect { stroke-width: 3; }.source-region-overlay text { font-weight: bold; fill: #0f766e; paint-order: stroke; stroke: white; stroke-width: 3; pointer-events: none; }.region-toggle { margin-top: 6px; }.muted { color: #61777c; font-size: 13px; }
</style>
