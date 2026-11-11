<template>
  <main class="not-found">
    <div class="eyebrow">QINGJUAN · 404</div>
    <h1>这个页面暂时找不到</h1>
    <p class="muted">地址可能已经改变，返回入口继续你的工作。</p>
    <router-link to="/"
      ><el-button type="primary">返回演示入口</el-button></router-link
    >
  </main>
</template>
<style scoped>
.not-found {
  max-width: 560px;
  margin: 20vh auto;
  text-align: center;
}
</style>
