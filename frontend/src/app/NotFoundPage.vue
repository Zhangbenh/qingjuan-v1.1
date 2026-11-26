<script setup lang="ts">
function reloadAddress() { window.location.reload(); }
</script>
<template>
  <main class="not-found">
    <div class="eyebrow">QINGJUAN · 404</div>
    <h1>这个页面暂时找不到</h1>
    <p class="muted">页面可能已更新，可重新加载当前地址，或返回真实服务继续。</p>
    <div class="recovery-actions">
      <el-button @click="reloadAddress">重新加载此地址</el-button>
      <router-link to="/live/login"><el-button type="primary">返回真实服务</el-button></router-link>
    </div>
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
