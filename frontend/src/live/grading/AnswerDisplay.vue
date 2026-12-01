<script setup lang="ts">
import { computed } from "vue";
import BlocksView from "../questions/BlocksView.vue";
import type { QuestionContent } from "../questions/types";
const props=defineProps<{question:Pick<QuestionContent, "questionType" | "options">;value:string|string[];lazyImages?:boolean}>();
const values=computed(()=>Array.isArray(props.value)?props.value:[props.value]);
const unanswered=computed(()=>values.value.length===0||values.value.every(value=>!value.trim()));
</script>
<template><div class="real-answer-display"><p v-if="unanswered" class="answer-empty">未作答</p><template v-else-if="question.questionType==='single'||question.questionType==='multiple'"><div v-for="id in values" :key="id" class="answer-choice"><strong>{{id}}.</strong><BlocksView v-if="question.options.find(option=>option.id===id)" :blocks="question.options.find(option=>option.id===id)!.content" :lazy-images="lazyImages"/><span v-else>{{id}}</span></div></template><p v-else-if="question.questionType==='judge'">{{value==='true'?'正确':'错误'}}</p><ol v-else-if="question.questionType==='blank'" class="answer-blanks"><li v-for="(answer,index) in values" :key="index"><span>第{{index+1}}空：</span>{{answer||'未作答'}}</li></ol><p v-else>{{value}}</p></div></template>
<style scoped>.real-answer-display{font-size:16px;line-height:1.85;white-space:pre-wrap;overflow-wrap:anywhere;min-width:0}.answer-choice{display:grid;grid-template-columns:24px minmax(0,1fr);gap:8px;margin-bottom:12px}.answer-empty{color:#849398;font-style:italic}.answer-blanks{list-style:none;padding:0;margin:0}.answer-blanks span{color:#71878f}.real-answer-display p{margin:0}</style>
