import { ref, onMounted, onUnmounted } from "vue";
import { subscribeChanges } from "../../data/api";
export function useResource<T>(loader: () => Promise<T>) {
  const data = ref<T | null>(null),
    loading = ref(true),
    error = ref("");
  let version = 0,
    disposed = false,
    timer: ReturnType<typeof setTimeout> | undefined;
  async function reload() {
    const current = ++version;
    loading.value = true;
    error.value = "";
    try {
      const result = await loader();
      if (!disposed && current === version) data.value = result as any;
    } catch (e) {
      if (current === version)
        error.value = e instanceof Error ? e.message : "读取失败，请重试";
    } finally {
      if (current === version) loading.value = false;
    }
  }
  const unsubscribe = subscribeChanges(() => {
    clearTimeout(timer);
    timer = setTimeout(reload, 60);
  });
  onMounted(reload);
  onUnmounted(() => {
    disposed = true;
    unsubscribe();
    clearTimeout(timer);
  });
  return { data, loading, error, reload };
}
