<script setup lang="ts">
import { computed } from "vue";
import {
  questionLabels,
  type Question,
  type PaperItem,
  type StudentQuestion,
} from "../../domain/types";
import { useMedia } from "../composables/useMedia";
const props = defineProps<{
  question: Question | PaperItem | StudentQuestion;
  number?: number;
  hideType?: boolean;
  showOptions?: boolean;
}>();
const ids = computed(() => props.question.mediaIds);
const images = useMedia(ids);
const options = computed(() =>
  props.question.type === "judge"
    ? [
        { id: "true", text: "正确" },
        { id: "false", text: "错误" },
      ]
    : props.question.options,
);
</script>
<template>
  <div class="question-content">
    <div v-if="!hideType" class="question-meta">
      <span class="question-type">{{ questionLabels[question.type] }}</span
      ><span v-if="'score' in question" class="muted"
        >{{ question.score }} 分</span
      >
    </div>
    <div class="question-stem">
      <b v-if="number" class="question-number">{{ number }}.</b>
      {{ question.stem }}
    </div>
    <div v-if="images.length" class="question-images">
      <el-image
        v-for="(src, i) in images"
        :key="src"
        :src="src"
        :preview-src-list="images"
        :initial-index="i"
        fit="contain"
        :alt="`题干配图 ${i + 1}`"
        preview-teleported
      />
    </div>
    <ol v-if="showOptions && options.length" class="readonly-options">
      <li v-for="option in options" :key="option.id">
        <b v-if="question.type !== 'judge'">{{ option.id }}.</b>
        {{ option.text }}
      </li>
    </ol>
  </div>
</template>
<style scoped>
.question-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  font-size: 12px;
}
.question-type {
  background: #e9f4f1;
  color: #0f766e;
  padding: 3px 8px;
  border-radius: 4px;
  font-weight: 600;
}
.question-stem {
  white-space: pre-wrap;
  font-size: 16px;
  line-height: 1.9;
  color: #20343b;
}
.question-number {
  margin-right: 4px;
}
.question-images {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 16px;
}
.question-images .el-image {
  max-width: 100%;
  width: 320px;
  height: 190px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
}
.readonly-options {
  list-style: none;
  padding: 0;
  margin: 18px 0 0;
  display: grid;
  gap: 10px;
}
.readonly-options li {
  font-size: 14px;
  line-height: 1.7;
  color: #60777f;
  padding: 10px 14px;
  background: #fafcfc;
  border: 1px solid #edf2f2;
  border-radius: 5px;
  white-space: pre-wrap;
}
.readonly-options b {
  font-weight: 500;
  color: #8a9e9f;
  margin-right: 12px;
}
</style>
