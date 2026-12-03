<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { formatBeijing } from "../../tasks/timing";
import { answerReviewLabels, pointAnswerStatus } from "./answer-review";
import { rangeDays } from "./location";
import { usePointAnswerFlow } from "./point-answer-flow";
import StudentAnswerDetail from "./StudentAnswerDetail.vue";
import type { StudentPointAnswerTarget } from "./types";

const props = defineProps<{ target: StudentPointAnswerTarget | null }>();
const emit = defineEmits<{ close: [] }>();
const flow = usePointAnswerFlow(() => props.target, () => emit("close"));
const recent = computed(() => props.target?.mode === "recent-losses");
const title = computed(() => recent.value ? "近期失分题" : "考点作答记录");
const dateLabel = computed(() => {
  if (!props.target || flow.history.value) return "";
  const { fromDay, toDay } = rangeDays(props.target.from, props.target.to);
  return `${fromDay} 至 ${toDay}`;
});
const detail = ref<HTMLElement>();
const navigation = ref<HTMLElement>();
watch(flow.selected, () => detail.value && (detail.value.scrollTop = 0));
watch(flow.history, () => navigation.value && (navigation.value.scrollTop = 0));
</script>

<template>
  <el-drawer
    :model-value="!!target"
    :title="title"
    append-to-body
    destroy-on-close
    class="student-point-answer-drawer"
    size="min(1100px, 100%)"
    @close="emit('close')"
  >
    <section v-if="target" class="point-answers" data-testid="student-point-answers">
      <header class="point-header">
        <div class="point-heading">
          <p v-if="target.path" class="point-path">{{ target.path }}</p>
          <h2>{{ target.name }}</h2>
          <p class="point-scope">
            <span>{{ target.subject }}</span>
            <span v-if="dateLabel">{{ dateLabel }}</span>
            <span v-if="recent">最近 3 份有正式评分的答卷</span>
          </p>
        </div>
        <div v-if="!recent" class="range-options" role="group" aria-label="作答时间范围">
          <button type="button" :aria-pressed="!flow.history.value" @click="flow.setHistory(false)">当前时间范围</button>
          <button type="button" :aria-pressed="flow.history.value" @click="flow.setHistory(true)">全部时间</button>
        </div>
      </header>

      <div v-if="flow.items.value.length" class="point-answer-columns">
        <aside class="answer-list">
          <header>
            <h3>试卷与题号</h3>
            <span>{{ flow.total.value }} 题次</span>
          </header>
          <nav ref="navigation" aria-label="试卷与题号" data-testid="student-point-answer-list">
            <section
              v-for="{ task, rows } in flow.groups.value"
              :key="task.taskId"
              class="answer-task"
              data-testid="student-point-answer-task"
            >
              <h4>{{ task.taskTitle }}</h4>
              <p>{{ formatBeijing(task.submittedAt) }} 交卷</p>
              <div class="answer-rows">
                <button
                  v-for="row in rows"
                  :key="row.answerId"
                  type="button"
                  class="answer-row"
                  data-testid="student-point-answer-row"
                  :data-answer-id="row.answerId"
                  :data-status="pointAnswerStatus(row)"
                  :aria-current="row.answerId === flow.selected.value?.answerId ? 'true' : undefined"
                  @click="flow.choose(row)"
                >
                  <strong>第{{ row.order }}题</strong>
                  <span>{{ answerReviewLabels[pointAnswerStatus(row)] }}</span>
                  <span v-if="row.score !== null" class="row-score">{{ row.score }}/{{ row.fullScore }} 分</span>
                </button>
              </div>
            </section>
            <p v-if="flow.listError.value" class="list-error" role="alert">{{ flow.listError.value }}</p>
            <el-button
              v-if="flow.hasMore.value"
              class="more-answers"
              :loading="flow.listLoading.value"
              @click="flow.loadMore"
            >{{ flow.listError.value ? "重试加载" : "加载更多" }}</el-button>
          </nav>
        </aside>
        <div ref="detail" class="selected-answer" data-testid="student-point-answer-detail" :aria-busy="flow.answerLoading.value">
          <el-alert v-if="flow.answerError.value" :title="flow.answerError.value" type="error" :closable="false">
            <el-button link type="primary" @click="flow.retryAnswer">重试读取题目</el-button>
          </el-alert>
          <el-skeleton v-else-if="flow.answerLoading.value" :rows="6" animated />
          <StudentAnswerDetail v-else-if="flow.answer.value" :answer="flow.answer.value" />
        </div>
      </div>
      <el-alert v-else-if="flow.listError.value" :title="flow.listError.value" type="error" :closable="false">
        <el-button link type="primary" @click="flow.loadMore">重试读取题目</el-button>
      </el-alert>
      <el-skeleton v-else-if="flow.listLoading.value" :rows="5" animated />
      <p v-else-if="flow.total.value === 0" class="empty-answers" role="status">
        {{ recent ? "近期答卷中没有这个考点的失分题。" : "此范围暂无这个考点的作答记录。" }}
      </p>
    </section>
  </el-drawer>
