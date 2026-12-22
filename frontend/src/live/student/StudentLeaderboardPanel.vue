<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useLiveSession } from "../session";
import { useStudentLeaderboardApi } from "../learning/leaderboards/api";
import { assertStudentLeaderboards } from "../learning/leaderboards/model";
import type { StudentLeaderboardItem, StudentLeaderboards } from "../learning/leaderboards/types";

const props = withDefaults(defineProps<{ compact?: boolean }>(), { compact: false });
const session = useLiveSession();
const api = useStudentLeaderboardApi();
const data = shallowRef<StudentLeaderboards | null>(null);
const loading = ref(false);
const error = ref("");
const board = ref<"excellence" | "progress">("excellence");
const expanded = ref(false);
let sequence = 0;
let controller: AbortController | undefined;

const percent = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${value}%`);
const signed = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : `${value > 0 ? "+" : ""}${value}%`;
const rows = computed(() => (board.value === "excellence" ? data.value?.excellence ?? [] : data.value?.progress ?? []));
const visibleRows = computed(() => (props.compact && !expanded.value ? rows.value.slice(0, 3) : rows.value));
const metric = (row: StudentLeaderboardItem) =>
  board.value === "excellence" ? percent(row.avgScoreRate) : signed(row.delta);

async function load() {
  if (session.checking || session.error || session.user?.role !== "student") return;
  controller?.abort();
  const abort = new AbortController();
  controller = abort;
  const ticket = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const result = await api.read({ days: "90" }, abort.signal);
    assertStudentLeaderboards(result);
    if (ticket === sequence) data.value = result;
  } catch (failure) {
    if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) {
      error.value = liveErrorMessage(failure);
    }
  } finally {
    if (ticket === sequence) loading.value = false;
  }
}

watch(() => [session.user?.id, session.scopeEpoch] as const, load, { immediate: true });
onScopeDispose(() => {
  sequence++;
  controller?.abort();
});
</script>
<template>
  <aside class="student-leaderboard" data-testid="student-leaderboard-panel">
    <header>
      <h2>班级榜单</h2>
      <p>{{ data?.className || "当前班级" }} · 近90天</p>
    </header>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-skeleton v-if="loading && !data" :rows="4" animated />
    <template v-if="data">
      <section class="my-summary" data-testid="student-my-summary">
        <h3>我的表现</h3>
        <dl>
          <div><dt>近期均分</dt><dd>{{ percent(data.mySummary.avgScoreRate) }}</dd></div>
          <div><dt>进退步</dt><dd>{{ signed(data.mySummary.delta) }}</dd></div>
          <div><dt>优秀榜</dt><dd>{{ data.mySummary.excellenceRank ? `第 ${data.mySummary.excellenceRank} 名` : "暂未上榜" }}</dd></div>
          <div><dt>进步榜</dt><dd>{{ data.mySummary.progressRank ? `第 ${data.mySummary.progressRank} 名` : "暂未上榜" }}</dd></div>
        </dl>
      </section>
      <section v-if="data.mySummary.gentleReminder" class="gentle-reminder" data-testid="student-gentle-reminder">
        <strong>{{ data.mySummary.gentleReminder.title }}</strong>
        <p>{{ data.mySummary.gentleReminder.message }}</p>
      </section>
      <div class="board-tabs" role="tablist" aria-label="班级榜单分类">
        <button type="button" role="tab" :aria-selected="board === 'excellence'" :class="{ selected: board === 'excellence' }" @click="board = 'excellence'">优秀榜</button>
        <button type="button" role="tab" :aria-selected="board === 'progress'" :class="{ selected: board === 'progress' }" @click="board = 'progress'">进步榜</button>
      </div>
      <ol v-if="visibleRows.length" class="board-list">
        <li v-for="row in visibleRows" :key="row.studentId" :class="{ self: row.isSelf }">
          <span class="rank-badge">{{ row.rank }}</span>
          <span class="board-name">{{ row.studentName }}<small v-if="row.isSelf">我</small></span>
          <b>{{ metric(row) }}</b>
        </li>
      </ol>
      <p v-else class="board-empty">当前还没有可上榜的已阅成绩。</p>
      <button v-if="compact && rows.length > 3" type="button" class="expand-toggle" @click="expanded = !expanded">
        {{ expanded ? "收起榜单" : "展开全部前 10 名" }}
      </button>
    </template>
  </aside>
</template>
<style scoped>
.student-leaderboard { min-width: 0; padding: 14px; border: 1px solid #e1ebe8; border-radius: 12px; background: #f8fbfa; }
.student-leaderboard header h2 { margin: 0; font-size: 18px; color: #134e4a; }
.student-leaderboard header p, .board-empty { margin: 4px 0 10px; color: #5d7478; font-size: 12px; }
.my-summary h3 { margin: 0 0 8px; font-size: 14px; color: #365955; }
.my-summary dl { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 0 0 10px; }
.my-summary dt { color: #6b8286; font-size: 12px; }
.my-summary dd { margin: 2px 0 0; font-weight: 700; color: #134e4a; }
.gentle-reminder { margin-bottom: 10px; padding: 10px; border-radius: 10px; background: #fff7ed; color: #9a3412; }
.gentle-reminder p { margin: 4px 0 0; font-size: 12px; line-height: 1.6; }
.board-tabs { display: flex; gap: 6px; margin-bottom: 8px; }
.board-tabs button { flex: 1; min-height: 36px; border: 1px solid #d5e3e0; background: #fff; border-radius: 999px; }
.board-tabs button.selected { background: #0f766e; color: #fff; border-color: #0f766e; }
.board-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
.board-list li { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; gap: 8px; align-items: center; padding: 6px 4px; border-radius: 8px; }
.board-list li.self { background: #e7f4f1; }
.rank-badge { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 50%; background: #e7f4f1; color: #0f766e; font-size: 12px; font-weight: 700; }
.board-name { min-width: 0; overflow-wrap: anywhere; }
.board-name small { margin-left: 4px; color: #0f766e; }
.expand-toggle { width: 100%; min-height: 44px; margin-top: 8px; border: 1px solid #d5e3e0; border-radius: 8px; background: #fff; color: #0f766e; }
@media (max-width: 1023px) {
  .board-tabs button, .expand-toggle { min-height: 44px; }
}
</style>
