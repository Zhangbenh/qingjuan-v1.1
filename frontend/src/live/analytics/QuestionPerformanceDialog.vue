<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, useId, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";
import AnswerDisplay from "../grading/AnswerDisplay.vue";
import { liveErrorMessage, StaleSessionError } from "../http";
import { validId } from "../papers/model";
import BlocksView from "../questions/BlocksView.vue";
import { questionLabels, type QuestionContent } from "../questions/types";
import { useLiveSession } from "../session";
import { timeToken } from "../tasks/model";
import type { TaskDetail } from "../tasks/types";
import { useAnalyticsApi } from "./api";
import { invalidAnalysis } from "./model";
import StudentNameLink from "./StudentNameLink.vue";
import type { QuestionAnalysis, QuestionRespondentFilters, QuestionRespondentSelection, QuestionRespondentsPage } from "./types";

const open = defineModel<boolean>({ required: true });
const props = defineProps<{
  task?: TaskDetail;
  classId?: string;
  question?: QuestionAnalysis;
  content?: QuestionContent;
  submitted: number;
  loading: boolean;
  error: string;
  hasPrevious: boolean;
  hasNext: boolean;
  gradingTarget?: RouteLocationRaw;
}>();
const emit = defineEmits<{ step: [direction: -1 | 1]; retry: [] }>();
const session = useLiveSession();
const api = useAnalyticsApi();
const questionScroll = ref<HTMLElement>();
const distributionControls = ref<HTMLElement>();
const respondentsScroll = ref<HTMLElement>();
const respondentsId = useId();
const respondentsPageSize = 20;
const respondentSelection = shallowRef<QuestionRespondentSelection>();
const respondents = shallowRef<QuestionRespondentsPage>();
const respondentsTotal = ref<number>();
const respondentsPage = ref(1);
const respondentsLoading = ref(false);
const respondentsError = ref("");
let respondentsRequest: AbortController | undefined;
const title = computed(() => props.question ? `第${props.question.order}题 · ${questionLabels[props.question.questionType]}` : "题目表现");
const correctOptions = computed(() => {
  const reference = props.content?.referenceAnswer;
  return new Set(Array.isArray(reference) ? reference : [reference]);
});
const optionCounts = computed(() => {
  const counts = props.question?.optionCounts ?? {};
  const optionIds = props.content?.options.map(option => option.id);
  if (!optionIds?.length) return Object.entries(counts);
  return optionIds.map(id => [id, counts[id] ?? 0] as const);
});
const optionPercent = (count: number) => props.submitted ? (count / props.submitted) * 100 : 0;
const optionLabel = (id: string) => id === "true" ? "正确" : id === "false" ? "错误" : id;
const percent = (value: number | null) => value === null ? "暂无评分" : `${value}%`;

function respondentLabel(selection: QuestionRespondentSelection) {
  if (selection.group === "option") return `选项 ${optionLabel(selection.optionId)} 学生名单`;
  return selection.group === "answered" ? "已作答学生名单" : "未作答学生名单";
}

function isRespondentSelection(group: QuestionRespondentSelection["group"], optionId?: string) {
  return respondentSelection.value?.group === group && respondentSelection.value.optionId === optionId;
}

function clearRespondents() {
  respondentsRequest?.abort();
  respondentsRequest = undefined;
  respondentSelection.value = undefined;
  respondents.value = undefined;
  respondentsTotal.value = undefined;
  respondentsPage.value = 1;
  respondentsLoading.value = false;
  respondentsError.value = "";
}

function validRespondents(result: QuestionRespondentsPage, task: TaskDetail, questionId: string, filters: QuestionRespondentFilters) {
  const scope = result?.scope;
  if (!scope || scope.taskId !== task.taskId || scope.paperItemId !== questionId ||
    scope.classId !== (filters.classId ?? null) || scope.group !== filters.group || scope.optionId !== (filters.optionId ?? null) ||
    !timeToken(result.asOf) || result.page !== filters.page || result.pageSize !== filters.pageSize ||
    !Number.isSafeInteger(result.total) || result.total < 0 || !Array.isArray(result.items)) return false;
  const classes = task.classes.filter(group => !filters.classId || group.classId === filters.classId);
  const expected = classes.reduce((count, group) => count + group.expected, 0);
  const pageCount = Math.max(0, Math.min(filters.pageSize, result.total - (filters.page - 1) * filters.pageSize));
  return classes.length > 0 && result.total <= expected && result.items.length === pageCount &&
    result.items.every(item => item && validId(item.taskStudentId) && validId(item.studentId) && typeof item.name === "string" && item.name.trim() &&
      typeof item.number === "string" && item.number.trim() &&
      classes.some(group => group.classId === item.classId && group.name === item.className)) &&
    new Set(result.items.map(item => item.taskStudentId)).size === result.items.length;
}

