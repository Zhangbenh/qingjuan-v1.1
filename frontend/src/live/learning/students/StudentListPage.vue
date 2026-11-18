<script setup lang="ts">
import PageHeading from "../../../shared/components/PageHeading.vue";
import LearningNavigation from "../LearningNavigation.vue";
import { formatBeijing } from "../../tasks/timing";
import { useStudentList } from "./list-flow";
const f = useStudentList();
</script>
<template>
  <section class="student-list" data-testid="live-learning-students">
    <PageHeading title="学情分析" description="选择一名学生，查看本人历次发布任务中的成绩与知识点表现。" />
    <LearningNavigation active="students" />
    <el-card shadow="never">
      <div class="section-heading"><div><h2>学生分析</h2><p>包含当前可见班级学生，以及本人历史任务的接收者。统计只纳入本人发布的任务。</p></div><el-button :loading="f.loading.value" @click="f.load">刷新学生列表</el-button></div>
      <form class="student-filters" @submit.prevent="f.search">
        <el-input v-model="f.form.keyword" aria-label="学生姓名学号" placeholder="姓名或学号" :maxlength="100" clearable />
        <el-select v-model="f.form.classId" aria-label="关联班级" placeholder="全部关联班级" clearable><el-option v-for="group in f.data.value?.classes ?? []" :key="group.classId" :value="group.classId" :label="`${group.name} · ${group.schoolYear}${group.current ? '（当前）' : '（历史）'}`" /></el-select>
        <el-button type="primary" native-type="submit" :loading="f.loading.value">查询学生</el-button>
      </form>
      <p class="note">关联班级按当前可见关系或发布时快照匹配。只有历史权限的学生使用本人最近一次任务快照，不展示其当前其他班级或账号维护信息。</p>
      <el-alert v-if="f.error.value" type="error" :title="f.error.value" :closable="false" class="student-error"><span v-if="f.data.value">保留上次结果，请留意列表时间。</span><el-button link type="primary" @click="f.load">重试读取学生</el-button></el-alert>
      <el-table v-if="f.data.value || !f.error.value" :data="f.data.value?.items ?? []" row-key="studentId" v-loading="f.loading.value" empty-text="没有符合条件的授权学生" aria-label="学生分析选择列表">
        <el-table-column label="学生" min-width="150"><template #default="{ row }"><strong>{{ row.name }}</strong><p class="note student-number">{{ row.number }}</p></template></el-table-column>
        <el-table-column label="身份来源" width="115"><template #default="{ row }"><el-tag :type="row.identitySource === 'current' ? 'success' : 'info'">{{ row.identitySource === 'current' ? '当前学生' : '历史快照' }}</el-tag></template></el-table-column>
        <el-table-column label="当前可见班级" min-width="160"><template #default="{ row }">{{ row.currentClass ? `${row.currentClass.name} · ${row.currentClass.schoolYear}` : '无当前可见班级' }}</template></el-table-column>
        <el-table-column label="最近发布时班级" min-width="160"><template #default="{ row }">{{ row.historicalClass ? `${row.historicalClass.name} · ${row.historicalClass.schoolYear}` : '尚无本人任务' }}</template></el-table-column>
        <el-table-column label="本人最近发布" min-width="175"><template #default="{ row }">{{ row.lastTaskAt ? formatBeijing(row.lastTaskAt) : '—' }}</template></el-table-column>
        <el-table-column label="分析" width="135" fixed="right"><template #default="{ row }"><router-link :to="f.target(row)" class="analysis-link">查看学生分析</router-link></template></el-table-column>
      </el-table>
      <div class="list-footer"><span class="note">{{ f.data.value ? `列表更新于 ${formatBeijing(f.data.value.asOf)}` : '等待读取真实数据' }}</span><el-pagination v-if="f.data.value" :current-page="f.filters.value.page" :page-size="f.filters.value.pageSize" :page-sizes="[20,50,100]" :total="f.data.value.total" layout="total, sizes, prev, pager, next" @current-change="(page: number) => f.page(page)" @size-change="(size: number) => f.page(1, size)" /></div>
    </el-card>
  </section>
</template>
<style scoped>
.student-list{min-width:0}.section-heading,.list-footer{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.section-heading h2{font-size:18px;color:#294b47;margin:0}.section-heading p,.note{font-size:12px;line-height:1.8;color:#71878f}.student-filters{display:grid;grid-template-columns:minmax(180px,1fr) minmax(220px,1fr) auto;gap:12px;margin:20px 0 12px}.student-number{margin:5px 0 0;overflow-wrap:anywhere}.student-error{margin:16px 0}.analysis-link{display:inline-flex;align-items:center;color:#0f766e;min-height:36px;padding:6px}.analysis-link:focus-visible{outline:2px solid #0f766e;outline-offset:2px}.list-footer{margin-top:20px}.list-footer .el-pagination{max-width:100%;overflow-x:auto;padding-bottom:4px}.student-list:deep(.el-card__body){min-width:0}
</style>
