<script setup lang="ts">
import PageHeading from "../../shared/components/PageHeading.vue";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import { useRecognitionWorkspace } from "./flow";
import { recognitionLabels } from "./types";
const flow = useRecognitionWorkspace();
const { data, books, files, bookId, selectedBook, loading, submitting, validating, error, selectionError, notice, pendingId, paused, selectionBlocked, service, pageNumber } = flow;
async function select(event: Event) {
  const input = event.target as HTMLInputElement, selected = Array.from(input.files ?? []);
  const accepted = await flow.select(selected);
  if (!accepted && selected.length === input.files?.length && selected.every((file, index) => file === input.files?.[index])) input.value = "";
}
</script>
<template><section class="recognition-page"><TeacherBackLink to="/live/teacher/questions?status=draft">← 题库草稿</TeacherBackLink><PageHeading title="图片识题" description="一图一题 · 批量识别后直接保存为题库草稿"><template #actions><el-button :loading="loading" @click="flow.load">刷新任务</el-button></template></PageHeading>
  <el-alert v-if="selectionError" :title="selectionError" type="error" :closable="false" /><el-alert v-if="error" :title="error" type="error" :closable="false" /><el-alert v-if="notice" :title="notice" type="info" :closable="false" />
  <el-alert v-if="service && !service.configured" title="图片识题服务待配置：需在本机后端配置百炼北京地域密钥。现有题库、草稿编辑和ZIP导入可继续使用。" type="warning" :closable="false" />
  <el-card shadow="never"><h2>创建识别任务</h2><p class="muted">请选择清晰的印刷单题图片，每次1—10张，每张不超过10 MiB，总计不超过50 MiB。支持静态PNG、JPEG、WebP，最多2500万像素。题图将发送至已配置的百炼视觉服务。</p>
    <el-form label-position="top" @submit.prevent="flow.create"><el-form-item label="学科与册书"><el-select v-model="bookId" aria-label="识题册书" placeholder="选择当前教材册书" :disabled="submitting || paused"><el-option v-for="book in books" :key="book.id" :value="book.id" :label="`${book.subject} · ${book.name} · ${book.publisher} · ${book.edition}`" /></el-select></el-form-item><p v-if="selectedBook" class="muted">学科：{{ selectedBook.subject }}。知识点建议仅从本册现有具体点中选择。</p><el-form-item label="题目图片"><input type="file" accept="image/png,image/jpeg,image/webp" multiple aria-label="选择识题图片" :disabled="submitting || selectionBlocked || validating" @change="select" /></el-form-item><ul v-if="files.length" class="file-list"><li v-for="(file, i) in files" :key="i">{{ file.name }} · {{ (file.size / 1024 / 1024).toFixed(2) }} MiB</li></ul>
      <div class="actions"><el-button native-type="submit" type="primary" :loading="submitting || validating" :disabled="paused || !files.length || !selectedBook || !service?.configured">{{ pendingId ? '按原请求编号重试' : '开始识别并生成草稿' }}</el-button><el-button v-if="pendingId" :disabled="submitting || paused" @click="flow.checkPending">核对上次创建请求</el-button></div></el-form>
    <p class="muted">识别结果不会直接成为可用题目。原资料答案与AI推断会标明，教师校对后才能用于组卷。</p>
  </el-card>
  <el-card shadow="never"><h2>我的识别任务</h2><el-table :data="data?.items ?? []" v-loading="loading" empty-text="暂无识别任务" row-key="id"><el-table-column prop="subject" label="学科" width="90" /><el-table-column label="状态" width="130"><template #default="{ row }"><el-tag :type="row.status === 'completed' ? 'success' : row.status.includes('failed') ? 'warning' : 'info'">{{ recognitionLabels[row.status as keyof typeof recognitionLabels] }}</el-tag></template></el-table-column><el-table-column prop="totalImages" label="题图" width="70" /><el-table-column prop="succeededImages" label="已识别" width="80" /><el-table-column prop="failedImages" label="失败" width="70" /><el-table-column prop="draftCount" label="当前草稿" width="100" /><el-table-column prop="activeCount" label="已确认" width="80" /><el-table-column label="操作" min-width="110"><template #default="{ row }"><router-link :to="`/live/teacher/questions/recognitions/${row.id}`">查看任务与题目</router-link></template></el-table-column></el-table><el-pagination v-if="data" :current-page="pageNumber" :page-size="20" :total="data.total" :disabled="loading" layout="total, prev, pager, next" @current-change="flow.page" /></el-card>
</section></template>
<style scoped>.recognition-page { display: grid; gap: 20px; min-width: 0; }a { color: #0f766e; }.el-select { width: min(100%,680px); }.muted { line-height: 1.8; }.actions { display: flex; gap: 10px; flex-wrap: wrap; }.file-list { padding-left: 20px; line-height: 1.9; overflow-wrap: anywhere; }.el-pagination { justify-content: flex-end; margin-top: 16px; }</style>
