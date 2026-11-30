<script setup lang="ts">
import { computed } from "vue";
import type { ResultCell, ResultRow, TaskResultsPage } from "./types";

const props = defineProps<{
  results: TaskResultsPage;
  fullScore: number;
  selectedId?: string;
}>();
const emit = defineEmits<{ select: [id: string]; inspect: [row: ResultRow, cell: ResultCell] }>();

const submitted = computed(() => props.results.items.filter(row => row.answerStatus === "submitted").length);
const graded = computed(() => props.results.items.filter(row => row.totalScore !== null).length);
const selected = computed(() => props.results.items.find(row => row.taskStudentId === props.selectedId && row.totalScore !== null));
const ticks = computed(() => props.fullScore > 0 ? [0, 0.5, 1] : [0]);
const axisLabel = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 3 });
const maxQuestionScore = computed(() => props.results.questions.reduce((max, question) => Math.max(max, question.fullScore), 0));
const losses = computed(() => {
  const row = selected.value;
  if (!row) return [];
  return props.results.questions.flatMap((question, index) => {
    const cell = row.cells[index];
    if (!cell || cell.score === null || cell.gradingState !== "graded" || !cell.answerId) return [];
    const lostCents = Math.round(question.fullScore * 100) - Math.round(cell.score * 100);
    return lostCents > 0 ? [{ question, cell, score: cell.score, lost: lostCents / 100 }] : [];
  }).sort((a, b) => b.lost - a.lost || a.question.order - b.question.order).slice(0, 3);
});

function scorePosition(score: number) {
  return props.fullScore > 0 ? `${(score / props.fullScore) * 100}%` : "0%";
}

function visibleNumber(number: string) {
  const characters = Array.from(number);
  return characters.length > 6 ? `…${characters.slice(-5).join("")}` : number;
}
</script>

<template>
  <section class="student-scores" :aria-label="`学生成绩图，满分 ${fullScore} 分`" data-testid="student-score-chart">
    <header class="scores-heading">
      <div class="scores-intro">
        <h2>学生总分</h2>
        <span v-if="results.items.length" class="scores-progress">
          {{ results.total > results.items.length ? '本页' : '' }}已阅 <strong>{{ graded }}</strong> / 已交 <strong>{{ submitted }}</strong>
        </span>
      </div>
      <slot name="actions" />
    </header>
    <el-empty v-if="!results.items.length" description="该范围暂无固定接收学生" :image-size="52" />
    <template v-else>
      <div class="scores-chart-layout">
        <div class="scores-scale" aria-hidden="true">
          <span class="axis-unit">总分</span>
          <div class="scores-ticks">
            <span v-for="tick in ticks" :key="tick" :style="{ bottom: `${tick * 100}%` }">{{ axisLabel.format(fullScore * tick) }}</span>
          </div>
          <span class="axis-student">学号</span>
        </div>
        <div class="scores-scroll">
          <div class="scores-plot" :style="{ '--students': results.items.length }">
            <div class="scores-guides" aria-hidden="true">
              <i v-for="tick in ticks" :key="tick" :style="{ bottom: `${tick * 100}%` }" />
            </div>
            <div v-for="row in results.items" :key="row.taskStudentId" class="scores-column">
              <div class="score-lane">
                <button v-if="row.totalScore !== null" type="button" class="score-point" data-testid="student-score-point"
                  :style="{ '--score-position': scorePosition(row.totalScore) }"
                  :aria-label="`${row.student.name} · 学号 ${row.student.number} · 总分 ${row.totalScore} 分`"
                  :title="`${row.student.name} · ${row.student.className}`"
                  :aria-pressed="selected?.taskStudentId === row.taskStudentId"
                  @click="emit('select', row.taskStudentId)">
                  <i aria-hidden="true" />
                  <span>{{ row.totalScore }}</span>
                </button>
              </div>
              <span class="scores-number" :aria-label="row.student.number" :title="`${row.student.number} · ${row.student.name} · ${row.student.className}`">{{ visibleNumber(row.student.number) }}</span>
              <span v-if="row.totalScore === null" class="scores-status" :class="{ 'is-pending': row.answerStatus === 'submitted' }"
                data-testid="student-score-not-graded" :title="`${row.student.name} · ${row.student.className}`">
                {{ row.answerStatus === 'submitted' ? '待阅' : '未交' }}
              </span>
            </div>
          </div>
        </div>
      </div>
      <p v-if="!graded" class="scores-note">当前范围暂无完整已阅答卷。</p>
      <section v-if="selected" class="student-losses" data-testid="student-score-losses" aria-label="学生失分重点">
        <div class="scores-heading student-losses-heading">
          <div class="scores-intro">
            <h3>{{ selected.student.name }}</h3>
            <span class="scores-note">{{ selected.student.className }} · {{ selected.student.number }}</span>
          </div>
          <strong class="student-total">{{ selected.totalScore }} / {{ fullScore }} 分</strong>
        </div>
        <h4 v-if="losses.length">失分最多的{{ losses.length === 3 ? '三道题' : losses.length === 2 ? '两道题' : '一道题' }}</h4>
        <ul v-if="losses.length" class="losses-list">
          <li v-for="item in losses" :key="item.question.paperItemId">
            <button class="loss-button" type="button" @click="emit('inspect', selected, item.cell)">
              <strong>第{{ item.question.order }}题</strong>
              <span class="loss-track" aria-hidden="true"><i :style="{ width: `${item.lost / maxQuestionScore * 100}%` }" /></span>
              <span class="loss-score">{{ item.score }} / {{ item.question.fullScore }} 分</span>
              <strong class="loss-total">失 {{ item.lost }} 分</strong>
            </button>
          </li>
        </ul>
        <p v-else class="scores-note">本次各题均未失分。</p>
      </section>
    </template>
  </section>
