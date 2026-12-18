<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { showImageCaption } from "../recognitions/quality";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { PHONE_MAX } from "../layout/responsive";
import { useViewportBand } from "../layout/use-viewport";
import { useQuestionApi } from "./api";
import type { MediaAsset } from "./types";
const props = defineProps<{ mediaId: string; alt?: string; asset?: MediaAsset; lazy?: boolean }>();
const api = useQuestionApi(), session = useLiveSession();
const url = ref(""), loading = ref(false), error = ref("");
const figure = ref<HTMLElement | null>(null), active = ref(!props.lazy), preview = ref(false);
const band = useViewportBand();
const canEnlarge = computed(() => band.value === "phone" && typeof document !== "undefined" && document.body.classList.contains("qj-student") && window.innerWidth <= PHONE_MAX);
function onPreviewKey(event: KeyboardEvent) { if (event.key === "Escape") preview.value = false; }
let observer: IntersectionObserver | undefined;
const source = computed(() => props.asset?.previewUrl || url.value);
let revision = 0, controller: AbortController | undefined;
function clear() { if (url.value) URL.revokeObjectURL(url.value); url.value = ""; }
async function load() {
  controller?.abort(); clear(); const ticket = ++revision; error.value = ""; loading.value = false;
  if (!active.value || props.asset?.previewUrl || !props.mediaId || !session.user || session.checking || session.error) return;
  const abort = new AbortController(); controller = abort; loading.value = true;
  try {
    const blob = await api.image(props.mediaId, abort.signal);
    if (ticket === revision && !abort.signal.aborted) url.value = URL.createObjectURL(blob);
  } catch (failure) { if (ticket === revision && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
  finally { if (ticket === revision) loading.value = false; }
}
watch(() => JSON.stringify([active.value, props.mediaId, props.asset?.previewUrl, session.user?.id, session.scopeEpoch]), load, { immediate: true });
onMounted(() => {
  if (!props.lazy) return;
  if (typeof IntersectionObserver === "undefined") { active.value = true; return; }
  observer = new IntersectionObserver((entries) => { if (entries.some((entry) => entry.isIntersecting)) { active.value = true; observer?.disconnect(); } }, { rootMargin: "200px" });
  if (figure.value) observer.observe(figure.value);
});
watch(preview, (open) => {
  if (typeof window === "undefined") return;
  if (open) window.addEventListener("keydown", onPreviewKey);
  else window.removeEventListener("keydown", onPreviewKey);
});
watch(canEnlarge, (open) => { if (!open) preview.value = false; });
onUnmounted(() => { revision++; observer?.disconnect(); controller?.abort(); clear(); if (typeof window !== "undefined") window.removeEventListener("keydown", onPreviewKey); });
</script>
<template>
  <figure ref="figure" class="question-image">
    <button v-if="source && canEnlarge" type="button" class="question-image-open" :aria-label="`放大查看${alt || '题目配图'}`" @click="preview = true">
      <img :src="source" :alt="alt || '题目配图'" @error="error = '图片加载失败，请重试读取。'" />
    </button>
    <img v-else-if="source" :src="source" :alt="alt || '题目配图'" @error="error = '图片加载失败，请重试读取。'" />
    <div v-else class="image-placeholder" role="status">{{ !active ? '滚动至此处时读取图片' : loading ? '正在读取图片…' : asset?.status === 'validating' ? '正在验证图片…' : error || asset?.error || '图片尚未上传' }}</div>
    <figcaption v-if="showImageCaption(alt)">{{ alt }}</figcaption>
    <div v-if="error" class="image-error" role="alert">{{ error }} <el-button link type="primary" @click="load">重试读取图片</el-button></div>
    <Teleport to="body">
      <div v-if="preview" class="question-lightbox" role="dialog" aria-modal="true" aria-label="题目配图预览" data-testid="question-image-lightbox" @click.self="preview = false">
        <button type="button" class="question-lightbox-close" @click="preview = false">关闭</button>
        <img :src="source" :alt="alt || '题目配图'" />
      </div>
    </Teleport>
  </figure>
</template>
<style scoped>
.question-image { margin: 12px 0; max-width: 100%; }
img { display: block; max-width: 100%; max-height: 320px; object-fit: contain; border: 1px solid #e1e9e7; border-radius: 6px; }
.image-placeholder { min-height: 80px; padding: 20px; background: #f4f7f7; border: 1px dashed #cbd9d7; color: #617b7d; }
figcaption { color: #72868c; font-size: 12px; margin-top: 6px; }
.image-error { color: #a45636; font-size: 12px; }
.question-image-open { display: block; width: 100%; margin: 0; padding: 0; border: 0; background: transparent; text-align: left; }
.question-lightbox { position: fixed; inset: 0; z-index: 5000; display: flex; align-items: center; justify-content: center; padding: 64px 12px 12px; background: #173239d9; }
.question-lightbox img { display: block; max-width: 100%; max-height: calc(100dvh - 88px); width: auto; height: auto; object-fit: contain; background: #fff; border-radius: 6px; }
.question-lightbox-close { position: absolute; top: 12px; right: 12px; min-width: 44px; min-height: 44px; border: 0; border-radius: 6px; background: #fff; color: #173239; font-size: 14px; }
</style>
