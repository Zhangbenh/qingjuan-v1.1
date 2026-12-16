<script setup lang="ts">
import { computed } from "vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
import DraftDecision from "../roster/DraftDecision.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import { questionLabels } from "../questions/types";
import KnowledgeTags from "./KnowledgeTags.vue";
import KnowledgeSourceFields from "./KnowledgeSourceFields.vue";
import { useKnowledgeManagement } from "./management-flow";
import { nodeStatus, scopeLabels } from "./management-model";
const { query, canManage, catalogLoading, catalogError, selected, usage, detailLoading, detailError, usageError, notice, tree, expandedIds, selectedPath, inactiveAncestor,
  questions, questionsLoading, questionsError, questionSearch, preview, previewLoading, previewError, previewOpen, editor, draft, dirty, editorError, editorErrorCode, saving, disabled, uncertain, uncertainChecked, search, parent, guard,
  loadCatalog, loadSelected, loadQuestions, selectNode, setTab, searchTree, searchQuestions, questionPage, beginCreate, beginEdit, save, reloadEditor, acknowledgeUncertain, beforeClose, toggleStatus, openPreview, closePreview, editQuestion, copyId, formatTime, nodeLabels } = useKnowledgeManagement();
const draftVisible = guard.visible;
const allowDraft = guard.allow, settleDraft = guard.settle;
const editorTitle = computed(() => `${editor.value === "edit" ? "编辑" : "新增"}${nodeLabels[draft.nodeType]}`);
const addLabel = computed(() => selected.value ? ({ book: "新增单元", unit: "新增课时", lesson: "新增知识点", point: "新增同课知识点" } as const)[selected.value.nodeType] : "新增册书");
const selectableDescription = computed(() => selected.value?.status === "inactive" ? "自身停用，暂不能新增选择" : selected.value?.effectiveActive ? "整条归属链启用" : "受上级停用影响，暂不能新增选择");
</script>

<template>
  <section class="knowledge-management-page">
    <PageHeading title="知识点管理" description="按册书、单元、课时维护标准知识点。">
<template #actions>
<el-tag :type="canManage ? 'success' : 'info'" effect="plain">{{ canManage ? '可维护目录' : '目录只读' }}</el-tag>
</template>
</PageHeading>
    <el-alert v-if="notice" :title="notice" type="success" class="knowledge-alert" @close="notice = ''" />
    <el-alert v-if="catalogError" :title="catalogError" type="error" :closable="false" class="knowledge-alert">
<el-button link @click="loadCatalog">重试读取目录</el-button>
</el-alert>
    <p v-if="!canManage && !catalogLoading" class="muted knowledge-readonly">你可以浏览标准目录，并在自己的题目中选择知识点。目录由维护教师统一管理。</p>
    <div class="knowledge-workspace">
      <el-card shadow="never" class="directory-card" v-loading="catalogLoading">
        <template #header>
<div class="panel-heading">
<h2>四层目录</h2>
<el-button v-if="canManage" link type="primary" :disabled="saving" @click="beginCreate('book')">新增册书</el-button>
</div>
</template>
        <form class="directory-search" @submit.prevent="searchTree">
<el-input v-model="search.keyword" aria-label="搜索目录" placeholder="搜索名称、课时或知识点" :maxlength="100" clearable />
<el-select v-model="search.availability" aria-label="目录状态筛选" @change="searchTree">
<el-option value="all" label="全部状态" />
<el-option value="draft" label="题库草稿" />
<el-option value="active" label="正常可用" />
<el-option value="inactive" label="暂不可用" />
</el-select>
<el-button native-type="submit" :disabled="saving">查询目录</el-button>
</form>
        <el-tree :key="`${query.keyword}:${query.availability}:${expandedIds.join(',')}`" :data="tree" node-key="id" :current-node-key="query.nodeId" :default-expanded-keys="expandedIds" :expand-on-click-node="false" highlight-current empty-text="没有符合条件的目录" aria-label="四层知识目录" @node-click="selectNode">
          <template #default="{ data }">
<div class="directory-node" :data-knowledge-id="data.id">
<span>{{ data.name }}</span>
<small v-if="data.nodeType === 'book'" class="muted">{{ data.subject }} · {{ data.publisher }} · {{ data.edition }}</small>
<small v-if="!data.effectiveActive" class="muted">{{ nodeStatus(data) }}</small>
</div>
</template>
        </el-tree>
        <p class="muted directory-note">按册书、单元、课时和具体知识点组织；搜索结果保留上级路径。</p>
      </el-card>

      <el-card shadow="never" class="node-card" v-loading="detailLoading">
        <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" class="knowledge-alert">
