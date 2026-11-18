<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
const route = useRoute();
const livePage = computed(() => route.path === "/live" || route.path.startsWith("/live/"));
function reloadAddress() { window.location.reload(); }
</script>
<template>
  <main class="not-found">
    <div class="eyebrow">QINGJUAN · 404</div>
    <h1>这个页面暂时找不到</h1>
    <p class="muted">{{ livePage ? '页面可能已更新，可重新加载当前地址，或返回真实服务继续。' : '地址可能已经改变，返回入口继续你的工作。' }}</p>
    <div v-if="livePage" class="recovery-actions">
      <el-button @click="reloadAddress">重新加载此地址</el-button>
      <router-link to="/live/login"><el-button type="primary">返回真实服务</el-button></router-link>
    </div>
    <router-link v-else to="/"><el-button type="primary">返回演示入口</el-button></router-link>
  </main>
</template>
<style scoped>
.not-found {
  max-width: 560px;
  margin: 20vh auto;
  text-align: center;
}
.recovery-actions { display:flex;justify-content:center;gap:12px;flex-wrap:wrap;margin-top:24px; }
</style>
