<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import QuestionImage from "../questions/QuestionImage.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import { questionLabels } from "../questions/types";
import { useViewportBand } from "../layout/use-viewport";
import AnswerDisplay from "./AnswerDisplay.vue";
import ScorePicker from "./ScorePicker.vue";
import { useLiveGrading } from "./flow";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import { queueProgress, queueProgressCompact } from "./grading-progress";
import { adjacentIndex, swipeDirection, swipeTargetIgnored, type SwipeSample } from "./grading-swipe";
import type { Mode, QuestionQueueItem, ReviewStatus, StudentQueueItem } from "./types";

const f = useLiveGrading();
const preview = computed(() => f.current.value ? { content: f.current.value.question, defaultScore: f.current.value.fullScore } : null);
const studentRows = computed(() => f.queue.value?.mode === "student" ? f.queue.value.items as StudentQueueItem[] : []);
const answerRows = computed(() => f.queue.value?.mode === "question" ? f.queue.value.items as QuestionQueueItem[] : []);
const currentOutside = computed(() => f.current.value && f.queue.value && !f.queue.value.items.some(item => "answerId" in item ? item.answerId === f.current.value!.answerId : item.taskStudentId === f.current.value!.taskStudentId));
const navLocked = computed(() => f.writing.value || f.confirming.value || f.detailLoading.value || f.switching.value);
const summary = computed(() => f.current.value?.question.stem.filter(block => block.type === "text").map(block => block.text).join(" ").replace(/\s+/g, " ").trim() || "图片题干，请查看完整原题。");
const imageCount = computed(() => f.current.value?.question.stem.filter(block => block.type === "image").length ?? 0);
const stemImages = computed(() => f.current.value?.question.stem.filter(block => block.type === "image") ?? []);
const progressIndex = computed(() => f.location.value.mode === "student"
  ? studentRows.value.findIndex(row => row.taskStudentId === f.current.value?.taskStudentId)
  : answerRows.value.findIndex(row => row.answerId === f.current.value?.answerId));
const progressLabel = computed(() => queueProgress(progressIndex.value, f.queue.value?.totalItems ?? 0));
const progressCompact = computed(() => queueProgressCompact(progressIndex.value, f.queue.value?.totalItems ?? 0));
const sheetOpen = ref(false);

// Viewing preferences never change the existing editing or save flow.
const compactWindow = ref(typeof window !== "undefined" && window.matchMedia("(max-width: 1320px)").matches);
const queueOverride = ref<boolean | null>(null);
const queueVisible = computed(() => queueOverride.value ?? !compactWindow.value);
const questionPreferences = ref<Record<string, boolean>>({});
const questionVisible = computed({
  get: () => !!f.current.value && questionPreferences.value[f.current.value.paperItemId] === true,
  set: (value: boolean) => { if (f.current.value) questionPreferences.value[f.current.value.paperItemId] = value; },
});
let mediaQuery: MediaQueryList | undefined;
const resize = (event: MediaQueryListEvent) => { compactWindow.value = event.matches; };
onMounted(() => { mediaQuery = window.matchMedia("(max-width: 1320px)"); compactWindow.value = mediaQuery.matches; mediaQuery.addEventListener("change", resize); });
onUnmounted(() => mediaQuery?.removeEventListener("change", resize));

const band = useViewportBand();
const zoomOpen = ref(false);
const zoomSrc = ref("");
const zoomAlt = ref("");
let swipeStart: (SwipeSample & { id: number }) | null = null;
let swipePointers = 0;
let swipeConsumed = false;

