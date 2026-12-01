<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import {
  ArrowLeft,
  ArrowRight,
  CircleCheck,
  Clock,
  Warning,
  DocumentChecked,
} from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useSession } from "../../app/session";
import {
  isAnswered,
  questionLabels,
  blankAnswer,
  type Answer,
} from "../../domain/types";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import AnswerInput from "../../shared/components/AnswerInput.vue";
import { useAnswerSession, formatStudentTime, isComplete } from "./flows";

const router = useRouter();
const route = useRoute();
const session = useSession();
const taskId = computed(() => String(route.params.taskId));
// Each mounted answer workspace is bound to the identity that entered it.
const enteredStudentId = session.identity?.studentId ?? "";
const studentId = computed(() => enteredStudentId);
const flow = useAnswerSession(taskId, studentId);
const {
  task,
  answers,
  loading,
  error,
  saveError,
  saving,
  submitting,
  dirty,
  savedAt,
  submitted,
  closed,
  readOnly,
  answeredCount,
  unanswered,
  saveLabel,
} = flow;
const reviewOpen = ref(false);
const checking = ref(false);
const index = computed(() => {
  const found =
    task.value?.questions.findIndex((q) => q.id === route.query.q) ?? -1;
  return found < 0 ? 0 : found;
});
const question = computed(() => task.value?.questions[index.value]);
const progress = computed(() =>
  task.value?.questions.length
    ? Math.round((answeredCount.value / task.value.questions.length) * 100)
    : 0,
);
const currentAnswer = computed(() =>
  question.value
    ? (answers.value[question.value.id] ?? blankAnswer(question.value))
    : "",
);

watch(
  [task, loading],
  () => {
    if (loading.value || !task.value) return;
    if (submitted.value) {
      void router.replace(`/demo/student/tasks/${taskId.value}/receipt`);
      return;
    }
    if (
      task.value.questions.length &&
      !task.value.questions.some((q) => q.id === route.query.q)
    ) {
      void router.replace({
        query: { ...route.query, q: task.value.questions[0]!.id },
      });
    }
  },
  { immediate: true },
);

function update(value: Answer) {
  if (question.value) flow.updateAnswer(question.value.id, value);
}
async function chooseQuestion(questionId: string) {
  if (questionId === question.value?.id || checking.value || submitting.value)
    return;
  if (!closed.value && !(await flow.flush())) {
    ElMessage.error("答案尚未保存，请先重试。");
    return;
  }
  await router.replace({ query: { ...route.query, q: questionId } });
}
async function openReview() {
  checking.value = true;
  try {
    if (await flow.flush()) reviewOpen.value = true;
    else ElMessage.error("请先保存答案，再检查并交卷。");
  } finally {
    checking.value = false;
  }
}
async function confirmSubmit() {
  const result = await flow.submit();
  if (result) {
    reviewOpen.value = false;
    ElMessage.success("已提交至本机演示");
    await router.replace(`/demo/student/tasks/${taskId.value}/receipt`);
  }
}
async function reviewQuestion(questionId: string) {
  reviewOpen.value = false;
  await chooseQuestion(questionId);
}
async function retrySave() {
  if (await flow.flush()) ElMessage.success("已保存至本机演示");
}
async function allowLeave() {
  if (!dirty.value && !saving.value) return true;
  if (await flow.flush()) return true;
  try {
    await ElMessageBox.confirm(
      "当前答案尚未保存。离开会丢失最近未保存的修改，此前已保存的草稿会保留。",
      "答案尚未保存",
      {
        confirmButtonText: "仍然离开",
        cancelButtonText: "留在此页",
        type: "warning",
        closeOnClickModal: false,
      },
    );
    return true;
  } catch {
    return false;
  }
}
onBeforeRouteLeave(allowLeave);
onBeforeRouteUpdate(async (to, from) => {
  if (to.params.taskId !== from.params.taskId) return allowLeave();
  if (to.query.q !== from.query.q && !closed.value) return flow.flush();
  return true;
});
</script>