<el-button link @click="loadSelected">读取最新节点</el-button>
</el-alert>
        <template v-if="selected">
          <el-breadcrumb separator="›" class="node-path">
<el-breadcrumb-item v-for="node in selectedPath" :key="node.id">
<el-button link type="primary" :disabled="saving" @click="selectNode(node)">{{ node.name }}</el-button>
</el-breadcrumb-item>
</el-breadcrumb>
          <div class="node-heading">
<div>
<h2>{{ selected.name }}</h2>
<div class="node-badges">
<el-tag type="info" size="small">{{ nodeLabels[selected.nodeType] }}</el-tag>
<el-tag :type="selected.effectiveActive ? 'success' : 'info'" size="small">{{ nodeStatus(selected) }}</el-tag>
<el-tag v-if="selected.nodeType === 'point' && selected.contentScope" type="info" size="small">{{ scopeLabels[selected.contentScope] }}</el-tag>
</div>
</div>
<div v-if="canManage" class="node-actions">
<el-button :disabled="saving" @click="beginEdit">编辑{{ nodeLabels[selected.nodeType] }}</el-button>
<el-button :disabled="saving" :loading="saving && !editor" @click="toggleStatus">{{ selected.status === 'active' ? '停用' : '启用' }}</el-button>
</div>
</div>
          <el-tabs :model-value="query.tab" @tab-change="setTab">
<el-tab-pane label="基本信息" name="info" />
<el-tab-pane :label="usage ? `我的关联题目（${usage.myQuestions.total}）` : '我的关联题目'" name="questions" />
</el-tabs>
          <template v-if="query.tab === 'info'">
            <el-descriptions :column="1" class="node-details" :label-width="100">
              <el-descriptions-item label="节点名称">{{ selected.name }}</el-descriptions-item>
              <el-descriptions-item label="所属位置">
<div class="position-tags">
<el-tag v-for="node in selectedPath.filter(node => node.id !== selected!.id)" :key="node.id" type="info" size="small">{{ node.name }}</el-tag>
<span v-if="!selected.parentId">册书根目录</span>
</div>
</el-descriptions-item>
              <el-descriptions-item label="显示顺序">{{ selected.sortOrder }}</el-descriptions-item>
              <template v-if="selected.nodeType === 'book'">
<el-descriptions-item label="学科">{{ selected.subject }}</el-descriptions-item>
<el-descriptions-item label="出版社">{{ selected.publisher }}</el-descriptions-item>
<el-descriptions-item label="教材版本">{{ selected.edition }}</el-descriptions-item>
<el-descriptions-item label="年级／册别">{{ selected.gradeLevel }}年级 · {{ selected.volume }}</el-descriptions-item>
</template>
              <template v-if="selected.nodeType === 'point'">
<el-descriptions-item label="知识点范围">{{ selected.contentScope ? scopeLabels[selected.contentScope] : '—' }}</el-descriptions-item>
<el-descriptions-item label="考查说明">
<span class="preserve-lines">{{ selected.description }}</span>
</el-descriptions-item>
<el-descriptions-item label="内容边界">
<span class="preserve-lines">{{ selected.boundary || '未填写' }}</span>
</el-descriptions-item>
<el-descriptions-item label="来源">
<ul v-if="selected.sourceRefs?.length" class="source-list">
<li v-for="(source, index) in selected.sourceRefs" :key="index">
<a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
<small class="muted">{{ source.location || '未注明页码或位置' }}</small>
</li>
</ul>
<span v-else>未填写</span>
</el-descriptions-item>
</template>
              <el-descriptions-item :label="selected.nodeType === 'point' ? '知识点编号' : '目录编号'">
<div class="node-id">
<code>{{ selected.id }}</code>
<el-button link type="primary" @click="copyId">复制编号</el-button>
</div>
</el-descriptions-item>
              <el-descriptions-item label="可用状态">{{ selectableDescription }}<el-button v-if="inactiveAncestor" link type="primary" @click="selectNode(inactiveAncestor)">查看停用上级</el-button>
</el-descriptions-item>
              <el-descriptions-item label="最近更新">{{ formatTime(selected.updatedAt) }}</el-descriptions-item>
            </el-descriptions>
            <el-alert v-if="usageError" :title="'使用情况读取失败：' + usageError" type="warning" :closable="false">
