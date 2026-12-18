<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, ref, watch } from "vue";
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
import { watchCardTables } from "./layout/card-table";
import { compactShellEnabled, studentShellEnabled, teacherSidebarWidth } from "./layout/responsive";
import { useViewportBand } from "./layout/use-viewport";
import { canRenderLiveWorkspace } from "./layout/workspace";
import { liveHome } from "./home";
import { businessLoginReturn, liveLoginDestination, liveLoginRedirect } from "./login-return";
import RolloverReminderNotice from "./roster/RolloverReminderNotice.vue";

const session = useLiveSession();
const route = useRoute();
const router = useRouter();
const actionError = ref("");
const { collapsed } = useGradingSidebar(computed(() => route.meta.liveGrading === true), computed(() => session.principalKey));
const band = useViewportBand();
const tabletExpanded = ref(false);
const navOpen = ref(false);
function clearPrivateMemory() { clearStudentMemory(); clearGradingMemory(); clearLearningMemory(); }
// Identity checks temporarily clear state while preserving the confirmed principal.
// Keep the same frame and child component during that check so drafts are not unmounted.
const teacherSpace = computed(() => !route.meta.livePublic && !!session.principalKey?.endsWith(":teacher"));
const renderWorkspace = computed(() => canRenderLiveWorkspace(!!route.meta.livePublic, !!route.meta.liveTeacher, session.principalKey, !!route.meta.liveStudent));
const visualCollapsed = computed(() => {
  if (band.value === "phone") return false;
  if (band.value === "tablet") return !tabletExpanded.value;
  return collapsed.value;
});
const shellStyle = computed(() => ({ "--live-sidebar-width": teacherSpace.value ? teacherSidebarWidth(band.value, collapsed.value, tabletExpanded.value) : "0px" }));
const phoneNav = computed(() => teacherSpace.value && band.value === "phone");
function onSidebarToggle() {
  if (band.value === "phone") { navOpen.value = false; return; }
  if (band.value === "tablet") { tabletExpanded.value = !tabletExpanded.value; return; }
  collapsed.value = !collapsed.value;
}
function closeNav() { navOpen.value = false; }
async function focusNav(open: boolean) {
  if (band.value !== "phone") return;
  await nextTick();
  if (open) document.getElementById("live-teacher-nav")?.focus();
  else document.getElementById("live-nav-menu")?.focus();
}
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
const studentRoute = computed(() => route.meta.liveStudent === true);
const compactShell = computed(() => compactShellEnabled(session.principalKey, studentRoute.value));
const studentShell = computed(() => studentShellEnabled(session.principalKey, studentRoute.value));
watch(compactShell, (on) => document.body.classList.toggle("qj-compact", on), { immediate: true });
watch(studentShell, (on) => document.body.classList.toggle("qj-student", on), { immediate: true });
watch(navOpen, (open) => { document.body.classList.toggle("qj-nav-open", open); void focusNav(open); });
watch(() => route.fullPath, closeNav);
watch(band, (value) => { if (value !== "phone") navOpen.value = false; });
let stopCardTables: (() => void) | undefined;
watch([band, compactShell], ([value, compact]) => {
  stopCardTables?.();
  stopCardTables = undefined;
  if (value === "phone" && compact && typeof document !== "undefined") stopCardTables = watchCardTables(document.body);
}, { immediate: true });
onUnmounted(() => { stopCardTables?.(); document.body.classList.remove("qj-compact", "qj-student", "qj-nav-open"); });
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
  <div class="live-shell" :class="{ 'live-is-teacher': teacherSpace, 'live-is-public': route.meta.livePublic, 'live-is-collapsed': teacherSpace && visualCollapsed, 'live-is-grading': route.meta.liveGrading }" :style="shellStyle" :data-testid="teacherSpace ? 'live-teacher-shell' : 'live-simple-shell'" :data-viewport="band">
    <TeacherSidebar v-if="teacherSpace" :collapsed="visualCollapsed" :drawer="phoneNav" :open="navOpen" :active-navigation="activeNavigation?.id" @toggle="onSidebarToggle" @navigate="closeNav" />
    <div v-if="phoneNav && navOpen" class="live-nav-overlay" data-testid="live-nav-overlay" @click="closeNav" />
    <div class="live-workspace">
      <header class="live-topbar">
        <button v-if="phoneNav" id="live-nav-menu" type="button" class="live-menu-button" data-testid="live-nav-menu" aria-label="打开导航" aria-controls="live-teacher-nav" :aria-expanded="navOpen" @click="navOpen = !navOpen">☰</button>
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
.live-menu-button { display: none; }
.live-nav-overlay { position: fixed; inset: 0; z-index: 30; background: #17323973; }
@media (max-width: 1280px) { .live-shell { --live-content-gutter: 24px; } .live-date { display: none; } .live-topbar-actions { gap: 12px; } }
@media (max-width: 1023px) {
  .live-is-public .live-main { justify-content: center; padding: 16px; }
  .live-is-teacher .live-topbar { gap: 8px; min-width: 0; }
  .live-is-teacher .live-location { flex: 1; min-width: 0; overflow: hidden; }
  .live-is-teacher .live-location b,
  .live-is-teacher .live-location a { overflow: hidden; text-overflow: ellipsis; }
  .live-is-teacher .live-service-badge { display: none; }
  .live-is-teacher .live-account-link,
  .live-is-teacher .live-topbar .el-button { min-height: 44px; display: inline-flex; align-items: center; justify-content: center; }
  .live-is-teacher .live-footer { flex-wrap: wrap; }
  .live-is-teacher .live-footer span { min-width: 0; }
}
@media (max-width: 767px) {
  .live-is-teacher { --live-content-gutter: 12px; }
  .live-is-teacher .live-topbar { min-height: 56px; flex-wrap: nowrap; padding-top: 8px; padding-bottom: 8px; }
  .live-is-teacher .live-menu-button { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; flex-shrink: 0; border: 1px solid #e0e7eb; border-radius: 6px; background: white; color: #173239; font-size: 20px; line-height: 1; padding: 0; }
  .live-is-teacher .live-location .muted,
  .live-is-teacher .live-location > .el-icon,
  .live-is-teacher .live-location a,
  .live-is-teacher .live-header-divider,
  .live-is-teacher .live-identity { display: none; }
  .live-is-teacher .live-topbar-actions { gap: 8px; }
  .live-is-teacher .live-main { padding-top: 16px; padding-bottom: 20px; }
  .live-is-teacher.live-is-grading .live-main { display: block; overflow: auto; padding-top: 0; padding-bottom: 12px; scroll-padding-top: 56px; scroll-padding-bottom: 30dvh; }
  .live-is-teacher .live-footer { flex-direction: column; gap: 6px; }
}
@media (max-width: 1023px) {
  :global(body.qj-student .live-shell){ min-width: 0; }
  :global(body.qj-student .live-topbar),
  :global(body.qj-student .live-main),
  :global(body.qj-student .live-footer){ min-width: 0; max-width: 100%; }
}
@media (min-width: 768px) and (max-width: 1023px) {
  :global(body.qj-student .live-shell){ --live-content-gutter: 20px; }
  :global(body.qj-student .live-topbar){ gap: 8px; }
  :global(body.qj-student .live-topbar-actions){ gap: 8px; min-width: 0; }
  :global(body.qj-student .live-identity){ min-width: 0; }
  :global(body.qj-student .live-identity b){ max-width: 88px; }
  :global(body.qj-student .live-account-link),
  :global(body.qj-student .live-topbar .el-button){
    min-height: 44px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  :global(body.qj-student .live-footer){ flex-wrap: wrap; }
}
@media (max-width: 767px) {
  :global(body.qj-student .live-shell){
    --live-content-gutter: 12px;
    --student-topbar-height: 56px;
  }
  :global(body.qj-student .live-topbar){
    height: 56px;
    min-height: 56px;
    max-height: 56px;
    flex-wrap: nowrap;
    gap: 6px;
    padding: 0 12px;
    overflow: hidden;
  }
  :global(body.qj-student .live-simple-brand){ gap: 6px; min-width: 0; flex: 0 0 auto; }
  :global(body.qj-student .live-simple-brand b){ font-size: 16px; }
  :global(body.qj-student .live-simple-brand > span:last-child:not(.brand-mark)){ display: none; }
  :global(body.qj-student .live-service-badge),
  :global(body.qj-student .live-header-divider),
  :global(body.qj-student .live-avatar),
  :global(body.qj-student .live-identity small){ display: none; }
  :global(body.qj-student .live-topbar-actions){ gap: 6px; min-width: 0; flex: 1 1 auto; justify-content: flex-end; }
  :global(body.qj-student .live-identity){ min-width: 0; flex: 0 1 auto; }
  :global(body.qj-student .live-identity b){ max-width: 4.5em; font-size: 13px; }
  :global(body.qj-student .live-account-link){
    min-height: 44px;
    display: inline-flex;
    align-items: center;
    padding: 0 2px;
    font-size: 13px;
  }
  :global(body.qj-student .live-topbar .el-button){
    min-height: 44px;
    margin: 0;
    padding: 0 8px;
    white-space: nowrap;
  }
  :global(body.qj-student .live-main){ padding-top: 12px; padding-bottom: 16px; }
  :global(body.qj-student .live-footer){ flex-direction: column; align-items: flex-start; gap: 6px; }
}
</style>
<style>body.live-session-blocked .el-overlay { visibility: hidden !important; }</style>
