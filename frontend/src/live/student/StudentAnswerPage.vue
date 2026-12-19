<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import BlocksView from "../questions/BlocksView.vue";
import { questionLabels } from "../questions/types";
import { formatBeijing } from "../tasks/timing";
import { useViewportBand } from "../layout/use-viewport";
import StudentAnswerInput from "./StudentAnswerInput.vue";
import { useStudentAnswers } from "./answer-flow";
import { answerProgress, answerSaveState, createAnswerAutoAdvance, progressLabels, saveStateLabels } from "./answer-interaction";
import type { AnswerValue } from "./types";

const route = useRoute(), router = useRouter(), id = String(route.params.taskId), f = useStudentAnswers(id);
const band = useViewportBand();
const review = ref(false), sheetOpen = ref(false), questionPanel = ref<HTMLElement | null>(null), heading = ref<HTMLElement | null>(null), questionOffset = ref(204);
let headingObserver: ResizeObserver | undefined;
const index = computed(() => Math.max(0, f.questions.value.findIndex(q => q.paperItemId === route.query.q)));
const question = computed(() => f.questions.value[index.value]);
const entry = computed(() => question.value ? f.entries[question.value.paperItemId] : undefined);
const isLast = computed(() => index.value === f.questions.value.length - 1);
const cards = computed(() => f.questions.value.map(q => {
  const current = f.entries[q.paperItemId], progress = answerProgress(q, current?.value ?? ""), save = answerSaveState(current);
  const selected = q.paperItemId === question.value?.paperItemId;
  return { question: q, progress, save, current: selected,
    label: `第${q.order}题，${progressLabels[progress]}${selected ? '，当前题' : ''}，${saveStateLabels[save]}`,
  };
}));
const completedCount = computed(() => cards.value.filter(card => card.progress === "complete").length);
const problemCards = computed(() => cards.value.filter(card => ["error", "unknown", "conflict"].includes(card.save)));
const countdown = computed(() => {
  if (f.remaining.value === null) return "不限时";
  const seconds = Math.ceil(f.remaining.value / 1000);
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(value => String(value).padStart(2, "0")).join(":");
});
const autoAdvance = createAnswerAutoAdvance(() => ({
  question: question.value, value: entry.value?.value ?? "", hasNext: !isLast.value,
  allowed: !f.readOnly.value && !review.value && !!entry.value && !entry.value.conflict && !entry.value.error && (!entry.value.unknown || entry.value.saving),
}), () => {
  const next = f.questions.value[index.value + 1];
  if (next) void choose(next.paperItemId);
});

watch(() => [question.value?.paperItemId, !!entry.value], () => autoAdvance.enter(), { immediate: true });
watch(() => [f.readOnly.value, review.value, entry.value?.conflict, entry.value?.error], () => {
  if (f.readOnly.value || review.value || entry.value?.conflict || entry.value?.error) autoAdvance.cancel();
}, { flush: "sync" });
watch(() => f.receipt.value, value => { if (value) void router.replace(`/live/student/tasks/${id}/receipt`); });
watch(() => [f.pendingSubmit.value, f.submitting.value], () => {
  if (f.pendingSubmit.value && !f.submitting.value) review.value = false;
});
watch(() => [f.view.value?.readOnly, f.remaining.value, f.allAnswered.value], () => {
  if (f.view.value?.readOnly || f.remaining.value === 0 || !f.allAnswered.value) review.value = false;
});
watch(() => f.view.value, value => {
  if (value?.answerStatus === "not_started") void router.replace(`/live/student/tasks/${id}`);
  else if (value && value.answerStatus !== "submitted" && value.questions.length && !value.questions.some(q => q.paperItemId === route.query.q)) void router.replace({ query: { q: value.questions[0]!.paperItemId } });
});

