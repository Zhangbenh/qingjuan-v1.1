<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import type { StudentKnowledgePerformance } from "./types";
import KnowledgePerformanceBranch from "./KnowledgePerformanceBranch.vue";
import { indexKnowledgeNodes } from "./knowledge-performance";

const props = defineProps<{
  nodes: StudentKnowledgePerformance[];
  subject: string;
  selectedId?: string;
  initialNodeId?: string;
  unclassifiedCount: number;
}>();
const emit = defineEmits<{ select: [nodeId: string]; pointAnswers: [nodeId: string] }>();
const canvas = ref<HTMLElement>();
const track = ref<HTMLElement>();
const bookFilter = ref("");
const minZoom = 0.35;
const maxZoom = 2;
const zoom = ref(1);
const mapSize = ref({ width: 0, height: 1 });
const scaledWidth = computed(() => mapSize.value.width * zoom.value);
const scaledHeight = computed(() => mapSize.value.height * zoom.value);
const panning = ref(false);
let drag: { id: number; x: number; y: number; left: number; top: number } | undefined;
let preventClick = false;
let fitOnResize = true;

const tree = computed(() => indexKnowledgeNodes(props.nodes));

function children(parentId: string | null | undefined) {
  return parentId === undefined ? [] : tree.value.byParent.get(parentId) ?? [];
}

function firstLeaf(node: StudentKnowledgePerformance | undefined) {
  let leaf = node;
  while (leaf) {
    const child = children(leaf.nodeId)[0];
    if (!child) break;
    leaf = child;
  }
  return leaf;
}

const books = computed(() => children(null));
const filteredBooks = computed(() => books.value.filter(book => !bookFilter.value || book.nodeId === bookFilter.value));

function ancestors(start: StudentKnowledgePerformance | undefined) {
  const selected: Partial<Record<StudentKnowledgePerformance["nodeType"], StudentKnowledgePerformance>> = {};
  let node = start;
  while (node) {
    selected[node.nodeType] = node;
    node = node.parentId === null ? undefined : tree.value.byId.get(node.parentId);
  }
  return selected;
}

const requestedNode = computed(() => tree.value.byId.get(props.selectedId ?? ""));
const path = computed(() => ancestors(firstLeaf(requestedNode.value ?? books.value[0])));
const selectedIds = computed(() => new Set(Object.values(path.value).map(node => node.nodeId)));
const revealId = computed(() => requestedNode.value?.nodeId ?? path.value.book?.nodeId);

function select(nodeId: string) {
  const node = tree.value.byId.get(nodeId);
  const leaf = firstLeaf(node);
  if (leaf) emit("select", leaf.nodeId);
  if (node?.nodeType === "point") emit("pointAnswers", nodeId);
}

function chooseBook(event: Event) {
  const id = (event.target as HTMLSelectElement).value;
  bookFilter.value = id;
  if (id) select(id);
}

watch(books, value => {
  if (bookFilter.value && !value.some(book => book.nodeId === bookFilter.value)) bookFilter.value = "";
});

function measureMap() {
  const content = track.value;
  if (!content) return;
  const width = content.offsetWidth;
  const height = content.offsetHeight;
  if (mapSize.value.width !== width || mapSize.value.height !== height) mapSize.value = { width, height };
}

