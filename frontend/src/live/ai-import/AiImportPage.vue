<script setup lang="ts">
import { onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useAiImportAdminApi, type AiBatchDetail, type AiBatchItem, type AiBatchPage, type AiKey } from "./api";
import { BATCH_DRAWER_SIZE, batchSummaryColumns } from "./drawer-layout";
import { plainStemSummary } from "./stem-preview";
import { formatAiImportTime } from "./time";

const api = useAiImportAdminApi();
const session = useLiveSession();
const page = ref(1);
const batches = shallowRef<AiBatchPage | null>(null);
const keys = shallowRef<AiKey[]>([]);
const detail = shallowRef<AiBatchDetail | null>(null);
const loading = ref(false);
const detailLoading = ref(false);
const error = ref("");
const notice = ref("");
const keyName = ref("");
const creating = ref(false);
const createdKey = ref("");
const createdName = ref("");
const summaryColumns = ref(batchSummaryColumns(typeof window === "undefined" ? 1440 : window.innerWidth));
let sequence = 0;
let controller: AbortController | undefined;

function syncViewport() {
  summaryColumns.value = batchSummaryColumns(window.innerWidth);
}

const statusLabel: Record<string, string> = {
  draft: "草稿",
  sealed: "已封批",
  needs_reseal: "待重新封批",
  confirmed: "已确认",
  withdrawn: "已撤回",
  skipped_duplicate: "跳过重复",
};

function when(value: string | null) {
  return formatAiImportTime(value);
}

function statusType(status: string) {
  if (status === "confirmed") return "success";
  if (status === "draft" || status === "needs_reseal") return "warning";
  if (status === "sealed") return "primary";
  return "info";
}

function hintText(row: AiBatchItem) {
  if (row.status === "skipped_duplicate" || row.duplicateInfo) return "完全重复";
  if (row.warnings.length) return "相似题";
  return "—";
}

function questionTarget(row: AiBatchItem) {
  const questionId = row.questionId || row.duplicateInfo?.questionId;
  if (!questionId) return null;
  const active = row.questionStatus === "active" || row.duplicateInfo?.status === "active";
  return { path: "/live/teacher/questions", query: { status: active ? "active" : "draft", previewId: questionId } };
}

async function load() {
  if (session.user?.isAdmin !== true) return;
  controller?.abort();
  const abort = new AbortController();
  controller = abort;
  const ticket = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const [batchPage, keyPage] = await Promise.all([api.listBatches(page.value, abort.signal), api.listKeys(abort.signal)]);
    if (ticket !== sequence) return;
    batches.value = batchPage;
    keys.value = keyPage.items;
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally {
    if (ticket === sequence) loading.value = false;
  }
}

watch(() => [page.value, session.user?.id], load, { immediate: true });
onMounted(() => {
  syncViewport();
  window.addEventListener("resize", syncViewport);
});
onUnmounted(() => {
  sequence++;
  controller?.abort();
  createdKey.value = "";
  window.removeEventListener("resize", syncViewport);
});

