<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Plus, ArrowRight } from "@element-plus/icons-vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import { useResource } from "../../shared/composables/useResource";
import { loadTaskList } from "./flows";
const route = useRoute(),
  router = useRouter(),
  resource = useResource(loadTaskList);
const search = computed({
    get: () => String(route.query.search || ""),
    set: (value) =>
      router.replace({ query: { ...route.query, search: value || undefined } }),
  }),
  status = computed({
    get: () => String(route.query.status || ""),
    set: (value) =>
      router.replace({ query: { ...route.query, status: value || undefined } }),
  });
const items = computed(
  () =>
    resource.data.value?.summaries.filter(
      (s) =>
        (!status.value || s.task.status === status.value) &&
        s.task.title.includes(search.value),
    ) || [],
);
const date = (x: string) =>
  new Date(x).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
</script>
<template>
  <div class="app-page">
    <PageHeading
      eyebrow="ASSIGNMENTS"
      title="试卷任务"
      description="一次发卷，一个完整的教学记录。收卷、阅卷和分析围绕同一任务展开。"
      ><template #actions
        ><el-button
          type="primary"
          :icon="Plus"
          @click="router.push('/demo/teacher/publish')"
          >发布试卷</el-button
        ></template
      ></PageHeading
    ><el-alert
      v-if="resource.error.value"
      type="error"
      :title="resource.error.value"
      ><el-button link @click="resource.reload">重试</el-button></el-alert
    >
    <section class="panel">
      <div class="toolbar">
        <el-input
          v-model="search"
          clearable
          placeholder="搜索任务名称"
          aria-label="搜索任务名称"
        /><el-select
          v-model="status"
          aria-label="任务状态"
          clearable
          placeholder="全部状态"
          ><el-option label="进行中" value="open" /><el-option
            label="已结束"
            value="closed" /></el-select
        ><span class="spacer" /><span class="muted"
          >{{ items.length }} 个任务</span
        >
      </div>
      <el-table
        :data="items"
        v-loading="resource.loading.value"
        empty-text="没有符合条件的任务"
        ><el-table-column label="任务名称" min-width="250"
          ><template #default="{ row }"
            ><router-link
              :to="`/demo/teacher/tasks/${row.task.id}/overview`"
              class="table-title"
              >{{ row.task.title }}</router-link
            >
            <div class="table-subtitle">
              {{ row.task.paper.title }}
            </div></template
          ></el-table-column
        ><el-table-column label="班级" min-width="140"
          ><template #default="{ row }">{{
            row.task.classIds
              .map(
                (id: string) =>
                  resource.data.value?.classes.find((c) => c.id === id)?.name ||
                  "班级快照",
              )
              .join("、")
          }}</template></el-table-column
        ><el-table-column label="状态" width="95"
          ><template #default="{ row }"
            ><span class="status-tag dot" :class="row.task.status">{{
              row.task.status === "open" ? "进行中" : "已结束"
            }}</span></template
          ></el-table-column
        ><el-table-column label="收卷" width="90"
          ><template #default="{ row }"
            >{{ row.analysis.stats.submitted }} /
            {{ row.analysis.stats.expected }}</template
          ></el-table-column
        ><el-table-column label="待阅" width="70"
          ><template #default="{ row }"
            ><span
              :style="{ color: row.analysis.stats.pending ? '#b28435' : '' }"
              >{{ row.analysis.stats.pending }}</span
            ></template
          ></el-table-column
        ><el-table-column label="发布时间" width="120"
          ><template #default="{ row }">{{
            date(row.task.publishedAt)
          }}</template></el-table-column
        ><el-table-column label="操作" width="130" fixed="right"
          ><template #default="{ row }"
            ><el-button
              link
              type="primary"
              @click="router.push(`/demo/teacher/tasks/${row.task.id}/overview`)"
              >进入任务
              <el-icon
                ><ArrowRight /></el-icon></el-button></template></el-table-column
      ></el-table>
    </section>
  </div>
</template>
