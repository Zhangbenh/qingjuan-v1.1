<script setup lang="ts">
import { computed } from "vue";
import QuestionFields from "../questions/QuestionFields.vue";
import type { ReviewRow, useImportReview } from "./review-flow";
import { reviewChoices, reviewBlankIndices } from "./review-model";
const props = defineProps<{ row: ReviewRow; bookId: string; disabled: boolean; review: ReturnType<typeof useImportReview> }>();
const emit = defineEmits<{ save: [] }>();
const suggestions = computed(() => props.row.detail?.importMatching?.suggestions ?? props.row.item.suggestions);
const warnings = computed(() => [...new Set([...(props.row.detail?.importMatching?.warnings ?? []), ...props.row.item.warnings])]);
const readonly = computed(() => !props.row.detail || props.row.detail.status !== "draft");
const editingDisabled = computed(() => props.disabled || props.row.loading || props.row.saving || props.row.uncertain || props.row.conflict || readonly.value);
const choices = computed(() => reviewChoices(props.row.form));
const blankIndices = computed(() => reviewBlankIndices(props.row.form, props.row.blankPage));
</script>
<template>
  <section class="import-review-detail" data-testid="import-review-detail" :aria-label="`第${row.item.sourceNumber ?? row.key}题更改`">
    <div class="review-correction-notices">
      <el-alert v-if="row.error" :title="row.error" type="error" :closable="false"><el-button v-if="row.uncertain" link :disabled="row.saving || disabled" @click="review.reconcile(row.key)">核对保存结果</el-button><el-button v-else link :disabled="row.loading || disabled" @click="review.retry(row.key)">重试读取题面</el-button></el-alert>
      <el-alert v-if="row.notice" :title="row.notice" type="success" :closable="false" />
      <el-alert v-if="row.stale && suggestions.length && !readonly" :title="row.contentDirty ? '题面已经修改，请核对当前知识点；确认时按你的校对结果保存。' : '建议已过期，请手工校对本册知识点，或重新匹配。'" type="warning" :closable="false" />
    </div>
    <div class="review-edit-layout">
      <div class="review-fields">
        <h3>更正题目</h3>
        <QuestionFields v-if="row.form" :draft="row.form" :assets="row.assets" :choices="choices" :score-input="row.scoreInput" :disabled="editingDisabled" :blank-page="row.blankPage" :blank-indices="blankIndices" :blank-control-key="row.blankControlKey" incomplete :knowledge-book-id="bookId"
          @update:score-input="review.setScore(row.key, $event)" @change-type="review.changeType(row.key, $event)" @change-blank-count="review.changeBlankCount(row.key, $event)"
          @add-option="review.addOption(row.key)" @remove-option="review.removeOption(row.key, $event)" @move-option="(index, delta) => review.moveOption(row.key, index, delta)"
          @blank-group="review.blankGroup(row.key, $event)" @files="(blocks, files) => review.addFiles(row.key, blocks, files)" @retry-asset="review.retryAsset(row.key, $event)" />
        <p v-else class="muted">{{ row.loading ? '正在读取完整题面…' : '题面暂不可读取，请重试。' }}</p>
        <div v-if="!readonly" class="review-save-actions"><el-button :disabled="editingDisabled || !row.dirty" :loading="row.saving" @click="emit('save')">保存草稿</el-button><span>保存后回到本题预览；核对无误即可确认。</span></div>
      </div>
      <aside class="review-knowledge">
        <h3>知识点参考</h3>
        <template v-if="suggestions.length">
          <p class="muted">{{ row.selectionMode === 'suggestion' ? '知识点已默认填入题目表单，需要更改时直接调整。' : '以下为AI推荐依据，当前采用的知识点以题目表单为准。' }}</p>
          <details class="review-explanations"><summary>推荐理由与题目依据（{{ suggestions.length }}项）</summary><div v-for="suggestion in suggestions" :key="suggestion.knowledgePointId"><strong>{{ suggestion.path.at(-1) }}</strong><p>推荐理由：{{ suggestion.reason }}</p><p>题目依据：{{ suggestion.evidence }}</p><small>{{ suggestion.path.join(' / ') }}</small></div></details>
        </template>
        <p v-else class="muted">{{ row.item.status === 'queued' || row.item.status === 'running' ? 'AI仍在匹配。你也可以先手工选择知识点。' : '本题暂无可采用的建议，请在题目表单中手工选择知识点。' }}</p>
        <details v-if="warnings.length || row.item.error" class="review-warnings"><summary>需关注的疑点与错误（{{ warnings.length + (row.item.error ? 1 : 0) }}条）</summary><p v-if="row.item.error" class="item-error">{{ row.item.error.message }}</p><p v-for="warning in warnings" :key="warning">{{ warning }}</p></details>
        <p class="muted">{{ row.selectionMode === 'suggestion' ? '知识点由AI默认匹配，确认前请核对。' : row.selectionMode === 'manual' ? '当前知识点已按教师手工选择处理。' : '可在题目表单中手工选择知识点。' }}题目确认后保留原编号。</p>
      </aside>
    </div>
  </section>
</template>
<style scoped>
.import-review-detail { padding:18px;background:#f7faf9;border-top:1px solid #e1eae6;min-width:0; }.review-correction-notices { display:grid;gap:12px;margin-bottom:18px; }.review-correction-notices:empty { display:none; }.review-edit-layout { display:flex;flex-direction:column;gap:24px;align-items:stretch; }.review-fields,.review-knowledge { min-width:0; }.review-fields > h3,.review-knowledge > h3 { margin:0 0 18px;font-size:16px; }.review-fields :deep(.question-form) { gap:16px; }.review-fields :deep(.el-card__body) { padding:18px; }.review-fields :deep(.question-form h2) { font-size:15px;margin:0 0 16px; }.review-fields :deep(.question-form h3) { font-size:14px;margin:0; }.review-fields :deep(.option-heading .el-button) { margin:0 0 0 5px; }.review-fields :deep(.option-heading > div) { display:flex;gap:5px;flex-wrap:wrap; }.review-fields :deep(.option-heading > div .el-button) { margin:0; }.review-knowledge { position:static;order:-1; }.review-knowledge .el-alert { margin-bottom:14px; }.review-explanations,.review-warnings { margin:16px 0;border:1px solid #dce6e1;border-radius:6px;background:white;padding:12px 14px;font-size:13px;line-height:1.75;overflow-wrap:anywhere; }.review-explanations summary,.review-warnings summary { cursor:pointer;user-select:none; }.review-explanations > div { margin-top:12px;border-top:1px solid #e6ece9;padding-top:12px; }.review-explanations p { margin:6px 0; }.review-explanations small { color:#78908e; }.review-warnings { color:#97692b;border-color:#eadbc0;background:#fffdf8; }.review-warnings p { margin:12px 0 0; }.muted { color:#708783;font-size:13px;line-height:1.8; }.item-error { color:#b44438; }.review-save-actions { display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:18px; }.review-save-actions span { font-size:12px;color:#708783;line-height:1.7; }

</style>
