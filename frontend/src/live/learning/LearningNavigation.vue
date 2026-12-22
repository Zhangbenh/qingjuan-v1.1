<script setup lang="ts">
defineProps<{ active: "tasks" | "students" | "classes" | "grades" | "leaderboards" }>();
const sections = [
  { key: "tasks", label: "试卷分析", pending: false },
  { key: "students", label: "学生分析", pending: false },
  { key: "classes", label: "班级分析", pending: false },
  { key: "grades", label: "年级分析", pending: false },
  { key: "leaderboards", label: "学生榜单", pending: false },
] as const;
</script>
<template>
  <nav class="learning-navigation" aria-label="学情分析分区">
    <router-link
      v-for="section in sections"
      :key="section.key"
      :to="`/live/teacher/learning/${section.key}`"
      :class="{ selected: active === section.key }"
      :aria-current="active === section.key ? 'page' : undefined"
    >
      {{ section.label }}<span v-if="section.pending" class="pending-label">待建设</span>
    </router-link>
  </nav>
</template>
<style scoped>
.learning-navigation {
  display: flex;
  gap: 8px;
  margin: 8px 0 16px;
  border-bottom: 1px solid #dfe7e5;
}
.learning-navigation a {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: -1px;
  padding: 8px 12px;
  border-bottom: 2px solid transparent;
  color: #536b70;
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
.learning-navigation a:hover { color: #0f766e; background: #f4f9f7; }
.learning-navigation a.selected { border-bottom-color: #0f766e; color: #0f766e; font-weight: 600; }
.learning-navigation a:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.pending-label { color: #667876; font-size: 11px; font-weight: 400; }
@media (max-width: 1023px) {
  .learning-navigation { max-width: 100%; min-width: 0; overflow-x: auto; }
  .learning-navigation a { min-height: 44px; align-items: center; }
}
</style>
