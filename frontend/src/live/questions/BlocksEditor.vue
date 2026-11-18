<script setup lang="ts">
import { fieldMatches } from "../recognitions/quality";
import { ref } from "vue";
import QuestionImage from "./QuestionImage.vue";
import type { DraftBlock, MediaAsset, ImageChoice } from "./types";
const props = defineProps<{ blocks: DraftBlock[]; label: string; disabled?: boolean; assets: Record<string, MediaAsset>; choices: ImageChoice[]; qualityPath?: string; selectedQualityField?: string }>();
const emit = defineEmits<{ files: [files: File[]]; retry: [key: string] }>();
const input = ref<HTMLInputElement | null>(null), selected = ref("");
function addFiles(event: Event) { const node = event.target as HTMLInputElement; emit("files", Array.from(node.files ?? [])); node.value = ""; }
function move(index: number, delta: number) { const item = props.blocks.splice(index, 1)[0]; if (item) props.blocks.splice(index + delta, 0, item); }
function reuse() { const choice = props.choices.find((c) => c.key === selected.value); if (choice) props.blocks.push({ ...choice.block }); selected.value = ""; }
</script>
<template>
  <div class="blocks-editor">
    <div v-for="(block, index) in blocks" :key="index" class="block-editor-row" :class="{ 'quality-field-active': qualityPath && fieldMatches(selectedQualityField, `${qualityPath}.${index}`) }" :data-quality-field="qualityPath ? `${qualityPath}.${index}` : undefined" tabindex="-1">
      <div class="block-tools"><span>{{ block.type === 'text' ? '文字' : '图片' }} {{ index + 1 }}</span><div><el-button size="small" :disabled="disabled || index === 0" @click="move(index, -1)">上移</el-button><el-button size="small" :disabled="disabled || index === blocks.length - 1" @click="move(index, 1)">下移</el-button><el-button size="small" :disabled="disabled" @click="blocks.splice(index + 1, 0, { ...block })">复制块</el-button><el-button size="small" type="danger" plain :disabled="disabled" @click="blocks.splice(index, 1)">移除块</el-button></div></div>
      <el-input v-if="block.type === 'text'" v-model="block.text" type="textarea" :rows="3" :aria-label="`${label}文字 ${index + 1}`" :disabled="disabled" placeholder="输入文字，按原文保存换行" />
      <template v-else><QuestionImage :media-id="block.mediaId" :alt="block.alt" :asset="'assetKey' in block ? assets[block.assetKey] : undefined" /><el-input v-model="block.alt" :aria-label="`${label}图片说明 ${index + 1}`" placeholder="图片说明（选填）" :disabled="disabled" /><div v-if="'assetKey' in block && assets[block.assetKey]" class="asset-status"><span>{{ ({ validating: '验证中', ready: '待上传', uploading: '上传中', uploaded: '已上传', failed: '验证或上传失败', uncertain: '上传结果未确认' })[assets[block.assetKey]!.status] }}</span><span>{{ assets[block.assetKey]!.error }}</span><el-button v-if="['failed', 'uncertain'].includes(assets[block.assetKey]!.status)" link type="primary" :disabled="disabled" @click="emit('retry', block.assetKey)">确认后重试</el-button></div></template>
    </div>
    <div class="add-block-tools"><el-button :disabled="disabled || blocks.length >= 200" @click="blocks.push({ type: 'text', text: '' })">添加文字</el-button><el-button :disabled="disabled || blocks.length >= 200" @click="input?.click()">添加图片</el-button><input ref="input" type="file" accept="image/png,image/jpeg,image/webp" multiple hidden :aria-label="`${label}上传图片`" :disabled="disabled" @change="addFiles" /><el-select v-if="choices.length" v-model="selected" :aria-label="`${label}复用图片`" placeholder="复用已有图片" :disabled="disabled"><el-option v-for="choice in choices" :key="choice.key" :value="choice.key" :label="choice.label" /></el-select><el-button v-if="choices.length" :disabled="disabled || !selected || blocks.length >= 200" @click="reuse">插入复用图</el-button></div>
  </div>
</template>
<style scoped>
.blocks-editor { width: 100%; }
.quality-field-active { outline: 3px solid #c58a26; outline-offset: 3px; background: #fffcf5 !important; }
.block-editor-row { padding: 12px; border: 1px solid #dfe8e5; border-radius: 6px; margin-bottom: 12px; background: #fff; }
.block-tools { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; color: #6d8287; font-size: 12px; }
.block-tools .el-button { margin: 0 0 0 6px; }
.add-block-tools { display: flex; gap: 8px; flex-wrap: wrap; }
.add-block-tools .el-button { margin: 0; }
.add-block-tools .el-select { width: 180px; }
.asset-status { display: flex; gap: 8px; margin-top: 8px; color: #99622f; font-size: 12px; flex-wrap: wrap; }
</style>
