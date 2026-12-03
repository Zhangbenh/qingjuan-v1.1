<script setup lang="ts">
import { computed } from "vue";
import { scoreTone } from "./score-bands";
import type { StudentKnowledgePerformance } from "./types";

const props = defineProps<{
  kind: StudentKnowledgePerformance["nodeType"];
  subject?: string;
  nodes: StudentKnowledgePerformance[];
  childrenByParent: ReadonlyMap<string | null, StudentKnowledgePerformance[]>;
  selectedIds: ReadonlySet<string>;
}>();
const emit = defineEmits<{ select: [nodeId: string] }>();
const labels = { book: "册书", unit: "单元", lesson: "课时", point: "知识点" };
const childKinds = { book: "unit", unit: "lesson", lesson: "point", point: undefined } as const;
const childKind = computed(() => childKinds[props.kind]);
const branches = computed(() => props.nodes.map(node => ({
  node,
  selected: props.selectedIds.has(node.nodeId),
  children: props.childrenByParent.get(node.nodeId) ?? [],
})));
</script>

<template>
  <ul class="map-level" :class="`map-level--${kind}`" :aria-label="labels[kind]" :data-testid="`student-knowledge-${kind}`">
    <li v-for="{ node, selected, children } in branches" :key="node.nodeId" class="map-branch" :class="{ 'is-selected': selected }">
      <div class="map-node-wrap">
        <button
          type="button"
          class="map-node"
          :data-tone="scoreTone(node.rate)"
          :data-node-id="node.nodeId"
          :aria-pressed="selected"
          :aria-haspopup="kind === 'point' ? 'dialog' : undefined"
          @click="emit('select', node.nodeId)"
        >
          <span class="node-name">{{ kind === 'book' && subject ? `${subject} · ${node.name}` : node.name }}</span>
          <strong>{{ node.rate }}%</strong>
          <span class="answer-count">{{ node.answerCount }} 题次</span>
        </button>
      </div>
      <div v-if="childKind && children.length" class="map-descendants" :class="{ 'is-selected': selected }">
        <KnowledgePerformanceBranch
          :kind="childKind"
          :nodes="children"
          :children-by-parent="childrenByParent"
          :selected-ids="selectedIds"
          @select="emit('select', $event)"
        />
      </div>
    </li>
  </ul>
</template>

<style scoped src="./student-score-bands.css"></style>

<style scoped>
.map-level { display: flex; flex-direction: column; gap: var(--branch-row-gap); margin: 0; padding: 0; list-style: none; }
.map-branch { position: relative; display: flex; align-items: flex-start; }
.map-node-wrap { position: relative; flex: none; }
.map-level--book > .map-branch > .map-node-wrap { width: var(--book-width); }
.map-level--unit > .map-branch > .map-node-wrap { width: var(--unit-width); }
.map-level--lesson > .map-branch > .map-node-wrap { width: var(--lesson-width); }
.map-level--point > .map-branch > .map-node-wrap { width: var(--point-width); }
.map-descendants { position: relative; margin-inline-start: var(--branch-gap); }

.map-descendants::before,
.map-level:not(.map-level--book) > .map-branch > .map-node-wrap::before {
  content: "";
  position: absolute;
  inset-block-start: var(--node-port);
  inset-inline-end: 100%;
  width: calc(var(--branch-gap) / 2);
  border-top: 2px solid var(--branch-line);
  pointer-events: none;
}
.map-descendants::before {
  margin-inline-end: calc(var(--branch-gap) / 2);
}
.map-level:not(.map-level--book) > .map-branch::before {
  content: "";
  position: absolute;
  inset-block: 0 calc(-1 * var(--branch-row-gap));
  inset-inline-start: calc(var(--branch-gap) / -2);
  border-inline-start: 2px solid var(--branch-line);
  pointer-events: none;
}
.map-level:not(.map-level--book) > .map-branch:first-child::before { inset-block-start: var(--node-port); }
.map-level:not(.map-level--book) > .map-branch:last-child::before { inset-block-end: calc(100% - var(--node-port)); }
.map-descendants.is-selected::before,
.map-level:not(.map-level--book) > .map-branch.is-selected > .map-node-wrap::before { border-color: var(--selected-line); }

.map-node {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 8px;
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--score-border, #ceddd7);
  border-radius: 8px;
  background: var(--score-bg, #fff);
  color: var(--score-ink, #35544f);
  text-align: start;
  font: inherit;
  font-size: 13px;
  line-height: 1.4;
  cursor: pointer;
}
.map-node:hover { border-color: currentColor; }
.map-node[aria-pressed="true"] { box-shadow: inset 0 0 0 1px var(--selected-line); border-color: var(--selected-line); }
.map-node[aria-pressed="true"] .node-name { font-weight: 600; }
.map-node:focus-visible { outline: 2px solid #13766a; outline-offset: -2px; }
.node-name { overflow-wrap: anywhere; }
.answer-count { grid-column: 1 / -1; font-size: 12px; }
</style>
