<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowLeft,
  ArrowRight,
  Document,
  InfoFilled,
} from "@element-plus/icons-vue";
import { useSession } from "../../app/session";
import { questionLabels, type QuestionType } from "../../domain/types";
import { useStudentTask, formatStudentTime, taskProgress } from "./flows";
const route = useRoute();
const router = useRouter();
const session = useSession();
const taskId = computed(() => String(route.params.taskId));
const studentId = computed(() => session.identity?.studentId ?? "");
const { task, loading, busy, error, load, start } = useStudentTask(
  taskId,
  studentId,
);
const typeCounts = computed(() =>
  Object.entries(questionLabels)
    .map(([type, name]) => ({
      type: type as QuestionType,
      name,
      count: task.value?.questions.filter((q) => q.type === type).length ?? 0,
    }))
    .filter((item) => item.count > 0),
);
async function begin() {
  if (task.value?.attempt?.status === "submitted") {
    await router.push(`/demo/student/tasks/${taskId.value}/receipt`);
    return;
  }
  const attempt = await start();
  if (attempt) await router.push(`/demo/student/tasks/${taskId.value}/answer`);
}
</script>

<template>
  <div class="intro-page app-page" v-loading="loading">
    <el-button link @click="router.push('/demo/student/tasks')"
      ><el-icon><ArrowLeft /></el-icon
      ><span class="back-copy">返回我的试卷</span></el-button
    >
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      show-icon
      :closable="false"
      class="load-error"
      ><el-button link type="primary" @click="load">重试</el-button></el-alert
    >
    <template v-if="task && !error">
      <section class="intro-heading panel">
        <div class="eyebrow">ASSIGNED PAPER · 试卷说明</div>
        <div class="intro-title">
          <div class="paper-icon">
            <el-icon :size="30"><Document /></el-icon>
          </div>
          <div>
            <h1>{{ task.title }}</h1>
            <div class="intro-meta">
              <el-tag :type="taskProgress(task).tone" size="small">{{
                taskProgress(task).label
              }}</el-tag
              ><span>发布于 {{ formatStudentTime(task.publishedAt) }}</span>
            </div>
          </div>
        </div>
        <div class="paper-facts">
          <div>
            <span>题目数量</span
            ><strong>{{ task.questions.length }}<small> 道</small></strong>
          </div>
          <div>
            <span>试卷满分</span
            ><strong>{{ task.fullScore }}<small> 分</small></strong>
          </div>
          <div>
            <span>作答方式</span><strong class="fact-text">选择与文字</strong>
          </div>
          <div>
            <span>提交次数</span><strong class="fact-text">一次提交</strong>
          </div>
        </div>
      </section>
      <div class="intro-columns">
        <section class="panel instructions-panel">
          <h2>答题须知</h2>
          <p class="instructions">
            {{
              task.instructions ||
              "请认真阅读每一道题，独立完成作答。交卷前可以返回检查。"
            }}
          </p>
          <div class="instruction-rule">
            <span>01</span>
            <div>
              <strong>边答边保存</strong>
              <p>停止输入约一秒后自动保存至本机演示。请留意保存反馈。</p>
            </div>
          </div>
          <div class="instruction-rule">
            <span>02</span>
            <div>
              <strong>交卷前再检查</strong>
              <p>系统会列出未作答题目，确认提交后不能修改答案。</p>
            </div>
          </div>
          <div class="instruction-rule">
            <span>03</span>
            <div>
              <strong>只在当前设备演示</strong>
              <p>答案保存在当前浏览器中，不会同步到其他电脑。</p>
            </div>
          </div>
        </section>
        <section class="panel question-summary">
          <h2>试卷组成</h2>
          <div v-for="item in typeCounts" :key="item.type" class="type-row">
            <span>{{ item.name }}</span
            ><span
              ><strong>{{ item.count }}</strong> 道</span
            >
          </div>
          <div class="type-total">
            <span>共计</span><strong>{{ task.questions.length }} 道题</strong>
          </div>
          <div class="summary-note">
            <el-icon><InfoFilled /></el-icon
            ><span>按题号自由切换，已保存的答案会保留。</span>
          </div>
        </section>
      </div>
      <div
        v-if="task.attempt?.status === 'submitted'"
        class="intro-action panel"
      >
        <span>这份试卷已经提交，可以查看提交回执。</span
        ><el-button type="primary" @click="begin"
          >查看提交回执 <el-icon class="button-tail"><ArrowRight /></el-icon
        ></el-button>
      </div>
      <div v-else-if="task.status === 'closed'" class="closed-notice panel">
        <el-alert
          title="任务已结束，不能开始或继续提交。此前保存但未提交的草稿仍保留在本机。"
          type="warning"
          :closable="false"
          show-icon
        /><el-button
          v-if="task.attempt"
          @click="router.push(`/demo/student/tasks/${taskId}/answer`)"
          >查看已保存草稿</el-button
        >
      </div>
      <div v-else class="intro-action panel">
        <span>{{
          task.attempt
            ? "欢迎回来，继续完成已保存的试卷。"
            : "准备好后，开始本次作答。"
        }}</span
        ><el-button
          type="primary"
          size="large"
          :loading="busy"
          @click="begin"
          data-testid="start-answer"
          >{{ task.attempt ? "继续答题" : "开始答题" }}
          <el-icon class="button-tail"><ArrowRight /></el-icon
        ></el-button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.intro-page {
  max-width: 1000px;
  margin: 0 auto;
  min-height: 500px;
}
.back-copy {
  margin-left: 6px;
}
.load-error {
  margin-top: 20px;
}
.intro-heading {
  padding: 30px 34px 0;
  margin-top: 22px;
}
.intro-title {
  display: flex;
  align-items: center;
  gap: 18px;
  margin: 20px 0 28px;
}
.paper-icon {
  display: grid;
  place-items: center;
  width: 58px;
  height: 64px;
  color: #0f766e;
  background: #edf6f2;
  border-radius: 8px;
  flex-shrink: 0;
}
.intro-title h1 {
  font-size: 25px;
  margin: 0 0 12px;
  line-height: 1.5;
  font-weight: 600;
}
.intro-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  color: #8a929e;
  font-size: 12px;
}
.paper-facts {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  padding: 22px 0;
  border-top: 1px solid #edf0f3;
}
.paper-facts > div {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-left: 24px;
  border-left: 1px solid #e5e7eb;
}
.paper-facts > div:first-child {
  padding-left: 0;
  border: 0;
}
.paper-facts span {
  font-size: 12px;
  color: #7b8491;
}
.paper-facts strong {
  font-size: 25px;
  font-weight: 600;
}
.paper-facts small {
  font-size: 13px;
  font-weight: 400;
  color: #7b8491;
}
.paper-facts .fact-text {
  font-size: 16px;
  line-height: 30px;
}
.intro-columns {
  display: grid;
  grid-template-columns: 1fr 300px;
  gap: 20px;
  margin-top: 20px;
}
.instructions-panel,
.question-summary {
  padding: 25px 28px;
}
.intro-columns h2 {
  font-size: 16px;
  margin: 0 0 22px;
  font-weight: 600;
}
.instructions {
  font-size: 14px;
  line-height: 1.9;
  white-space: pre-wrap;
  margin: 0 0 26px;
  color: #4b5563;
}
.instruction-rule {
  display: flex;
  gap: 14px;
  margin: 22px 0;
}
.instruction-rule > span {
  width: 28px;
  flex-shrink: 0;
  font-size: 12px;
  line-height: 24px;
  color: #0f766e;
  font-weight: 600;
}
.instruction-rule strong {
  font-size: 14px;
  font-weight: 500;
}
.instruction-rule p {
  margin: 6px 0 0;
  color: #7b8491;
  font-size: 13px;
  line-height: 1.8;
}
.type-row {
  display: flex;
  justify-content: space-between;
  margin-bottom: 20px;
  font-size: 14px;
  color: #6b7280;
}
.type-row strong {
  font-weight: 600;
  color: #374151;
}
.type-total {
  display: flex;
  justify-content: space-between;
  padding-top: 20px;
  border-top: 1px solid #e5e7eb;
  font-size: 14px;
}
.summary-note {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  margin-top: 25px;
  padding: 13px;
  background: #f6f8fa;
  border-radius: 5px;
  color: #7b8491;
  font-size: 12px;
  line-height: 1.8;
}
.summary-note .el-icon {
  margin-top: 4px;
  flex-shrink: 0;
}
.intro-action {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22px 28px;
  margin-top: 20px;
}
.intro-action > span {
  font-size: 14px;
  color: #6b7280;
}
.button-tail {
  margin-left: 12px;
}
.closed-notice {
  padding: 18px;
  margin-top: 20px;
  display: flex;
  align-items: center;
  gap: 16px;
}
.closed-notice .el-alert {
  flex: 1;
}
.intro-page > .el-button {
  font-size: 13px;
}
</style>
