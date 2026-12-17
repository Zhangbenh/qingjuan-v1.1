<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import { useRosterApi } from "./api";
import { StaleSessionError } from "../http";
import { operationSummary, rolloverErrorMessage, undoButtonState, type RolloverOperation, type RolloverOperationPage } from "./rollover";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: boolean]; done: [] }>();
const api = useRosterApi();
const page = ref<RolloverOperationPage | null>(null);
const loading = ref(false);
const savingId = ref("");
const error = ref("");
let sequence = 0;

watch(() => props.modelValue, (open) => { if (open) void load(); else sequence++; });

async function load() {
  const ticket = ++sequence;
  error.value = "";
  loading.value = true;
  try {
    const body = await api.listRolloverOperations({ page: 1, pageSize: 20 });
    if (ticket === sequence) page.value = body;
  } catch (failure) {
    if (ticket === sequence && !(failure instanceof StaleSessionError)) error.value = rolloverErrorMessage(failure);
  } finally { if (ticket === sequence) loading.value = false; }
}

async function undo(row: RolloverOperation) {
  const state = undoButtonState(row);
  if (!state.enabled || savingId.value) return;
  try {
    await ElMessageBox.confirm(`确认撤回 ${row.sourceYear ?? ""} 到 ${row.targetYear ?? ""} 的这次升年级？将按当时的操作记录恢复班级、在班关系和毕业账号。`, "撤回升年级", {
      confirmButtonText: "撤回",
      cancelButtonText: "取消",
      type: "warning",
      closeOnClickModal: false,
    });
  } catch { return; }
  savingId.value = row.id;
  error.value = "";
  try {
    await api.undoRollover(row.id);
    emit("done");
    await load();
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = rolloverErrorMessage(failure);
  } finally { savingId.value = ""; }
}

function close() { if (!savingId.value) emit("update:modelValue", false); }
</script>

<template>
  <el-dialog :model-value="modelValue" title="升年级操作记录" width="980px" :close-on-click-modal="false" :show-close="!savingId" :before-close="(done: () => void) => { if (!savingId) { emit('update:modelValue', false); done(); } }">
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="rollover-alert" role="alert" />
    <el-table v-loading="loading" :data="page?.items ?? []" empty-text="还没有升年级记录" aria-label="升年级操作记录">
      <el-table-column prop="createdAt" label="时间" min-width="180" />
      <el-table-column prop="actorName" label="操作者" width="120" />
      <el-table-column label="摘要" min-width="320"><template #default="{ row }">{{ operationSummary(row) }}</template></el-table-column>
      <el-table-column label="撤回" min-width="280">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="!undoButtonState(row).enabled" :loading="savingId === row.id" @click="undo(row)">撤回</el-button>
          <span v-if="!undoButtonState(row).enabled" class="undo-reason">{{ undoButtonState(row).reason }}</span>
        </template>
      </el-table-column>
    </el-table>
    <template #footer><el-button :disabled="!!savingId" @click="close">关闭</el-button></template>
  </el-dialog>
</template>

<style scoped>
.rollover-alert { margin-bottom: 12px; }
.undo-reason { margin-left: 8px; color: #8a6d3b; }
</style>
