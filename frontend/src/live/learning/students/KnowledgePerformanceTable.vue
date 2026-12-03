<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { scoreTone } from "./score-bands";
import { indexKnowledgeNodes } from "./knowledge-performance";
import type { StudentKnowledgePerformance } from "./types";

const props = defineProps<{
  subject: string;
  nodes: StudentKnowledgePerformance[];
  selectedId?: string;
  unclassifiedCount: number;
}>();
const emit = defineEmits<{ select: [nodeId: string]; showMap: [] }>();
const viewport = ref<HTMLElement>();
const header = ref<HTMLElement>();
const expanded = ref(new Set<string>());
const activeId = ref<string>();
const indentation = { book: 0, unit: 0, lesson: 1, point: 2 };

const tree = computed(() => indexKnowledgeNodes(props.nodes));

function visibleRows(parentId: string): { node: StudentKnowledgePerformance; hasChildren: boolean }[] {
  return (tree.value.byParent.get(parentId) ?? []).flatMap(node => {
    const hasChildren = !!tree.value.byParent.get(node.nodeId)?.length;
    const row = { node, hasChildren };
    return hasChildren && expanded.value.has(node.nodeId) ? [row, ...visibleRows(node.nodeId)] : [row];
  });
}

const groups = computed(() => (tree.value.byParent.get(null) ?? []).flatMap(book => {
  const rows = visibleRows(book.nodeId);
  return rows.length ? [{ book, rows }] : [];
}));

function activate(nodeId: string, hasChildren: boolean) {
  if (hasChildren) {
    if (expanded.value.has(nodeId)) expanded.value.delete(nodeId);
    else expanded.value.add(nodeId);
    return;
  }
  activeId.value = nodeId;
  emit("select", nodeId);
}

async function reveal(nodeId: string) {
  const target = tree.value.byId.get(nodeId);
  const node = target?.nodeType === "book" ? tree.value.byParent.get(nodeId)?.[0] : target;
  if (!node) return;
  activeId.value = node.nodeId;

  let parent = node.parentId ? tree.value.byId.get(node.parentId) : undefined;
  while (parent && parent.nodeType !== "book") {
    expanded.value.add(parent.nodeId);
    parent = parent.parentId ? tree.value.byId.get(parent.parentId) : undefined;
  }

  await nextTick();
  const area = viewport.value;
  const row = area?.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(node.nodeId)}"]`);
  if (!area || !row) return;
  const frame = area.getBoundingClientRect();
  const item = row.getBoundingClientRect();
  const top = frame.top + area.clientTop + (header.value?.offsetHeight ?? 0);
  const bottom = frame.top + area.clientTop + area.clientHeight;
  if (item.top < top || item.height > bottom - top) area.scrollTop += item.top - top;
  else if (item.bottom > bottom) area.scrollTop += item.bottom - bottom;
}

const target = computed(() => props.selectedId && tree.value.byId.has(props.selectedId) ? props.selectedId : undefined);
watch(target, nodeId => {
  if (nodeId) return reveal(nodeId);
  activeId.value = undefined;
}, { immediate: true, flush: "post" });

</script>

