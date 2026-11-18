<script setup lang="ts">
import { DataAnalysis, School, User } from "@element-plus/icons-vue";
defineProps<{ active: "tasks" | "students" | "classes" | "grades" }>();
const sections = [
  { key: "tasks", label: "试卷分析", icon: DataAnalysis, pending: false },
  { key: "students", label: "学生分析", icon: User, pending: false },
  { key: "classes", label: "班级分析", icon: School, pending: true },
  { key: "grades", label: "年级分析", icon: DataAnalysis, pending: true },
] as const;
</script>
<template>
  <nav class="learning-navigation" aria-label="学情分析分区">
    <router-link v-for="section in sections" :key="section.key" :to="`/live/teacher/learning/${section.key}`" :class="{ selected: active === section.key }" :aria-current="active === section.key ? 'page' : undefined">
      <el-icon :size="18"><component :is="section.icon" /></el-icon><strong>{{ section.label }}</strong><span v-if="section.pending">待建设</span>
    </router-link>
  </nav>
</template>
<style scoped>
.learning-navigation{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0 24px;min-width:0}.learning-navigation a{display:flex;align-items:center;gap:10px;min-width:0;padding:16px;background:#fff;border:1px solid #e1e8e6;border-radius:8px;color:#63797e;line-height:1.5}.learning-navigation strong{font-size:14px;font-weight:500}.learning-navigation span{margin-left:auto;font-size:10px;white-space:nowrap;color:#8c7955}.learning-navigation a:hover{border-color:#a4c7c0}.learning-navigation a.selected{background:#eef7f4;border-color:#76afa2;color:#0f766e}.learning-navigation a:focus-visible{outline:2px solid #0f766e;outline-offset:2px}@media(max-width:1280px){.learning-navigation{gap:8px}.learning-navigation a{padding:14px 12px;gap:8px}}
</style>
