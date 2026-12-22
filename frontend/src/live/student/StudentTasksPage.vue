<script setup lang="ts">
import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeading from "../../shared/components/PageHeading.vue";
import { useViewportBand } from "../layout/use-viewport";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import { availabilityAt, beijingInput, useTaskClock } from "../tasks/timing";
import { useStudentApi } from "./api";
import { assertPage, assertView } from "./model";
import StudentLeaderboardPanel from "./StudentLeaderboardPanel.vue";
import type { StudentFilters, StudentPage, StudentSummary } from "./types";

const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useStudentApi();
const band = useViewportBand();
const columnWidth = computed(() => band.value === "desktop"
  ? { title: 108, status: 80, count: 44, score: 48, limit: 64, deadline: 100, action: 108 }
  : band.value === "tablet"
    ? { title: 128, status: 88, count: 48, score: 56, limit: 72, deadline: 132, action: 96 }
    : { title: 160, status: 124, count: 52, score: 64, limit: 84, deadline: 154, action: 122 });
const positive = (value: unknown, fallback: number, max = 1000000) =>
  typeof value === "string" && /^[1-9]\d*$/.test(value) && Number(value) <= max ? Number(value) : fallback;
const filters = computed<StudentFilters>(() => {
  const { keyword, taskStatus, answerStatus } = route.query;
  return {
    page: positive(route.query.page, 1),
    pageSize: positive(route.query.pageSize, 20, 100),
    includeInstructions: true,
    keyword: typeof keyword === "string" ? keyword : "",
    taskStatus: taskStatus === "open" || taskStatus === "closed" ? taskStatus : undefined,
    answerStatus: answerStatus === "not_started" || answerStatus === "draft" || answerStatus === "submitted" ? answerStatus : undefined,
  };
});
const form = reactive({ keyword: "", taskStatus: "", answerStatus: "" });
const showFilters = ref(false);
const filterCount = computed(() => [filters.value.keyword, filters.value.taskStatus, filters.value.answerStatus].filter(Boolean).length);
const data = shallowRef<StudentPage | null>(null), loading = ref(false), error = ref("");
const startingTask = ref<string | null>(null), startError = ref("");
let active = true;
let sequence = 0, controller: AbortController | undefined;
const clock = useTaskClock(() => data.value?.items.flatMap(task =>
  [task.opensAt, task.closesAt, task.effectiveDeadlineAt].filter((value): value is string => value !== null)) ?? [], load);

const views = {
  ready: { label: "可开始", tone: "primary", action: "开始答题", suffix: "", primary: true },
  draft: { label: "答题中", tone: "primary", action: "继续答题", suffix: "/answer", primary: true },
  submitted: { label: "已提交", tone: "success", action: "查看回执", suffix: "/receipt", primary: false },
  scheduled: { label: "待开始", tone: "info", action: "查看任务", suffix: "", primary: false },
  expired: { label: "已截止", tone: "warning", action: "查看任务", suffix: "", primary: false },
  closed: { label: "已结束 · 未提交", tone: "info", action: "查看任务", suffix: "", primary: false },
  collecting: { label: "到时收卷中", tone: "warning", action: "查看任务", suffix: "", primary: false },
} as const;

function taskState(task: StudentSummary, now: number | null): keyof typeof views {
  if (task.answerStatus === "submitted") return "submitted";
  if (task.taskStatus === "closed") return "closed";
  if (task.autoSubmitPending || (task.effectiveDeadlineAt && now !== null && now >= Date.parse(task.effectiveDeadlineAt))) return "collecting";
  const phase = now === null ? task.availability : availabilityAt({ ...task, status: task.taskStatus }, now);
  if (phase === "active") return task.answerStatus === "draft" ? "draft" : "ready";
  return phase;
}
function taskView(task: StudentSummary) { return views[taskState(task, clock.now.value)]; }
function taskTarget(task: StudentSummary) { return `/live/student/tasks/${task.taskId}${taskView(task).suffix}`; }

watch(filters, value => Object.assign(form, {
  keyword: value.keyword,
  taskStatus: value.taskStatus ?? "",
  answerStatus: value.answerStatus ?? "",
}), { immediate: true });

