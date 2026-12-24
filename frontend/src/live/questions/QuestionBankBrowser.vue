<script setup lang="ts">
import { computed } from "vue";
import { ArrowRight, Search } from "@element-plus/icons-vue";
import { useLiveSession } from "../session";
import { useQuestionBankBrowser } from "./bank-browser-flow";
import { questionLabels, type QuestionSummary } from "./types";
import QuestionBankRow from "./QuestionBankRow.vue";

const props = defineProps<{ saving: boolean; paperSubject?: string; paperGrade?: number | null; exceptPaperId?: string; paperQuestionNumbers?: ReadonlyMap<string, readonly number[]> }>();
const session = useLiveSession();
defineSlots<{
  selection?(props: { row: QuestionSummary }): unknown;
  actions?(props: { row: QuestionSummary }): unknown;
  "directory-divider"?(): unknown;
}>();
const directoryCollapsed = defineModel<boolean>("directoryCollapsed", { default: false });
const emit = defineEmits<{ preview: [id: string]; edit: [id: string]; status: [row: QuestionSummary] }>();
const {
  scrollPane, books, book, directoryRows, sections, populated, expanded, position, lessons,
  catalogLoading, catalogError, gradeEmptyText, loadCatalog, loadLesson, onScroll, beginManualScroll, onScrollKey, toggle, selectNode, pathName,
  type, status, keyword, scope, searchRequest, results, resultPage, searchLoading, searchError, submit, loadResults,
  clearSearch, questionPaths, openResult, refresh, hideRecentlyUsed,
} = useQuestionBankBrowser(props.paperSubject, { gradeLevel: () => props.paperGrade, exceptPaperId: () => props.exceptPaperId ?? "" });
defineExpose({ refresh });
const headingTags = { book: "h2", unit: "h3", lesson: "h4", point: "h5" };
const searchPlaceholder = computed(() => ({ book: "搜索本册题目", directory: "搜索当前目录题目", all: props.paperSubject ? (props.paperGrade ? "搜索本年级题库" : "搜索本学科题库") : "搜索全部题库" })[scope.value]);
</script>

