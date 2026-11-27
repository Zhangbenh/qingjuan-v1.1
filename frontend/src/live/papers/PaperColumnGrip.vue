<script setup lang="ts">
import { ref } from "vue";

const props = defineProps<{
  label: string;
  controls: string;
  width: number;
  minimum: number;
  maximum: number;
  direction: 1 | -1;
}>();
const emit = defineEmits<{ resize: [width: number]; reset: [] }>();
const dragging = ref(false);
let drag: { pointerId: number; startX: number; startWidth: number } | undefined;

function resize(width: number) {
  const next = Math.min(props.maximum, Math.max(props.minimum, width));
  if (next !== props.width) emit("resize", next);
}
function start(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || drag) return;
  const grip = event.currentTarget as HTMLElement;
  event.preventDefault();
  grip.focus({ preventScroll: true });
  grip.setPointerCapture(event.pointerId);
  drag = { pointerId: event.pointerId, startX: event.clientX, startWidth: props.width };
  dragging.value = true;
}
function move(event: PointerEvent) {
  if (drag?.pointerId !== event.pointerId) return;
  resize(drag.startWidth + (event.clientX - drag.startX) * props.direction);
}
function stop(event: PointerEvent) {
  if (drag?.pointerId !== event.pointerId) return;
  drag = undefined;
  dragging.value = false;
}
function keyboard(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  const inputs: Record<string, number> = {
    ArrowLeft: props.width - 16 * props.direction,
    ArrowRight: props.width + 16 * props.direction,
    Home: props.minimum,
    End: props.maximum,
  };
  const requested = inputs[event.key];
  if (typeof requested !== "number") return;
  event.preventDefault();
  resize(requested);
}
</script>

<template>
  <div class="column-grip" :class="{ dragging }" role="separator" tabindex="0" aria-orientation="vertical"
    :aria-label="label" :aria-controls="controls" :aria-valuemin="Math.ceil(minimum)" :aria-valuemax="Math.floor(maximum)"
    :aria-valuenow="Math.floor(width)" :aria-valuetext="`${Math.floor(width)} 像素`" title="拖动调整宽度，双击恢复默认"
    @pointerdown="start" @pointermove="move" @pointerup="stop" @pointercancel="stop" @lostpointercapture="stop"
    @keydown="keyboard" @dblclick="emit('reset')" />
</template>

<style scoped>
.column-grip { display: grid; place-items: center; min-width: 0; cursor: col-resize; touch-action: none; user-select: none; }
.column-grip::before { content: ""; width: 4px; height: 30px; border-radius: 999px; background: #9cafb3; }
.column-grip:hover, .column-grip:focus-visible, .column-grip.dragging { background: #e1efed; }
.column-grip:hover::before, .column-grip:focus-visible::before, .column-grip.dragging::before { background: #0f766e; }
.column-grip:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
</style>
