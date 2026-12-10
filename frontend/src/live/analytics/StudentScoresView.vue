<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useDragScroll } from "./drag-scroll";
import { formatHundredScore } from "./model";
import StudentNameLink from "./StudentNameLink.vue";
import type { AnalysisStats, DistributionBand, ResultCell, ResultRow, StudentResultSort, TaskResultsPage } from "./types";

const props = defineProps<{
  results?: Pick<TaskResultsPage, "items" | "questions" | "total">;
  distribution?: DistributionBand[];
  summary?: Pick<AnalysisStats, "average" | "max" | "min">;
  fullScore: number;
  selectedId?: string;
  sort?: StudentResultSort;
  highlightId?: string;
  hasMore?: boolean;
  loadingMore?: boolean;
  loadError?: string;
  inspectDisabled?: boolean;
}>();
const emit = defineEmits<{
  select: [id: string];
  inspect: [row: ResultRow, cell: ResultCell];
  "sort-change": [sort: StudentResultSort];
  "load-more": [];
}>();
const scroller = ref<HTMLElement>();
const sentinel = ref<HTMLElement>();
const { dragging, dragEvents, stopDragClick } = useDragScroll(scroller, "y");

const rows = computed(() => props.results?.items ?? []);
const graded = computed(() => rows.value.filter(row => row.totalScore !== null).length);
const selected = computed(() => rows.value.find(row => row.taskStudentId === props.selectedId && row.totalScore !== null));
const distributionCount = computed(() => props.distribution?.reduce((total, band) => total + band.count, 0) ?? 0);
const summaryMetrics = [
  { key: "average", label: "平均分" },
  { key: "max", label: "最高分" },
  { key: "min", label: "最低分" },
] as const;
const nameCounts = computed(() => {
  const counts = new Map<string, number>();
  for (const { student } of rows.value) {
    counts.set(student.name, (counts.get(student.name) ?? 0) + 1);
  }
  return counts;
});
const ticks = [0, 25, 50, 75, 100];
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 1 });
const maxQuestionScore = computed(() => props.results?.questions.reduce((max, question) => Math.max(max, question.fullScore), 0) ?? 0);
const losses = computed(() => {
  const row = selected.value;
  if (!row || !props.results) return [];
  return props.results.questions.flatMap((question, index) => {
    const cell = row.cells[index];
    if (!cell || cell.score === null || cell.gradingState !== "graded" || !cell.answerId) return [];
    const lostCents = Math.round(question.fullScore * 100) - Math.round(cell.score * 100);
    return lostCents > 0 ? [{ question, cell, score: cell.score, lost: lostCents / 100 }] : [];
  }).sort((a, b) => b.lost - a.lost || a.question.order - b.question.order).slice(0, 3);
});

function scoreRate(score: number) {
  return props.fullScore > 0 ? score / props.fullScore : 0;
}

function scoreLabel(score: number) {
  return props.fullScore > 0 ? percent.format(scoreRate(score)) : "—";
}

const shouldLoad = computed(() => props.hasMore && !props.loadingMore && !props.loadError);
watch([scroller, sentinel, shouldLoad], ([root, target, active], _, onCleanup) => {
  if (!root || !target || !active) return;
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) emit("load-more");
  }, { root, rootMargin: "0px 0px 60px" });
  observer.observe(target);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });
</script>