function moveQueue(direction: "next" | "previous") {
  if (navLocked.value) return;
  if (f.location.value.mode === "student") {
    const items = studentRows.value;
    const index = items.findIndex((row) => row.taskStudentId === f.current.value?.taskStudentId);
    const next = adjacentIndex(items.length, index, direction);
    if (next !== null) void f.selectStudent(items[next]);
    return;
  }
  const items = answerRows.value;
  const index = items.findIndex((row) => row.answerId === f.current.value?.answerId);
  const next = adjacentIndex(items.length, index, direction);
  if (next !== null) void f.selectAnswer(items[next]);
}
function onSwipeStart(event: PointerEvent) {
  swipePointers += 1;
  if (band.value !== "phone" || zoomOpen.value || swipePointers > 1 || swipeTargetIgnored(event.target)) {
    swipeStart = null;
    return;
  }
  swipeStart = { x: event.clientX, y: event.clientY, t: event.timeStamp, id: event.pointerId };
}
function onSwipeEnd(event: PointerEvent) {
  const start = swipeStart;
  swipePointers = Math.max(0, swipePointers - 1);
  swipeStart = null;
  if (!start || start.id !== event.pointerId || swipePointers > 0 || zoomOpen.value) return;
  const direction = swipeDirection(start, { x: event.clientX, y: event.clientY, t: event.timeStamp });
  if (!direction) return;
  swipeConsumed = true;
  moveQueue(direction);
}
function onSwipeCancel() {
  swipeStart = null;
  swipePointers = 0;
}
function openAnswerImage(event: MouseEvent) {
  if (swipeConsumed) { swipeConsumed = false; return; }
  if (band.value === "desktop") return;
  const target = event.target;
  if (!(target instanceof Element)) return;
  const image = target.closest("img");
  if (!(image instanceof HTMLImageElement)) return;
  const source = image.currentSrc || image.getAttribute("src") || "";
  if (!source) return;
  zoomSrc.value = source;
  zoomAlt.value = image.getAttribute("alt") || "作答图片";
  zoomOpen.value = true;
}
</script>

