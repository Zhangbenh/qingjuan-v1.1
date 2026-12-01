<script setup lang="ts">
import { ref } from "vue";
import { useRouter, useRoute } from "vue-router";
import { ArrowRight, School, User, Notebook } from "@element-plus/icons-vue";
import { useSession } from "./session";
import { loadDemoPeople } from "./flows";
import { useResource } from "../shared/composables/useResource";
const session = useSession(),
  router = useRouter(),
  route = useRoute(),
  people = useResource(loadDemoPeople),
  studentId = ref("student-1");
function enterTeacher() {
  session.enter({ role: "teacher" });
  router.push("/demo/teacher/workbench");
}
function enterStudent() {
  if (!studentId.value) return;
  session.enter({ role: "student", studentId: studentId.value });
  router.push("/demo/student/tasks");
}
</script>
<template>
  <main class="entry-page">
    <header class="entry-header">
      <div class="student-brand">
        <span class="brand-mark">青</span><b>青卷</b><span>QINGJUAN</span>
      </div>
      <span class="demo-badge"><span /> 本地演示</span>
    </header>
    <section class="entry-intro">
      <div class="eyebrow">TEACHING, WITH CLARITY.</div>
      <h1>从每一份作答，<br />看见学习的发生。</h1>
      <p>备卷、收卷、阅卷与分析，在一个清晰的工作空间里完成。</p>
    </section>
    <el-alert
      v-if="route.query.reason"
      :title="String(route.query.reason)"
      type="info"
      :closable="false"
    />
    <div class="entry-cards">
      <section class="entry-card teacher-entry">
        <span class="entry-icon"
          ><el-icon :size="29"><School /></el-icon
        ></span>
        <div class="eyebrow">FOR TEACHERS</div>
        <h2>教师工作空间</h2>
        <p>准备一张试卷，收集班级的作答，<br />专注批阅与教学反馈。</p>
        <div class="entry-features">
          <span>题库与组卷</span><span>连续阅卷</span><span>试卷分析</span>
        </div>
        <el-button type="primary" size="large" @click="enterTeacher"
          >以陈老师身份进入 <el-icon><ArrowRight /></el-icon
        ></el-button>
      </section>
      <section class="entry-card student-entry">
        <span class="entry-icon"
          ><el-icon :size="29"><Notebook /></el-icon
        ></span>
        <div class="eyebrow">FOR STUDENTS</div>
        <h2>学生答题空间</h2>
        <p>查看老师分配的试卷，<br />安心作答，确认每一次提交。</p>
        <el-alert
          v-if="people.error.value"
          :title="people.error.value"
          type="error"
        /><el-select
          v-model="studentId"
          aria-label="选择演示学生"
          placeholder="选择一名演示学生"
          :loading="people.loading.value"
          style="width: 100%"
          ><el-option
            v-for="student in people.data.value?.students || []"
            :key="student.id"
            :value="student.id"
            :label="`${student.name} · ${people.data.value?.classes.find((c) => c.id === student.classId)?.name || ''}`" /></el-select
        ><el-button
          size="large"
          @click="enterStudent"
          :disabled="!people.data.value?.students.length"
          >以学生身份进入 <el-icon><ArrowRight /></el-icon
        ></el-button>
      </section>
    </div>
    <p class="entry-note">
      <el-icon><User /></el-icon>
      使用虚构人物与本机模拟数据。刷新后保留操作，可在教师空间重置演示。
    </p>
    <p class="live-entry-link"><router-link to="/live/login">已有真实账户？登录真实服务 →</router-link></p>
    <footer class="entry-footer">
      青卷 QINGJUAN <span>让教学回到清晰与专注</span>
    </footer>
  </main>
</template>
<style scoped>
.entry-page {
  max-width: 1120px;
  margin: auto;
  padding: 32px 48px;
}
.entry-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.entry-intro {
  padding: 68px 0 36px;
}
.entry-intro h1 {
  font-size: 42px;
  line-height: 1.45;
  letter-spacing: -1.5px;
  margin: 18px 0;
  color: #183a3d;
  font-weight: 650;
}
.entry-intro p {
  color: #7a878d;
  font-size: 15px;
}
.entry-cards {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
}
.entry-card {
  background: #fff;
  border: 1px solid #e1e9e7;
  padding: 32px;
  border-radius: 8px;
  position: relative;
}
.teacher-entry {
  border-top: 3px solid #0f766e;
}
.entry-icon {
  position: absolute;
  right: 32px;
  top: 32px;
  color: #0f766e;
  background: #eaf4f1;
  padding: 13px;
  border-radius: 8px;
  display: flex;
}
.entry-card h2 {
  font-size: 24px;
  margin: 15px 0;
}
.entry-card p {
  color: #78858b;
  line-height: 1.9;
  margin-bottom: 24px;
}
.entry-card .el-button {
  width: 100%;
  margin: 16px 0 0;
  height: 44px;
}
.entry-card .el-icon {
  margin-left: 8px;
}
.entry-features {
  display: flex;
  gap: 12px;
  height: 32px;
  align-items: center;
}
.entry-features span {
  font-size: 12px;
  background: #f3f7f6;
  color: #47716c;
  padding: 5px 9px;
}
.entry-note {
  display: flex;
  gap: 8px;
  align-items: center;
  color: #929da1;
  font-size: 12px;
  margin: 24px 0 44px;
}
.entry-footer {
  border-top: 1px solid #e2e8eb;
  padding-top: 20px;
  color: #7d9295;
  font-size: 11px;
  letter-spacing: 1px;
}
.entry-footer span {
  float: right;
  letter-spacing: 0;
}
.live-entry-link { margin: -24px 0 32px; color: #0f766e; }
</style>
