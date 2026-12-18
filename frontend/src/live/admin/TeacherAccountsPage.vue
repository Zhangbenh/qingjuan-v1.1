<script setup lang="ts">
import { onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useAdminApi, type TeacherAccount, type TeacherPage } from "./api";

const api = useAdminApi();
const session = useLiveSession();
const filters = reactive({ page: 1, pageSize: 20, keyword: "", status: "active" });
const data = shallowRef<TeacherPage | null>(null);
const loading = ref(false);
const error = ref("");
const notice = ref("");
const editor = ref<"create" | "password" | null>(null);
const saving = ref(false);
const editorError = ref("");
const form = reactive({ name: "", loginName: "", password: "", confirmation: "", isAdmin: false });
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
    const result = await api.listTeachers(filters, abort.signal);
    if (ticket === sequence) data.value = result;
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally { if (ticket === sequence) loading.value = false; }
}
watch(() => [filters.page, filters.pageSize, filters.status, session.user?.id], load, { immediate: true });
onUnmounted(() => { sequence++; controller?.abort(); });

function search() { filters.page = 1; void load(); }
function openCreate() {
  editor.value = "create"; editorError.value = "";
  Object.assign(form, { name: "", loginName: "", password: "", confirmation: "", isAdmin: false });
}
const passwordTarget = shallowRef<TeacherAccount | null>(null);
function openPassword(row: TeacherAccount) {
  editor.value = "password"; passwordTarget.value = row; editorError.value = "";
  form.password = ""; form.confirmation = "";
}
function closeEditor() { editor.value = null; passwordTarget.value = null; form.password = ""; }

function passwordError() {
  const length = Array.from(form.password).length;
  if (length < 15 || length > 128) return "密码须为15–128个字符。";
  if (form.password !== form.confirmation) return "两次输入的密码不一致。";
  return "";
}

async function createTeacher() {
  editorError.value = "";
  if (!form.name.trim() || Array.from(form.name.trim()).length > 80) { editorError.value = "姓名须为1–80个字符。"; return; }
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/.test(form.loginName)) { editorError.value = "登录名须为3–64位字母、数字、下划线、点或短横线。"; return; }
  editorError.value = passwordError();
  if (editorError.value) return;
  saving.value = true;
  try {
    await api.createTeacher({ name: form.name.trim(), loginName: form.loginName, initialPassword: form.password, isAdmin: form.isAdmin });
    notice.value = "教师账号已创建。系统不会回显密码。";
    closeEditor();
    await load();
  } catch (failure) { editorError.value = liveErrorMessage(failure); }
  finally { saving.value = false; form.password = ""; form.confirmation = ""; }
}

function warningText(row: TeacherAccount) {
  const classes = row.teachingClasses.map((item) => item.name).join("、") || "无";
  const tasks = row.attentionTasks.map((item) => `${item.title}${item.uncollected ? "（未收卷）" : ""}${item.ungradedAttempts ? `（未批改 ${item.ungradedAttempts} 份）` : ""}`).join("、") || "无";
  return `该教师任教 ${row.teachingClassCount} 个班（${classes}），还有 ${row.openTaskCount} 份未收卷、${row.ungradedAttemptCount} 份未批改完。相关任务：${tasks}。停用后不能登录，已有任务仍留在原发布人名下。`;
}

