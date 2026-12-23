<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { CircleCheckFilled } from "@element-plus/icons-vue";
import BlocksView from "./BlocksView.vue";
import { questionLabels, type QuestionSummary } from "./types";
const props = defineProps<{ row: QuestionSummary; saving: boolean; paperNumbers?: readonly number[] }>();
const paperLabel = computed(() => props.paperNumbers?.length ? `已入卷 · 第 ${props.paperNumbers.join("、")} 题` : "");
const recentLabel = computed(() => props.row.recentlyUsed?.paperTitle ? `最近用过 ·《${props.row.recentlyUsed.paperTitle}》` : "");
const emit = defineEmits<{ preview: [id: string]; edit: [id: string]; status: [row: QuestionSummary] }>();
const faceWindow = ref<HTMLElement>(), faceContent = ref<HTMLElement>(), clipped = ref(false);
watch(faceContent, (content, _previous, onCleanup) => {
  const viewport = faceWindow.value;
  if (!viewport || !content) { clipped.value = false; return; }
  const measure = () => { clipped.value = viewport.scrollHeight > viewport.clientHeight + 1; };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(content);
  observer.observe(viewport);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });
</script>

<template>
  <article class="bank-row" :class="{ 'in-paper': paperLabel }" :data-question-id="row.id">
    <div v-if="$slots.selection && !paperLabel" class="row-selection"><slot name="selection" /></div>
    <div class="row-content">
      <div v-if="paperLabel" class="row-paper-status" :title="paperLabel">
        <el-icon aria-hidden="true"><CircleCheckFilled /></el-icon>
        <span>{{ paperLabel }}</span>
      </div>
      <p v-if="recentLabel" class="row-recent" :title="recentLabel">{{ recentLabel }}</p>
      <template v-if="row.face && (row.face.stem.length || row.face.options.length)">
        <div ref="faceWindow" class="bank-face" :class="{ clipped }" data-testid="bank-question-face">
          <div ref="faceContent">
            <BlocksView :blocks="row.face.stem" lazy-images />
            <div v-if="row.face.options.length" class="face-options">
              <div v-for="option in row.face.options" :key="option.id" class="face-option">
                <strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" lazy-images />
              </div>
            </div>
            <div v-else-if="row.questionType === 'judge'" class="face-extra">○ 正确　○ 错误</div>
            <div v-else-if="row.questionType === 'blank' && row.face.blankCount" class="face-extra">共 {{ row.face.blankCount }} 个空位</div>
          </div>
        </div>
        <span v-if="clipped || row.face.truncated" class="face-extra">点击「预览题目」查看整题</span>
      </template>
      <div v-else class="stem-preview">{{ row.stemPreview || '题面待填写' }}</div>
      <div class="row-details">
        <span>{{ row.questionType ? questionLabels[row.questionType] : '题型待确定' }}</span>
        <span v-if="row.defaultScore !== null">{{ row.defaultScore }} 分</span>
        <span v-if="!paperLabel" class="row-status" :class="row.status">{{ row.status === 'active' ? '可用' : row.status === 'draft' ? '草稿' : '已归档' }}</span>
        <slot name="paths" />
      </div>
    </div>
    <div class="row-actions">
      <slot name="actions">
        <el-button link type="primary" @click="emit('preview', row.id)">预览题目</el-button>
        <el-button v-if="row.allowedActions.includes('edit')" link type="primary" @click="emit('edit', row.id)">编辑题目</el-button>
        <el-button v-if="row.allowedActions.includes('archive') || row.allowedActions.includes('restore')" link :disabled="saving" @click="emit('status', row)">{{ row.status === 'active' ? '归档题目' : '恢复题目' }}</el-button>
      </slot>
    </div>
  </article>
</template>

<style scoped>
.bank-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin: 10px 0;
  padding: 13px 16px;
  border: 1px solid #bfcfd1;
  border-radius: 7px;
  background: #fff;
}
.row-content { min-width: 0; flex: 1; }
.bank-row:has(> .row-selection) { display: grid; grid-template-columns: 18px minmax(0, 1fr); align-items: start; gap: 6px 8px; }
.bank-row:has(> .row-selection) .row-actions { grid-column: 2; margin-top: 0; }
.bank-row:has(.row-selection input:checked) { border-color: #4c9c90; background: #f4faf8; }
.bank-row.in-paper { display: grid; grid-template-columns: minmax(0, 1fr); gap: 7px; border-color: #84b7a7; border-inline-start: 4px solid #0f766e; background: #eaf6f1; }
.row-paper-status { display: inline-flex; align-items: center; gap: 5px; max-width: 100%; margin-bottom: 7px; padding: 3px 8px; border-radius: 4px; background: #17634f; color: #fff; font-size: 12px; font-weight: 650; line-height: 1.5; }
.row-paper-status .el-icon { flex: none; }
.row-paper-status span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row-recent { margin: 0 0 7px; color: #865919; font-size: 12px; }
.row-selection :deep(.el-checkbox) { height: 22px; margin: 0; }
.stem-preview { white-space: pre-wrap; overflow-wrap: anywhere; color: #243942; line-height: 1.55; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.bank-face { max-height: 30rem; overflow: hidden; color: #243942; }
.bank-face.clipped { mask-image: linear-gradient(to bottom, #000 calc(100% - 24px), transparent); }
.bank-face :deep(.block-text) { margin: 0 0 4px; font-size: 14px; line-height: 1.55; }
.bank-face :deep(.question-image) { margin: 5px 0; }
.bank-face :deep(.question-image img), .bank-face :deep(.image-placeholder) { box-sizing: border-box; width: min(100%, 220px); height: 108px; min-height: 0; background: #f7f9f9; }
.bank-face :deep(.question-image img) { object-fit: scale-down; }
.bank-face :deep(.image-placeholder) { padding: 8px; font-size: 12px; }
.face-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: 3px 12px; margin-top: 5px; }
.face-option { display: flex; gap: 6px; align-items: baseline; padding: 3px 7px; border-radius: 4px; background: #f7f9f9; overflow-wrap: anywhere; }
.face-option strong { color: #275751; font-size: 13px; }
.face-option :deep(.blocks-view) { flex: 1; }
.face-option :deep(.block-text:last-child) { margin-bottom: 0; }
.face-extra { color: #536b70; font-size: 12px; }
.row-details { display: flex; gap: 7px 12px; align-items: center; flex-wrap: wrap; margin-top: 6px; color: #536b70; font-size: 12px; }
.row-status { border-radius: 4px; background: #f0f3f4; padding: 2px 6px; }
.row-status.active { color: #176347; background: #eaf6ef; }
.row-status.draft { color: #825814; background: #fff5de; }
.row-actions { display: flex; align-items: flex-start; justify-content: flex-end; flex-wrap: wrap; gap: 5px 10px; }
.row-actions .el-button { margin: 0; }
@media (max-width: 1150px) {
  .bank-row { display: block; }
  .row-actions { justify-content: flex-start; margin-top: 5px; }
}
</style>
