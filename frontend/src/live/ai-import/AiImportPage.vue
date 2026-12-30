<script setup lang="ts">
import { onUnmounted, ref, shallowRef, watch } from "vue";
import { ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useAiImportAdminApi, type AiBatchDetail, type AiBatchPage, type AiKey } from "./api";

const api = useAiImportAdminApi();
const session = useLiveSession();
const page = ref(1);
const batches = shallowRef<AiBatchPage | null>(null);
const keys = shallowRef<AiKey[]>([]);
const detail = shallowRef<AiBatchDetail | null>(null);
const loading = ref(false);
const error = ref("");
const notice = ref("");
const keyName = ref("");
const creating = ref(false);
const createdKey = ref("");
const createdName = ref("");
let sequence = 0;
let controller: AbortController | undefined;

const statusLabel: Record<string, string> = {
  draft: "草稿",
  sealed: "已封批",
  confirmed: "已确认",
  withdrawn: "已撤回",
  skipped_duplicate: "跳过重复",
};

function when(value: string | null) {
  return value ? value.replace("T", " ").replace("Z", "") : "—";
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
onUnmounted(() => { sequence++; controller?.abort(); createdKey.value = ""; });

async function openBatch(id: string) {
  error.value = "";
  try {
    detail.value = await api.readBatch(id);
  } catch (failure) {
    if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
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

function warningText(warnings: unknown[]) {
  if (!warnings.length) return "—";
  return warnings.map((item) => typeof item === "string" ? item : JSON.stringify(item)).join("；");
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
        <h2>导题密钥</h2>
        <form class="key-form" @submit.prevent="createKey">
          <el-input v-model="keyName" aria-label="密钥名称" placeholder="密钥名称" maxlength="100" />
          <el-button type="primary" native-type="submit" :loading="creating">创建密钥</el-button>
        </form>
      </div>
      <el-table :data="keys" v-loading="loading" empty-text="还没有导题密钥" row-key="id">
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column label="绑定管理员" min-width="140">
          <template #default="{ row }">{{ row.ownerName }}（{{ row.ownerLoginName }}）</template>
        </el-table-column>
        <el-table-column label="最近使用" min-width="180">
          <template #default="{ row }">{{ when(row.lastUsedAt) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.revoked ? 'info' : 'success'">{{ row.revoked ? "已作废" : "可用" }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button v-if="!row.revoked" link type="danger" @click="revoke(row)">作废</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="ai-card">
      <h2>导题批次</h2>
      <el-table :data="batches?.items ?? []" v-loading="loading" empty-text="还没有导题批次" row-key="id">
        <el-table-column label="批次" min-width="140">
          <template #default="{ row }">
            <el-button link type="primary" @click="openBatch(row.id)">{{ row.clientBatchId }}</el-button>
          </template>
        </el-table-column>
        <el-table-column prop="bookName" label="册书" min-width="140" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">{{ statusLabel[row.status] || row.status }}</template>
        </el-table-column>
        <el-table-column prop="totalCount" label="合计" width="70" />
        <el-table-column prop="draftCount" label="草稿" width="70" />
        <el-table-column prop="skippedDuplicateCount" label="跳过重复" width="90" />
        <el-table-column prop="confirmedCount" label="已确认" width="80" />
        <el-table-column prop="withdrawnCount" label="已撤回" width="80" />
        <el-table-column label="创建" min-width="170">
          <template #default="{ row }">{{ when(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="封批" min-width="170">
          <template #default="{ row }">{{ when(row.sealedAt) }}</template>
        </el-table-column>
        <el-table-column label="确认" min-width="170">
          <template #default="{ row }">{{ when(row.confirmedAt) }}</template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="batches" class="ai-pagination" :current-page="page" :page-size="20" :total="batches.total" layout="total, prev, pager, next" @current-change="(value: number) => page = value" />
    </el-card>

    <el-drawer :model-value="detail !== null" title="批次题目" size="720px" @close="detail = null">
      <template v-if="detail">
        <p class="ai-detail-meta">{{ detail.clientBatchId }} · {{ detail.bookName }} · {{ statusLabel[detail.status] }}</p>
        <el-table :data="detail.items" empty-text="这个批次还没有题目" row-key="importKey">
          <el-table-column prop="importKey" label="题目编号" width="120" />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">{{ statusLabel[row.status] || row.status }}</template>
          </el-table-column>
          <el-table-column label="题目" min-width="180">
            <template #default="{ row }">
              <router-link v-if="row.questionId" :to="{ path: '/live/teacher/questions', query: { status: row.questionStatus === 'active' ? 'active' : 'draft', previewId: row.questionId } }">
                {{ row.stemPreview || "查看题目" }}
              </router-link>
              <span v-else>{{ row.stemPreview || "—" }}</span>
            </template>
          </el-table-column>
          <el-table-column label="重复或相似提示" min-width="180">
            <template #default="{ row }">{{ warningText(row.warnings) }}</template>
          </el-table-column>
        </el-table>
      </template>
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
.ai-card h2 { margin: 0 0 16px; font-size: 18px; }
.ai-card-heading { display: flex; justify-content: space-between; gap: 16px; align-items: center; flex-wrap: wrap; }
.key-form { display: flex; gap: 12px; }
.ai-pagination { justify-content: flex-end; margin-top: 16px; }
.ai-detail-meta { margin-top: 0; color: #3f4a46; }
a { color: #0f766e; }
</style>
