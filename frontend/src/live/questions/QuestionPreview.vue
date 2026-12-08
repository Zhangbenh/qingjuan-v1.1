<script setup lang="ts">
import KnowledgeTags from "../knowledge/KnowledgeTags.vue";
import BlocksView from "./BlocksView.vue";
import { questionLabels, type IncompleteQuestion, type MediaAsset } from "./types";
defineProps<{ question: IncompleteQuestion; assets?: Record<string, MediaAsset>; showReference?: boolean; showEmptyExplanation?: boolean; hideKnowledge?: boolean; hideHeading?: boolean; scoreText?: string; lazyImages?: boolean }>();
</script>
<template>
  <article class="real-question-preview">
    <div v-if="!hideHeading" class="preview-heading"><el-tag effect="plain">{{ question.content.questionType ? questionLabels[question.content.questionType] : '题型待确定' }}</el-tag><span>{{ question.content.subject || '未填学科' }} · {{ (scoreText ?? question.defaultScore) === null || (scoreText ?? question.defaultScore) === '' ? '分值待填写' : `${scoreText ?? question.defaultScore}分` }}</span></div>
    <BlocksView :blocks="question.content.stem" :assets="assets" :lazy-images="lazyImages" />
    <div v-for="option in question.content.options" :key="option.id" class="preview-option"><strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" :assets="assets" :lazy-images="lazyImages" /></div>
    <p v-if="question.content.questionType === 'judge'" class="muted">○ 正确　○ 错误</p>
    <p v-if="question.content.questionType === 'blank'" class="muted">共 {{ question.content.blankCount }} 个空位</p>
    <KnowledgeTags v-if="showReference && !hideKnowledge" :groups="question.content.knowledgeGroups" :tags="question.content.knowledgeTags" />
    <section v-if="showReference" class="reference-panel"><h3>参考答案</h3><p v-if="question.content.referenceAnswer === null">答案待核对</p><p v-else-if="question.content.questionType === 'judge'">{{ question.content.referenceAnswer === 'true' ? '正确' : '错误' }}</p><p v-else-if="Array.isArray(question.content.referenceAnswer)">{{ question.content.questionType === 'blank' ? question.content.referenceAnswer.map((value, index) => `第${index + 1}空：${value || '（留空）'}`).join('\n') : question.content.referenceAnswer.join('、') }}</p><p v-else>{{ question.content.referenceAnswer || '（留空）' }}</p><h3>评分说明</h3><p>{{ question.content.rubric || '未填写' }}</p><template v-if="question.content.explanation?.trim() || showEmptyExplanation"><h3>解题解析</h3><p>{{ question.content.explanation?.trim() ? question.content.explanation : '未填写' }}</p></template></section>
  </article>
</template>
<style scoped>
.preview-heading { display: flex; gap: 12px; align-items: center; margin-bottom: 20px; color: #61777c; }
.preview-option { display: grid; grid-template-columns: 28px 1fr; gap: 8px; border: 1px solid #e2e9eb; border-radius: 6px; padding: 12px; margin: 10px 0; }
.reference-panel { margin-top: 24px; padding: 16px; background: #f3f8f6; border-radius: 6px; }
.reference-panel p { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
</style>
