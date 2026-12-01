<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  CircleCheckFilled,
  ArrowLeft,
  DocumentChecked,
} from "@element-plus/icons-vue";
import { useSession } from "../../app/session";
import { isAnswered } from "../../domain/types";
import { useStudentTask, formatStudentTime } from "./flows";
const router = useRouter();
const route = useRoute();
const session = useSession();
const taskId = computed(() => String(route.params.taskId));
const studentId = computed(() => session.identity?.studentId ?? "");
const { task, loading, error, load } = useStudentTask(taskId, studentId);
const answered = computed(
  () =>
    task.value?.questions.filter((q) =>
      isAnswered(task.value?.attempt?.answers[q.id]),
    ).length ?? 0,
);
</script>

<template>
  <div class="receipt-page app-page" v-loading="loading">
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      show-icon
      :closable="false"
      ><el-button link type="primary" @click="load">重试</el-button></el-alert
    >
    <section
      v-if="task?.attempt?.status === 'submitted' && !error"
      class="receipt panel"
      data-testid="submission-receipt"
    >
      <div class="receipt-success">
        <el-icon :size="56"><CircleCheckFilled /></el-icon>
      </div>
      <div class="eyebrow">SUBMISSION RECEIPT</div>
      <h1>试卷已提交</h1>
      <p class="receipt-description">
        本次作答已提交至本机演示，无需重复提交。
      </p>
      <div class="receipt-details">
        <div class="receipt-paper">
          <el-icon :size="24"><DocumentChecked /></el-icon
          ><strong>{{ task.title }}</strong>
        </div>
        <dl>
          <div>
            <dt>提交状态</dt>
            <dd><el-tag type="success" size="small">已提交 · 只读</el-tag></dd>
          </div>
          <div>
            <dt>提交时间</dt>
            <dd>{{ formatStudentTime(task.attempt.submittedAt) }}</dd>
          </div>
          <div>
            <dt>作答情况</dt>
            <dd>已答 {{ answered }} / {{ task.questions.length }} 道题</dd>
          </div>
          <div>
            <dt>提交编号</dt>
            <dd class="receipt-id">{{ task.attempt.id }}</dd>
          </div>
        </dl>
      </div>
      <p class="receipt-note">
        教师可以在收卷列表中查看并批阅这份作答。<br />演示数据仅保存在当前浏览器，不会同步到其他电脑。
      </p>
      <el-button
        type="primary"
        size="large"
        @click="router.push('/demo/student/tasks')"
        ><el-icon><ArrowLeft /></el-icon>返回我的试卷</el-button
      >
    </section>
    <section v-else-if="!loading && task" class="receipt panel">
      <el-result
        icon="info"
        title="这份试卷尚未提交"
        sub-title="已保存草稿不代表交卷，请返回任务确认作答状态。"
        ><template #extra
          ><el-button
            type="primary"
            @click="router.push(`/demo/student/tasks/${taskId}`)"
            >返回任务</el-button
          ></template
        ></el-result
      >
    </section>
  </div>
</template>

<style scoped>
.receipt-page {
  max-width: 800px;
  margin: 16px auto 0;
  min-height: 500px;
}
.receipt {
  padding: 42px 66px;
  text-align: center;
}
.receipt-success {
  color: #0f766e;
  margin-bottom: 20px;
}
.receipt .eyebrow {
  font-size: 10px;
  letter-spacing: 2px;
  color: #8a929d;
}
.receipt h1 {
  font-size: 28px;
  font-weight: 600;
  margin: 14px 0;
}
.receipt-description {
  font-size: 14px;
  color: #7b8491;
  margin: 0;
}
.receipt-details {
  text-align: left;
  border: 1px solid #e7ecf0;
  border-radius: 7px;
  margin-top: 30px;
  overflow: hidden;
}
.receipt-paper {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 19px 24px;
  background: #f7f9fa;
  border-bottom: 1px solid #e7ecf0;
  color: #0f766e;
}
.receipt-paper strong {
  font-size: 15px;
  font-weight: 500;
  color: #374151;
}
.receipt dl {
  padding: 10px 24px;
  margin: 0;
}
.receipt dl > div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  gap: 24px;
}
.receipt dt {
  font-size: 13px;
  color: #8a929d;
  flex-shrink: 0;
}
.receipt dd {
  margin: 0;
  font-size: 13px;
  color: #4b5563;
  text-align: right;
}
.receipt-id {
  font-family: ui-monospace, SFMono-Regular, monospace;
  font-size: 11px !important;
  overflow-wrap: anywhere;
}
.receipt-note {
  font-size: 12px;
  color: #8a929d;
  line-height: 1.9;
  margin: 25px 0;
}
.receipt > .el-button {
  gap: 9px;
  min-width: 180px;
}
.receipt-page > .el-alert {
  margin-bottom: 20px;
}
</style>