function updateAnswer(value: AnswerValue) {
  if (!question.value) return;
  f.update(question.value.paperItemId, value);
  autoAdvance.changed();
}
function closeSheet() { sheetOpen.value = false; }
function onSheetKey(event: KeyboardEvent) {
  if (event.key === "Escape" && sheetOpen.value) closeSheet();
}
async function choose(item: string) {
  closeSheet();
  autoAdvance.cancel();
  if (f.submitting.value || f.preparing.value || !f.questions.value.some(q => q.paperItemId === item)) return;
  if (item !== question.value?.paperItemId) {
    if (!f.readOnly.value && question.value) void f.queueSave(question.value.paperItemId);
    await router.replace({ query: { q: item } });
  }
  await nextTick();
  if (question.value?.paperItemId === item) {
    questionPanel.value?.focus({ preventScroll: true });
    questionPanel.value?.scrollIntoView({ block: "start", behavior: "auto" });
  }
}
onBeforeRouteUpdate((to, from) => {
  autoAdvance.cancel();
  if (to.params.taskId !== from.params.taskId) return f.allowLeave();
  if (to.query.q !== from.query.q && !f.readOnly.value && question.value) void f.queueSave(question.value.paperItemId);
  return true;
});
onBeforeRouteLeave(() => { autoAdvance.cancel(); });
function inspect() {
  if (f.readOnly.value || !f.allAnswered.value) return;
  autoAdvance.cancel();
  review.value = true;
}
function revisit(item: string) { review.value = false; void choose(item); }
function cancelWhenHidden() { if (document.visibilityState !== "visible") autoAdvance.cancel(); }
const cancelWhenBlurred = () => autoAdvance.cancel();
watch(band, (value) => { if (value !== "phone") closeSheet(); });
watch(sheetOpen, (open) => {
  if (typeof document === "undefined") return;
  document.body.classList.toggle("qj-student-sheet-open", open && band.value === "phone");
});
onMounted(() => {
  window.addEventListener("keydown", onSheetKey);
  window.addEventListener("blur", cancelWhenBlurred); document.addEventListener("visibilitychange", cancelWhenHidden);
  if (heading.value && typeof ResizeObserver !== "undefined") {
    headingObserver = new ResizeObserver(records => { questionOffset.value = Math.ceil(records[0]?.contentRect.height ?? 116) + 104; });
    headingObserver.observe(heading.value);
  }
});
onScopeDispose(() => {
  autoAdvance.dispose(); headingObserver?.disconnect();
  window.removeEventListener("keydown", onSheetKey);
  window.removeEventListener("blur", cancelWhenBlurred); document.removeEventListener("visibilitychange", cancelWhenHidden);
  document.body.classList.remove("qj-student-sheet-open");
});
</script>

