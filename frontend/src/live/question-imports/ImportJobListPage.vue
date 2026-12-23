<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute } from "vue-router";
import PageHeading from "../../shared/components/PageHeading.vue";
import { withReturnTo } from "../navigation/return-to";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import { useImportJobList } from "./flow";
import { useImportBooks } from "./books-flow";
import { importJobLabels, importJobStatusLabel, importJobWaitingForProvider, importMatchingPaused } from "./types";
const { filters, data, loading, error, paused, load, search } = useImportJobList();
const route = useRoute();
function jobLink(jobId: string, reviewView?: string) {
  return withReturnTo({ path: `/live/teacher/questions/imports/${jobId}`, query: reviewView ? { reviewView } : {} }, route);
}
const books = useImportBooks(), bookId = ref(""), status = ref("");
watch(filters, (value) => { bookId.value = value.bookId ?? ""; status.value = value.status ?? ""; }, { immediate: true });
void books.load();
</script>
<template>
  <section class="import-jobs-page"><TeacherBackLink to="/live/teacher/questions">← 题库</TeacherBackLink>
    <PageHeading title="导入与知识点匹配" description="已确认结果会保留。点击继续校对，从尚未确认的题目开始。"><template #actions><router-link to="/live/teacher/questions"><el-button type="primary">回题库上传ZIP</el-button></router-link></template></PageHeading>
    <el-alert v-if="error" :title="error" type="error" :closable="false"><el-button link @click="load">重试读取</el-button></el-alert>
    <el-card shadow="never"><form class="import-job-filters" @submit.prevent="search(bookId, status)"><el-select v-model="bookId" clearable placeholder="全部册书" aria-label="导入批次册书" :disabled="paused"><el-option v-for="book in books.books.value" :key="book.id" :value="book.id" :label="`${book.subject} · ${book.gradeLevel}年级 · ${book.name}`" /></el-select><el-select v-model="status" clearable placeholder="全部状态" aria-label="导入批次状态" :disabled="paused"><el-option v-for="(label, value) in importJobLabels" :key="value" :value="value" :label="label" /></el-select><el-button native-type="submit" type="primary" :loading="loading" :disabled="paused">查询批次</el-button></form>
      <el-table :data="data?.items ?? []" v-loading="loading" empty-text="暂无AI匹配导入批次"><el-table-column label="册书" min-width="210"><template #default="{row}">{{ row.book.subject }} · {{ row.book.gradeLevel }}年级 · {{ row.book.name }}</template></el-table-column>
        <el-table-column label="匹配状态" width="140">
          <template #default="{ row }">
            <el-tag :type="importJobWaitingForProvider(row) || importMatchingPaused(row.status, row.matchingAvailable) ? 'warning' : undefined">{{ importJobStatusLabel(row) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="questionCount" label="总题量" width="90" /><el-table-column prop="draftCount" label="待校对" width="85" /><el-table-column prop="activeCount" label="已确认" width="90" /><el-table-column label="创建时间" min-width="170"><template #default="{row}">{{ new Date(row.createdAt).toLocaleString('zh-CN') }}</template></el-table-column><el-table-column label="操作" width="180"><template #default="{row}"><div class="import-job-actions"><router-link v-if="row.draftCount > 0" :to="jobLink(row.id, 'draft')" class="continue-review">继续校对</router-link><router-link :to="jobLink(row.id)">{{ row.draftCount > 0 ? '查看全部' : '查看校对' }}</router-link></div></template></el-table-column>
      </el-table>
      <el-pagination v-if="data" class="import-job-pagination" :current-page="filters.page" :page-size="filters.pageSize" :total="data.total" :disabled="loading || paused" layout="total, prev, pager, next" @current-change="(p: number) => search(bookId, status, p)" />
    </el-card>
  </section>
</template>
<style scoped>
.import-jobs-page { min-width: 0; display: grid; gap: 20px; }a { color: #0f766e; }.import-job-filters { display: grid; grid-template-columns: minmax(260px, 2fr) minmax(180px, 1fr) auto; gap: 12px; margin-bottom: 24px; }.import-job-pagination { justify-content: flex-end; margin-top: 24px; }.import-job-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }.continue-review { font-weight: 600; }
</style>
