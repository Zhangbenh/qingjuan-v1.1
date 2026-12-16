<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useSubjectCatalog } from "./subject-catalog";
import { subjectOptions } from "./subjects";

const props = withDefaults(defineProps<{
  modelValue: string;
  "aria-label": string;
  mode: "entry" | "filter";
  disabled?: boolean;
  placeholder?: string;
}>(), { disabled: false, placeholder: "" });
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const catalog = useSubjectCatalog();
const options = computed(() => subjectOptions(catalog.subjects.value, props.modelValue, props.mode));
const model = computed({
  get: () => props.modelValue,
  set: (value: string | null | undefined) => emit("update:modelValue", value ?? ""),
});
const placeholder = computed(() => props.placeholder || (props.mode === "filter" ? "全部学科" : "选择学科"));
onMounted(() => { void catalog.load(); });
</script>

<template>
  <div class="subject-field">
    <el-select
      v-model="model"
      :aria-label="props['aria-label']"
      :placeholder="placeholder"
      :clearable="mode === 'filter'"
      :value-on-clear="mode === 'filter' ? '' : undefined"
      :disabled="disabled"
      :loading="catalog.loading.value && !catalog.subjects.value.length"
    >
      <el-option v-for="option in options" :key="option.value" :value="option.value" :label="option.label" :disabled="option.disabled" />
    </el-select>
    <p v-if="catalog.error.value && !catalog.subjects.value.length" class="subject-catalog-error">{{ catalog.error.value }}</p>
  </div>
</template>

<style scoped>
.subject-field { min-width: 0; max-width: 100%; }
.subject-catalog-error { margin: 4px 0 0; color: var(--el-color-danger); font-size: 12px; line-height: 1.4; }
</style>
