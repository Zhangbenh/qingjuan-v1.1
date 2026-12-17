import { onMounted, onUnmounted, ref } from "vue";
import { viewportBand, type ViewportBand } from "./responsive";

export function useViewportBand() {
  const read = (): ViewportBand => viewportBand(window.innerWidth);
  const band = ref<ViewportBand>(typeof window === "undefined" ? "desktop" : read());
  const onResize = () => { band.value = read(); };
  onMounted(() => {
    onResize();
    window.addEventListener("resize", onResize);
  });
  onUnmounted(() => window.removeEventListener("resize", onResize));
  return band;
}
