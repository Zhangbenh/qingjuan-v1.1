<script setup lang="ts">
import { computed, ref } from "vue";
import { compareKnowledgeIds, knowledgePath } from "./ordering";
import { displayKnowledgeTag, nodeContext, type KnowledgeNode } from "./types";
import { isActivePath, lessonsFromCheckedKeys, scopeBoxLabel } from "../papers/scope-selection";
import "./knowledge-tree.css";

const props = withDefaults(defineProps<{
  modelValue: string[];
  catalog: KnowledgeNode[];
  subject: string;
  gradeLevel?: number | null;
  disabled?: boolean;
}>(), { disabled: false, gradeLevel: null });
const emit = defineEmits<{ "update:modelValue": [ids: string[]] }>();
const picker = ref<{ setCheckedKeys: (ids: string[]) => void }>();
const labels = { book: "册书", unit: "单元", lesson: "课时", point: "知识点" };
interface PickerNode { id: string; label: string; knowledge: KnowledgeNode; disabled: boolean; children: PickerNode[] }

const nodes = computed(() => new Map(props.catalog.map((node) => [node.id, node])));
const tree = computed(() => {
  const entries = new Map<string, PickerNode>();
  for (const node of props.catalog) {
    if (node.nodeType === "point") continue;
    const book = knowledgePath(node.id, nodes.value)[0];
    if (!book || book.nodeType !== "book" || book.subject !== props.subject) continue;
    if (props.gradeLevel && book.gradeLevel !== props.gradeLevel) continue;
    entries.set(node.id, {
      id: node.id,
      label: displayKnowledgeTag(node.name),
      knowledge: node,
      disabled: props.disabled || (node.nodeType === "lesson" ? !isActivePath(node.id, nodes.value) : node.status !== "active" || !node.effectiveActive),
      children: [],
    });
  }
  const roots: PickerNode[] = [];
  for (const entry of entries.values()) {
    const parent = entry.knowledge.parentId ? entries.get(entry.knowledge.parentId) : undefined;
    if (parent) parent.children.push(entry); else if (entry.knowledge.nodeType === "book") roots.push(entry);
  }
  const order = (items: PickerNode[]) => { items.sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes.value)); items.forEach((item) => order(item.children)); };
  order(roots);
  return roots;
});
const expandedIds = computed(() => {
  const gradeBook = [...nodes.value.values()].find((node) => node.nodeType === "book" && node.subject === props.subject && props.gradeLevel && node.gradeLevel === props.gradeLevel);
  return gradeBook ? [gradeBook.id] : [];
});
const selectedLessons = computed(() => lessonsFromCheckedKeys(props.modelValue, nodes.value));
const boxLabel = computed(() => scopeBoxLabel(selectedLessons.value, nodes.value));
const context = (node: KnowledgeNode) => nodeContext(node, nodes.value);
const filterNode = (query: string, data: PickerNode) => !query.trim() || context(data.knowledge).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
const inactiveLabel = (node: KnowledgeNode) => node.status === "inactive" ? "自身停用" : !node.effectiveActive ? "上级停用" : "";

function change(ids: string[]) {
  emit("update:modelValue", lessonsFromCheckedKeys(ids ?? [], nodes.value));
}
function scopeMenuOpen() {
  return document.querySelector('.assembly-scope-picker [role="combobox"]')?.getAttribute("aria-expanded") === "true";
}
function onScopeKeydown(event: KeyboardEvent) {
  if (event.key === "Backspace") {
    const input = event.target;
    if (input instanceof HTMLInputElement && input.value.length === 0) event.stopImmediatePropagation();
    return;
  }
  if (event.key !== "Escape" || scopeMenuOpen()) return;
  event.stopImmediatePropagation();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", bubbles: true }));
}
</script>
<template>
  <div class="assembly-scope-picker" @keydown.capture="onScopeKeydown">
    <el-tree-select
      ref="picker"
      popper-class="knowledge-options assembly-scope-options"
      :model-value="selectedLessons"
      :data="tree"
      node-key="id"
      :props="{ value: 'id', label: 'label', children: 'children', disabled: 'disabled' }"
      multiple
      show-checkbox
      filterable
      :filter-node-method="filterNode"
      :default-expanded-keys="expandedIds"
      :check-on-click-node="false"
      :check-on-click-leaf="true"
      :expand-on-click-node="true"
      :disabled="disabled"
      :render-after-expand="false"
      aria-label="出题范围"
      placeholder="选择或搜索册书、单元、课时"
      @update:model-value="change"
    >
      <template #header><div class="knowledge-options-hint">点击目录行展开，勾选册书或单元会选中其下全部可用课时</div></template>
      <template #default="{ data }">
        <span class="knowledge-option" :data-knowledge-id="data.id" :title="context(data.knowledge)">
          <span class="knowledge-option-name">{{ displayKnowledgeTag(data.knowledge.name) }}</span>
          <small>{{ labels[data.knowledge.nodeType as KnowledgeNode['nodeType']] }}</small>
          <small v-if="inactiveLabel(data.knowledge)" class="knowledge-inactive">{{ inactiveLabel(data.knowledge) }}</small>
        </span>
      </template>
      <template #tag>
        <el-tag v-if="boxLabel" type="info" size="small" :disable-transitions="true" :title="boxLabel">{{ boxLabel }}</el-tag>
      </template>
    </el-tree-select>
  </div>
</template>
<style scoped>
.assembly-scope-picker, .assembly-scope-picker .el-select { width: 100%; min-width: 0; }
.assembly-scope-picker :deep(.el-select__wrapper) { height: 32px; min-height: 32px; align-items: center; }
.assembly-scope-picker :deep(.el-select__selection) { flex-wrap: nowrap; overflow: hidden; }
.assembly-scope-picker :deep(.el-select__selected-item) { flex-wrap: nowrap; min-width: 0; max-width: 100%; }
.assembly-scope-picker :deep(.el-tag) { max-width: 100%; }
.assembly-scope-picker :deep(.el-tag .el-tag__content) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.knowledge-options-hint { color: #6b7f85; font-size: 12px; line-height: 1.6; }
.knowledge-option { display: flex; align-items: center; gap: 10px; min-width: 0; width: 100%; min-height: 44px; }
.knowledge-option-name { overflow-wrap: anywhere; }
.knowledge-option small { flex-shrink: 0; color: #6b7f85; font-size: 12px; }
.knowledge-inactive { color: #9a7450; }
</style>
<style>
.assembly-scope-options.el-select__popper,
.assembly-scope-options.el-popper {
  max-height: calc(100dvh - 16px);
}
.assembly-scope-options .el-select-dropdown__wrap,
.assembly-scope-options .el-scrollbar__wrap {
  max-height: min(274px, calc(100dvh - 120px));
  overflow: auto;
  overscroll-behavior: contain;
}
@media (max-width: 1023px) {
  body.qj-compact .assembly-scope-options .el-scrollbar,
  body.qj-compact .assembly-scope-options .el-select-dropdown__wrap,
  body.qj-compact .assembly-scope-options .el-scrollbar__wrap {
    width: 100% !important;
    max-width: 100%;
    max-height: min(274px, calc(100dvh - 120px)) !important;
    overflow: auto !important;
    height: auto !important;
  }
  body.qj-compact .assembly-scope-options .el-scrollbar__view {
    width: 100% !important;
    max-width: 100%;
    height: auto !important;
    overflow: visible !important;
  }
}
</style>
