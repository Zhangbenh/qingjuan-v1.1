<script setup lang="ts">
import { computed, onMounted, onUnmounted, provide, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight } from "@element-plus/icons-vue";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "./session";
import { liveErrorMessage } from "./http";
import { registerExitCheck } from "./roster/draft-guard";
import { clearStudentMemory, studentIdentity } from "./student/memory";
import { clearGradingMemory, gradingIdentity } from "./grading/memory";
import { clearLearningMemory, learningIdentity } from "./learning/memory";
import { useGradingSidebar } from "./layout/grading-sidebar";
import TeacherSidebar from "./layout/TeacherSidebar.vue";
import { activeTeacherNavigation } from "./layout/navigation";
import { canRenderLiveWorkspace } from "./layout/workspace";
import { liveHome } from "./home";
import { businessLoginReturn, liveLoginDestination, liveLoginRedirect } from "./login-return";
import RolloverReminderNotice from "./roster/RolloverReminderNotice.vue";

const session = useLiveSession();
const route = useRoute();
const router = useRouter();
const actionError = ref("");
const { collapsed } = useGradingSidebar(computed(() => route.meta.liveGrading === true), computed(() => session.principalKey));
function clearPrivateMemory() { clearStudentMemory(); clearGradingMemory(); clearLearningMemory(); }
// Identity checks temporarily clear state while preserving the confirmed principal.
// Keep the same frame and child component during that check so drafts are not unmounted.
const teacherSpace = computed(() => !route.meta.livePublic && !!session.principalKey?.endsWith(":teacher"));
const renderWorkspace = computed(() => canRenderLiveWorkspace(!!route.meta.livePublic, !!route.meta.liveTeacher, session.principalKey, !!route.meta.liveStudent));
const shellStyle = computed(() => ({ "--live-sidebar-width": teacherSpace.value ? (collapsed.value ? "72px" : "224px") : "0px" }));
const pageTitle = computed(() => typeof route.meta.title === "string" ? route.meta.title : "我的账户");
const activeNavigation = computed(() => activeTeacherNavigation(route.path, route.meta.liveNavigation));
const section = computed(() => {
  const item = activeNavigation.value;
  return item && "path" in item ? { label: item.label, path: item.path } : null;
});
const avatar = computed(() => Array.from(session.user?.name ?? "").slice(-2).join(""));
const brandTarget = computed(() => session.user ? liveHome(session.user.role) : "/live/login");
const dateLabel = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "long", day: "numeric", weekday: "long" }).format(new Date());
watch(() => [session.principalKey, session.workspaceEpoch] as const, ([next, epoch], previous) => {
  if (previous?.[0] && epoch !== previous[1]) ElMessageBox.close();
  studentIdentity(next); gradingIdentity(next); learningIdentity(next); actionError.value = "";
}, { immediate: true });
let stopSync: (() => void) | undefined;
let exitCheck: (() => Promise<boolean>) | undefined;
const loggingOut = ref(false);
let redirectingToLogin = false;
provide(registerExitCheck, (check) => { exitCheck = check; return () => { if (exitCheck === check) exitCheck = undefined; }; });
onMounted(() => { stopSync = session.beginBrowserSync(clearPrivateMemory, (role) => businessLoginReturn(route, role)); });
onUnmounted(() => stopSync?.());
watch(() => (session.checking || !!session.error) && !!session.principalKey, (blocked) => document.body.classList.toggle("live-session-blocked", blocked), { immediate: true });
onUnmounted(() => document.body.classList.remove("live-session-blocked"));
watch(() => [session.user?.id, session.checking, session.busy, session.error, route.path], () => {
  if (session.checking || session.busy || loggingOut.value) return;
  if (session.error && session.principalKey) return;
  if (!session.user && !route.meta.livePublic) {
    if (redirectingToLogin) return;
    redirectingToLogin = true;
    void router.replace(liveLoginRedirect(route.fullPath, session.error))
      .finally(() => { redirectingToLogin = false; });
  } else if (session.user?.role === "student" && route.meta.liveTeacher) {
    void router.replace(liveHome(session.user.role));
  } else if (session.user?.role === "teacher" && route.meta.liveStudent) {
    void router.replace(liveHome(session.user.role));
  } else if (session.user && route.meta.livePublic) {
    void router.replace(liveLoginDestination(session.user.role, route.query.returnTo, session.loginRecoveryPath()));
  }
});
async function logout() {
  if (exitCheck && !(await exitCheck())) return;
  actionError.value = "";
  loggingOut.value = true;
  try {
    await session.logout();
    await router.replace({ path: "/live/login", query: { notice: "已退出登录。" } });
  } catch (failure) { actionError.value = liveErrorMessage(failure); }
  finally {
    try {
      // A rejected logout may still revoke the local identity (for example 401).
      // Finish this explicit exit without turning it into an automatic resume.
      if (!session.user && !session.checking && !route.meta.livePublic) {
        clearPrivateMemory();
        await router.replace({ path: "/live/login", query: { reason: actionError.value || session.error || "登录已失效，请重新登录。" } });
      }
    } catch (failure) { actionError.value = liveErrorMessage(failure); }
    finally { loggingOut.value = false; }
  }
}
</script>