<el-button link @click="loadSelected">重试读取</el-button>
</el-alert>
            <div v-if="usage" class="node-usage">
<p>覆盖 <b>{{ usage.coveredPointCount }}</b> 个具体知识点，当前可新增选择 <b>{{ usage.selectablePointCount }}</b> 个。</p>
<p class="muted">我的题库关联 {{ usage.myQuestions.total }} 题（可用 {{ usage.myQuestions.active }}，归档 {{ usage.myQuestions.archived }}）<template v-if="usage.myQuestions.draft !== undefined">；待校对草稿另计 {{ usage.myQuestions.draft }} 题</template><template v-if="usage.catalogQuestions">；全库关联 {{ usage.catalogQuestions.total }} 题</template>。统计时间：{{ formatTime(usage.asOf) }}。</p>
</div>
            <div v-if="canManage" class="add-child">
<el-button link type="primary" :disabled="saving" @click="beginCreate()">＋ {{ addLabel }}</el-button>
</div>
          </template>
          <template v-else>
            <p class="muted related-note">仅显示自己创建的题目；上层目录包含后代知识点，同一道题只计一次。</p>
            <form class="question-search" @submit.prevent="searchQuestions">
<el-input v-model="questionSearch.keyword" aria-label="关联题目关键词" placeholder="搜索题干或知识点" :maxlength="100" clearable />
<el-select v-model="questionSearch.status" aria-label="关联题目状态">
<el-option value="all" label="全部状态" />
<el-option value="active" label="可用题目" />
<el-option value="archived" label="已归档" />
</el-select>
<el-button native-type="submit" :loading="questionsLoading">查询题目</el-button>
</form>
            <el-alert v-if="questionsError" :title="questionsError" type="error" :closable="false">
<el-button link @click="loadQuestions">重试读取题目</el-button>
</el-alert>
            <el-table v-else :data="questions?.items ?? []" v-loading="questionsLoading" row-key="id" empty-text="没有符合条件的我的关联题目" aria-label="我的关联题目列表">
<el-table-column label="题目" min-width="220">
<template #default="{ row }">
<div class="preserve-lines">{{ row.stemPreview || '图片题干' }}</div>
<KnowledgeTags :groups="row.knowledgeGroups" :tags="row.knowledgeTags" />
</template>
</el-table-column>
<el-table-column label="题型" width="90">
<template #default="{ row }">{{ row.questionType ? questionLabels[row.questionType as keyof typeof questionLabels] : '待确定' }}</template>
</el-table-column>
<el-table-column label="状态" width="90">
<template #default="{ row }">
<el-tag :type="row.status === 'active' ? 'success' : row.status === 'draft' ? 'warning' : 'info'" size="small">{{ row.status === 'active' ? '可用' : row.status === 'draft' ? '草稿' : '已归档' }}</el-tag>
</template>
</el-table-column>
<el-table-column label="操作" width="160">
<template #default="{ row }">
<el-button link type="primary" @click="openPreview(row.id)">预览题目</el-button>
<el-button link type="primary" @click="editQuestion(row)">{{ row.allowedActions.includes('edit') ? '编辑题目' : '查看题目' }}</el-button>
</template>
</el-table-column>
</el-table>
            <el-pagination v-if="questions && !questionsError" :current-page="query.questionPage" :page-size="20" :total="questions.total" layout="total, prev, pager, next" class="related-pagination" @current-change="questionPage" />
          </template>
        </template>
        <el-empty v-else-if="!detailLoading && !detailError" description="从左侧选择目录，查看信息和关联题目" />
      </el-card>
    </div>
    <el-drawer :model-value="!!editor" :title="editorTitle" size="min(600px, calc(100vw - 24px))" :before-close="beforeClose" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" class="knowledge-editor">
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" class="knowledge-alert" role="alert">
<el-button v-if="editorErrorCode === 'UPDATE_CONFLICT'" link type="primary" @click="reloadEditor">读取最新目录</el-button>
<template v-if="uncertain">
<el-button link type="primary" @click="loadCatalog">重新读取目录核对</el-button>
<el-button link type="primary" :disabled="!uncertainChecked" @click="acknowledgeUncertain">已核对，允许再次保存</el-button>
</template>
</el-alert>
      <el-alert v-if="parent && !parent.effectiveActive" title="上级目录当前不可用，可以准备资料；整条归属链启用后才能在题目中新增选择。" type="info" :closable="false" class="knowledge-alert" />
      <el-form label-position="top" @submit.prevent="save">
        <div class="two-fields">
