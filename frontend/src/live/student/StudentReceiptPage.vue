<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { formatHundredScore } from "../analytics/model";
import { formatBeijing } from "../tasks/timing";
import { useStudentTask } from "./task-flow";

const id = String(useRoute().params.taskId);
const { receiptResult, error, loading, load } = useStudentTask(id, true);
const receipt = computed(() => receiptResult.value?.receipt);
const result = computed(() => receiptResult.value?.result);
const rawScore = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
</script>

<template>
  <section class="student-receipt">
    <el-alert v-if="error" :title="error" type="warning" :closable="false">
      <el-button @click="load">重新核对回执</el-button>
    </el-alert>
    <el-skeleton v-if="loading && !receipt" :rows="5" animated />
    <el-card v-if="receipt" shadow="never" data-testid="live-student-receipt">
      <el-result icon="success" title="试卷已提交" :sub-title="receipt.title" />
      <section class="receipt-score" aria-labelledby="student-receipt-score-heading" aria-live="polite">
        <div class="score-heading">
          <h2 id="student-receipt-score-heading">本次成绩</h2>
          <span v-if="result?.status === 'graded'">百分制</span>
        </div>
        <template v-if="result?.status === 'graded'">
          <p class="score-value" data-testid="student-receipt-percent">{{ formatHundredScore(result.totalScore, result.fullScore) }}</p>
          <p class="score-detail" data-testid="student-receipt-raw">原卷得分 {{ rawScore.format(result.totalScore) }} / {{ rawScore.format(result.fullScore) }}</p>
        </template>
        <template v-else>
          <p class="score-pending">阅卷中</p>
          <p class="score-detail">整份试卷阅完后，成绩会在这里显示。</p>
        </template>
      </section>
      <dl>
        <dt>提交方式</dt>
        <dd>{{ receipt.submissionSource === 'timeout' ? '到时由系统自动交卷' : receipt.submissionSource === 'student' ? '本人主动交卷' : '历史提交' }}</dd>
        <dt>提交时间</dt><dd>{{ formatBeijing(receipt.submittedAt) }}</dd>
        <dt>提交编号</dt><dd>{{ receipt.taskStudentId }}</dd>
      </dl>
    </el-card>
    <div class="receipt-actions">
      <router-link to="/live/student/tasks"><el-button type="primary">返回我的试卷</el-button></router-link>
      <router-link v-if="!receipt" :to="`/live/student/tasks/${id}`"><el-button>返回任务核对状态</el-button></router-link>
    </div>
  </section>
</template>

<style scoped>
.student-receipt { max-width: 800px; margin: 24px auto; }
.receipt-score { padding: 20px 24px; background: #eff7f4; border: 1px solid #dbeae4; border-radius: 8px; }
.score-heading { display: flex; align-items: baseline; gap: 12px; }
.score-heading h2 { margin: 0; color: #284b46; font-size: 16px; }
.score-heading span { color: #56746e; font-size: 12px; }
.score-value { margin: 8px 0 6px; color: #0e7468; font-size: 44px; font-weight: 700; line-height: 1.2; font-variant-numeric: tabular-nums; }
.score-pending { margin: 10px 0 4px; color: #39655d; font-size: 20px; font-weight: 600; }
.score-detail { margin: 0; color: #4c6c65; font-size: 14px; }
dl { display: grid; grid-template-columns: 110px 1fr; gap: 16px; margin: 24px 0 0; }
dt { color: #71878f; }
dd { margin: 0; overflow-wrap: anywhere; }
.receipt-actions { display: flex; gap: 16px; margin-top: 24px; }
</style>