<template>
  <div class="live-shell" :class="{ 'live-is-teacher': teacherSpace, 'live-is-public': route.meta.livePublic, 'live-is-collapsed': teacherSpace && collapsed, 'live-is-grading': route.meta.liveGrading }" :style="shellStyle" :data-testid="teacherSpace ? 'live-teacher-shell' : 'live-simple-shell'">
    <TeacherSidebar v-if="teacherSpace" :collapsed="collapsed" :active-navigation="activeNavigation?.id" @toggle="collapsed = !collapsed" />
    <div class="live-workspace">
      <header class="live-topbar">
        <nav v-if="teacherSpace" class="live-location" aria-label="当前位置">
          <span class="muted">教师空间</span><el-icon><ArrowRight /></el-icon>
          <template v-if="section && section.label !== pageTitle"><router-link :to="section.path">{{ section.label }}</router-link><el-icon><ArrowRight /></el-icon></template>
          <b aria-current="page">{{ pageTitle }}</b>
        </nav>
        <router-link v-else :to="route.meta.livePublic ? '/live/login' : brandTarget" class="live-simple-brand"><span class="brand-mark small">青</span><b>青卷</b><span v-if="session.user?.role === 'student'">学生空间</span></router-link>
        <div class="live-topbar-actions">
          <span class="live-service-badge"><span /> 真实服务</span>
          <span v-if="teacherSpace" class="live-date">{{ dateLabel }}</span>
          <template v-if="session.user">
            <span class="live-header-divider" />
            <span class="live-avatar" aria-hidden="true">{{ avatar }}</span>
            <span class="live-identity" data-testid="live-identity"><b>{{ session.user.name }}</b><small> · {{ session.user.role === 'teacher' ? (session.user.isAdmin ? '管理员' : '教师') : '学生' }}</small></span>
            <router-link v-if="session.user.role === 'student'" to="/live/student/tasks" class="live-account-link">我的试卷</router-link>
            <router-link to="/live/account" class="live-account-link">账户</router-link>
            <el-button :loading="loggingOut" :disabled="session.busy || session.checking" @click="logout">退出登录</el-button>
          </template>
        </div>
      </header>
      <main class="live-main">
        <RolloverReminderNotice v-if="teacherSpace && session.user?.isAdmin === true" />
        <el-alert v-if="actionError" :title="actionError" type="error" :closable="false" class="live-alert" />
        <router-view v-slot="{ Component }"><component v-if="renderWorkspace" :is="Component" :key="`${route.meta.liveWorkspace || route.path}:${session.workspaceEpoch}`" v-show="route.meta.livePublic || (!session.checking && !session.error)" /></router-view>
        <div v-if="!route.meta.livePublic && (session.checking || session.error)" class="verification-cover" role="status">
          <p>{{ session.checking ? '正在重新确认登录状态…' : session.error }}</p>
          <el-button v-if="!session.checking" type="primary" @click="session.refresh">重新确认登录状态</el-button>
        </div>
      </main>
      <footer v-if="!route.meta.liveGrading" class="live-footer"><span>青卷 · 让每一份作答都有回应</span><span>真实服务数据 · 账户、名单、题库、试卷与任务管理</span></footer>
    </div>
  </div>