async function load() {
  if (session.checking || session.error || session.user?.role !== "student") return;
  controller?.abort();
  const abort = new AbortController();
  controller = abort;
  const ticket = ++sequence;
  const requested = filters.value;
  loading.value = true;
  error.value = "";
  try {
    const result = await api.list(requested, abort.signal);
    assertPage(result, requested);
    if (ticket === sequence) {
      data.value = result;
      clock.sync(result.serverNow);
    }
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally {
    if (ticket === sequence) loading.value = false;
  }
}
async function begin(task: StudentSummary) {
  if (startingTask.value || session.user?.role !== "student" || session.checking || session.error || taskView(task) !== views.ready) return;
  const owner = session.principalKey, scope = session.scopeEpoch;
  const stillHere = () => active && session.principalKey === owner && session.scopeEpoch === scope;
  startingTask.value = task.taskId;
  startError.value = "";
  try {
    const result = await api.start(task.taskId);
    assertView(result, task.taskId);
    if (!stillHere()) return;
    if (result.answerStatus !== "not_started") {
      await router.push(`/live/student/tasks/${task.taskId}/${result.answerStatus === "draft" ? "answer" : "receipt"}`);
    } else {
      await load();
    }
  } catch (failure) {
    if (!stillHere() || failure instanceof StaleSessionError) return;
    startError.value = `开始状态需核对：${liveErrorMessage(failure)} 请查看列表中的最新状态。`;
    await load();
  } finally {
    startingTask.value = null;
  }
}
function pageQuery(values: { keyword: string; taskStatus?: string; answerStatus?: string }, page: number) {
  return {
    page: String(page),
    pageSize: String(filters.value.pageSize),
    keyword: values.keyword || undefined,
    taskStatus: values.taskStatus || undefined,
    answerStatus: values.answerStatus || undefined,
  };
}
async function search() {
  const old = route.fullPath;
  await router.replace({ query: pageQuery(form, 1) });
  if (old === route.fullPath) await load();
  showFilters.value = false;
}
watch(() => JSON.stringify([filters.value, session.user?.id, session.scopeEpoch]), load, { immediate: true });
onScopeDispose(() => { active = false; sequence++; controller?.abort(); });
</script>

<template>
  <section class="student-home">
    <StudentLeaderboardPanel class="student-home-board" :compact="band !== 'desktop'" />
    <section class="student-tasks">
    <PageHeading title="我的试卷">
      <template #actions>
        <el-button class="student-filter-toggle" :aria-expanded="showFilters" aria-controls="student-task-filters"
          aria-label="筛选" :aria-description="filterCount ? `已应用 ${filterCount} 项筛选` : undefined"
          @click="showFilters = !showFilters">
          筛选 <span v-if="filterCount" class="filter-count" aria-hidden="true">{{ filterCount }}</span>
        </el-button>
      </template>
    </PageHeading>
    <el-card shadow="never">
      <form v-show="showFilters" id="student-task-filters" class="student-filters" @submit.prevent="search">
        <el-input v-model="form.keyword" aria-label="我的试卷关键词" placeholder="任务名称" clearable />
        <el-select v-model="form.answerStatus" aria-label="我的作答状态" placeholder="全部作答状态" clearable>
          <el-option label="未开始" value="not_started" />
          <el-option label="答题中" value="draft" />
          <el-option label="已提交" value="submitted" />
        </el-select>
        <el-button native-type="submit" type="primary" :loading="loading">查询试卷</el-button>
        <el-button :disabled="loading" @click="load">刷新</el-button>
      </form>
      <el-alert v-if="error" :title="error" type="error" :closable="false">
        <el-button link type="primary" @click="load">重试</el-button>
      </el-alert>
      <el-alert v-if="startError" :title="startError" type="warning" class="student-start-notice" @close="startError = ''" />
      <ul v-if="band === 'phone'" class="student-task-cards" v-loading="loading">
        <li v-if="!loading && !(data?.items.length)" class="student-task-empty">{{ filterCount ? '没有符合筛选条件的试卷' : '暂时没有分配给你的试卷' }}</li>
        <li v-for="row in data?.items ?? []" :key="row.taskId" class="student-task-card">
          <div class="student-task-card-title">
            <strong class="student-task-title">{{ row.title }}</strong>
            <el-tag :type="taskView(row).tone" effect="light" class="student-task-status">{{ taskView(row).label }}</el-tag>
          </div>
          <p class="student-task-meta">{{ row.subject }}</p>
          <dl class="student-task-facts">
            <div><dt>题量</dt><dd>{{ row.questionCount }}题</dd></div>
            <div><dt>满分</dt><dd>{{ row.fullScore }}分</dd></div>
            <div>
              <dt>限时</dt>
              <dd>
                <span v-if="row.timeLimitMinutes === null">不限时</span>
                <template v-else>
                  <span>{{ row.timeLimitMinutes }} 分钟</span>
                  <span v-if="taskView(row) === views.ready || taskView(row) === views.scheduled" class="student-task-meta">开始后计时</span>
                </template>
              </dd>
            </div>
            <div><dt>截止</dt><dd>{{ beijingInput(row.effectiveDeadlineAt ?? row.closesAt) || "不限" }}</dd></div>
          </dl>
          <details class="student-task-note">
            <summary>说明</summary>
            <p class="student-task-instructions">{{ row.instructions?.trim() ? row.instructions : "—" }}</p>
          </details>
          <el-button v-if="taskView(row) === views.ready" class="student-task-action" type="primary"
            :loading="startingTask === row.taskId" :disabled="startingTask !== null && startingTask !== row.taskId"
            @click="begin(row)">{{ taskView(row).action }}</el-button>
          <router-link v-else :to="taskTarget(row)" class="el-button student-task-action"
            :class="taskView(row).primary ? 'el-button--primary' : 'el-button--default'">
            {{ taskView(row).action }}
          </router-link>
        </li>
      </ul>
      <el-table v-else :data="data?.items ?? []" row-key="taskId" v-loading="loading"
        :empty-text="filterCount ? '没有符合筛选条件的试卷' : '暂时没有分配给你的试卷'">
        <el-table-column label="试卷" :min-width="columnWidth.title">
          <template #default="{ row }">
            <strong class="student-task-title">{{ row.title }}</strong>
            <p class="student-task-meta">{{ row.subject }}</p>
          </template>
        </el-table-column>
        <el-table-column label="状态" :width="columnWidth.status">
          <template #default="{ row }">
            <el-tag :type="taskView(row).tone" effect="light" class="student-task-status">{{ taskView(row).label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="题量" :width="columnWidth.count" align="center">
          <template #default="{ row }">{{ row.questionCount }}题</template>
        </el-table-column>
        <el-table-column label="满分" :width="columnWidth.score" align="center">
          <template #default="{ row }">{{ row.fullScore }}分</template>
        </el-table-column>
        <el-table-column label="限时" :width="columnWidth.limit">
          <template #default="{ row }">
            <span v-if="row.timeLimitMinutes === null">不限时</span>
            <template v-else>
              <span>{{ row.timeLimitMinutes }} 分钟</span>
              <p v-if="taskView(row) === views.ready || taskView(row) === views.scheduled" class="student-task-meta">开始后计时</p>
            </template>
          </template>
        </el-table-column>
        <el-table-column label="截止时间（北京时间）" :width="columnWidth.deadline">
          <template #default="{ row }">{{ beijingInput(row.effectiveDeadlineAt ?? row.closesAt) || "不限" }}</template>
        </el-table-column>
        <el-table-column label="操作" :width="columnWidth.action" align="center">
          <template #default="{ row }">
            <el-button v-if="taskView(row) === views.ready" class="student-task-action" type="primary"
              :loading="startingTask === row.taskId" :disabled="startingTask !== null && startingTask !== row.taskId"
              @click="begin(row)">{{ taskView(row).action }}</el-button>
            <router-link v-else :to="taskTarget(row)" class="el-button student-task-action"
              :class="taskView(row).primary ? 'el-button--primary' : 'el-button--default'">
              {{ taskView(row).action }}
            </router-link>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="data && (filters.page > 1 || data.total > filters.pageSize)" :current-page="filters.page"
        :page-size="filters.pageSize" :total="data.total" layout="total,prev,pager,next"
        @current-change="(page: number) => router.replace({ query: pageQuery(filters, page) })" />
    </el-card>
    </section>
  </section>
</template>

<style scoped>
.student-home { display: grid; grid-template-columns: minmax(280px, 300px) minmax(0, 1fr); gap: 16px; align-items: start; max-width: 1480px; margin: auto; min-width: 0; }
.student-tasks :deep(.el-card), .student-tasks :deep(.el-table) { max-width: 100%; }
.student-tasks :deep(.el-table__body-wrapper), .student-tasks :deep(.el-table__header-wrapper) { overflow-x: auto; }
@media (min-width: 1024px) {
  .student-tasks :deep(.el-table) { width: 100% !important; max-width: 100%; }
  .student-tasks :deep(.el-table table) { width: 100% !important; table-layout: fixed; }
  .student-tasks :deep(.el-table .cell) { overflow-wrap: anywhere; white-space: normal; }
  .student-tasks .student-task-action { min-width: 0; width: 100%; max-width: 108px; padding-inline: 6px; box-sizing: border-box; }
}
.student-home-board { position: sticky; top: 88px; }
.student-tasks { max-width: none; margin: 0; min-width: 0; }
@media (max-width: 1023px) {
  .student-home { grid-template-columns: minmax(0, 1fr); max-width: 1160px; }
  .student-home-board { position: static; }
}
.student-filter-toggle { min-width: 86px; height: 36px; }
.student-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 16px; padding: 12px; background: #f5f8f8; border-radius: 6px; }
.student-filters .el-input, .student-filters .el-select { flex: 0 1 220px; }
.student-filters .el-button + .el-button { margin-left: 0; }
.filter-count { margin-left: 6px; color: var(--el-color-primary); font-weight: 600; }
.student-start-notice { margin-bottom: 12px; }
.student-tasks :deep(.el-table__cell) { padding: 12px 0; }
.student-tasks :deep(.el-table .cell) { padding-inline: 8px; }
.student-tasks :deep(.el-table .el-table__cell:last-child .cell) { padding-right: 12px; overflow: visible; }
.student-tasks :deep(.el-table__body .el-table__cell) { vertical-align: top; }
.student-task-title { color: #28484c; font-size: 14px; font-weight: 600; overflow-wrap: anywhere; }
.student-task-meta { margin: 4px 0 0; color: #617a83; font-size: 12px; }
.student-task-instructions { margin: 0; color: #45616a; white-space: pre-wrap; overflow-wrap: anywhere; }
.student-task-status { font-weight: 600; }
.student-task-status.el-tag--info { --el-tag-text-color: #52646c; }
.student-task-status.el-tag--success { --el-tag-text-color: #326c53; }
.student-task-status.el-tag--warning { --el-tag-text-color: #89571d; }
.student-task-action { min-width: 92px; text-decoration: none; }
.el-pagination { margin-top: 16px; }
@media (max-width: 767px) {
  :global(body.qj-student .student-filters){ flex-direction: column; align-items: stretch; }
  :global(body.qj-student .student-filters .el-input),
  :global(body.qj-student .student-filters .el-select),
  :global(body.qj-student .student-filters .el-button){ flex: 1 1 auto; width: 100%; min-height: 44px; }
  :global(body.qj-student .student-filter-toggle){ min-height: 44px; }
  :global(body.qj-student .student-task-cards){ list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
  :global(body.qj-student .student-task-card){
    display: grid; gap: 8px; margin: 0; padding: 14px; min-width: 0;
    border: 1px solid #e0e9e5; border-radius: 8px; background: #fff;
  }
  :global(body.qj-student .student-task-card-title){ display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; min-width: 0; }
  :global(body.qj-student .student-task-card-title .student-task-title){ flex: 1 1 auto; min-width: 0; }
  :global(body.qj-student .student-task-facts){ display: grid; gap: 6px; margin: 0; }
  :global(body.qj-student .student-task-facts div){ display: grid; grid-template-columns: 48px minmax(0, 1fr); gap: 8px; align-items: baseline; }
  :global(body.qj-student .student-task-facts dt){ margin: 0; color: #71878f; font-size: 12px; }
  :global(body.qj-student .student-task-facts dd){ margin: 0; min-width: 0; overflow-wrap: anywhere; }
  :global(body.qj-student .student-task-note summary){
    min-height: 44px; display: flex; align-items: center; cursor: pointer; color: #0f766e; font-weight: 600;
  }
  :global(body.qj-student .student-task-card .student-task-action){
    width: 100%; min-height: 44px; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box;
  }
  :global(body.qj-student .student-task-empty){ padding: 24px 8px; color: #71878f; text-align: center; }
}
@media (min-width: 768px) and (max-width: 1023px) {
  :global(body.qj-student .student-tasks .el-table){ width: 100% !important; max-width: 100%; }
  :global(body.qj-student .student-tasks .el-table table){ width: 100% !important; table-layout: fixed; }
  :global(body.qj-student .student-tasks .el-table .cell){ overflow-wrap: anywhere; padding-left: 6px; padding-right: 6px; white-space: normal; }
  :global(body.qj-student .student-task-action){ min-height: 44px; min-width: 0; width: 100%; padding-inline: 4px; }
}
</style>