async function setStatus(row: TeacherAccount, status: "active" | "disabled") {
  if (status === "disabled") {
    try {
      await ElMessageBox.confirm(warningText(row), "停用教师", { confirmButtonText: "确认停用", cancelButtonText: "取消", type: "warning", closeOnClickModal: false });
    } catch { return; }
  }
  error.value = "";
  try {
    await api.updateTeacher(row.id, { status, expectedUpdatedAt: row.updatedAt });
    notice.value = status === "disabled" ? "教师已停用，其登录已失效。" : "教师已启用。";
    await load();
  } catch (failure) { if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
}

async function setAdmin(row: TeacherAccount, isAdmin: boolean) {
  error.value = "";
  try {
    await api.updateTeacher(row.id, { isAdmin, expectedUpdatedAt: row.updatedAt });
    notice.value = isAdmin ? "已授予管理员。" : "已取消管理员。";
    await load();
  } catch (failure) { if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
}

async function resetPassword() {
  if (!passwordTarget.value) return;
  editorError.value = passwordError();
  if (editorError.value) return;
  saving.value = true;
  try {
    await api.resetPassword(passwordTarget.value.id, form.password);
    notice.value = "密码已重置，该教师的旧登录已失效。系统不会回显密码。";
    closeEditor();
  } catch (failure) { editorError.value = liveErrorMessage(failure); }
  finally { saving.value = false; form.password = ""; form.confirmation = ""; }
}
</script>

<template>
  <section>
    <PageHeading title="教师账号" description="创建、停用和重置教师账号。停用前会列出任教班级和未收卷或未批改完的任务。">
      <template #actions><el-button type="primary" @click="openCreate">新建教师</el-button></template>
    </PageHeading>
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" @close="notice = ''" />
    <el-alert v-if="error" :title="error" type="error" :closable="false"><el-button link type="primary" @click="load">重试</el-button></el-alert>
    <el-card shadow="never">
      <form class="admin-filters" @submit.prevent="search">
        <el-input v-model="filters.keyword" aria-label="教师关键词" placeholder="姓名或登录名" clearable />
        <el-select v-model="filters.status" aria-label="教师状态"><el-option value="active" label="在职" /><el-option value="disabled" label="已停用" /><el-option value="all" label="全部" /></el-select>
        <el-button native-type="submit" type="primary" :loading="loading">查询</el-button>
      </form>
      <el-table :data="data?.items ?? []" v-loading="loading" empty-text="没有符合条件的教师" row-key="id">
        <el-table-column prop="name" label="姓名" min-width="120" />
        <el-table-column prop="loginName" label="登录名" min-width="160" />
        <el-table-column label="身份" width="100"><template #default="{ row }">{{ row.isAdmin ? '管理员' : '教师' }}</template></el-table-column>
        <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '在职' : '已停用' }}</el-tag></template></el-table-column>
        <el-table-column prop="teachingClassCount" label="任教班级" width="100" class-name="qj-col-extra" label-class-name="qj-col-extra" />
        <el-table-column prop="openTaskCount" label="未收卷" width="90" class-name="qj-col-extra" label-class-name="qj-col-extra" />
        <el-table-column prop="ungradedAttemptCount" label="未批改完" width="100" class-name="qj-col-extra" label-class-name="qj-col-extra" />
        <el-table-column label="操作" min-width="280"><template #default="{ row }">
          <el-button link type="primary" @click="openPassword(row)">重置密码</el-button>
          <el-button v-if="row.status === 'active' && row.id !== session.user?.id" link @click="setStatus(row, 'disabled')">停用</el-button>
          <el-button v-if="row.status === 'disabled'" link type="primary" @click="setStatus(row, 'active')">启用</el-button>
          <el-button v-if="!row.isAdmin && row.status === 'active'" link @click="setAdmin(row, true)">设为管理员</el-button>
          <el-button v-if="row.isAdmin && row.id !== session.user?.id" link @click="setAdmin(row, false)">取消管理员</el-button>
        </template></el-table-column>
      </el-table>
      <el-pagination v-if="data" class="admin-pagination" :current-page="filters.page" :page-size="filters.pageSize" :total="data.total" layout="total, prev, pager, next" @current-change="(page: number) => { filters.page = page; }" />
    </el-card>
    <el-dialog :model-value="editor === 'create'" title="新建教师" width="480px" :close-on-click-modal="false" @close="closeEditor">
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" />
      <el-form label-position="top" @submit.prevent="createTeacher">
        <el-form-item label="姓名"><el-input v-model="form.name" aria-label="新教师姓名" /></el-form-item>
        <el-form-item label="登录名"><el-input v-model="form.loginName" aria-label="新教师登录名" autocomplete="off" /></el-form-item>
        <el-form-item label="初始密码"><el-input v-model="form.password" aria-label="新教师初始密码" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-form-item label="再次输入密码"><el-input v-model="form.confirmation" aria-label="确认新教师密码" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-form-item><el-checkbox v-model="form.isAdmin">同时设为管理员</el-checkbox></el-form-item>
      </el-form>
      <template #footer><el-button @click="closeEditor">取消</el-button><el-button type="primary" :loading="saving" @click="createTeacher">创建</el-button></template>
    </el-dialog>
    <el-dialog :model-value="editor === 'password'" title="重置密码" width="480px" :close-on-click-modal="false" @close="closeEditor">
      <p v-if="passwordTarget">将重置 {{ passwordTarget.name }}（{{ passwordTarget.loginName }}）的密码，并使其旧登录失效。</p>
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" />
      <el-form label-position="top" @submit.prevent="resetPassword">
        <el-form-item label="新密码"><el-input v-model="form.password" aria-label="教师新密码" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-form-item label="再次输入密码"><el-input v-model="form.confirmation" aria-label="确认教师新密码" type="password" show-password autocomplete="new-password" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="closeEditor">取消</el-button><el-button type="primary" :loading="saving" @click="resetPassword">重置</el-button></template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-filters { display: grid; grid-template-columns: minmax(0, 1fr) 160px auto; gap: 12px; margin-bottom: 16px; }
.admin-pagination { justify-content: flex-end; margin-top: 16px; }
</style>