<template>
  <section class="knowledge-performance" aria-label="知识点表现" data-testid="student-learning-knowledge">
    <header class="performance-heading">
      <h2>知识点表现</h2>
      <button v-if="groups.length" type="button" class="open-map" @click="emit('showMap')">查看导图</button>
    </header>

    <div
      v-if="groups.length"
      ref="viewport"
      class="table-viewport"
      role="region"
      aria-label="分层成绩表滚动区域"
      tabindex="0"
      data-testid="student-knowledge-table-scroll"
    >
      <table class="performance-table" aria-label="分层成绩表">
        <colgroup><col><col class="rate-column"><col class="count-column"></colgroup>
        <thead ref="header">
          <tr><th scope="col">单元 / 课时 / 考点</th><th scope="col">得分率</th><th scope="col">已评题数</th></tr>
        </thead>
        <tbody v-for="{ book, rows } in groups" :key="book.nodeId">
          <tr class="book-heading"><th scope="rowgroup" colspan="3">{{ subject }} · {{ book.name }}</th></tr>
          <tr
            v-for="{ node, hasChildren } in rows"
            :key="node.nodeId"
            class="knowledge-row"
            :data-node-id="node.nodeId"
            :data-kind="node.nodeType"
            :data-selected="activeId === node.nodeId || undefined"
          >
            <th scope="row" class="row-heading">
              <button
                type="button"
                class="row-toggle"
                :style="{ '--depth': indentation[node.nodeType] }"
                :aria-expanded="hasChildren ? expanded.has(node.nodeId) : undefined"
                :aria-pressed="!hasChildren ? activeId === node.nodeId : undefined"
                :aria-haspopup="node.nodeType === 'point' ? 'dialog' : undefined"
                @click="activate(node.nodeId, hasChildren)"
              >
                <span aria-hidden="true" class="tree-indicator" :class="{ 'has-children': hasChildren }"></span>
                <span>{{ node.name }}</span>
              </button>
            </th>
            <td><span class="rate-chip" :data-tone="scoreTone(node.rate)">{{ node.rate }}%</span></td>
            <td class="answer-count">{{ node.answerCount }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="empty-state">暂无可按知识点归类的正式评分</p>
    <p v-if="unclassifiedCount" class="unclassified">历史未归类{{ unclassifiedCount }}题次</p>
  </section>
</template>

<style scoped src="./student-score-bands.css"></style>

<style scoped>
.knowledge-performance {
  min-width: 0;
  padding: 16px;
  border: 1px solid #dfe8e5;
  border-radius: 8px;
  background: #fff;
  container-type: inline-size;
}
.performance-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px; }
.performance-heading h2 { margin: 0; color: #294b47; font-size: 17px; }
.open-map {
  min-height: 32px;
  padding: 4px 10px;
  border: 1px solid #c7d9d3;
  border-radius: 5px;
  background: #fff;
  color: #305a54;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.open-map:hover { background: #edf5f1; }
.table-viewport { max-height: min(640px, 75vh); overflow: auto; border: 1px solid #e1ebe7; border-radius: 7px; }
.performance-table {
  width: 100%;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  color: #35544f;
  font-size: 13px;
  --indent: 15px;
}
.performance-table th, .performance-table td { padding: 7px 9px; border-bottom: 1px solid #edf2f0; }
.performance-table thead { position: sticky; top: 0; z-index: 1; background: #eef5f1; }
.performance-table thead th { text-align: end; font-weight: 600; }
.performance-table thead th:first-child { text-align: start; }
.rate-column { width: 82px; }
.count-column { width: 78px; }
.book-heading th { background: #f7faf8; color: #244c44; text-align: start; overflow-wrap: anywhere; }
.performance-table .row-heading { padding: 0; }
.knowledge-row[data-kind="point"] .row-toggle { font-weight: 400; }
.knowledge-row[data-selected] { background: #e8f4ee; }
.knowledge-row:hover:not([data-selected]) { background: #f7faf8; }
.row-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-height: 38px;
  padding: 7px 7px 7px calc(9px + var(--depth) * var(--indent));
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  font-weight: 600;
  text-align: start;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.tree-indicator { display: inline-flex; flex: 0 0 10px; justify-content: center; }
.tree-indicator.has-children::before {
  content: "";
  width: 6px;
  height: 6px;
  border-right: 1.5px solid currentColor;
  border-top: 1.5px solid currentColor;
  transform: rotate(45deg);
}
.row-toggle[aria-expanded="true"] .tree-indicator::before { transform: translateY(-1px) rotate(135deg); }
.performance-table td { text-align: end; font-variant-numeric: tabular-nums; }
.answer-count { color: #4d655f; }
.rate-chip {
  display: inline-block;
  min-width: 5ch;
  padding: 2px 4px;
  border: 1px solid var(--score-border, #dce3e7);
  border-radius: 4px;
  background: var(--score-bg, #f3f5f7);
  color: var(--score-ink, #4d626d);
  text-align: center;
  font-weight: 600;
  white-space: nowrap;
}
.table-viewport:focus-visible, .open-map:focus-visible, .row-toggle:focus-visible { outline: 2px solid #13766a; outline-offset: -2px; }
.empty-state, .unclassified { color: #556f6a; font-size: 13px; margin: 10px 0 0; }
@container (max-width: 390px) {
  .performance-table { --indent: 10px; }
  .performance-table th, .performance-table td { padding-inline: 6px; }
  .performance-table .row-heading { padding-inline: 0; }
  .rate-column { width: 66px; }
  .count-column { width: 62px; }
}
</style>
