<script setup lang="ts">
import { computed } from "vue";
import { displayKnowledgeTag, emptyKnowledgeGroups, nodeContext, orderedKnowledgeGroups, type KnowledgeGroups } from "./types";
const props = defineProps<{ groups?: KnowledgeGroups; tags?: string[] }>();
const nodes = computed(() => {
  const groups = orderedKnowledgeGroups(props.groups ?? emptyKnowledgeGroups());
  return [...groups.books, ...groups.units, ...groups.lessons, ...groups.points];
});
const map = computed(() => new Map(nodes.value.map((node) => [node.id, node])));
</script>
<template><div class="knowledge-tags"><template v-if="nodes.length"><el-tag v-for="node in nodes" :key="node.id" :data-knowledge-id="node.id" :title="nodeContext(node, map)" type="info" size="small">{{ displayKnowledgeTag(node.name) }}</el-tag></template><template v-else><el-tag v-for="tag in tags ?? []" :key="tag" type="info" size="small">{{ displayKnowledgeTag(tag) }}</el-tag></template></div></template>
<style scoped>.knowledge-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }</style>
