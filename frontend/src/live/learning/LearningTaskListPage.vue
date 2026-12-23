<script setup lang="ts">
import { computed, ref } from "vue";
import { Refresh, Search } from "@element-plus/icons-vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import type { TaskClass } from "../tasks/types";
import LearningNavigation from "./LearningNavigation.vue";
import { useLearningTaskList } from "./list-flow";
const f = useLearningTaskList();
const fromDate = computed({ get: () => f.form.from ? new Date(f.form.from) : null, set: (value: Date | null) => { f.form.from = value ? value.toISOString() : ""; } });
const toDate = computed({ get: () => f.form.to ? new Date(f.form.to) : null, set: (value: Date | null) => { f.form.to = value ? value.toISOString() : ""; } });
const showAdvanced = ref(false);
const advancedCount = computed(() => {
  const { status, subject, schoolYear, from, to } = f.filters.value;
  return [status, subject, schoolYear, from, to].filter(Boolean).length;
});
const filtered = computed(() => !!(f.filters.value.keyword || f.filters.value.classId || advancedCount.value));
const refreshTitle = computed(() => f.data.value ? `列表更新于 ${formatBeijing(f.data.value.serverNow)}` : "刷新任务列表");
</script>
<template>
  <section class="live-learning-task-list" data-testid="live-learning-task-list">
    <PageHeading class="learning-heading" title="学情分析" />
    <LearningNavigation active="tasks" />
    <el-card shadow="never">
      <div class="list-toolbar">
        <h2>{{ filtered ? '发布任务' : '最近发布' }}</h2>
        <form class="learning-task-filters" @submit.prevent="f.search">
          <div class="filter-bar">
            <el-input v-model="f.form.keyword" class="task-search" :prefix-icon="Search" aria-label="任务关键词" placeholder="搜索任务名称" :maxlength="100" clearable />
            <el-select v-model="f.form.classId" class="task-class" aria-label="任务班级筛选" placeholder="全部班级" clearable>
              <el-option v-for="group in f.classes.value" :key="group.classId" :value="group.classId" :label="`${group.schoolYear} ${group.name}`" />
              <el-option v-if="f.form.classId && !f.classes.value.some(group => group.classId === f.form.classId)" :value="f.form.classId" label="已选历史班级" />
            </el-select>
            <el-select v-model="f.form.gradeChoice" class="task-grade" aria-label="任务年级筛选" placeholder="全部年级" clearable>
              <el-option v-if="f.taughtGrades.value.length" value="teaching" label="任教年级" />
              <el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" />
            </el-select>
            <el-button :aria-expanded="showAdvanced" aria-controls="learning-advanced-filters" aria-label="更多筛选"
              :aria-description="advancedCount ? `已应用 ${advancedCount} 项筛选` : undefined" @click="showAdvanced = !showAdvanced">
              更多筛选<span v-if="advancedCount" class="filter-count" aria-hidden="true">{{ advancedCount }}</span>
            </el-button>
            <el-button native-type="submit" :disabled="f.loading.value" :aria-busy="f.loading.value">查询任务</el-button>
            <el-button :icon="Refresh" circle :disabled="f.loading.value" aria-label="刷新任务列表" :title="refreshTitle" @click="f.load" />
          </div>
          <div v-show="showAdvanced" id="learning-advanced-filters" class="advanced-filters">
            <el-select v-model="f.form.status" aria-label="任务状态筛选" placeholder="全部任务状态" clearable>
              <el-option value="open" label="未结束（含待开始/已截止）" /><el-option value="closed" label="已结束" />
            </el-select>
            <SubjectSelect v-model="f.form.subject" mode="filter" aria-label="任务学科筛选" />
            <el-input v-model="f.form.schoolYear" aria-label="任务学年筛选" placeholder="学年，如2026-2027" clearable />
            <el-date-picker v-model="fromDate" type="datetime" aria-label="任务发布时间起点" placeholder="发布时间起点（含）" clearable />
            <el-date-picker v-model="toDate" type="datetime" aria-label="任务发布时间终点" placeholder="发布时间终点（不含）" clearable />
          </div>
        </form>
      </div>
      <p v-if="f.filters.value.classId" class="learning-list-note">列表显示整项任务的进度，进入分析后默认查看所选班级。</p>
      <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="learning-list-error">
        <span v-if="f.data.value">当前显示 {{ formatBeijing(f.data.value.serverNow) }} 的查询结果。</span>
        <el-button link type="primary" @click="f.load">重试读取任务</el-button>
      </el-alert>
      <el-table v-if="f.data.value || !f.error.value" :data="f.data.value?.items ?? []" v-loading="f.loading.value" row-key="taskId" empty-text="没有符合条件的发布任务" aria-label="试卷分析任务列表">
        <el-table-column label="任务" min-width="175">
          <template #default="{ row }">
            <strong class="learning-task-title">{{ row.title }}</strong>
            <div class="task-meta">
              <span><template v-if="row.paperTitle !== row.title">{{ row.paperTitle }} · </template>{{ row.subject }}</span>
              <el-tag size="small" effect="plain" :type="f.availability(row) === 'active' ? 'success' : 'info'">{{ availabilityLabels[f.availability(row)] }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="发布班级" min-width="110">
          <template #default="{ row }">{{ row.classes.map((group: TaskClass) => group.name).join('、') }}</template>
        </el-table-column>
        <el-table-column label="整任务进度" width="170">
          <template #default="{ row }">
            <span class="task-progress">已交 {{ row.progress.submitted }}/{{ row.progress.expected }} · 已阅 {{ row.progress.graded }}/{{ row.progress.submitted }}</span>
          </template>
        </el-table-column>
        <el-table-column label="发布时间（北京）" width="145" class-name="qj-col-extra" label-class-name="qj-col-extra">
          <template #default="{ row }">
            <time :datetime="row.publishedAt" :title="formatBeijing(row.publishedAt)">{{ formatBeijing(row.publishedAt).slice(0, 16) }}</time>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="108" fixed="right" align="right">
          <template #default="{ row }">
            <router-link class="learning-row-action" :to="f.analysisTarget(row)">查看分析</router-link>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="f.data.value && f.data.value.total > Math.min(f.filters.value.pageSize, 20)" class="list-footer">
        <el-pagination :current-page="f.filters.value.page" :page-size="f.filters.value.pageSize"
          :page-sizes="[...new Set([f.filters.value.pageSize, 20, 50, 100])].sort((a, b) => a - b)"
          :total="f.data.value.total" layout="total, sizes, prev, pager, next" aria-label="分析任务分页"
          @current-change="(page: number) => f.page(page)" @size-change="(size: number) => f.page(1, size)" />
      </div>
    </el-card>
  </section>
</template>
<style scoped>
.live-learning-task-list { min-width: 0; }
.learning-heading { margin-bottom: 4px; }
.live-learning-task-list :deep(.el-card__body) { min-width: 0; padding: 16px 20px; }
.list-toolbar { display: flex; align-items: flex-start; gap: 12px 24px; margin-bottom: 14px; }
.list-toolbar h2 { margin: 0; color: #294b47; font-size: 17px; line-height: 32px; white-space: nowrap; }
.learning-task-filters { flex: 1; min-width: 0; }
.filter-bar { display: flex; justify-content: flex-end; align-items: center; gap: 8px; }
.filter-bar .task-search { flex: 1 1 160px; min-width: 105px; max-width: 250px; }
.filter-bar .task-class { flex: 0 1 170px; min-width: 105px; }
.filter-bar .task-grade { flex: 0 1 140px; min-width: 105px; }
.filter-bar .el-button { flex-shrink: 0; margin: 0; }
.filter-count { margin-left: 5px; padding: 1px 5px; border-radius: 4px; background: #e5f4ef; color: #0f665b; font-size: 11px; }
.advanced-filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 10px; padding: 10px; border-radius: 6px; background: #f4f8f7; }
.advanced-filters > * { min-width: 0; width: 100%; }
.learning-list-note { margin: 0 0 10px; color: #536d70; font-size: 12px; line-height: 1.6; }
.learning-list-error { margin-bottom: 12px; }
.learning-task-title { display: block; color: #254741; font-size: 14px; font-weight: 650; overflow-wrap: anywhere; }
.task-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 3px 6px; margin-top: 4px; color: #586e72; font-size: 12px; overflow-wrap: anywhere; }
.task-progress { font-variant-numeric: tabular-nums; }
.learning-row-action { display: inline-flex; align-items: center; min-height: 30px; padding: 0 8px; border-radius: 4px; background: #eaf5f1; color: #0e665c; font-size: 13px; font-weight: 600; text-decoration: none; white-space: nowrap; }
.learning-row-action:hover { background: #daeee8; }
.learning-row-action:focus-visible { outline: 2px solid #0f766e; }
.list-footer { display: flex; justify-content: flex-end; margin-top: 12px; }
.list-footer .el-pagination { max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
</style>
