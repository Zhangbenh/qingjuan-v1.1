<script setup lang="ts">
import { questionLabels, type QuestionSummary } from "./types";
defineProps<{ row: QuestionSummary; saving: boolean }>();
const emit = defineEmits<{ preview: [id: string]; edit: [id: string]; status: [row: QuestionSummary] }>();
</script>

<template>
  <article class="bank-row" :data-question-id="row.id">
    <div class="row-content">
      <div class="stem-preview">{{ row.stemPreview || '（图片题面，点击预览）' }}</div>
      <div class="row-details">
        <span>{{ row.questionType ? questionLabels[row.questionType] : '题型待确定' }}</span>
        <span v-if="row.defaultScore !== null">{{ row.defaultScore }} 分</span>
        <span class="row-status" :class="row.status">{{ row.status === 'active' ? '可用' : row.status === 'draft' ? '草稿' : '已归档' }}</span>
        <slot name="paths" />
      </div>
    </div>
    <div class="row-actions">
      <el-button link type="primary" @click="emit('preview', row.id)">预览题目</el-button>
      <el-button v-if="row.allowedActions.includes('edit')" link type="primary" @click="emit('edit', row.id)">编辑题目</el-button>
      <el-button v-if="row.allowedActions.includes('archive') || row.allowedActions.includes('restore')" link :disabled="saving" @click="emit('status', row)">{{ row.status === 'active' ? '归档题目' : '恢复题目' }}</el-button>
    </div>
  </article>
</template>

<style scoped>
.bank-row { display: flex; justify-content: space-between; gap: 12px; padding: 13px 16px; border-bottom: 1px solid #edf0f2; }
.row-content { min-width: 0; flex: 1; }
.stem-preview { white-space: pre-wrap; overflow-wrap: anywhere; color: #243942; line-height: 1.55; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.row-details { display: flex; gap: 7px 12px; align-items: center; flex-wrap: wrap; margin-top: 6px; color: #536b70; font-size: 12px; }
.row-status { border-radius: 4px; background: #f0f3f4; padding: 2px 6px; }
.row-status.active { color: #176347; background: #eaf6ef; }
.row-status.draft { color: #825814; background: #fff5de; }
.row-actions { display: flex; align-items: flex-start; justify-content: flex-end; flex-wrap: wrap; gap: 5px 10px; }
.row-actions .el-button { margin: 0; }
@media (max-width: 1150px) { .bank-row { display: block; } .row-actions { justify-content: flex-start; margin-top: 5px; } }
</style>
