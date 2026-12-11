<script setup lang="ts">
import { computed } from "vue";
import type { RouteLocationRaw } from "vue-router";
import AnswerDisplay from "../../grading/AnswerDisplay.vue";
import type { TeacherAnswer } from "../../grading/types";
import BlocksView from "../../questions/BlocksView.vue";
import { questionLabels } from "../../questions/types";
import { answerReviewLabels, answerReviewStatus } from "./answer-review";
import StudentNameLink from "../../analytics/StudentNameLink.vue";

const props = defineProps<{
  answer: TeacherAnswer & { explanation?: string };
  gradingTarget?: RouteLocationRaw | null;
  showStudentContext?: boolean;
  showDraftNote?: boolean;
}>();
const answerStatus = computed(() => answerReviewStatus(props.answer));
const explanation = computed(() => props.answer.explanation?.trim() ?? "");
const rubric = computed(() => props.answer.question.rubric.trim() ?? "");
const showRubric = computed(() => !!rubric.value && rubric.value !== explanation.value);
</script>

<template>
  <div class="answer-content">
    <section class="review-section">
      <header class="answer-header">
        <div>
          <h2><StudentNameLink :student-id="answer.student.studentId" :task-student-id="answer.taskStudentId" origin="inspector">{{ answer.student.name }}</StudentNameLink> · 第{{ answer.order }}题</h2>
          <p>
            <template v-if="showStudentContext">{{ answer.student.number }} · {{ answer.student.className }} · </template>
            {{ questionLabels[answer.question.questionType] }}
          </p>
        </div>
        <strong class="formal-score">正式得分：{{ answer.score === null ? "待阅" : `${answer.score} / ${answer.fullScore}分` }}</strong>
        <span class="answer-status" :data-status="answerStatus">{{ answerReviewLabels[answerStatus] }}</span>
        <router-link v-if="gradingTarget" :to="gradingTarget" class="el-button el-button--primary">进入阅卷</router-link>
      </header>
      <h3>题目</h3>
      <BlocksView :blocks="answer.question.stem" lazy-images />
      <ul v-if="answer.question.options.length" class="question-options">
        <li v-for="option in answer.question.options" :key="option.id">
          <strong>{{ option.id }}.</strong>
          <BlocksView :blocks="option.content" lazy-images />
        </li>
      </ul>
    </section>

    <div class="review-section review-pair">
      <section class="review-cell">
        <h3>学生作答</h3>
        <AnswerDisplay :question="answer.question" :value="answer.answerContent" lazy-images />
      </section>
      <section class="review-cell">
        <h3>参考答案</h3>
        <AnswerDisplay :question="answer.question" :value="answer.question.referenceAnswer" lazy-images />
      </section>
    </div>

    <div class="review-section review-pair">
      <div v-if="explanation || showRubric" class="review-cell review-notes">
        <section v-if="explanation">
          <h3>解题解析</h3>
          <p class="review-text">{{ explanation }}</p>
        </section>
        <section v-if="showRubric">
          <h3>评分说明</h3>
          <p class="review-text">{{ rubric }}</p>
        </section>
      </div>
      <section class="review-cell">
        <h3>正式评语</h3>
        <p class="review-text">{{ answer.score === null ? "尚未确认评分" : answer.comment || "暂无正式评语" }}</p>
        <p v-if="showDraftNote && answer.gradingDraft" class="draft-note">本题另有评分草稿，正式成绩以确认后的评分为准。</p>
      </section>
    </div>
  </div>
</template>

<style scoped src="./answer-status.css"></style>

<style scoped>
.answer-content { display: grid; gap: 10px; }
.answer-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin: 0 0 10px;
  padding: 0 0 10px;
  border-bottom: 1px solid #dce6e8;
}
.answer-header > div { margin-right: auto; min-width: 0; }
.answer-header h2 { margin: 0; font-size: 18px; overflow-wrap: anywhere; }
.answer-header p { color: #566d76; font-size: 13px; margin: 3px 0 0; }
.answer-header :deep(.el-button) { margin: 0; }
.formal-score { white-space: nowrap; }
.answer-status { color: var(--status-color); background: var(--status-background); border-radius: 4px; padding: 4px 8px; font-size: 13px; }
.review-section { border: 1px solid #dce6e8; border-radius: 8px; padding: 12px; min-width: 0; }
.review-section h3 { margin: 0 0 7px; font-size: 14px; }
.review-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); padding: 0; }
.review-cell { padding: 12px; min-width: 0; }
.review-cell + .review-cell { border-inline-start: 1px solid #dce6e8; }
.review-cell:only-child { grid-column: 1 / -1; }
.review-notes { display: grid; align-content: start; gap: 10px; }
.question-options { display: grid; gap: 7px; margin: 8px 0 0; padding: 0; list-style: none; }
.question-options li { display: grid; grid-template-columns: 24px minmax(0, 1fr); gap: 5px; padding: 7px 9px; border-radius: 4px; background: #f3f7f7; }
.question-options li strong { padding-top: 3px; }
.review-section :deep(.block-text:last-child), .review-cell :deep(.answer-choice:last-child) { margin-bottom: 0; }
.review-text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.65; margin: 0; }
.draft-note { color: #566d76; }
.draft-note { font-size: 13px; margin: 6px 0 0; }

@container (max-width: 580px) {
  .answer-header h2 { font-size: 17px; }
}
@container (max-width: 440px) {
  .review-pair { grid-template-columns: minmax(0, 1fr); }
  .review-cell + .review-cell { border-inline-start: 0; border-top: 1px solid #dce6e8; }
}
</style>
