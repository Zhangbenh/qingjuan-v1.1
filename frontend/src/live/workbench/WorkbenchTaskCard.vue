<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { withReturnTo } from "../navigation/return-to";
import { gradingEntry } from "../tasks/grading-entry";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import type { TaskAvailability, TaskSummary } from "../tasks/types";
const props = defineProps<{ task: TaskSummary; availability: TaskAvailability; priority?: boolean }>();
const route = useRoute();
const grading = computed(() => ({ ...gradingEntry(props.task), target: withReturnTo(gradingEntry(props.task).target, route) }));
function taskPath(tab: string) { return withReturnTo(`/live/teacher/tasks/${props.task.taskId}/${tab}`, route); }
</script>
<template>
  <article class="workbench-task" :class="{ priority }" :data-task-id="task.taskId">
    <div class="task-top"><router-link class="task-title" :to="taskPath('overview')">{{ task.title }}</router-link><el-tag :type="availability === 'active' ? 'success' : 'info'" size="small">{{ availabilityLabels[availability] }}</el-tag></div>
    <p class="task-paper">{{ task.paperTitle }} · {{ task.subject }}</p>
    <p class="task-classes">{{ task.classes.map(group => group.name).join('、') }}<span>（发布快照）</span></p>
    <div class="task-progress"><span>收卷 <strong>{{ task.progress.submitted }} / {{ task.progress.expected }}</strong></span><span :class="{ 'pending-count': task.progress.pending > 0 }">待阅 <strong>{{ task.progress.pending }}</strong> 份</span><span>已阅 <strong>{{ task.progress.graded }}</strong> 份</span></div>
    <p class="task-published">发布于 {{ formatBeijing(task.publishedAt) }}</p>
    <div class="task-actions"><router-link v-if="grading.available" :to="grading.target" class="el-button" :class="priority || task.progress.pending > 0 ? 'el-button--primary' : ''">{{ task.progress.pending > 0 ? '开始阅卷' : '查看与复核' }}</router-link><el-button v-else disabled>暂无可阅答卷</el-button><div class="task-secondary-actions"><router-link :to="taskPath('overview')">任务详情</router-link><router-link :to="taskPath('collection')">查看收卷</router-link><router-link :to="taskPath('analysis')">统计分析</router-link></div></div>
  </article>
</template>
<style scoped>
.workbench-task{border:1px solid #e3eae7;border-radius:8px;padding:16px;min-width:0;background:#fff}.workbench-task.priority{border-left:3px solid #0f766e}.task-top{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.task-title{font-size:15px;line-height:1.6;font-weight:600;color:#244f49;text-decoration:none;overflow-wrap:anywhere}.task-title:hover{text-decoration:underline;color:#0f766e}.task-top .el-tag{flex-shrink:0;margin-top:2px}.task-paper,.task-classes{color:#49616a;font-size:12px;line-height:1.8;overflow-wrap:anywhere;margin:6px 0}.task-classes span{color:#71878f}.task-progress{display:flex;gap:8px 20px;flex-wrap:wrap;margin:14px 0 8px;color:#49616a;font-size:12px;line-height:1.8}.task-progress strong{font-size:14px;font-variant-numeric:tabular-nums}.pending-count{color:#0f766e}.task-published{font-size:11px;line-height:1.8;color:#71878f;margin:0}.task-actions{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap;margin-top:14px}.task-actions>.el-button{margin:0;font-size:12px;min-height:36px}.task-secondary-actions{display:flex;gap:4px;flex-wrap:wrap}.task-secondary-actions a{display:inline-flex;align-items:center;min-height:36px;padding:6px;color:#0f766e;font-size:12px;white-space:nowrap;border-radius:4px;text-decoration:none}.task-secondary-actions a:hover{background:#edf7f4}.task-title:focus-visible,.task-secondary-actions a:focus-visible{outline:2px solid #0f766e;outline-offset:2px}
</style>