<template>
  <div class="bank-layout" :class="{ selecting: !!paperSubject, 'directory-collapsed': directoryCollapsed }">
    <aside v-show="!directoryCollapsed" :id="paperSubject ? 'paper-knowledge-directory' : undefined" class="directory">
      <div class="directory-heading">
        <h2>知识目录</h2>
        <el-button v-if="paperSubject" link type="primary" aria-label="收起知识目录" @click="directoryCollapsed = true">收起</el-button>
      </div>
      <nav aria-label="知识目录">
        <p v-if="catalogLoading" class="bank-empty" role="status">正在读取目录…</p>
        <p v-else-if="gradeEmptyText" class="bank-empty">{{ gradeEmptyText }}</p>
        <p v-else-if="!books.length && !catalogError" class="bank-empty">暂无教材目录</p>
        <div v-for="{ node, depth, hasChildren } in directoryRows" :key="node.id" class="directory-row" :style="{ '--depth': depth }">
          <button v-if="hasChildren" type="button" class="directory-toggle" :aria-label="(expanded.has(node.id) ? '收起 ' : '展开 ') + node.name" :aria-expanded="expanded.has(node.id)" @click="toggle(node.id)">
            <el-icon :class="{ expanded: expanded.has(node.id) }"><ArrowRight /></el-icon>
          </button>
          <span v-else class="directory-spacer" />
          <button class="directory-label" :class="{ 'book-label': node.nodeType === 'book' }" type="button"
            :aria-current="position?.nodeId === node.id ? 'location' : undefined" :title="pathName(node)" @click="selectNode(node.id)">
            {{ node.name }}
            <small v-if="node.nodeType === 'book'">{{ [node.subject, node.publisher, node.edition].filter(Boolean).join(' · ') }}</small>
          </button>
        </div>
      </nav>
    </aside>
    <slot v-if="paperSubject && !directoryCollapsed" name="directory-divider" />

    <div class="bank-content">
      <div v-if="paperSubject" class="directory-heading"><h2>题库选题</h2></div>
      <form class="bank-search" @submit.prevent="submit">
        <el-button v-if="directoryCollapsed" native-type="button" aria-label="展开知识目录" @click="directoryCollapsed = false">目录</el-button>
        <el-input v-model="keyword" :prefix-icon="Search" aria-label="题库关键词" :placeholder="searchPlaceholder" :maxlength="100" clearable @clear="searchRequest && clearSearch()" />
        <select v-model="scope" aria-label="搜索范围">
          <option value="book" :disabled="!book">本册</option>
          <option value="directory" :disabled="!position">当前目录</option>
          <option value="all">{{ paperSubject ? (paperGrade ? '本年级题库' : '本学科题库') : '全部题库' }}</option>
        </select>
        <select v-model="type" aria-label="题型筛选"><option value="">全部题型</option><option v-for="(label, value) in questionLabels" :key="value" :value="value">{{ label }}</option></select>
        <select v-if="!paperSubject" v-model="status" aria-label="题目状态筛选"><option value="all">全部状态</option><option value="active">可用题目</option><option v-if="session.user?.isAdmin === true" value="draft">待校对草稿</option><option value="archived">已归档</option></select>
        <el-button native-type="submit" type="primary" :loading="searchLoading" :disabled="!book && scope !== 'all'">查询题目</el-button>
        <el-checkbox v-if="paperSubject" v-model="hideRecentlyUsed" aria-label="隐藏最近用过的题目">隐藏最近用过</el-checkbox>
      </form>

      <el-alert v-if="catalogError" class="bank-alert" :title="catalogError" type="error" :closable="false">
        <el-button link type="primary" @click="loadCatalog">重试读取目录</el-button>
      </el-alert>

      <div v-show="!searchRequest" ref="scrollPane" data-testid="question-bank-scroll" class="bank-scroll" tabindex="0" aria-label="教材题目"
        @scroll.passive="onScroll" @wheel.passive="beginManualScroll" @touchmove.passive="beginManualScroll"
        @pointerdown.self="beginManualScroll" @keydown.self="onScrollKey">
        <template v-if="book">
          <section v-for="{ node, lessonId } in sections" :id="`knowledge-${node.id}`" :key="node.id"
            :data-section-id="node.id" :data-lesson-id="lessonId" class="book-section" :class="node.nodeType">
            <component :is="headingTags[node.nodeType]" class="section-heading">{{ node.name }}</component>
            <p v-if="node.nodeType === 'book' && !populated.has(node.id)" class="bank-empty">这本教材暂无已归类的题目。</p>
            <template v-if="node.nodeType === 'point' && lessonId">
              <QuestionBankRow v-for="row in lessons.get(lessonId)?.rows.get(node.id)" :key="row.id" :row="row" :saving="saving"
                :paper-numbers="paperQuestionNumbers?.get(row.id)"
                @preview="emit('preview', $event)" @edit="emit('edit', $event)" @status="emit('status', $event)">
                <template v-if="$slots.selection" #selection><slot name="selection" :row="row" /></template>
                <template v-if="$slots.actions" #actions><slot name="actions" :row="row" /></template>
              </QuestionBankRow>
              <div v-if="populated.has(node.id) && lessons.get(lessonId)?.error" class="lesson-error" role="alert">
                {{ lessons.get(lessonId)?.error }}
                <el-button link type="primary" @click="loadLesson(lessonId, true)">重试读取本课题目</el-button>
              </div>
              <p v-else-if="!populated.has(node.id) || (lessons.has(lessonId) && !lessons.get(lessonId)?.rows.has(node.id))" class="bank-empty">暂无符合条件的题目</p>
              <p v-else-if="!lessons.has(lessonId)" class="bank-empty">正在读取题目…</p>
            </template>
          </section>
        </template>
        <div v-else-if="!catalogLoading && !catalogError" class="bank-welcome">
          <h2>{{ gradeEmptyText || '暂无按教材归类的题目' }}</h2>
          <p v-if="!paperSubject">为题目关联知识点后，它就会出现在对应教材里。</p>
          <el-button v-if="!gradeEmptyText" @click="scope = 'all'; submit()">{{ paperSubject ? (paperGrade ? '查看本年级可用题' : '查看本学科可用题') : '查找全部题目' }}</el-button>
        </div>
      </div>

      <section v-if="searchRequest" data-testid="question-bank-results" class="bank-results" aria-label="搜索结果" :aria-busy="searchLoading" v-loading="searchLoading">
        <div class="result-heading">
          <h2>搜索结果 <small v-if="results">{{ results.total }} 道题</small></h2>
          <el-button link type="primary" @click="clearSearch">清除搜索</el-button>
        </div>
        <el-alert v-if="searchError" :title="searchError" type="error" :closable="false">
          <el-button link type="primary" @click="loadResults(resultPage)">重试搜索</el-button>
        </el-alert>
        <template v-else-if="results">
          <QuestionBankRow v-for="row in results.items" :key="row.id" :row="row" :saving="saving"
            :paper-numbers="paperQuestionNumbers?.get(row.id)"
            @preview="emit('preview', $event)" @edit="emit('edit', $event)" @status="emit('status', $event)">
            <template v-if="$slots.selection" #selection><slot name="selection" :row="row" /></template>
            <template v-if="$slots.actions" #actions><slot name="actions" :row="row" /></template>
            <template #paths>
              <div class="result-paths">
                <button v-for="path in questionPaths(row)" :key="path.id" type="button" class="result-path" @click="openResult(path.bookId, path.id, row.id)">{{ path.label }}</button>
                <span v-if="!questionPaths(row).length">未归类</span>
              </div>
            </template>
          </QuestionBankRow>
          <p v-if="!results.total" class="bank-empty">没有符合条件的题目</p>
          <el-pagination v-if="results.total > results.pageSize" :current-page="results.page" :page-size="results.pageSize" :total="results.total"
            :disabled="searchLoading" layout="prev, pager, next" class="result-pagination" @current-change="loadResults" />
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.bank-layout { --pane-height: max(470px, calc(100dvh - 268px)); display: grid; grid-template-columns: minmax(210px, 250px) minmax(0, 1fr); gap: 16px; min-width: 0; }
.bank-layout.selecting { --pane-height: 100%; flex: 1; min-height: 0; grid-template-columns: var(--directory-width, clamp(122px, 10vw, 144px)) var(--directory-gutter, 10px) minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); gap: 0; }
.selecting .bank-content { grid-column: 3; }
.directory, .bank-content { background: #fff; border: 1px solid #dfe7ea; border-radius: 8px; height: var(--pane-height); display: flex; flex-direction: column; min-width: 0; overflow: hidden; }
.selecting .directory, .selecting .bank-content { min-height: 0; }
.directory-heading { display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 16px; border-bottom: 1px solid #e9eeef; }
.selecting .directory-heading { padding: 12px; }
.directory-heading h2 { margin: 0; font-size: 15px; color: #273d45; }
.directory nav { padding: 8px 7px; overflow: auto; }
.directory-row { display: flex; align-items: flex-start; gap: 2px; margin: 1px 0; padding-left: calc(var(--depth) * 11px); }
.directory-toggle, .directory-label, .result-path { background: transparent; border: 0; color: inherit; font: inherit; cursor: pointer; }
.directory-toggle, .directory-spacer { width: 24px; height: 30px; flex: 0 0 24px; }
.directory-toggle .el-icon { transition: transform .15s; }
.directory-toggle .expanded { transform: rotate(90deg); }
.directory-label { flex: 1; min-width: 0; text-align: left; padding: 6px 7px; line-height: 1.45; border-radius: 5px; color: #334c57; overflow-wrap: anywhere; }
.directory-label small { display: block; color: #536b70; font-size: 11px; font-weight: normal; }
.selecting .directory nav { padding-inline: 4px; }
.selecting .directory-row { padding-left: calc(var(--depth) * 5px); }
.selecting .directory-toggle, .selecting .directory-spacer { width: 16px; height: 26px; flex-basis: 16px; }
.selecting .directory-label { padding: 4px 3px; font-size: 13px; }
.directory-label.book-label { font-weight: 650; }
.directory-label:hover, .directory-toggle:hover { background: #f0f6f6; }
.directory-label[aria-current] { background: #e5f4f0; color: #075d53; font-weight: 650; }
.bank-search { display: flex; flex-wrap: wrap; gap: 8px; border-bottom: 1px solid #e9eeef; padding: 12px 15px; }
.bank-search .el-input { flex: 1 1 180px; min-width: 130px; }
.selecting .bank-search { padding: 8px; gap: 6px; }
.selecting .bank-search .el-input { flex-basis: 110px; min-width: 110px; }
.bank-search select { min-height: 32px; padding: 0 7px; border: 1px solid #d6e0e3; border-radius: 4px; background: #fff; color: #334c57; font: inherit; }
.bank-scroll, .bank-results { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; scrollbar-gutter: stable; background: #f5f8f8; }
.bank-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.book-section { padding: 0 18px; }
.book-section:last-child { min-height: max(120px, calc(var(--pane-height) - 67px)); }
.section-heading { color: #213b45; margin: 0; line-height: 1.45; overflow-wrap: anywhere; }
.book-section.book { padding-top: 16px; }
.book > .section-heading { padding: 17px 18px; border-radius: 7px; background: #173f43; color: #fff; font-size: 26px; font-weight: 750; }
.book-section.unit { padding-top: 22px; }
.unit > .section-heading { border-left: 4px solid #0f766e; padding: 8px 13px; background: #e4f2ee; color: #174940; font-size: 21px; font-weight: 700; }
.book-section.lesson { padding-top: 14px; }
.lesson > .section-heading { border-bottom: 2px solid #d7e7e5; padding: 3px 0 7px; font-size: 17px; font-weight: 700; }
.book-section.point { padding-top: 8px; }
.point > .section-heading { padding: 6px 10px; border-radius: 4px; background: #f0f4f5; color: #3a555d; font-size: 14px; font-weight: 650; }
.bank-empty { padding: 10px 14px; margin: 0; color: #536b70; }
.bank-welcome { padding: 25px; }
.bank-welcome h2, .result-heading h2 { margin: 0; font-size: 16px; }
.bank-welcome p { color: #536b70; }
.bank-alert { flex: 0 0 auto; }
.lesson-error { padding: 8px 10px; color: #9b392f; }
.result-heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 16px; border-bottom: 1px solid #e9eeef; background: #fff; }
.result-heading small { font-weight: normal; color: #536b70; margin-left: 6px; }
.bank-results > :deep(.bank-row) { margin-inline: 16px; }
.result-paths { flex-basis: 100%; display: grid; justify-items: start; gap: 4px; }
.result-path { padding: 0; text-align: left; color: #0b6a5e; text-decoration: underline; text-underline-offset: 2px; }
.result-pagination { justify-content: flex-end; padding: 10px 16px; }
.selecting .book-section { padding-inline: 8px; }
.selecting .bank-results > :deep(.bank-row) { margin-inline: 8px; }
.selecting :deep(.bank-row) { padding: 10px; }
@media (max-width: 1060px) { .bank-layout { grid-template-columns: minmax(170px, 205px) minmax(0, 1fr); gap: 10px; } }
@media (max-width: 720px) { .bank-layout { grid-template-columns: minmax(0, 1fr); } .directory { height: min(240px, 33dvh); } }
@media (max-width: 720px) {
  .bank-layout.selecting { grid-template-columns: minmax(0, 1fr); grid-template-rows: min(19dvh, 136px) minmax(0, 1fr); row-gap: 10px; }
  .selecting .directory { height: 100%; }
  .selecting .bank-content { grid-column: 1; }
  .bank-layout.selecting > :slotted(.directory-divider) { display: none; }
}
.bank-layout.selecting.directory-collapsed { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); }
.selecting.directory-collapsed .bank-content { grid-column: 1; }
</style>
