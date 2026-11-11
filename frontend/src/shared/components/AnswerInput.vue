<script setup lang="ts">
import { computed } from "vue";
import type {
  Answer,
  StudentQuestion,
  Question,
  PaperItem,
} from "../../domain/types";
const props = defineProps<{
  question: StudentQuestion | Question | PaperItem;
  modelValue: Answer;
  disabled?: boolean;
}>();
const emit = defineEmits<{ "update:modelValue": [value: Answer] }>();
const options = computed(() =>
  props.question.type === "judge"
    ? [
        { id: "true", text: "正确" },
        { id: "false", text: "错误" },
      ]
    : props.question.options,
);
const arrayValue = computed(() =>
  Array.isArray(props.modelValue) ? props.modelValue : [],
);
function selectValue(value: string | number | boolean | undefined) {
  emit("update:modelValue", String(value ?? ""));
}
function selectMany(value: (string | number | boolean)[]) {
  emit("update:modelValue", value.map(String));
}
function essay(value: string) {
  emit("update:modelValue", value);
}
function blank(index: number, value: string) {
  const next = Array.from(
    { length: props.question.blanks },
    (_, i) => arrayValue.value[i] || "",
  );
  next[index] = value;
  emit("update:modelValue", next);
}
</script>
<template>
  <div class="answer-input">
    <el-radio-group
      v-if="question.type === 'single' || question.type === 'judge'"
      :model-value="modelValue"
      :disabled="disabled"
      @update:model-value="selectValue"
      ><el-radio
        v-for="option in options"
        :key="option.id"
        :value="option.id"
        border
        ><span class="option-letter" v-if="question.type === 'single'">{{
          option.id
        }}</span
        >{{ option.text }}</el-radio
      ></el-radio-group
    ><el-checkbox-group
      v-else-if="question.type === 'multiple'"
      :model-value="arrayValue"
      :disabled="disabled"
      @update:model-value="selectMany"
      ><el-checkbox
        v-for="option in options"
        :key="option.id"
        :value="option.id"
        border
        ><span class="option-letter">{{ option.id }}</span
        >{{ option.text }}</el-checkbox
      ></el-checkbox-group
    >
    <div v-else-if="question.type === 'blank'" class="blank-inputs">
      <label v-for="(_, i) in question.blanks" :key="i"
        ><span>第 {{ i + 1 }} 空</span
        ><el-input
          :model-value="arrayValue[i] || ''"
          :disabled="disabled"
          :aria-label="`第 ${i + 1} 空`"
          placeholder="请输入答案"
          @update:model-value="(v: string) => blank(i, v)"
      /></label>
    </div>
    <el-input
      v-else
      type="textarea"
      :model-value="typeof modelValue === 'string' ? modelValue : ''"
      :rows="7"
      :disabled="disabled"
      aria-label="简答题答案"
      placeholder="在这里写下你的思考与答案……"
      @update:model-value="essay"
    />
  </div>
</template>
<style scoped>
.answer-input {
  margin-top: 24px;
}
.el-radio-group,
.el-checkbox-group {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 12px;
  width: 100%;
}
.el-radio,
.el-checkbox {
  margin: 0 !important;
  min-height: 48px;
  height: auto !important;
  padding: 12px 16px !important;
  border-radius: 6px !important;
  white-space: normal;
}
.option-letter {
  font-weight: 600;
  margin-right: 16px;
  color: #64747b;
}
.blank-inputs {
  display: grid;
  gap: 16px;
}
.blank-inputs label {
  display: grid;
  grid-template-columns: 60px 1fr;
  align-items: center;
  gap: 12px;
  color: #64747b;
}
:deep(.el-radio__label),
:deep(.el-checkbox__label) {
  white-space: pre-wrap;
  line-height: 1.6;
}
</style>
