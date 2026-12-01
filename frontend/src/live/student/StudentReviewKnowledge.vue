<script setup lang="ts">
import { computed } from "vue";
import type { StudentReviewItem, StudentReviewPoint } from "./types";

const props = defineProps<{ items: StudentReviewItem[] }>();
const groups = computed(() => {
  const byPoint = new Map<string, StudentReviewPoint & { questions: StudentReviewItem["question"][] }>();
  for (const { question, knowledgePoints } of props.items) {
    for (const point of knowledgePoints) {
      const existing = byPoint.get(point.id);
      if (existing) existing.questions.push(question);
      else byPoint.set(point.id, { ...point, questions: [question] });
    }
  }
  return [...byPoint.values()].sort((a, b) => b.questions.length - a.questions.length);
});
const unclassified = computed(() => props.items.filter(item => !item.knowledgePoints.length).length);

function jumpToQuestion(paperItemId: string) {
  const question = document.getElementById(`review-question-${paperItemId}`);
  question?.focus({ preventScroll: true });
  question?.scrollIntoView({ block: "start" });
}
</script>

<template>
  <aside class="review-knowledge" aria-labelledby="review-knowledge-heading" data-testid="student-review-knowledge">
    <h2 id="review-knowledge-heading">主要失分考点</h2>
    <ol v-if="groups.length" class="knowledge-list">
      <li v-for="point in groups" :key="point.id">
        <div class="point-heading">
          <h3>{{ point.name }}</h3>
          <span>{{ point.questions.length }} 道失分题</span>
        </div>
        <p class="lesson-name">{{ point.lessonName }}</p>
        <div class="question-links">
          <a v-for="question in point.questions" :key="question.paperItemId"
            :href="`#review-question-${question.paperItemId}`" @click.prevent="jumpToQuestion(question.paperItemId)">
            第 {{ question.order }} 题
          </a>
        </div>
      </li>
    </ol>
    <p v-if="unclassified" class="knowledge-note">{{ unclassified }} 道失分题未标注考点。</p>
    <p v-else-if="!items.length" class="knowledge-note">本次没有失分考点</p>
  </aside>
</template>

<style scoped>
.review-knowledge { min-width: 0; padding: 16px; background: #fff; border: 1px solid #dbe6e3; border-radius: 8px; }
.review-knowledge h2 { margin: 0; color: #284b46; font-size: 17px; }
.knowledge-list { list-style: none; padding: 0; margin: 10px 0 0; }
.knowledge-list li { padding: 12px 0; border-top: 1px solid #e7eeeb; }
.knowledge-list li:last-child { padding-bottom: 0; }
.point-heading { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.point-heading h3 { margin: 0; color: #284b46; font-size: 14px; overflow-wrap: anywhere; }
.point-heading span { color: #805a1d; font-size: 12px; white-space: nowrap; }
.lesson-name, .knowledge-note { margin: 6px 0 0; color: #526c69; font-size: 13px; overflow-wrap: anywhere; }
.knowledge-note { margin-top: 12px; }
.question-links { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.question-links a { padding: 4px 7px; border-radius: 4px; background: #eef6f3; color: #17685f; font-size: 12px; text-decoration: none; }
.question-links a:hover, .question-links a:focus-visible { text-decoration: underline; }
</style>
