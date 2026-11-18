<script setup lang="ts">
import { useQuestionImport } from "./import-flow";
import { publicPath } from "../../app/public-path";
import { computed, shallowRef, watch } from "vue";
import { useRouter } from "vue-router";
import { useImportBooks } from "../question-imports/books-flow";
const router = useRouter();
const flow = useQuestionImport(async (id) => {
  const failure = await router.push(`/live/teacher/questions/imports/${id}`);
  if (failure) throw failure;
});
const { visible, state, bookId, matchingResult, rawFile, error, fieldErrors, navigationError, paused, submitting } = flow;
const books = useImportBooks();
const templateUrl = publicPath("templates/question-import-v3.zip");
const scopeLocked = computed(() => submitting.value || state.value === "unknown" || !!matchingResult.value || paused.value);
watch(visible, (open) => { if (open) void books.load(); });
watch(books.subject, () => { books.grade.value = undefined; if (!scopeLocked.value) bookId.value = ""; });
watch(books.grade, () => { if (!scopeLocked.value) bookId.value = ""; });
const fileInput = shallowRef<HTMLInputElement>();
let pickerScope: ReturnType<typeof flow.beginSelection> = null;
function chooseZip() {
  const scope = flow.beginSelection();
  if (!scope || !fileInput.value) return;
  pickerScope = scope;
  fileInput.value.value = "";
  fileInput.value.click();
}
function selectZip(event: Event) {
  const input = event.currentTarget as HTMLInputElement, file = input.files?.[0], scope = pickerScope;
  pickerScope = null;
  if (file) flow.select(file, scope);
  input.value = "";
}
defineExpose({ open: flow.open });
</script>
<template>
  <el-dialog v-model="visible" title="批量导入题目" width="760px" top="24px" class="question-import-dialog" :style="{ maxWidth: 'calc(100vw - 48px)', marginBottom: '24px' }" :close-on-click-modal="false" :close-on-press-escape="!submitting" :show-close="!submitting" :before-close="(done: () => void) => { if (!submitting) done(); }">
    <div class="question-import-content">
      <p class="import-help">上传版本3 ZIP，全部题目和图片校验通过后保存为草稿。每包1—100题，ZIP不超过50 MiB。<a :href="templateUrl" download>下载版本3导入包示例</a></p>
      <el-alert title="先选择目标册书。AI推荐该册已有知识点，教师逐题校对确认。也可以手工选择知识点。" type="info" :closable="false" />
      <div class="import-scope"><el-select v-model="books.subject.value" aria-label="导入学科" placeholder="选择学科" :disabled="scopeLocked" :loading="books.loading.value"><el-option v-for="subject in books.subjects.value" :key="subject" :value="subject" :label="subject" /></el-select><el-select v-model="books.grade.value" aria-label="导入年级" placeholder="选择年级" :disabled="scopeLocked || !books.subject.value"><el-option v-for="grade in books.grades.value" :key="grade" :value="grade" :label="`${grade}年级`" /></el-select><el-select v-model="bookId" aria-label="导入册书" placeholder="选择册书" :disabled="scopeLocked || books.grade.value === undefined"><el-option v-for="book in books.choices.value" :key="book.id" :value="book.id" :label="`${book.name} · ${book.publisher ?? ''} ${book.edition ?? ''}`" /></el-select></div>
      <el-alert v-if="books.error.value" :title="books.error.value" type="error" :closable="false"><el-button link @click="books.load">重读册书目录</el-button></el-alert>
      <p v-else-if="!books.loading.value && !books.books.value.length" class="import-help">暂无启用的册书，请先在知识点管理中维护目录。</p>
      <p class="import-help">刷新或退出本页后，请重新选择原ZIP和册书。原包重试会核对已有批次。</p>
      <el-alert v-if="paused" title="正在核验或无法确认登录状态，文件仍保留，暂不能操作。" type="warning" :closable="false" />
      <div v-if="!rawFile" data-testid="question-import-upload">
        <input ref="fileInput" type="file" accept=".zip" hidden @change="selectZip" @cancel="pickerScope = null" />
        <el-button :disabled="paused || submitting" @click="chooseZip">选择ZIP导入包</el-button>
      </div>
      <div v-if="rawFile" class="import-file"><strong>{{ rawFile.name }}</strong><span>{{ (rawFile.size / 1024 / 1024).toFixed(2) }} MiB</span><el-button v-if="!submitting && state !== 'unknown'" link :disabled="paused" @click="flow.reset">选择其他ZIP</el-button></div>
      <el-alert v-if="submitting" title="正在检查并导入，请等待服务器返回结果。" type="info" :closable="false" />
      <el-alert v-if="error" :title="error" :type="state === 'unknown' ? 'warning' : 'error'" :closable="false" />
      <el-table v-if="fieldErrors.length" :data="fieldErrors" size="small" max-height="240" aria-label="导入错误明细">
        <el-table-column prop="importKey" label="题目标识" width="150" /><el-table-column prop="field" label="位置" min-width="130" /><el-table-column prop="message" label="问题" min-width="230" />
      </el-table>
      <template v-if="matchingResult">
        <el-alert :title="matchingResult.replayed ? '已找到原导入批次。' : `已保存${matchingResult.createdQuestionCount}道题库草稿。`" type="success" :closable="false" />
        <el-alert v-if="navigationError" :title="navigationError" type="warning" :closable="false" />
        <router-link :to="`/live/teacher/questions/imports/${matchingResult.job.id}`">进入批次校对</router-link>
      </template>
    </div>
    <template #footer><el-button :disabled="submitting" @click="flow.close">关闭</el-button><el-button v-if="!matchingResult" type="primary" :disabled="!rawFile || paused || (state !== 'unknown' && !bookId)" :loading="submitting" @click="flow.submit">{{ state === 'unknown' ? '重试原导入包' : '确认导入' }}</el-button></template>
  </el-dialog>
</template>
<style scoped>
.question-import-content { display: grid; gap: 16px; min-width: 0; }
:global(.question-import-dialog .el-dialog__body) { max-height: calc(100vh - 200px); overflow-y: auto; }
.import-help { margin: 0; line-height: 1.8; color: var(--el-text-color-regular); }
.import-help a { color: var(--el-color-primary); }
.import-scope { display: grid; grid-template-columns: 1fr 1fr 2fr; gap: 12px; }
.import-file { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px; background: var(--el-fill-color-light); border-radius: 8px; }
.import-file strong { overflow-wrap: anywhere; }
.import-file span { color: var(--el-text-color-secondary); }
</style>
