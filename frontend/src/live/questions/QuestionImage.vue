<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { showImageCaption } from "../recognitions/quality";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useQuestionApi } from "./api";
import type { MediaAsset } from "./types";
const props = defineProps<{ mediaId: string; alt?: string; asset?: MediaAsset; lazy?: boolean }>();
const api = useQuestionApi(), session = useLiveSession();
const url = ref(""), loading = ref(false), error = ref("");
const figure = ref<HTMLElement | null>(null), active = ref(!props.lazy);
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
onUnmounted(() => { revision++; observer?.disconnect(); controller?.abort(); clear(); });
</script>
<template>
  <figure ref="figure" class="question-image">
    <img v-if="source" :src="source" :alt="alt || '题目配图'" @error="error = '图片加载失败，请重试读取。'" />
    <div v-else class="image-placeholder" role="status">{{ !active ? '滚动至此处时读取图片' : loading ? '正在读取图片…' : asset?.status === 'validating' ? '正在验证图片…' : error || asset?.error || '图片尚未上传' }}</div>
    <figcaption v-if="showImageCaption(alt)">{{ alt }}</figcaption>
    <div v-if="error" class="image-error" role="alert">{{ error }} <el-button link type="primary" @click="load">重试读取图片</el-button></div>
  </figure>
</template>
<style scoped>
.question-image { margin: 12px 0; max-width: 100%; }
img { display: block; max-width: 100%; max-height: 320px; object-fit: contain; border: 1px solid #e1e9e7; border-radius: 6px; }
.image-placeholder { min-height: 80px; padding: 20px; background: #f4f7f7; border: 1px dashed #cbd9d7; color: #617b7d; }
figcaption { color: #72868c; font-size: 12px; margin-top: 6px; }
.image-error { color: #a45636; font-size: 12px; }
</style>
