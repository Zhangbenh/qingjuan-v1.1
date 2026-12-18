<script setup lang="ts">
import { useQuestionEditor } from "./editor-flow";
import QuestionFields from "./QuestionFields.vue";
import QuestionPreview from "./QuestionPreview.vue";
import DraftDecision from "../roster/DraftDecision.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import MatchingSuggestions from "../question-imports/MatchingSuggestions.vue";
const { draft, detail, matchingStale, matchingBookId, matchingReview, applyMatchingSuggestions, manualMatching, assets, choices, scoreInput, effectiveId, dirty, loading, saving, error, errorCode, notice, readFailed, uncertain, isNew, readonly, disabled, blankPage, blankIndices, blankControlKey, listLocation, listLabel, guard, save, reload, allowCreateAgain, setStatus, activate, deleteDraft, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, addFiles, retryAsset } = useQuestionEditor();
</script>
<template>
  <section class="question-editor-page">
    <router-link :to="listLocation" class="back-link">← {{ listLabel }}</router-link>
    <PageHeading class="question-editor-heading" :title="isNew ? '新增题目' : '编辑题目'" description="五类题型 · 题干与选项图文 · 每题最多四张不同图片"><template v-if="detail" #actions><el-tag :type="detail.status === 'active' ? 'success' : detail.status === 'draft' ? 'warning' : 'info'">{{ detail.status === 'active' ? '可用' : detail.status === 'draft' ? '待校对草稿' : '已归档' }}</el-tag><el-button v-if="detail.allowedActions.includes('archive') || detail.allowedActions.includes('restore')" :disabled="saving || loading || readFailed" @click="setStatus">{{ detail.status === 'active' ? '归档题目' : '恢复题目' }}</el-button></template></PageHeading>
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" class="question-editor-alert" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="question-editor-alert" role="alert"><el-button v-if="!isNew && (readFailed || uncertain || errorCode === 'UPDATE_CONFLICT' || errorCode === 'STATE_CONFLICT' || errorCode === 'QUALITY_REVIEW_CONFLICT' || errorCode === 'QUESTION_REVIEW_REQUIRED')" link type="primary" :disabled="saving" @click="reload">读取最新题目</el-button><template v-if="uncertain && isNew"><router-link :to="listLocation" target="_blank" rel="noopener" class="verify-link">另开题库核对</router-link><el-button link type="primary" @click="allowCreateAgain">已核对，允许再次新建</el-button></template></el-alert>
    <el-alert v-if="readonly && detail?.status === 'archived'" title="题目已归档，内容只读。恢复后才能编辑；历史试卷副本不受影响。" type="info" :closable="false" class="question-editor-alert" />
    <el-alert v-if="detail?.status === 'draft'" title="草稿已保存在题库中，可暂缺题型、答案、分值或知识点。确认为可用后才允许组卷。" type="info" :closable="false" class="question-editor-alert" /><div v-if="loading" role="status" class="muted">正在读取题目…</div>
    <MatchingSuggestions v-if="detail?.importMatching" :context="detail.importMatching" :stale="matchingStale" :disabled="disabled" :draft="detail.status === 'draft'" :adopted="!!matchingReview" @adopt="applyMatchingSuggestions" @manual="manualMatching" />
    <div v-if="isNew || detail?.id === effectiveId" class="question-editor-layout">
      <div class="question-editor-form"><QuestionFields :draft="draft" :incomplete="isNew || detail?.status === 'draft'" :assets="assets" :choices="choices" v-model:score-input="scoreInput" :disabled="disabled" :blank-page="blankPage" :blank-indices="blankIndices" :blank-control-key="blankControlKey" :subject-editable="!matchingBookId" :knowledge-book-id="matchingBookId" @change-type="changeType" @change-blank-count="changeBlankCount" @add-option="addOption" @remove-option="removeOption" @move-option="moveOption" @blank-group="blankGroup" @files="addFiles" @retry-asset="retryAsset" /></div>
      <aside class="question-preview-panel"><el-card shadow="never"><h2>预览</h2><p class="muted">按当前输入显示，保存后保留当前状态，草稿须另行确认为可用。</p><QuestionPreview :question="draft" :assets="assets" :score-text="scoreInput" show-reference show-empty-explanation /></el-card></aside>
    </div>
    <div class="question-save-bar"><span :class="{ 'unsaved-label': dirty }">{{ saving ? '正在保存…' : uncertain ? '结果尚未确认' : dirty ? '有未保存修改' : isNew ? '新题目尚未保存' : '当前内容已读取' }}</span><div><el-button v-if="!isNew" :disabled="saving" @click="reload">重新读取</el-button><el-button v-if="!readonly && (isNew || detail?.status === 'draft')" :loading="saving" :disabled="disabled" @click="save(true, true)">保存草稿</el-button><el-button v-if="!readonly && detail?.status !== 'draft'" type="primary" :loading="saving" :disabled="disabled" @click="save()">保存题目</el-button><el-button v-if="detail?.allowedActions.includes('activate')" type="primary" :loading="saving" :disabled="disabled" @click="activate">确认为可用</el-button><el-button v-if="detail?.allowedActions.includes('delete')" type="danger" plain :disabled="saving || loading" @click="deleteDraft">删除草稿</el-button><el-button v-if="readonly && detail?.allowedActions.includes('restore')" type="primary" :loading="saving" :disabled="loading || readFailed" @click="setStatus">恢复后编辑</el-button></div></div>
    <DraftDecision :model-value="guard.visible.value" @choose="guard.settle" />
  </section>