</template>

<style scoped>
.student-scores { --score-plot-height: clamp(160px, 25vh, 254px); --score-gutter: 26px; min-width: 0; }
.scores-heading, .scores-intro { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px 14px; }
.scores-heading { justify-content: space-between; align-items: center; }
.scores-heading h2, .scores-heading h3 { margin: 0; color: #294b47; }
.scores-heading h2 { font-size: 17px; }
.scores-heading h3 { font-size: 16px; }
.scores-progress, .scores-note { color: #526870; font-size: 12px; }
.scores-progress strong { color: #315c57; font-variant-numeric: tabular-nums; }
.scores-chart-layout { display: grid; grid-template-columns: 57px minmax(0, 1fr); gap: 5px; margin-top: 15px; }
.scores-scale { color: #546c74; font-size: 11px; font-variant-numeric: tabular-nums; text-align: right; }
.axis-unit, .axis-student { display: block; line-height: 18px; }
.axis-unit { height: var(--score-gutter); }
.axis-student { padding-top: 5px; }
.scores-ticks, .score-lane { height: var(--score-plot-height); position: relative; }
.scores-ticks span { position: absolute; right: 0; transform: translateY(50%); }
.scores-scroll { min-width: 0; overflow-x: auto; padding: var(--score-gutter) 1px 9px; }
.scores-plot {
  position: relative;
  display: grid;
  grid-template-columns: repeat(var(--students), minmax(0, 1fr));
  min-width: calc(var(--students) * 48px);
}
.scores-guides { position: absolute; inset: 0 0 auto; height: var(--score-plot-height); pointer-events: none; }
.scores-guides i { position: absolute; inset-inline: 0; border-top: 1px solid #e4ecea; }
.scores-column { min-width: 0; text-align: center; }
.score-point {
  position: absolute;
  bottom: var(--score-position);
  left: 50%;
  transform: translate(-50%, 50%);
  width: min(100%, 50px);
  height: 36px;
  padding: 0;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #315c57;
  font: inherit;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}
.score-point i { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); width: 9px; height: 9px; border-radius: 50%; background: #278379; }
.score-point span { position: absolute; inset: auto 0 calc(50% + 5px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.score-point:hover { background: #edf7f5; }
.score-point[aria-pressed="true"] { color: #07564d; font-weight: 700; }
.score-point[aria-pressed="true"] i { outline: 2px solid #0f766e; outline-offset: 3px; }
.score-point:focus-visible, .loss-button:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.scores-number { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin: 5px 3px 0; color: #546c74; font-size: 11px; }
.scores-status { color: #566b72; font-size: 11px; }
.scores-status.is-pending { color: #855b14; }
.student-losses { margin-top: 12px; border-top: 1px solid #e1e9e7; padding-top: 14px; }
.student-losses h4 { color: #536a72; font-size: 13px; font-weight: 600; margin: 10px 0 6px; }
.student-total, .loss-total { font-variant-numeric: tabular-nums; color: #294b47; }
.losses-list { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
.loss-button {
  display: grid; grid-template-columns: 5em minmax(16px, 1fr) 6.6em 6em;
  align-items: center; gap: 6px 12px; text-align: left; width: 100%;
  border: 1px solid #dce8e4; border-radius: 6px; background: #f8fbfa; color: #315c57;
  padding: 8px 10px; font: inherit; font-size: 13px; cursor: pointer;
}
.loss-button:hover { background: #edf7f5; border-color: #a7ccc3; }
.loss-track { height: 7px; border-radius: 4px; background: #e4eeeb; overflow: hidden; }
.loss-track i { display: block; height: 100%; border-radius: inherit; background: #278379; }
.loss-score { color: #546c74; font-variant-numeric: tabular-nums; }
.loss-score, .loss-total { text-align: right; }
@media (max-width: 640px) {
  .loss-button { grid-template-columns: 4em minmax(0, 1fr) auto; gap: 4px 8px; }
  .loss-track { grid-row: 2; grid-column: 1 / -1; }
}
</style>