<template>
  <div class="answer-page" v-loading="loading">
    <div v-if="error" class="answer-error panel">
      <el-result icon="warning" title="暂时无法打开试卷" :sub-title="error"
        ><template #extra
          ><el-button @click="router.push('/demo/student/tasks')"
            >返回我的试卷</el-button
          ><el-button type="primary" @click="flow.load"
            >重试</el-button
          ></template
        ></el-result
      >
    </div>
    <template v-if="task && !error">
      <header class="answer-header">
        <div class="answer-title">
          <el-button
            link
            aria-label="返回我的试卷"
            @click="router.push('/demo/student/tasks')"
            ><el-icon :size="20"><ArrowLeft /></el-icon
          ></el-button>
          <div>
            <div class="eyebrow">正在作答 · 本地演示</div>
            <h1>{{ task.title }}</h1>
          </div>
        </div>
        <div class="answer-header-meta">
          <span>{{ task.questions.length }} 道题</span
          ><span>满分 {{ task.fullScore }} 分</span
          ><el-tag v-if="closed" type="info">任务已结束</el-tag
          ><el-tag v-else type="success" effect="plain">答题中</el-tag>
        </div>
      </header>
      <el-alert
        v-if="closed"
        title="任务已结束，答案不能继续修改或提交。此前保存但未提交的草稿仍保留在本机。"
        type="warning"
        show-icon
        :closable="false"
        class="closed-alert"
      />
      <div class="answer-workspace">
        <aside class="answer-navigation panel">
          <div class="nav-title">
            <h2>答题进度</h2>
            <span
              ><strong>{{ answeredCount }}</strong> /
              {{ task.questions.length }}</span
            >
          </div>
          <el-progress
            :percentage="progress"
            :show-text="false"
            :stroke-width="5"
            color="#0f766e"
          />
          <div class="question-grid">
            <button
              v-for="(q, qi) in task.questions"
              :key="q.id"
              :class="[
                'question-number',
                {
                  current: q.id === question?.id,
                  answered: isComplete(q, answers[q.id]),
                  partial:
                    isAnswered(answers[q.id]) && !isComplete(q, answers[q.id]),
                },
              ]"
              :aria-label="`第${qi + 1}题${isComplete(q, answers[q.id]) ? '，已答' : isAnswered(answers[q.id]) ? '，部分作答' : '，未答'}`"
              :aria-current="q.id === question?.id ? 'step' : undefined"
              :data-testid="`question-nav-${qi + 1}`"
              @click="chooseQuestion(q.id)"
            >
              {{ qi + 1
              }}<span
                v-if="isAnswered(answers[q.id])"
                class="answered-dot"
              ></span>
            </button>
          </div>
          <div class="nav-legend">
            <span><i class="legend-box answered"></i>已答</span
            ><span><i class="legend-box"></i>未答</span
            ><span><i class="legend-box current"></i>当前题</span>
          </div>
          <div class="nav-bottom">
            <el-icon><Clock /></el-icon>
            <p>答案会自动保存。<br />请在交卷前检查未答题目。</p>
          </div>
        </aside>
        <section
          class="answer-main panel"
          v-if="question"
          :data-testid="`answer-question-${index + 1}`"
        >
          <div class="question-heading">
            <div>
              <span class="question-order">第 {{ index + 1 }} 题</span
              ><el-tag effect="plain" type="info" size="small">{{
                questionLabels[question.type]
              }}</el-tag
              ><span class="question-points">{{ question.score }} 分</span>
            </div>
            <span
              class="question-completion"
              :class="{ complete: isComplete(question, currentAnswer) }"
              ><el-icon v-if="isComplete(question, currentAnswer)"
                ><CircleCheck /></el-icon
              >{{
                isComplete(question, currentAnswer)
                  ? "已作答"
                  : isAnswered(currentAnswer)
                    ? "部分作答"
                    : "未作答"
              }}</span
            >
          </div>
          <div class="question-body">
            <QuestionContent :question="question" hide-type />
            <div class="answer-input-area">
              <div class="input-label">
                {{
                  question.type === "multiple"
                    ? "选择所有符合题意的选项"
                    : question.type === "single" || question.type === "judge"
                      ? "选择一个答案"
                      : "填写你的答案"
                }}
              </div>
              <AnswerInput
                :key="question.id"
                :question="question"
                :model-value="currentAnswer"
                :disabled="readOnly"
                @update:model-value="update"
              />
            </div>
          </div>
          <div class="question-switch">
            <el-button
              :disabled="index === 0 || submitting"
              @click="chooseQuestion(task.questions[index - 1]!.id)"
              ><el-icon><ArrowLeft /></el-icon>上一题</el-button
            ><span class="muted"
              >{{ index + 1 }} / {{ task.questions.length }}</span
            ><el-button
              v-if="index < task.questions.length - 1"
              :disabled="submitting"
              @click="chooseQuestion(task.questions[index + 1]!.id)"
              >下一题<el-icon><ArrowRight /></el-icon></el-button
            ><el-button
              v-else
              type="primary"
              plain
              :disabled="closed"
              :loading="checking"
              @click="openReview"
              >检查并交卷</el-button
            >
          </div>
        </section>
        <section v-else-if="!loading" class="panel empty-question">
          <el-empty description="这份试卷还没有题目" />
        </section>
      </div>
      <footer class="answer-save-bar panel">
        <div
          class="save-feedback"
          :class="{ failed: !!saveError, pending: dirty || saving }"
        >
          <el-icon :size="17"
            ><Warning v-if="saveError" /><Clock
              v-else-if="dirty || saving" /><CircleCheck v-else
          /></el-icon>
          <div>
            <strong
              role="status"
              aria-live="polite"
              data-testid="student-save-status"
              >{{ saveLabel }}</strong
            ><span v-if="savedAt && !saveError"
              >最近保存 {{ formatStudentTime(savedAt) }}</span
            ><span v-else-if="saveError" class="error-detail">{{
              saveError
            }}</span
            ><span v-else>仅保存在当前浏览器，不会同步到其他电脑</span>
          </div>
          <el-button
            v-if="saveError && !closed"
            link
            type="danger"
            :loading="saving"
            @click="retrySave"
            >重新保存</el-button
          >
        </div>
        <el-button
          type="primary"
          size="large"
          :disabled="closed || !question"
          :loading="checking || submitting"
          @click="openReview"
          data-testid="review-submit"
          ><el-icon><DocumentChecked /></el-icon>检查并交卷</el-button
        >
      </footer>
    </template>
    <el-dialog
      v-model="reviewOpen"
      title="交卷前检查"
      width="620px"
      :close-on-click-modal="false"
      :close-on-press-escape="!submitting"
      :show-close="!submitting"
    >
      <div class="review-intro">
        <div class="review-number">
          {{ answeredCount }}<small> / {{ task?.questions.length }}</small>
        </div>
        <div>
          <h3>
            {{
              unanswered.length
                ? `还有 ${unanswered.length} 道题未完成`
                : "所有题目均已作答"
            }}
          </h3>
          <p>提交后不能修改答案，请确认已完成检查。</p>
        </div>
      </div>
      <div v-if="unanswered.length" class="unanswered-section">
        <span>未完成题目包含空白答案或未填齐的填空题，点击题号返回补答</span>
        <div class="review-question-grid">
          <button
            v-for="q in unanswered"
            :key="q.id"
            :disabled="submitting"
            @click="reviewQuestion(q.id)"
          >
            {{
              (task?.questions.findIndex((item) => item.id === q.id) ?? 0) + 1
            }}
          </button>
        </div>
      </div>
      <el-alert
        v-else
        title="答案已保存至本机演示，可以确认提交。"
        type="success"
        show-icon
        :closable="false"
      />
      <el-alert
        v-if="saveError"
        :title="saveError"
        type="error"
        show-icon
        :closable="false"
        class="submit-error"
      />
      <p class="review-disclaimer">本次提交仅写入当前浏览器的演示数据。</p>
      <template #footer
        ><el-button :disabled="submitting" @click="reviewOpen = false"
          >返回检查</el-button
        ><el-button
          type="primary"
          :loading="submitting"
          :disabled="closed"
          @click="confirmSubmit"
          data-testid="confirm-submit"
          >确认提交</el-button
        ></template
      >
    </el-dialog>
  </div>
