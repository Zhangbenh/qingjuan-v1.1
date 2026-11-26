<script setup lang="ts">
import { computed, ref } from "vue";
import { usePaperEditor } from "./editor-flow";
import { paperStatusLabels } from "./types";
import { questionLabels } from "../questions/types";
import QuestionFields from "../questions/QuestionFields.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import QuestionBankBrowser from "../questions/QuestionBankBrowser.vue";
import PaperPreview from "./PaperPreview.vue";
import DraftDecision from "../roster/DraftDecision.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
const { publishPaper, draft, detail, assets, subjectInput, selected, selectedKey, moveTarget, moveTo, total, choices, dirty, showDraft, readonly, disabled, isNew, effectiveId, loading, saving, error, errorCode, notice, readFailed, uncertain, uncertainAction, blankPage, blankIndices, blankControlKey, previewMode, listLocation, guard, save, reload, allowWriteAgain, action, selectItem, changeSubject, moveItem, removeItem, addFiles, retryAsset, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, setPreview, previewPage, setPreviewPage,
  pickerOpen, pickerAdding, pickerError, pickerNotice, pickerSelected, pickerPreview, pickerPreviewLoading, pickerPreviewError, inPaperQuestionNumbers, openPicker, closePicker, togglePicker, addChosen, previewQuestion, closePickerPreview,
} = usePaperEditor();
const showPickerSelection = ref(false);
const selectedQuestionIds = computed(() => new Set(pickerSelected.value.map((row) => row.id)));
const pickerPreviewOpen = computed(() => pickerPreviewLoading.value || !!pickerPreview.value || !!pickerPreviewError.value);
function inPaperLabel(id: string) { return `已入卷 · 第 ${inPaperQuestionNumbers.value.get(id)?.join("、")} 题`; }
</script>
<template>
  <section class="paper-editor-page">
    <router-link :to="listLocation" class="back-link">← 我的试卷</router-link>
    <PageHeading class="paper-heading" :title="isNew ? '新建试卷' : readonly ? '查看试卷' : '编排试卷'" description="选题入卷形成副本，修改本卷不会修改题库。"><template #actions><el-tag v-if="detail" :type="detail.status === 'draft' ? 'success' : 'info'">{{ paperStatusLabels[detail.status] }}</el-tag><el-button :disabled="loading || saving" @click="setPreview(!previewMode)">{{ previewMode ? '返回编排' : '整卷预览' }}</el-button><el-button v-if="!detail || detail.status !== 'archived'" type="primary" :disabled="loading || saving || readFailed || uncertain || !draft.items.length" @click="publishPaper">发布任务</el-button><template v-if="detail"><el-button v-if="detail.allowedActions.includes('copy')" :disabled="loading || saving || readFailed || uncertain" @click="action('copy')">复制为新草稿</el-button><el-button v-if="detail.allowedActions.includes('archive')" :disabled="loading || saving || readFailed || uncertain" @click="action('archive')">归档试卷</el-button><el-button v-if="detail.allowedActions.includes('delete')" type="danger" plain :disabled="loading || saving || readFailed || uncertain" @click="action('delete')">删除草稿</el-button></template></template></PageHeading>
    <el-alert v-if="notice" :title="notice" type="success" class="paper-alert" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="paper-alert" role="alert"><el-button v-if="effectiveId && (readFailed || uncertain || ['UPDATE_CONFLICT', 'PAPER_LOCKED', 'STATE_CONFLICT'].includes(errorCode))" link type="primary" :disabled="saving" @click="reload">读取最新试卷</el-button><template v-if="uncertainAction === 'copy' || uncertain && !effectiveId"><router-link :to="listLocation" target="_blank" rel="noopener" class="back-link">另开试卷列表核对</router-link><el-button link type="primary" @click="allowWriteAgain">已核对，允许再次操作</el-button></template></el-alert>
    <el-alert v-if="readonly && detail" :title="detail.status === 'archived' ? '试卷已归档，不能恢复。如需修改，请复制为新草稿。' : '试卷已锁定，内容只读。如需修改，请复制为新草稿。'" type="info" :closable="false" class="paper-alert" />
    <div v-if="loading" role="status" class="muted">正在读取试卷…</div>
    <template v-if="showDraft">
      <el-card v-if="previewMode" shadow="never" class="paper-alert"><PaperPreview :draft="draft" :assets="assets" :page="previewPage" @page="setPreviewPage" /></el-card>
      <template v-else>
        <el-card shadow="never" class="paper-meta"><el-form label-position="top" @submit.prevent="save()"><div class="paper-meta-grid"><el-form-item label="试卷名称"><el-input v-model="draft.title" aria-label="试卷名称" :disabled="disabled" placeholder="填写试卷名称" /></el-form-item><el-form-item label="试卷学科"><div class="subject-control"><el-input v-model="subjectInput" aria-label="试卷学科" :disabled="disabled" placeholder="先确定学科" @change="changeSubject" @keydown.enter.prevent="changeSubject" /><el-button :disabled="disabled || subjectInput.trim() === draft.subject" @click="changeSubject">确定学科</el-button></div></el-form-item></div><el-form-item label="试卷说明"><el-input v-model="draft.description" aria-label="试卷说明" type="textarea" :rows="2" :disabled="disabled" /></el-form-item></el-form><div class="paper-summary"><span>共 <b>{{ draft.items.length }}</b> 题</span><span>满分 <b>{{ total ?? '待核对分值' }}</b></span><el-button v-if="!readonly" type="primary" plain :disabled="disabled || draft.items.length >= 999" @click="openPicker">从题库选题</el-button><span class="muted">可保存空草稿，最多999题</span></div></el-card>
        <div class="paper-workspace">
          <aside class="paper-queue"><h2>卷内题目</h2><p class="muted">切题保留整卷未保存修改</p><el-empty v-if="!draft.items.length" description="先从题库选题" :image-size="70" /><div v-for="(item, index) in draft.items" :key="item.key" class="paper-queue-row" :class="{ selected: selectedKey === item.key }"><button type="button" class="paper-item-button" :aria-label="`选择第${index + 1}题`" @click="selectItem(item)"><b>{{ index + 1 }}. {{ questionLabels[item.question.content.questionType] }}</b><span>{{ item.scoreInput }}分 · {{ item.paperItemId ? '已保存' : '未保存' }}</span><span class="queue-stem">{{ item.question.content.stem.filter(b => b.type === 'text').map(b => b.type === 'text' ? b.text : '').join(' ') || '图片题面' }}</span></button><div v-if="!readonly" class="queue-actions"><el-button size="small" :aria-label="`第${index + 1}题上移`" :disabled="disabled || index === 0" @click="moveItem(index, -1)">上移</el-button><el-button size="small" :aria-label="`第${index + 1}题下移`" :disabled="disabled || index === draft.items.length - 1" @click="moveItem(index, 1)">下移</el-button><el-button size="small" :aria-label="`移除第${index + 1}题`" :disabled="disabled" @click="removeItem(index)">移除</el-button></div></div></aside>
          <main class="paper-item-editor"><template v-if="selected"><div class="paper-item-heading"><h2>第{{ draft.items.indexOf(selected) + 1 }}题</h2><el-tag effect="plain">{{ selected.sourceQuestionId ? '题库副本' : '已有卷内题' }}</el-tag><div v-if="!readonly" class="move-target"><el-input v-model="moveTarget" aria-label="移动目标题号" inputmode="numeric" placeholder="目标题号" :disabled="disabled" @keydown.enter.prevent="moveTo" /><el-button :disabled="disabled" @click="moveTo">移至指定题号</el-button></div></div><QuestionFields :key="selected.key" :draft="selected.question" :assets="assets" :choices="choices" v-model:score-input="selected.scoreInput" :disabled="disabled" :blank-page="blankPage" :blank-indices="blankIndices" :blank-control-key="blankControlKey" score-label="本卷分值" score-aria="卷内题目分值" @change-type="changeType" @change-blank-count="changeBlankCount" @add-option="addOption" @remove-option="removeOption" @move-option="moveOption" @blank-group="blankGroup" @files="addFiles" @retry-asset="retryAsset" /><el-card shadow="never" class="current-preview"><h2>本题预览</h2><QuestionPreview :question="selected.question" :assets="assets" :score-text="selected.scoreInput" show-reference /></el-card></template><el-card v-else shadow="never"><el-empty description="选题后可在这里修改本卷内容、参考答案与分值" /></el-card></main>
        </div>
      </template>
    </template>
    <div class="paper-save-bar"><span :class="{ unsaved: dirty }">{{ saving ? '正在保存…' : uncertain ? '操作结果尚未确认' : dirty ? '整卷有未保存修改' : isNew ? '新试卷尚未保存' : '当前内容已读取' }}</span><div><el-button v-if="effectiveId" :disabled="saving" @click="reload">重新读取试卷</el-button><el-button v-if="!readonly" type="primary" :loading="saving" :disabled="disabled" @click="save()">保存整卷</el-button></div></div>
    <el-dialog :model-value="pickerOpen" title="从题库选题" class="paper-picker-dialog"
      width="min(1260px, calc(100vw - 32px))" top="3vh" append-to-body
      :close-on-click-modal="false" :close-on-press-escape="!pickerAdding" :show-close="!pickerAdding" @close="closePicker">
      <template #header="{ titleId, titleClass }">
        <div class="picker-heading">
          <h2 :id="titleId" :class="titleClass">从题库选题</h2>
          <p>{{ draft.title.trim() || '新试卷' }} · {{ draft.subject }} · 本人可用题目</p>
        </div>
      </template>
      <el-alert v-if="pickerError" :title="pickerError" type="error" :closable="false" class="picker-feedback" role="alert" />
      <el-alert v-else-if="pickerNotice" :title="pickerNotice" type="success" :closable="false" class="picker-feedback" />
      <QuestionBankBrowser v-if="draft.subject" :key="draft.subject" :paper-subject="draft.subject" :saving="pickerAdding">
        <template #selection="{ row }">
          <el-checkbox v-if="!inPaperQuestionNumbers.has(row.id)" :model-value="selectedQuestionIds.has(row.id)"
            :aria-label="'选择题目' + (row.stemPreview || '图片题面')" :disabled="pickerAdding || disabled"
            @change="(value: string | number | boolean) => togglePicker(row, Boolean(value))" />
        </template>
        <template #actions="{ row }">
          <span v-if="inPaperQuestionNumbers.has(row.id)" class="in-paper-mark">{{ inPaperLabel(row.id) }}</span>
          <el-button link type="primary" :disabled="pickerAdding" @click="previewQuestion(row)">预览题目</el-button>
          <el-button size="small" type="primary" plain :disabled="pickerAdding || disabled" @click="addChosen([row])">
            {{ inPaperQuestionNumbers.has(row.id) ? '再次加入' : '加入卷末' }}
          </el-button>
        </template>
      </QuestionBankBrowser>
      <section v-if="showPickerSelection" id="paper-picker-selection-panel" class="picker-selection"
        aria-label="待加入题目清单" data-testid="paper-picker-selection">
        <h3>待加入题目清单</h3>
        <ol v-if="pickerSelected.length">
          <li v-for="row in pickerSelected" :key="row.id">
            <div class="picker-picked-row">
              <span :title="row.stemPreview">{{ row.stemPreview || '图片题面' }}</span>
              <el-button link type="primary" :disabled="pickerAdding" :aria-label="'取消勾选' + (row.stemPreview || '图片题面')" @click="togglePicker(row, false)">取消勾选</el-button>
            </div>
          </li>
        </ol>
        <p v-else class="muted">勾选题目后，可在这里核对加入顺序。</p>
      </section>
      <template #footer>
        <div class="picker-footer">
          <div class="picker-totals">
            <span>本卷已有 {{ draft.items.length }} 题</span>
            <strong aria-live="polite">已选 {{ pickerSelected.length }} 题</strong>
            <el-button link type="primary" :aria-expanded="showPickerSelection" aria-controls="paper-picker-selection-panel"
              @click="showPickerSelection = !showPickerSelection">{{ showPickerSelection ? '收起清单' : '查看清单' }}</el-button>
          </div>
          <div class="picker-buttons">
            <el-button type="primary" :disabled="!pickerSelected.length || disabled" :loading="pickerAdding"
              @click="addChosen(pickerSelected)">将 {{ pickerSelected.length }} 题加入卷末</el-button>
            <el-button :disabled="pickerAdding" @click="closePicker">返回编排</el-button>
          </div>
        </div>
      </template>
    </el-dialog>
    <el-dialog :model-value="pickerPreviewOpen" title="题目预览" width="min(680px, calc(100vw - 40px))" top="7vh"
      append-to-body :close-on-click-modal="false" @close="closePickerPreview">
      <div class="picker-preview" v-loading="pickerPreviewLoading">
        <el-alert v-if="pickerPreviewError" :title="pickerPreviewError" type="error" :closable="false" />
        <QuestionPreview v-else-if="pickerPreview" :question="pickerPreview" show-reference lazy-images />
      </div>
    </el-dialog>
    <DraftDecision :model-value="guard.visible.value" @choose="guard.settle" />
  </section>
