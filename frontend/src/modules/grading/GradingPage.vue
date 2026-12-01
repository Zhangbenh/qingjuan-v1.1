<script setup lang="ts">
import { computed, watch } from "vue";
import {
  useRoute,
  useRouter,
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
} from "vue-router";
import { ElMessage } from "element-plus";
import { ArrowRight, ArrowLeft, Check, EditPen } from "@element-plus/icons-vue";
import { questionLabels, type GradeEntry } from "../../domain/types";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import AnswerView from "../../shared/components/AnswerView.vue";
import { useUnsavedDecision } from "../../shared/composables/useUnsavedDecision";
import { useGrading, entryKey } from "./flows";
let internalNavigation = false;
const route = useRoute(),
  router = useRouter(),
  decision = useUnsavedDecision();
const taskId = computed(() => String(route.params.taskId)),
  classId = computed(() => String(route.query.classId || ""));
const flow = useGrading(taskId, classId, () => ({
  attemptId: String(route.query.attemptId || ""),
  questionId: String(route.query.questionId || ""),
}));
const locked = computed(() => flow.saving.value || flow.switching.value);
const mode = computed(() =>
    route.query.mode === "question" ? "question" : "student",
  ),
  filter = computed(() => (route.query.filter === "all" ? "all" : "pending"));
