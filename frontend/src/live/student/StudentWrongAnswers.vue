<script setup lang="ts">
import AnswerDisplay from "../grading/AnswerDisplay.vue";
import BlocksView from "../questions/BlocksView.vue";
import { questionLabels } from "../questions/types";
import { reviewQuestionAnchor, type StudentReviewGroup } from "./review-groups";
import type { AnswerValue, StudentReviewItem } from "./types";

defineProps<{ groups: StudentReviewGroup[]; questionCount: number }>();
const scoreFormat = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

function hasAnswer(value: AnswerValue) {
  return Array.isArray(value) ? value.some(answer => answer.trim()) : !!value.trim();
}

function answerLabel(item: StudentReviewItem) {
  if (!hasAnswer(item.answerContent)) return "未作答";
  return item.score > 0 ? "部分得分" : "答错";
}

function scoreLabel(item: StudentReviewItem) {
  return `${scoreFormat.format(item.score)} / ${scoreFormat.format(item.question.score)} 分`;
}
</script>

<template>
  <section class="wrong-answers" aria-labelledby="wrong-answers-heading">
    <header class="review-header">
      <h2 id="wrong-answers-heading">错题回顾</h2>
      <span v-if="questionCount">{{ questionCount }} 道失分题</span>
    </header>
    <p v-if="!questionCount" class="review-empty">本次没有错题</p>
    <section v-for="group in groups" :key="group.key" class="review-group" :aria-labelledby="`review-group-${group.key}`">
      <h3 :id="`review-group-${group.key}`">{{ group.name }}</h3>
      <ol class="review-list">
        <li v-for="item in group.items" :key="item.question.paperItemId">
          <article :id="reviewQuestionAnchor(group, item)" :data-review-group="group.key"
            class="review-item" tabindex="-1" data-testid="student-review-question-detail">
            <header class="review-question-header">
              <h4>第 {{ item.question.order }} 题</h4>
              <span class="review-kind">{{ questionLabels[item.question.questionType] }}</span>
              <span class="review-status" :class="{ partial: item.score > 0 }">{{ answerLabel(item) }}</span>
              <p class="review-score">本题得分 <strong>{{ scoreLabel(item) }}</strong></p>
            </header>
            <div class="review-detail">
              <div data-testid="student-review-original">
                <BlocksView :blocks="item.question.stem" lazy-images />
                <div v-for="option in item.question.options" :key="option.id" class="review-option">
                  <strong>{{ option.id }}.</strong>
                  <BlocksView :blocks="option.content" lazy-images />
                </div>
                <p v-if="item.question.questionType === 'judge'" class="review-kind">正确 / 错误</p>
              </div>
              <div class="review-answers">
                <section>
                  <h5>我的作答</h5>
                  <AnswerDisplay :question="item.question" :value="item.answerContent" lazy-images />
                </section>
                <section>
                  <h5>参考答案</h5>
                  <AnswerDisplay v-if="hasAnswer(item.referenceAnswer)"
                    :question="item.question" :value="item.referenceAnswer" lazy-images />
                  <p v-else class="review-kind">暂无参考答案</p>
                </section>
              </div>
              <section class="review-explanation" data-testid="student-review-explanation">
                <h5>解题解析</h5>
                <p v-if="item.explanation.trim()" class="explanation-text">{{ item.explanation }}</p>
                <p v-else class="review-kind">暂无解析</p>
              </section>
            </div>
          </article>
        </li>
      </ol>
    </section>
  </section>
</template>

<style scoped>
.wrong-answers { min-width: 0; }
.review-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.review-header h2 { margin: 0; color: #284b46; font-size: 18px; }
.review-header span, .review-empty { color: #526c69; font-size: 14px; }
.review-empty { margin: 0; padding: 20px; background: #fff; border: 1px solid #dbe6e3; border-radius: 8px; }
.review-group + .review-group { margin-top: 24px; }
.review-group > h3 { margin: 0 0 10px; padding: 8px 12px; background: #e5f2ed; border-radius: 5px; color: #235b50; font-size: 16px; overflow-wrap: anywhere; }
.review-list { display: grid; gap: 14px; margin: 0; padding: 0; list-style: none; }
.review-item { min-width: 0; background: #fff; border: 1px solid #dbe6e3; border-radius: 8px; scroll-margin-top: var(--review-scroll-top); }
.review-item:focus { outline: 2px solid #0e7468; outline-offset: 2px; }
.review-question-header {
  display: flex; align-items: center; gap: 12px; padding: 11px 16px;
  border-bottom: 1px solid #e1e9e7; border-radius: 8px 8px 0 0; background: #f4f8f7; color: #284b46;
}
.review-question-header h4 { margin: 0; font-size: 15px; }
.review-kind { color: #5b7176; font-size: 13px; }
.review-status { padding: 3px 7px; border-radius: 4px; background: #faebe8; color: #884536; font-size: 12px; }
.review-status.partial { background: #fcf2dc; color: #805a1d; }
.review-score { margin: 0 0 0 auto; font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.review-detail { padding: 16px; }
.review-detail h5 { margin: 0 0 8px; color: #375b54; font-size: 14px; }
.review-option { display: grid; grid-template-columns: 24px minmax(0, 1fr); gap: 8px; }
.review-option strong { line-height: 1.8; }
.review-option :deep(.block-text) { margin-bottom: 6px; }
.review-answers { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 14px; }
.review-answers section { min-width: 0; padding: 12px 14px; background: #f5f7f7; border-radius: 6px; }
.review-answers section + section { background: #eff7f4; }
.review-answers section .review-kind { margin: 0; }
.review-explanation { margin-top: 14px; padding: 12px 14px; border: 1px solid #e1e9e7; border-radius: 6px; }
.review-explanation p { margin: 0; }
.explanation-text { color: #35515a; line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; }
@media (max-width: 600px) {
  .review-question-header { flex-wrap: wrap; gap: 8px; }
  .review-answers { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 1023px) {
  :global(body.qj-student .review-question-header){ flex-wrap: wrap; gap: 8px; min-width: 0; }
  :global(body.qj-student .review-score){ margin-left: 0; white-space: normal; }
  :global(body.qj-student .review-answers){ grid-template-columns: minmax(0, 1fr); }
  :global(body.qj-student .review-item),
  :global(body.qj-student .review-detail){ min-width: 0; max-width: 100%; }
}
</style>