</template>

<style scoped src="./answer-status.css"></style>

<style scoped>
:global(.student-point-answer-drawer .el-drawer__header) {
  margin: 0;
  padding-block: 12px;
  border-bottom: 1px solid #e5eeea;
}
:global(.student-point-answer-drawer .el-drawer__body) { min-height: 0; padding-block: 14px; }
.point-answers { display: flex; flex-direction: column; gap: 14px; height: 100%; container-type: inline-size; }
.point-header { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 10px; }
.point-heading { min-width: 0; }
.point-header h2 { margin: 2px 0; color: #204842; font-size: 21px; overflow-wrap: anywhere; }
.point-path, .point-scope { color: #546c73; margin: 0; font-size: 13px; }
.point-scope { display: flex; flex-wrap: wrap; gap: 3px 12px; }
.range-options { display: flex; padding: 2px; border: 1px solid #dce6e8; background: #f5f8f7; border-radius: 6px; }
.range-options button {
  padding: 5px 10px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #365550;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.range-options button[aria-pressed="true"] { background: #e0eee9; color: #1d5f54; font-weight: 600; }
.point-answer-columns {
  display: grid;
  grid-template-columns: 235px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  gap: 14px;
}
.answer-list {
  min-height: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  border: 1px solid #dce6e8;
  border-radius: 8px;
  background: #fafcfc;
}
.answer-list > header {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  align-items: baseline;
  padding: 9px 11px;
  border-bottom: 1px solid #e1ebe8;
}
.answer-list h3, .answer-task h4 { color: #294b47; margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.answer-list header span, .answer-task p { color: #546c73; font-size: 11px; }
.answer-list nav, .selected-answer { min-height: 0; min-width: 0; overflow: auto; overscroll-behavior: contain; }
.answer-list nav { padding: 0 10px 8px; scrollbar-width: thin; }
.answer-task { padding-block: 9px; border-bottom: 1px solid #e1ebe8; }
.answer-task p { margin: 2px 0 6px; }
.answer-rows { display: grid; gap: 4px; }
.answer-row {
  min-width: 0;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px 7px;
  width: 100%;
  border: 1px solid transparent;
  border-radius: 5px;
  padding: 5px 6px;
  font: inherit;
  font-size: 12px;
  text-align: start;
  color: var(--status-color);
  background: var(--status-background);
  cursor: pointer;
}
.answer-row[aria-current="true"] { border-color: #0e766d; box-shadow: inset 0 0 0 1px #0e766d; }
.answer-row:hover { border-color: currentColor; }
.answer-row:focus-visible, .range-options button:focus-visible { outline: 2px solid #0e766d; outline-offset: 1px; }
.row-score { margin-inline-start: auto; white-space: nowrap; font-variant-numeric: tabular-nums; }
.selected-answer { padding-inline-end: 4px; container-type: inline-size; }
.list-error { color: #9f3131; margin: 8px 0; font-size: 12px; }
.more-answers { width: 100%; margin-top: 8px; }
.empty-answers { border: 1px solid #dce6e8; border-radius: 8px; color: #546c73; padding: 16px; margin: 0; }

@container (max-width: 620px) {
  .point-answer-columns { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 32%) minmax(0, 1fr); gap: 10px; }
  .answer-rows { grid-template-columns: repeat(auto-fit, minmax(min(110px, 100%), 1fr)); }
}
</style>
