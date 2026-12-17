<script setup lang="ts">
import { onUnmounted, ref, shallowRef, watch } from "vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useAdminApi, type AuditPage } from "./api";

const api = useAdminApi();
const session = useLiveSession();
const page = ref(1);
const data = shallowRef<AuditPage | null>(null);
const loading = ref(false);
const error = ref("");
let sequence = 0;
let controller: AbortController | undefined;

async function load() {
  if (session.user?.isAdmin !== true) return;
  controller?.abort();
  const abort = new AbortController();
  controller = abort;
  const ticket = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const result = await api.auditLog({ page: page.value, pageSize: 20 }, abort.signal);
    if (ticket === sequence) data.value = result;
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally { if (ticket === sequence) loading.value = false; }
}
watch(() => [page.value, session.user?.id], load, { immediate: true });
onUnmounted(() => { sequence++; controller?.abort(); });

function detailText(row: { action: string; detail: Record<string, unknown> }) {
  if (row.action === "class.rollover" || row.action === "class.rollover.undo") {
    const summary = row.detail.summary;
    const counts = summary && typeof summary === "object" ? summary as Record<string, unknown> : {};
    return `${row.detail.sourceYear ?? ""} → ${row.detail.targetYear ?? ""}，升年级 ${counts.promotedClasses ?? 0} 个班，毕业 ${counts.graduatedClasses ?? 0} 个班`;
  }
  const text = Object.entries(row.detail).map(([key, value]) => `${key}: ${typeof value === "string" ? value : JSON.stringify(value)}`).join("；");
  return text.length > 180 ? `${text.slice(0, 180)}…` : text;
}
</script>

<template>
  <section>
    <PageHeading title="操作记录" description="记录谁在何时对教师、班级、名单、知识点和题库做了管理操作。记录里没有密码。" />
    <el-alert v-if="error" :title="error" type="error" :closable="false"><el-button link type="primary" @click="load">重试</el-button></el-alert>
    <el-card shadow="never">
      <el-table :data="data?.items ?? []" v-loading="loading" empty-text="还没有操作记录" row-key="id">
        <el-table-column label="时间" min-width="180"><template #default="{ row }">{{ row.createdAt }}</template></el-table-column>
        <el-table-column prop="actorName" label="操作者" width="140" />
        <el-table-column prop="action" label="动作" min-width="180" />
        <el-table-column prop="targetType" label="对象" width="120" class-name="qj-col-extra" label-class-name="qj-col-extra" />
        <el-table-column label="说明" min-width="240"><template #default="{ row }">{{ detailText(row) }}</template></el-table-column>
      </el-table>
      <el-pagination v-if="data" class="admin-pagination" :current-page="page" :page-size="20" :total="data.total" layout="total, prev, pager, next" @current-change="(value: number) => { page = value; }" />
    </el-card>
  </section>
</template>

<style scoped>
.admin-pagination { justify-content: flex-end; margin-top: 16px; }
</style>
