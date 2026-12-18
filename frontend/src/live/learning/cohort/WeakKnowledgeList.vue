<script setup lang="ts">
import { computed } from "vue";
import { scoreTone } from "../students/score-bands";
import { knowledgePath, viewLabels, weaknessLabels, weakRows } from "./knowledge";
import type { CohortKnowledgeNode, KnowledgeView } from "./types";

const props = defineProps<{
  nodes: CohortKnowledgeNode[];
  view: KnowledgeView;
  unclassifiedCount: number;
  selectedId?: string;
}>();
const emit = defineEmits<{ select: [nodeId: string]; "update:view": [view: KnowledgeView] }>();
const rows = computed(() => weakRows(props.nodes, props.view));
</script>
<template>
  <section class="weak-knowledge" data-testid="weak-knowledge" aria-label="薄弱知识点">
    <div class="view-switch" role="group" aria-label="知识点层级">
      <button v-for="(label, key) in viewLabels" :key="key" type="button" :aria-pressed="view === key" @click="emit('update:view', key)">{{ label }}</button>
    </div>
    <p v-if="unclassifiedCount" class="unclassified">另有 {{ unclassifiedCount }} 次已评作答缺少完整的单元、课时、知识点快照，单独计为未归类，不并入下面的得分率。</p>
    <ol v-if="rows.length" class="weak-list">
      <li v-for="node in rows" :key="node.nodeId">
        <button v-if="node.nodeType === 'point'" type="button" class="weak-row" :class="scoreTone(node.rate)" :aria-pressed="selectedId === node.nodeId" :data-node-id="node.nodeId" @click="emit('select', node.nodeId)">
          <span class="weak-name"><strong>{{ node.name }}</strong><small v-if="knowledgePath(nodes, node)">{{ knowledgePath(nodes, node) }}</small></span>
          <span class="weak-rate">{{ node.rate }}%</span>
          <span class="weak-meta">已评 {{ node.answerCount }} · {{ node.studentCount }} 人</span>
          <span v-if="node.weakness && node.weakness !== 'stable'" class="weak-flag">{{ weaknessLabels[node.weakness] }}</span>
          <span v-if="node.classRates?.length" class="class-rates">
            <span v-for="item in node.classRates" :key="item.classId" class="class-rate"><span>{{ item.className }} {{ item.rate === null ? "—" : `${item.rate}%` }}</span><span class="class-track"><span class="class-fill" :style="{ width: `${item.rate ?? 0}%` }"></span></span></span>
          </span>
        </button>
        <div v-else class="weak-row static" :class="scoreTone(node.rate)">
          <span class="weak-name"><strong>{{ node.name }}</strong><small v-if="knowledgePath(nodes, node)">{{ knowledgePath(nodes, node) }}</small></span>
          <span class="weak-rate">{{ node.rate }}%</span>
          <span class="weak-meta">已评 {{ node.answerCount }} · {{ node.studentCount }} 人</span>
          <span v-if="node.weakness && node.weakness !== 'stable'" class="weak-flag">{{ weaknessLabels[node.weakness] }}</span>
          <span v-if="node.classRates?.length" class="class-rates">
            <span v-for="item in node.classRates" :key="item.classId" class="class-rate"><span>{{ item.className }} {{ item.rate === null ? "—" : `${item.rate}%` }}</span><span class="class-track"><span class="class-fill" :style="{ width: `${item.rate ?? 0}%` }"></span></span></span>
          </span>
        </div>
      </li>
    </ol>
    <p v-else class="weak-empty">此范围暂无按{{ viewLabels[view] }}归类的正式评分。</p>
  </section>
</template>
<style scoped>
.weak-knowledge { min-width: 0; }
.view-switch { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.view-switch button { min-height: 36px; border: 1px solid #d5e3e0; background: #fff; color: #365955; border-radius: 999px; padding: 0 12px; }
.view-switch button[aria-pressed="true"] { background: #0f766e; color: #fff; border-color: #0f766e; }
.unclassified, .weak-empty { color: #5d7478; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.weak-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.weak-row { width: 100%; min-width: 0; display: grid; grid-template-columns: minmax(0, 1.6fr) auto auto; gap: 8px 12px; align-items: center; text-align: left; padding: 10px 12px; border: 1px solid #e1ebe8; border-radius: 10px; background: #fff; color: inherit; }
.weak-row.low { border-color: #f3c7c3; background: #fff7f6; }
.weak-row.fair { border-color: #f3dfb6; background: #fffaf1; }
.weak-row.steady { border-color: #d5e6c8; }
.weak-row.strong { border-color: #c9e6df; }
button.weak-row { cursor: pointer; }
.weak-name { min-width: 0; display: flex; flex-direction: column; }
.weak-name strong, .weak-name small, .class-rate { overflow-wrap: anywhere; }
.weak-name small { color: #6b8286; }
.weak-rate { font-weight: 700; color: #9f1239; }
.weak-meta, .weak-flag { color: #526a72; font-size: 12px; }
.weak-flag { justify-self: start; padding: 2px 8px; border-radius: 999px; background: #fff1f2; color: #9f1239; }
.class-rates { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 6px; min-width: 0; }
.class-rate { display: grid; gap: 3px; flex: 1 1 140px; min-width: min(100%, 140px); font-size: 12px; color: #365955; background: #f4faf8; border-radius: 8px; padding: 4px 8px; }
.class-track { display: block; height: 6px; border-radius: 999px; background: #e5eeeb; overflow: hidden; }
.class-fill { display: block; height: 100%; background: #0f766e; }
@media (max-width: 767px) {
  .weak-row { grid-template-columns: minmax(0, 1fr) auto; }
  .weak-meta { grid-column: 1 / -1; }
}
</style>