<template>
  <section class="real-student-answer" :style="{ '--student-question-offset': `${questionOffset}px` }">
    <header ref="heading" class="student-answer-header">
      <div class="student-heading-copy">
        <router-link to="/live/student/tasks">← 我的试卷</router-link>
        <h1 :title="f.view.value?.title">{{ f.view.value?.title ?? '正在读取试卷' }}</h1>
        <p v-if="f.questions.value.length" class="student-progress" data-testid="student-answer-progress">
          已答 <strong>{{ completedCount }} / {{ f.questions.value.length }}</strong> 题
          <span>单选、判断首次作答后自动前进。点答题卡可切题，答完全部题目后可交卷。</span>
        </p>
      </div>
      <p v-if="band === 'phone' && f.questions.value.length" class="student-progress-compact">{{ completedCount }}/{{ cards.length }}</p>
      <div class="student-timer" role="timer" aria-label="剩余作答时间"><span>剩余时间</span><strong>{{ countdown }}</strong></div>
      <button v-show="band === 'phone' && f.questions.value.length" type="button" class="student-sheet-toggle" data-testid="student-answer-sheet-toggle" :aria-expanded="sheetOpen" @click="sheetOpen = true">答题卡 {{ completedCount }}/{{ cards.length }}</button>
    </header>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false"><el-button @click="f.checkResult">核对服务器状态</el-button></el-alert>
    <el-alert v-if="f.notice.value" :title="f.notice.value" type="warning" :closable="false" />
    <el-alert v-if="f.pendingSubmit.value" title="原交卷结果待确认，当前不能继续修改答案。" type="warning" :closable="false"><el-button @click="f.checkResult">核对提交回执</el-button><el-button @click="f.retrySubmit" :disabled="f.submitting.value">重试原交卷</el-button></el-alert>
    <template v-if="f.view.value && f.view.value.answerStatus !== 'submitted'">
      <el-alert v-if="f.view.value.readOnly || f.remaining.value === 0" :title="f.view.value.autoSubmitPending ? '时间已到，服务器正在收卷；收到正式回执前不显示提交成功。' : f.view.value.taskStatus === 'closed' ? '老师已提前结束任务，已保存草稿只读，尚未提交。' : '当前作答只读，请核对任务状态。'" type="warning" :closable="false"><el-button @click="f.checkResult">核对状态与回执</el-button></el-alert>
      <p v-if="f.view.value.effectiveDeadlineAt" class="student-deadline">有效截止 {{ formatBeijing(f.view.value.effectiveDeadlineAt) }}</p>
    </template>
    <el-alert v-if="problemCards.length" class="student-save-problems" title="以下题目的保存需要处理，答案仍保留在本页。" type="warning" :closable="false"><el-button v-for="card in problemCards" :key="card.question.paperItemId" link type="warning" @click="choose(card.question.paperItemId)">第{{ card.question.order }}题 · {{ saveStateLabels[card.save] }}</el-button></el-alert>
    <el-skeleton v-if="f.loading.value && !f.view.value" :rows="8" animated />
    <div v-if="question && entry" class="student-answer-grid">
      <div class="student-answer-sidebar" :class="{ 'is-sheet': band === 'phone', 'is-open': band === 'phone' && sheetOpen }" :role="band === 'phone' && sheetOpen ? 'dialog' : undefined" :aria-modal="band === 'phone' && sheetOpen ? true : undefined" :aria-label="band === 'phone' && sheetOpen ? '答题卡' : undefined" data-testid="student-answer-sheet" @click.self="closeSheet">
        <aside class="student-question-nav" aria-label="答题卡">
          <div class="question-nav-heading"><h2>答题卡</h2><span>{{ completedCount }} / {{ cards.length }} 已答</span><button v-if="band === 'phone'" type="button" class="student-sheet-close" @click="closeSheet">关闭</button></div>
          <div class="student-question-scroll" data-testid="student-question-scroll" role="region" aria-label="题号列表" tabindex="0">
            <div class="student-question-buttons"><button v-for="card in cards" :key="card.question.paperItemId" type="button" :data-testid="`student-question-${card.question.order}`" :data-answer-status="card.progress" :data-save-state="card.save" :aria-label="card.label" :title="card.label" :aria-current="card.current ? 'step' : undefined" :class="[card.progress, { current: card.current, unsaved: ['dirty', 'saving'].includes(card.save), 'save-problem': ['error', 'unknown', 'conflict'].includes(card.save) }]" :disabled="f.submitting.value || f.preparing.value" @click="choose(card.question.paperItemId)"><span class="question-number">{{ card.question.order }}<span v-if="card.progress === 'complete'" class="question-check" aria-hidden="true">✓</span></span><small>{{ progressLabels[card.progress] }}</small><span v-if="['dirty', 'saving', 'error', 'unknown', 'conflict'].includes(card.save)" class="question-save-indicator" aria-hidden="true">{{ ['error', 'unknown', 'conflict'].includes(card.save) ? '!' : '·' }}</span></button></div>
          </div>
          <div class="question-nav-legend"><span><i class="legend-empty" />未答</span><span><i class="legend-partial" />未完成</span><span><i class="legend-complete" />已答 ✓</span></div><p>粗边框为当前题；圆点表示保存中，叹号表示保存需处理。</p>
        </aside>
        <div v-if="band !== 'phone' && f.allAnswered.value" class="student-review-region" data-testid="student-review-region" role="group" aria-label="交卷操作">
          <el-button class="student-review-action" type="primary" size="large" :disabled="f.readOnly.value"
            :loading="f.submitting.value || f.preparing.value" @click="inspect">检查并交卷</el-button>
        </div>
      </div>
      <div ref="questionPanel" class="student-question-panel" tabindex="-1" role="region" :aria-label="`第${question.order}题作答区`">
        <el-card shadow="never" class="student-question" data-testid="student-current-question" :data-question-order="question.order">
          <div class="student-question-meta">第{{ index + 1 }}题 · {{ questionLabels[question.questionType] }} · {{ question.score }}分</div>
          <BlocksView :blocks="question.stem" />
          <StudentAnswerInput :question="question" :model-value="entry.value" :disabled="f.readOnly.value || !!entry.conflict" @update:model-value="updateAnswer" />
          <p v-if="isLast && ['single', 'judge'].includes(question.questionType) && f.allAnswered.value" class="student-last-notice" role="status">已到最后一题，可以回看检查，再确认交卷。</p>
          <div v-if="entry.conflict" class="answer-conflict" role="alert"><h3>这道题在另一个页面发生了修改</h3><p>当前页面：{{ JSON.stringify(entry.value) }}</p><p>服务器：{{ JSON.stringify(entry.conflict.answerContent) }}</p><el-button :disabled="f.readOnly.value" @click="f.resolveConflict(question.paperItemId, 'server')">采用服务器答案</el-button><el-button :disabled="f.readOnly.value" @click="f.resolveConflict(question.paperItemId, 'mine')">确认保存本页答案</el-button></div>
          <el-alert v-else-if="entry.error || entry.unknown && !entry.saving" :title="entry.error || '保存结果待核对'" type="warning" :closable="false"><el-button :disabled="f.saving.value || f.readOnly.value" @click="f.retrySave(question.paperItemId)">核对并重试保存</el-button><el-button @click="f.load">只核对服务器</el-button></el-alert>
        </el-card>
      </div>
    </div>
    <footer class="student-answer-bar">
      <div class="student-answer-bar-inner">
        <span class="student-save-status" role="status">{{ f.saveLabel.value }}<small v-if="f.unsavedCount.value">还有{{ f.unsavedCount.value }}题待保存</small></span>
        <div class="student-answer-bar-actions">
          <el-button v-if="f.canSaveRecovered.value" :disabled="f.saving.value" @click="f.saveRecoveredAnswers">保存恢复的答案</el-button>
          <el-button v-if="band === 'phone' && f.allAnswered.value" class="student-phone-submit" type="primary" :disabled="f.readOnly.value" :loading="f.submitting.value || f.preparing.value" @click="inspect">检查并交卷</el-button>
        </div>
      </div>
    </footer>
    <el-dialog :model-value="f.decision.visible.value" title="还有未保存的答案" width="520px" :close-on-click-modal="false" :show-close="false" :close-on-press-escape="false"><p>离开不会暂停计时。尚未保存的答案仅留在本页面；原交卷结果待确认时，离开后仍须核对回执。</p><template #footer><el-button @click="f.decision.settle('cancel')">取消</el-button><el-button @click="f.decision.settle('discard')">放弃未保存并离开</el-button><el-button type="primary" @click="f.decision.settle('save')">保存后离开</el-button></template></el-dialog>
    <el-dialog v-model="review" title="交卷检查" width="560px" :close-on-click-modal="false" @open="autoAdvance.cancel">
      <p>已完整作答{{ completedCount }}题。</p>
      <el-alert v-if="problemCards.length" title="还有答案需要处理，尚未交卷。" type="warning" :closable="false">
        <el-button v-for="card in problemCards" :key="card.question.paperItemId" link type="warning"
          @click="revisit(card.question.paperItemId)">处理第{{ card.question.order }}题 · {{ saveStateLabels[card.save] }}</el-button>
      </el-alert>
      <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" />
      <p v-if="f.unsavedCount.value">还有{{ f.unsavedCount.value }}题待保存。确认交卷时会先等待保存成功。</p>
      <p>确认后不能修改答案。</p>
      <template #footer>
        <el-button :disabled="f.submitting.value || f.preparing.value" @click="review = false">返回检查</el-button>
        <el-button type="primary" :disabled="f.readOnly.value || !f.allAnswered.value"
          :loading="f.submitting.value || f.preparing.value" @click="f.submit">确认交卷</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.real-student-answer{max-width:1440px;margin:auto;padding-bottom:106px;min-width:0}.student-answer-header{display:flex;justify-content:space-between;gap:24px;align-items:center;margin-bottom:20px;position:sticky;top:72px;z-index:12;background:#f5f7f9;padding:12px 0;border-bottom:1px solid #e1e9e7}.student-heading-copy{min-width:0}.student-answer-header a{color:var(--el-color-primary);font-size:13px}h1{font-size:24px;line-height:1.4;margin:8px 0;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.student-progress{margin:0;color:#526e68;font-size:13px;line-height:1.8}.student-progress strong{color:#0f766e}.student-progress>span{font-size:12px;color:#71878f;margin-left:16px}.student-timer{display:grid;gap:6px;text-align:right;white-space:nowrap;flex-shrink:0}.student-timer span{color:#71878f;font-size:12px}.student-timer strong{font-size:27px;font-variant-numeric:tabular-nums;color:#315c57}.student-answer-grid{display:grid;grid-template-columns:232px minmax(0,1fr);gap:24px}
.student-answer-sidebar {
  position: sticky;
  top: var(--student-question-offset);
  align-self: start;
  display: flex;
  flex-direction: column;
  max-height: max(128px, calc(100dvh - var(--student-question-offset) - 104px));
}
.student-question-nav { display: flex; flex-direction: column; background: white; border: 1px solid #e0e7eb; border-radius: 8px; padding: 16px; min-height: 0; }
.student-question-nav > :not(.student-question-scroll) { flex: none; }
.student-question-scroll { min-height: 56px; margin: -2px; padding: 2px; overflow: auto; overscroll-behavior: contain; }
.student-question-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.student-review-region { margin-top: 24px; padding-top: 12px; border-top: 1px solid #dfe8e6; flex: none; }
.student-review-action { width: 100%; min-height: 48px; font-size: 16px; font-weight: 600; }
@media (max-height: 680px) {
  .student-answer-sidebar { position: static; max-height: none; }
  .student-question-scroll { max-height: 40dvh; }
}
.question-nav-heading{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;gap:8px}.question-nav-heading h2{font-size:16px;margin:0}.question-nav-heading>span{color:#71878f;font-size:12px;white-space:nowrap}.student-question-buttons{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.student-question-buttons button{position:relative;min-height:56px;background:#f6f7f7;border:1px solid #dbe5e4;border-radius:5px;color:#718187;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:5px 2px;cursor:pointer}.question-number{font-size:14px;font-weight:600;line-height:1.4}.question-check{font-size:10px;margin-left:1px}.student-question-buttons small{font-size:10px;line-height:1.2}.student-question-buttons button.complete{background:#e8f2f0;color:#0f766e;border-color:#c3ddd5}.student-question-buttons button.partial{background:#fff7e8;color:#98631f;border-color:#ecd5aa}.student-question-buttons button.current{border:2px solid #0f766e;box-shadow:0 0 0 2px #0f766e17}.student-question-buttons button:focus-visible{outline:2px solid #0f766e;outline-offset:2px}.question-save-indicator{position:absolute;right:3px;top:0;color:#ae7522;font-weight:800;font-size:20px;line-height:1}.student-question-buttons button.save-problem .question-save-indicator{font-size:11px;top:3px;width:13px;height:13px;border-radius:50%;background:#a75227;color:white;display:grid;place-items:center}.question-nav-legend{display:flex;gap:10px;flex-wrap:wrap;font-size:11px;color:#71878f;margin:18px 0 8px}.question-nav-legend span{display:flex;align-items:center;gap:4px}.question-nav-legend i{display:inline-block;width:9px;height:9px;border-radius:2px;border:1px solid #dbe5e4;background:#f6f7f7}.question-nav-legend .legend-partial{background:#fff7e8;border-color:#ecd5aa}.question-nav-legend .legend-complete{background:#e8f2f0;border-color:#c3ddd5}.student-question-nav p,.student-deadline{font-size:12px;color:#71878f;line-height:1.8}.student-question-nav p{margin:0}.student-deadline{margin:-6px 0 16px}.student-question-panel{min-width:0;scroll-margin-top:var(--student-question-offset)}.student-question{min-width:0}.student-question-meta{color:#71878f;font-size:12px;margin-bottom:20px}.student-last-notice{margin-top:24px;background:#edf7f3;border-radius:5px;padding:12px;color:#315c57;font-size:13px}.answer-conflict{margin-top:20px;padding:16px;background:#fff8e9;overflow-wrap:anywhere}.student-answer-bar{position:fixed;bottom:0;left:0;right:0;background:white;border-top:1px solid #e0e7eb;z-index:16;padding:14px 32px}.student-answer-bar-inner{max-width:1440px;margin:auto;display:flex;justify-content:space-between;align-items:center;gap:20px}.student-answer-bar-actions{display:contents}.student-save-status{font-size:12px;color:#61777c;line-height:1.6;display:flex;flex-direction:column;min-width:0}.student-save-status>small{font-size:11px;color:#8e712d}.real-student-answer>.el-alert{margin-bottom:16px}.student-save-problems .el-button{margin-right:12px}@media(max-width:1280px){.student-progress>span{display:block;margin-left:0}.student-answer-grid{grid-template-columns:216px minmax(0,1fr);gap:20px}.student-answer-bar{padding-left:24px;padding-right:24px}}
</style>
<style scoped>
.student-progress-compact,
.student-sheet-toggle,
.student-sheet-close { display: none; }
@media (max-width: 767px) {
  :global(body.qj-student .real-student-answer){ padding-bottom: calc(140px + env(safe-area-inset-bottom)); }
  :global(body.qj-student .student-answer-header){
    top: var(--student-topbar-height, 56px);
    margin-top: -12px;
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
    padding: 4px 0;
    min-height: 44px;
    min-width: 0;
  }
  :global(body.qj-student .student-heading-copy){ flex: 1 1 auto; min-width: 0; }
  :global(body.qj-student .student-answer-header a),
  :global(body.qj-student .student-progress){ display: none; }
  :global(body.qj-student .student-answer-header h1){
    margin: 0;
    font-size: 14px;
    line-height: 1.3;
    display: block;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    -webkit-line-clamp: unset;
  }
  :global(body.qj-student .student-progress-compact){
    display: block;
    flex: none;
    margin: 0;
    color: #0f766e;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
  }
  :global(body.qj-student .student-timer){ gap: 0; }
  :global(body.qj-student .student-timer span){ display: none; }
  :global(body.qj-student .student-timer strong){ font-size: 15px; }
  :global(body.qj-student .student-sheet-toggle){
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    min-height: 44px;
    padding: 0 10px;
    border: 1px solid #c3ddd5;
    border-radius: 6px;
    background: #e8f2f0;
    color: #0f766e;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
  }
  :global(body.qj-student .student-answer-grid){ grid-template-columns: minmax(0, 1fr); }
  :global(body.qj-student .student-question-panel){ order: 1; }
  :global(body.qj-student .student-answer-sidebar.is-sheet){
    display: none;
    position: static;
    max-height: none;
  }
  :global(body.qj-student .student-answer-sidebar.is-sheet.is-open){
    display: flex;
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    left: 0;
    width: 100%;
    height: 100dvh;
    max-height: none;
    align-self: stretch;
    justify-self: stretch;
    z-index: 40;
    margin: 0;
    padding: 12px 12px calc(12px + env(safe-area-inset-bottom));
    background: #17323973;
    box-sizing: border-box;
    justify-content: center;
    align-items: flex-end;
  }
  :global(body.qj-student .student-answer-sidebar.is-open .student-question-nav){
    width: min(100%, 420px);
    max-height: min(78dvh, 640px);
    overflow: auto;
  }
  :global(body.qj-student .student-sheet-close){
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 44px;
    min-height: 44px;
    margin-left: auto;
    border: 1px solid #dbe5e4;
    border-radius: 6px;
    background: #fff;
    color: #28484c;
  }
  :global(body.qj-student .student-answer-bar){
    padding: 8px 12px calc(12px + env(safe-area-inset-bottom));
  }
  :global(body.qj-student .student-answer-bar-actions){
    display: flex;
    flex: none;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  :global(body.qj-student .student-phone-submit){ min-height: 44px; }
  :global(body.qj-student .student-question-panel){ padding-bottom: 8px; }
}
@media (min-width: 768px) and (max-width: 1023px) {
  :global(body.qj-student .student-answer-grid){
    grid-template-columns: 188px minmax(0, 1fr);
    gap: 12px;
  }
  :global(body.qj-student .student-question-nav){ padding: 10px; }
  :global(body.qj-student .student-question-buttons){ grid-template-columns: repeat(3, minmax(0, 1fr)); }
  :global(body.qj-student .student-answer-header){ gap: 12px; min-width: 0; }
  :global(body.qj-student .student-answer-bar){ padding-left: 20px; padding-right: 20px; }
}
</style>
