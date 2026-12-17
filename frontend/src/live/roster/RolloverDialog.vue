<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import { useRosterApi } from "./api";
import { StaleSessionError } from "../http";
import {
  canConfirmRollover,
  confirmRolloverText,
  rolloverErrorMessage,
  rolloverResultText,
  targetActionLabel,
  type RolloverPreview,
  type RolloverResult,
} from "./rollover";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: boolean]; done: [] }>();
const api = useRosterApi();
const preview = ref<RolloverPreview | null>(null);
const result = ref<RolloverResult | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref("");
let sequence = 0;

// immediate: a dialog that mounts already open still loads the preview.
watch(() => props.modelValue, (open) => { if (open) void load(); else sequence++; }, { immediate: true });

async function load() {
  const ticket = ++sequence;
  preview.value = null;
  result.value = null;
  error.value = "";
  loading.value = true;
  try {
    const body = await api.previewRollover();
    if (ticket === sequence) preview.value = body;
  } catch (failure) {
    if (ticket === sequence && !(failure instanceof StaleSessionError)) error.value = rolloverErrorMessage(failure);
  } finally { if (ticket === sequence) loading.value = false; }
}

async function confirm() {
  if (!preview.value || !canConfirmRollover(preview.value) || saving.value || result.value) return;
  try {
    await ElMessageBox.confirm(confirmRolloverText(preview.value), "确认升年级", {
      confirmButtonText: "确认升年级",
      cancelButtonText: "返回预览",
      type: "warning",
      closeOnClickModal: false,
    });
  } catch { return; }
  saving.value = true;
  error.value = "";
  try {
    result.value = await api.confirmRollover(preview.value.previewToken);
    emit("done");
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = rolloverErrorMessage(failure);
  } finally { saving.value = false; }
}

function close() { if (!saving.value) emit("update:modelValue", false); }
</script>

<template>
  <el-dialog :model-value="modelValue" title="升年级" width="920px" :close-on-click-modal="false" :show-close="!saving" :before-close="(done: () => void) => { if (!saving) { emit('update:modelValue', false); done(); } }">
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="rollover-alert" role="alert">
      <el-button v-if="!preview" link type="primary" @click="load">重新预览</el-button>
    </el-alert>
    <div v-loading="loading">
      <template v-if="preview">
        <el-alert v-if="!result" :title="preview.note" type="info" :closable="false" class="rollover-alert" show-icon />
        <el-alert v-if="preview.confirmBlockReason && !result" :title="preview.confirmBlockReason" type="warning" :closable="false" class="rollover-alert confirm-window" show-icon />
        <el-alert v-if="result" :title="rolloverResultText(result)" type="success" :closable="false" class="rollover-alert" role="status" />
        <el-alert v-for="warning in preview.taskWarnings" :key="warning.classId" :title="warning.message" type="warning" :closable="false" class="rollover-alert" />
        <el-alert v-if="preview.blocking" :title="preview.blockingReasons.join(' ')" type="error" :closable="false" class="rollover-alert" />
        <p class="rollover-section">升年级</p>
        <el-table :data="preview.promotions" empty-text="没有可升年级的班级" aria-label="升年级预览">
          <el-table-column prop="sourceName" label="原班" width="110" />
          <el-table-column label="原年级" width="90"><template #default="{ row }">{{ row.sourceGradeLevel }}年级</template></el-table-column>
          <el-table-column prop="schoolYear" label="原学年" width="120" />
          <el-table-column prop="studentCount" label="在籍" width="70" />
          <el-table-column prop="movingCount" label="升入" width="70" />
          <el-table-column label="目标班" min-width="120"><template #default="{ row }">{{ row.targetYear }} {{ row.targetName }}</template></el-table-column>
          <el-table-column label="目标处理" width="130"><template #default="{ row }">{{ targetActionLabel(row.targetAction) }}</template></el-table-column>
        </el-table>
        <p class="rollover-section">毕业</p>
        <el-table :data="preview.graduations" empty-text="没有六年级毕业班级" aria-label="毕业预览">
          <el-table-column prop="sourceName" label="班级" width="110" />
          <el-table-column prop="schoolYear" label="学年" width="120" />
          <el-table-column prop="studentCount" label="在籍" width="80" />
          <el-table-column prop="disableCount" label="将停用账号" width="120" />
          <el-table-column label="处理" min-width="180"><template #default>结束在班关系，停用账号，归档班级</template></el-table-column>
        </el-table>
        <p class="rollover-section">跳过</p>
        <el-table :data="preview.exceptions" empty-text="没有跳过项" aria-label="升年级跳过项">
          <el-table-column prop="className" label="班级" width="140" />
          <el-table-column label="学生" width="140"><template #default="{ row }">{{ row.studentName || "—" }}</template></el-table-column>
          <el-table-column prop="reason" label="原因" min-width="280" />
        </el-table>
      </template>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="close">关闭</el-button>
      <span v-if="preview?.confirmBlockReason && !result" class="confirm-block-reason">{{ preview.confirmBlockReason }}</span>
      <el-button type="primary" :loading="saving" :disabled="!preview || !canConfirmRollover(preview) || !!result" @click="confirm">确认升年级</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.rollover-alert { margin-bottom: 12px; }
.rollover-section { margin: 16px 0 8px; font-weight: 600; }
.confirm-block-reason { margin-right: 12px; color: var(--el-color-warning); }
</style>
