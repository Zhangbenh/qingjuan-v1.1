<script setup lang="ts">
import PageHeading from "../../../shared/components/PageHeading.vue";
import LearningNavigation from "../LearningNavigation.vue";
import { useStudentList } from "./list-flow";
import { recentScoreLabel, scoreBands, scoreTone } from "./score-bands";

const f = useStudentList();
</script>

<template>
  <section class="student-list" data-testid="live-learning-students">
    <PageHeading title="学情分析" />
    <LearningNavigation active="students" />
    <el-card shadow="never">
      <div class="list-heading">
        <h2>学生分析</h2>
        <el-button :loading="f.loading.value" @click="f.load">刷新</el-button>
      </div>
      <div class="list-controls">
        <form class="student-filters" @submit.prevent="f.search">
          <el-select :model-value="f.subject.value" aria-label="学科" placeholder="选择学科" @change="f.changeSubject">
            <el-option v-for="subject in f.subjects.value" :key="subject" :value="subject" :label="subject" />
          </el-select>
          <el-select :model-value="f.form.gradeChoice" aria-label="学生年级筛选" placeholder="全部年级" clearable @change="f.changeGrade">
            <el-option v-if="f.taughtGrades.value.length" value="teaching" label="任教年级" />
            <el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" />
          </el-select>
          <el-select v-model="f.form.classId" aria-label="关联班级" placeholder="全部班级" clearable>
            <el-option v-for="group in f.classes.value" :key="group.classId" :value="group.classId" :label="`${group.name} · ${group.schoolYear}${group.current ? '' : '（历史）'}`" />
          </el-select>
          <el-input v-model="f.form.keyword" aria-label="学生姓名学号" placeholder="姓名或学号" :maxlength="100" clearable />
          <el-button native-type="submit" :loading="f.loading.value">查询学生</el-button>
        </form>
        <div class="score-key">
          <span class="score-scope">近 90 天 · 最近 3 份已阅平均得分率</span>
          <ul aria-label="得分率颜色图例">
            <li v-for="band in scoreBands" :key="band.tone"><i :data-tone="band.tone" aria-hidden="true" />{{ band.label }}</li>
            <li><i data-tone="empty" aria-hidden="true" />暂无已阅成绩</li>
          </ul>
        </div>
      </div>
      <el-alert v-if="f.error.value" type="error" :title="f.error.value" :closable="false" class="student-error">
        <span v-if="f.data.value">显示上次读取的结果。</span>
        <el-button link type="primary" @click="f.load">重试</el-button>
      </el-alert>
      <div v-loading="f.loading.value" class="class-groups" :aria-busy="f.loading.value">
        <section v-for="group in f.data.value?.groups ?? []" :key="group.class.classId" class="class-group" data-testid="student-class-group" :aria-labelledby="`class-${group.class.classId}`">
          <div class="class-heading">
            <h3 :id="`class-${group.class.classId}`">{{ group.class.name }}</h3>
            <span>{{ group.class.schoolYear }} 年度 · {{ group.students.length }} 人{{ group.class.current ? "" : " · 历史班级" }}</span>
          </div>
          <div class="student-grid">
            <router-link
              v-for="{ student, recent } in group.students"
              :key="student.studentId"
              :to="f.target(student)"
              :data-tone="scoreTone(recent.scoreRate)"
              :data-student-id="student.studentId"
              class="student-tile"
              data-testid="student-analysis-tile"
            >
              <strong class="student-name">{{ student.name }}</strong>
              <span class="student-score">{{ recentScoreLabel(recent) }}</span>
              <span v-if="recent.status === 'graded'" class="sample-size">{{ recent.gradedCount }} 份已阅</span>
            </router-link>
          </div>
        </section>
        <p v-if="f.data.value && !f.data.value.groups.length" class="student-empty">没有符合条件的学生</p>
      </div>
      <el-pagination v-if="f.data.value && f.data.value.total > f.filters.value.pageSize" class="class-pagination" :current-page="f.filters.value.page" :page-size="f.filters.value.pageSize" :total="f.data.value.total" layout="prev, pager, next" @current-change="f.page" />
    </el-card>
  </section>
</template>

<style scoped>
.student-list, .student-list :deep(.el-card__body) {
  min-width: 0;
}
.list-heading, .class-heading, .score-key, .score-key ul, .score-key li {
  display: flex;
  align-items: center;
}
.list-heading {
  justify-content: space-between;
  gap: 12px;
}
.list-heading h2, .class-heading h3 {
  margin: 0;
  color: #294b47;
  font-size: 17px;
}
.list-controls {
  margin-top: 16px;
}
.student-filters {
  display: grid;
  grid-template-columns: minmax(120px, 150px) minmax(120px, 150px) minmax(140px, 220px) minmax(140px, 240px) auto;
  justify-content: start;
  gap: 10px;
}
.score-key {
  flex-wrap: wrap;
  gap: 6px 18px;
  margin-top: 14px;
  color: #526a72;
  font-size: 12px;
}
.score-scope {
  font-weight: 600;
}
.score-key ul {
  flex-wrap: wrap;
  gap: 5px 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.score-key li {
  gap: 5px;
}
.score-key i {
  width: 10px;
  height: 10px;
  border: 1px solid var(--score-border);
  border-radius: 3px;
  background: var(--score-bg);
}
.class-groups {
  display: grid;
  gap: 14px;
  margin-top: 16px;
  min-height: 100px;
}
.class-group {
  padding: 16px;
  border: 1px solid #dce6e6;
  border-radius: 8px;
  background: #fafcfc;
}
.class-heading {
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-bottom: 12px;
}
.class-heading span {
  color: #526a72;
  font-size: 12px;
}
.student-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(99px, 1fr));
  gap: 8px;
}
.student-tile {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 3px;
  min-height: 60px;
  padding: 8px 10px;
  border: 1px solid var(--score-border);
  border-radius: 6px;
  background: var(--score-bg);
  color: var(--score-ink);
  text-decoration: none;
  overflow-wrap: anywhere;
}
.student-tile:hover {
  border-color: var(--score-ink);
}
.student-tile:focus-visible {
  outline: 2px solid #0f766e;
  outline-offset: 2px;
}
.student-name {
  color: #253e43;
  font-size: 14px;
  line-height: 1.3;
}
.student-score, .sample-size {
  font-size: 12px;
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
}
.student-score {
  font-weight: 650;
}
.student-empty {
  margin: 0;
  align-self: center;
  text-align: center;
  color: #526a72;
}
.student-error, .class-pagination {
  margin-top: 14px;
}
@media (max-width: 780px) {
  .student-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>

<style scoped src="./student-score-bands.css"></style>