async function openBatch(id: string) {
  error.value = "";
  detailLoading.value = true;
  try {
    detail.value = await api.readBatch(id);
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally {
    detailLoading.value = false;
  }
}

async function createKey() {
  const name = keyName.value.trim();
  if (!name || Array.from(name).length > 100) { error.value = "密钥名称须为1—100字。"; return; }
  creating.value = true;
  error.value = "";
  try {
    const created = await api.createKey(name);
    createdName.value = created.name;
    createdKey.value = created.key;
    keyName.value = "";
    notice.value = "密钥已创建。明文只显示这一次。";
    await load();
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally {
    creating.value = false;
  }
}

async function copyKey() {
  if (!createdKey.value) return;
  await navigator.clipboard.writeText(createdKey.value);
  notice.value = "密钥已复制。关闭窗口后无法再次查看。";
}

function closeKeyDialog() {
  createdKey.value = "";
  createdName.value = "";
}

async function revoke(row: AiKey) {
  try {
    await ElMessageBox.confirm(`作废后，“${row.name}”不能再调用导题接口。已经导入的题目会保留。`, "作废密钥", {
      confirmButtonText: "确认作废",
      cancelButtonText: "取消",
      type: "warning",
      closeOnClickModal: false,
    });
  } catch { return; }
  error.value = "";
  try {
    await api.revokeKey(row.id);
    notice.value = "密钥已作废。";
    await load();
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  }
}
</script>

<template>
  <section class="ai-import-page">
    <TeacherBackLink to="/live/teacher/questions">← 题库</TeacherBackLink>
    <PageHeading title="AI 导题" description="查看导题批次和题目。草稿仍在题库的待校对草稿中确认。密钥只在创建时显示一次。" />
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" class="ai-alert" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="ai-alert">
      <el-button link type="primary" @click="load">重试</el-button>
    </el-alert>

    <el-card shadow="never" class="ai-card">
      <div class="ai-card-heading">
        <div>
          <h2>导题密钥</h2>
          <p class="ai-card-note">密钥绑定当前管理员。明文只在创建时显示一次，列表里不再出现。</p>
        </div>
        <form class="key-form" @submit.prevent="createKey">
          <el-input v-model="keyName" aria-label="密钥名称" placeholder="密钥名称" maxlength="100" />
          <el-button type="primary" native-type="submit" :loading="creating">创建密钥</el-button>
        </form>
      </div>
      <el-table :data="keys" v-loading="loading" empty-text="还没有导题密钥" row-key="id" class="ai-table">
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column label="绑定管理员" min-width="180">
          <template #default="{ row }">{{ row.ownerName }}（{{ row.ownerLoginName }}）</template>
        </el-table-column>
        <el-table-column label="最近使用" min-width="150">
          <template #default="{ row }">{{ when(row.lastUsedAt) }}</template>
        </el-table-column>
        <el-table-column label="创建" min-width="150">
          <template #default="{ row }">{{ when(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="作废" min-width="150">
          <template #default="{ row }">{{ when(row.revokedAt) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="row.revoked ? 'info' : 'success'">{{ row.revoked ? "已作废" : "可用" }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button v-if="!row.revoked" link type="danger" @click="revoke(row)">作废</el-button>
            <span v-else class="ai-muted">—</span>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="ai-card">
      <div class="ai-card-heading">
        <div>
          <h2>导题批次</h2>
          <p class="ai-card-note">点批次编号查看题目。确认草稿请回到题库的待校对草稿。</p>
        </div>
      </div>
      <el-table :data="batches?.items ?? []" v-loading="loading" empty-text="还没有导题批次" row-key="id" class="ai-table">
        <el-table-column label="批次" min-width="150">
          <template #default="{ row }">
            <el-button link type="primary" @click="openBatch(row.id)">{{ row.clientBatchId }}</el-button>
          </template>
        </el-table-column>
        <el-table-column prop="bookName" label="册书" min-width="140" />
        <el-table-column label="状态" width="128" align="center">
          <template #default="{ row }">
            <el-tag class="ai-status-tag" :type="statusType(row.status)">{{ statusLabel[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="totalCount" label="合计" width="72" align="center" />
        <el-table-column prop="draftCount" label="草稿" width="72" align="center" />
        <el-table-column prop="skippedDuplicateCount" label="跳过重复" width="96" align="center" />
        <el-table-column prop="confirmedCount" label="已确认" width="84" align="center" />
        <el-table-column prop="withdrawnCount" label="已撤回" width="84" align="center" />
        <el-table-column label="创建" min-width="150">
          <template #default="{ row }">{{ when(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="封批" min-width="150">
          <template #default="{ row }">{{ when(row.sealedAt) }}</template>
        </el-table-column>
        <el-table-column label="确认" min-width="150">
          <template #default="{ row }">{{ when(row.confirmedAt) }}</template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="batches" class="ai-pagination" :current-page="page" :page-size="20" :total="batches.total" layout="total, prev, pager, next" @current-change="(value: number) => page = value" />
    </el-card>

    <el-drawer :model-value="detail !== null" title="批次题目" :size="BATCH_DRAWER_SIZE" class="ai-batch-drawer" @close="detail = null">
      <div v-loading="detailLoading" class="ai-drawer-body">
        <template v-if="detail">
          <el-alert v-if="detail.status === 'needs_reseal'" title="清单已失效，请让 AI 重新封批。" type="warning" :closable="false" class="ai-alert" />
          <el-descriptions :column="summaryColumns" border class="ai-detail-summary">
            <el-descriptions-item label="批次">{{ detail.clientBatchId }}</el-descriptions-item>
            <el-descriptions-item label="册书">{{ detail.bookName }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag class="ai-status-tag" :type="statusType(detail.status)">{{ statusLabel[detail.status] || detail.status }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="合计">{{ detail.totalCount }}</el-descriptions-item>
            <el-descriptions-item label="草稿">{{ detail.draftCount }}</el-descriptions-item>
            <el-descriptions-item label="跳过重复">{{ detail.skippedDuplicateCount }}</el-descriptions-item>
            <el-descriptions-item label="已确认">{{ detail.confirmedCount }}</el-descriptions-item>
            <el-descriptions-item label="已撤回">{{ detail.withdrawnCount }}</el-descriptions-item>
            <el-descriptions-item label="创建">{{ when(detail.createdAt) }}</el-descriptions-item>
            <el-descriptions-item label="封批">{{ when(detail.sealedAt) }}</el-descriptions-item>
            <el-descriptions-item label="确认">{{ when(detail.confirmedAt) }}</el-descriptions-item>
          </el-descriptions>
          <el-table :data="detail.items" empty-text="这个批次还没有题目" row-key="importKey" table-layout="fixed" class="ai-table ai-item-table">
            <el-table-column prop="importKey" label="题目编号" width="112" />
            <el-table-column label="状态" width="108" align="center">
              <template #default="{ row }">
                <el-tag class="ai-status-tag" :type="statusType(row.status)">{{ statusLabel[row.status] || row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="题干摘要" min-width="160">
              <template #default="{ row }">
                <div class="stem-preview">{{ plainStemSummary(row.stemPreview) || "（无文字题干）" }}</div>
              </template>
            </el-table-column>
            <el-table-column label="提示" width="104" align="center">
              <template #default="{ row }">
                <el-tag v-if="hintText(row) !== '—'" class="ai-status-tag" :type="hintText(row) === '完全重复' ? 'info' : 'warning'">{{ hintText(row) }}</el-tag>
                <span v-else class="ai-muted">—</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="96" align="center">
              <template #default="{ row }">
                <router-link v-if="questionTarget(row)" :to="questionTarget(row)!">查看题目</router-link>
                <span v-else class="ai-muted">—</span>
              </template>
            </el-table-column>
          </el-table>
        </template>
      </div>
    </el-drawer>

    <el-dialog :model-value="createdKey !== ''" title="请立即保存密钥" width="560px" :close-on-click-modal="false" @close="closeKeyDialog">
      <p>密钥“{{ createdName }}”只显示这一次。关闭后系统不再保存明文。</p>
      <el-input :model-value="createdKey" readonly aria-label="新密钥明文" />
      <template #footer>
        <el-button @click="closeKeyDialog">关闭</el-button>
        <el-button type="primary" @click="copyKey">复制密钥</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.ai-import-page { min-width: 0; }
.ai-alert { margin: 16px 0; }
.ai-card { margin-top: 16px; }
.ai-card h2 { margin: 0; font-size: 18px; color: #1f3d38; }
.ai-card-note { margin: 6px 0 0; color: #5d716c; font-size: 13px; line-height: 1.6; }
.ai-card-heading { display: flex; justify-content: space-between; gap: 16px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 16px; }
.key-form { display: flex; gap: 12px; min-width: min(100%, 360px); }
.key-form .el-input { width: 220px; }
.ai-pagination { justify-content: flex-end; margin-top: 16px; }
.ai-detail-summary { margin-bottom: 16px; width: 100%; }
.ai-muted { color: #8aa09a; }
.ai-table :deep(.cell) { white-space: normal; line-height: 1.55; }
.ai-item-table { width: 100%; }
.stem-preview { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.55; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.ai-status-tag { font-weight: 600; }
.ai-status-tag.el-tag--warning { --el-tag-text-color: #8a4b08; --el-tag-bg-color: #fff4de; --el-tag-border-color: #f0d2a0; }
.ai-status-tag.el-tag--success { --el-tag-text-color: #1d6b45; --el-tag-bg-color: #e7f6ee; --el-tag-border-color: #b7dfc8; }
.ai-status-tag.el-tag--info { --el-tag-text-color: #3d524c; --el-tag-bg-color: #eef3f1; --el-tag-border-color: #c9d7d2; }
.ai-status-tag.el-tag--primary { --el-tag-text-color: #0f5f78; --el-tag-bg-color: #e7f4f8; --el-tag-border-color: #b7d7e2; }
a { color: #0f766e; }
:global(.ai-batch-drawer.el-drawer) { max-width: 100%; }
:global(.ai-batch-drawer .el-drawer__body) { min-width: 0; overflow: auto; }
:global(.ai-batch-drawer .ai-drawer-body) { min-width: 0; max-width: 100%; }
:global(.ai-batch-drawer .ai-detail-summary .el-descriptions__table) { width: 100%; table-layout: fixed; }
:global(.ai-batch-drawer .ai-detail-summary .el-descriptions__cell) { overflow-wrap: anywhere; }
:global(.ai-batch-drawer .ai-item-table .el-table__inner-wrapper),
:global(.ai-batch-drawer .ai-item-table .el-scrollbar__wrap) { max-width: 100%; }
</style>
