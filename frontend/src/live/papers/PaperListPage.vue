<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { withReturnTo } from "../navigation/return-to";
import { useLiveSession } from "../session";
import { usePaperList } from "./list-flow";
import { paperStatusLabels } from "./types";
import PaperPreview from "./PaperPreview.vue";
import PaperInfoDialog from "./PaperInfoDialog.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
const router = useRouter();
const session = useLiveSession();
const { route, filters, form, data, preview, previewDraft, taughtGrades, loading, previewLoading, error, previewError, load, loadPreview, search, page, openPreview, closePreview, edit, createOpen, createBusy, createError, openCreate, startNewPaper } = usePaperList();
const createInitial = computed(() => taughtGrades.value.length === 1 ? { title: "", subject: "", description: "", gradeLevel: taughtGrades.value[0] } : undefined);
</script>
<template>
  <section class="paper-list-page">
    <PageHeading class="paper-list-heading" title="我的试卷" description="从题库选题，在本卷独立调整内容与分值。"><template #actions><el-button type="primary" @click="openCreate">新建试卷</el-button></template></PageHeading>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="paper-alert"><el-button link type="primary" @click="load">重试读取试卷列表</el-button></el-alert>
    <el-card shadow="never">
      <form class="paper-filters" @submit.prevent="search"><el-input v-model="form.keyword" aria-label="试卷关键词" placeholder="试卷名称关键词" :maxlength="100" clearable /><SubjectSelect v-model="form.subject" mode="filter" aria-label="试卷学科筛选" /><el-select v-model="form.gradeChoice" aria-label="试卷年级筛选" placeholder="全部年级" clearable><el-option v-if="taughtGrades.length" value="teaching" label="任教年级" /><el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" /></el-select><el-select v-model="form.status" aria-label="试卷状态筛选"><el-option value="all" label="全部状态" /><el-option v-for="(label, value) in paperStatusLabels" :key="value" :value="value" :label="label" /></el-select><el-select v-if="session.user?.isAdmin" v-model="form.owner" aria-label="试卷归属"><el-option value="all" label="全部试卷" /><el-option value="mine" label="只看我的" /></el-select><el-button native-type="submit" type="primary" :loading="loading">查询试卷</el-button></form>
      <el-table v-if="!error" :data="data?.items ?? []" v-loading="loading" empty-text="没有符合条件的试卷" row-key="id"><el-table-column prop="title" label="试卷名称" min-width="240" /><el-table-column prop="subject" label="学科" width="100" /><el-table-column label="年级" width="90"><template #default="{ row }">{{ row.gradeLevel ? `${row.gradeLevel}年级` : "—" }}</template></el-table-column><el-table-column prop="questionCount" label="题量" width="80" /><el-table-column prop="fullScore" label="满分" width="110" class-name="qj-col-extra" label-class-name="qj-col-extra" /><el-table-column label="状态" width="110"><template #default="{ row }"><el-tag :type="row.status === 'draft' ? 'success' : 'info'">{{ paperStatusLabels[row.status as keyof typeof paperStatusLabels] }}</el-tag></template></el-table-column><el-table-column label="操作" width="310"><template #default="{ row }"><el-button link type="primary" @click="openPreview(row.id)">预览试卷</el-button><el-button link type="primary" @click="edit(row.id)">{{ row.readOnly ? '只读查看' : row.allowedActions.includes('edit') ? '编排试卷' : '查看与复制' }}</el-button><router-link v-if="!row.readOnly && row.status !== 'archived' && row.questionCount > 0" :to="withReturnTo({ path: '/live/teacher/tasks/new', query: { paperId: row.id } }, route)"><el-button link type="primary">发布任务</el-button></router-link></template></el-table-column></el-table>
      <el-pagination v-if="!error" class="paper-pagination" :current-page="filters.page" :page-size="filters.pageSize" :page-sizes="[...new Set([filters.pageSize, 20, 50, 100])].sort((a, b) => a - b)" :total="data?.total ?? 0" layout="total, sizes, prev, pager, next" @current-change="(value: number) => page(value)" @size-change="(value: number) => page(1, value)" />
    </el-card>
    <PaperInfoDialog v-model="createOpen" mode="create" :initial="createInitial" :busy="createBusy" :error="createError" @apply="startNewPaper" />
    <el-drawer :model-value="typeof route.query.previewId === 'string'" title="整卷预览" size="760px" @close="closePreview"><div v-loading="previewLoading"><el-alert v-if="previewError" :title="previewError" type="error" :closable="false"><el-button link type="primary" @click="loadPreview">重试读取试卷</el-button></el-alert><PaperPreview v-if="previewDraft" :draft="previewDraft" :page="Number(route.query.previewPage) || 1" @page="(page) => router.replace({ query: { ...route.query, previewPage: String(page) } })" /><el-button v-if="preview" class="paper-alert" type="primary" @click="edit(preview.id)">进入试卷</el-button></div></el-drawer>
  </section>
</template>
<style scoped>
.paper-list-page { min-width: 0; }
.paper-list-heading { flex-wrap: wrap; }
.paper-list-heading :deep(.heading-actions) { padding-top: 4px; }
.paper-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 24px; }
.paper-filters > * { min-width: 0; flex: 1 1 140px; }
.paper-filters > .el-input { flex: 1.6 1 200px; }
.paper-filters > .el-button { flex: 0 0 auto; width: auto; }
@media (max-width: 720px) {
  .paper-filters > * { flex: 1 1 100%; }
  .paper-filters > .el-button { width: 100%; }
}
.paper-alert { margin: 16px 0; }
.paper-pagination { justify-content: flex-end; margin-top: 24px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
</style>