</template>
<style scoped>
.question-editor-page { min-width: 0; padding-bottom: 90px; }
.question-editor-heading { flex-wrap: wrap; }
.question-editor-heading :deep(.heading-actions) { padding-top: 4px; justify-content: flex-end; }
.question-editor-heading .el-tag { margin-right: 12px; }
.back-link, .verify-link { color: #0f766e; }
.back-link { display: inline-block; margin-bottom: 20px; }
.question-editor-alert { margin: 16px 0; }
.question-editor-layout { display: grid; grid-template-columns: minmax(0, 1fr) 350px; gap: 24px; align-items: start; }
.question-editor-form { min-width: 0; }
.question-form { min-width: 0; display: grid; gap: 20px; }
.question-basic-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.question-basic-grid .el-input-number { width: 100%; }
.question-preview-panel { position: sticky; top: calc(var(--live-header-height, 72px) + 16px); max-height: calc(100vh - var(--live-header-height, 72px) - 104px); overflow: auto; min-width: 0; }
.question-preview-panel :deep(img) { max-height: 220px; }
.question-preview-panel .muted, .image-limits { font-size: 12px; line-height: 1.8; }
.question-option-editor { padding: 16px 0; border-top: 1px solid #e0e8e5; }
.option-heading { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.blank-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 24px; }
.question-save-bar { position: fixed; z-index: 100; bottom: 0; left: calc(var(--live-sidebar-width, 0px) + var(--live-content-gutter, 32px)); right: var(--live-content-gutter, 32px); display: flex; justify-content: space-between; align-items: center; gap: 20px; padding: 12px 20px; background: white; border: 1px solid #d9e5e0; box-shadow: 0 -4px 18px #1732390a; border-radius: 8px 8px 0 0; }
.unsaved-label { color: #a56b24; }
@media (max-width: 1360px) {
  .question-editor-layout { grid-template-columns: minmax(0, 1fr) 300px; gap: 20px; }
}
@media (max-width: 1023px) {
  .question-editor-layout, .question-basic-grid { grid-template-columns: minmax(0, 1fr); }
  .question-preview-panel { position: static; max-height: none; }
  .question-save-bar { left: 0; right: 0; border-radius: 0; flex-wrap: wrap; padding-bottom: calc(12px + env(safe-area-inset-bottom)); }
  .question-save-bar .el-button { min-height: 44px; }
}
</style>
