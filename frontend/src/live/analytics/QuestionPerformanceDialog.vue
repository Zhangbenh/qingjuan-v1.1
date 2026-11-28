<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";
import AnswerDisplay from "../grading/AnswerDisplay.vue";
import BlocksView from "../questions/BlocksView.vue";
import { questionLabels, type QuestionContent } from "../questions/types";
import type { QuestionAnalysis } from "./types";

const open = defineModel<boolean>({ required: true });
const props = defineProps<{
  question?: QuestionAnalysis;
  content?: QuestionContent;
  submitted: number;
  loading: boolean;
  error: string;
  hasPrevious: boolean;
  hasNext: boolean;
  gradingTarget?: RouteLocationRaw;
}>();
const emit = defineEmits<{ step: [direction: -1 | 1]; retry: [] }>();
const scrollArea = ref<HTMLElement>();
const title = computed(() => props.question ? `第${props.question.order}题 · ${questionLabels[props.question.questionType]}` : "题目表现");
const correctOptions = computed(() => {
  const reference = props.content?.referenceAnswer;
  return new Set(Array.isArray(reference) ? reference : [reference]);
});
const optionCounts = computed(() => {
  const counts = props.question?.optionCounts ?? {};
  const optionIds = props.content?.options.map(option => option.id);
  if (!optionIds?.length) return Object.entries(counts);
  return optionIds.map(id => [id, counts[id] ?? 0] as const);
});
const optionPercent = (count: number) => props.submitted ? (count / props.submitted) * 100 : 0;
const optionLabel = (id: string) => id === "true" ? "正确" : id === "false" ? "错误" : id;
const percent = (value: number | null) => value === null ? "暂无评分" : `${value}%`;

watch(() => props.question?.paperItemId, () => { if (scrollArea.value) scrollArea.value.scrollTop = 0; });
</script>

