<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, shallowRef, watch } from "vue";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useLiveSession } from "../session";
import { useKnowledgeApi } from "./api";
import { knowledgePath, compareKnowledgeIds } from "./ordering";
import { canAddKnowledgeNode, canChangeKnowledgeSelection, sameKnowledgeSelection } from "./picker-model";
import { displayKnowledgeTag, emptyKnowledgeGroups, groupsForPoints, knowledgeGroupLabels, nodeContext, orderedKnowledgeGroups, orderedKnowledgeIds, type KnowledgeGroups, type KnowledgeList, type KnowledgeNode } from "./types";
const props = withDefaults(defineProps<{ modelValue: string[]; groups?: KnowledgeGroups; legacyTags?: string[]; subject?: string; bookId?: string; disabled?: boolean; filterMode?: boolean; label?: string; compact?: boolean; selectedLabels?: { id: string; name: string }[]; loadCatalog?: () => Promise<KnowledgeList> }>(), { disabled: false, filterMode: false, label: "题目知识点" });
const emit = defineEmits<{ 'update:modelValue': [ids: string[]]; 'groupsChange': [groups: KnowledgeGroups] }>();
const api = useKnowledgeApi(), session = useLiveSession();
interface PickerTreeNode { expanded: boolean; expand: () => void; collapse: () => void }
const picker = ref<{ setCheckedKeys: (ids: string[]) => void; getNode: (id: string) => PickerTreeNode | undefined }>();
const catalog = shallowRef<KnowledgeNode[]>([]), loading = ref(false), error = ref("");
let loaded = false;
let controller: AbortController | undefined, sequence = 0;
const snapshotNodes = computed(() => new Map<string, KnowledgeNode>(Object.values(props.groups ?? emptyKnowledgeGroups()).flat().map((node) => [node.id, node])));
const nodes = computed(() => {
  const map = new Map(snapshotNodes.value);
  catalog.value.forEach((node) => map.set(node.id, node)); return map;
});
// Frozen question/paper metadata controls selected labels and their presentation order.
const displayNodes = computed(() => {
  const map = new Map(nodes.value);
  snapshotNodes.value.forEach((node) => map.set(node.id, node)); return map;
});
const selectedIds = computed(() => orderedKnowledgeIds(props.modelValue, displayNodes.value));
const selectedGroups = computed(() => orderedKnowledgeGroups(props.groups ?? emptyKnowledgeGroups()));
const cachedLabels = computed(() => (props.selectedLabels ?? []).map(({ id, name }) => ({ id, label: displayKnowledgeTag(name) })));
const rules = computed(() => ({ filterMode: props.filterMode, subject: props.subject, bookId: props.bookId, availableIds: new Set(catalog.value.map((node) => node.id)) }));
const labels = { book: "册书", unit: "单元", lesson: "课时", point: "知识点" };
interface PickerNode { id: string; label: string; knowledge: KnowledgeNode; disabled: boolean; children: PickerNode[] }
const directoryClass = (data: PickerNode) => !props.filterMode && data.knowledge.nodeType !== "point" ? "knowledge-directory-node" : "";
const tree = computed(() => {
  const selected = new Set(props.modelValue), included = new Set<string>();
  for (const node of nodes.value.values()) {
    const book = knowledgePath(node.id, nodes.value)[0];
    if ((!props.subject || book?.subject === props.subject) && (!props.bookId || book?.id === props.bookId)) included.add(node.id);
  }
  // A subject change or failed catalog read must not make existing selections disappear.
  for (const id of selected) for (const ancestor of knowledgePath(id, nodes.value)) included.add(ancestor.id);
  const entries = new Map<string, PickerNode>();
  for (const node of nodes.value.values()) {
    if (!included.has(node.id)) continue;
    const existing = selected.has(node.id);
    entries.set(node.id, {
      id: node.id,
      label: displayKnowledgeTag(existing ? snapshotNodes.value.get(node.id)?.name ?? node.name : node.name),
      knowledge: node,
      // Directories are navigation rows; only selectable entries use selection restrictions.
      disabled: props.disabled || ((props.filterMode || node.nodeType === "point") && !existing && (selected.size >= 20 || !canAddKnowledgeNode(node.id, nodes.value, rules.value))),
      children: [],
    });
  }
  const roots: PickerNode[] = [];
  for (const entry of entries.values()) {
    const parent = entry.knowledge.parentId ? entries.get(entry.knowledge.parentId) : undefined;
    if (parent) parent.children.push(entry); else roots.push(entry);
  }
  const order = (items: PickerNode[]) => { items.sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes.value)); items.forEach((item) => order(item.children)); };
  order(roots); return roots;
});
const expandedIds = computed(() => [...new Set([
  ...[...nodes.value.values()].filter((node) => node.nodeType === "book").map((node) => node.id),
  ...props.modelValue.flatMap((id) => knowledgePath(id, nodes.value).filter((node) => node.nodeType !== "point").map((node) => node.id)),
])]);
const snapshotContext = (node: KnowledgeNode) => nodeContext(node, snapshotNodes.value);
const context = (node: KnowledgeNode) => nodeContext(node, nodes.value);
const filterNode = (query: string, data: PickerNode) => !query.trim() || context(data.knowledge).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
const inactiveLabel = (node: KnowledgeNode) => node.status === "inactive" ? "自身停用" : !node.effectiveActive ? "上级停用" : "";
function directoryKeydown(event: KeyboardEvent) {
  if (props.filterMode || props.disabled || !["Enter", " "].includes(event.key)) return;
  const target = event.target;
  // Tree's default Space/Enter action clicks a checkbox; directories only expand.
  // Search-input key events keep the Select's normal keyboard behavior.
  if (!(target instanceof HTMLElement) || target.getAttribute("role") !== "treeitem" || !target.classList.contains("knowledge-directory-node")) return;
  const node = target.dataset.key ? picker.value?.getNode(target.dataset.key) : undefined;
  if (!node) return;
  event.preventDefault(); event.stopPropagation();
  if (!event.repeat) { if (node.expanded) node.collapse(); else node.expand(); }
}
function change(ids: string[]) {
  const next = [...new Set(ids)];
  // TreeSelect may reorder its checked keys; merely opening/searching must never dirty a draft.
  if (sameKnowledgeSelection(props.modelValue, next)) return;
  if (props.disabled || !canChangeKnowledgeSelection(props.modelValue, next, nodes.value, rules.value)) {
    void nextTick(() => picker.value?.setCheckedKeys(selectedIds.value)); return;
  }
  emit('update:modelValue', next);
  if (!props.filterMode) emit('groupsChange', groupsForPoints(next, nodes.value));
}
async function load() {
  if (!session.user || session.checking || session.error) return;
  controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence;
  loading.value = true; error.value = "";
  try {
    const result = await (props.loadCatalog ? props.loadCatalog() : api.list(abort.signal));
    if (ticket === sequence) { catalog.value = result.items; loaded = true; }
  }
  catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
  finally { if (ticket === sequence) loading.value = false; }
}
function openCatalog(visible: boolean) {
  if (visible && props.loadCatalog && !loaded && !loading.value) void load();
}
watch(() => JSON.stringify([session.user?.id, session.scopeEpoch]), () => {
  sequence++; controller?.abort(); catalog.value = []; loaded = false; loading.value = false; error.value = "";
  if (!props.loadCatalog) void load();
}, { immediate: true });
onUnmounted(() => { sequence++; controller?.abort(); });
</script>
<template>
  <div class="knowledge-selector">
    <el-tree-select ref="picker" popper-class="knowledge-options" :model-value="selectedIds" :data="tree" :cache-data="cachedLabels" node-key="id" :props="{ value: 'id', label: 'label', children: 'children', disabled: 'disabled', class: directoryClass }" multiple show-checkbox check-strictly filterable :filter-node-method="filterNode" :render-after-expand="!!loadCatalog" :default-expanded-keys="expandedIds" :check-on-click-node="false" :check-on-click-leaf="true" :expand-on-click-node="true" :loading="loading" :disabled="disabled" :multiple-limit="20" :collapse-tags="compact" :collapse-tags-tooltip="compact" :aria-label="label" :placeholder="compact ? '选择或搜索知识点' : filterMode ? '逐层选择或搜索册书、单元、课时、知识点' : '逐层查找或搜索具体知识点（1—20个）'" clearable @keydown.capture="directoryKeydown" @update:model-value="change" @visible-change="openCatalog">
      <template #header><div class="knowledge-options-hint">{{ filterMode ? '点击目录展开，勾选框独立选择，支持跨课筛选' : '点击目录行展开，点击知识点行勾选，支持跨课多选' }}</div></template>
      <template #default="{ data }"><span class="knowledge-option" :data-knowledge-id="data.id" :title="context(data.knowledge)"><span class="knowledge-option-name">{{ displayKnowledgeTag(data.knowledge.name) }}</span><small>{{ labels[data.knowledge.nodeType as KnowledgeNode['nodeType']] }}</small><small v-if="inactiveLabel(data.knowledge)" class="knowledge-inactive">{{ inactiveLabel(data.knowledge) }}</small></span></template>
    </el-tree-select>
    <el-alert v-if="error" :title="'知识点目录读取失败：' + error" type="error" :closable="false"><el-button link @click="load">重试读取目录</el-button></el-alert>
    <template v-if="!compact && !filterMode && groups">
      <div v-for="(title, key) in knowledgeGroupLabels" :key="key" class="knowledge-group"><span class="group-name">{{ title }}</span><div><el-tag v-for="node in selectedGroups[key]" :key="node.id" :title="snapshotContext(node)" type="info" size="small">{{ displayKnowledgeTag(node.name) }}</el-tag><span v-if="!selectedGroups[key].length" class="muted">未选择</span></div></div>
    </template>
    <div v-if="!compact && !filterMode && !modelValue.length && legacyTags?.length" class="legacy-knowledge"><p class="muted">此题保留原有知识点快照；重新选择后使用标准目录。</p><el-tag v-for="tag in legacyTags" :key="tag" type="info" size="small">{{ displayKnowledgeTag(tag) }}</el-tag></div>
  </div>
