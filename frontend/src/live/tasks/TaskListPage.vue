<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { useLiveSession } from "../session";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
import { withReturnTo } from "../navigation/return-to";
import { useTaskList } from "./list-flow";
import { availabilityLabels, formatBeijing } from "./timing";
import { gradingEntry } from "./grading-entry";
const f = useTaskList();
const session = useLiveSession();
const route = useRoute();
function taskPath(taskId: string, tab: string) { return withReturnTo(`/live/teacher/tasks/${taskId}/${tab}`, route); }
function gradeTarget(task: Parameters<typeof gradingEntry>[0]) { return withReturnTo(gradingEntry(task).target, route); }
const fromDate = computed({ get: () => f.form.from ? new Date(f.form.from) : null, set: (value: Date | null) => { f.form.from = value ? value.toISOString() : ""; } });
const toDate = computed({ get: () => f.form.to ? new Date(f.form.to) : null, set: (value: Date | null) => { f.form.to = value ? value.toISOString() : ""; } });
const date = formatBeijing;
</script>
<template>
  <section class="task-list"><PageHeading title="试卷任务" description="按每次实际发布跟进固定名单、收卷状态和任务进度。"><template #actions><router-link :to="withReturnTo('/live/teacher/tasks/new', route)"><el-button type="primary">发布新任务</el-button></router-link></template></PageHeading>
    <el-card shadow="never"><form class="task-filters" @submit.prevent="f.search"><el-input v-model="f.form.keyword" aria-label="任务关键词" placeholder="任务名称关键词" :maxlength="100" clearable /><el-select v-model="f.form.status" aria-label="任务状态筛选" placeholder="全部状态" clearable><el-option value="active" label="开放中" /><el-option value="open" label="未结束（含待开始/已截止）" /><el-option value="closed" label="已结束" /></el-select><SubjectSelect v-model="f.form.subject" mode="filter" aria-label="任务学科筛选" /><el-input v-model="f.form.schoolYear" aria-label="任务学年筛选" placeholder="学年，如2026-2027" clearable /><el-select v-model="f.form.gradeChoice" aria-label="任务年级筛选" placeholder="全部年级" clearable><el-option v-if="f.taughtGrades.value.length" value="teaching" label="任教年级" /><el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" /></el-select><el-select v-model="f.form.classId" aria-label="任务班级筛选" placeholder="当前页关联班级" clearable><el-option v-for="c in f.classes.value" :key="c.classId" :value="c.classId" :label="`${c.schoolYear} ${c.name}`" /><el-option v-if="f.form.classId && !f.classes.value.some(c => c.classId === f.form.classId)" :value="f.form.classId" label="已选历史班级" /></el-select><el-date-picker v-model="fromDate" type="datetime" aria-label="任务发布时间起点" placeholder="发布时间起点（含）" clearable /><el-date-picker v-model="toDate" type="datetime" aria-label="任务发布时间终点" placeholder="发布时间终点（不含）" clearable /><el-select v-if="session.user?.isAdmin" v-model="f.form.owner" aria-label="任务归属"><el-option value="all" label="全部任务" /><el-option value="mine" label="只看我的" /></el-select><el-button type="primary" native-type="submit" :loading="f.loading.value">查询任务</el-button></form><p class="muted">班级和学年来自发布快照。按班级查找任务时，下方收卷与阅卷进度仍是整个任务。</p><el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="task-alert"><el-button link type="primary" @click="f.load">重试读取任务</el-button></el-alert><el-table v-if="f.data.value || !f.error.value" :data="f.data.value?.items ?? []" v-loading="f.loading.value" empty-text="没有符合条件的任务" row-key="taskId"><el-table-column label="任务与试卷" min-width="230"><template #default="{ row }"><router-link :to="taskPath(row.taskId, 'overview')" class="task-entry" :aria-label="`查看任务详情：${row.title}`"><span class="task-title">{{ row.title }}</span><span class="task-summary">{{ row.paperTitle }} · {{ row.subject }}<template v-if="row.readOnly"> · 只读 · {{ row.publishedByName }}</template></span></router-link></template></el-table-column><el-table-column class-name="qj-col-extra" label-class-name="qj-col-extra" label="接收班级（快照）" min-width="180"><template #default="{ row }">{{ row.classes.map((c: any) => c.name).join('、') }}</template></el-table-column><el-table-column label="状态" width="115"><template #default="{ row }"><el-tag :type="f.availability(row) === 'active' ? 'success' : 'info'">{{ availabilityLabels[f.availability(row)] }}</el-tag></template></el-table-column><el-table-column label="收卷" width="100"><template #default="{ row }">{{ row.progress.submitted }} / {{ row.progress.expected }}</template></el-table-column><el-table-column class-name="qj-col-extra" label-class-name="qj-col-extra" label="待阅／已阅" width="110"><template #default="{ row }">{{ row.progress.pending }} / {{ row.progress.graded }}</template></el-table-column><el-table-column class-name="qj-col-extra" label-class-name="qj-col-extra" label="截止时间（北京）" min-width="180"><template #default="{ row }">{{ row.closesAt ? formatBeijing(row.closesAt) : '不限' }}</template></el-table-column><el-table-column class-name="qj-col-extra" label-class-name="qj-col-extra" label="发布时间" min-width="170"><template #default="{ row }">{{ date(row.publishedAt) }}</template></el-table-column><el-table-column label="阅卷与任务" width="200" fixed="right"><template #default="{ row }"><div class="task-action-group"><router-link v-if="gradingEntry(row).available" :to="gradeTarget(row)" class="el-button el-button--primary task-grade-entry">{{ gradingEntry(row).label }}</router-link><el-button v-else disabled class="task-grade-entry">暂无可阅答卷</el-button><div class="task-actions"><router-link :to="taskPath(row.taskId, 'overview')" class="task-action">查看详情</router-link><router-link :to="taskPath(row.taskId, 'collection')" class="task-action">查看收卷</router-link></div></div></template></el-table-column></el-table><el-pagination v-if="f.data.value || !f.error.value" :current-page="f.filters.value.page" :page-size="f.filters.value.pageSize" :page-sizes="[...new Set([f.filters.value.pageSize,20,50,100])].sort((a,b) => a-b)" :total="f.data.value?.total ?? 0" layout="total, sizes, prev, pager, next" @current-change="(page: number) => f.page(page)" @size-change="(size: number) => f.page(1,size)" /></el-card>
  </section>