<template>
  <section class="student-scores" :aria-label="`学生得分率，满分 ${fullScore} 分`" data-testid="student-score-chart">
    <header class="scores-heading">
      <div class="scores-intro">
        <h2>学生得分率</h2>
        <span v-if="results && results.total > 20" class="scores-note">上下拖动查看更多学生</span>
      </div>
      <select class="scores-sort" aria-label="学生得分排序" :value="sort ?? 'number'"
        @change="emit('sort-change', ($event.target as HTMLSelectElement).value as StudentResultSort)">
        <option value="number">按学号</option>
        <option value="score_asc">总分从低到高</option>
        <option value="score_desc">总分从高到低</option>
      </select>
    </header>
    <div class="scores-comparison" :class="{ 'has-distribution': results && distribution }">
      <div v-if="results" class="scores-roster">
        <el-empty v-if="!rows.length" description="该范围暂无固定接收学生" :image-size="52" />
        <div v-else ref="scroller" class="scores-scroll" role="region" data-testid="student-scores-scroll"
          aria-label="学生得分率列表" tabindex="0" :class="{ 'is-dragging': dragging, 'is-scrollable': results.total > 20 }"
          v-on="dragEvents" @click.capture="stopDragClick">
          <div class="scores-axis-row" aria-hidden="true">
            <span>学生姓名</span>
            <div class="scores-track">
              <span v-for="tick in ticks" :key="tick" class="score-tick" :style="{ left: `${tick}%` }">
                {{ tick }}%
              </span>
            </div>
          </div>
          <div v-for="row in rows" :key="row.taskStudentId" class="scores-row" :class="{ 'is-return-focus': highlightId === row.taskStudentId }" :data-return-student="row.taskStudentId">
            <div class="scores-student" :title="`${row.student.name} · ${row.student.className} · 学号 ${row.student.number}`">
              <StudentNameLink class="scores-name" data-testid="student-score-name" :student-id="row.student.studentId" :task-student-id="row.taskStudentId" origin="scores">{{ row.student.name }}</StudentNameLink>
              <small v-if="(nameCounts.get(row.student.name) ?? 0) > 1" class="scores-student-number">{{ row.student.number }}</small>
            </div>
            <div class="scores-track">
              <i v-for="tick in ticks" :key="tick" class="score-guide" :style="{ left: `${tick}%` }" aria-hidden="true" />
              <button v-if="row.totalScore !== null" type="button" class="score-bar-button" data-testid="student-score-bar"
                :style="{ '--score-width': `${scoreRate(row.totalScore) * 100}%` }"
                :aria-label="`${row.student.name} · 学号 ${row.student.number} · 得分率 ${scoreLabel(row.totalScore)} · 总分 ${row.totalScore} 分`"
                :title="`${row.student.name} · ${row.totalScore} / ${fullScore} 分`"
                :aria-pressed="selected?.taskStudentId === row.taskStudentId"
                @click="emit('select', row.taskStudentId)">
                <i class="score-bar" aria-hidden="true" />
                <span>{{ scoreLabel(row.totalScore) }}</span>
              </button>
              <span v-else class="scores-status" :class="{ 'is-pending': row.answerStatus === 'submitted' }"
                data-testid="student-score-not-graded" :title="`${row.student.name} · ${row.student.className}`">
                {{ row.answerStatus === 'submitted' ? '待阅' : '未交' }}
              </span>
            </div>
          </div>
          <div v-if="hasMore || loadingMore || loadError" ref="sentinel" class="scores-load">
            <template v-if="loadError">
              <span>{{ loadError }}</span>
              <el-button link type="primary" @click="emit('load-more')">重试</el-button>
            </template>
            <span v-else-if="loadingMore" role="status">正在加载更多学生</span>
          </div>
        </div>
        <p v-if="rows.length && !graded && !distribution" class="scores-note">暂无完整已阅答卷。</p>
      </div>
      <section v-if="distribution" class="scores-distribution" aria-label="得分区间分布" data-testid="student-score-distribution">
        <h3>得分区间分布</h3>
        <p class="scores-note">{{ distributionCount ? `完整已阅 ${distributionCount} 人` : '暂无完整已阅答卷' }}</p>
        <ul class="distribution-bands" role="list">
          <li v-for="band in distribution" :key="band.lowerRate" class="distribution-band" data-testid="student-score-distribution-band"
            :data-lower-rate="band.lowerRate" :data-count="band.count">
            <span>{{ band.lowerRate }}%–{{ band.upperInclusive ? '' : '<' }}{{ band.upperRate }}%</span>
            <span class="distribution-track" aria-hidden="true"><i :style="{ width: `${band.count / Math.max(1, distributionCount) * 100}%` }" /></span>
            <strong>{{ band.count }} 人</strong>
          </li>
        </ul>
        <section v-if="summary" class="scores-summary" aria-label="整体统计" data-testid="student-score-summary">
          <h4>整体统计 <small>百分制</small></h4>
          <dl>
            <div v-for="{ key, label } in summaryMetrics" :key="key">
              <dt>{{ label }}</dt>
              <dd>{{ formatHundredScore(summary[key], fullScore) ?? '—' }}</dd>
            </div>
          </dl>
        </section>
      </section>
    </div>
    <section v-if="selected" class="student-losses" data-testid="student-score-losses" aria-label="学生失分重点">
      <div class="scores-heading student-losses-heading">
        <div class="scores-intro">
          <h3><StudentNameLink :student-id="selected.student.studentId" :task-student-id="selected.taskStudentId" origin="losses">{{ selected.student.name }}</StudentNameLink></h3>
          <span class="scores-note">{{ selected.student.className }} · {{ selected.student.number }}</span>
        </div>
        <strong class="student-total">{{ selected.totalScore }} / {{ fullScore }} 分</strong>
      </div>
      <h4 v-if="losses.length">失分最多的{{ losses.length === 3 ? '三道题' : losses.length === 2 ? '两道题' : '一道题' }}</h4>
      <ul v-if="losses.length" class="losses-list">
        <li v-for="item in losses" :key="item.question.paperItemId">
          <button class="loss-button" type="button" :disabled="inspectDisabled" @click="emit('inspect', selected, item.cell)">
            <strong>第{{ item.question.order }}题</strong>
            <span class="loss-track" aria-hidden="true"><i :style="{ width: `${item.lost / maxQuestionScore * 100}%` }" /></span>
            <span class="loss-score">{{ item.score }} / {{ item.question.fullScore }} 分</span>
            <strong class="loss-total">失 {{ item.lost }} 分</strong>
          </button>
        </li>
      </ul>
      <p v-else class="scores-note">本次各题均未失分。</p>
    </section>
  </section>
</template>

