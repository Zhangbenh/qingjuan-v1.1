<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import { useRoute } from "vue-router";
import { CircleCheckFilled } from "@element-plus/icons-vue";
import { formatHundredScore } from "../analytics/model";
import { formatBeijing } from "../tasks/timing";
import StudentReviewKnowledge from "./StudentReviewKnowledge.vue";
import StudentWrongAnswers from "./StudentWrongAnswers.vue";
import { buildReviewDirectory } from "./review-groups";
import { useStudentTask } from "./task-flow";

const id = String(useRoute().params.taskId);
const { receiptReview, error, loading, load } = useStudentTask(id, true);
const receipt = computed(() => receiptReview.value?.receipt);
const result = computed(() => receiptReview.value?.result);
const review = computed(() => receiptReview.value?.review ?? null);
const reviewDirectory = computed(() => buildReviewDirectory(review.value ?? []));
const reviewGroups = computed(() => reviewDirectory.value.flatMap(unit => unit.lessons.flatMap(lesson => lesson.groups)));
const reviewLayout = ref<HTMLElement | null>(null);
const activeQuestion = shallowRef<HTMLElement | null>(null);
let jumpPosition: number | undefined;

watch([reviewLayout, reviewGroups], ([element], _, onCleanup) => {
  if (!element) return;
  const layout = element;
  const questions = [...layout.querySelectorAll<HTMLElement>("[data-review-group]")];
  let frame = 0;
  jumpPosition = undefined;

  function update() {
    const offset = parseFloat(getComputedStyle(layout).getPropertyValue("--review-scroll-top"));
    if (jumpPosition === window.scrollY) return;
    jumpPosition = undefined;

    const documentHeight = document.documentElement.scrollHeight;
    if (window.scrollY > 0 && window.scrollY + window.innerHeight >= documentHeight - 2) {
      activeQuestion.value = questions.at(-1) ?? null;
      return;
    }
    let current: HTMLElement | null = null;
    for (const question of questions) {
      if (question.getBoundingClientRect().top > offset + 2) break;
      current = question;
    }
    activeQuestion.value = current;
  }

  function queueUpdate() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      update();
    });
  }

  const resize = new ResizeObserver(queueUpdate);
  resize.observe(layout);
  window.addEventListener("scroll", queueUpdate, { passive: true });
  window.addEventListener("resize", queueUpdate);
  update();
  onCleanup(() => {
    resize.disconnect();
    window.removeEventListener("scroll", queueUpdate);
    window.removeEventListener("resize", queueUpdate);
    cancelAnimationFrame(frame);
  });
}, { flush: "post" });

async function jumpToQuestion(anchor: string) {
  const question = document.getElementById(anchor);
  if (!question || !reviewLayout.value?.contains(question)) return;
  activeQuestion.value = question;
  await nextTick();
  question.focus({ preventScroll: true });
  question.scrollIntoView({ behavior: "instant", block: "start" });
  jumpPosition = window.scrollY;
}

const rawScore = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const submissionLabels = {
  student: "本人主动交卷",
  timeout: "到时由系统自动交卷",
  teacher_close: "教师结束后由系统自动交卷",
};
</script>

<template>
  <section class="student-receipt">
    <el-alert v-if="error" :title="error" type="warning" :closable="false">
      <el-button @click="load">重新核对回执</el-button>
    </el-alert>
    <el-skeleton v-if="loading && !receipt" :rows="2" animated />
    <header v-if="receipt" class="receipt-bar" data-testid="live-student-receipt">
      <div class="receipt-heading">
        <el-icon class="receipt-check" aria-hidden="true"><CircleCheckFilled /></el-icon>
        <div>
          <p>试卷已提交</p>
          <h1>{{ receipt.title }}</h1>
        </div>
      </div>
      <dl class="receipt-meta">
        <dt>提交方式</dt>
        <dd>{{ receipt.submissionSource ? submissionLabels[receipt.submissionSource] : '历史提交' }}</dd>
        <dt>提交时间</dt><dd>{{ formatBeijing(receipt.submittedAt) }}</dd>
        <dt>提交编号</dt><dd>{{ receipt.taskStudentId }}</dd>
      </dl>
      <section class="receipt-score" aria-labelledby="student-receipt-score-heading" aria-live="polite">
        <div class="score-heading">
          <h2 id="student-receipt-score-heading">本次成绩</h2>
          <span v-if="result?.status === 'graded'">百分制</span>
        </div>
        <template v-if="result?.status === 'graded'">
          <p class="score-value" data-testid="student-receipt-percent">{{ formatHundredScore(result.totalScore, result.fullScore) }}</p>
          <p class="score-detail" data-testid="student-receipt-raw">原卷得分 {{ rawScore.format(result.totalScore) }} / {{ rawScore.format(result.fullScore) }}</p>
        </template>
        <template v-else>
          <p class="score-pending">阅卷中</p>
          <p class="score-detail">整份试卷阅完后，这里会显示成绩和错题。</p>
        </template>
      </section>
      <router-link to="/live/student/tasks"><el-button>返回我的试卷</el-button></router-link>
    </header>
    <div v-if="review !== null" ref="reviewLayout" class="review-layout" data-testid="student-review-layout">
      <StudentReviewKnowledge :units="reviewDirectory" :active-group="activeQuestion?.dataset.reviewGroup"
        :active-question="activeQuestion?.id" class="review-knowledge-panel"
        @navigate="jumpToQuestion" />
      <StudentWrongAnswers :groups="reviewGroups" :question-count="review.length" />
    </div>
    <div v-if="!receipt" class="receipt-actions">
      <router-link to="/live/student/tasks"><el-button type="primary">返回我的试卷</el-button></router-link>
      <router-link :to="`/live/student/tasks/${id}`"><el-button>返回任务核对状态</el-button></router-link>
    </div>
  </section>
