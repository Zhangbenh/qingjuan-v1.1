<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "./session";
import { liveErrorMessage } from "./http";
import { liveLoginDestination } from "./login-return";

const session = useLiveSession();
const route = useRoute();
const router = useRouter();
const loginName = ref("");
const password = ref("");
const error = ref("");
async function submit() {
  error.value = "";
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/.test(loginName.value)) {
    error.value = "账号为3–64位字母、数字、下划线、点或短横线，并以字母或数字开头。";
    return;
  }
  if (Array.from(password.value).length < 1 || Array.from(password.value).length > 128) {
    error.value = "请输入1–128个字符的密码。";
    return;
  }
  // The shell may finish the same identity transition before this await resumes.
  const returnTo = route.query.returnTo;
  try {
    const state = await session.login(loginName.value, password.value);
    if (state.authenticated) await router.replace(liveLoginDestination(state.user.role, returnTo));
  } catch (failure) { error.value = liveErrorMessage(failure); }
  finally { password.value = ""; }
}
</script>

<template>
  <section class="live-login">
    <div class="eyebrow">QINGJUAN</div>
    <h1>登录青卷</h1>
    <p class="live-description">使用已开通的账户，连接真实服务。</p>
    <el-alert v-if="route.query.notice" :title="String(route.query.notice)" type="success" :closable="false" />
    <el-alert v-if="error || session.error || route.query.reason" :title="error || session.error || String(route.query.reason)" type="error" :closable="false" role="alert" />
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="账号"><el-input v-model="loginName" name="username" aria-label="账号" autocomplete="username" :maxlength="64" :disabled="session.busy" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="password" name="password" aria-label="密码" type="password" autocomplete="current-password" show-password :disabled="session.busy" /></el-form-item>
        <el-button type="primary" native-type="submit" :loading="session.busy" :disabled="session.checking">登录</el-button>
      </el-form>
    <p v-if="session.checking" role="status" class="live-description">正在连接服务…</p>
    <el-button v-if="session.error" link type="primary" :disabled="session.busy || session.checking" @click="session.refresh">重新连接服务</el-button>
    <p class="live-hint">本地演示身份不能用于此处登录。首次使用请向账户负责人取得账号。</p>
  </section>
</template>

<style scoped>
.live-login { width: 440px; margin: 34px auto; background: white; border: 1px solid #e0e7eb; border-radius: 8px; padding: 36px; }
h1 { margin-top: 14px; }
.live-description { color: #72868c; line-height: 1.7; }
.el-alert { margin: 16px 0; }
.el-form { margin-top: 24px; }
.el-form .el-button { width: 100%; }
.live-hint { margin: 24px 0 0; font-size: 12px; color: #7d8e94; line-height: 1.8; }
</style>
