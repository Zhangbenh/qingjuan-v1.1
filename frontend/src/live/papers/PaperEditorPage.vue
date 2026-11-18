<script setup lang="ts">
import KnowledgeSelector from "../knowledge/KnowledgeSelector.vue";
import { usePaperEditor } from "./editor-flow";
import { paperStatusLabels } from "./types";
import { questionLabels } from "../questions/types";
import QuestionFields from "../questions/QuestionFields.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import PaperPreview from "./PaperPreview.vue";
import DraftDecision from "../roster/DraftDecision.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
const { publishPaper, route, draft, detail, assets, subjectInput, selected, selectedKey, moveTarget, moveTo, total, choices, dirty, showDraft, readonly, disabled, isNew, effectiveId, loading, saving, error, errorCode, notice, readFailed, uncertain, uncertainAction, blankPage, blankIndices, blankControlKey, previewMode, listLocation, guard, save, reload, allowWriteAgain, action, selectItem, changeSubject, moveItem, removeItem, addFiles, retryAsset, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, setPreview, previewPage, setPreviewPage, pickerOpen, pickerLoading, pickerAdding, pickerError, pickerForm, pickerData, pickerPreview, pickerSelectedIds, togglePicker, addChosen, loadPicker, openPicker, closePicker, chooseQuestion } = usePaperEditor();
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
    <el-dialog :model-value="pickerOpen" title="从题库选题" width="min(1000px, calc(100% - 64px))" :close-on-click-modal="false" @close="closePicker"><p class="muted">仅显示本人 {{ draft.subject }} 可用题目。每次加入都是独立副本，可重复加入同一来源。</p><form class="picker-filters" @submit.prevent="pickerForm.page = 1; loadPicker()"><el-input v-model="pickerForm.keyword" aria-label="选题关键词" placeholder="关键词" :maxlength="100" clearable /><el-select v-model="pickerForm.questionType" aria-label="选题题型" placeholder="全部题型" clearable><el-option v-for="(label, value) in questionLabels" :key="value" :label="label" :value="value" /></el-select><KnowledgeSelector v-model="pickerForm.knowledgeNodeIds" :subject="draft.subject" filter-mode label="选题知识点" /><el-select v-model="pickerForm.knowledgeMatch" aria-label="选题知识点匹配方式"><el-option value="any" label="匹配任一项" /><el-option value="all" label="匹配全部项" /></el-select><el-button type="primary" native-type="submit" :disabled="pickerAdding" :loading="pickerLoading">查询可用题目</el-button></form><el-alert v-if="pickerError" :title="pickerError" type="error" :closable="false" class="paper-alert" /><el-table :data="pickerData?.items ?? []" v-loading="pickerLoading" row-key="id" empty-text="没有同学科可用题目"><el-table-column label="选择" width="70"><template #default="{ row }"><el-checkbox :model-value="pickerSelectedIds.includes(row.id)" :aria-label="`选择题目${row.stemPreview}`" :disabled="pickerAdding" @change="(value: string | number | boolean) => togglePicker(row.id, Boolean(value))" /></template></el-table-column><el-table-column prop="stemPreview" label="题干摘要" min-width="260" /><el-table-column label="题型" width="90"><template #default="{ row }">{{ questionLabels[row.questionType as keyof typeof questionLabels] }}</template></el-table-column><el-table-column prop="defaultScore" label="分值" width="80" /><el-table-column label="操作" width="190"><template #default="{ row }"><el-button link type="primary" :disabled="pickerAdding" @click="chooseQuestion(row.id, true)">查看题目</el-button><el-button type="primary" plain size="small" :disabled="pickerAdding || disabled" @click="chooseQuestion(row.id)">加入本卷</el-button></template></el-table-column></el-table><el-pagination :current-page="pickerForm.page" :page-size="10" :total="pickerData?.total ?? 0" layout="total, prev, pager, next" @current-change="(page: number) => { pickerForm.page = page; loadPicker(); }" /><el-card v-if="pickerPreview" shadow="never" class="paper-alert"><h3>来源题预览</h3><QuestionPreview :question="pickerPreview" show-reference /></el-card><template #footer><span class="muted">本卷已有 {{ draft.items.length }} 题</span><el-button type="primary" :disabled="!pickerSelectedIds.length || disabled" :loading="pickerAdding" @click="addChosen(pickerSelectedIds)">加入选中题目（{{ pickerSelectedIds.length }}）</el-button><el-button @click="closePicker">完成选题</el-button></template></el-dialog>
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
.picker-filters { display: grid; grid-template-columns: minmax(0, 1.3fr) repeat(2, minmax(0, 1fr)) auto; gap: 12px; margin: 20px 0; }
.picker-filters > * { min-width: 0; }
@media (max-width: 1360px) {
  .paper-workspace { grid-template-columns: 220px minmax(0, 1fr); gap: 20px; }
}
</style>
