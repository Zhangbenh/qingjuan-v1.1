<script setup lang="ts">
import KnowledgeTags from "../knowledge/KnowledgeTags.vue";
import KnowledgeSelector from "../knowledge/KnowledgeSelector.vue";
import { computed, ref } from "vue";
import { useRoute } from "vue-router";
import { useLiveSession } from "../session";
import { useQuestionList } from "./list-flow";
import { questionLabels } from "./types";
import QuestionPreview from "./QuestionPreview.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
import QuestionImportDialog from "./QuestionImportDialog.vue";
import QuestionBankBrowser from "./QuestionBankBrowser.vue";
const route = useRoute();
const session = useLiveSession();
const canEditBank = computed(() => session.user?.isAdmin === true);
// Existing links from other screens and saved filtered URLs still open their paginated results.
const filteredLink = computed(() => route.query.bank !== "browse" &&
  ["keyword", "questionType", "subject", "status", "knowledgeNodeIds", "knowledgeTag", "page", "pageSize"].some((key) => key in route.query));
const browser = ref<InstanceType<typeof QuestionBankBrowser>>();
const { filters, form, data, paginationTotal, preview, loading, previewLoading, saving, error, previewError, notice, load, loadPreview, search, page, openPreview, closePreview, edit, setStatus } = useQuestionList(() => filteredLink.value, async () => browser.value?.refresh());
const importer = ref<InstanceType<typeof QuestionImportDialog>>();
</script>
<template>
  <section class="question-list-page">
    <PageHeading class="question-list-heading" title="题库" description="全校教师可以查看并选用题目。只有管理员可以新建、导入、修改和归档。"><template v-if="canEditBank" #actions><router-link to="/live/teacher/questions/imports"><el-button>导入校对</el-button></router-link><el-button @click="importer?.open()">批量导入</el-button><el-button type="primary" @click="edit()">新增题目</el-button></template></PageHeading>
    <QuestionImportDialog ref="importer" />
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" class="question-alert" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="question-alert"><el-button v-if="filteredLink" link type="primary" @click="load">重试读取题库</el-button></el-alert>
    <QuestionBankBrowser v-if="!filteredLink" ref="browser" :saving="saving" @preview="openPreview" @edit="edit" @status="setStatus" />
    <el-card v-else shadow="never">
      <router-link class="browse-link" to="/live/teacher/questions">按教材浏览</router-link>
      <form class="question-filters" @submit.prevent="search"><el-input v-model="form.keyword" aria-label="题库关键词" placeholder="关键词" :maxlength="100" clearable /><el-select v-model="form.questionType" aria-label="题型筛选" placeholder="全部题型" clearable><el-option v-for="(label, value) in questionLabels" :key="value" :value="value" :label="label" /></el-select><SubjectSelect v-model="form.subject" mode="filter" aria-label="学科筛选" /><KnowledgeSelector v-model="form.knowledgeNodeIds" :subject="form.subject" filter-mode label="知识点筛选" /><el-select v-model="form.knowledgeMatch" aria-label="知识点匹配方式"><el-option value="any" label="匹配任一项" /><el-option value="all" label="匹配全部项" /></el-select><el-select v-model="form.status" aria-label="题目状态筛选"><el-option value="active" label="可用题目" /><el-option v-if="canEditBank" value="draft" label="待校对草稿" /><el-option value="archived" label="已归档" /><el-option value="all" label="全部状态" /></el-select><el-button native-type="submit" type="primary" :loading="loading">查询题目</el-button></form>
      <el-table v-if="!error" :data="data?.items ?? []" v-loading="loading" empty-text="没有符合条件的题目" row-key="id"><el-table-column label="题目" min-width="260"><template #default="{ row }"><div class="stem-preview">{{ row.stemPreview || '（图片题面，点击预览）' }}</div><KnowledgeTags :groups="row.knowledgeGroups" :tags="row.knowledgeTags" /></template></el-table-column><el-table-column prop="subject" label="学科" width="100" /><el-table-column label="题型" width="90"><template #default="{ row }">{{ row.questionType ? questionLabels[row.questionType as keyof typeof questionLabels] : '待确定' }}</template></el-table-column><el-table-column label="默认分值" width="100" class-name="qj-col-extra" label-class-name="qj-col-extra"><template #default="{ row }">{{ row.defaultScore === null ? '待填写' : row.defaultScore }}</template></el-table-column><el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : row.status === 'draft' ? 'warning' : 'info'">{{ row.status === 'active' ? '可用' : row.status === 'draft' ? '草稿' : '已归档' }}</el-tag></template></el-table-column><el-table-column label="操作" width="210"><template #default="{ row }"><el-button link type="primary" @click="openPreview(row.id)">预览题目</el-button><el-button v-if="row.allowedActions.includes('edit')" link type="primary" @click="edit(row.id)">编辑题目</el-button><el-button v-if="row.allowedActions.includes('archive') || row.allowedActions.includes('restore')" link :disabled="saving" @click="setStatus(row)">{{ row.status === 'active' ? '归档题目' : '恢复题目' }}</el-button></template></el-table-column></el-table>
      <el-pagination v-if="!error && paginationTotal !== null" class="question-pagination" :current-page="filters.page" :page-size="filters.pageSize" :page-sizes="[...new Set([filters.pageSize, 20, 50, 100])].sort((a, b) => a - b)" :total="paginationTotal" :disabled="loading" layout="total, sizes, prev, pager, next" @current-change="(value: number) => page(value)" @size-change="(value: number) => page(1, value)" />
    </el-card>
    <el-drawer :model-value="typeof route.query.previewId === 'string'" title="题目预览" size="640px" @close="closePreview">
      <div v-loading="previewLoading"><el-alert v-if="previewError" :title="previewError" type="error" :closable="false"><el-button link type="primary" @click="loadPreview">重试读取详情</el-button></el-alert><template v-if="preview"><QuestionPreview :question="preview" show-reference show-empty-explanation /><div class="preview-actions"><el-button v-if="preview.allowedActions.includes('edit')" type="primary" @click="edit(preview.id)">编辑题目</el-button><el-button v-if="preview.allowedActions.includes('restore')" :loading="saving" @click="setStatus(preview)">恢复题目</el-button></div></template></div>
    </el-drawer>
  </section>
</template>
<style scoped>
.question-list-page { min-width: 0; }
.question-list-heading { flex-wrap: wrap; }
.question-list-heading :deep(.heading-actions) { padding-top: 4px; }
.browse-link { display: inline-block; margin-bottom: 12px; color: #0f766e; }
.question-filters { display: grid; grid-template-columns: minmax(0, 1.3fr) repeat(5, minmax(0, 1fr)) auto; gap: 12px; margin-bottom: 24px; }
.question-filters > * { min-width: 0; }
.question-alert { margin: 16px 0; }
.question-pagination { justify-content: flex-end; margin-top: 24px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
.stem-preview { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.question-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.preview-actions { display: flex; gap: 12px; margin-top: 24px; }
@media (max-width: 1440px) {
  .question-filters { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .question-filters > .el-button { justify-self: start; margin-left: 0; }
}
</style>
