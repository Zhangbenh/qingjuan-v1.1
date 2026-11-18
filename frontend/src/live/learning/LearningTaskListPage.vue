<script setup lang="ts">
import { computed } from "vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import { availabilityLabels, formatBeijing } from "../tasks/timing";
import LearningNavigation from "./LearningNavigation.vue";
import { useLearningTaskList } from "./list-flow";
const f = useLearningTaskList();
const fromDate = computed({ get: () => f.form.from ? new Date(f.form.from) : null, set: (value: Date | null) => { f.form.from = value ? value.toISOString() : ""; } });
const toDate = computed({ get: () => f.form.to ? new Date(f.form.to) : null, set: (value: Date | null) => { f.form.to = value ? value.toISOString() : ""; } });
</script>
<template>
  <section class="live-learning-task-list" data-testid="live-learning-task-list">
    <PageHeading title="学情分析" description="选择一次发布任务，查看本次试卷的成绩、题目表现和学生逐题明细。" />
    <LearningNavigation active="tasks" />
    <el-card shadow="never">
      <div class="list-heading"><div><h2>试卷分析</h2><p>同一试卷多次发布分别分析。任务未完整阅完时，也可以查看当前收卷和逐题评分情况。</p></div><el-button :loading="f.loading.value" @click="f.load">刷新任务列表</el-button></div>
      <form class="learning-task-filters" @submit.prevent="f.search">
        <el-input v-model="f.form.keyword" aria-label="任务关键词" placeholder="任务名称关键词" :maxlength="100" clearable />
        <el-select v-model="f.form.status" aria-label="任务状态筛选" placeholder="全部任务状态" clearable><el-option value="open" label="未结束（含待开始/已截止）" /><el-option value="closed" label="已结束" /></el-select>
        <el-input v-model="f.form.subject" aria-label="任务学科筛选" placeholder="学科" :maxlength="64" clearable />
        <el-input v-model="f.form.schoolYear" aria-label="任务学年筛选" placeholder="学年，如2026-2027" clearable />
        <el-select v-model="f.form.gradeLevel" aria-label="任务年级筛选" placeholder="全部年级" clearable><el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" /></el-select>
        <el-select v-model="f.form.classId" aria-label="任务班级筛选" placeholder="当前页关联班级" clearable><el-option v-for="group in f.classes.value" :key="group.classId" :value="group.classId" :label="`${group.schoolYear} ${group.name}`" /><el-option v-if="f.form.classId && !f.classes.value.some(group => group.classId === f.form.classId)" :value="f.form.classId" label="已选历史班级" /></el-select>
        <el-date-picker v-model="fromDate" type="datetime" aria-label="任务发布时间起点" placeholder="发布时间起点（含）" clearable />
        <el-date-picker v-model="toDate" type="datetime" aria-label="任务发布时间终点" placeholder="发布时间终点（不含）" clearable />
        <el-button type="primary" native-type="submit" :loading="f.loading.value">查询任务</el-button>
      </form>
      <p class="learning-list-note">班级来自发布时固定名单。班级筛选用于查找任务，表内人数仍为整项任务；进入分析后默认查看所选班级。</p>
      <el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false" class="learning-list-error"><span v-if="f.data.value">保留上次查询结果，请留意列表更新时间。</span><el-button link type="primary" @click="f.load">重试读取任务</el-button></el-alert>
      <el-table v-if="f.data.value || !f.error.value" :data="f.data.value?.items ?? []" v-loading="f.loading.value" row-key="taskId" empty-text="没有符合条件的发布任务" aria-label="试卷分析任务列表">
        <el-table-column label="任务与试卷" min-width="230"><template #default="{ row }"><strong class="learning-task-title">{{ row.title }}</strong><p class="learning-list-secondary">{{ row.paperTitle }} · {{ row.subject }}</p></template></el-table-column>
        <el-table-column label="发布班级（快照）" min-width="170"><template #default="{ row }">{{ row.classes.map((group: any) => group.name).join('、') }}</template></el-table-column>
        <el-table-column label="任务状态" width="115"><template #default="{ row }"><el-tag :type="f.availability(row) === 'active' ? 'success' : 'info'">{{ availabilityLabels[f.availability(row)] }}</el-tag></template></el-table-column>
        <el-table-column label="整任务已交／应交" width="140"><template #default="{ row }">{{ row.progress.submitted }} / {{ row.progress.expected }}</template></el-table-column>
        <el-table-column label="整任务已阅／已交" width="140"><template #default="{ row }">{{ row.progress.graded }} / {{ row.progress.submitted }}</template></el-table-column>
        <el-table-column label="发布时间（北京）" min-width="175"><template #default="{ row }">{{ formatBeijing(row.publishedAt) }}</template></el-table-column>
        <el-table-column label="查看分析" width="190" fixed="right"><template #default="{ row }"><div class="learning-row-actions"><router-link :to="f.analysisTarget(row, 'overview')">统计概览</router-link><router-link :to="f.analysisTarget(row, 'matrix')">成绩矩阵</router-link></div></template></el-table-column>
      </el-table>
      <div v-if="f.data.value" class="list-footer"><span class="learning-list-secondary">列表更新于 {{ formatBeijing(f.data.value.serverNow) }}</span><el-pagination :current-page="f.filters.value.page" :page-size="f.filters.value.pageSize" :page-sizes="[...new Set([f.filters.value.pageSize,20,50,100])].sort((a,b) => a-b)" :total="f.data.value.total" layout="total, sizes, prev, pager, next" aria-label="分析任务分页" @current-change="(page: number) => f.page(page)" @size-change="(size: number) => f.page(1,size)" /></div>
    </el-card>
  </section>
</template>
<style scoped>
.live-learning-task-list{min-width:0;max-width:100%}.list-heading{display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;margin-bottom:20px}.list-heading h2{font-size:18px;color:#294b47;margin:0}.list-heading p,.learning-list-note,.learning-list-secondary{font-size:12px;color:#71878f;line-height:1.8}.list-heading p{margin:8px 0 0}.learning-task-filters{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.learning-task-filters>*{min-width:0;width:100%}.learning-task-filters>.el-button{justify-self:end;width:auto}.learning-list-note{margin:14px 0 20px}.learning-list-error{margin:18px 0}.learning-task-title{display:block;font-size:14px;font-weight:600;color:#315c57;overflow-wrap:anywhere}.learning-list-secondary{margin:5px 0 0;overflow-wrap:anywhere}.learning-row-actions{display:flex;gap:8px;justify-content:center}.learning-row-actions a{display:inline-flex;align-items:center;min-height:36px;padding:6px;color:#0f766e;font-size:13px;white-space:nowrap;border-radius:4px}.learning-row-actions a:hover{background:#edf7f4}.learning-row-actions a:focus-visible{outline:2px solid #0f766e}.list-footer{display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap;margin-top:20px}.list-footer .el-pagination{max-width:100%;overflow-x:auto;padding-bottom:4px}.live-learning-task-list:deep(.el-card__body){min-width:0}
</style>