<template>
  <section class="real-grading-page">
    <div class="grading-toolbar">
      <TeacherBackLink v-if="f.analysisReturn.value" compact :disabled="navLocked" @click="f.returnToAnalysis">返回原分析位置</TeacherBackLink>
      <TeacherBackLink v-if="f.studentAnalysisReturn.value" compact :disabled="navLocked" @click="f.returnToStudentAnalysis">返回学生分析</TeacherBackLink>
      <el-button :aria-expanded="queueVisible" aria-controls="grading-queue" @click="queueOverride = !queueVisible">{{ queueVisible ? '收起阅卷队列' : '展开阅卷队列' }}</el-button>
      <el-radio-group :model-value="f.location.value.mode" :disabled="navLocked" aria-label="阅卷模式" @update:model-value="(value: string | number | boolean) => f.changeContext({ mode: String(value) as Mode })">
        <el-radio-button value="student">按学生阅卷</el-radio-button><el-radio-button value="question">按题目阅卷</el-radio-button>
      </el-radio-group>
      <div class="grading-toolbar-filters">
      <el-select :model-value="f.location.value.classId ?? ''" aria-label="阅卷班级" placeholder="全部固定班级" clearable :disabled="navLocked" @update:model-value="(value: string) => f.changeContext({ classId: value || undefined })"><el-option v-for="group in f.task.value?.classes ?? []" :key="group.classId" :value="group.classId" :label="group.name" /></el-select>
      <el-select v-if="f.location.value.mode === 'question'" :model-value="f.location.value.paperItemId" aria-label="批阅题目" :disabled="navLocked" @update:model-value="(value: string) => f.changeContext({ paperItemId: value })"><el-option v-for="item in f.task.value?.questions ?? []" :key="item.paperItemId" :value="item.paperItemId" :label="`第${item.order}题 · ${questionLabels[item.questionType]}`" /></el-select>
      <el-select :model-value="f.location.value.reviewStatus" aria-label="阅卷筛选" :disabled="navLocked" @update:model-value="(value: string) => f.changeContext({ reviewStatus: value as ReviewStatus })"><el-option value="pending" label="待阅" /><el-option value="graded" label="已阅" /><el-option value="all" label="全部" /></el-select>
      <el-button :loading="f.queueLoading.value || f.detailLoading.value" :disabled="f.writing.value || f.confirming.value" @click="f.refresh">刷新阅卷</el-button>
      </div>
    </div>
    <div v-if="f.queue.value" class="grading-counts"><span>已交{{ f.queue.value.counts.submittedStudents }}人</span><span>待阅{{ f.queue.value.counts.pendingStudents }}人</span><span>已阅{{ f.queue.value.counts.gradedStudents }}人</span><span>当前范围待阅{{ f.queue.value.counts.pendingAnswers }}题</span></div>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="grading-alert"><el-button v-if="f.unknown.value" :disabled="f.writing.value" @click="f.checkUnknown">核对本题操作结果</el-button></el-alert>
    <el-alert v-if="f.queueError.value" :title="f.queueError.value" type="warning" :closable="false" class="grading-alert"><el-button @click="f.refresh">只刷新队列与详情</el-button></el-alert>

    <div class="grading-workspace" :class="{ 'queue-is-hidden': !queueVisible }" v-loading="f.detailLoading.value || f.switching.value">
      <aside v-show="queueVisible" id="grading-queue" class="grading-queue">
        <h2>{{ f.location.value.mode === 'student' ? '学生队列' : '本题答案队列' }}<small>共{{ f.queue.value?.totalItems ?? 0 }}{{ f.location.value.mode === 'student' ? '人' : '份' }}</small></h2>
        <div class="grading-queue-list" v-loading="f.queueLoading.value">
          <button v-for="row in studentRows" :key="row.taskStudentId" class="grading-queue-item" :class="{ selected: row.taskStudentId === f.current.value?.taskStudentId }" :disabled="navLocked" @click="f.selectStudent(row)"><strong>{{ row.student.name }}</strong><span>{{ row.student.number }} · {{ row.gradedQuestionCount }}/{{ row.questionCount }}题已阅</span></button>
          <button v-for="row in answerRows" :key="row.answerId" class="grading-queue-item" :class="{ selected: row.answerId === f.current.value?.answerId }" :disabled="navLocked" @click="f.selectAnswer(row)"><strong>{{ row.student.name }}</strong><span>{{ row.hasConfirmedGrade ? `${row.score}分 · 已阅` : '待阅' }}{{ row.hasDraft ? ' · 有草稿' : '' }}</span></button>
          <p v-if="!f.queueLoading.value && !f.queue.value?.items.length" class="grading-empty">当前筛选下没有可批阅的已提交作答。</p>
        </div>
        <el-button v-if="f.queue.value?.nextCursor" :disabled="navLocked" @click="f.loadMore">加载下一页</el-button>
        <p class="grading-queue-note">仅已提交作答；草稿不计已阅。</p>
      </aside>

      <section class="grading-answer" data-testid="live-grading-answer" @pointerdown="onSwipeStart" @pointerup="onSwipeEnd" @pointercancel="onSwipeCancel" @click="openAnswerImage">
        <div class="grading-context">
        <div class="grading-switcher">
          <el-select v-if="f.location.value.mode === 'student'" :model-value="f.current.value?.taskStudentId" aria-label="切换学生" placeholder="选择学生" :disabled="navLocked" @update:model-value="(value: string) => { const row = studentRows.find((item) => item.taskStudentId === value); if (row) f.selectStudent(row); }">
            <el-option v-if="f.current.value && !studentRows.some((row) => row.taskStudentId === f.current.value?.taskStudentId)" :value="f.current.value.taskStudentId" :label="`${f.current.value.student.name} · ${f.current.value.student.number}`" />
            <el-option v-for="row in studentRows" :key="row.taskStudentId" :value="row.taskStudentId" :label="`${row.student.name} · ${row.student.number}`" />
          </el-select>
          <el-select v-else :model-value="f.current.value?.answerId" aria-label="切换作答" placeholder="选择作答" :disabled="navLocked" @update:model-value="(value: string) => { const row = answerRows.find((item) => item.answerId === value); if (row) f.selectAnswer(row); }">
            <el-option v-if="f.current.value && !answerRows.some((row) => row.answerId === f.current.value?.answerId)" :value="f.current.value.answerId" :label="f.current.value.student.name" />
            <el-option v-for="row in answerRows" :key="row.answerId" :value="row.answerId" :label="`${row.student.name} · ${row.hasConfirmedGrade ? '已阅' : '待阅'}`" />
          </el-select>
        </div>
        <template v-if="f.current.value && preview">
          <header class="grading-answer-heading">
            <div><h2>{{ f.current.value.student.name }}<small>{{ f.current.value.student.number }}</small></h2><span>{{ f.current.value.student.className }} · 第{{ f.current.value.order }}题 · {{ questionLabels[f.current.value.question.questionType] }} · 满分{{ f.current.value.fullScore }}分</span><span class="grading-progress">{{ progressLabel }}</span><span class="grading-progress-compact">{{ progressCompact }}</span></div>
            <el-tag :type="f.current.value.score === null ? 'warning' : 'success'">{{ f.current.value.score === null ? '待阅' : `${f.current.value.score}分 · 已阅` }}</el-tag>
          </header>
          <div v-if="f.location.value.mode === 'student' && f.submission.value" class="grading-question-nav" aria-label="阅卷题号"><button v-for="answer in f.submission.value.answers" :key="answer.answerId" type="button" :aria-label="`批阅第${answer.order}题`" :class="{ selected: answer.answerId === f.current.value.answerId, graded: answer.score !== null }" :disabled="navLocked" @click="f.selectAnswer(answer)">{{ answer.order }}</button></div>
          <div v-if="band === 'phone' && f.location.value.mode === 'question'" class="grading-question-nav" aria-label="切换题目"><button v-for="item in f.task.value?.questions ?? []" :key="item.paperItemId" type="button" :aria-label="`改批第${item.order}题`" :class="{ selected: item.paperItemId === f.current.value.paperItemId }" :disabled="navLocked" @click="f.changeContext({ paperItemId: item.paperItemId })">{{ item.order }}</button></div>
        </template>
        </div>
        <template v-if="f.current.value && preview">
          <div class="grading-question-summary"><p>{{ summary }}</p><div><span v-if="imageCount" class="grading-image-hint">含{{ imageCount }}张题干配图</span><el-button link type="primary" @click="questionVisible = true">查看完整原题</el-button></div></div>
          <div v-if="band !== 'desktop' && stemImages.length" class="grading-stem-images"><QuestionImage v-for="block in stemImages" :key="block.mediaId" :media-id="block.mediaId" :alt="block.alt" /></div>
          <p v-if="currentOutside" class="grading-position-note">当前作答不在当前队列页，可继续核查此答案。</p>
          <div class="grading-comparison">
            <article class="grading-answer-card" data-testid="grading-student-pane"><h3>学生作答</h3><div class="grading-answer-scroll"><div class="grading-student-response"><AnswerDisplay :question="f.current.value.question" :value="f.current.value.answerContent" /></div><p v-if="f.current.value.gradingSource === 'auto'" class="grading-auto-note">已有客观题自动评分，可复核调整。</p></div></article>
            <article class="grading-answer-card grading-reference" data-testid="grading-reference-pane"><h3>参考答案</h3><div class="grading-reference-scroll"><AnswerDisplay :question="f.current.value.question" :value="f.current.value.question.referenceAnswer" /><details class="grading-rubric"><summary>评分说明</summary><p>{{ f.current.value.question.rubric || '结合参考答案，依据实际作答给分。' }}</p></details></div></article>
          </div>
          <div id="grading-phone-extra" class="grading-phone-extra"></div>
        </template>
        <el-empty v-else description="请从队列选择已提交作答，或调整筛选" />
      </section>

      <div class="grading-dock" :class="{ 'sheet-open': sheetOpen }">
      <aside class="grading-score">
        <template v-if="f.current.value">
          <button type="button" class="grading-sheet-handle" :aria-expanded="sheetOpen" @click="sheetOpen = !sheetOpen">{{ sheetOpen ? '收起评分' : '更多评分' }}</button>
          <header><h2>本题评分</h2><span>选分与评语先保留为草稿</span></header>
          <div class="grading-score-scroll">
            <ScorePicker :key="f.current.value.answerId" :model-value="f.scoreInput.value" :full-score="f.current.value.fullScore" :disabled="!f.canEdit.value" @update:model-value="(value: string) => f.edit('score', value)" />
            <Teleport to="#grading-phone-extra" :disabled="band !== 'phone'">
            <div class="grading-extra">
            <label class="grading-field grading-comment">评语（选填）<el-input :model-value="f.comment.value" type="textarea" :rows="3" aria-label="教师评语" :disabled="!f.canEdit.value" placeholder="填写本题反馈" @update:model-value="(value: string) => f.edit('comment', value)" /></label>
            <div class="grading-save-status"><p role="status">{{ f.saveState.value }}</p><el-button link :disabled="navLocked" @click="f.discardDraft">放弃本题草稿</el-button></div>
            <details class="grading-formal"><summary>正式得分：{{ f.current.value.score === null ? '尚未确认' : `${f.current.value.score}分` }}</summary><p>正式评语：{{ f.current.value.comment || '无' }}</p></details>
            <p v-if="f.notice.value" class="grading-operation-note" role="status">{{ f.notice.value }}</p>
            <div v-if="f.conflict.value" class="grading-conflict" role="alert"><h3>另一个页面更新了评分</h3><p>本页：{{ f.scoreInput.value || '未填分' }}分 · {{ f.comment.value || '无评语' }}</p><p>服务器：{{ f.conflict.value.gradingDraft ? `${f.conflict.value.gradingDraft.score ?? '未填分'}分 · ${f.conflict.value.gradingDraft.comment}` : `${f.conflict.value.score ?? '未评分'}分 · ${f.conflict.value.comment}` }}</p><el-button @click="f.useServer">采用服务器评分</el-button><el-button @click="f.keepMine">将本页内容保存为草稿</el-button></div>
            <el-button v-if="f.unknown.value && !f.writing.value" type="primary" plain @click="f.checkUnknown">核对本题操作结果</el-button>
            </div>
            </Teleport>
          </div>
        </template>
        <el-empty v-else description="尚未选择作答" />
      </aside>
      <footer class="grading-actionbar"><span role="status">{{ f.saveState.value }}</span><div><el-button class="grading-prev" :disabled="navLocked || !f.history.value.length" @click="f.previous">上一份</el-button><el-button class="grading-next" :disabled="navLocked || !f.current.value" @click="moveQueue('next')">下一份</el-button><el-button class="grading-save" :disabled="!f.current.value || navLocked || !!f.unknown.value || !!f.conflict.value" @click="f.saveDraft">保存草稿</el-button><el-button class="grading-confirm" :disabled="!f.current.value || f.scoreInput.value === '' || navLocked || !!f.unknown.value || !!f.conflict.value" :title="f.scoreInput.value === '' ? '请先选择得分，评语可以单独保存为草稿' : undefined" :loading="f.confirming.value" @click="f.confirmGrade(false)">确认评分</el-button><el-button class="grading-continue" type="primary" :disabled="!f.current.value || f.scoreInput.value === '' || navLocked || !!f.unknown.value || !!f.conflict.value" :title="f.scoreInput.value === '' ? '请先选择得分，评语可以单独保存为草稿' : undefined" :loading="f.confirming.value" @click="f.confirmGrade(true)">确认并继续</el-button></div></footer>
      </div>
    </div>
    <el-drawer v-model="questionVisible" title="完整原题" size="min(600px, calc(100% - 96px))" :modal="false" :modal-penetrable="true" :lock-scroll="false" modal-class="grading-original-layer" destroy-on-close class="grading-original-drawer"><p v-if="f.current.value" class="grading-original-label">第{{ f.current.value.order }}题 · 冻结卷内原题</p><QuestionPreview v-if="preview" :question="preview" :show-reference="false" /></el-drawer>
    <el-dialog :model-value="f.decision.visible.value" title="本题还有评分草稿" width="560px" :close-on-click-modal="false" :show-close="false" :close-on-press-escape="false"><p>保存草稿只保留当前得分与评语，不确认正式成绩。放弃会清除本题服务器草稿，原正式评分保留。</p><template #footer><el-button @click="f.decision.settle('cancel')">取消</el-button><el-button @click="f.decision.settle('discard')">放弃本题草稿</el-button><el-button type="primary" @click="f.decision.settle('save')">保存草稿后切换</el-button></template></el-dialog>
    <el-dialog v-model="zoomOpen" title="查看图片" width="min(920px, calc(100% - 32px))" append-to-body><img v-if="zoomSrc" class="grading-zoom-image" :src="zoomSrc" :alt="zoomAlt" /></el-dialog>
  </section>