async function loadRespondents(page = respondentsPage.value) {
  const task = props.task, questionId = props.question?.paperItemId, selection = respondentSelection.value;
  if (!open.value || !task || !questionId || !selection || !session.user || session.checking || session.error) return;
  respondentsRequest?.abort();
  const abort = new AbortController();
  respondentsRequest = abort;
  const workspace = session.workspaceEpoch, epoch = session.scopeEpoch;
  const filters = { ...selection, classId: props.classId, page, pageSize: respondentsPageSize };
  const current = () => open.value && respondentsRequest === abort && !abort.signal.aborted &&
    respondentSelection.value === selection && props.task?.taskId === task.taskId && props.question?.paperItemId === questionId &&
    props.classId === filters.classId && session.workspaceEpoch === workspace && session.scopeEpoch === epoch;
  respondentsPage.value = page;
  respondentsLoading.value = true;
  respondentsError.value = "";
  respondents.value = undefined;
  if (respondentsScroll.value) respondentsScroll.value.scrollTop = 0;
  try {
    const result = await api.respondents(task.taskId, questionId, filters, abort.signal);
    if (!current()) return;
    if (!validRespondents(result, task, questionId, filters)) invalidAnalysis();
    respondentsTotal.value = result.total;
    const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize));
    if (page > lastPage) { void loadRespondents(lastPage); return; }
    respondents.value = result;
  } catch (failure) {
    if (current() && !(failure instanceof StaleSessionError)) respondentsError.value = liveErrorMessage(failure);
  } finally {
    if (current()) {
      respondentsLoading.value = false;
      respondentsRequest = undefined;
    }
  }
}

function toggleRespondents(selection: QuestionRespondentSelection) {
  const wasSelected = isRespondentSelection(selection.group, selection.optionId);
  clearRespondents();
  if (wasSelected) return;
  respondentSelection.value = selection;
  void loadRespondents();
}

watch([
  open, () => props.task?.taskId, () => props.question?.paperItemId, () => props.classId,
  () => session.workspaceEpoch, () => session.scopeEpoch,
], clearRespondents, { flush: "sync" });
onBeforeUnmount(clearRespondents);
watch(() => props.question?.paperItemId, () => {
  if (questionScroll.value) questionScroll.value.scrollTop = 0;
  if (distributionControls.value) distributionControls.value.scrollTop = 0;
});
</script>