<el-form-item label="目录层级">
<el-input :model-value="nodeLabels[draft.nodeType]" disabled />
</el-form-item>
<el-form-item label="直属上级">
<el-input :model-value="parent?.name ?? '册书根目录'" disabled />
</el-form-item>
</div>
        <el-form-item label="名称" required>
<el-input v-model="draft.name" aria-label="目录名称" :maxlength="50" show-word-limit :disabled="disabled" />
<p class="muted field-note">一个独立名称，不能含空白；同一上级下不能重名。</p>
</el-form-item>
        <el-form-item label="显示顺序" required>
<el-input-number v-model="draft.sortOrder" aria-label="显示顺序" :min="1" :max="2147483647" :step="1" :precision="0" :disabled="disabled" />
</el-form-item>
        <template v-if="draft.nodeType === 'book'">
<el-form-item label="学科" required>
<SubjectSelect v-model="draft.subject" mode="entry" aria-label="册书学科" :disabled="disabled || editor === 'edit'" />
</el-form-item>
<el-form-item label="出版社" required>
<el-input v-model.trim="draft.publisher" aria-label="出版社" :maxlength="100" :disabled="disabled || editor === 'edit'" />
</el-form-item>
<el-form-item label="教材版本" required>
<el-input v-model.trim="draft.edition" aria-label="教材版本" :maxlength="100" placeholder="如2026年新编" :disabled="disabled || editor === 'edit'" />
</el-form-item>
<div class="two-fields">
<el-form-item label="年级" required>
<el-input-number v-model="draft.gradeLevel" aria-label="年级" :min="1" :max="12" :precision="0" :disabled="disabled || editor === 'edit'" />
</el-form-item>
<el-form-item label="册别" required>
<el-select v-model="draft.volume" aria-label="册别" :disabled="disabled || editor === 'edit'">
<el-option label="上册" value="上册" />
<el-option label="下册" value="下册" />
<el-option label="全一册" value="全一册" />
</el-select>
</el-form-item>
</div>
<p class="muted field-note">学科、出版社、版本、年级和册别建立后固定。</p>
</template>
        <template v-if="draft.nodeType === 'point'">
<el-form-item label="知识点范围" required>
<el-select v-model="draft.contentScope" aria-label="知识点范围" :disabled="disabled">
<el-option v-for="(label, value) in scopeLabels" :key="value" :value="value" :label="label" />
</el-select>
</el-form-item>
<el-form-item label="考查说明" required>
<el-input v-model="draft.description" aria-label="考查说明" type="textarea" :rows="3" :maxlength="2000" show-word-limit :disabled="disabled" />
</el-form-item>
<el-form-item label="内容边界">
<el-input v-model="draft.boundary" aria-label="内容边界" type="textarea" :rows="3" :maxlength="2000" show-word-limit :disabled="disabled" />
</el-form-item>
<div class="panel-heading source-heading">
<h3>来源</h3>
<el-button link type="primary" :disabled="disabled || draft.sourceRefs.length >= 20" @click="draft.sourceRefs.push({ title: '', url: '', location: '' })">添加来源</el-button>
</div>
<p v-if="!draft.sourceRefs.length" class="muted field-note">可补充教材页码或调研来源，最多20条。</p>
<KnowledgeSourceFields v-for="(source, index) in draft.sourceRefs" :key="index" :source="source" :index="index" :disabled="disabled" @remove="draft.sourceRefs.splice(index, 1)" />

</template>
      </el-form>
      <template #footer>
<div class="drawer-footer">
<span class="muted">{{ saving ? '正在保存…' : uncertain ? '保存结果待核对' : dirty ? '有未保存修改' : '尚未修改' }}</span>
<div>
<el-button :disabled="saving" @click="allowDraft">取消</el-button>
<el-button type="primary" :loading="saving" :disabled="disabled" @click="save">保存</el-button>
</div>
</div>
</template>
    </el-drawer>
    <el-drawer :model-value="previewOpen" title="题目预览" size="min(760px, calc(100vw - 24px))" @close="closePreview">
<div v-loading="previewLoading">
<el-alert v-if="previewError" :title="previewError" type="error" :closable="false" />
<QuestionPreview v-if="preview" :question="preview" show-reference />
<el-button v-if="preview" class="knowledge-alert" type="primary" @click="editQuestion(preview)">{{ preview.allowedActions.includes('edit') ? '编辑题目' : '查看题目' }}</el-button>
</div>
</el-drawer>
    <DraftDecision :model-value="draftVisible" @choose="settleDraft" />
  </section>
