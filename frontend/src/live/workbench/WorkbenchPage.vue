<script setup lang="ts">
import { useRoute } from "vue-router";
import PageHeading from "../../shared/components/PageHeading.vue";
import { withReturnTo } from "../navigation/return-to";
import { formatBeijing } from "../tasks/timing";
import WorkbenchTaskCard from "./WorkbenchTaskCard.vue";
import { useWorkbench } from "./flow";
const f = useWorkbench();
const route = useRoute();
const publishTarget = withReturnTo("/live/teacher/tasks/new", route);
const shortcuts = [
  { title: "题库", note: "查看全校题目，管理员维护题干与配图", path: "/live/teacher/questions" },
  { title: "我的试卷", note: "选题组卷与试卷编排", path: "/live/teacher/papers" },
  { title: "班级", note: "查看任教班级，管理员维护名单", path: "/live/teacher/classes" },
  { title: "学情分析", note: "查看试卷分析与成绩矩阵", path: "/live/teacher/learning/tasks" },
];
</script>
<template>
  <section class="live-workbench" data-testid="live-workbench" :aria-busy="f.loading.value">
    <PageHeading title="教师工作台" :description="f.teacherName.value ? `${f.teacherName.value}，从待阅答卷开始，继续跟进本人的发布任务。` : '查看本人的待阅工作、收卷概况和最近发布任务。'">
      <template #actions><el-button :loading="f.loading.value" @click="f.load">刷新工作台</el-button><router-link :to="publishTarget" class="el-button el-button--primary">发布任务</router-link></template>
    </PageHeading>
    <div class="workbench-scope"><span>本人全部发布任务 · 按正式评分统计</span><span v-if="f.data.value">统计于 {{ formatBeijing(f.data.value.asOf) }}</span></div>
    <el-alert v-if="f.error.value" type="error" :title="f.error.value" :closable="false" class="workbench-error"><span v-if="f.data.value">保留上次结果，请留意统计时间。</span><el-button link type="primary" @click="f.load">重试读取工作台</el-button></el-alert>
    <template v-if="f.data.value">
      <div class="workbench-metrics" data-testid="live-workbench-metrics">
        <div class="metric metric-pending"><span>待阅答卷</span><p><strong data-testid="workbench-metric-pending">{{ f.data.value.pendingSubmissions }}</strong><span>份</span></p><small>已提交，尚未整卷正式阅完</small></div>
        <div class="metric"><span>未结束任务</span><p><strong data-testid="workbench-metric-open">{{ f.data.value.openTasks }}</strong><span>项</span></p><small>含待开始、开放中和已截止</small></div>
        <div class="metric"><span>已收答卷</span><p><strong data-testid="workbench-metric-submitted">{{ f.data.value.submittedSubmissions }}</strong><span>份</span></p><small>全部已正式提交答卷</small></div>
        <div class="metric"><span>已阅答卷</span><p><strong data-testid="workbench-metric-graded">{{ f.data.value.gradedSubmissions }}</strong><span>份</span></p><small>每道题均已确认正式得分</small></div>
      </div>
      <div class="workbench-task-columns">
        <el-card shadow="never" class="pending-section" data-testid="workbench-pending"><div class="section-heading"><div><h2>优先待阅任务</h2><p>按发布时间由早到晚，最多显示5项</p></div><router-link to="/live/teacher/tasks">全部任务</router-link></div><div v-if="f.data.value.pendingTasks.length" class="task-stack"><WorkbenchTaskCard v-for="task in f.data.value.pendingTasks" :key="task.taskId" :task="task" :availability="f.availability(task)" priority /></div><div v-else class="workbench-empty"><strong>暂无待阅答卷</strong><p>已提交但尚未整卷阅完的答卷，会在这里显示对应任务。</p></div></el-card>
        <el-card shadow="never" data-testid="workbench-recent"><div class="section-heading"><div><h2>最近发布任务</h2><p>按发布时间由新到旧，最多显示5项</p></div><router-link to="/live/teacher/tasks">全部任务</router-link></div><div v-if="f.data.value.recentTasks.length" class="task-stack"><WorkbenchTaskCard v-for="task in f.data.value.recentTasks" :key="task.taskId" :task="task" :availability="f.availability(task)" /></div><div v-else class="workbench-empty"><strong>还没有发布任务</strong><p>准备好试卷后，发布给任教班级即可开始收卷。</p><router-link :to="publishTarget">发布任务</router-link></div></el-card>
      </div>
    </template>
    <el-skeleton v-else-if="f.loading.value" class="workbench-skeleton" :rows="8" animated aria-label="正在读取工作台" />
    <el-card shadow="never" class="workbench-shortcuts"><h2>常用入口</h2><div class="shortcut-grid"><router-link v-for="item in shortcuts" :key="item.path" :to="item.path"><strong>{{ item.title }}</strong><span>{{ item.note }}</span><span aria-hidden="true" class="shortcut-arrow">→</span></router-link></div></el-card>
  </section>
