<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import PageHeading from "../../../shared/components/PageHeading.vue";
import SubjectSelect from "../../SubjectSelect.vue";
import { useLiveSession } from "../../session";
import { formatBeijing } from "../../tasks/timing";
import LearningNavigation from "../LearningNavigation.vue";
import { useTeacherLeaderboards } from "./flow";
import { teacherLeaderboardStudentLink } from "./student-link";
import type { TeacherLeaderboardItem } from "./types";

const f = useTeacherLeaderboards();
const route = useRoute();
const session = useLiveSession();
const percent = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${value}%`);
const signed = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : `${value > 0 ? "+" : ""}${value}%`;
const recentText = (row: TeacherLeaderboardItem) =>
  row.recentScores.map((item) => `${item.title} ${percent(item.scoreRate)}`).join(" · ") || "暂无已阅成绩";
const boards = computed(() => [
  { key: "excellence", title: "优秀榜", note: "按最近最多 3 次已阅均分从高到低", rows: f.data.value?.excellence ?? [], metric: "avg" as const },
  { key: "progress", title: "进步榜", note: "最近一次相对此前均值上升", rows: f.data.value?.progress ?? [], metric: "delta" as const },
  { key: "decline", title: "退步榜", note: "最近一次相对此前均值下降", rows: f.data.value?.decline ?? [], metric: "delta" as const },
  { key: "lagging", title: "后进榜", note: "按最近最多 3 次已阅均分从低到高", rows: f.data.value?.lagging ?? [], metric: "avg" as const },
]);
function studentLink(studentId: string) {
  const days = route.query.days === "30" || route.query.days === "90" || route.query.days === "all" ? route.query.days : f.form.days;
  const subject = typeof route.query.subject === "string" ? route.query.subject : "";
  return teacherLeaderboardStudentLink(studentId, { subject, days }, route, session.state?.serverTime ?? new Date().toISOString());
}
</script>
<template>
  <section class="cohort-page teacher-leaderboards" data-testid="live-teacher-leaderboards">
    <PageHeading title="学情分析" description="按当前在籍学生查看优秀、进步、退步和后进情况。" />
    <LearningNavigation active="leaderboards" />
    <form class="cohort-filters" @submit.prevent="f.search">
      <label class="subject-label">学科
        <SubjectSelect v-model="f.form.subject" mode="filter" aria-label="榜单学科" />
      </label>
      <label>范围
        <el-select v-model="f.form.scope" aria-label="榜单范围">
          <el-option value="class" label="按班级" />
          <el-option value="grade" label="按年级" />
        </el-select>
      </label>
      <label v-if="f.form.scope === 'class'">班级
        <el-select v-model="f.form.classId" aria-label="榜单班级">
          <el-option value="" label="默认班级" />
          <el-option v-for="item in f.data.value?.options.classes ?? []" :key="item.classId" :value="item.classId" :label="`${item.schoolYear} ${item.name}`" />
        </el-select>
      </label>
      <label v-else>年级
        <el-select v-model="f.form.gradeLevel" aria-label="榜单年级">
          <el-option :value="0" label="默认年级" />
          <el-option v-for="grade in f.data.value?.options.grades ?? []" :key="grade" :value="grade" :label="`${grade} 年级`" />
        </el-select>
      </label>
      <label>时间范围
        <el-select v-model="f.form.days" aria-label="榜单时间范围">
          <el-option value="30" label="近30天" />
          <el-option value="90" label="近90天" />
          <el-option value="all" label="全部" />
        </el-select>
      </label>
      <div class="filter-actions">
        <el-button native-type="submit" type="primary" :loading="f.loading.value">查询</el-button>
        <el-button :loading="f.loading.value" @click="f.load">刷新</el-button>
      </div>
    </form>
    <p class="range-note">仅统计发给全班的已阅任务，排除指定学生补测；进退步按最近 1 次对比前 2 次均值计算。</p>
    <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" />
    <el-skeleton v-if="f.loading.value && !f.data.value" :rows="6" animated />
    <template v-if="f.data.value">
      <p class="as-of">统计时间 {{ formatBeijing(f.data.value.asOf) }} · {{ f.data.value.scope.label }}</p>
      <div class="board-grid">
        <section v-for="board in boards" :key="board.key" class="board-card" :data-testid="`leaderboard-${board.key}`">
          <h2>{{ board.title }}</h2>
          <p class="block-note">{{ board.note }}</p>
          <ol v-if="board.rows.length" class="board-list">
            <li v-for="row in board.rows" :key="`${board.key}-${row.studentId}`">
              <span class="rank-badge" :data-rank="row.rank">{{ row.rank }}</span>
              <div class="board-person">
                <router-link :to="studentLink(row.studentId)">{{ row.studentName }}</router-link>
                <small v-if="f.data.value.scope.scope === 'grade'">{{ row.className }}</small>
                <small :title="recentText(row)">{{ recentText(row) }}</small>
              </div>
              <b>{{ board.metric === "avg" ? percent(row.avgScoreRate) : signed(row.delta) }}</b>
            </li>
          </ol>
          <p v-else class="board-empty">当前范围还没有可上榜的已阅成绩。</p>
        </section>
      </div>
    </template>
  </section>
</template>
<style scoped>
.cohort-page { min-width: 0; max-width: 100%; }
.cohort-filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr)); gap: 12px; align-items: end; min-width: 0; margin-bottom: 12px; }
.cohort-filters label { display: grid; gap: 4px; min-width: 0; color: #365955; font-size: 13px; }
.cohort-filters :deep(.el-select) { width: 100%; max-width: 100%; min-width: 0; }
.filter-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.range-note, .block-note, .as-of { color: #5d7478; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.board-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; min-width: 0; }
.board-card { min-width: 0; padding: 14px; border: 1px solid #e1ebe8; border-radius: 12px; background: #f8fbfa; }
.board-card h2 { margin: 0 0 6px; font-size: 18px; color: #134e4a; }
.board-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.board-list li { display: grid; grid-template-columns: 32px minmax(0, 1fr) auto; gap: 8px; align-items: start; padding: 8px 0; border-bottom: 1px solid #e6efed; }
.rank-badge { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 50%; background: #e7f4f1; color: #0f766e; font-weight: 700; }
.rank-badge[data-rank="1"] { background: #fef3c7; color: #92400e; }
.board-person { min-width: 0; }
.board-person a { color: #0f766e; font-weight: 650; overflow-wrap: anywhere; }
.board-person small { display: block; color: #6b8286; font-size: 12px; overflow-wrap: anywhere; }
.board-empty { color: #6b8286; }
@media (max-width: 1023px) {
  .board-grid { grid-template-columns: 1fr; }
  .cohort-filters :deep(.el-select__wrapper) { min-height: 44px; }
}
</style>
