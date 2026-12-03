<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { hasPrefillableSuggestions, importMatchingPaused, importMatchingPending, type ImportMatchingContext } from "./types";
const props = defineProps<{ context: ImportMatchingContext; stale: boolean; disabled: boolean; draft: boolean; adopted: boolean }>();
const emit = defineEmits<{ adopt: [ids: string[]]; manual: [] }>();
const selected = ref<string[]>([]);
const matchingPaused = computed(() => importMatchingPaused(props.context.status, props.context.matchingAvailable));
const needsReview = computed(() => props.draft && props.context.status === "matched" && !hasPrefillableSuggestions(props.context));
const emptyHint = computed(() => {
  if (matchingPaused.value) return "匹配暂停，服务恢复后可到来源批次刷新进度。";
  if (importMatchingPending(props.context.status)) return "正在匹配，题目内容已保存。可去来源批次查看进度，或直接手工选择。";
  return "暂无可采用的建议，请在本册目录中手工选择。";
});
watch(() => JSON.stringify([props.context.runId, props.context.status, props.context.suggestions, props.context.warnings]), () => {
  selected.value = hasPrefillableSuggestions(props.context) ? props.context.suggestions.map((suggestion) => suggestion.knowledgePointId) : [];
}, { immediate: true });
function manualSelect() { document.querySelector<HTMLElement>('[data-quality-field="knowledgePointIds"]')?.scrollIntoView({ behavior: "smooth", block: "center" }); }
</script>
<template>
  <el-card shadow="never" class="matching-suggestions" data-testid="import-matching-context"><div class="matching-heading"><h2>导入知识点校对</h2><router-link :to="`/live/teacher/questions/imports/${context.jobId}`">来源批次</router-link></div><p class="muted">原题号 {{ context.sourceNumber ?? '未填写' }} · 包内标识 {{ context.importKey }}。原题号只用于溯源，不加入题干。知识点仅限上传时选择的册书。</p>
    <el-alert v-if="!context.matchingAvailable" title="AI匹配暂不可用。题库草稿已保存，可手工选择本册知识点，不影响校对确认。" type="warning" :closable="false" />
    <el-alert v-if="stale && context.suggestions.length && draft" title="建议已过期：题面或服务器版本有变化，不能直接采用。请保存后去批次重新匹配，或手工校对知识点。" type="warning" :closable="false" />
    <el-alert v-if="context.error" :title="context.error.message" type="warning" :closable="false" />
    <el-tag v-if="needsReview" type="warning" size="small">待核对</el-tag>
    <p v-for="warning in context.warnings" :key="warning" class="matching-warning">{{ warning }}</p>
    <el-checkbox-group v-if="context.suggestions.length" v-model="selected" :disabled="disabled || stale || !draft" aria-label="AI知识点建议"><div v-for="suggestion in context.suggestions" :key="suggestion.knowledgePointId" class="matching-proposal"><el-checkbox :value="suggestion.knowledgePointId"><strong>{{ suggestion.path.join(' / ') }}</strong></el-checkbox><p><span>推荐理由：</span>{{ suggestion.reason }}</p><p><span>题目依据：</span>{{ suggestion.evidence }}</p></div></el-checkbox-group>
    <p v-else class="muted">{{ emptyHint }}</p>
    <div v-if="draft" class="matching-actions"><el-button v-if="context.suggestions.length" type="primary" plain :disabled="disabled || stale || !selected.length" @click="emit('adopt', selected)">采用所选知识点</el-button><el-button :disabled="disabled" @click="manualSelect">手工选择知识点</el-button><el-button v-if="adopted && stale" :disabled="disabled" @click="emit('manual')">改为人工校对</el-button><router-link :to="`/live/teacher/questions/imports/${context.jobId}`">{{ matchingPaused ? '去批次查看进度' : '去批次重新匹配' }}</router-link></div>
    <p class="muted">采用只填入当前表单；保存草稿后仍需“确认为可用”，同一道题才能组卷。</p>
  </el-card>
</template>
<style scoped>
.matching-suggestions { margin-bottom: 24px; }.matching-heading { display:flex;align-items:center;justify-content:space-between;gap:12px; }.matching-heading h2 { margin:0; }.matching-suggestions a { color:#0f766e; }.matching-suggestions .el-alert { margin:12px 0; }.muted,.matching-warning,.matching-proposal p { font-size:13px;line-height:1.8;overflow-wrap:anywhere; }.muted { color:#698087; }.matching-warning { color:#94671d; }.matching-proposal { padding:12px 0;border-bottom:1px solid #e4ece8; }.matching-proposal :deep(.el-checkbox) { height:auto;align-items:flex-start;line-height:1.8; }.matching-proposal :deep(.el-checkbox__input) { margin-top:5px; }.matching-proposal :deep(.el-checkbox__label) { white-space:normal;overflow-wrap:anywhere; }.matching-proposal p { margin:6px 0 0 24px; }.matching-proposal p span { color:#698087; }.matching-actions { display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:16px; }.matching-actions .el-button { margin-left:0; }
</style>
