<script setup lang="ts">
import { computed } from "vue";
import { openQualityIssues, qualityLabels, validateQualityReview, qualityReviewChanged } from "./quality";
import type { RecognitionQuality, QualityIssue, QualityReviewInput } from "./types";
const props = defineProps<{ quality?: RecognitionQuality | null; modelValue: QualityReviewInput; disabled: boolean; dirty: boolean; busy: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [value: QualityReviewInput]; locate: [issue: QualityIssue]; source: [issue: QualityIssue]; recheck: []; save: [] }>();
const issues = computed(() => openQualityIssues(props.quality));
const reviewError = computed(() => qualityReviewChanged(props.modelValue) ? validateQualityReview(props.modelValue, props.quality) : '');
function update(patch: Partial<QualityReviewInput>) { emit('update:modelValue', { ...props.modelValue, ...patch }); }
function toggle(id: string, checked: boolean) { update({ issueIds: checked ? [...new Set([...props.modelValue.issueIds, id])] : props.modelValue.issueIds.filter((value) => value !== id) }); }
const outcomes = { passed: '检查通过', issues: '仍有问题', invalid: '结果无效', unavailable: '复核暂不可用' };
</script>
<template>
  <section class="quality-panel" aria-label="识题质量检查">
    <div class="quality-heading"><h3>内容质量检查</h3><el-tag :type="quality?.status === 'checked' ? 'success' : 'warning'">{{ quality ? qualityLabels[quality.status] : '尚未完成原图复核' }}</el-tag></div>
    <p class="muted">识别任务完成只表示草稿已生成。检查项处理后，仍需你核对题意、配图、答案与知识点，再确认为可用。</p>
    <el-alert v-if="!quality" title="这份旧草稿尚无质量记录，请重新读取或发起原图复核。" type="warning" :closable="false" />
    <div v-for="issue in issues" :key="issue.id" class="quality-issue" :class="{ blocking: issue.severity === 'blocking' }" :data-quality-issue="issue.id" :data-quality-code="issue.code">
      <div class="issue-heading"><strong>{{ issue.message }}</strong><el-tag size="small" :type="issue.severity === 'blocking' ? 'warning' : 'info'">{{ issue.severity === 'blocking' ? '确认前须处理' : '核对提示' }}</el-tag></div>
      <p class="muted">{{ issue.location === 'stem' ? '题干' : issue.location.startsWith('option:') ? issue.location.replace('option:', '选项 ') : issue.location === 'referenceAnswer' ? '参考答案' : issue.location === 'knowledgePointIds' ? '知识点' : '整道题' }}</p>
      <div class="issue-actions"><el-button size="small" :disabled="disabled" @click="emit('source', issue)">定位原图</el-button><el-button size="small" :disabled="disabled" @click="emit('locate', issue)">定位编辑位置</el-button><span v-if="issue.requiresEdit" class="edit-required">请修改对应内容并保存，不能直接勾选通过。</span><el-checkbox v-else-if="issue.code !== 'SOURCE_REVIEW_REQUIRED'" :model-value="modelValue.issueIds.includes(issue.id)" :disabled="disabled" @update:model-value="toggle(issue.id, $event === true)">此项已对照原图核对</el-checkbox><span v-else class="edit-required">请使用下方整题核对确认，并填写核对说明。</span></div>
    </div>
    <p v-if="quality && !issues.length" class="muted">当前没有未解决的问题记录。</p>
    <details v-if="quality?.attempts.length" class="quality-attempts"><summary>复核与纠正记录（{{ quality.attempts.length }}）</summary><ol><li v-for="(attempt, index) in quality.attempts" :key="index">{{ attempt.stage === 'review' ? '原图复核' : '局部纠正' }} · 第{{ attempt.attempt + 1 }}轮 · {{ outcomes[attempt.outcome] }}<span v-if="attempt.changes?.length"> · 修改位置：{{ attempt.changes.join('、') }}</span><p v-if="attempt.message">{{ attempt.message }}</p></li></ol></details>
    <div v-if="quality" class="quality-review-form">
      <el-checkbox :model-value="modelValue.confirmSource" :disabled="disabled" @update:model-value="update({ confirmSource: $event === true })">我已对照原图核对当前题目</el-checkbox>
      <p class="image-review-note">配图须逐一核对完整边界、图内标注和比例尺，AI未报错也需核对。</p>
      <el-input :model-value="modelValue.note" aria-label="质量核对说明" type="textarea" :rows="2" maxlength="1000" show-word-limit :disabled="disabled" placeholder="记录已经修改或确认的内容；勾选核对项时必填" @update:model-value="update({ note: $event })" />
      <p v-if="reviewError" class="review-error" role="status">{{ reviewError }}</p>
    </div>
    <div class="quality-actions"><el-button :disabled="disabled || dirty || busy" :loading="busy" @click="emit('recheck')">重新对照原图复核</el-button><el-button v-if="qualityReviewChanged(modelValue)" type="primary" plain :disabled="disabled || !!reviewError" @click="emit('save')">保存草稿与核对记录</el-button></div>
    <p class="muted">重新复核按已保存内容进行，最多两次局部纠正；返回的新建议需主动采用，不会覆盖当前输入。核对记录保存后才生效。</p>
  </section>
</template>
<style scoped>
.quality-panel { margin: 20px 0; border-top: 1px solid #dce7e2; padding-top: 16px; }.quality-heading,.issue-heading,.issue-actions,.quality-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }.quality-heading h3 { margin: 0; }.muted { color: #61777c; font-size: 13px; line-height: 1.8; overflow-wrap: anywhere; }.quality-issue { border: 1px solid #dce7e2; border-radius: 6px; padding: 12px; margin-top: 10px; }.quality-issue.blocking { border-color: #e8cfa3; background: #fffcf5; }.issue-heading strong { flex: 1; min-width: 170px; font-size: 14px; line-height: 1.7; }.issue-actions { margin-top: 8px; }.edit-required { color: #926027; font-size: 12px; }.quality-review-form { display: grid; gap: 10px; margin-top: 16px; }.image-review-note { margin: -2px 0 0; color: #926027; font-size: 13px; line-height: 1.8; }.quality-attempts { margin-top: 16px; font-size: 13px; line-height: 1.8; }.quality-attempts li { padding: 3px 0; }.quality-attempts p { margin: 0; }.quality-actions { margin-top: 12px; }.review-error { margin: 0; color: #aa4b2c; font-size: 13px; }
</style>
