<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowRight,
  Plus,
  Collection,
  EditPen,
  Finished,
  User,
} from "@element-plus/icons-vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import { useResource } from "../../shared/composables/useResource";
import { loadTaskList } from "./flows";
const router = useRouter(),
  resource = useResource(loadTaskList);
const metrics = computed(() => {
  const summaries = resource.data.value?.summaries || [];
  return {
    open: summaries.filter((s) => s.task.status === "open").length,
    pending: summaries.reduce((a, s) => a + s.analysis.stats.pending, 0),
    submitted: summaries.reduce((a, s) => a + s.analysis.stats.submitted, 0),
    graded: summaries.reduce((a, s) => a + s.analysis.stats.graded, 0),
  };
});
const latest = computed(
  () =>
    resource.data.value?.summaries
      .slice()
      .sort((a, b) => b.task.publishedAt.localeCompare(a.task.publishedAt)) ||
    [],
);
function fmt(value: string) {
  return new Date(value).toLocaleDateString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
  });
}
</script>
<template>
  <div class="app-page workbench">
    <PageHeading
      eyebrow="TEACHER WORKSPACE"
      title="每一份作答，都值得认真回应。"
      description="在这里继续备卷、收卷与阅卷，让下一步教学更有依据。"
      ><template #actions
        ><el-button
          type="primary"
          :icon="Plus"
          @click="router.push('/demo/teacher/publish')"
          >发布试卷</el-button
        ></template
      ></PageHeading
    ><el-alert
      v-if="resource.error.value"
      :title="resource.error.value"
      type="error"
      show-icon
      ><el-button link @click="resource.reload">重新加载</el-button></el-alert
    >
    <div class="metric-grid">
      <div class="metric-card">
        <div class="metric-label">进行中的任务</div>
        <div class="metric-icon">
          <el-icon><Collection /></el-icon>
        </div>
        <div class="metric-value">{{ metrics.open }}<small>项</small></div>
        <div class="metric-note">已发布，正在接收学生作答</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">等待批阅的试卷</div>
        <div class="metric-icon warm">
          <el-icon><EditPen /></el-icon>
        </div>
        <div class="metric-value">{{ metrics.pending }}<small>份</small></div>
        <div class="metric-note">从一份待阅答案开始</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">已收取试卷</div>
        <div class="metric-icon">
          <el-icon><User /></el-icon>
        </div>
        <div class="metric-value">{{ metrics.submitted }}<small>份</small></div>
        <div class="metric-note">所有任务中已确认提交的作答</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">已完成批阅</div>
        <div class="metric-icon">
          <el-icon><Finished /></el-icon>
        </div>
        <div class="metric-value">{{ metrics.graded }}<small>份</small></div>
        <div class="metric-note">所有题目均已确认评分</div>
      </div>
    </div>
    <div class="workbench-columns">
      <section class="panel tasks-panel">
        <div class="panel-header">
          <div>
            <h2>
              最近的试卷任务
              <span class="count-label">{{ latest.length }}</span>
            </h2>
            <p class="muted task-panel-desc">跟进发卷后的每一个环节</p>
          </div>
          <router-link to="/demo/teacher/tasks" class="text-link"
            >全部任务 <el-icon><ArrowRight /></el-icon
          ></router-link>
        </div>
        <el-skeleton
          v-if="resource.loading.value && !resource.data.value"
          :rows="5"
          animated
        />
        <div v-else-if="!latest.length" class="empty-state">
          <h3>还没有发布任务</h3>
          准备一份试卷，开始你的第一次发卷。
        </div>
        <div v-for="item in latest" :key="item.task.id" class="work-task">
          <div class="work-task-top">
            <div class="paper-glyph">
              <el-icon :size="20"><Collection /></el-icon>
            </div>
            <div class="work-task-name">
              <router-link :to="`/demo/teacher/tasks/${item.task.id}/overview`">{{
                item.task.title
              }}</router-link>
              <p>
                {{
                  item.task.classIds
                    .map(
                      (id) =>
                        resource.data.value?.classes.find((c) => c.id === id)
                          ?.name || "班级快照",
                    )
                    .join(" · ")
                }}
                <span>· {{ fmt(item.task.publishedAt) }} 发布</span>
              </p>
            </div>
            <span class="status-tag dot" :class="item.task.status">{{
              item.task.status === "open" ? "进行中" : "已结束"
            }}</span>
          </div>
          <div class="work-task-progress">
            <span>收卷进度</span
            ><el-progress
              :percentage="
                Math.round(
                  (item.analysis.stats.submitted /
                    (item.analysis.stats.expected || 1)) *
                    100,
                )
              "
              :show-text="false"
              :stroke-width="5"
            /><b
              >{{ item.analysis.stats.submitted
              }}<small> / {{ item.analysis.stats.expected }}</small></b
            >
          </div>
          <div class="work-task-bottom">
            <span
              ><i :class="{ 'has-pending': item.analysis.stats.pending }" />{{
                item.analysis.stats.pending
                  ? `${item.analysis.stats.pending} 份试卷等待批阅`
                  : "暂无待阅试卷"
              }}</span
            >
            <div>
              <router-link :to="`/demo/teacher/tasks/${item.task.id}/collection`"
                >查看收卷</router-link
              ><router-link
                v-if="item.analysis.stats.pending"
                :to="`/demo/teacher/tasks/${item.task.id}/grading`"
                class="grade-link"
                >开始阅卷 <el-icon><ArrowRight /></el-icon></router-link
              ><router-link
                v-else
                :to="`/demo/teacher/tasks/${item.task.id}/analysis`"
                class="grade-link"
                >查看分析 <el-icon><ArrowRight /></el-icon
              ></router-link>
            </div>
          </div>
        </div>
      </section>
      <aside class="workbench-aside">
        <section class="panel quick-panel">
          <div class="panel-header">
            <h2>常用工作</h2>
            <small>QUICK ACCESS</small>
          </div>
          <router-link class="quick-action" to="/demo/teacher/questions"
            ><span class="quick-number">01</span>
            <div>
              <b>整理题库</b>
              <p>维护题目、参考答案与评分说明</p>
            </div>
            <el-icon><ArrowRight /></el-icon></router-link
          ><router-link class="quick-action" to="/demo/teacher/papers"
            ><span class="quick-number">02</span>
            <div>
              <b>编排一张试卷</b>
              <p>选题、调整顺序、设置分值</p>
            </div>
            <el-icon><ArrowRight /></el-icon></router-link
          ><router-link class="quick-action" to="/demo/teacher/classes"
            ><span class="quick-number">03</span>
            <div>
              <b>管理班级</b>
              <p>维护班级和学生名单</p>
            </div>
            <el-icon><ArrowRight /></el-icon
          ></router-link>
        </section>
        <section class="teacher-note">
          <span class="eyebrow">A LITTLE REMINDER</span>
          <h3>先看见答案，<br />再看见分数背后的学习。</h3>
          <p>从试卷分析进入某一道题，<br />也可以回到那位学生的具体作答。</p>
          <span class="note-line" />
        </section>
        <div class="local-footnote">
          <span class="online-dot" /> 所有操作仅保存在当前浏览器<br /><span
            >你可以在右上角的设置中重新开始演示。</span
          >
        </div>
      </aside>
    </div>
  </div>
