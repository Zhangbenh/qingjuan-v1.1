import { ref, watch, onUnmounted, type Ref } from "vue";
import { api } from "../../data/api";
export function useMedia(ids: Ref<string[]>) {
  const urls = ref<string[]>([]);
  let revision = 0;
  function clear() {
    urls.value.forEach(URL.revokeObjectURL);
    urls.value = [];
  }
  watch(
    ids,
    async (value) => {
      const current = ++revision;
      const blobs = await Promise.all(
        value.map((id) => api.getMedia(id).catch(() => undefined)),
      );
      if (current !== revision) return;
      clear();
      urls.value = blobs
        .filter((b): b is Blob => !!b)
        .map((b) => URL.createObjectURL(b));
    },
    { immediate: true, deep: true },
  );
  onUnmounted(() => {
    revision++;
    clear();
  });
  return urls;
}