watch([canvas, track], ([viewport, content], _, onCleanup) => {
  if (!viewport || !content) return;
  const resize = () => {
    measureMap();
    if (fitOnResize && mapSize.value.width) zoom.value = fittedZoom(viewport);
  };
  resize();
  const observer = new ResizeObserver(resize);
  observer.observe(content);
  observer.observe(viewport);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

async function reveal(nodeId = revealId.value) {
  if (!canvas.value || !nodeId) return;
  if (bookFilter.value && ancestors(tree.value.byId.get(nodeId)).book?.nodeId !== bookFilter.value) {
    bookFilter.value = "";
    await nextTick();
  }
  measureMap();
  await nextTick();
  const viewport = canvas.value;
  if (!viewport) return;
  const node = viewport.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(nodeId)}"]`);
  if (!node) return;

  const frame = viewport.getBoundingClientRect();
  const item = node.getBoundingClientRect();
  const left = frame.left + viewport.clientLeft + 8;
  const top = frame.top + viewport.clientTop + 8;
  const right = left + viewport.clientWidth - 16;
  const bottom = top + viewport.clientHeight - 16;
  if (item.left < left || item.width > right - left) viewport.scrollLeft += item.left - left;
  else if (item.right > right) viewport.scrollLeft += item.right - right;
  if (item.top < top || item.height > bottom - top) viewport.scrollTop += item.top - top;
  else if (item.bottom > bottom) viewport.scrollTop += item.bottom - bottom;
}

async function setZoom(value: number, clientX?: number, clientY?: number) {
  const viewport = canvas.value;
  const content = track.value;
  const next = Math.max(minZoom, Math.min(maxZoom, value));
  if (!viewport || !content || next === zoom.value) return;
  fitOnResize = false;
  const frame = viewport.getBoundingClientRect();
  const item = content.getBoundingClientRect();
  const x = clientX ?? frame.left + viewport.clientWidth / 2;
  const y = clientY ?? frame.top + viewport.clientHeight / 2;
  const anchorX = (x - item.left) / zoom.value;
  const anchorY = (y - item.top) / zoom.value;
  zoom.value = next;
  await nextTick();
  if (viewport !== canvas.value || content !== track.value || zoom.value !== next) return;
  const scaled = content.getBoundingClientRect();
  viewport.scrollLeft += scaled.left + anchorX * next - x;
  viewport.scrollTop += scaled.top + anchorY * next - y;
}

function zoomWheel(event: WheelEvent) {
  if (!event.deltaY) return;
  event.preventDefault();
  const unit = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16
    : event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? canvas.value?.clientHeight ?? 1 : 1;
  void setZoom(zoom.value * Math.exp(-event.deltaY * unit * 0.0015), event.clientX, event.clientY);
}

function fittedZoom(viewport: HTMLElement) {
  return Math.max(minZoom, Math.min(1, viewport.clientWidth / mapSize.value.width));
}

function fitWidth() {
  if (canvas.value && mapSize.value.width) {
    void setZoom(fittedZoom(canvas.value));
    fitOnResize = true;
  }
}

function zoomByKey(event: KeyboardEvent) {
  if (event.target !== canvas.value || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "0") { event.preventDefault(); fitWidth(); }
  if (event.key === "+" || event.key === "=") { event.preventDefault(); void setZoom(zoom.value * 1.2); }
  if (event.key === "-") { event.preventDefault(); void setZoom(zoom.value / 1.2); }
}

function startPan(event: PointerEvent) {
  const viewport = canvas.value;
  if (event.button !== 0 || !event.isPrimary || !viewport) return;
  preventClick = false;
  const frame = viewport.getBoundingClientRect();
  const x = event.clientX - frame.left - viewport.clientLeft;
  const y = event.clientY - frame.top - viewport.clientTop;
  if (x < 0 || y < 0 || x >= viewport.clientWidth || y >= viewport.clientHeight) return;
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, left: viewport.scrollLeft, top: viewport.scrollTop };
}

function movePan(event: PointerEvent) {
  const viewport = canvas.value;
  if (!viewport || drag?.id !== event.pointerId) return;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (!panning.value) {
    if (Math.hypot(dx, dy) < 5) return;
    preventClick = true;
    panning.value = true;
    fitOnResize = false;
    viewport.setPointerCapture(event.pointerId);
  }
  viewport.scrollLeft = drag.left - dx;
  viewport.scrollTop = drag.top - dy;
}

function stopPan(event: PointerEvent) {
  if (drag?.id !== event.pointerId) return;
  drag = undefined;
  panning.value = false;
}

function guardClick(event: MouseEvent) {
  if (!preventClick || event.detail === 0) return;
  event.preventDefault();
  event.stopPropagation();
  preventClick = false;
}

watch([canvas, revealId], async ([viewport, id], [previousViewport, previousId]) => {
  if (!viewport) return;
  if (viewport === previousViewport) {
    if (id && id !== previousId) await reveal(id);
    return;
  }

  measureMap();
  fitOnResize = true;
  if (mapSize.value.width) zoom.value = fittedZoom(viewport);
  await nextTick();
  if (viewport !== canvas.value) return;
  viewport.scrollTo(0, 0);
  if (props.initialNodeId) await reveal(props.initialNodeId);
}, { flush: "post" });
defineExpose({ reveal });
</script>

