<script setup lang="ts">
defineProps<{ source: { title: string; url: string; location: string }; index: number; disabled: boolean }>();
const emit = defineEmits<{ remove: [] }>();
</script>
<template>
  <div class="knowledge-source-fields">
    <div class="source-header"><b>来源{{ index + 1 }}</b><el-button link :disabled="disabled" @click="emit('remove')">移除来源{{ index + 1 }}</el-button></div>
    <el-form-item label="资料名称"><el-input v-model="source.title" :aria-label="`来源标题${index + 1}`" :maxlength="200" :disabled="disabled" /></el-form-item>
    <el-form-item label="网址"><el-input v-model="source.url" :aria-label="`来源网址${index + 1}`" :maxlength="2000" placeholder="https://" :disabled="disabled" /></el-form-item>
    <el-form-item label="页码或位置"><el-input v-model="source.location" :aria-label="`来源位置${index + 1}`" :maxlength="200" :disabled="disabled" /></el-form-item>
  </div>
</template>
<style scoped>
.knowledge-source-fields { border-top: 1px solid #e2e9eb; padding-top: 14px; margin-top: 12px; }
.source-header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }
b { font-size: 13px; font-weight: 500; }
</style>
