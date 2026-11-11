<script setup lang="ts">
import zhCn from "element-plus/es/locale/lang/zh-cn";
import DemoTools from "./DemoTools.vue";
import { useRoute } from "vue-router";
const route = useRoute();
</script>
<template>
  <el-config-provider :locale="zhCn"
    ><router-view /><DemoTools v-if="!route.meta.live"
  /></el-config-provider>
</template>
