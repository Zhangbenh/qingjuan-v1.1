<script setup lang="ts">
import { computed } from "vue";
import { Clock } from "@element-plus/icons-vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import LearningNavigation from "./LearningNavigation.vue";
const props = defineProps<{ scope: "classes" | "grades" }>();
const sections = {
  classes: { title: "班级分析", description: "后续从多次任务中查看班级整体表现、学习变化和共同需要关注的问题。", areas: ["班级学习概览", "班级变化", "共性学习问题"] },
  grades: { title: "年级分析", description: "后续在统一学年与统计范围下查看年级整体情况、班级差异和共性问题。", areas: ["年级学习概览", "班级对比", "年级共性问题"] },
};
const current = computed(() => sections[props.scope]);
</script>
<template>
  <section class="live-learning-placeholder" data-testid="live-learning-placeholder">
    <PageHeading title="学情分析" description="从本次试卷表现出发，逐步了解学生、班级和年级的学习情况。" />
    <LearningNavigation :active="scope" />
    <el-card shadow="never">
      <div class="placeholder-heading"><div><h2>{{ current.title }}</h2><p>{{ current.description }}</p></div><el-tag type="info">待建设</el-tag></div>
      <div class="placeholder-notice" role="status"><el-icon :size="24"><Clock /></el-icon><div><strong>此处为功能占位，暂未接入分析数据。</strong><p>以下仅说明预留方向，当前可在试卷分析中查看某一次发布任务的结果。</p></div></div>
      <div class="placeholder-areas"><article v-for="area in current.areas" :key="area"><span>预留内容</span><h3>{{ area }}</h3></article></div>
      <router-link to="/live/teacher/learning/tasks" class="el-button el-button--primary">进入试卷分析</router-link>
    </el-card>
  </section>
</template>
<style scoped>
.live-learning-placeholder{min-width:0}.placeholder-heading{display:flex;align-items:center;justify-content:space-between;gap:20px}.placeholder-heading h2{font-size:19px;color:#294b47;margin:0}.placeholder-heading p{font-size:13px;color:#71878f;line-height:1.8}.placeholder-notice{display:flex;gap:14px;align-items:flex-start;padding:22px;background:#f6f9f8;border:1px solid #e0e8e6;border-radius:8px;color:#536d70;margin:20px 0}.placeholder-notice strong{font-size:14px}.placeholder-notice p{font-size:13px;line-height:1.8;margin:8px 0 0;color:#71878f}.placeholder-areas{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:24px 0}.placeholder-areas article{padding:22px;border:1px dashed #d7e2df;border-radius:8px}.placeholder-areas span{font-size:11px;color:#849699}.placeholder-areas h3{font-size:15px;margin:14px 0 0;font-weight:500;color:#607b7d}
</style>