</template>

<style scoped>
.live-shell { --live-content-gutter: 32px; min-height: 100vh; display: flex; }
.live-workspace { margin-left: var(--live-sidebar-width); min-width: 0; flex: 1; display: flex; flex-direction: column; transition: margin-left .15s; }
.live-topbar { min-height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 12px var(--live-content-gutter); border-bottom: 1px solid #e6ecee; background: white; position: sticky; top: 0; z-index: 15; gap: 16px; }
.live-location { display: flex; align-items: center; gap: 12px; font-size: 12px; min-width: 0; }
.live-location > .el-icon { color: #a6b3b7; flex-shrink: 0; font-size: 11px; }
.live-location b { font-weight: 500; white-space: nowrap; }
.live-location a { color: #536b70; white-space: nowrap; }
.live-simple-brand { display: flex; align-items: center; gap: 12px; color: #28484c; }
.live-simple-brand b { font-size: 20px; }
.live-simple-brand > span:last-child:not(.brand-mark) { font-size: 12px; color: #71878f; }
.live-topbar-actions { display: flex; align-items: center; gap: 14px; flex-shrink: 0; }
.live-service-badge { display: inline-flex; align-items: center; gap: 6px; color: #467367; background: #eff6f2; border: 1px solid #dcebe2; border-radius: 4px; font-size: 10px; padding: 4px 8px; white-space: nowrap; }
.live-service-badge > span { width: 4px; height: 4px; border-radius: 50%; background: #719c84; }
.live-date { font-size: 11px; color: #849398; white-space: nowrap; }
.live-header-divider { height: 24px; border-left: 1px solid #e8edef; }
.live-avatar { display: inline-flex; align-items: center; justify-content: center; width: 33px; height: 33px; background: #e9efec; border-radius: 50%; color: #49786b; font-size: 12px; flex-shrink: 0; }
.live-identity { display: flex; flex-direction: column; gap: 3px; color: #52676e; }
.live-identity b { font-size: 12px; font-weight: 500; max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.live-identity small { font-size: 10px; color: #849398; }
.live-account-link { color: #71878f; font-size: 12px; white-space: nowrap; }
.live-account-link.router-link-active { color: #0f766e; }
.live-main { width: 100%; min-width: 0; padding: 30px var(--live-content-gutter) 24px; flex: 1; }
.live-alert { margin-bottom: 20px; }
.live-footer { padding: 18px var(--live-content-gutter); font-size: 10px; color: #a0adb2; display: flex; justify-content: space-between; gap: 20px; }
.live-is-grading .live-workspace { height: 100dvh; overflow: hidden; }
.live-is-grading .live-topbar { flex-shrink: 0; }
.live-is-grading .live-main { padding-top: 16px; padding-bottom: 78px; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
.live-is-public .live-main { display: flex; flex-direction: column; }
.live-is-public .live-footer { justify-content: center; }
.live-is-public .live-footer > span:first-child { display: none; }
.verification-cover { position: fixed; inset: 0; z-index: 4000; background: #f5f7fa; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #536b70; }
@media (max-width: 1280px) { .live-shell { --live-content-gutter: 24px; } .live-date { display: none; } .live-topbar-actions { gap: 12px; } }
</style>
<style>body.live-session-blocked .el-overlay { visibility: hidden !important; }</style>
