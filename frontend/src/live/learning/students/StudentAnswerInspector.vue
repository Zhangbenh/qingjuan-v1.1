<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";
import AnswerDisplay from "../../grading/AnswerDisplay.vue";
import type { Submission, TeacherAnswer } from "../../grading/types";
import BlocksView from "../../questions/BlocksView.vue";
import { questionLabels } from "../../questions/types";
import { answerReviewLabels, answerReviewStatus, isReviewLoss } from "./answer-review";

const props = defineProps<{
  submission: Submission | null;
  answer: (TeacherAnswer & { explanation?: string }) | null;
  loading: boolean;
  error: string;
  gradingTarget: RouteLocationRaw | null;
  activeAnswerId?: string;
}>();
const emit = defineEmits<{ select: [answerId: string]; retry: [] }>();

const onlyLoss = ref(false);
const navigation = ref<HTMLElement | null>(null);
const detail = ref<HTMLElement | null>(null);
const activeId = computed(() => props.activeAnswerId ?? props.answer?.answerId);
const lossAnswers = computed(() => props.submission?.answers.filter(isReviewLoss) ?? []);
const visibleQuestions = computed(() => (onlyLoss.value ? lossAnswers.value : props.submission?.answers ?? [])
  .map(answer => ({ answerId: answer.answerId, order: answer.order, status: answerReviewStatus(answer) })));
const answerStatus = computed(() => props.answer ? answerReviewStatus(props.answer) : "pending");
const explanation = computed(() => props.answer?.explanation?.trim() ?? "");
const rubric = computed(() => props.answer?.question.rubric.trim() ?? "");
const showRubric = computed(() => !!rubric.value && rubric.value !== explanation.value);

watch(() => props.submission?.taskStudentId, (current, previous) => {
  if (previous && current !== previous) onlyLoss.value = false;
});

watch(activeId, () => {
  if (detail.value) detail.value.scrollTop = 0;
});

watch([activeId, visibleQuestions, navigation], () => {
  const list = navigation.value;
  const tile = list?.querySelector('[aria-current="true"]');
  if (!list || !tile) return;
  const listBounds = list.getBoundingClientRect();
  const tileBounds = tile.getBoundingClientRect();
  if (tileBounds.top < listBounds.top) list.scrollTop += tileBounds.top - listBounds.top;
  if (tileBounds.bottom > listBounds.bottom) list.scrollTop += tileBounds.bottom - listBounds.bottom;
}, { flush: "post" });

function setOnlyLoss(event: Event) {
  onlyLoss.value = (event.target as HTMLInputElement).checked;
  const firstLoss = lossAnswers.value[0];
  if (onlyLoss.value && firstLoss && !lossAnswers.value.some(answer => answer.answerId === activeId.value)) {
    emit("select", firstLoss.answerId);
  }
}
</script>

