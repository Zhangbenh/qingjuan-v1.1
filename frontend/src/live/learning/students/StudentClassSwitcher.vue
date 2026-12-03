<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { useStudentLearningApi } from "./api";
import { assertStudentClassPage } from "./model";
import { recentScoreLabel, scoreTone } from "./score-bands";
import type { LearningClass, LearningStudentCard, StudentFilters } from "./types";

const props = defineProps<{
  classroom: LearningClass;
  studentId: string;
  subject: string;
}>();
const emit = defineEmits<{ select: [studentId: string] }>();
const session = useLiveSession();
const api = useStudentLearningApi();
const students = shallowRef<LearningStudentCard[]>([]);
const keyword = ref("");
const loading = ref(false);
const error = ref("");
let loadedScope = "";
let controller: AbortController | undefined;

const scope = computed(() => {
  if (!session.principalKey || session.user?.role !== "teacher" ||
      session.checking || session.error) return "";
  return JSON.stringify([
    props.classroom.classId, props.subject, session.principalKey, session.workspaceEpoch, session.scopeEpoch,
  ]);
});
const visibleStudents = computed(() => {
  const term = keyword.value.trim().toLocaleLowerCase();
  return term
    ? students.value.filter(({ student }) =>
      student.name.toLocaleLowerCase().includes(term) || student.number.toLocaleLowerCase().includes(term))
    : students.value;
});

function clear() {
  controller?.abort();
  controller = undefined;
  loadedScope = "";
  students.value = [];
  keyword.value = "";
  loading.value = false;
  error.value = "";
}

async function load() {
  const key = scope.value;
  if (!key || key === loadedScope || controller) return;
  const filters: StudentFilters = {
    keyword: "", classId: props.classroom.classId, subject: props.subject || undefined,
    page: 1, pageSize: 20,
  };
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = "";
  const current = () => controller === request && scope.value === key && !request.signal.aborted;
  try {
    const result = await api.list(filters, request.signal);
    if (!current()) return;
    assertStudentClassPage(result, filters);
    const group = result.groups.find(item => item.class.classId === filters.classId);
    students.value = group?.students ?? [];
    loadedScope = key;
  } catch (failure) {
    if (current() && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
  } finally {
    if (controller === request) {
      controller = undefined;
      loading.value = false;
    }
  }
}

function select(id: string) {
  if (scope.value && scope.value === loadedScope && id !== props.studentId) emit("select", id);
}

watch(scope, clear, { flush: "sync" });
watch(scope, load, { immediate: true });
onScopeDispose(clear);
</script>

<template>
  <aside class="class-switcher" aria-label="同班学生" data-testid="student-class-switcher">
    <div>
      <h2>{{ classroom.name }}</h2>
      <p class="switcher-scope">近 90 天 · 最近 3 份已阅</p>
    </div>
    <el-input
      v-model="keyword"
      size="small"
      clearable
      maxlength="100"
      aria-label="搜索同班学生"
      placeholder="姓名或学号"
    />
    <p v-if="loading" class="switcher-note" role="status">正在读取学生名单…</p>
    <div v-else-if="error" class="switcher-error" role="alert">
      <span>{{ error }}</span>
      <el-button link type="primary" @click="load">重试</el-button>
    </div>
    <div
      v-else
      class="switcher-list"
      role="region"
      aria-label="同班学生名单"
      tabindex="0"
      data-testid="student-switcher-list"
    >
      <ul v-if="visibleStudents.length">
        <li v-for="{ student, recent } in visibleStudents" :key="student.studentId">
          <button
            type="button"
            class="switcher-option"
            :aria-current="student.studentId === studentId ? 'true' : undefined"
            :data-student-id="student.studentId"
            :data-tone="scoreTone(recent.scoreRate)"
            data-testid="student-switcher-option"
            @click="select(student.studentId)"
          >
            <span class="switcher-identity">
              <strong>{{ student.name }}</strong>
              <small :title="student.number">{{ student.number }}</small>
            </span>
            <span class="switcher-score">
              <strong>{{ recentScoreLabel(recent) }}</strong>
              <small v-if="recent.status === 'graded'">{{ recent.gradedCount }} 份已阅</small>
            </span>
          </button>
        </li>
      </ul>
      <p v-else class="switcher-note">{{ keyword.trim() ? "没有匹配的学生" : "暂无可查看的同班学生" }}</p>
    </div>
  </aside>
</template>

<style scoped>
.class-switcher {
  min-width: 0;
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px solid #dce6e6;
  border-radius: 8px;
  background: #fafcfc;
}
.class-switcher h2 {
  margin: 0;
  color: #294b47;
  font-size: 14px;
  overflow-wrap: anywhere;
}
.switcher-scope {
  margin: 3px 0 0;
  color: #526a72;
  font-size: 11px;
}
.switcher-list {
  max-height: min(62vh, 560px);
  overflow: auto;
  overflow-anchor: none;
  scrollbar-width: thin;
  overscroll-behavior: contain;
}
.switcher-list ul { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; }
.switcher-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  padding: 6px 8px;
  border: 1px solid var(--score-border);
  border-radius: 5px;
  background: var(--score-bg);
  color: var(--score-ink);
  text-align: left;
  font: inherit;
  font-size: 13px;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.switcher-option:hover { border-color: var(--score-ink); }
.switcher-option[aria-current="true"] {
  border-color: #0f766e;
  box-shadow: inset 2px 0 #0f766e;
}
.switcher-identity, .switcher-score { display: grid; min-width: 0; gap: 2px; }
.switcher-identity { color: #253e43; }
.switcher-identity small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.switcher-score { flex-shrink: 0; text-align: right; font-size: 12px; }
.switcher-option small { font-size: 11px; font-variant-numeric: tabular-nums; }
.switcher-option:focus-visible, .switcher-list:focus-visible { outline: 2px solid #178071; outline-offset: -2px; }
.switcher-note, .switcher-error { margin: 0; color: #526a72; font-size: 12px; overflow-wrap: anywhere; }
.switcher-error { color: #a63831; }
@media (max-width: 760px) {
  .switcher-list { max-height: min(31vh, 240px); }
}
</style>

<style scoped src="./student-score-bands.css"></style>
