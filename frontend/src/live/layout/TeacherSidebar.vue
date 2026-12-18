<script setup lang="ts">
import { computed } from "vue";
import { ArrowRight, Expand, Fold } from "@element-plus/icons-vue";
import { visibleTeacherNavigation } from "./navigation";
import { teacherHome } from "../home";
import { useLiveSession } from "../session";
const props = defineProps<{ collapsed: boolean; activeNavigation?: string; drawer?: boolean; open?: boolean }>();
const emit = defineEmits<{ toggle: []; navigate: [] }>();
const session = useLiveSession();
const items = computed(() => visibleTeacherNavigation(session.user?.isAdmin === true));
const active = (id: string) => props.activeNavigation === id;
</script>

<template>
  <aside id="live-teacher-nav" class="live-sidebar" :class="{ 'is-drawer': drawer, 'is-open': drawer && open }" aria-label="教师工作空间" data-testid="live-sidebar" :data-collapsed="collapsed" tabindex="-1" :inert="drawer && !open ? true : undefined">
    <router-link :to="teacherHome" class="live-sidebar-brand" aria-label="青卷教师空间" @click="emit('navigate')">
      <span class="brand-mark">青</span>
      <span v-if="!collapsed" class="live-brand-name">青卷<small>QINGJUAN</small></span>
    </router-link>
    <div v-if="!collapsed" class="live-workspace-label">教学工作空间</div>
    <nav class="live-side-nav" aria-label="真实服务导航" @click="emit('navigate')">
      <template v-for="item in items" :key="item.id">
        <router-link :to="item.path" :class="{ active: active(item.id) }" :title="item.label" :aria-label="item.label" :aria-current="active(item.id) ? 'page' : undefined">
          <el-icon :size="19"><component :is="item.icon" /></el-icon>
          <span v-if="!collapsed">{{ item.label }}</span>
          <el-icon v-if="!collapsed && active(item.id)" class="live-nav-arrow"><ArrowRight /></el-icon>
        </router-link>
      </template>
    </nav>
    <div class="live-sidebar-bottom">
      <p v-if="!collapsed" class="live-workspace-note"><span class="live-online-dot" /> 真实教学工作空间<small>从一张试卷，了解每一份学习。</small></p>
      <button type="button" class="live-collapse-button" data-testid="live-sidebar-toggle" :aria-label="collapsed ? '展开导航' : '收起导航'" :aria-expanded="!collapsed" @click="emit('toggle')">
        <el-icon :size="17"><component :is="collapsed ? Expand : Fold" /></el-icon><span v-if="!collapsed">收起导航</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.live-sidebar { width: var(--live-sidebar-width); background: #173239; color: #c3d0d1; position: fixed; inset: 0 auto 0 0; display: flex; flex-direction: column; z-index: 20; transition: width .15s; }
.live-sidebar-brand { height: 92px; flex-shrink: 0; display: flex; align-items: center; gap: 12px; padding: 24px; }
.live-brand-name { display: flex; flex-direction: column; color: white; font-size: 22px; letter-spacing: 2px; gap: 2px; }
.live-brand-name small { font-family: Arial, sans-serif; font-size: 8px; letter-spacing: 2px; color: #8eb1af; }
.live-workspace-label { font-size: 10px; letter-spacing: 2px; color: #79979b; padding: 20px 27px 14px; }
.live-side-nav { padding: 0 12px; display: flex; flex-direction: column; gap: 7px; min-height: 0; overflow-y: auto; }
.live-side-nav a, .live-pending-nav { display: flex; align-items: center; gap: 13px; padding: 13px 15px; border-radius: 6px; font-size: 14px; height: 47px; color: #b8cbce; white-space: nowrap; }
.live-side-nav a:hover { background: #ffffff09; color: white; }
.live-side-nav a.active { background: #24534f; color: white; box-shadow: inset 3px 0 #6cc1aa; }
.live-side-nav a.active > .el-icon:first-child { color: #8fd3be; }
.live-side-nav a { flex-shrink: 0; }
.live-nav-arrow { margin-left: auto; font-size: 12px; }
.live-pending-nav { color: #839b9f; cursor: not-allowed; }
.live-pending-label { display: flex; justify-content: space-between; align-items: center; flex: 1; gap: 8px; }
.live-pending-label small { color: #81989c; font-size: 10px; }
.live-sidebar-bottom { margin-top: auto; padding: 20px 16px; flex-shrink: 0; }
.live-workspace-note { font-size: 11px; color: #a2b8bb; line-height: 1.8; margin-bottom: 26px; }
.live-workspace-note small { display: block; font-size: 10px; margin: 8px 0 0 13px; color: #6e9298; }
.live-online-dot { width: 5px; height: 5px; display: inline-block; background: #7eae91; border-radius: 50%; margin-right: 5px; }
.live-collapse-button { border: 0; background: none; color: #a1babe; display: flex; align-items: center; gap: 12px; padding: 8px; width: 100%; font-size: 12px; }
.live-collapse-button:hover { color: white; }
[data-collapsed="true"] .live-sidebar-brand { padding: 24px 17px; }
[data-collapsed="true"] .live-side-nav { padding: 0 10px; }
[data-collapsed="true"] .live-side-nav a, [data-collapsed="true"] .live-pending-nav { padding: 13px 16px; }
[data-collapsed="true"] .live-sidebar-bottom { padding: 20px 17px; }
@media (max-width: 1023px) {
  .live-collapse-button { min-height: 44px; }
  .live-side-nav a { min-height: 44px; }
}
@media (max-width: 767px) {
  .live-sidebar.is-drawer { width: min(288px, 86vw); z-index: 40; transform: translateX(-100%); transition: transform .2s ease; pointer-events: none; }
  .live-sidebar.is-drawer.is-open { transform: translateX(0); pointer-events: auto; }
}
</style>
