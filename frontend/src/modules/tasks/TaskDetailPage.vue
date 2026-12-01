<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute } from "vue-router";
import { ArrowLeft } from "@element-plus/icons-vue";
import { useResource } from "../../shared/composables/useResource";
import { loadTask } from "./flows";
const route = useRoute();
const resource = useResource(() => loadTask(String(route.params.taskId)));
watch(() => route.params.taskId, resource.reload);
const base = computed(() => `/demo/teacher/tasks/${route.params.taskId}`);
const isGrading = computed(() => route.path.endsWith("/grading"));
const date = (x: string) =>
  new Date(x).toLocaleString("zh-CN", {
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
</script>
<template>
  <div class="task-page" :class="{ 'task-grading': isGrading }">
    <router-link to="/demo/teacher/tasks" class="back-link"
      ><el-icon><ArrowLeft /></el-icon> 全部试卷任务</router-link
    ><el-alert
      v-if="resource.error.value"
      :title="resource.error.value"
      type="error"
      ><el-button link @click="resource.reload">重试</el-button></el-alert
    ><template v-if="resource.data.value"
      ><div class="task-context">
        <h1>{{ resource.data.value.title }}</h1>
        <span class="status-tag dot" :class="resource.data.value.status">{{
          resource.data.value.status === "open" ? "进行中" : "已结束"
        }}</span>
      </div>
      <div class="task-subtitle">
        {{ resource.data.value.paper.items.length }} 道题 · 满分
        {{
          resource.data.value.paper.items.reduce((sum, q) => sum + q.score, 0)
        }}
        分
        <span>
          · {{ date(resource.data.value.publishedAt) }} 发布 ·
          内容与名单已固定为本次任务快照</span
        >
      </div>
      <nav class="task-tabs" aria-label="任务功能">
        <router-link
          v-for="tab in [
            { path: 'overview', name: '概览' },
            { path: 'collection', name: '收卷' },
            { path: 'grading', name: '阅卷' },
            { path: 'analysis', name: '分析' },
          ]"
          :key="tab.path"
          :to="{
            path: `${base}/${tab.path}`,
            query: route.query.classId ? { classId: route.query.classId } : {},
          }"
          >{{ tab.name }}</router-link
        >
      </nav>
      <router-view /></template
    ><el-skeleton v-else-if="resource.loading.value" :rows="6" animated />
  </div>
</template>
