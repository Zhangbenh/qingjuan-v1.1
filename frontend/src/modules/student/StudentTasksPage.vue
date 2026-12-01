<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import {
  Document,
  ArrowRight,
  CircleCheck,
  EditPen,
} from "@element-plus/icons-vue";
import { useSession } from "../../app/session";
import PageHeading from "../../shared/components/PageHeading.vue";
import { useStudentTasks, taskProgress, formatStudentTime } from "./flows";
const session = useSession();
const router = useRouter();
const studentId = computed(() => session.identity?.studentId ?? "");
const { tasks, loading, error, load } = useStudentTasks(studentId);
const activeCount = computed(
  () =>
    tasks.value.filter(
      (t) => t.status === "open" && t.attempt?.status !== "submitted",
    ).length,
);
const doneCount = computed(
  () => tasks.value.filter((t) => t.attempt?.status === "submitted").length,
);
function openTask(id: string, submitted: boolean) {
  void router.push(`/demo/student/tasks/${id}${submitted ? "/receipt" : ""}`);
}
</script>

<template>
  <div class="student-home app-page">
    <PageHeading
      eyebrow="STUDENT WORKSPACE"
      title="我的试卷"
      description="专注每一道题，按照自己的节奏完成作答。"
    />
    <section class="student-welcome panel">
      <div class="welcome-icon">
        <el-icon :size="28"><EditPen /></el-icon>
      </div>
      <div class="welcome-copy">
        <h2>准备好，开始今天的学习</h2>
        <p>答案会自动保存在本机演示中。交卷前，请检查未完成的题目。</p>
      </div>
      <div class="welcome-count">
        <strong>{{ activeCount }}</strong
        ><span>待完成</span>
      </div>
      <div class="welcome-count">
        <strong>{{ doneCount }}</strong
        ><span>已提交</span>
      </div>
    </section>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      show-icon
      :closable="false"
      ><el-button link type="primary" @click="load"
        >重新加载</el-button
      ></el-alert
    >
    <div v-loading="loading" class="task-area">
      <div class="section-line">
        <h2 class="section-title">
          分配给我的任务 <span>{{ tasks.length }}</span>
        </h2>
        <span class="muted">仅展示当前演示学生的试卷</span>
      </div>
      <el-empty
        v-if="!loading && !tasks.length && !error"
        description="暂时没有分配给你的试卷"
      />
      <div class="student-task-list">
        <article
          v-for="task in tasks"
          :key="task.id"
          class="student-task-card panel"
          :data-testid="`student-task-${task.id}`"
        >
          <div
            class="task-icon"
            :class="{ done: task.attempt?.status === 'submitted' }"
          >
            <el-icon :size="25"
              ><CircleCheck
                v-if="task.attempt?.status === 'submitted'" /><Document v-else
            /></el-icon>
          </div>
          <div class="task-card-main">
            <div class="task-title-row">
              <h3>{{ task.title }}</h3>
              <el-tag
                :type="taskProgress(task).tone"
                effect="light"
                size="small"
                >{{ taskProgress(task).label }}</el-tag
              >
            </div>
            <p class="task-description">
              {{ task.instructions || "请认真阅读题目，完成后检查并提交。" }}
            </p>
            <div class="task-meta">
              <span>{{ task.questions.length }} 道题</span
              ><span>满分 {{ task.fullScore }} 分</span
              ><span>发布于 {{ formatStudentTime(task.publishedAt) }}</span>
            </div>
          </div>
          <div class="task-card-action">
            <template v-if="task.attempt?.status === 'submitted'"
              ><span class="submitted-time"
                >提交于 {{ formatStudentTime(task.attempt.submittedAt) }}</span
              ><el-button @click="openTask(task.id, true)"
                >查看回执
                <el-icon class="button-tail"><ArrowRight /></el-icon></el-button
            ></template>
            <el-button
              v-else
              :type="task.status === 'open' ? 'primary' : 'default'"
              @click="openTask(task.id, false)"
              >{{
                task.status === "closed"
                  ? "查看任务"
                  : task.attempt
                    ? "继续答题"
                    : "查看并开始"
              }}
              <el-icon class="button-tail"><ArrowRight /></el-icon
            ></el-button>
          </div>
        </article>
      </div>
    </div>
  </div>
</template>

<style scoped>
.student-home {
  max-width: 1120px;
  margin: 0 auto;
}
.student-welcome {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 26px 30px;
  margin-bottom: 32px;
  border-left: 3px solid #0f766e;
}
.welcome-icon {
  width: 56px;
  height: 56px;
  display: grid;
  place-items: center;
  background: #e9f5f1;
  color: #0f766e;
  border-radius: 8px;
}
.welcome-copy {
  flex: 1;
}
.welcome-copy h2 {
  font-size: 19px;
  margin: 0 0 9px;
  font-weight: 600;
}
.welcome-copy p {
  margin: 0;
  color: #6b7280;
  font-size: 14px;
}
.welcome-count {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  min-width: 90px;
  border-left: 1px solid #e5e7eb;
  padding-left: 22px;
}
.welcome-count strong {
  font-size: 30px;
  line-height: 1.1;
  font-weight: 600;
  color: #0f766e;
}
.welcome-count span {
  font-size: 12px;
  color: #6b7280;
}
.section-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.section-line h2 {
  margin: 0;
  font-size: 16px;
}
.section-line h2 span {
  font-size: 12px;
  color: #6b7280;
  background: #e9edf1;
  padding: 2px 7px;
  border-radius: 4px;
  margin-left: 7px;
  font-weight: 500;
}
.student-task-list {
  display: grid;
  gap: 14px;
}
.student-task-card {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 25px 26px;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}
.student-task-card:hover {
  border-color: #b6d8d1;
  box-shadow: 0 3px 12px #183d3210;
}
.task-icon {
  flex-shrink: 0;
  width: 48px;
  height: 54px;
  background: #edf4f5;
  color: #0f766e;
  display: grid;
  place-items: center;
  border-radius: 7px;
}
.task-icon.done {
  background: #f0f2f5;
  color: #86929c;
}
.task-card-main {
  flex: 1;
  min-width: 0;
}
.task-title-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
.task-title-row h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.5;
}
.task-description {
  font-size: 13px;
  color: #6b7280;
  margin: 8px 0 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 580px;
}
.task-meta {
  display: flex;
  gap: 0;
  font-size: 12px;
  color: #7b8492;
}
.task-meta span + span:before {
  content: "·";
  padding: 0 11px;
  color: #aab1bb;
}
.task-card-action {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 8px;
}
.submitted-time {
  font-size: 12px;
  color: #9aa1ab;
}
.button-tail {
  margin-left: 10px;
}
.task-area {
  min-height: 200px;
}
.student-task-card .el-button {
  min-width: 132px;
}
.student-home > .el-alert {
  margin-bottom: 20px;
}
@media (max-width: 1300px) {
  .student-task-card {
    gap: 14px;
  }
  .task-description {
    max-width: 440px;
  }
  .welcome-copy p {
    max-width: 470px;
    line-height: 1.7;
  }
  .welcome-count {
    min-width: 70px;
  }
}
</style>