<template>
  <section class="knowledge-panel" aria-label="知识点导图画布" data-testid="student-knowledge-map-panel">
    <header v-if="books.length" class="knowledge-heading">
      <div class="map-actions">
        <label v-if="books.length > 1" class="book-picker">
          册书
          <select :value="bookFilter" aria-label="册书" @change="chooseBook">
            <option value="">全部册书</option>
            <option v-for="book in books" :key="book.nodeId" :value="book.nodeId">{{ book.name }}</option>
          </select>
        </label>
        <div class="zoom-controls" role="group" aria-label="导图缩放">
          <div class="zoom-stepper">
            <button type="button" aria-label="缩小导图" :disabled="zoom <= minZoom" @click="setZoom(zoom / 1.2)">−</button>
            <output aria-label="导图缩放比例">{{ Math.round(zoom * 100) }}%</output>
            <button type="button" aria-label="放大导图" :disabled="zoom >= maxZoom" @click="setZoom(zoom * 1.2)">+</button>
          </div>
          <button type="button" @click="fitWidth">适应宽度</button>
        </div>
      </div>
    </header>

    <div
      v-if="filteredBooks.length"
      ref="canvas"
      class="knowledge-canvas"
      :class="{ 'is-panning': panning }"
      role="region"
      aria-label="横向知识导图"
      tabindex="0"
      data-testid="student-knowledge-map"
      @wheel="zoomWheel"
      @keydown="zoomByKey"
      @pointerdown="startPan"
      @pointermove="movePan"
      @pointerup="stopPan"
      @pointercancel="stopPan"
      @pointerleave="!panning && stopPan($event)"
      @lostpointercapture.self="stopPan"
      @click.capture="guardClick"
    >
      <div class="map-sizer" :style="{ width: `${scaledWidth}px`, height: `${scaledHeight}px` }">
        <div ref="track" class="map-track" :style="{ transform: `scale(${zoom})` }">
          <div class="map-levels" aria-hidden="true"><span>科目 · 册书</span><span>单元</span><span>课时</span><span>知识点</span></div>
          <KnowledgePerformanceBranch
            kind="book"
            :subject="subject"
            :nodes="filteredBooks"
            :children-by-parent="tree.byParent"
            :selected-ids="selectedIds"
            @select="select"
          />
        </div>
      </div>
    </div>
    <p v-else class="knowledge-empty">暂无可按知识点归类的正式评分</p>
    <div v-if="filteredBooks.length || unclassifiedCount" class="map-notes">
      <span v-if="filteredBooks.length">滚轮缩放 · 拖动平移</span>
      <span v-if="unclassifiedCount">历史未归类{{ unclassifiedCount }}题次</span>
    </div>
  </section>
</template>

<style scoped>
.knowledge-panel {
  min-width: 0;
  padding: 16px;
  border: 1px solid #dfe8e5;
  border-radius: 8px;
  background: #fff;
  container-type: inline-size;
}
.knowledge-heading {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin-bottom: 12px;
}
.map-actions, .book-picker, .zoom-controls, .zoom-stepper { display: flex; align-items: center; gap: 8px; min-width: 0; }
.map-actions, .zoom-controls { flex-wrap: wrap; }
.map-actions { gap: 8px 14px; }
.book-picker, .zoom-controls { color: #486661; font-size: 13px; }
.book-picker select, .zoom-controls button {
  min-width: 0;
  max-width: 32ch;
  min-height: 32px;
  padding: 4px 8px;
  border: 1px solid #c7d9d3;
  border-radius: 5px;
  background: #fff;
  color: #305a54;
  font: inherit;
}
.book-picker select { max-width: min(32ch, 70cqw); }
.zoom-controls output { min-width: 4ch; text-align: center; font-variant-numeric: tabular-nums; }
.zoom-controls button { cursor: pointer; }
.zoom-controls button:hover:not(:disabled) { background: #edf5f1; }
.zoom-controls button:disabled { opacity: .5; cursor: default; }
.knowledge-canvas {
  --book-width: 186px;
  --unit-width: 170px;
  --lesson-width: 188px;
  --point-width: 216px;
  --branch-gap: 35px;
  --branch-row-gap: 10px;
  --node-port: 19px;
  --branch-line: #9cb8ae;
  --selected-line: #438e7b;
  max-height: min(480px, 62vh);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
  border: 1px solid #e1ebe7;
  border-radius: 7px;
  background: #f5f9f7;
  touch-action: none;
  user-select: none;
  cursor: grab;
}
.knowledge-canvas.is-panning, .knowledge-canvas.is-panning :deep(button) { cursor: grabbing; }
.map-sizer { position: relative; min-width: 100%; overflow: clip; }
.map-track {
  position: absolute;
  inset-block-start: 0;
  inset-inline-start: 0;
  box-sizing: content-box;
  width: calc(var(--book-width) + var(--unit-width) + var(--lesson-width) + var(--point-width) + 3 * var(--branch-gap));
  padding: 12px 16px;
  transform-origin: top left;
}
.map-levels {
  display: grid;
  grid-template-columns: var(--book-width) var(--unit-width) var(--lesson-width) var(--point-width);
  gap: var(--branch-gap);
  padding-bottom: 5px;
  color: #4a6d66;
  font-size: 13px;
  font-weight: 600;
}
.map-levels span { padding-inline: 11px; }
.knowledge-canvas:focus-visible,
.book-picker select:focus-visible,
.zoom-controls button:focus-visible { outline: 2px solid #13766a; outline-offset: -2px; }
.knowledge-empty,
.map-notes { color: #556f6a; font-size: 13px; }
.map-notes { display: flex; flex-wrap: wrap; gap: 5px 15px; margin-top: 10px; }
@container (max-width: 720px) {
  .knowledge-canvas {
    --book-width: 149px;
    --unit-width: 130px;
    --lesson-width: 143px;
    --point-width: 166px;
    --branch-gap: 24px;
  }
  .map-track { padding-inline: 10px; }
}
</style>
