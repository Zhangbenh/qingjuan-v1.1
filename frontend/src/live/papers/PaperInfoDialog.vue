<script setup lang="ts">
import { reactive, ref, useId, watch } from "vue";
import SubjectSelect from "../SubjectSelect.vue";
import { DEFAULT_SUBJECT } from "../subjects";
import { validatePaper } from "./model";
import type { PaperDraft } from "./types";

type PaperInfo = Pick<PaperDraft, "title" | "subject" | "description" | "gradeLevel">;
export type PaperCreateMode = "manual" | "auto";

const props = defineProps<{
  modelValue: boolean;
  mode: "create" | "edit";
  initial?: PaperInfo;
  busy?: boolean;
  error?: string;
}>();
const emit = defineEmits<{
  "update:modelValue": [open: boolean];
  apply: [info: PaperInfo, createMode?: PaperCreateMode];
}>();
const formId = useId();
const form = reactive<PaperInfo>({ title: "", subject: "", description: "", gradeLevel: null });
const validationError = ref("");

watch(() => props.modelValue, (open) => {
  if (!open) return;
  form.title = props.initial?.title ?? "";
  const stored = props.initial?.subject?.trim() ?? "";
  form.subject = stored || (props.mode === "create" ? DEFAULT_SUBJECT : "");
  form.description = props.initial?.description ?? "";
  form.gradeLevel = props.initial?.gradeLevel ?? null;
  validationError.value = "";
}, { immediate: true });

function setOpen(open: boolean) {
  if (!props.busy) emit("update:modelValue", open);
}

function submit(createMode: PaperCreateMode = "manual") {
  if (!props.modelValue || props.busy) return;
  const info = { title: form.title.trim(), subject: form.subject.trim(), description: form.description, gradeLevel: form.gradeLevel ?? null };
  validationError.value = validatePaper({ ...info, items: [] });
  if (!validationError.value) emit("apply", info, props.mode === "create" ? createMode : undefined);
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="mode === 'create' ? '新建试卷' : '修改试卷信息'"
    width="min(500px, calc(100vw - 32px))"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    @update:model-value="setOpen"
  >
    <el-alert v-if="validationError || error" class="paper-info-error" :title="validationError || error" type="error" :closable="false" role="alert" />
    <el-form :id="formId" label-position="top" @submit.prevent="submit('manual')">
      <el-form-item label="试卷名称" required>
        <el-input v-model="form.title" aria-label="试卷名称" :disabled="busy" />
      </el-form-item>
      <el-form-item label="试卷学科" required>
        <SubjectSelect v-model="form.subject" mode="entry" aria-label="试卷学科" :disabled="busy" />
      </el-form-item>
      <el-form-item label="适用年级">
        <el-select v-model="form.gradeLevel" aria-label="试卷年级" placeholder="未标注年级" clearable :disabled="busy">
          <el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" />
        </el-select>
      </el-form-item>
      <el-form-item label="试卷说明">
        <el-input v-model="form.description" aria-label="试卷说明" type="textarea" :rows="3" :disabled="busy" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="busy" @click="setOpen(false)">取消</el-button>
      <template v-if="mode === 'create'">
        <el-button :disabled="busy" @click="submit('manual')">手动选题</el-button>
        <el-button type="primary" :loading="busy" @click="submit('auto')">自动组卷</el-button>
      </template>
      <el-button v-else type="primary" native-type="submit" :form="formId" :loading="busy">应用修改</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.paper-info-error { margin-bottom: 16px; }
</style>
