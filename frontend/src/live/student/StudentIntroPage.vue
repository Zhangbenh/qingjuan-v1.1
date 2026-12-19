<script setup lang="ts">
import { useRoute, useRouter } from "vue-router";
import PageHeading from "../../shared/components/PageHeading.vue";
import { formatBeijing, availabilityLabels } from "../tasks/timing";
import { useStudentTask } from "./task-flow";
const route=useRoute(),router=useRouter(),id=String(route.params.taskId),f=useStudentTask(id);
async function begin(){const value=await f.start();if(value?.answerStatus==='draft')await router.push(`/live/student/tasks/${id}/answer`);else if(value?.answerStatus==='submitted')await router.push(`/live/student/tasks/${id}/receipt`);}
</script>
<template><section class="student-intro"><router-link to="/live/student/tasks">← 我的试卷</router-link><PageHeading :title="f.view.value?.title??'试卷说明'" description="先核对要求与时间规则，再开始本次作答。"/><el-alert v-if="f.error.value" :title="f.error.value" type="error" :closable="false"><el-button @click="f.load">重新核对任务</el-button></el-alert><el-skeleton v-if="f.loading.value&&!f.view.value" :rows="6" animated/><el-card v-if="f.view.value" shadow="never"><template v-if="f.view.value.answerStatus==='submitted'"><el-result icon="success" title="这份试卷已提交"><template #extra><router-link :to="`/live/student/tasks/${id}/receipt`"><el-button type="primary">查看提交回执</el-button></router-link></template></el-result></template><template v-else><el-tag>{{availabilityLabels[f.view.value.availability]}}</el-tag><dl><dt>题量与满分</dt><dd>{{f.view.value.questionCount}}题 · {{f.view.value.fullScore}}分</dd><dt>开放时间</dt><dd>{{f.view.value.opensAt?formatBeijing(f.view.value.opensAt):'发布后立即'}}</dd><dt>统一截止</dt><dd>{{f.view.value.closesAt?formatBeijing(f.view.value.closesAt):'不限'}}</dd><dt>个人时长</dt><dd>{{f.view.value.timeLimitMinutes===null?'不限':`${f.view.value.timeLimitMinutes}分钟，首次开始后计时`}}</dd><dt v-if="f.view.value.effectiveDeadlineAt">你的有效截止</dt><dd v-if="f.view.value.effectiveDeadlineAt">{{formatBeijing(f.view.value.effectiveDeadlineAt)}}</dd></dl><h2>答题说明</h2><p class="instructions">{{f.view.value.instructions||'请独立完成作答，检查后提交。'}}</p><el-alert title="刷新或离开不会暂停计时。输入停顿后自动保存；答题到时或教师结束任务时，系统只收取服务器已经保存的答案。尚未保存的修改仅留在当前页面，刷新或关闭会丢失。" type="info" :closable="false"/><div class="intro-actions"><el-button v-if="f.view.value.answerStatus==='not_started'" type="primary" :disabled="!f.view.value.canStart||f.loading.value" :loading="f.starting.value" @click="begin">开始答题</el-button><router-link v-else :to="`/live/student/tasks/${id}/answer`"><el-button type="primary">{{f.view.value.canSave?'继续答题':'查看作答状态'}}</el-button></router-link><el-button :loading="f.loading.value" @click="f.load">刷新任务状态</el-button></div><p v-if="f.view.value.answerStatus==='not_started'&&f.view.value.timeLimitMinutes!==null">个人限时任务在点击开始前不会显示题面。</p></template></el-card></section></template>
<style scoped>.student-intro{max-width:960px;margin:auto}.student-intro>a{color:var(--el-color-primary)}dl{display:grid;grid-template-columns:130px 1fr;gap:12px;margin:24px 0}dt{color:#71878f}dd{margin:0}.instructions{white-space:pre-wrap;line-height:1.8}.intro-actions{display:flex;gap:16px;margin-top:24px}</style>
<style scoped>
@media (max-width: 767px) {
  :global(body.qj-student .student-intro){ min-width: 0; }
  :global(body.qj-student .student-intro > a){
    min-height: 44px;
    display: inline-flex;
    align-items: center;
  }
  :global(body.qj-student .student-intro dl){ grid-template-columns: minmax(0, 1fr); gap: 4px 0; }
  :global(body.qj-student .student-intro dd){ overflow-wrap: anywhere; }
  :global(body.qj-student .intro-actions){ flex-wrap: wrap; }
  :global(body.qj-student .intro-actions > .el-button),
  :global(body.qj-student .intro-actions > a){ flex: 1 1 100%; min-width: 0; }
  :global(body.qj-student .intro-actions .el-button){ width: 100%; min-height: 44px; }
}
</style>
