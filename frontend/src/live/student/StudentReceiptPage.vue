<script setup lang="ts">
import { useRoute } from "vue-router";
import { formatBeijing } from "../tasks/timing";
import { useStudentTask } from "./task-flow";
const id=String(useRoute().params.taskId),f=useStudentTask(id,true);
</script>
<template><section class="student-receipt"><el-alert v-if="f.error.value" :title="f.error.value" type="warning" :closable="false"><el-button @click="f.load">重新核对回执</el-button></el-alert><el-skeleton v-if="f.loading.value&&!f.receipt.value" :rows="5" animated/><el-card v-if="f.receipt.value" shadow="never" data-testid="live-student-receipt"><el-result icon="success" title="试卷已提交" :sub-title="f.receipt.value.title"/><dl><dt>提交方式</dt><dd>{{f.receipt.value.submissionSource==='timeout'?'到时由系统自动交卷':f.receipt.value.submissionSource==='student'?'本人主动交卷':'历史提交'}}</dd><dt>提交时间</dt><dd>{{formatBeijing(f.receipt.value.submittedAt)}}</dd><dt>提交编号</dt><dd>{{f.receipt.value.taskStudentId}}</dd></dl><p>服务器已确认本次提交，无需重复交卷。</p></el-card><div class="receipt-actions"><router-link to="/live/student/tasks"><el-button type="primary">返回我的试卷</el-button></router-link><router-link v-if="!f.receipt.value" :to="`/live/student/tasks/${id}`"><el-button>返回任务核对状态</el-button></router-link></div></section></template>
<style scoped>.student-receipt{max-width:800px;margin:24px auto}dl{display:grid;grid-template-columns:110px 1fr;gap:16px}dt{color:#71878f}dd{margin:0;overflow-wrap:anywhere}.receipt-actions{display:flex;gap:16px;margin-top:24px}.student-receipt p{line-height:1.8;color:#61777c}</style>