</template>
<style scoped>
.live-workbench{min-width:0;max-width:100%}.workbench-scope{display:flex;justify-content:space-between;gap:8px 24px;flex-wrap:wrap;color:#71878f;font-size:12px;line-height:1.8;margin:0 0 16px}.workbench-error{margin-bottom:16px}.workbench-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:24px}.metric{padding:20px;border:1px solid #e0e9e5;border-radius:8px;background:white;min-width:0;color:#49616a;font-size:14px}.metric-pending{background:#edf7f4;border-color:#abd3c6;border-top:3px solid #0f766e;padding-top:18px;color:#0f766e}.metric p{margin:12px 0 8px;display:flex;align-items:baseline;gap:8px}.metric strong{font-size:32px;line-height:1.2;font-weight:650;color:#294b47;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.metric-pending strong{color:#0f766e}.metric p span{font-size:12px;color:#71878f}.metric small{display:block;font-size:11px;line-height:1.8;color:#71878f}.workbench-task-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start;gap:20px;margin-bottom:24px}.workbench-task-columns>.el-card{min-width:0}.pending-section{border-top:3px solid #0f766e}.section-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:20px}.section-heading h2,.workbench-shortcuts h2{font-size:17px;font-weight:600;color:#294b47;margin:0;line-height:1.6}.section-heading p{font-size:12px;line-height:1.8;color:#71878f;margin:6px 0 0}.section-heading>a{font-size:12px;min-height:32px;display:flex;align-items:center;color:#0f766e;white-space:nowrap;text-decoration:none}.section-heading>a:hover{text-decoration:underline}.task-stack{display:grid;gap:12px}.workbench-empty{min-height:200px;display:flex;justify-content:center;align-items:center;flex-direction:column;padding:24px 12px;color:#49616a;text-align:center;font-size:14px}.workbench-empty strong{font-weight:500}.workbench-empty p{font-size:12px;color:#71878f;line-height:1.8;margin:10px 0;max-width:300px}.workbench-empty a{font-size:13px;color:#0f766e;min-height:36px;padding:8px}.workbench-shortcuts{margin-top:24px}.shortcut-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:16px}.shortcut-grid>a{position:relative;border:1px solid #e3eae7;border-radius:8px;padding:16px 28px 16px 16px;display:flex;flex-direction:column;gap:6px;color:#294b47;text-decoration:none;min-width:0}.shortcut-grid>a strong{font-size:14px;font-weight:500}.shortcut-grid>a>span{font-size:11px;color:#71878f;line-height:1.8}.shortcut-grid>a:hover{background:#edf7f4;border-color:#abd3c6}.shortcut-grid .shortcut-arrow{position:absolute;right:12px;top:16px;color:#0f766e;font-size:16px}.shortcut-grid>a:focus-visible,.section-heading>a:focus-visible{outline:2px solid #0f766e;outline-offset:2px}.workbench-skeleton{background:white;padding:24px;border:1px solid #e3eae7;border-radius:8px}.live-workbench:deep(.el-card__body){min-width:0}@media(max-width:1100px){.workbench-metrics{gap:12px}.metric{padding:16px}.metric-pending{padding-top:14px}.workbench-task-columns{gap:16px}.workbench-task-columns:deep(.el-card__body){padding:16px}.shortcut-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:760px){.workbench-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.workbench-task-columns{grid-template-columns:minmax(0,1fr)}}
</style>