</template>

<style scoped>
.student-receipt { max-width: 1440px; margin: 16px auto; }
.receipt-bar {
  display: grid; align-items: center; gap: 12px 24px;
  grid-template-columns: minmax(0, 1fr) minmax(0, .85fr) minmax(190px, .6fr) auto;
  padding: 14px 20px; background: #fff; border: 1px solid #dbe6e3; border-radius: 8px;
}
.receipt-heading { display: flex; align-items: center; gap: 12px; min-width: 0; }
.receipt-check { flex: none; color: #23866a; font-size: 30px; }
.receipt-heading p { margin: 0 0 4px; color: #4c6c65; font-size: 13px; }
.receipt-heading h1 { margin: 0; color: #284b46; font-size: 20px; line-height: 1.4; overflow-wrap: anywhere; }
.receipt-meta { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 9px; margin: 0; font-size: 12px; }
.receipt-meta dt { color: #5b7176; }
.receipt-meta dd { margin: 0; color: #35515a; overflow-wrap: anywhere; }
.receipt-score { padding: 8px 12px; background: #eff7f4; border-radius: 6px; }
.score-heading { display: flex; align-items: baseline; gap: 12px; }
.score-heading h2 { margin: 0; color: #284b46; font-size: 13px; }
.score-heading span { color: #56746e; font-size: 12px; }
.score-value { margin: 2px 0; color: #0e7468; font-size: 28px; font-weight: 700; line-height: 1.15; font-variant-numeric: tabular-nums; }
.score-pending { margin: 4px 0 2px; color: #39655d; font-size: 17px; font-weight: 600; }
.score-detail { margin: 0; color: #4c6c65; font-size: 12px; }
.review-layout {
  --review-scroll-top: 90px;
  display: grid; grid-template-columns: clamp(220px, 23%, 285px) minmax(0, 1fr);
  gap: 18px; align-items: start; margin-top: 20px;
}
.review-knowledge-panel {
  position: sticky;
  top: var(--review-scroll-top);
  max-height: calc(100dvh - var(--review-scroll-top) - 12px);
}
.receipt-actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 16px; }
@media (max-width: 1050px) {
  .receipt-bar { grid-template-columns: minmax(0, 1fr) minmax(190px, .6fr); }
  .receipt-meta { grid-row: 2; }
}
@media (max-width: 850px) {
  .review-layout { grid-template-columns: minmax(0, 1fr); }
  .review-knowledge-panel { position: static; max-height: none; }
}
@media (max-width: 580px) {
  .receipt-bar { grid-template-columns: minmax(0, 1fr); padding: 12px; }
  .receipt-meta { grid-row: auto; }
}
@media (max-width: 1023px) {
  :global(body.qj-student .receipt-bar > *){ min-width: 0; }
  :global(body.qj-student .receipt-bar .el-button){ min-height: 44px; }
  :global(body.qj-student .review-layout){ min-width: 0; }
}
@media (max-width: 767px) {
  :global(body.qj-student .review-layout){ --review-scroll-top: 64px; }
  :global(body.qj-student .receipt-bar){ grid-template-columns: minmax(0, 1fr); padding: 12px; }
  :global(body.qj-student .receipt-meta){ grid-row: auto; }
  :global(body.qj-student .receipt-bar .el-button){ width: 100%; }
}
</style>