</template>
<style scoped>
.knowledge-selector, .knowledge-selector .el-select { width: 100%; min-width: 0; }
.knowledge-group { display: grid; grid-template-columns: 72px minmax(0, 1fr); gap: 8px; margin-top: 10px; line-height: 1.8; }
.knowledge-group > div, .legacy-knowledge { display: flex; flex-wrap: wrap; gap: 6px; }
.legacy-knowledge p { width: 100%; margin-bottom: 2px; }
.group-name, small, .knowledge-options-hint { color: #6b7f85; font-size: 12px; }
.knowledge-options-hint { line-height: 1.6; }
.knowledge-option { display: flex; align-items: center; gap: 10px; min-width: 0; width: 100%; min-height: 44px; }
.knowledge-option-name { overflow-wrap: anywhere; }
.knowledge-option small { flex-shrink: 0; }
.knowledge-inactive { color: #9a7450; }
:global(.knowledge-options) { max-width: min(760px, calc(100vw - 40px)); }
:global(.knowledge-options .el-tree-node__content) { min-height: 44px; height: auto; padding-top: 0; padding-bottom: 0; line-height: 1.5; }
:global(.knowledge-options .el-select-dropdown__item) { display: flex; align-items: center; align-self: stretch; height: auto; min-height: 44px; flex: 1; min-width: 0; padding: 0 14px 0 0; line-height: 1.5; white-space: normal; overflow-wrap: anywhere; }
:global(.knowledge-options .el-tree-node__expand-icon) { width: 32px; height: 32px; padding: 6px; box-sizing: border-box; flex-shrink: 0; }
:global(.knowledge-options .el-tree-node__expand-icon.is-leaf) { pointer-events: none; }
:global(.knowledge-options .el-tree-node__content > .el-checkbox) { display: inline-flex; justify-content: center; width: 32px; height: 44px; margin-right: 4px; flex-shrink: 0; }
:global(.knowledge-options .knowledge-directory-node > .el-tree-node__content > .el-checkbox) { display: none; }
:global(.knowledge-options .knowledge-directory-node[aria-disabled="false"] > .el-tree-node__content > .el-select-dropdown__item) { color: var(--el-text-color-regular); font-weight: 500; cursor: pointer; }
</style>
