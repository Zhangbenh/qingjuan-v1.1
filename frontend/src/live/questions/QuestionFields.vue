<script setup lang="ts">
import { computed } from "vue";
import BlocksEditor from "./BlocksEditor.vue";
import { questionLabels, type DraftQuestion, type DraftBlock, type MediaAsset, type ImageChoice, type QuestionType } from "./types";
const props = withDefaults(defineProps<{ draft: DraftQuestion; assets: Record<string, MediaAsset>; choices: ImageChoice[]; tagsInput: string; scoreInput: string; disabled: boolean; blankPage: number; blankIndices: number[]; blankControlKey: number; subjectEditable?: boolean; scoreLabel?: string; scoreAria?: string }>(), { subjectEditable: false, scoreLabel: "默认分值", scoreAria: "题目默认分值" });
const emit = defineEmits<{ 'update:tagsInput': [value: string]; 'update:scoreInput': [value: string]; changeType: [value: QuestionType]; changeBlankCount: [value: number | undefined]; addOption: []; removeOption: [index: number]; moveOption: [index: number, delta: number]; blankGroup: [page: number]; files: [blocks: DraftBlock[], files: File[]]; retryAsset: [key: string] }>();
const tagsValue = computed({ get: () => props.tagsInput, set: (value) => emit('update:tagsInput', value) });
const scoreValue = computed({ get: () => props.scoreInput, set: (value) => emit('update:scoreInput', value) });
</script>
<template>
      <div class="question-form">
        <el-card shadow="never"><h2>基本信息</h2><el-form label-position="top" @submit.prevent><div class="question-basic-grid"><el-form-item v-if="subjectEditable" label="学科"><el-input v-model="draft.content.subject" aria-label="题目学科" placeholder="例如：科学" :disabled="disabled" /></el-form-item><el-form-item label="题型"><el-select :model-value="draft.content.questionType" aria-label="编辑题型" :disabled="disabled" @update:model-value="emit('changeType', $event)"><el-option v-for="(label, value) in questionLabels" :key="value" :value="value" :label="label" /></el-select></el-form-item><el-form-item  :label="scoreLabel"><el-input v-model="scoreValue" :aria-label="scoreAria" inputmode="decimal" :disabled="disabled" placeholder="最多两位小数" /></el-form-item></div></el-form></el-card>
        <el-card shadow="never"><h2>题干</h2><BlocksEditor :blocks="draft.content.stem" label="题干" :disabled="disabled" :assets="assets" :choices="choices" @files="(files) => emit('files', draft.content.stem, files)" @retry="emit('retryAsset', $event)" /><p class="muted image-limits">PNG、JPEG、WebP静态图片 · 单张不超过5MiB和2500万像素</p></el-card>
        <el-card v-if="draft.content.questionType === 'single' || draft.content.questionType === 'multiple'" shadow="never"><h2>选项</h2><section v-for="(option, index) in draft.content.options" :key="option.id" class="question-option-editor"><div class="option-heading"><h3>选项 {{ option.id }}</h3><div><el-button size="small" :disabled="disabled || index === 0" @click="emit('moveOption', index, -1)">选项上移</el-button><el-button size="small" :disabled="disabled || index === draft.content.options.length - 1" @click="emit('moveOption', index, 1)">选项下移</el-button><el-button size="small" :disabled="disabled || draft.content.options.length <= 2" @click="emit('removeOption', index)">移除选项</el-button></div></div><BlocksEditor :blocks="option.content" :label="`选项${option.id}`" :disabled="disabled" :assets="assets" :choices="choices" @files="(files) => emit('files', option.content, files)" @retry="emit('retryAsset', $event)" /></section><el-button :disabled="disabled || draft.content.options.length >= 20" @click="emit('addOption')">添加选项</el-button><p class="muted">2–20个选项。调整顺序保留选项编号，参考答案仍绑定原选项。</p></el-card>
        <el-card shadow="never"><h2>参考答案</h2>
          <el-radio-group v-if="draft.content.questionType === 'single'" v-model="draft.content.referenceAnswer" :disabled="disabled" aria-label="单选参考答案"><el-radio v-for="option in draft.content.options" :key="option.id" :value="option.id">{{ option.id }}</el-radio></el-radio-group>
          <el-checkbox-group v-else-if="draft.content.questionType === 'multiple'" v-model="draft.content.referenceAnswer as string[]" :disabled="disabled" aria-label="多选参考答案"><el-checkbox v-for="option in draft.content.options" :key="option.id" :value="option.id">{{ option.id }}</el-checkbox></el-checkbox-group>
          <el-radio-group v-else-if="draft.content.questionType === 'judge'" v-model="draft.content.referenceAnswer" :disabled="disabled" aria-label="判断参考答案"><el-radio value="true">正确</el-radio><el-radio value="false">错误</el-radio></el-radio-group>
          <template v-else-if="draft.content.questionType === 'blank'"><div class="blank-heading"><label>空位数量 <el-input-number :key="blankControlKey" :model-value="draft.content.blankCount" aria-label="空位数量" :min="1" :max="999" :disabled="disabled" @change="emit('changeBlankCount', $event)" /></label><span class="muted">每组20空，按空位分别保存</span></div><el-form label-position="top" @submit.prevent><el-form-item v-for="index in blankIndices" :key="index" :label="`第${index + 1}空参考答案`"><el-input v-model="(draft.content.referenceAnswer as string[])[index]" :aria-label="`第${index + 1}空参考答案`" :disabled="disabled" /></el-form-item></el-form><el-pagination :current-page="blankPage" :page-size="20" :total="draft.content.blankCount" layout="total, prev, pager, next" @current-change="emit('blankGroup', $event)" /></template>
          <el-input v-else v-model="draft.content.referenceAnswer as string" type="textarea" :rows="5" aria-label="简答参考答案" :disabled="disabled" placeholder="可留空，按原文保存" />
        </el-card>
        <el-card shadow="never"><el-form label-position="top" @submit.prevent><el-form-item label="评分说明"><el-input v-model="draft.content.rubric" aria-label="题目评分说明" type="textarea" :rows="3" :disabled="disabled" /></el-form-item><el-form-item label="知识点标签"><el-input v-model="tagsValue" aria-label="题目知识点" placeholder="用顿号或逗号分隔，最多20个，每个最多50字" :disabled="disabled" /></el-form-item></el-form></el-card>
      </div>
</template>

<style scoped>
.question-form { min-width: 0; display: grid; gap: 20px; }
.question-basic-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.question-option-editor { padding: 16px 0; border-top: 1px solid #e0e8e5; }
.option-heading { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.blank-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 24px; }
.image-limits { font-size: 12px; line-height: 1.8; }
</style>
