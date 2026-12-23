<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "./session";
import { StaleSessionError, liveErrorMessage } from "./http";
import { classFiltersFromQuery, classFiltersQuery, validSchoolYear } from "./class-filters";
import type { ClassPage } from "./types";
import { useRosterApi } from "./roster/api";
import CreateClassDialog from "./roster/CreateClassDialog.vue";
import RolloverDialog from "./roster/RolloverDialog.vue";
import RolloverHistoryDialog from "./roster/RolloverHistoryDialog.vue";
import PageHeading from "../shared/components/PageHeading.vue";
import { rolloverQueryRequestsOpen } from "./roster/reminder";
import { withReturnTo } from "./navigation/return-to";

const session = useLiveSession();
const api = useRosterApi();
const creating = ref(false);
const rolling = ref(false);
const history = ref(false);
const route = useRoute();
const router = useRouter();
const filters = computed(() => classFiltersFromQuery(route.query));
const pageSizes = computed(() => [...new Set([filters.value.pageSize, 20, 50, 100])].sort((a, b) => a - b));
const form = reactive({ keyword: "", schoolYear: "", gradeLevel: undefined as number | undefined, status: "active" as "active" | "archived" | "all", scope: "visible" as "visible" | "managed" | "teaching" });
const data = shallowRef<ClassPage | null>(null);
const loading = ref(false);
const error = ref("");
const filterError = ref("");
let sequence = 0;
let controller: AbortController | undefined;
watch(filters, (value) => Object.assign(form, { ...value, schoolYear: value.schoolYear ?? "", gradeLevel: value.gradeLevel }), { immediate: true });
async function load() {
  controller?.abort();
  const ticket = ++sequence;
  data.value = null;
  error.value = "";
  if (session.user?.role !== "teacher") { loading.value = false; return; }
  const abort = new AbortController();
  controller = abort;
  loading.value = true;
  try {
    const result = await api.listClasses(filters.value, abort.signal);
    if (ticket === sequence && !abort.signal.aborted) data.value = result;
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally { if (ticket === sequence) loading.value = false; }
}
watch(() => [route.fullPath, session.user?.id, session.scopeEpoch], load, { immediate: true });
watch(() => [route.query.openRollover, session.user?.id, session.user?.isAdmin], () => {
  if (!rolloverQueryRequestsOpen(route.query.openRollover) || session.user?.isAdmin !== true) return;
  rolling.value = true;
  const query = { ...route.query };
  delete query.openRollover;
  void router.replace({ path: route.path, query });
}, { immediate: true });
onUnmounted(() => { sequence++; controller?.abort(); });
async function search() {
  filterError.value = "";
  const schoolYear = form.schoolYear.trim();
  if (schoolYear && !validSchoolYear(schoolYear)) { filterError.value = "学年请填写连续的两个年份，例如2026-2027。"; return; }
  const query = classFiltersQuery({ ...filters.value, ...form, schoolYear: schoolYear || undefined, page: 1 });
  const previousPath = route.fullPath;
  await router.replace({ query });
  if (route.fullPath === previousPath) await load();
}
function pageChange(page: number) { void router.replace({ query: classFiltersQuery({ ...filters.value, page }) }); }
function sizeChange(pageSize: number) { void router.replace({ query: classFiltersQuery({ ...filters.value, pageSize, page: 1 }) }); }
</script>

<template>
  <section class="classes-page">
    <PageHeading class="classes-heading" title="班级" description="管理员维护全部班级。普通教师查看任教班级。">
      <template #actions>
        <template v-if="session.user?.isAdmin">
          <el-button @click="history = true">操作记录</el-button>
          <el-button type="primary" @click="rolling = true">升年级</el-button>
          <el-button type="primary" @click="creating = true">新建班级</el-button>
        </template>
      </template>
    </PageHeading>
    <el-card shadow="never" class="classes-panel">
      <form @submit.prevent="search" class="class-filters" aria-label="筛选班级">
        <el-input v-model="form.keyword" aria-label="班级关键词" placeholder="班级关键词" :maxlength="100" clearable />
        <el-input v-model="form.schoolYear" aria-label="学年" placeholder="学年，如2026-2027" :maxlength="9" clearable />
        <el-select v-model="form.gradeLevel" aria-label="年级" placeholder="全部年级" clearable><el-option v-for="n in 12" :key="n" :value="n" :label="`${n}年级`" /></el-select>
        <el-select v-model="form.status" aria-label="班级状态"><el-option value="active" label="在用班级" /><el-option value="archived" label="已归档" /><el-option value="all" label="全部状态" /></el-select>
        <el-select v-model="form.scope" aria-label="班级范围"><el-option value="visible" label="可见班级" /><el-option v-if="session.user?.isAdmin" value="managed" label="全部班级" /><el-option value="teaching" label="我任教的" /></el-select>
        <el-button native-type="submit" type="primary" :loading="loading">查询</el-button>
      </form>
      <el-alert v-if="filterError" :title="filterError" type="warning" :closable="false" class="class-alert" />
      <el-alert v-if="error" :title="error" type="error" :closable="false" class="class-alert" role="alert"><el-button link type="primary" @click="load">重试查询</el-button></el-alert>
      <el-table v-if="!error" v-loading="loading" :data="data?.items ?? []" empty-text="没有符合条件的班级" aria-label="班级列表">
        <el-table-column prop="name" label="班级" min-width="170" />
        <el-table-column prop="schoolYear" label="学年" width="130" />
        <el-table-column label="年级" width="80"><template #default="{ row }">{{ row.gradeLevel }}年级</template></el-table-column>
        <el-table-column label="我的关系" width="110" class-name="qj-col-extra" label-class-name="qj-col-extra"><template #default="{ row }">{{ row.allowedActions.includes('manageRoster') ? '管理员' : '任课教师' }}</template></el-table-column>
        <el-table-column prop="studentCount" label="在籍人数" width="100" />
        <el-table-column prop="eligibleStudentCount" label="可发布人数" width="110" class-name="qj-col-extra" label-class-name="qj-col-extra" />
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '在用' : '已归档' }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="100"><template #default="{ row }"><el-button link type="primary" @click="router.push(withReturnTo(`/live/teacher/classes/${row.id}`, route))">进入班级</el-button></template></el-table-column>
      </el-table>
      <div v-if="!error" class="class-pagination"><el-pagination :current-page="filters.page" :page-size="filters.pageSize" :page-sizes="pageSizes" :total="data?.total ?? 0" layout="total, sizes, prev, pager, next" @current-change="pageChange" @size-change="sizeChange" /></div>
    </el-card>
  </section>
  <CreateClassDialog v-model="creating" @saved="load" />
  <RolloverDialog v-model="rolling" @done="load" />
  <RolloverHistoryDialog v-model="history" @done="load" />
</template>

<style scoped>
.classes-page { min-width: 0; }
.classes-panel { min-width: 0; }
.class-filters { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1.2fr) repeat(3, minmax(0, .9fr)) auto; gap: 12px; margin-bottom: 24px; }
.class-filters > * { min-width: 0; }
.class-alert { margin-bottom: 20px; }
.class-pagination { display: flex; justify-content: flex-end; margin-top: 24px; overflow-x: auto; padding-bottom: 4px; }
.classes-heading { flex-wrap: wrap; }
.classes-heading :deep(.heading-actions) { padding-top: 4px; }
@media (max-width: 1440px) {
  .class-filters { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .class-filters > .el-button { justify-self: start; margin-left: 0; }
}
</style>