</template>

<style scoped>
.knowledge-management-page { min-width: 0; }
.knowledge-alert, .knowledge-readonly { margin: 16px 0; }
.knowledge-workspace { display: grid; grid-template-columns: minmax(270px, 310px) minmax(0, 1fr); gap: 20px; margin-top: 22px; align-items: start; }
.directory-card, .node-card { min-width: 0; }
.panel-heading, .node-heading, .node-actions, .node-badges, .position-tags, .node-id, .drawer-footer { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.panel-heading, .node-heading, .drawer-footer { justify-content: space-between; }
h2, h3 { margin: 0; font-weight: 500; } h2 { font-size: 18px; } h3 { font-size: 16px; }
.directory-search { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; margin-bottom: 18px; }.directory-search .el-button { justify-self: end; }
.directory-node { display: flex; flex-direction: column; flex: 1; padding: 6px 0; min-width: 0; white-space: normal; overflow-wrap: anywhere; }.directory-node small { font-size: 11px; line-height: 1.6; }
.directory-note { font-size: 12px; line-height: 1.7; margin: 18px 0 0; }
.directory-card :deep(.el-tree-node__content) { min-height: 34px; height: auto; align-items: start; padding-top: 1px; padding-bottom: 1px; }.directory-card :deep(.el-tree-node__label) { white-space: normal; }.directory-card :deep(.el-tree-node__expand-icon) { margin-top: 7px; }.directory-card :deep(.el-tree-node.is-current > .el-tree-node__content) { background: #eaf5f2; color: #0f766e; border-radius: 4px; }
.node-path { margin-bottom: 18px; line-height: 1.8; }.node-heading { align-items: flex-start; margin-bottom: 16px; }.node-heading h2 { overflow-wrap: anywhere; }.node-actions { justify-content: flex-end; flex-shrink: 0; }.node-actions .el-button + .el-button { margin-left: 0; }.node-badges { margin-top: 8px; }
.node-details { margin-top: 20px; }.node-details :deep(.el-descriptions__cell) { padding-bottom: 18px; overflow-wrap: anywhere; }.node-details :deep(.el-descriptions__label) { color: #72868c; }
.preserve-lines { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8; }.source-list { padding-left: 18px; margin: 0; }.source-list li { margin-bottom: 8px; }.source-list small { display: block; }.source-list a { color: #0f766e; }
.node-id code { font-size: 12px; user-select: all; overflow-wrap: anywhere; }.node-usage { margin-top: 8px; padding-top: 14px; border-top: 1px solid #e2e9eb; line-height: 1.8; }.node-usage p { margin: 4px 0; font-size: 12px; }.add-child { margin-top: 20px; padding-top: 14px; border-top: 1px solid #e2e9eb; }
.related-note { font-size: 12px; line-height: 1.8; margin: 8px 0 18px; }.question-search { display: grid; grid-template-columns: minmax(120px, 1fr) 140px auto; gap: 10px; margin-bottom: 18px; }.related-pagination { justify-content: flex-end; margin-top: 18px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
.two-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }.two-fields > * { min-width: 0; }.field-note { font-size: 12px; line-height: 1.8; margin: 6px 0 16px; }.source-heading { margin: 20px 0 12px; }.source-editor { border-top: 1px solid #e2e9eb; padding-top: 14px; margin-top: 12px; }.source-editor > .panel-heading { margin-bottom: 12px; }.source-editor b { font-size: 13px; font-weight: 500; }.drawer-footer > div { display: flex; gap: 10px; }.drawer-footer .el-button + .el-button { margin-left: 0; }
@media (max-width: 1200px) { .knowledge-workspace { grid-template-columns: minmax(230px, 270px) minmax(0, 1fr); gap: 16px; }.question-search { grid-template-columns: minmax(120px, 1fr) 130px; }.question-search .el-button { justify-self: end; grid-column: 1 / -1; } }
@media (max-width: 900px) { .knowledge-workspace { grid-template-columns: minmax(0, 1fr); }.directory-search { grid-template-columns: minmax(0, 1fr) 150px auto; }.two-fields { grid-template-columns: minmax(0, 1fr); gap: 0; } }
@media (max-width: 560px) { .directory-search, .question-search { grid-template-columns: minmax(0, 1fr); }.node-actions { justify-content: flex-start; }.drawer-footer { gap: 12px; } }
</style>