</template>

<style scoped>
.answer-page {
  max-width: 1420px;
  margin: 0 auto;
  min-height: 520px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.answer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 1px 0 4px;
}
.answer-title {
  display: flex;
  gap: 15px;
  align-items: center;
}
.answer-title h1 {
  font-size: 22px;
  font-weight: 600;
  margin: 7px 0 0;
  line-height: 1.4;
}
.answer-title > .el-button {
  height: 42px;
  padding: 8px;
  color: #596778;
}
.answer-header-meta {
  display: flex;
  gap: 20px;
  align-items: center;
  font-size: 13px;
  color: #6b7280;
}
.answer-workspace {
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}
.answer-navigation {
  padding: 23px 21px;
  position: sticky;
  top: 20px;
}
.nav-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.nav-title h2 {
  font-size: 14px;
  font-weight: 600;
  margin: 0;
}
.nav-title > span {
  font-size: 12px;
  color: #9aa1ac;
}
.nav-title strong {
  font-size: 17px;
  color: #0f766e;
  font-weight: 600;
}
.question-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 25px;
}
.question-number {
  height: 38px;
  border: 1px solid #dfe5ea;
  background: white;
  border-radius: 5px;
  color: #667281;
  font-size: 14px;
  cursor: pointer;
  position: relative;
  font-family: inherit;
  transition: all 0.15s;
}
.question-number:hover {
  border-color: #0f766e;
  color: #0f766e;
}
.question-number.answered {
  color: #0f766e;
  background: #edf7f3;
  border-color: #d5e9e0;
}
.question-number.partial {
  color: #9a7c3f;
  background: #faf7f0;
  border-color: #e8d6af;
}
.question-number.current {
  color: white;
  background: #0f766e;
  border-color: #0f766e;
  font-weight: 600;
  box-shadow: 0 2px 4px #0f766e22;
}
.answered-dot {
  position: absolute;
  width: 4px;
  height: 4px;
  bottom: 3px;
  left: calc(50% - 2px);
  background: currentColor;
  border-radius: 50%;
}
.nav-legend {
  display: flex;
  gap: 11px;
  font-size: 10px;
  color: #7b8491;
  flex-wrap: wrap;
  margin-top: 20px;
}
.nav-legend > span {
  display: flex;
  gap: 4px;
  align-items: center;
}
.legend-box {
  display: inline-block;
  width: 9px;
  height: 9px;
  border: 1px solid #dfe5ea;
  border-radius: 2px;
  background: white;
}
.legend-box.answered {
  background: #dcefe7;
  border-color: #c5e3d5;
}
.legend-box.current {
  background: #0f766e;
  border-color: #0f766e;
}
.nav-bottom {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  border-top: 1px solid #edf0f3;
  margin-top: 25px;
  padding-top: 18px;
  color: #8a929d;
  font-size: 12px;
}
.nav-bottom .el-icon {
  margin-top: 4px;
  flex-shrink: 0;
}
.nav-bottom p {
  margin: 0;
  line-height: 1.8;
}
.answer-main {
  min-height: 490px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.question-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 21px 30px;
  border-bottom: 1px solid #edf0f3;
}
.question-heading > div {
  display: flex;
  gap: 12px;
  align-items: center;
}
.question-order {
  font-size: 15px;
  font-weight: 600;
}
.question-points {
  font-size: 12px;
  color: #7b8491;
}
.question-completion {
  font-size: 12px;
  display: flex;
  align-items: center;
  gap: 5px;
  color: #9aa1ac;
}
.question-completion.complete {
  color: #0f766e;
}
.question-body {
  padding: 28px 34px 32px;
  flex: 1;
  min-height: 315px;
}
.answer-input-area {
  margin-top: 29px;
}
.input-label {
  font-size: 12px;
  color: #8a929d;
  margin-bottom: 14px;
}
.question-switch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px solid #edf0f3;
  padding: 18px 30px;
}
.question-switch > .muted {
  font-size: 12px;
}
.question-switch .el-button {
  min-width: 98px;
  gap: 6px;
}
.answer-save-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18px;
  padding: 17px 24px;
  position: sticky;
  bottom: 12px;
  z-index: 3;
  box-shadow: 0 4px 18px #1f293710;
}
.save-feedback {
  display: flex;
  gap: 10px;
  align-items: center;
  color: #0f766e;
  min-width: 0;
}
.save-feedback > div {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.save-feedback strong {
  font-size: 13px;
  font-weight: 500;
}
.save-feedback span {
  font-size: 11px;
  color: #9aa1ac;
}
.save-feedback.failed {
  color: #b54735;
}
.save-feedback.failed .error-detail {
  color: #b54735;
  max-width: 780px;
  line-height: 1.5;
}
.save-feedback.pending {
  color: #a47621;
}
.save-feedback .el-button {
  margin-left: 12px;
}
.answer-save-bar > .el-button {
  gap: 8px;
  min-width: 150px;
  flex-shrink: 0;
}
.answer-error {
  min-height: 400px;
}
.closed-alert {
  flex-shrink: 0;
}
.review-intro {
  display: flex;
  align-items: center;
  gap: 23px;
  padding: 5px 0 25px;
}
.review-number {
  font-size: 36px;
  color: #0f766e;
  font-weight: 600;
  white-space: nowrap;
}
.review-number small {
  font-size: 17px;
  color: #9aa1ac;
  font-weight: 400;
}
.review-intro h3 {
  font-size: 17px;
  margin: 0 0 10px;
  font-weight: 600;
  color: #374151;
}
.review-intro p {
  margin: 0;
  font-size: 13px;
  color: #8a929d;
}
.unanswered-section {
  padding: 20px;
  background: #faf7f0;
  border: 1px solid #f0e6cf;
  border-radius: 6px;
}
.unanswered-section > span {
  font-size: 12px;
  color: #9a7c3f;
}
.review-question-grid {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
}
.review-question-grid button {
  width: 38px;
  height: 36px;
  background: white;
  border: 1px solid #e3d6ba;
  color: #8b6e30;
  border-radius: 4px;
  cursor: pointer;
  font-family: inherit;
}
.review-question-grid button:hover {
  border-color: #0f766e;
  color: #0f766e;
}
.review-disclaimer {
  font-size: 12px;
  color: #9aa1ac;
  margin: 20px 0 0;
}
.submit-error {
  margin-top: 16px;
}
.empty-question {
  min-height: 400px;
}
@media (max-width: 1300px) {
  .answer-workspace {
    grid-template-columns: 210px minmax(0, 1fr);
    gap: 16px;
  }
  .answer-navigation {
    padding: 20px 17px;
  }
  .answer-header-meta {
    gap: 14px;
  }
  .question-body {
    padding: 24px 28px;
  }
  .answer-title h1 {
    font-size: 20px;
  }
  .save-feedback.failed .error-detail {
    max-width: 640px;
  }
}
</style>