const questionId = computed(() =>
  String(
    route.query.questionId ||
      flow.current.value?.question.id ||
      flow.task.value?.paper.items.find(
        (q) => q.type === "blank" || q.type === "essay",
      )?.id ||
      "",
  ),
);
const queue = computed(() => {
  const base =
    mode.value === "question"
      ? flow.entries.value.filter((e) => e.question.id === questionId.value)
      : flow.entries.value;
  const seen = new Set<string>();
  return base.filter((e) => {
    if (seen.has(e.attempt.id)) return false;
    seen.add(e.attempt.id);
    if (filter.value === "all") return true;
    return mode.value === "question"
      ? !e.grade
      : flow.entries.value.some(
          (item) => item.attempt.id === e.attempt.id && !item.grade,
        );
  });
});
const ordered = computed(() => {
  const base =
    mode.value === "question"
      ? flow.entries.value.filter((e) => e.question.id === questionId.value)
      : flow.entries.value;
  return filter.value === "pending" ? base.filter((e) => !e.grade) : base;
});
const currentIndex = computed(
  () =>
    flow.task.value?.paper.items.findIndex(
      (q) => q.id === flow.current.value?.question.id,
    ) ?? -1,
);
const currentStudentEntries = computed(() =>
  flow.entries.value.filter(
    (e) => e.attempt.id === flow.current.value?.attempt.id,
  ),
);
const pendingCount = computed(
  () => flow.entries.value.filter((e) => !e.grade).length,
);
function rowEntry(entry: GradeEntry) {
  return mode.value === "question"
    ? entry
    : flow.entries.value.find(
        (e) => e.attempt.id === entry.attempt.id && !e.grade,
      ) || entry;
}
async function choose(entry: GradeEntry) {
  if (await flow.select(entry, decision.request)) {
    internalNavigation = true;
    try {
      await router.replace({
        query: {
          ...route.query,
          attemptId: entry.attempt.id,
          questionId: entry.question.id,
        },
      });
    } finally {
      internalNavigation = false;
    }
  }
}
async function context(query: Record<string, string | undefined>) {
  if (!(await flow.guard(decision.request))) return;
  await router.replace({ query: { ...route.query, ...query } });
  flow.syncSelection();
}
function studentProgress(entry: GradeEntry) {
  const items = flow.entries.value.filter(
    (e) => e.attempt.id === entry.attempt.id,
  );
  return `${items.filter((e) => e.grade).length} / ${items.length} 题已阅`;
}
async function save(next = false) {
  const previous = ordered.value;
  const index = previous.findIndex(
    (e) => entryKey(e) === flow.currentKey.value,
  );
  const candidates = [
    ...previous.slice(index + 1),
    ...previous.slice(0, Math.max(index, 0)),
  ];
  if (!(await flow.save())) return;
  ElMessage.success("评分已保存至本机演示");
  if (next) {
    const target = candidates
      .map((e) => flow.entries.value.find((x) => entryKey(x) === entryKey(e)))
      .find(
        (e): e is GradeEntry => !!e && (filter.value === "all" || !e.grade),
      );
    if (target) await choose(target);
    else ElMessage.success("当前队列已经全部处理完成");
  }
}
async function previous() {
  const list = ordered.value;
  const index = list.findIndex((e) => entryKey(e) === flow.currentKey.value);
  if (index > 0) await choose(list[index - 1]!);
}
watch(
  () => [
    route.query.attemptId,
    route.query.questionId,
    route.query.mode,
    route.query.filter,
  ],
  () => flow.syncSelection(),
);
onBeforeRouteLeave(() => flow.guard(decision.request));
onBeforeRouteUpdate(() => internalNavigation || flow.guard(decision.request));
</script>
<template>
  <div class="grading-page">
    <el-alert
      v-if="flow.error.value"
      type="error"
      :title="flow.error.value"
      show-icon
      :closable="false"
      ><el-button v-if="!flow.current.value" link @click="flow.load"
        >重试</el-button
      ></el-alert
    >
    <div class="grading-toolbar">
      <el-radio-group
        :model-value="mode"
        size="small"
        :disabled="locked"
        @update:model-value="
          (v: string | number | boolean) =>
            context({
              mode: String(v),
              attemptId: undefined,
              questionId: undefined,
            })
        "
        ><el-radio-button value="student">按学生阅卷</el-radio-button
        ><el-radio-button value="question"
          >按题目阅卷</el-radio-button
        ></el-radio-group
      ><el-select
        :model-value="classId"
        placeholder="全部班级"
        clearable
        aria-label="阅卷班级"
        size="small"
        :disabled="locked"
        @update:model-value="
          (v: string) =>
            context({ classId: v || undefined, attemptId: undefined })
        "
        ><el-option
          v-for="c in flow.classes.value.filter((c) =>
            flow.task.value?.classIds.includes(c.id),
          )"
          :key="c.id"
          :value="c.id"
          :label="c.name" /></el-select
      ><el-select
        v-if="mode === 'question'"
        :model-value="questionId"
        aria-label="选择批阅题目"
        size="small"
        @update:model-value="
          (v: string) => context({ questionId: v, attemptId: undefined })
        "
        ><el-option
          v-for="(q, i) in flow.task.value?.paper.items || []"
          :key="q.id"
          :value="q.id"
          :label="`第 ${i + 1} 题 · ${questionLabels[q.type]}`" /></el-select
      ><span class="spacer" /><el-radio-group
        :model-value="filter"
        size="small"
        :disabled="locked"
        @update:model-value="
          (v: string | number | boolean) => context({ filter: String(v) })
        "
        ><el-radio-button value="pending">待阅</el-radio-button
        ><el-radio-button value="all">全部</el-radio-button></el-radio-group
      ><span class="muted">{{ pendingCount }} 道答案待阅</span>
    </div>
    <div v-if="flow.loading.value && !flow.task.value" class="panel">
      <el-skeleton :rows="6" animated />
    </div>
    <div v-else-if="!flow.entries.value.length" class="panel empty-state">
      <h3>还没有可批阅的作答</h3>
      <p>学生提交试卷后，答案会出现在这里。也可以调整班级筛选。</p>
      <router-link :to="`/demo/teacher/tasks/${taskId}/collection`"
        ><el-button>返回收卷列表</el-button></router-link
      >
    </div>
    <template v-else
      ><div class="grading-workspace" v-loading="flow.switching.value">
        <aside class="grading-queue">
          <div class="queue-heading">
            <b>{{ mode === "student" ? "学生队列" : "本题作答队列" }}</b
            ><span>{{ queue.length }} 人</span>
          </div>
          <div class="queue-list">
            <button
              v-for="(entry, index) in queue"
              :key="entry.attempt.id"
              :class="{
                selected: entry.attempt.id === flow.current.value?.attempt.id,
              }"
              @click="choose(rowEntry(entry))"
              :disabled="locked"
            >
              <span class="queue-index">{{
                String(index + 1).padStart(2, "0")
              }}</span
              ><span class="queue-person"
                ><b>{{ entry.student.name }}</b
                ><small>{{
                  mode === "student"
                    ? studentProgress(entry)
                    : entry.grade
                      ? `${entry.grade.score} 分 · 已阅`
                      : "待阅"
                }}</small></span
              ><span
                class="queue-dot"
                :class="{
                  done:
                    mode === 'student'
                      ? !flow.entries.value.some(
                          (e) => e.attempt.id === entry.attempt.id && !e.grade,
                        )
                      : !!entry.grade,
                }"
              />
            </button>
            <div v-if="!queue.length" class="empty-state queue-empty">
              <el-icon :size="26"><Check /></el-icon>
              <p>当前队列已处理完成</p>
              <el-button link type="primary" @click="context({ filter: 'all' })"
                >查看全部作答</el-button
              >
            </div>
          </div>
          <div class="queue-footer">已提交作答 · 本机演示</div>
        </aside>
        <section
          class="grading-answer"
          v-if="flow.current.value"
          data-testid="grading-current"
        >
          <div class="answer-heading">
            <div>
              <span class="eyebrow">STUDENT RESPONSE</span>
              <h2>
                {{ flow.current.value.student.name }}
                <span>{{ flow.current.value.student.number }}</span>
              </h2>
            </div>
            <span
              class="status-tag"
              :class="flow.current.value.grade ? 'open' : 'pending'"
              >{{ flow.current.value.grade ? "已阅" : "待阅" }}</span
            >
          </div>
          <div
            v-if="mode === 'student'"
            class="grading-question-nav"
            aria-label="阅卷题号"
          >
            <button
              v-for="(entry, i) in currentStudentEntries"
              :key="entry.question.id"
              :class="{
                active: entryKey(entry) === flow.currentKey.value,
                graded: !!entry.grade,
              }"
              @click="choose(entry)"
              :disabled="locked"
            >
              {{ i + 1 }}</button
            ><span class="muted">选择题号，查看对应作答</span>
          </div>
          <div class="answer-scroll">
            <QuestionContent
              :question="flow.current.value.question"
              :number="currentIndex + 1"
              show-options
            />
            <div class="student-answer-label"><span /> 学生作答</div>
            <div class="student-answer-box">
              <AnswerView
                :question="flow.current.value.question"
                :answer="
                  flow.current.value.attempt.answers[
                    flow.current.value.question.id
                  ]
                "
              />
            </div>
            <div
              v-if="flow.current.value.grade?.source === 'auto'"
              class="auto-score-note"
            >
              本题已有模拟客观题评分，教师可以复核与调整。
            </div>
          </div>
        </section>
        <aside v-if="flow.current.value" class="grading-score">
          <div class="score-heading">
            <el-icon><EditPen /></el-icon>
            <h3>评分与反馈</h3>
            <span
              >{{ currentIndex + 1 }} /
              {{ flow.task.value?.paper.items.length }}</span
            >
          </div>
          <div class="score-scroll">
            <div class="reference-label">参考答案</div>
            <div class="reference-box">
              <AnswerView
                :question="flow.current.value.question"
                :answer="flow.current.value.question.reference"
              />
            </div>
            <div class="reference-label">评分说明</div>
            <p class="rubric">
              {{
                flow.current.value.question.rubric ||
                "结合参考答案，依据学生的实际作答给分。"
              }}
            </p>
            <div class="score-divider" />
            <label class="score-label" for="grade-score-input"
              >本题得分
              <span
                >满分 {{ flow.current.value.question.score }} 分</span
              ></label
            ><el-input-number
              id="grade-score-input"
              data-testid="grade-score"
              :model-value="flow.score.value ?? undefined"
              :min="0"
              :max="flow.current.value.question.score"
              :precision="2"
              :step="1"
              :disabled="locked"
              controls-position="right"
              aria-label="本题得分"
              @update:model-value="flow.editScore"
            /><label class="score-label comment-label" for="grade-comment-input"
              >给学生的评语 <span>选填</span></label
            ><el-input
              id="grade-comment-input"
              data-testid="grade-comment"
              type="textarea"
              :rows="4"
              :model-value="flow.comment.value"
              :disabled="locked"
              placeholder="记录值得肯定的地方，或下一步的建议……"
              @update:model-value="flow.editComment"
            />
            <p class="draft-note" :class="{ 'is-dirty': flow.dirty.value }">
              {{ flow.draftLabel.value }}
            </p>
          </div>
        </aside>
      </div>
      <div class="grading-actionbar">
        <span class="grading-save-status"
          ><i :class="{ dirty: flow.dirty.value }" />{{
            flow.saving.value ? "正在保存评分…" : flow.draftLabel.value
          }}</span
        ><span class="spacer" /><el-button
          :icon="ArrowLeft"
          :disabled="locked || !flow.current.value"
          @click="previous"
          >上一份</el-button
        ><el-button
          data-testid="grade-save"
          :disabled="locked || !flow.current.value"
          :loading="flow.saving.value"
          @click="save()"
          >保存评分</el-button
        ><el-button
          data-testid="grade-save-next"
          type="primary"
          :disabled="locked || !flow.current.value"
          :loading="flow.saving.value"
          @click="save(true)"
          >保存并继续 <el-icon><ArrowRight /></el-icon
        ></el-button></div></template
    ><el-dialog
      v-model="decision.visible.value"
      title="当前评分尚未确认保存"
      width="470px"
      :close-on-click-modal="false"
      @closed="decision.settle('cancel')"
      ><p class="muted">
        可以保存后继续，或放弃当前评分修改。取消后留在当前答案。
      </p>
      <template #footer
        ><el-button @click="decision.settle('cancel')">取消</el-button
        ><el-button @click="decision.settle('discard')">放弃修改</el-button
        ><el-button type="primary" @click="decision.settle('save')"
          >保存后切换</el-button
        ></template
      ></el-dialog
    >
  </div>