</template>
<style scoped>
.task-list { min-width: 0; }.task-filters { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12px; }.task-filters > * { min-width: 0; width: 100%; }.task-filters > .el-button { justify-self: end; width: auto; }.task-alert { margin: 20px 0; }.muted { font-size: 12px; line-height: 1.8; margin: 8px 0 16px; }.task-entry {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 64px;
  padding: 12px 8px;
  border-radius: 4px;
  color: inherit;
  text-decoration: none;
}
.task-title { color: #0f766e; font-weight: 600; }
.task-summary { color: #49616a; font-size: 12px; line-height: 1.8; }
.task-entry:hover { background: #eaf5f1; }
.task-entry:hover .task-title,
.task-entry:focus-visible .task-title { text-decoration: underline; }
.task-entry:focus-visible,
.task-action:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.task-action-group { display: grid; gap: 4px; padding: 6px 0; }.task-grade-entry { width: 100%; margin: 0; font-size: 12px; }.task-actions { display: flex; align-items: center; justify-content: center; gap: 8px; }
.task-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  padding: 4px;
  border-radius: 4px;
  color: #0f766e;
  white-space: nowrap;
  text-decoration: none;
}
.task-action:hover { background: #eaf5f1; text-decoration: underline; }.el-pagination { justify-content: flex-end; margin-top: 20px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
</style>
