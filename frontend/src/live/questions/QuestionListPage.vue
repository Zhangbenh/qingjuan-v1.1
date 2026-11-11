<script setup lang="ts">
import { useQuestionList } from "./list-flow";
import { questionLabels } from "./types";
import QuestionPreview from "./QuestionPreview.vue";
const { route, filters, form, data, paginationTotal, preview, loading, previewLoading, saving, error, previewError, notice, load, loadPreview, search, page, openPreview, closePreview, edit, setStatus } = useQuestionList();
</script>
<template>
  <section>
    <header class="question-list-heading"><div><h1>我的题库</h1><p class="muted">整理自己创建的题目、参考答案与配图。</p></div><el-button type="primary" @click="edit()">新增题目</el-button></header>
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" class="question-alert" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="question-alert"><el-button link type="primary" @click="load">重试读取题库</el-button></el-alert>
    <el-card shadow="never">
      <form class="question-filters" @submit.prevent="search"><el-input v-model="form.keyword" aria-label="题库关键词" placeholder="关键词" :maxlength="100" clearable /><el-select v-model="form.questionType" aria-label="题型筛选" placeholder="全部题型" clearable><el-option v-for="(label, value) in questionLabels" :key="value" :value="value" :label="label" /></el-select><el-input v-model="form.subject" aria-label="学科筛选" placeholder="学科" clearable :maxlength="64" /><el-input v-model="form.knowledgeTag" aria-label="知识点筛选" placeholder="知识点" clearable :maxlength="50" /><el-select v-model="form.status" aria-label="题目状态筛选"><el-option value="active" label="可用题目" /><el-option value="archived" label="已归档" /><el-option value="all" label="全部状态" /></el-select><el-button native-type="submit" type="primary" :loading="loading">查询题目</el-button></form>
      <el-table v-if="!error" :data="data?.items ?? []" v-loading="loading" empty-text="没有符合条件的题目" row-key="id"><el-table-column label="题目" min-width="260"><template #default="{ row }"><div class="stem-preview">{{ row.stemPreview || '（图片题面，点击预览）' }}</div><div class="question-tags"><el-tag v-for="tag in row.knowledgeTags" :key="tag" type="info" size="small">{{ tag }}</el-tag></div></template></el-table-column><el-table-column prop="subject" label="学科" width="100" /><el-table-column label="题型" width="90"><template #default="{ row }">{{ questionLabels[row.questionType as keyof typeof questionLabels] }}</template></el-table-column><el-table-column prop="defaultScore" label="默认分值" width="100" /><el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '可用' : '已归档' }}</el-tag></template></el-table-column><el-table-column label="操作" width="210"><template #default="{ row }"><el-button link type="primary" @click="openPreview(row.id)">预览题目</el-button><el-button v-if="row.allowedActions.includes('edit')" link type="primary" @click="edit(row.id)">编辑题目</el-button><el-button v-if="row.allowedActions.includes('archive') || row.allowedActions.includes('restore')" link :disabled="saving" @click="setStatus(row)">{{ row.status === 'active' ? '归档题目' : '恢复题目' }}</el-button></template></el-table-column></el-table>
      <el-pagination v-if="!error && paginationTotal !== null" class="question-pagination" :current-page="filters.page" :page-size="filters.pageSize" :page-sizes="[...new Set([filters.pageSize, 20, 50, 100])].sort((a, b) => a - b)" :total="paginationTotal" :disabled="loading" layout="total, sizes, prev, pager, next" @current-change="(value: number) => page(value)" @size-change="(value: number) => page(1, value)" />
    </el-card>
    <el-drawer :model-value="typeof route.query.previewId === 'string'" title="题目预览" size="640px" @close="closePreview">
      <div v-loading="previewLoading"><el-alert v-if="previewError" :title="previewError" type="error" :closable="false"><el-button link type="primary" @click="loadPreview">重试读取详情</el-button></el-alert><template v-if="preview"><QuestionPreview :question="preview" show-reference /><div class="preview-actions"><el-button v-if="preview.allowedActions.includes('edit')" type="primary" @click="edit(preview.id)">编辑题目</el-button><el-button v-if="preview.allowedActions.includes('restore')" :loading="saving" @click="setStatus(preview)">恢复题目</el-button></div></template></div>
    </el-drawer>
  </section>
</template>
<style scoped>
.question-list-heading { display: flex; justify-content: space-between; gap: 24px; }
.question-filters { display: grid; grid-template-columns: 1.3fr 1fr 1fr 1fr 1fr auto; gap: 12px; margin-bottom: 24px; }
.question-alert { margin: 16px 0; }
.question-pagination { justify-content: flex-end; margin-top: 24px; }
.stem-preview { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.question-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.preview-actions { display: flex; gap: 12px; margin-top: 24px; }
</style>