<template>
  <el-dialog
    v-model="open"
    :title="title"
    class="question-performance-dialog"
    width="min(1760px, calc(100% - clamp(24px, 8vw, 160px)))"
    top="3dvh"
    append-to-body
    destroy-on-close
  >
    <div v-if="question" ref="scrollArea" class="performance-detail">
      <div class="performance-summary">
        <span>得分率 <strong>{{ percent(question.rate) }}</strong></span>
        <span>已评分 <strong>{{ question.gradedCount }}/{{ submitted }}</strong></span>
        <span>平均分 / 满分 <strong>{{ question.average ?? '—' }} / {{ question.fullScore }}</strong></span>
        <span v-if="question.correctRate !== null">客观题满分率 <strong>{{ percent(question.correctRate) }}</strong></span>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false">
        <el-button link type="primary" @click="emit('retry')">重试读取原卷</el-button>
      </el-alert>
      <div class="performance-panels">
        <section class="performance-panel">
          <h3>原题</h3>
          <BlocksView :blocks="question.stem" />
          <div v-for="option in content?.options" :key="option.id" class="performance-option">
            <strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" />
          </div>
          <p v-if="question.questionType === 'judge'" class="performance-choices">正确 / 错误</p>
        </section>
        <div class="performance-insights">
          <section class="performance-panel" v-loading="loading">
            <h3>参考答案</h3>
            <template v-if="content">
              <AnswerDisplay v-if="content.referenceAnswer !== ''" :question="content" :value="content.referenceAnswer" />
              <p v-else class="performance-note">暂无参考答案</p>
              <details v-if="content.rubric" class="performance-rubric">
                <summary>评分说明</summary>
                <p>{{ content.rubric }}</p>
              </details>
            </template>
            <p v-else-if="!loading" class="performance-note">暂未读取参考答案</p>
          </section>
          <section class="performance-panel">
            <h3>作答分布</h3>
            <div class="performance-counts">
              <span>已作答 <strong>{{ submitted - question.unanswered }}</strong> 人</span>
              <span>未作答 <strong>{{ question.unanswered }}</strong> 人</span>
            </div>
            <ul v-if="optionCounts.length" class="performance-distribution">
              <li v-for="[id, count] in optionCounts" :key="id" class="performance-distribution-row" :class="{ 'is-reference': correctOptions.has(id) }">
                <strong>{{ optionLabel(id) }}</strong>
                <div class="performance-track" aria-hidden="true"><span :style="{ width: `${optionPercent(count)}%` }" /></div>
                <span>{{ count }} 人</span>
                <span v-if="correctOptions.has(id)" class="performance-reference-tag">正确选项</span>
              </li>
            </ul>
            <p v-if="question.questionType === 'multiple' && optionCounts.length" class="performance-note">多选题按选项分别计数。</p>
          </section>
        </div>
      </div>
    </div>
    <template v-if="question" #footer>
      <div class="performance-footer">
        <div>
          <el-button :disabled="!hasPrevious" @click="emit('step', -1)">上一题</el-button>
          <el-button :disabled="!hasNext" @click="emit('step', 1)">下一题</el-button>
        </div>
        <router-link v-if="gradingTarget" :to="gradingTarget" class="el-button el-button--primary">查看本题答卷</router-link>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.question-performance-dialog) {
  --performance-text-size: clamp(16px, 1.25vw, 26px);
  --performance-ui-size: clamp(14px, 1vw, 19px);
  display: flex;
  flex-direction: column;
  max-height: 94dvh;
}
:global(.question-performance-dialog .el-dialog__body) {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
}
:global(.question-performance-dialog .el-dialog__header),
:global(.question-performance-dialog .el-dialog__footer) { flex-shrink: 0; }
:global(.question-performance-dialog .el-dialog__title) { font-size: calc(var(--performance-text-size) + 3px); }
.performance-detail { min-width: 0; min-height: 0; overflow-y: auto; padding-right: 3px; font-size: var(--performance-ui-size); }
.performance-summary { display: flex; flex-wrap: wrap; gap: 8px 24px; padding: 12px 14px; margin-bottom: 16px; border-radius: 6px; background: #eff6f4; color: #536a72; }
.performance-summary strong { color: #294b47; margin-left: 4px; font-variant-numeric: tabular-nums; }
.performance-detail > .el-alert { margin-bottom: 12px; }
.performance-panels { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); align-items: start; gap: 16px; }
.performance-insights { display: grid; gap: 12px; min-width: 0; }
.performance-panel { border: 1px solid #dfe7e5; border-radius: 8px; padding: clamp(16px, 1.25vw, 24px); min-width: 0; overflow-wrap: anywhere; }
.performance-panel :deep(.block-text), .performance-panel :deep(.real-answer-display) { font-size: var(--performance-text-size); }
.performance-panel :deep(.question-image img) { max-height: clamp(320px, 47dvh, 560px); }
.performance-panel :deep(.question-image figcaption) { font-size: var(--performance-ui-size); }
h3 { color: #294b47; font-size: var(--performance-text-size); margin: 0 0 12px; }
.performance-option { display: grid; grid-template-columns: 1.5em minmax(0, 1fr); align-items: baseline; gap: 6px; font-size: var(--performance-text-size); }
.performance-note, .performance-choices { color: #536a72; margin: 8px 0 0; line-height: 1.6; }
.performance-rubric { margin-top: 12px; line-height: 1.6; }
.performance-rubric summary { color: #0f766e; cursor: pointer; }
.performance-rubric p { white-space: pre-wrap; }
.performance-counts { display: flex; flex-wrap: wrap; gap: 8px 18px; }
.performance-distribution { display: grid; gap: 10px; margin: 14px 0 0; padding: 0; list-style: none; }
.performance-distribution-row { display: grid; grid-template-columns: 2.25em minmax(0, 1fr) auto; align-items: center; gap: 6px 12px; }
.performance-track { height: .65em; border-radius: 6px; background: #edf1f2; overflow: hidden; }
.performance-track > span { display: block; height: 100%; border-radius: inherit; background: #829aa5; }
.is-reference .performance-track > span { background: #18847b; }
.performance-reference-tag { grid-column: 2 / -1; justify-self: start; color: #0f766e; font-size: .9em; }
.performance-footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; width: 100%; }
.performance-footer > div { display: flex; gap: 8px; }
.performance-footer .el-button { height: auto; min-height: 36px; font-size: var(--performance-ui-size); }
@media (min-width: 1024px) {
  :global(.question-performance-dialog) { min-height: min(62dvh, 660px); }
}
@media (max-width: 760px) {
  .performance-panels { grid-template-columns: minmax(0, 1fr); }
}
</style>
