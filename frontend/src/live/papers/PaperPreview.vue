<script setup lang="ts">
import { computed, ref, watch } from "vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import type { MediaAsset } from "../questions/types";
import type { PaperDraft } from "./types";
import { paperTotal } from "./model";
const props = defineProps<{ draft: PaperDraft; assets?: Record<string, MediaAsset>; page?: number; active?: boolean }>();
const emit = defineEmits<{ page: [page: number] }>();
const references = ref(false);
const panel = ref<HTMLElement>();
const currentPage = computed(() => Math.max(1, Math.min(props.page || 1, Math.ceil(props.draft.items.length / 10) || 1)));
const visibleItems = computed(() => props.draft.items.slice((currentPage.value - 1) * 10, currentPage.value * 10));
watch(currentPage, () => panel.value?.scrollTo({ top: 0 }));
watch(() => props.active, (active) => { if (active === false) references.value = false; });
</script>
<template>
  <article ref="panel" class="paper-preview">
    <header><h2>{{ draft.title || '未命名试卷' }}</h2><p class="muted">{{ draft.subject || '未填学科' }} · {{ draft.items.length }}题 · {{ paperTotal(draft) ?? '分值待核对' }}分</p><p class="paper-description">{{ draft.description }}</p><el-switch v-model="references" active-text="显示参考答案、评分说明和解析" aria-label="显示试卷参考答案" /></header>
    <el-empty v-if="!draft.items.length" description="这是空草稿，尚未加入题目" />
    <section v-for="(item, index) in visibleItems" :key="item.key" class="paper-preview-item">
      <h3>第{{ (currentPage - 1) * 10 + index + 1 }}题 · {{ item.scoreInput }}分</h3>
      <QuestionPreview :question="item.question" :assets="assets" :score-text="item.scoreInput" :show-reference="references" lazy-images />
      <section v-if="references && !item.question.content.explanation?.trim() && item.explanation?.trim()" class="paper-preview-explanation">
        <h3>解题解析</h3>
        <p>{{ item.explanation }}</p>
      </section>
    </section>
    <el-pagination v-if="draft.items.length" :current-page="currentPage" :page-size="10" :total="draft.items.length" layout="total, prev, pager, next" aria-label="试卷预览分页" @current-change="(page: number) => emit('page', page)" />
  </article>
</template>
<style scoped>
.paper-preview { min-width: 0; }
header { padding-bottom: 24px; border-bottom: 1px solid #e0e8e5; }
.paper-description { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8; }
.paper-preview-item { padding: 24px 0; border-bottom: 1px solid #e0e8e5; }
.paper-preview-explanation { margin-top: 12px; padding: 16px; background: #f3f8f6; border-radius: 6px; }
.paper-preview-explanation h3 { margin-top: 0; }
.paper-preview-explanation p { margin-bottom: 0; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
</style>
