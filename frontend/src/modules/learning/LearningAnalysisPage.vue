<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { User, School, DataAnalysis, Clock } from "@element-plus/icons-vue";
import PageHeading from "../../shared/components/PageHeading.vue";

const route = useRoute();
const sections = [
  {
    key: "students",
    title: "学生分析",
    caption: "关注每一位学生的学习",
    icon: User,
    description:
      "预留学生个人的学情分析空间，后续可从多次作答与评分记录中了解学习表现和变化。",
    areas: [
      {
        title: "个人学习概览",
        description: "汇集学生参与的学习任务与作答表现。",
      },
      { title: "学习变化", description: "回看不同阶段的学习表现与进步。" },
      { title: "知识点表现", description: "梳理学生在不同知识点上的表现。" },
    ],
  },
  {
    key: "classes",
    title: "班级分析",
    caption: "了解整个班级的学习",
    icon: School,
    description:
      "预留班级整体的学情分析空间，后续可汇总多次任务的表现，帮助教师把握班级的共同需求。",
    areas: [
      {
        title: "班级学习概览",
        description: "汇集班级整体的任务参与与学习表现。",
      },
      { title: "班级变化", description: "跟踪班级在不同阶段的学习变化。" },
      {
        title: "共性学习问题",
        description: "整理班级共同的薄弱点与教学关注方向。",
      },
    ],
  },
  {
    key: "grades",
    title: "年级分析",
    caption: "把握同一年级的整体情况",
    icon: DataAnalysis,
    description:
      "预留年级层面的学情分析空间，后续可在统一范围下查看年级整体情况与各班级的表现。",
    areas: [
      { title: "年级学习概览", description: "汇总同一年级的整体学习情况。" },
      {
        title: "班级对比",
        description: "在一致的任务与统计范围下查看班级差异。",
      },
      {
        title: "年级共性问题",
        description: "梳理年级共同需要关注的学习内容。",
      },
    ],
  },
] as const;
const current = computed(
  () =>
    sections.find((section) => section.key === route.meta.learningScope) ??
    sections[0],
);
</script>

<template>
  <div class="app-page learning-page">
    <PageHeading
      eyebrow="LEARNING INSIGHTS"
      title="学情分析"
      description="从学生、班级和年级三个视角，预留持续了解学习情况的空间。"
    >
      <template #actions
        ><span class="placeholder-badge">功能占位 · 待建设</span></template
      >
    </PageHeading>

    <nav class="learning-scopes" aria-label="学情分析视角">
      <router-link
        v-for="section in sections"
        :key="section.key"
        :to="`/demo/teacher/learning/${section.key}`"
        class="scope-link"
      >
        <span class="scope-icon"
          ><el-icon :size="21"><component :is="section.icon" /></el-icon
        ></span>
        <span
          ><b>{{ section.title }}</b
          ><small>{{ section.caption }}</small></span
        >
      </router-link>
    </nav>

    <section
      class="panel learning-placeholder"
      aria-labelledby="learning-scope-title"
    >
      <div class="placeholder-intro">
        <span class="placeholder-icon"
          ><el-icon :size="29"><component :is="current.icon" /></el-icon
        ></span>
        <div>
          <div class="eyebrow">RESERVED WORKSPACE</div>
          <h2 id="learning-scope-title">{{ current.title }}</h2>
          <p>{{ current.description }}</p>
        </div>
      </div>

      <div class="placeholder-notice" role="status">
        <el-icon :size="17"><Clock /></el-icon>
        <div>
          <b>此处为功能占位，暂未接入分析数据。</b>
          <p>以下内容仅说明预留方向，具体指标与展示方式将在后续设计中完善。</p>
        </div>
      </div>

      <div class="reserved-heading">预留内容</div>
      <div class="reserved-areas">
        <article
          v-for="area in current.areas"
          :key="area.title"
          class="reserved-area"
        >
          <span class="reserved-label">待建设</span>
          <h3>{{ area.title }}</h3>
          <p>{{ area.description }}</p>
        </article>
      </div>
      <p class="learning-footnote">
        本区域面向跨任务的学情分析。查看某一次试卷的成绩与题目表现，请进入对应试卷任务的“分析”页。
      </p>
    </section>
  </div>
</template>

<style scoped>
.placeholder-badge {
  font-size: 11px;
  color: #8c7955;
  background: #faf6ed;
  border: 1px solid #eae2cf;
  padding: 6px 10px;
  border-radius: 4px;
  white-space: nowrap;
}
.learning-scopes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.scope-link {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 20px;
  background: #fff;
  border: 1px solid #e3eaed;
  border-radius: 8px;
  transition:
    border-color 0.15s,
    background 0.15s;
}
.scope-link:hover {
  border-color: #a7c9bf;
}
.scope-link.router-link-exact-active {
  border-color: #8bb9aa;
  background: #f1f8f4;
  box-shadow: inset 0 0 0 1px #8bb9aa;
}
.scope-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  background: #f1f5f5;
  color: #7c9a98;
  border-radius: 6px;
  flex-shrink: 0;
}
.router-link-exact-active .scope-icon {
  background: #e1eee6;
  color: #0f766e;
}
.scope-link b {
  display: block;
  font-size: 14px;
  font-weight: 550;
  color: #3c5961;
  margin-bottom: 7px;
}
.scope-link small {
  display: block;
  font-size: 11px;
  color: #859a9f;
  line-height: 1.6;
}
.learning-placeholder {
  padding: 32px;
}
.placeholder-intro {
  display: flex;
  gap: 20px;
  align-items: flex-start;
  margin-bottom: 28px;
}
.placeholder-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 60px;
  height: 60px;
  background: #edf5ef;
  border-radius: 8px;
  color: #669b83;
}
.placeholder-intro .eyebrow {
  font-size: 9px;
  margin-bottom: 8px;
}
.placeholder-intro h2 {
  font-size: 22px;
  margin: 0 0 12px;
  color: #32535b;
}
.placeholder-intro p {
  font-size: 13px;
  line-height: 1.9;
  color: #7d9299;
  max-width: 780px;
  margin: 0;
}
.placeholder-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 16px 18px;
  background: #f6f8f9;
  border: 1px solid #e8eef0;
  border-radius: 6px;
  color: #8a9ba1;
  margin-bottom: 28px;
}
.placeholder-notice > .el-icon {
  margin-top: 2px;
}
.placeholder-notice b {
  font-size: 12px;
  font-weight: 500;
  color: #647d86;
}
.placeholder-notice p {
  font-size: 11px;
  line-height: 1.8;
  margin: 6px 0 0;
}
.reserved-heading {
  font-size: 12px;
  font-weight: 500;
  color: #718b93;
  margin-bottom: 14px;
}
.reserved-areas {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.reserved-area {
  border: 1px dashed #dce6e8;
  border-radius: 6px;
  padding: 20px;
  min-height: 140px;
}
.reserved-label {
  font-size: 10px;
  color: #9daaad;
}
.reserved-area h3 {
  font-size: 13px;
  font-weight: 500;
  color: #5c7b83;
  margin: 14px 0 8px;
}
.reserved-area p {
  font-size: 12px;
  line-height: 1.8;
  color: #8a9da3;
  margin: 0;
}
.learning-footnote {
  font-size: 11px;
  line-height: 1.9;
  color: #93a5ab;
  border-top: 1px solid #edf1f3;
  padding-top: 20px;
  margin: 28px 0 0;
}
@media (max-width: 1280px) {
  .learning-placeholder {
    padding: 24px;
  }
  .scope-link {
    padding: 16px;
    gap: 12px;
  }
  .reserved-area {
    padding: 18px;
  }
}
</style>
