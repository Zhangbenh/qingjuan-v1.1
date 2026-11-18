<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useRecognitionApi } from "./api";
import { cropRect, imagePoint, neutralCropName, type CropPoint, type CropReplacement, type RecognitionCrop } from "./crop";
const props = defineProps<{ modelValue: boolean; jobId: string; fileId: string; targets: { key: string; label: string }[]; replacements: CropReplacement[]; disabled: boolean; applyCrop: (crop: RecognitionCrop) => Promise<boolean> }>();
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>();
const session = useLiveSession(), api = useRecognitionApi();
const url = ref(""), error = ref(""), loading = ref(false), applying = ref(false), target = ref("stem"), replacement = ref("");
const image = ref<HTMLImageElement | null>(null), start = ref<CropPoint | null>(null), end = ref<CropPoint | null>(null), width = ref(0), height = ref(0), dragging = ref(false);
const selection = computed(() => start.value && end.value ? cropRect(start.value, end.value, width.value, height.value) : null);
const overlay = computed(() => { const box = selection.value; return box ? { left: `${box.x / width.value * 100}%`, top: `${box.y / height.value * 100}%`, width: `${box.width / width.value * 100}%`, height: `${box.height / height.value * 100}%` } : {}; });
const paused = computed(() => props.disabled || session.checking || !!session.error || applying.value);
let sequence = 0, abort: AbortController | undefined, alive = true;
function clear() { if (url.value) URL.revokeObjectURL(url.value); url.value = ""; start.value = null; end.value = null; width.value = 0; height.value = 0; dragging.value = false; }
async function load() {
  abort?.abort(); const ticket = ++sequence; clear(); loading.value = false; error.value = "";
  if (!props.modelValue || !session.user || session.checking || session.error) return;
  const controller = new AbortController(); abort = controller; loading.value = true;
  try { const blob = await api.file(props.jobId, props.fileId, controller.signal); if (alive && ticket === sequence && !controller.signal.aborted) url.value = URL.createObjectURL(blob); }
  catch (failure) { if (ticket === sequence && !controller.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
  finally { if (ticket === sequence) loading.value = false; }
}
function point(event: PointerEvent) { const node = image.value; return node ? imagePoint(event.clientX, event.clientY, node.getBoundingClientRect(), width.value, height.value) : null; }
function begin(event: PointerEvent) { if (paused.value || !width.value || !height.value || event.button !== 0) return; const p = point(event); if (!p) return; event.preventDefault(); (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId); start.value = p; end.value = p; dragging.value = true; }
function move(event: PointerEvent) { if (dragging.value && !paused.value) end.value = point(event); }
function finish(event: PointerEvent) { if (!dragging.value) return; if (!paused.value) end.value = point(event); dragging.value = false; const node = event.currentTarget as HTMLElement; if (node.hasPointerCapture(event.pointerId)) node.releasePointerCapture(event.pointerId); }
async function apply() {
  const box = selection.value, node = image.value; if (!box || !node || paused.value || !props.targets.some((t) => t.key === target.value)) return;
  const ticket = sequence, owner = session.principalKey; applying.value = true; error.value = "";
  try {
    const canvas = document.createElement("canvas"); canvas.width = box.width; canvas.height = box.height;
    const context = canvas.getContext("2d"); if (!context) throw new Error("浏览器无法生成裁图，请更换浏览器后重试。");
    context.drawImage(node, box.x, box.y, box.width, box.height, 0, 0, box.width, box.height);
    const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob((result) => result ? resolve(result) : reject(new Error("裁图生成失败，原题保持不变。")), "image/png"));
    if (!alive || ticket !== sequence || owner !== session.principalKey || props.disabled || session.checking || !!session.error) return;
    const ok = await props.applyCrop({ file: new File([blob], `${neutralCropName(target.value)}.png`, { type: "image/png" }), target: target.value, replacement: replacement.value });
    if (ok && alive && owner === session.principalKey) emit('update:modelValue', false);
    else if (alive && owner === session.principalKey) error.value = "裁图尚未加入，请查看题目页面提示；当前选择保留。";
  } catch (failure) { if (alive && owner === session.principalKey) error.value = liveErrorMessage(failure); }
  finally { if (alive) applying.value = false; }
}
function close() { if (!applying.value) emit('update:modelValue', false); }
watch(() => [props.modelValue, props.jobId, props.fileId, session.principalKey], () => { target.value = props.targets[0]?.key ?? 'stem'; replacement.value = ''; void load(); }, { immediate: true });
watch(() => session.checking || !!session.error, (blocked) => { if (blocked) { dragging.value = false; return; } if (props.modelValue && !url.value) void load(); });
onUnmounted(() => { alive = false; sequence++; abort?.abort(); clear(); });
</script>
<template>
  <el-dialog :model-value="modelValue" title="从原图重新裁取配图" width="min(960px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!applying" :show-close="!applying" @update:model-value="close">
    <p>在原图上拖出完整范围，再选择放入题干或对应选项。这里只修改当前输入，保存草稿后才写入题库。</p>
    <el-alert v-if="error" :title="error" type="warning" :closable="false" />
    <div v-loading="loading" class="crop-source" :class="{ paused }">
      <div v-if="url" class="crop-stage" @pointerdown="begin" @pointermove="move" @pointerup="finish" @pointercancel="dragging = false">
        <img ref="image" :src="url" alt="原始题图，拖动选择配图范围" draggable="false" @load="width = image?.naturalWidth ?? 0; height = image?.naturalHeight ?? 0" />
        <div v-if="selection" class="crop-selection" :style="overlay" />
      </div>
      <p v-else class="muted">{{ loading ? '正在读取原图…' : '原图尚未读取' }} <el-button v-if="!loading" link @click="load">重新读取</el-button></p>
    </div>
    <p class="crop-size" role="status">{{ selection ? `当前范围：${selection.width} × ${selection.height} 像素` : '请拖动选中配图的完整范围，避免切掉边缘。' }}</p>
    <el-form label-position="top" class="crop-controls" @submit.prevent>
      <el-form-item label="放入位置"><el-select v-model="target" aria-label="裁图放入位置" :disabled="paused"><el-option v-for="item in targets" :key="item.key" :value="item.key" :label="item.label" /></el-select></el-form-item>
      <el-form-item label="替换已有图片（可选）"><el-select v-model="replacement" aria-label="裁图替换图片" :disabled="paused"><el-option value="" label="保留原图片，新增裁图" /><el-option v-for="item in replacements" :key="item.key" :value="item.key" :label="item.label" /></el-select></el-form-item>
    </el-form>
    <p class="muted">替换只移除所选图片块，保留文字。每道题仍最多四张不同图片；可先把错误的题干图替换成选项A，再继续裁取其他选项。</p>
    <template #footer><el-button :disabled="applying" @click="close">取消</el-button><el-button type="primary" :disabled="paused || !selection" :loading="applying" @click="apply">加入当前草稿</el-button></template>
  </el-dialog>
</template>
<style scoped>
.crop-source { min-height: 90px; overflow: auto; margin-top: 16px; padding: 6px; background: #f1f5f4; }.crop-stage { position: relative; width: fit-content; max-width: 100%; margin: auto; cursor: crosshair; touch-action: none; user-select: none; }.crop-stage img { display: block; width: auto; max-width: 100%; height: auto; max-height: 460px; pointer-events: none; }.crop-selection { position: absolute; border: 2px solid #0f766e; box-sizing: border-box; background: #0f766e22; pointer-events: none; }.paused { opacity: .6; }.crop-size,.muted { color: #61777c; font-size: 13px; line-height: 1.8; }.crop-controls { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }.crop-controls :deep(.el-select) { width: 100%; }
</style>
