<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useRosterApi } from "./api";
import { validateClass } from "./validation";
import { liveErrorMessage, mayHaveWritten } from "../http";
import { useLiveSession } from "../session";
import { useDraftGuard } from "./draft-guard";
import DraftDecision from "./DraftDecision.vue";
const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: boolean]; saved: [] }>();
const api = useRosterApi(), router = useRouter(), session = useLiveSession();
const form = reactive({ name: "", schoolYear: "", gradeLevel: 1, classNumber: 1 });
const baseline = ref(""), saving = ref(false), error = ref("");
const dirty = computed(() => props.modelValue && JSON.stringify(form) !== baseline.value);
function discard() { emit("update:modelValue", false); error.value = ""; }
const guard = useDraftGuard(dirty, saving, () => save(false), discard);
watch(() => props.modelValue, (open) => { if (open) { Object.assign(form, { name: "", schoolYear: "", gradeLevel: 1, classNumber: 1 }); baseline.value = JSON.stringify(form); error.value = ""; } });
async function save(navigate = true) {
  error.value = validateClass(form);
  if (error.value || saving.value) return false;
  const owner = session.principalKey, workspace = session.workspaceEpoch;
  const sameWorkspace = () => session.principalKey === owner && session.workspaceEpoch === workspace;
  saving.value = true;
  let createdId = "";
  try {
    const record = await api.createClass({ ...form, name: form.name.trim() });
    if (!sameWorkspace()) return false;
    createdId = record.id;
    baseline.value = JSON.stringify(form);
    discard(); emit("saved");
  } catch (failure) {
    if (!sameWorkspace()) return false;
    error.value = mayHaveWritten(failure)
      ? "新建结果尚未确认，输入已保留。请先刷新班级列表核对学年、年级和班号，再决定是否重试；不要重复新建。"
      : liveErrorMessage(failure);
    return false;
  }
  finally { saving.value = false; }
  if (navigate) void router.push(`/live/teacher/classes/${createdId}`);
  return true;
}
</script>
<template>
  <el-dialog :model-value="modelValue" title="新建班级" width="500px" :close-on-click-modal="false" :before-close="async (done: () => void) => { if (await guard.allow()) done(); }" :show-close="!saving">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-form label-position="top" @submit.prevent="save()">
      <el-form-item label="班级名称"><el-input v-model="form.name" aria-label="班级名称" :disabled="saving" /></el-form-item>
      <el-form-item label="学年"><el-input v-model="form.schoolYear" aria-label="新班级学年" placeholder="2026-2027" :disabled="saving" /></el-form-item>
      <el-form-item label="年级"><el-input-number v-model="form.gradeLevel" aria-label="新班级年级" :min="1" :max="12" :disabled="saving" /></el-form-item>
      <el-form-item label="班号"><el-input-number v-model="form.classNumber" aria-label="新班级班号" :min="1" :max="99" :disabled="saving" /></el-form-item>
      <p class="muted">学年、年级和班号建立后固定。你将成为班级负责人，任教信息可随后配置。</p>
    </el-form>
    <template #footer><el-button :disabled="saving" @click="guard.allow">取消</el-button><el-button type="primary" :loading="saving" @click="save()">创建班级</el-button></template>
  </el-dialog>
  <DraftDecision :model-value="guard.visible.value" @choose="guard.settle" />
</template>
