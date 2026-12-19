<script setup lang="ts">
import { computed } from "vue";
import BlocksView from "../questions/BlocksView.vue";
import type { AnswerValue, StudentQuestion } from "./types";
const props=defineProps<{question:StudentQuestion;modelValue:AnswerValue;disabled?:boolean}>();
const emit=defineEmits<{"update:modelValue":[value:AnswerValue]}>();
const array=computed(()=>Array.isArray(props.modelValue)?props.modelValue:[]);
function blank(index:number,value:string){const next=Array.from({length:props.question.blankCount},(_,i)=>array.value[i]??"");next[index]=value;emit("update:modelValue",next);}
</script>
<template>
  <div class="student-answer-input">
    <el-radio-group v-if="question.questionType==='single'||question.questionType==='judge'" :model-value="modelValue" :disabled="disabled" @update:model-value="(value: string | number | boolean | undefined)=>emit('update:modelValue',String(value))">
      <template v-if="question.questionType==='judge'"><el-radio value="true" border>正确</el-radio><el-radio value="false" border>错误</el-radio></template>
      <el-radio v-for="option in question.options" v-else :key="option.id" :value="option.id" border :aria-label="`选项${option.id}`"><strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" /></el-radio>
    </el-radio-group>
    <el-checkbox-group v-else-if="question.questionType==='multiple'" :model-value="array" :disabled="disabled" @update:model-value="(value: (string | number | boolean)[])=>emit('update:modelValue',value.map(String))"><el-checkbox v-for="option in question.options" :key="option.id" :value="option.id" border :aria-label="`选项${option.id}`"><strong>{{ option.id }}.</strong><BlocksView :blocks="option.content" /></el-checkbox></el-checkbox-group>
    <div v-else-if="question.questionType==='blank'" class="student-blanks"><label v-for="n in question.blankCount" :key="n"><span>第{{ n }}空</span><el-input :model-value="array[n-1]??''" :aria-label="`第${n}空答案`" :disabled="disabled" @update:model-value="(value: string)=>blank(n-1,value)" /></label></div>
    <el-input v-else :model-value="typeof modelValue==='string'?modelValue:''" type="textarea" :rows="8" aria-label="简答题答案" :disabled="disabled" placeholder="写下你的答案" @update:model-value="(value: string)=>emit('update:modelValue',value)" />
  </div>
</template>
<style scoped>
.student-answer-input{margin-top:24px}.el-radio-group,.el-checkbox-group{display:flex;flex-direction:column;align-items:stretch;gap:12px;width:100%}.el-radio,.el-checkbox{margin:0;min-height:48px;height:auto;white-space:normal;padding:12px 16px}.student-answer-input :deep(.el-radio__label),.student-answer-input :deep(.el-checkbox__label){display:flex;gap:12px;white-space:normal;line-height:1.8;min-width:0;width:100%}.student-answer-input :deep(.blocks-view){flex:1}.student-blanks{display:grid;gap:14px}.student-blanks label{display:grid;grid-template-columns:70px 1fr;align-items:center;gap:12px}
@media (max-width: 1023px) {
  :global(body.qj-student .student-answer-input .el-input__inner),
  :global(body.qj-student .student-answer-input .el-textarea__inner){ font-size: 16px; }
  :global(body.qj-student .student-blanks label){ grid-template-columns: minmax(0, 72px) minmax(0, 1fr); }
}
</style>