</template>
<style scoped>
.paper-editor-page { min-width: 0; padding-bottom: 90px; }
.paper-heading, .paper-summary, .paper-item-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.paper-heading { justify-content: space-between; align-items: flex-start; }
.paper-heading :deep(.heading-actions) { justify-content: flex-end; max-width: 610px; padding-top: 4px; }
.back-link { color: #0f766e; margin-right: 12px; }
.paper-editor-page > .back-link { display: inline-block; margin-bottom: 20px; }
.paper-alert { margin: 16px 0; }
.paper-meta { margin: 20px 0; }
.paper-meta-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
.subject-control { display: flex; width: 100%; gap: 8px; }
.paper-workspace { display: grid; grid-template-columns: 245px minmax(0, 1fr); gap: 24px; align-items: start; }
.paper-queue { position: sticky; top: calc(var(--live-header-height, 72px) + 16px); max-height: calc(100vh - var(--live-header-height, 72px) - 104px); overflow-y: auto; min-width: 0; background: white; border: 1px solid #dce6e3; border-radius: 8px; padding: 16px; }
.paper-queue h2 { font-size: 16px; }
.paper-queue > .muted { font-size: 12px; }
.paper-queue-row { border: 1px solid #e0e8e5; border-radius: 6px; margin: 12px 0; padding: 8px; }
.paper-queue-row.selected { border-color: #0f766e; background: #f3faf8; }
.paper-item-button { width: 100%; background: transparent; border: 0; text-align: left; cursor: pointer; display: grid; gap: 6px; color: #28484c; font: inherit; }
.paper-item-button > span { font-size: 12px; color: #697f83; }
.queue-stem { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.queue-actions { display: flex; gap: 4px; margin-top: 10px; }
.queue-actions .el-button + .el-button { margin-left: 0; }
.paper-item-editor { min-width: 0; }
.paper-item-heading { margin-bottom: 16px; }
.move-target { display: flex; gap: 8px; margin-left: auto; }
.move-target .el-input { width: 110px; }
.current-preview { margin-top: 20px; }
.paper-save-bar { position: fixed; z-index: 100; bottom: 0; left: calc(var(--live-sidebar-width, 0px) + var(--live-content-gutter, 32px)); right: var(--live-content-gutter, 32px); display: flex; justify-content: space-between; align-items: center; gap: 20px; padding: 12px 20px; background: white; border: 1px solid #d9e5e0; box-shadow: 0 -4px 18px #1732390a; border-radius: 8px 8px 0 0; }
.unsaved { color: #a56b24; }
:global(.paper-picker-dialog.el-dialog) { display: flex; flex-direction: column; height: min(850px, 94dvh); margin-bottom: 0; }
:global(.paper-picker-dialog > .el-dialog__body) { display: flex; flex-direction: column; flex: 1; min-height: 0; gap: 10px; }
.picker-heading h2 { margin: 0 0 3px; font-size: 20px; color: #213b45; }
.picker-heading p { margin: 0; color: #536b70; font-size: 13px; overflow-wrap: anywhere; }
.picker-feedback { flex: 0 0 auto; }
.picker-footer { display: flex; width: 100%; justify-content: space-between; flex-wrap: wrap; gap: 8px 14px; align-items: center; }
.picker-totals, .picker-buttons { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; }
.picker-totals { text-align: left; }
.picker-buttons .el-button { margin-left: 0; }
.in-paper-mark { color: #176347; background: #eaf6ef; border-radius: 4px; padding: 3px 7px; font-size: 12px; }
.picker-selection { flex: 0 1 auto; min-height: 42px; max-height: min(182px, 24dvh); overflow: auto; border: 1px solid #dce6e5; border-radius: 6px; background: #fff; }
.picker-selection h3 { margin: 0; padding: 9px 12px 5px; color: #24484a; font-size: 14px; }
.picker-selection ol { margin: 0; padding: 0 12px 6px 34px; }
.picker-selection li { padding: 3px 0; }
.picker-selection li + li { border-top: 1px solid #edf0f2; }
.picker-picked-row { display: flex; gap: 12px; justify-content: space-between; align-items: center; }
.picker-picked-row span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.picker-picked-row .el-button { flex-shrink: 0; }
.picker-selection > p { margin: 0; padding: 4px 12px 10px; }
.picker-preview { min-height: 72px; max-height: calc(85dvh - 90px); overflow: auto; }
@media (max-width: 720px) { .picker-totals, .picker-buttons { gap: 4px 9px; } }
@media (max-width: 1360px) {
  .paper-workspace { grid-template-columns: 220px minmax(0, 1fr); gap: 20px; }
}
</style>