<template>
  <el-dialog
    v-model="open"
    :title="title"
    class="question-performance-dialog"
    width="min(1760px, calc(100% - clamp(24px, 8vw, 160px)))"
    top="3dvh"
    append-to-body
    destroy-on-close
    @close="clearRespondents"
  >
    <div v-if="question" class="performance-detail">
      <div class="performance-summary">
        <span>得分率 <strong>{{ percent(question.rate) }}</strong></span>
        <span>已评分 <strong>{{ question.gradedCount }}/{{ submitted }}</strong></span>
        <span>平均分 / 满分 <strong>{{ question.average ?? '—' }} / {{ question.fullScore }}</strong></span>
        <span v-if="question.correctRate !== null">客观题满分率 <strong>{{ percent(question.correctRate) }}</strong></span>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false">
        <el-button link type="primary" @click="emit('retry')">重试读取原卷</el-button>
      </el-alert>
      <div class="performance-panels">
        <div ref="questionScroll" class="question-dialog-question-scroll" role="region" aria-label="题目与参考答案" tabindex="0">
          <section class="performance-panel">
            <h3>原题</h3>
            <BlocksView :blocks="question.stem" />
            <div v-for="option in content?.options" :key="option.id" class="performance-option">
              <strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" />
            </div>
            <p v-if="question.questionType === 'judge'" class="performance-choices">正确 / 错误</p>
          </section>
          <section class="performance-panel" v-loading="loading">
            <h3>参考答案</h3>
            <template v-if="content">
              <AnswerDisplay v-if="content.referenceAnswer !== ''" :question="content" :value="content.referenceAnswer" />
              <p v-else class="performance-note">暂无参考答案</p>
              <details v-if="content.rubric" class="performance-rubric">
                <summary>评分说明</summary>
                <p>{{ content.rubric }}</p>
              </details>
            </template>
            <p v-else-if="!loading" class="performance-note">暂未读取参考答案</p>
          </section>
        </div>
        <section class="performance-panel performance-distribution-panel" :class="{ 'has-respondents': respondentSelection }">
          <h3>作答分布</h3>
          <div ref="distributionControls" class="performance-distribution-controls">
            <div class="performance-counts">
              <button type="button" class="respondents-button" aria-label="已作答学生名单"
                :aria-expanded="isRespondentSelection('answered')" :aria-controls="isRespondentSelection('answered') ? respondentsId : undefined"
                @click="toggleRespondents({ group: 'answered' })">
                已作答 <strong>{{ submitted - question.unanswered }}</strong> 人
              </button>
              <button type="button" class="respondents-button" aria-label="未作答学生名单"
                :aria-expanded="isRespondentSelection('unanswered')" :aria-controls="isRespondentSelection('unanswered') ? respondentsId : undefined"
                @click="toggleRespondents({ group: 'unanswered' })">
                未作答 <strong>{{ question.unanswered }}</strong> 人
              </button>
            </div>
            <ul v-if="optionCounts.length" class="performance-distribution">
              <li v-for="[id, count] in optionCounts" :key="id" class="performance-distribution-row" :class="{ 'is-reference': correctOptions.has(id) }">
                <strong>{{ optionLabel(id) }}</strong>
                <div class="performance-track" aria-hidden="true"><span :style="{ width: `${optionPercent(count)}%` }" /></div>
                <button type="button" class="respondents-button" :aria-label="respondentLabel({ group: 'option', optionId: id })"
                  :aria-expanded="isRespondentSelection('option', id)" :aria-controls="isRespondentSelection('option', id) ? respondentsId : undefined"
                  @click="toggleRespondents({ group: 'option', optionId: id })">{{ count }} 人</button>
                <span v-if="correctOptions.has(id)" class="performance-reference-tag">正确选项</span>
              </li>
            </ul>
            <p v-if="question.questionType === 'multiple' && optionCounts.length" class="performance-note">多选题按选项分别计数。</p>
          </div>
          <div v-if="respondentSelection" ref="respondentsScroll" class="question-dialog-distribution-scroll" role="region" aria-label="学生名单" tabindex="0">
            <section :id="respondentsId" class="respondents-panel" data-testid="question-respondents"
              :aria-label="respondentLabel(respondentSelection)" :aria-busy="respondentsLoading">
              <div class="respondents-heading">
                <h4>{{ respondentLabel(respondentSelection) }}</h4>
                <span v-if="respondentsTotal !== undefined">共 {{ respondentsTotal }} 人</span>
              </div>
              <p v-if="respondentsLoading" role="status" class="performance-note">正在读取名单…</p>
              <el-alert v-else-if="respondentsError" type="error" :closable="false" :title="respondentsError">
                <el-button link type="primary" @click="loadRespondents()">重试读取名单</el-button>
              </el-alert>
              <template v-else-if="respondents">
                <p v-if="!respondents.total" class="performance-note">该组暂无学生</p>
                <table v-else class="respondents-table">
                  <thead><tr><th scope="col">姓名</th><th scope="col">学号</th><th v-if="!classId" scope="col">班级</th></tr></thead>
                  <tbody>
                    <tr v-for="student in respondents.items" :key="student.taskStudentId">
                      <td><StudentNameLink :student-id="student.studentId" :task-student-id="student.taskStudentId" origin="dialog">{{ student.name }}</StudentNameLink></td><td>{{ student.number }}</td><td v-if="!classId">{{ student.className }}</td>
                    </tr>
                  </tbody>
                </table>
              </template>
              <el-pagination v-if="respondentsTotal !== undefined && respondentsTotal > respondentsPageSize"
                :current-page="respondentsPage" :page-size="respondentsPageSize" :total="respondentsTotal"
                layout="prev, pager, next" aria-label="学生名单分页" @current-change="loadRespondents" />
            </section>
          </div>
        </section>
      </div>
    </div>
    <template v-if="question" #footer>
      <div class="performance-footer">
        <div>
          <el-button :disabled="!hasPrevious" @click="emit('step', -1)">上一题</el-button>
          <el-button :disabled="!hasNext" @click="emit('step', 1)">下一题</el-button>
        </div>
        <router-link v-if="gradingTarget" :to="gradingTarget" class="el-button el-button--primary">查看本题答卷</router-link>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.question-performance-dialog) {
  --performance-text-size: clamp(16px, 1.25vw, 26px);
  --performance-ui-size: clamp(14px, 1vw, 19px);
  display: flex;
  flex-direction: column;
  height: 94dvh;
  margin-bottom: 0;
}
:global(.question-performance-dialog .el-dialog__body) {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
}
:global(.question-performance-dialog .el-dialog__header),
:global(.question-performance-dialog .el-dialog__footer) { flex-shrink: 0; }
:global(.question-performance-dialog .el-dialog__title) { font-size: calc(var(--performance-text-size) + 3px); }
.performance-detail { display: flex; flex: 1 1 auto; flex-direction: column; min-width: 0; min-height: 0; font-size: var(--performance-ui-size); }
.performance-detail > .performance-summary, .performance-detail > .el-alert { flex-shrink: 0; }
.performance-summary { display: flex; flex-wrap: wrap; gap: 8px 24px; padding: 12px 14px; margin-bottom: 16px; border-radius: 6px; background: #eff6f4; color: #536a72; }
.performance-summary strong { color: #294b47; margin-left: 4px; font-variant-numeric: tabular-nums; }
.performance-detail > .el-alert { margin-bottom: 12px; }
.performance-panels { display: grid; flex: 1 1 auto; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); gap: 16px; min-height: 0; }
.question-dialog-question-scroll, .question-dialog-distribution-scroll, .performance-distribution-controls { min-width: 0; min-height: 0; overflow-y: auto; overscroll-behavior-y: contain; scrollbar-gutter: stable; }
.question-dialog-question-scroll > .performance-panel + .performance-panel { margin-top: 12px; }
.question-dialog-question-scroll:focus-visible, .question-dialog-distribution-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.performance-distribution-panel { display: flex; flex-direction: column; min-height: 0; }
.performance-distribution-panel > h3 { flex-shrink: 0; }
.performance-distribution-controls { padding: 2px; }
.has-respondents .performance-distribution-controls { max-height: 52%; }
.question-dialog-distribution-scroll { flex: 1 1 0; margin-top: 12px; border-top: 1px solid #dfe7e5; }
.performance-panel { border: 1px solid #dfe7e5; border-radius: 8px; padding: clamp(16px, 1.25vw, 24px); min-width: 0; overflow-wrap: anywhere; }
.performance-panel :deep(.block-text), .performance-panel :deep(.real-answer-display) { font-size: var(--performance-text-size); }
.performance-panel :deep(.question-image img) { max-height: clamp(320px, 47dvh, 560px); }
.performance-panel :deep(.question-image figcaption) { font-size: var(--performance-ui-size); }
h3 { color: #294b47; font-size: var(--performance-text-size); margin: 0 0 12px; }
.performance-option { display: grid; grid-template-columns: 1.5em minmax(0, 1fr); align-items: baseline; gap: 6px; font-size: var(--performance-text-size); }
.performance-note, .performance-choices { color: #536a72; margin: 8px 0 0; line-height: 1.6; }
.performance-rubric { margin-top: 12px; line-height: 1.6; }
.performance-rubric summary { color: #0f766e; cursor: pointer; }
.performance-rubric p { white-space: pre-wrap; }
.performance-counts { display: flex; flex-wrap: wrap; gap: 8px 18px; }
.respondents-button { padding: .22em .5em; border: 1px solid #c7dfd9; border-radius: 5px; background: #f0f8f5; color: #0f6258; font: inherit; line-height: 1.4; white-space: nowrap; cursor: pointer; }
.respondents-button:hover, .respondents-button[aria-expanded="true"] { border-color: #78afa5; background: #e4f2ed; }
.respondents-button:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.performance-distribution { display: grid; gap: 10px; margin: 14px 0 0; padding: 0; list-style: none; }
.performance-distribution-row { display: grid; grid-template-columns: 2.25em minmax(0, 1fr) auto; align-items: center; gap: 6px 12px; }
.performance-track { height: .65em; border-radius: 6px; background: #edf1f2; overflow: hidden; }
.performance-track > span { display: block; height: 100%; border-radius: inherit; background: #829aa5; }
.is-reference .performance-track > span { background: #18847b; }
.performance-reference-tag { grid-column: 2 / -1; justify-self: start; color: #0f766e; font-size: .9em; }
.respondents-panel { padding-top: 12px; }
.respondents-heading { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px; color: #536a72; }
.respondents-heading h4 { margin: 0; color: #294b47; font-size: inherit; }
.respondents-panel > .el-alert { margin-top: 8px; }
.respondents-table { width: 100%; margin-top: 6px; text-align: left; border-collapse: collapse; }
.respondents-table th, .respondents-table td { padding: .32em .45em; border-bottom: 1px solid #e5edeb; }
.respondents-table th { color: #536a72; font-weight: 500; }
.respondents-panel > .el-pagination { margin-top: 8px; }
.performance-footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; width: 100%; }
.performance-footer > div { display: flex; gap: 8px; }
.performance-footer .el-button { height: auto; min-height: 36px; font-size: var(--performance-ui-size); }
@media (max-width: 760px) {
  .performance-panels { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 2fr) minmax(0, 3fr); }
}
</style>