<style scoped>
.student-scores { --score-label-width: 56px; --score-row-height: 30px; --score-axis-height: 28px; min-width: 0; }
.scores-heading, .scores-intro { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px 14px; }
.scores-heading { justify-content: space-between; align-items: center; }
.scores-heading h2, .scores-heading h3 { margin: 0; color: #294b47; }
.scores-heading h2 { font-size: 17px; }
.scores-heading h3 { font-size: 16px; }
.scores-note { color: #526870; font-size: 12px; }
.scores-sort { min-height: 28px; padding-inline: 8px; border: 1px solid #dce8e4; border-radius: 5px; color: #315c57; background: #fff; font: inherit; font-size: 12px; }
.scores-comparison { display: grid; margin-top: 12px; gap: 16px; }
.scores-comparison.has-distribution { grid-template-columns: minmax(0, 1fr) clamp(228px, 25%, 282px); align-items: start; }
.scores-roster { min-width: 0; }
.scores-scroll { max-block-size: calc(var(--score-axis-height) + 20 * var(--score-row-height)); overflow: hidden auto; overflow-anchor: none; user-select: none; }
.scores-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.scores-scroll.is-scrollable { cursor: grab; }
.scores-scroll.is-dragging, .scores-scroll.is-dragging button { cursor: grabbing; }
.scores-load { min-height: 1px; color: #526870; font-size: 12px; text-align: center; }
.scores-load:has(span) { padding: 6px 0; }
.scores-load .el-button { margin-left: 8px; }
.scores-distribution { box-sizing: border-box; min-width: 0; width: 100%; max-width: 360px; padding: 13px 14px 14px; background: #f3f7f6; border-radius: 6px; }
.scores-distribution h3 { margin: 0; color: #294b47; font-size: 13px; }
.scores-distribution p { margin: 4px 0 10px; }
.distribution-bands { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.distribution-band { display: grid; grid-template-columns: 6.4em minmax(18px, 1fr) auto; align-items: center; gap: 8px; color: #526870; font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.distribution-band strong { min-width: 3em; color: #315c57; text-align: right; }
.distribution-track { height: 8px; overflow: hidden; background: #e0ebe8; border-radius: 4px; }
.distribution-track i { display: block; height: 100%; background: #278379; border-radius: inherit; }
.scores-summary { margin-top: 14px; padding-top: 10px; border-top: 1px solid #dce8e4; }
.scores-summary h4 { display: flex; justify-content: space-between; align-items: baseline; gap: 6px; margin: 0; color: #294b47; font-size: 13px; }
.scores-summary h4 small { color: #526870; font-size: 11px; font-weight: 400; }
.scores-summary dl { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin: 8px 0 0; }
.scores-summary dt { color: #526870; font-size: 11px; }
.scores-summary dd { margin: 2px 0 0; color: #315c57; font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.scores-axis-row, .scores-row {
  display: grid;
  grid-template-columns: clamp(72px, 19%, 168px) minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  box-sizing: border-box;
  padding-inline: 8px;
  border-bottom: 1px solid #e4ecea;
}
.scores-axis-row {
  position: sticky;
  top: 0;
  z-index: 1;
  block-size: var(--score-axis-height);
  background: #f3f7f6;
  color: #546c74;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.scores-row { block-size: var(--score-row-height); }
.scores-row.is-return-focus { animation: analysis-return-flash 3.2s ease; }
@keyframes analysis-return-flash {
  0%, 72% { background: #ffe08a; }
  100% { background: transparent; }
}
.scores-student { min-width: 0; color: #294b47; font-size: 13px; line-height: 15px; }
.scores-name, .scores-student-number { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.scores-student-number { color: #526870; font-size: 11px; line-height: 12px; }
.scores-track { position: relative; align-self: stretch; min-width: 0; margin-inline: 13px var(--score-label-width); }
.score-tick { position: absolute; top: 50%; transform: translate(-50%, -50%); white-space: nowrap; }
.score-guide { position: absolute; inset-block: 0; border-left: 1px solid #e4ecea; pointer-events: none; }
.score-bar-button {
  position: absolute;
  inset: 2px auto 2px 0;
  width: calc(var(--score-width) + var(--score-label-width));
  display: flex;
  align-items: center;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #315c57;
  font: inherit;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
}
.score-bar { flex: 1; height: 14px; border-radius: 0 3px 3px 0; background: #278379; }
.score-bar-button span { box-sizing: border-box; flex: 0 0 var(--score-label-width); padding-left: 8px; }
.score-bar-button:hover, .score-bar-button[aria-pressed="true"] { background: #edf7f5; }
.score-bar-button[aria-pressed="true"] { color: #07564d; font-weight: 700; }
.score-bar-button[aria-pressed="true"] .score-bar { background: #07564d; }
.score-bar-button:focus-visible, .loss-button:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.scores-status {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  padding-inline: 5px;
  background: white;
  color: #566b72;
  font-size: 12px;
  white-space: nowrap;
}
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
@media (max-width: 1060px) {
  .scores-comparison.has-distribution { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 640px) {
  .loss-button { grid-template-columns: 4em minmax(0, 1fr) auto; gap: 4px 8px; }
  .loss-track { grid-row: 2; grid-column: 1 / -1; }
}
</style>
