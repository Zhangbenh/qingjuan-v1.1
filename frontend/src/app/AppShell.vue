<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  House,
  Document,
  Files,
  Collection,
  School,
  DataAnalysis,
  ArrowRight,
  Setting,
  Switch,
  Expand,
  Fold,
} from "@element-plus/icons-vue";
import { useSession } from "./session";
import { loadShellProfile } from "./flows";
import { useResource } from "../shared/composables/useResource";
const route = useRoute(),
  router = useRouter(),
  session = useSession();
const profile = useResource(() => loadShellProfile(session.identity));
const teacher = computed(() => session.identity?.role === "teacher");
const grading = computed(() => route.path.endsWith("/grading"));
const collapsed = ref(false);
const compact = computed(() => grading.value || collapsed.value);
const person = computed(() => profile.data.value);
const nav = [
  { path: "/demo/teacher/workbench", title: "工作台", en: "Overview", icon: House },
  {
    path: "/demo/teacher/tasks",
    title: "试卷任务",
    en: "Assignments",
    icon: Collection,
  },
  {
    path: "/demo/teacher/questions",
    title: "题库",
    en: "Question bank",
    icon: Document,
  },
  { path: "/demo/teacher/papers", title: "试卷", en: "Papers", icon: Files },
  {
    path: "/demo/teacher/classes",
    title: "班级与学生",
    en: "Classes",
    icon: School,
  },
  {
    path: "/demo/teacher/learning",
    title: "学情分析",
    en: "Learning insights",
    icon: DataAnalysis,
  },
];
const active = (path: string) =>
  route.path.startsWith(path) ||
  (path === "/demo/teacher/papers" && route.path.includes("/publish"));
const dateLabel = new Intl.DateTimeFormat("zh-CN", {
  month: "long",
  day: "numeric",
  weekday: "long",
}).format(new Date());
async function switchIdentity() {
  await router.push("/demo");
  if (router.currentRoute.value.path === "/demo") session.leave();
}
</script>
<template>
  <div
    class="app-shell"
    :class="{ 'is-student': !teacher, 'is-compact': compact }"
  >
    <aside v-if="teacher" class="sidebar">
      <router-link to="/demo/teacher/workbench" class="brand"
        ><span class="brand-mark">青</span
        ><span v-if="!compact" class="brand-name"
          >青卷<small>QINGJUAN</small></span
        ></router-link
      >
      <div v-if="!compact" class="workspace-label">教学工作空间</div>
      <nav class="side-nav" aria-label="教师导航">
        <router-link
          v-for="item in nav"
          :key="item.path"
          :to="item.path"
          :class="{ active: active(item.path) }"
          :title="item.title"
          ><el-icon :size="19"><component :is="item.icon" /></el-icon
          ><span v-if="!compact">{{ item.title }}</span
          ><el-icon v-if="!compact && active(item.path)" class="nav-arrow"
            ><ArrowRight /></el-icon
        ></router-link>
      </nav>
      <div class="sidebar-bottom">
        <div v-if="!compact" class="workspace-note">
          <span class="online-dot" /> 独立的本地演示空间<small
            >从一张试卷，了解每一份学习。</small
          >
        </div>
        <button
          class="collapse-button"
          @click="collapsed = !collapsed"
          :aria-label="compact ? '展开导航' : '收起导航'"
        >
          <el-icon><component :is="compact ? Expand : Fold" /></el-icon
          ><span v-if="!compact">收起导航</span>
        </button>
      </div>
    </aside>
    <div class="workspace">
      <header class="topbar">
        <div class="topbar-location">
          <template v-if="teacher"
            ><span class="muted">教师空间</span><el-icon><ArrowRight /></el-icon
            ><b>{{ route.meta.title }}</b></template
          ><router-link v-else to="/demo/student/tasks" class="student-brand"
            ><span class="brand-mark small">青</span><b>青卷</b
            ><span>学生空间</span></router-link
          >
        </div>
        <div class="topbar-actions">
          <span class="demo-badge"><span /> 本地演示</span
          ><span class="header-date">{{ dateLabel }}</span
          ><button
            v-if="teacher"
            class="icon-button"
            aria-label="演示设置"
            title="演示设置"
            @click="session.toolsOpen = true"
          >
            <el-icon :size="18"><Setting /></el-icon>
          </button>
          <div class="header-divider" />
          <span class="avatar">{{
            teacher ? "陈" : person?.name.slice(-2) || "同"
          }}</span>
          <div class="identity-label">
            <b>{{ teacher ? "陈老师" : person?.name || "演示学生" }}</b
            ><small>{{ teacher ? "教师" : person?.number }}</small>
          </div>
          <button
            class="icon-button"
            aria-label="切换演示身份"
            title="切换演示身份"
            @click="switchIdentity"
          >
            <el-icon :size="18"><Switch /></el-icon>
          </button>
        </div>
      </header>
      <main class="main-content" :class="{ 'grading-content': grading }">
        <router-view />
      </main>
      <footer v-if="!grading" class="app-footer">
        <span>青卷 · 让每一份作答都有回应</span
        ><span>本机模拟数据 · 不连接真实教学系统</span>
      </footer>
    </div>
  </div>
</template>
