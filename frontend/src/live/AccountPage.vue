<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useViewportBand } from "./layout/use-viewport";
import { useLiveSession } from "./session";
import { liveErrorMessage } from "./http";
import PageHeading from "../shared/components/PageHeading.vue";

const session = useLiveSession();
const router = useRouter();
const band = useViewportBand();
const descriptionColumns = computed(() => session.user?.role === "student" && band.value === "phone" ? 1 : 2);
const currentPassword = ref("");
const newPassword = ref("");
const confirmation = ref("");
const error = ref("");
async function changePassword() {
  error.value = "";
  if (!currentPassword.value) { error.value = "请输入当前密码。"; return; }
  const length = Array.from(newPassword.value).length;
  if (length < 15 || length > 128) { error.value = "新密码须为15–128个字符，可包含空格；密码会按原文保存。"; return; }
  if (newPassword.value !== confirmation.value) { error.value = "两次输入的新密码不一致。"; return; }
  if (newPassword.value === currentPassword.value) { error.value = "新密码不能与当前密码相同。"; return; }
  try {
    await session.changePassword(currentPassword.value, newPassword.value);
    await router.replace({ path: "/live/login", query: { notice: "密码已修改，所有旧登录均已退出，请重新登录。" } });
  } catch (failure) { error.value = liveErrorMessage(failure); }
  finally {
    currentPassword.value = "";
    newPassword.value = "";
    confirmation.value = "";
  }
}
</script>

<template>
  <section v-if="session.user" class="account-page">
    <PageHeading title="我的账户" description="核对当前登录信息，管理自己的密码。" />
    <el-card shadow="never" class="account-card">
      <el-descriptions :column="descriptionColumns" border>
        <el-descriptions-item label="姓名">{{ session.user.name }}</el-descriptions-item>
        <el-descriptions-item label="账号">{{ session.user.loginName }}</el-descriptions-item>
        <el-descriptions-item label="身份">{{ session.user.role === 'teacher' ? (session.user.isAdmin ? '管理员' : '教师') : '学生' }}</el-descriptions-item>
        <el-descriptions-item label="学号 / 编号">{{ session.user.identityNumber || '—' }}</el-descriptions-item>
        <el-descriptions-item v-if="session.user.role === 'student'" label="当前班级">{{ session.user.currentClass ? `${session.user.currentClass.schoolYear} · ${session.user.currentClass.name}` : '暂未分班' }}</el-descriptions-item>
      </el-descriptions>
      <p v-if="session.user.role === 'student'" class="live-description student-note">学生试卷与当前登录身份绑定。<router-link to="/live/student/tasks">进入我的试卷</router-link></p>
    </el-card>
    <el-card shadow="never" class="password-card">
      <h2>修改密码</h2>
      <p class="live-description">修改成功后，本账户的所有登录会退出，需要使用新密码重新登录。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" role="alert" />
        <el-form label-position="top" @submit.prevent="changePassword">
          <el-form-item label="当前密码"><el-input v-model="currentPassword" aria-label="当前密码" type="password" autocomplete="current-password" show-password :disabled="session.busy" /></el-form-item>
          <el-form-item label="新密码"><el-input v-model="newPassword" aria-label="新密码" type="password" autocomplete="new-password" show-password :disabled="session.busy" /></el-form-item>
          <el-form-item label="确认新密码"><el-input v-model="confirmation" aria-label="确认新密码" type="password" autocomplete="new-password" show-password :disabled="session.busy" /></el-form-item>
          <el-button type="primary" native-type="submit" :loading="session.busy" :disabled="session.checking">修改密码并重新登录</el-button>
        </el-form>
    </el-card>
  </section>
</template>

<style scoped>
.live-description { color: #72868c; line-height: 1.7; }
.account-page { min-width: 0; }
.account-card { margin-top: 24px; }
.password-card { margin-top: 24px; max-width: 620px; }
.el-form { margin-top: 24px; max-width: 420px; }
.student-note { margin: 20px 0 0; }
@media (max-width: 1023px) {
  :global(body.qj-student .account-page .el-input__inner){ font-size: 16px; }
}
@media (max-width: 767px) {
  :global(body.qj-student .account-page){ min-width: 0; }
  :global(body.qj-student .password-card),
  :global(body.qj-student .account-page .el-form){ max-width: none; }
  :global(body.qj-student .account-page .el-button),
  :global(body.qj-student .student-note a){ min-height: 44px; }
  :global(body.qj-student .student-note a){ display: inline-flex; align-items: center; }
  :global(body.qj-student .account-page .el-descriptions__label),
  :global(body.qj-student .account-page .el-descriptions__content){ overflow-wrap: anywhere; }
}
</style>
