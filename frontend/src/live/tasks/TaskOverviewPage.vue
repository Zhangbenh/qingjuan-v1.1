<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { keepReturnTo } from "../navigation/return-to";
import { formatBeijing } from "./timing";
import { useTaskContext } from "./detail-flow";
import { gradingEntry } from "./grading-entry";
const { task } = useTaskContext();
const route = useRoute();
const props = defineProps<{ readOnly?: boolean }>();
const entry = computed(() => {
  if (!task.value || props.readOnly) return null;
  const item = gradingEntry(task.value);
  return { ...item, target: { ...item.target, query: keepReturnTo({ ...(item.target.query as Record<string, string>) }, route.query) } };
});
const collectionTarget = computed(() => task.value ? { path: `/live/teacher/tasks/${task.value.taskId}/collection`, query: keepReturnTo({}, route.query) } : "");
</script>
<template>
  <div v-if="task" class="task-overview" :class="{ 'task-overview-read-only': readOnly }">
    <p class="muted">以下进度覆盖本任务全部接收班级；收卷名单可按班级筛选。</p>
    <div class="task-metrics">
      <el-card shadow="never"><span>固定应交人数</span><strong>{{ task.progress.expected }}</strong></el-card>
      <el-card shadow="never"><span>已提交</span><strong>{{ task.progress.submitted }}</strong></el-card>
      <router-link v-if="entry?.available" :to="entry.target" class="task-pending-entry" data-testid="task-pending-entry" :aria-label="task.progress.pending > 0 ? '开始批阅待阅答卷' : '查看已提交答卷'">
        <el-card shadow="never"><span>待阅</span><strong>{{ task.progress.pending }}</strong><small>{{ task.progress.pending > 0 ? '开始阅卷 →' : '查看与复核 →' }}</small></el-card>
      </router-link>
      <el-card v-else shadow="never"><span>待阅</span><strong>{{ task.progress.pending }}</strong><small v-if="!readOnly">等待学生提交</small></el-card>
      <el-card shadow="never"><span>已阅</span><strong>{{ task.progress.graded }}</strong></el-card>
    </div>
    <div class="task-overview-grid">
      <el-card shadow="never">
        <h2>固定接收范围</h2>
        <el-table :data="task.classes" row-key="classId"><el-table-column prop="name" label="发布时班级" min-width="140" /><el-table-column prop="schoolYear" label="学年" min-width="120" /><el-table-column label="年级" width="80"><template #default="{ row }">{{ row.gradeLevel }}年级</template></el-table-column><el-table-column prop="expected" label="固定应交" width="100" /></el-table>
        <p class="muted">之后的改名、转班或任教关系调整，不改变本次任务的接收范围。</p>
      </el-card>
      <el-card shadow="never">
        <h2>时间设置</h2>
        <dl class="timing-facts"><dt>开放时间</dt><dd>{{ task.opensAt ? formatBeijing(task.opensAt) : '发布后立即' }}</dd><dt>截止时间</dt><dd>{{ task.closesAt ? formatBeijing(task.closesAt) : '不限' }}</dd><dt>个人时长</dt><dd>{{ task.timeLimitMinutes === null ? '不限' : `${task.timeLimitMinutes}分钟（首次开始后）` }}</dd></dl>
        <p class="muted">答题到时或教师提前结束时，系统会收取已开始学生的已保存答案。未开始的学生保留为未提交。</p>
        <h2>任务说明</h2><p class="instructions">{{ task.instructions || '没有额外作答说明' }}</p>
        <p v-if="task.closedAt" class="muted">结束时间：{{ formatBeijing(task.closedAt) }}</p>
        <template v-if="!readOnly">
          <router-link :to="collectionTarget" class="el-button">查看固定收卷名单</router-link>
          <p class="muted">已提交答卷可由发布教师批阅。学生的整份试卷评完后，可以在回执页查看成绩和错题。</p>
        </template>
      </el-card>
    </div>
  </div>
</template>
<style scoped>
.task-overview { min-width: 0; }
.task-metrics { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 20px; margin: 20px 0; }
.task-metrics span { display: block; color: #71878f; font-size: 12px; }
.task-metrics strong { display: block; font-size: 30px; color: #315c57; margin-top: 16px; }
.task-metrics small { display: block; color: #71878f; font-size: 12px; margin-top: 8px; }
.task-pending-entry { display: block; min-width: 0; text-decoration: none; }
.task-pending-entry .el-card { height: 100%; border-color: #91bdb7; background: #f0f8f6; }
.task-pending-entry small { color: #0f766e; }
.task-pending-entry:hover .el-card { border-color: #0f766e; }
.task-pending-entry:focus-visible { outline: 2px solid #0f766e; outline-offset: 3px; border-radius: 4px; }
.task-overview-grid { display: grid; grid-template-columns: minmax(0,1.3fr) minmax(0,1fr); gap: 24px; }
.task-overview-read-only .task-overview-grid { grid-template-columns: minmax(0,1fr); gap: 12px; }
.task-overview-read-only .task-metrics { grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); gap: 8px; margin: 12px 0; }
.task-overview-read-only .task-metrics :deep(.el-card__body) { padding: 10px 12px; }
.task-overview-read-only .task-metrics strong { font-size: 22px; margin-top: 6px; }
.muted { font-size: 12px; line-height: 1.8; margin-top: 16px; }
.instructions { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8; }
.timing-facts dt { color: #71878f; font-size: 12px; }
.timing-facts dd { margin: 6px 0 14px; line-height: 1.8; }
@media(max-width:1280px) { .task-overview-grid { grid-template-columns: minmax(0,1fr); } }
</style>