</template>
<style scoped>
.workbench-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 24px;
}
.warm {
  color: #bb995d;
  background: #fbf6eb;
}
.count-label {
  margin-left: 6px;
  color: #9aafb2;
  font-size: 12px;
  font-weight: 400;
}
.task-panel-desc {
  margin: 7px 0 0;
  font-size: 11px;
}
.tasks-panel {
  padding-bottom: 8px;
}
.tasks-panel > .panel-header {
  margin-bottom: 4px;
}
.work-task {
  padding: 24px 0;
  border-bottom: 1px solid #edf1f3;
}
.work-task:last-child {
  border: 0;
}
.work-task-top {
  display: flex;
  align-items: center;
  gap: 12px;
}
.paper-glyph {
  height: 42px;
  width: 38px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f0f5f4;
  color: #60928c;
  border-radius: 5px;
  flex-shrink: 0;
}
.work-task-name {
  flex: 1;
  min-width: 0;
}
.work-task-name > a {
  font-size: 14px;
  font-weight: 550;
  color: #35525b;
}
.work-task-name > a:hover {
  color: #0f766e;
}
.work-task-name p {
  font-size: 10px;
  color: #8b9ca3;
  margin: 7px 0 0;
}
.work-task-name p > span {
  color: #a0adb3;
}
.work-task-progress {
  display: flex;
  align-items: center;
  gap: 16px;
  margin: 23px 0 20px;
  padding-left: 50px;
  font-size: 10px;
  color: #96a2a7;
}
.work-task-progress > .el-progress {
  flex: 1;
}
.work-task-progress > b {
  font-size: 12px;
  color: #54726e;
  font-weight: 500;
  width: 62px;
  text-align: right;
}
.work-task-progress small {
  font-size: 10px;
  color: #a4b0b5;
  font-weight: 400;
}
.work-task-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-left: 50px;
  font-size: 10px;
  color: #9aa6ad;
}
.work-task-bottom > span > i {
  display: inline-block;
  background: #a0b8ae;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  margin-right: 6px;
}
.work-task-bottom > span > i.has-pending {
  background: #c5a064;
}
.work-task-bottom > div {
  display: flex;
  align-items: center;
  gap: 18px;
}
.work-task-bottom a {
  font-size: 11px;
  color: #78908f;
}
.work-task-bottom a.grade-link {
  color: #0f766e;
  display: flex;
  gap: 5px;
  align-items: center;
}
.workbench-aside {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.quick-panel {
  padding: 23px 20px 10px;
}
.quick-panel h2 {
  font-size: 14px;
}
.quick-panel small {
  font-size: 8px;
  letter-spacing: 1px;
}
.quick-action {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 20px 0;
  border-bottom: 1px solid #f0f3f4;
}
.quick-action:last-child {
  border: 0;
}
.quick-number {
  font-family: Georgia, serif;
  color: #a0b9b3;
  font-size: 16px;
}
.quick-action > div {
  flex: 1;
}
.quick-action b {
  font-size: 12px;
  font-weight: 500;
  color: #4b676b;
}
.quick-action p {
  font-size: 10px;
  color: #9aa7ac;
  margin: 5px 0 0;
}
.quick-action > .el-icon {
  font-size: 10px;
  color: #a5b5b8;
}
.teacher-note {
  padding: 25px 24px;
  background: #e9f0eb;
  border: 1px solid #e0e9e0;
  border-radius: 8px;
}
.teacher-note .eyebrow {
  font-size: 8px;
  color: #84a08f;
  letter-spacing: 1.6px;
}
.teacher-note h3 {
  font-family: serif;
  font-size: 19px;
  line-height: 1.7;
  color: #4b6b5c;
  margin: 17px 0 13px;
  font-weight: 400;
}
.teacher-note p {
  font-size: 10px;
  line-height: 2;
  color: #8b9f92;
  margin: 0;
}
.note-line {
  display: block;
  width: 26px;
  height: 2px;
  background: #b3c8b5;
  margin-top: 20px;
}
.local-footnote {
  font-size: 9px;
  color: #a0afb0;
  line-height: 2;
  padding: 0 4px;
}
.local-footnote > span:last-child {
  padding-left: 10px;
}
@media (max-width: 1280px) {
  .workbench-columns {
    grid-template-columns: minmax(0, 1fr) 265px;
    gap: 18px;
  }
  .work-task-bottom {
    padding-left: 0;
  }
  .work-task-progress {
    padding-left: 0;
  }
}
</style>