</template>

<style scoped>
.real-grading-page { min-width: 0; min-height: 0; flex: 1; display: flex; flex-direction: column; }
.grading-toolbar, .grading-counts, .grading-alert { flex-shrink: 0; }
.grading-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }
.grading-toolbar-filters { display: contents; }
.grading-toolbar-filters > .el-select { width: 136px; }
.grading-toolbar-filters > .el-select[aria-label='批阅题目'] { width: 170px; }
.grading-counts { display: flex; flex-wrap: wrap; gap: 16px; color: #71878f; font-size: 12px; margin-bottom: 10px; }
.grading-alert { margin-bottom: 10px; }
.grading-workspace { display: grid; grid-template-columns: 158px minmax(0, 1fr) 320px; flex: 1; min-height: 0; border: 1px solid #e0e7eb; border-radius: 8px; overflow: hidden; background: white; }
.grading-workspace.queue-is-hidden { grid-template-columns: minmax(0, 1fr) 320px; }
.grading-queue, .grading-answer, .grading-score { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.grading-queue { background: #f9fbfb; border-right: 1px solid #e0e7eb; }
.grading-queue h2 { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; font-size: 13px; padding: 12px; margin: 0; border-bottom: 1px solid #e0e7eb; flex-shrink: 0; }
.grading-queue h2 small { font-size: 11px; color: #849398; font-weight: 400; }
.grading-queue-list { overflow: auto; flex: 1; min-height: 0; }
.grading-queue-item { display: flex; flex-direction: column; gap: 6px; width: 100%; padding: 12px; background: transparent; border: 0; border-bottom: 1px solid #e8edef; text-align: left; color: #526a72; overflow-wrap: anywhere; }
.grading-queue-item span { font-size: 11px; line-height: 1.6; }
.grading-queue-item.selected { background: #e8f2f0; box-shadow: inset 3px 0 #0f766e; }
.grading-queue-note, .grading-empty { padding: 10px 12px; margin: 0; font-size: 11px; color: #849398; line-height: 1.7; flex-shrink: 0; }
.grading-queue > .el-button { flex-shrink: 0; }
.grading-answer { border-right: 1px solid #e0e7eb; }
.grading-answer-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px 10px; flex-shrink: 0; }
.grading-answer-heading h2 { font-size: 17px; margin: 0 0 6px; overflow-wrap: anywhere; }
.grading-answer-heading small { font-size: 11px; margin-left: 10px; color: #849398; font-weight: 400; }
.grading-answer-heading span { font-size: 11px; color: #71878f; }
.grading-answer-heading .el-tag { flex-shrink: 0; }
.grading-question-nav { display: flex; flex-wrap: wrap; gap: 5px; padding: 0 16px 10px; max-height: 72px; overflow: auto; flex-shrink: 0; }
.grading-question-nav button { width: 29px; height: 26px; border: 1px solid #dbe5e4; background: white; border-radius: 4px; color: #61777c; flex-shrink: 0; }
.grading-question-nav button.graded { background: #e8f2f0; }
.grading-question-nav button.selected { border: 2px solid #0f766e; color: #0f766e; }
.grading-question-summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 16px; background: #f8fafb; border-top: 1px solid #edf1f2; border-bottom: 1px solid #e0e7eb; flex-shrink: 0; }
.grading-question-summary > p { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin: 0; color: #71878f; font-size: 12px; line-height: 1.7; overflow-wrap: anywhere; }
.grading-question-summary > div { display: flex; flex-direction: column; align-items: flex-end; flex-shrink: 0; gap: 3px; }
.grading-image-hint { font-size: 10px; color: #849398; }
.grading-position-note { flex-shrink: 0; font-size: 11px; color: #71878f; margin: 7px 16px; }
.grading-comparison { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); flex: 1; min-height: 0; }
.grading-answer-card { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.grading-answer-card > h3 { margin: 0; padding: 14px 16px 10px; color: #284c50; font-size: 16px; flex-shrink: 0; }
.grading-reference { border-left: 1px solid #e4eceb; background: #f8fbfa; }
.grading-reference > h3 { color: #526e66; }
.grading-answer-scroll, .grading-reference-scroll { overflow: auto; min-height: 0; padding: 2px 16px 16px; flex: 1; }
.grading-student-response { min-width: 0; }
.grading-student-response :deep(.real-answer-display) { font-size: 17px; line-height: 1.85; }
.grading-auto-note { font-size: 11px; line-height: 1.7; color: #71878f; margin-top: 18px; }
.grading-rubric { margin-top: 22px; border-top: 1px solid #e0e9e5; padding-top: 12px; color: #61776f; font-size: 12px; }
.grading-rubric summary, .grading-formal summary { cursor: pointer; }
.grading-rubric p { white-space: pre-wrap; line-height: 1.8; overflow-wrap: anywhere; }
.grading-score > header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; padding: 12px 14px; border-bottom: 1px solid #e0e7eb; flex-shrink: 0; }
.grading-score h2 { font-size: 15px; margin: 0; color: #284c50; }
.grading-score > header span { font-size: 10px; color: #849398; }
.grading-score-scroll { overflow: auto; min-height: 0; padding: 12px 14px; flex: 1; }
.grading-field { display: grid; gap: 7px; margin-top: 14px; color: #3d5e61; font-size: 13px; font-weight: 500; }
.grading-comment :deep(textarea) { font-size: 14px; line-height: 1.65; resize: vertical; }
.grading-save-status { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 10px; margin-top: 10px; }
.grading-save-status p { margin: 0; color: #71878f; font-size: 11px; line-height: 1.7; }
.grading-save-status .el-button { font-size: 11px; }
.grading-formal { font-size: 11px; line-height: 1.8; color: #71878f; border-top: 1px solid #e8edef; margin-top: 10px; padding-top: 8px; }
.grading-formal p { white-space: pre-wrap; overflow-wrap: anywhere; margin-bottom: 0; }
.grading-operation-note { margin: 6px 0 0; font-size: 11px; color: #71878f; line-height: 1.7; }
.grading-conflict { padding: 12px; background: #fff8e9; margin-top: 12px; overflow-wrap: anywhere; font-size: 12px; }
.grading-conflict h3 { font-size: 13px; margin: 0 0 8px; }
.grading-conflict p { white-space: pre-wrap; line-height: 1.8; }
.grading-conflict .el-button { margin: 4px 0; max-width: 100%; }
.grading-dock { display: contents; }
.grading-context { display: contents; }
.grading-progress, .grading-progress-compact { display: none; }
.grading-sheet-handle { display: none; }
.grading-phone-extra:empty { display: none; }
.grading-switcher { display: none; }
.grading-next { display: none; }
.grading-zoom-image { display: block; max-width: 100%; height: auto; margin: 0 auto; touch-action: pinch-zoom; }
.grading-actionbar { position: fixed; bottom: 0; left: var(--live-sidebar-width); right: 0; z-index: 16; grid-row: 1; grid-column: 1; padding: 14px var(--live-content-gutter); display: flex; align-items: center; justify-content: space-between; gap: 16px; background: white; border-top: 1px solid #e0e7eb; transition: left .15s; }
.grading-actionbar > span { font-size: 11px; color: #61777c; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.grading-actionbar > div { display: flex; gap: 8px; flex-shrink: 0; }
.grading-original-label { font-size: 12px; color: #71878f; margin: 0 0 20px; }
:global(.grading-original-layer) { pointer-events: none; }
:global(.grading-original-layer .el-drawer) { pointer-events: auto; }
@media (min-width: 1600px) { .grading-workspace { grid-template-columns: 180px minmax(0, 1fr) 340px; }.grading-workspace.queue-is-hidden { grid-template-columns: minmax(0, 1fr) 340px; } }
@media (max-width: 1320px) { .grading-workspace { grid-template-columns: 144px minmax(0, 1fr) 306px; }.grading-workspace.queue-is-hidden { grid-template-columns: minmax(0, 1fr) 306px; }.grading-answer-heading { padding: 10px 12px 8px; }.grading-question-summary { padding: 7px 12px; }.grading-question-nav { padding-left: 12px; padding-right: 12px; }.grading-answer-card > h3 { padding: 12px 12px 8px; }.grading-answer-scroll, .grading-reference-scroll { padding-left: 12px; padding-right: 12px; } }
@media (max-width: 1023px) {
  .grading-toolbar > .el-button[aria-controls="grading-queue"] { display: none; }
  .grading-queue { display: none; }
  .grading-workspace, .grading-workspace.queue-is-hidden { grid-template-columns: minmax(0, 1fr) minmax(240px, 320px); }
  .grading-comparison { grid-template-columns: minmax(0, 1fr); }
  .grading-switcher { display: flex; gap: 8px; padding: 8px 12px 0; }
  .grading-switcher > .el-select { flex: 1; min-width: 0; }
  .grading-switcher :deep(.el-select__wrapper) { min-height: 44px; }
  .grading-stem-images { display: grid; gap: 8px; padding: 0 12px 8px; }
  .grading-actionbar .el-button { min-height: 44px; }
  .grading-answer :deep(img) { max-width: 100%; height: auto; cursor: zoom-in; }
}
@media (max-width: 767px) {
  .grading-counts { margin-bottom: 4px; }
  .grading-toolbar { flex-wrap: wrap; overflow: visible; margin-bottom: 4px; }
  .grading-toolbar > .el-radio-group { display: flex; flex: 1 1 100%; }
  .grading-toolbar > .el-radio-group :deep(.el-radio-button) { flex: 1; }
  .grading-toolbar > .el-radio-group :deep(.el-radio-button__inner) { width: 100%; min-height: 44px; display: inline-flex; align-items: center; justify-content: center; }
  .grading-toolbar-filters { display: flex; flex: 1 1 100%; flex-wrap: wrap; gap: 8px; }
  .grading-toolbar-filters > .el-select { flex: 1 1 30%; width: auto; min-width: 28%; }
  .grading-toolbar-filters > .el-button { flex: 0 0 auto; min-width: 6rem; }
  .grading-toolbar-filters > .el-select :deep(.el-select__wrapper),
  .grading-toolbar-filters > .el-button,
  .grading-toolbar > .el-button { min-height: 44px; }
  .real-grading-page { display: block; flex: none; min-height: auto; overflow: visible; padding-bottom: calc(30dvh + 8px); }
  .grading-workspace, .grading-workspace.queue-is-hidden { display: block; overflow: visible; height: auto; flex: none; border: 0; background: transparent; }
  .grading-answer { overflow: visible; height: auto; flex: none; min-height: auto; border: 0; touch-action: pan-y; }
  .grading-context { display: flex; flex-flow: row nowrap; align-items: center; gap: 6px; position: sticky; top: 0; z-index: 14; height: 56px; max-height: 56px; padding: 0 8px; box-sizing: border-box; background: #fff; border-bottom: 1px solid #e0e7eb; }
  .grading-answer-heading { order: 1; flex: 1 1 auto; min-width: 0; padding: 0; gap: 6px; }
  .grading-question-nav { order: 2; flex: 0 1 132px; min-width: 44px; }
  .grading-switcher { order: 3; flex: 0 0 auto; width: auto; padding: 0; }
  .grading-switcher > .el-select { flex: none; width: 72px; min-width: 72px; }
  .grading-switcher :deep(.el-select__wrapper) { min-height: 44px; height: 44px; padding: 0 6px; }
  .grading-switcher :deep(.el-select__wrapper)::before { content: "切换"; font-size: 14px; font-weight: 650; color: #0f766e; }
  .grading-switcher :deep(.el-select__selection) { position: absolute; width: 1px; height: 1px; overflow: hidden; }
  .grading-progress { display: none; }
  .grading-progress-compact { display: block; flex: 0 0 auto; color: #0f766e; font-size: 14px; font-weight: 650; }
  .grading-answer-heading > div { display: flex; flex-wrap: nowrap; align-items: center; gap: 6px; min-width: 0; flex: 1; }
  .grading-answer-heading h2 { display: block; flex: 1 1 auto; min-width: 0; margin: 0; font-size: 15px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .grading-answer-heading h2 small { display: none; }
  .grading-answer-heading > div > span:not(.grading-progress-compact) { display: none; }
  .grading-comparison { display: flex; flex-direction: column; flex: none; }
  .grading-question-summary { flex-direction: column; align-items: stretch; }
  .grading-question-summary > p { display: block; -webkit-line-clamp: unset; overflow: visible; color: #243942; font-size: 15px; }
  .grading-question-summary > div { flex-direction: row; align-items: center; justify-content: space-between; }
  .grading-question-summary :deep(.el-button) { min-height: 44px; font-size: 14px; }
  .grading-answer-scroll, .grading-reference-scroll { overflow: visible; }
  .grading-phone-extra { padding: 4px 12px 12px; }
  .grading-extra { padding: 12px; border: 1px solid #e0e7eb; border-radius: 8px; background: #fff; }
  .grading-comment :deep(textarea) { min-height: 88px; font-size: 16px; }
  .grading-save-status .el-button, .grading-formal summary { min-height: 44px; font-size: 14px; display: inline-flex; align-items: center; }
  .grading-sheet-handle { display: flex; align-items: center; justify-content: center; width: 100%; min-height: 44px; margin: 0; padding: 0 12px; border: 0; border-bottom: 1px solid #e0e7eb; background: #f8fafb; color: #0f766e; font-size: 14px; font-weight: 650; }
  .grading-dock { position: fixed; left: 0; right: 0; bottom: 0; z-index: 16; display: flex; flex-direction: column; max-height: 30dvh; overflow: auto; background: #fff; border-top: 1px solid #e0e7eb; }
  .grading-dock:not(.sheet-open) :deep(.score-tools) { display: none; }
  .grading-score { min-height: 0; overflow: visible; flex: 0 0 auto; }
  .grading-score > header { display: none; }
  .grading-score-scroll { overflow: visible; padding: 4px 8px 0; flex: none; }
  .grading-actionbar { position: static; left: auto; right: auto; flex-shrink: 0; padding: 4px 8px calc(4px + env(safe-area-inset-bottom)); }
  .grading-actionbar > span { display: none; }
  .grading-actionbar > div { display: flex; flex-wrap: wrap; gap: 8px; width: 100%; }
  .grading-actionbar .el-button { flex: 1 1 calc(33.33% - 8px); min-width: 0; min-height: 44px; height: auto; margin: 0; padding: 8px 4px; font-size: 14px; white-space: nowrap; line-height: 1.2; }
  .grading-actionbar .grading-prev { order: 1; }
  .grading-actionbar .grading-next { order: 2; }
  .grading-actionbar .grading-continue { order: 3; }
  .grading-actionbar .grading-save, .grading-actionbar .grading-confirm { display: none; order: 4; }
  .grading-dock.sheet-open .grading-actionbar .grading-save,
  .grading-dock.sheet-open .grading-actionbar .grading-confirm { display: inline-flex; flex-basis: calc(50% - 8px); }
  .grading-next { display: inline-flex; }
  .grading-question-nav { flex-wrap: nowrap; overflow-x: auto; max-height: none; padding: 0; }
  .grading-question-nav button { width: 44px; height: 44px; font-size: 14px; }
  .grading-stem-images { display: grid; gap: 8px; padding: 8px 16px; }
}
</style>
