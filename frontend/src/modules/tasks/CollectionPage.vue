<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useResource } from "../../shared/composables/useResource";
import { loadCollection } from "./flows";
const route = useRoute(),
  router = useRouter();
const resource = useResource(() =>
  loadCollection(
    String(route.params.taskId),
    String(route.query.classId || "") || undefined,
  ),
);
const classId = computed({
  get: () => String(route.query.classId || ""),
  set: (v) =>
    router.replace({ query: { ...route.query, classId: v || undefined } }),
});
const status = computed({
  get: () => String(route.query.status || ""),
  set: (v) =>
    router.replace({ query: { ...route.query, status: v || undefined } }),
});
watch(() => [route.params.taskId, route.query.classId], resource.reload);
const rows = computed(
  () =>
    resource.data.value?.rows.filter(
      (row) =>
        !status.value ||
        (status.value === "unstarted" && !row.attempt) ||
        (status.value === "draft" && row.attempt?.status === "draft") ||
        (status.value === "submitted" && row.attempt?.status === "submitted") ||
        (status.value === "pending" &&
          row.attempt?.status === "submitted" &&
          row.totalScore === null) ||
        (status.value === "graded" && row.totalScore !== null),
    ) || [],
);
const counts = computed(() => {
  const all = resource.data.value?.rows || [];
  return {
    expected: all.length,
    submitted: all.filter((r) => r.attempt?.status === "submitted").length,
    draft: all.filter((r) => r.attempt?.status === "draft").length,
  };
});
function open(attemptId: string) {
  router.push({
    path: `/demo/teacher/tasks/${route.params.taskId}/grading`,
    query: { classId: classId.value || undefined, attemptId, filter: "all" },
  });
}
</script>
<template>
  <div>
    <el-alert
      v-if="resource.error.value"
      :title="resource.error.value"
      type="error"
      ><el-button link @click="resource.reload">重试</el-button></el-alert
    >
    <div class="collection-summary">
      <span
        >应交 <b>{{ counts.expected }}</b> 份</span
      ><span
        >已交 <b>{{ counts.submitted }}</b> 份</span
      ><span
        >答题中 <b>{{ counts.draft }}</b> 人</span
      ><span
        >未开始
        <b>{{ counts.expected - counts.submitted - counts.draft }}</b> 人</span
      >
    </div>
    <section class="panel">
      <div class="toolbar">
        <el-select
          v-model="classId"
          clearable
          placeholder="全部班级"
          aria-label="收卷班级"
          ><el-option
            v-for="c in resource.data.value?.classes.filter((c) =>
              resource.data.value?.task.classIds.includes(c.id),
            )"
            :key="c.id"
            :label="c.name"
            :value="c.id" /></el-select
        ><el-select
          v-model="status"
          clearable
          placeholder="全部作答状态"
          aria-label="作答状态"
          ><el-option
            v-for="s in [
              { label: '未开始', value: 'unstarted' },
              { label: '答题中', value: 'draft' },
              { label: '已提交', value: 'submitted' },
              { label: '待阅', value: 'pending' },
              { label: '已阅', value: 'graded' },
            ]"
            :key="s.value"
            :label="s.label"
            :value="s.value" /></el-select
        ><span class="spacer" /><el-button
          @click="resource.reload"
          :loading="resource.loading.value"
          >刷新收卷</el-button
        >
      </div>
      <el-table
        :data="rows"
        v-loading="resource.loading.value && !resource.data.value"
        empty-text="没有符合条件的学生"
        ><el-table-column label="学生" min-width="140"
          ><template #default="{ row }"
            ><span class="table-title">{{ row.student.name }}</span>
            <div class="table-subtitle">{{ row.student.number }}</div></template
          ></el-table-column
        ><el-table-column label="班级" min-width="130"
          ><template #default="{ row }">{{
            resource.data.value?.classes.find(
              (c) => c.id === row.student.classId,
            )?.name || "发布时名单"
          }}</template></el-table-column
        ><el-table-column label="作答状态" width="110"
          ><template #default="{ row }"
            ><span
              class="status-tag"
              :class="
                !row.attempt
                  ? 'closed'
                  : row.attempt.status === 'draft'
                    ? 'draft'
                    : 'open'
              "
              >{{
                !row.attempt
                  ? "未开始"
                  : row.attempt.status === "draft"
                    ? "答题中"
                    : "已提交"
              }}</span
            ></template
          ></el-table-column
        ><el-table-column label="提交时间" min-width="160"
          ><template #default="{ row }">{{
            row.attempt?.submittedAt
              ? new Date(row.attempt.submittedAt).toLocaleString("zh-CN")
              : "—"
          }}</template></el-table-column
        ><el-table-column label="评分进度" width="120"
          ><template #default="{ row }"
            ><span v-if="row.attempt?.status === 'submitted'"
              >{{ row.gradedCount }} / {{ row.totalQuestions }} 题</span
            ><span v-else class="muted">尚未提交</span></template
          ></el-table-column
        ><el-table-column label="总分" width="90"
          ><template #default="{ row }"
            ><span v-if="row.totalScore !== null" class="number-font">{{
              row.totalScore
            }}</span
            ><span v-else class="muted">{{
              row.attempt?.status === "submitted" ? "待阅" : "—"
            }}</span></template
          ></el-table-column
        ><el-table-column label="操作" width="110" fixed="right"
          ><template #default="{ row }"
            ><el-button
              v-if="row.attempt?.status === 'submitted'"
              link
              type="primary"
              @click="open(row.attempt.id)"
              >{{
                row.totalScore === null ? "进入阅卷" : "查看答案"
              }}</el-button
            ><span v-else class="muted">等待提交</span></template
          ></el-table-column
        ></el-table
      >
      <p class="screen-note">
        学生名单来自本次发布时的快照。未提交的草稿不算收卷，待阅试卷不显示为零分。
      </p>
    </section>
  </div>
</template>
<style scoped>
.collection-summary {
  display: flex;
  gap: 28px;
  padding: 0 0 20px;
  color: #87979f;
  font-size: 12px;
}
.collection-summary b {
  font-size: 16px;
  font-weight: 550;
  color: #375b5e;
  margin: 0 4px;
}
</style>
