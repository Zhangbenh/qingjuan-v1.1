<script setup lang="ts">
import { computed } from "vue";
import {
  isAnswered,
  type Answer,
  type PaperItem,
  type StudentQuestion,
  type Question,
} from "../../domain/types";
const props = defineProps<{
  answer?: Answer;
  question: PaperItem | StudentQuestion | Question;
}>();
const text = computed(() => {
  if (!isAnswered(props.answer)) return "未作答";
  const values = Array.isArray(props.answer) ? props.answer : [props.answer!];
  if (props.question.type === "judge")
    return values[0] === "true" ? "正确" : "错误";
  if (props.question.type === "single" || props.question.type === "multiple")
    return values
      .map(
        (id) =>
          `${id}. ${props.question.options.find((o) => o.id === id)?.text || id}`,
      )
      .join("\n");
  if (props.question.type === "blank")
    return values.map((v, i) => `第 ${i + 1} 空：${v || "未作答"}`).join("\n");
  return values.join("\n");
});
</script>
<template>
  <div class="answer-view" :class="{ unanswered: !isAnswered(answer) }">
    {{ text }}
  </div>
</template>
<style scoped>
.answer-view {
  white-space: pre-wrap;
  font-size: 16px;
  line-height: 1.85;
  overflow-wrap: anywhere;
}
.unanswered {
  color: #8a959b;
  font-style: italic;
}
</style>