<template>
  <div data-testid="student-answer-inspector" class="student-inspector">
    <div class="inspector-layout" :class="{ 'has-navigation': submission }">
      <aside v-if="submission" class="question-navigation" aria-labelledby="inspector-question-title">
        <div class="navigation-header">
          <h2 id="inspector-question-title">答题卡</h2>
          <label class="loss-filter">
            <input type="checkbox" :checked="onlyLoss" @change="setOnlyLoss" />
            只看失分题
          </label>
        </div>
        <nav v-if="visibleQuestions.length" ref="navigation" class="question-tiles" aria-label="答卷题号">
          <button
            v-for="item in visibleQuestions" :key="item.answerId"
            type="button" class="question-tile" :data-status="item.status"
            :aria-label="`核查第${item.order}题`"
            :aria-describedby="`inspector-status-${item.status}`"
            :aria-current="item.answerId === activeId ? 'true' : undefined"
            @click="emit('select', item.answerId)"
          >
            {{ item.order }}
          </button>
        </nav>
        <ul class="question-legend" aria-label="题目状态图例">
          <li v-for="(label, status) in answerReviewLabels" :id="`inspector-status-${status}`" :key="status" :data-status="status">
            {{ label }}
          </li>
        </ul>
      </aside>

      <div ref="detail" class="answer-detail" :aria-busy="loading">
        <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon>
          <el-button link type="primary" @click="emit('retry')">重试读取答卷</el-button>
        </el-alert>
        <p v-else-if="onlyLoss && !lossAnswers.length" class="inspector-empty" role="status">这份答卷暂无已评分的失分题。</p>
        <el-skeleton v-else-if="loading" :rows="7" animated />
        <div v-else-if="answer && (!onlyLoss || isReviewLoss(answer))" class="answer-content">
          <section class="review-section">
            <header class="answer-header">
              <div>
                <h2>{{ answer.student.name }} · 第{{ answer.order }}题</h2>
                <p>{{ questionLabels[answer.question.questionType] }}</p>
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
              <p v-if="answer.gradingDraft" class="draft-note">本题另有评分草稿，正式成绩以确认后的评分为准。</p>
            </section>
          </div>
        </div>
        <p v-else-if="submission" class="inspector-empty" role="status">请从题号选择一道题。</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.student-inspector {
  container-type: inline-size;
  height: 100%;
  min-width: 0;
}
.inspector-layout {
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  gap: 14px;
  height: 100%;
}
.inspector-layout.has-navigation {
  grid-template-columns: 164px minmax(0, 1fr);
}
.question-navigation {
  display: flex;
  flex-direction: column;
  align-self: start;
  min-height: 0;
  max-height: 100%;
  padding: 10px;
  background: #fafcfc;
  border: 1px solid #dce6e8;
  border-radius: 8px;
}
.navigation-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 9px; }
.navigation-header h2, .answer-header h2 { margin: 0; }
.navigation-header h2 { font-size: 14px; }
.loss-filter { display: flex; align-items: center; gap: 4px; color: #526775; font-size: 12px; cursor: pointer; }
.loss-filter input { accent-color: #0e766d; margin: 0 1px 0 0; }
.question-tiles {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-content: start;
  gap: 4px;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: #adbfbd transparent;
  scrollbar-gutter: stable;
  padding: 2px;
}
.question-tile, .answer-status {
  color: var(--status-color, #526775);
  background: var(--status-background, #edf1f4);
}
.question-tile {
  display: grid;
  place-items: center;
  min-height: 32px;
  border: 1px solid transparent;
  border-radius: 5px;
  padding: 0;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}
.question-tile:hover { border-color: currentColor; }
.question-tile[aria-current="true"] {
  border-color: #0e766d;
  box-shadow: inset 0 0 0 1px #0e766d;
}
.question-tile:focus-visible { outline: 2px solid #0e766d; outline-offset: 1px; }
.question-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 9px;
  margin: 8px 0 0;
  padding: 8px 0 0;
  border-top: 1px solid #dce6e8;
  color: #526775;
  font-size: 11px;
  list-style: none;
}
.question-legend li {
  display: flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.question-legend li::before {
  content: "";
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--status-background);
  box-shadow: inset 0 0 0 1px var(--status-color);
}
[data-status="correct"] { --status-color: #216145; --status-background: #e6f3eb; }
[data-status="wrong"] { --status-color: #9f3131; --status-background: #faece9; }
[data-status="partial"] { --status-color: #82541e; --status-background: #fcf0db; }
[data-status="unanswered"] { --status-color: #576773; --status-background: #e7ecef; }
[data-status="pending"] { --status-color: #365d84; --status-background: #e9f2fb; }
.answer-detail { container-type: inline-size; min-width: 0; min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 0 6px 1px 0; }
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
.answer-header h2 { font-size: 18px; overflow-wrap: anywhere; }
.answer-header p { color: #566d76; font-size: 13px; margin: 3px 0 0; }
.answer-header :deep(.el-button) { margin: 0; }
.formal-score { white-space: nowrap; }
.answer-status { border-radius: 4px; padding: 4px 8px; font-size: 13px; }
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
.draft-note, .inspector-empty { color: #566d76; }
.draft-note { font-size: 13px; margin: 6px 0 0; }
.inspector-empty { padding: 12px; }

@container (max-width: 580px) {
  .inspector-layout.has-navigation { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); gap: 10px; }
  .question-tiles { grid-template-columns: repeat(auto-fill, minmax(34px, 1fr)); max-height: 108px; }
  .answer-header h2 { font-size: 17px; }
}
@container (max-width: 440px) {
  .review-pair { grid-template-columns: minmax(0, 1fr); }
  .review-cell + .review-cell { border-inline-start: 0; border-top: 1px solid #dce6e8; }
}
</style>