</template>
<style scoped>
.grading-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.grading-toolbar > .el-select {
  width: 135px;
}
.grading-toolbar > .el-select:nth-of-type(2) {
  width: 170px;
}
.grading-toolbar > .muted {
  font-size: 10px;
}
.grading-workspace {
  display: grid;
  grid-template-columns: 202px minmax(300px, 1fr) 300px;
  border: 1px solid #e0e7ea;
  border-radius: 8px;
  overflow: hidden;
  height: max(390px, calc(100vh - 343px));
  background: #fff;
}
.grading-queue {
  background: #f9fbfb;
  border-right: 1px solid #e5ecee;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.queue-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 16px;
  border-bottom: 1px solid #e6edef;
  height: 53px;
}
.queue-heading b {
  font-size: 12px;
  font-weight: 550;
}
.queue-heading > span {
  font-size: 10px;
  color: #9eacb0;
}
.queue-list {
  overflow: auto;
  flex: 1;
}
.queue-list > button {
  width: 100%;
  display: flex;
  align-items: center;
  text-align: left;
  padding: 16px 12px;
  border: 0;
  background: transparent;
  border-bottom: 1px solid #edf2f3;
  gap: 10px;
  color: #6f858d;
}
.queue-list > button.selected {
  background: #eaf4ef;
  box-shadow: inset 3px 0 #0f766e;
}
.queue-index {
  font-family: monospace;
  font-size: 10px;
  color: #a3b2b8;
}
.queue-person {
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1;
}
.queue-person b {
  font-size: 12px;
  font-weight: 500;
}
.queue-person small {
  font-size: 9px;
  color: #9aa8af;
}
.queue-dot {
  height: 5px;
  width: 5px;
  border-radius: 50%;
  background: #d7b170;
}
.queue-dot.done {
  background: #79ab91;
}
.queue-footer {
  font-size: 9px;
  color: #a6b1b5;
  padding: 14px;
  border-top: 1px solid #e8eef0;
}
.queue-empty {
  padding: 35px 12px;
  font-size: 11px;
}
.queue-empty > .el-icon {
  color: #92b6a3;
}
.grading-answer {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.answer-heading {
  padding: 20px 24px 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.answer-heading .eyebrow {
  font-size: 8px;
  color: #a1b2b4;
  display: block;
  margin-bottom: 7px;
}
.answer-heading h2 {
  font-size: 18px;
  margin: 0;
}
.answer-heading h2 > span {
  font-size: 10px;
  font-weight: 400;
  color: #9babb0;
  margin-left: 10px;
}
.grading-question-nav {
  padding: 4px 24px 17px;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  border-bottom: 1px solid #eef2f3;
  align-items: center;
}
.grading-question-nav button {
  height: 27px;
  width: 27px;
  background: #fff;
  border: 1px solid #dfe7e9;
  border-radius: 4px;
  font-size: 11px;
  color: #8ea1a6;
}
.grading-question-nav button.graded {
  background: #eef6f1;
  border-color: #d2e6db;
  color: #699c84;
}
.grading-question-nav button.active {
  color: #fff;
  background: #0f766e;
  border-color: #0f766e;
}
.grading-question-nav .muted {
  font-size: 9px;
  margin-left: 5px;
}
.answer-scroll {
  padding: 24px;
  overflow: auto;
  flex: 1;
}
.student-answer-label {
  font-size: 11px;
  color: #7e939b;
  display: flex;
  gap: 7px;
  align-items: center;
  margin: 30px 0 12px;
}
.student-answer-label > span {
  width: 3px;
  height: 11px;
  background: #88b6a3;
}
.student-answer-box {
  background: #f7faf9;
  border: 1px solid #e8efec;
  border-radius: 6px;
  padding: 18px;
  min-height: 112px;
}
.auto-score-note {
  font-size: 10px;
  color: #9aabae;
  margin-top: 16px;
}
.grading-score {
  border-left: 1px solid #e5ecee;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: #fdfefe;
}
.score-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 18px 20px;
  border-bottom: 1px solid #e8eef0;
  height: 53px;
  color: #62847d;
}
.score-heading h3 {
  font-size: 12px;
  margin: 0;
}
.score-heading > span {
  margin-left: auto;
  font-size: 10px;
  color: #a4b1b5;
}
.score-scroll {
  overflow: auto;
  padding: 22px 20px;
}
.reference-label {
  font-size: 10px;
  color: #95a8ad;
  margin-bottom: 10px;
}
.reference-box {
  font-size: 12px;
  margin-bottom: 20px;
  padding: 0 0 0 10px;
  border-left: 2px solid #b8d6c6;
}
.reference-box :deep(.answer-view) {
  font-size: 12px;
  line-height: 1.8;
}
.rubric {
  font-size: 11px;
  line-height: 1.9;
  white-space: pre-wrap;
  color: #7b929b;
  margin: 0 0 18px;
}
.score-divider {
  border-top: 1px solid #e9eef0;
  margin: 20px 0;
}
.score-label {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: #536e77;
  margin-bottom: 12px;
}
.score-label > span {
  font-size: 10px;
  color: #a2afb4;
}
.score-scroll > .el-input-number {
  width: 100%;
}
.score-scroll :deep(.el-input__inner) {
  font-size: 22px;
  height: 42px;
  font-weight: 600;
  color: #345c54;
}
.comment-label {
  margin-top: 24px;
}
.score-scroll :deep(.el-textarea__inner) {
  font-size: 11px;
}
.draft-note {
  font-size: 9px;
  color: #99afa5;
  line-height: 1.7;
  margin: 12px 0 0;
}
.draft-note.is-dirty {
  color: #b89a61;
}
.grading-actionbar {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #fff;
  border: 1px solid #e0e7ea;
  padding: 14px 20px;
  border-radius: 8px;
  margin-top: 12px;
  position: sticky;
  bottom: 12px;
  z-index: 10;
  box-shadow: 0 4px 16px #233d4710;
}
.grading-save-status {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 10px;
  color: #819890;
}
.grading-save-status i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #81ad95;
}
.grading-save-status i.dirty {
  background: #c4a267;
}
@media (max-width: 1280px) {
  .grading-workspace {
    grid-template-columns: 178px minmax(280px, 1fr) 270px;
  }
  .answer-scroll {
    padding: 20px;
  }
  .score-scroll {
    padding: 20px 16px;
  }
  .grading-toolbar {
    gap: 8px;
  }
}
</style>
