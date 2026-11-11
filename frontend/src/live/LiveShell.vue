<script setup lang="ts">
import { onMounted, onUnmounted, provide, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "./session";
import { liveErrorMessage } from "./http";
import { registerExitCheck } from "./roster/draft-guard";

const session = useLiveSession();
const route = useRoute();
const router = useRouter();
const actionError = ref("");
let stopSync: (() => void) | undefined;
let exitCheck: (() => Promise<boolean>) | undefined;
provide(registerExitCheck, (check) => { exitCheck = check; return () => { if (exitCheck === check) exitCheck = undefined; }; });
onMounted(() => { stopSync = session.beginBrowserSync(); });
onUnmounted(() => stopSync?.());
watch(() => (session.checking || !!session.error) && !!session.principalKey, (blocked) => document.body.classList.toggle("live-session-blocked", blocked), { immediate: true });
onUnmounted(() => document.body.classList.remove("live-session-blocked"));
watch(() => [session.user?.id, session.checking, session.busy, session.error, route.path], () => {
  if (session.checking || session.busy) return;
  if (session.error && session.principalKey) return;
  if (!session.user && route.path !== "/live/login") {
    void router.replace({ path: "/live/login", query: session.error ? { reason: session.error } : {} });
  } else if (session.user?.role === "student" && route.meta.liveTeacher) {
    void router.replace("/live/account");
  } else if (session.user && route.path === "/live/login") {
    void router.replace(session.user.role === "teacher" ? "/live/teacher/classes" : "/live/account");
  }
});
async function logout() {
  if (exitCheck && !(await exitCheck())) return;
  actionError.value = "";
  try {
    await session.logout();
    await router.replace({ path: "/live/login", query: { notice: "已退出登录。" } });
  } catch (failure) { actionError.value = liveErrorMessage(failure); }
}
</script>

<template>
  <div class="live-shell">
    <header class="live-header">
      <router-link to="/live" class="live-brand"><span class="brand-mark small">青</span><b>青卷</b><el-tag type="success" effect="plain">真实服务</el-tag></router-link>
      <nav aria-label="真实服务导航">
        <template v-if="session.user">
          <router-link v-if="session.user.role === 'teacher'" to="/live/teacher/classes">我的班级</router-link>
          <router-link v-if="session.user.role === 'teacher'" to="/live/teacher/questions">我的题库</router-link>
          <router-link v-if="session.user.role === 'teacher'" to="/live/teacher/papers">我的试卷</router-link>
          <router-link to="/live/account">账户</router-link>
          <span class="live-identity" data-testid="live-identity">{{ session.user.name }} · {{ session.user.role === 'teacher' ? '教师' : '学生' }}</span>
          <el-button :loading="session.busy" :disabled="session.checking" @click="logout">退出登录</el-button>
        </template>
        <router-link to="/">返回本地演示</router-link>
      </nav>
    </header>
    <main class="live-main">
      <el-alert v-if="actionError" :title="actionError" type="error" :closable="false" class="live-alert" />
      <router-view v-slot="{ Component }"><component :is="Component" :key="`${route.meta.liveWorkspace || route.path}:${session.workspaceEpoch}`" v-show="route.meta.livePublic || (!session.checking && !session.error)" /></router-view>
      <div v-if="!route.meta.livePublic && (session.checking || session.error)" class="verification-cover" role="status">
        <p>{{ session.checking ? '正在重新确认登录状态…' : session.error }}</p>
        <el-button v-if="!session.checking" type="primary" @click="session.refresh">重新确认登录状态</el-button>
      </div>
    </main>
    <footer class="live-footer">真实服务数据 · 账户、名单、题库与试卷管理</footer>
  </div>
</template>

<style scoped>
.live-shell { min-height: 100vh; display: flex; flex-direction: column; }
.live-header { padding: 20px 32px; display: flex; justify-content: space-between; align-items: center; gap: 24px; background: white; border-bottom: 1px solid #e0e7eb; }
.live-brand, nav { display: flex; align-items: center; gap: 20px; }
.live-brand b { font-size: 20px; }
nav a { color: #536b70; }
nav .router-link-active { color: #0f766e; font-weight: 600; }
.live-identity { color: #52676e; }
.live-main { width: min(1180px, calc(100% - 64px)); margin: 36px auto; flex: 1; }
.live-alert { margin-bottom: 20px; }
.live-loading { padding: 60px; text-align: center; color: #698087; }
.live-footer { text-align: center; padding: 20px; color: #7c9196; font-size: 12px; }
.verification-cover { position: fixed; inset: 0; z-index: 4000; background: #f5f7fa; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #536b70; }
</style>
<style>body.live-session-blocked .el-overlay { visibility: hidden !important; }</style>
