<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import AnswerInput from "../../shared/components/AnswerInput.vue";
import {
  blankAnswer,
  fullScore,
  questionLabels,
  type Paper,
  type QuestionType,
} from "../../domain/types";
import { newPaper, usePapers } from "./flows";

const flow = usePapers(),
  route = useRoute(),
  router = useRouter();
const paper = reactive<Paper>(newPaper());
const search = ref(typeof route.query.q === "string" ? route.query.q : ""),
  bankSearch = ref(""),
  bankType = ref<QuestionType | "">(""),
  preview = ref(false),
  baseline = ref(""),
  ready = ref(false),
  loadError = ref("");
const editing = computed(() => !!route.params.paperId);
watch(search, (value) => {
  if (!editing.value)
    router.replace({ query: { ...route.query, q: value || undefined } });
});
watch(
  () => route.query.q,
  (value) => {
    search.value = typeof value === "string" ? value : "";
  },
);
const filtered = computed(() =>
  flow.items.filter((p) => p.title.includes(search.value)),
);
const bank = computed(() =>
  flow.questions.filter(
    (q) =>
      (!bankType.value || q.type === bankType.value) &&
      `${q.stem} ${q.tags.join(" ")}`.includes(bankSearch.value),
  ),
);
const changed = computed(
  () =>
    editing.value && ready.value && JSON.stringify(paper) !== baseline.value,
);
const total = computed(() => fullScore(paper));
let ticket = 0;
watch(
  () => route.params.paperId,
  async () => {
    const current = ++ticket;
    ready.value = false;
    loadError.value = "";
    await flow.load();
    if (current !== ticket) return;
    if (editing.value) {
      const id = String(route.params.paperId);
      const record =
        id === "new" ? newPaper() : flow.items.find((p) => p.id === id);
      if (record) {
        Object.assign(paper, JSON.parse(JSON.stringify(record)));
        baseline.value = JSON.stringify(paper);
        ready.value = true;
      } else loadError.value = "未找到这份试卷，请返回试卷列表。";
    }
  },
  { immediate: true },
);
onUnmounted(() => {
  ticket++;
});
async function confirmLeave() {
  if (flow.saving) return false;
  if (!changed.value) return true;
  try {
    await ElMessageBox.confirm(
      "试卷有未保存的修改，离开会放弃本次修改。",
      "离开试卷编辑",
      {
        confirmButtonText: "放弃并离开",
        cancelButtonText: "继续编辑",
        type: "warning",
      },
    );
    return true;
  } catch {
    return false;
  }
}
onBeforeRouteLeave(confirmLeave);
onBeforeRouteUpdate(async (to, from) =>
  to.params.paperId === from.params.paperId ? true : confirmLeave(),
);
async function save() {
  if (await flow.save(paper)) {
    baseline.value = JSON.stringify(paper);
    ElMessage.success("已保存至本机演示");
    if (route.params.paperId === "new")
      await router.replace(`/demo/teacher/papers/${paper.id}/edit`);
    return true;
  }
  return false;
}
async function publish() {
  if (changed.value || route.params.paperId === "new") {
    if (!(await save())) return;
  }
  await router.push({ path: "/demo/teacher/publish", query: { paperId: paper.id } });
}
function move(index: number, direction: number) {
  const to = index + direction;
  if (to < 0 || to >= paper.items.length) return;
  const item = paper.items.splice(index, 1)[0]!;
  paper.items.splice(to, 0, item);
}
async function remove(record: Paper) {
  try {
    await ElMessageBox.confirm(
      "删除这份试卷模板？已经发布的任务与学生作答不受影响。",
      "删除试卷",
      { confirmButtonText: "删除", cancelButtonText: "取消", type: "warning" },
    );
    if (await flow.remove(record.id)) ElMessage.success("已删除试卷模板");
  } catch {
    /* User cancelled. */
  }
}
</script>

<template>
  <div class="app-page">
    <template v-if="!editing">
      <PageHeading
        eyebrow="PAPER STUDIO"
        title="试卷"
        description="从题库选题、编排分值，再发布为一次独立任务。"
        ><template #actions
          ><el-button
            type="primary"
            @click="router.push('/demo/teacher/papers/new/edit')"
            >＋ 新建试卷</el-button
          ></template
        ></PageHeading
      >
      <el-alert
        v-if="flow.error"
        :title="flow.error"
        type="error"
        :closable="false"
        show-icon
        class="catalog-alert"
      />
      <section class="panel">
        <div class="toolbar paper-toolbar">
          <el-input
            v-model="search"
            placeholder="搜索试卷名称"
            clearable
            style="width: 300px"
            aria-label="搜索试卷"
          /><span class="muted">共 {{ filtered.length }} 份试卷</span
          ><el-button v-if="flow.error" @click="flow.load">重新加载</el-button>
        </div>
        <el-table
          v-loading="flow.loading"
          :data="filtered"
          empty-text="还没有试卷，点击「新建试卷」开始组卷"
          row-key="id"
          ><el-table-column label="试卷名称" min-width="270"
            ><template #default="{ row }"
              ><div class="paper-title">{{ row.title }}</div>
              <div class="muted paper-description">
                {{ row.description || "暂无试卷说明" }}
              </div></template
            ></el-table-column
          ><el-table-column label="题量" width="90"
            ><template #default="{ row }"
              >{{ row.items.length }} 题</template
            ></el-table-column
          ><el-table-column label="满分" width="100"
            ><template #default="{ row }"
              >{{ fullScore(row) }} 分</template
            ></el-table-column
          ><el-table-column label="最近修改" width="180"
            ><template #default="{ row }">{{
              new Date(row.updatedAt).toLocaleString("zh-CN", {
                month: "2-digit",
                day: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
              })
            }}</template></el-table-column
          ><el-table-column label="操作" width="205" fixed="right"
            ><template #default="{ row }"
              ><el-button
                link
                type="primary"
                @click="router.push(`/demo/teacher/papers/${row.id}/edit`)"
                >编排</el-button
              ><el-button
                link
                type="primary"
                @click="
                  router.push({
                    path: '/demo/teacher/publish',
                    query: { paperId: row.id },
                  })
                "
                >发布</el-button
              ><el-button
                link
                type="danger"
                :disabled="flow.saving"
                @click="remove(row)"
                >删除</el-button
              ></template
            ></el-table-column
          ></el-table
        >
      </section>
      <p class="muted context-note">
        试卷是可重复使用的模板；每次发布都会保留当时的试卷副本。
      </p>
    </template>
    <template v-else>
      <PageHeading
        eyebrow="PAPER STUDIO"
        :title="route.params.paperId === 'new' ? '新建试卷' : '编排试卷'"
        description="题库选题会生成独立副本，修改这里不会影响题库和已发布任务。"
        ><template #actions
          ><el-button
            :disabled="flow.saving"
            @click="router.push('/demo/teacher/papers')"
            >返回列表</el-button
          ><el-button
            :disabled="!ready || !paper.items.length"
            @click="preview = true"
            >预览</el-button
          ><el-button :loading="flow.saving" :disabled="!ready" @click="save"
            >保存试卷</el-button
          ><el-button
            type="primary"
            :disabled="!ready || flow.saving || !paper.items.length"
            @click="publish"
            >发布试卷</el-button
          ></template
        ></PageHeading
      >
      <el-alert
        v-if="flow.error || loadError"
        :title="flow.error || loadError"
        type="error"
        :closable="false"
        show-icon
        class="catalog-alert"
      />
      <section
        v-if="!ready && !loadError"
        class="panel editor-loading"
        aria-busy="true"
        aria-label="正在加载试卷编辑器"
      >
        <el-skeleton :rows="8" animated />
      </section>
      <div
        v-if="ready && !loadError"
        v-loading="flow.loading"
        class="paper-editor"
        data-testid="paper-editor-ready"
      >
        <div class="paper-main">
          <section class="panel paper-settings">
            <div class="panel-header">
              <h3>基本信息</h3>
              <el-tag v-if="changed" type="warning" size="small"
                >有未保存修改</el-tag
              >
            </div>
            <el-form label-position="top"
              ><el-form-item label="试卷名称" required
                ><el-input
                  v-model="paper.title"
                  placeholder="例如：五年级科学 · 实验探究单元练习"
                  :disabled="flow.saving" /></el-form-item
              ><el-form-item label="试卷说明"
                ><el-input
                  v-model="paper.description"
                  type="textarea"
                  :rows="2"
                  placeholder="填写本次练习的学习目标或作答要求"
                  :disabled="flow.saving" /></el-form-item
            ></el-form>
          </section>
          <section class="panel paper-items">
            <div class="panel-header">
              <h3>
                试卷内容 <span class="muted">{{ paper.items.length }} 题</span>
              </h3>
              <strong class="score-total">满分 {{ total }} 分</strong>
            </div>
            <div v-if="!paper.items.length" class="empty-state">
              <h3>从右侧题库选几道题吧</h3>
              <p class="muted">加入后可以调整顺序、题目内容和分值。</p>
            </div>
            <div
              v-for="(item, index) in paper.items"
              :key="item.id"
              class="paper-item"
            >
              <div class="item-top">
                <span class="item-number">{{
                  String(index + 1).padStart(2, "0")
                }}</span
                ><el-tag type="info" size="small">{{
                  questionLabels[item.type]
                }}</el-tag>
                <div class="item-tools">
                  <span class="muted">分值</span
                  ><el-input-number
                    v-model="item.score"
                    :min="0.01"
                    :step="0.5"
                    :precision="2"
                    size="small"
                    :disabled="flow.saving"
                  /><el-button
                    size="small"
                    :disabled="index === 0 || flow.saving"
                    @click="move(index, -1)"
                    >上移</el-button
                  ><el-button
                    size="small"
                    :disabled="index === paper.items.length - 1 || flow.saving"
                    @click="move(index, 1)"
                    >下移</el-button
                  ><el-button
                    size="small"
                    type="danger"
                    text
                    :disabled="flow.saving"
                    @click="paper.items.splice(index, 1)"
                    >移除</el-button
                  >
                </div>
              </div>
              <QuestionContent :question="item" /><el-collapse class="item-edit"
                ><el-collapse-item
                  title="编辑本卷题目与评分说明"
                  :name="item.id"
                  ><el-form label-position="top"
                    ><el-form-item label="题干"
                      ><el-input
                        v-model="item.stem"
                        type="textarea"
                        :rows="3"
                        :disabled="flow.saving" /></el-form-item
                    ><el-form-item
                      v-for="option in item.options"
                      :key="option.id"
                      :label="`选项 ${option.id}`"
                      ><el-input
                        v-model="option.text"
                        :disabled="flow.saving" /></el-form-item
                    ><el-form-item label="参考答案"
                      ><el-checkbox-group
                        v-if="item.type === 'multiple'"
                        v-model="item.reference as string[]"
                        :disabled="flow.saving"
                        ><el-checkbox
                          v-for="option in item.options"
                          :key="option.id"
                          :value="option.id"
                          >{{ option.id }}</el-checkbox
                        ></el-checkbox-group
                      ><el-radio-group
                        v-else-if="
                          item.type === 'single' || item.type === 'judge'
                        "
                        v-model="item.reference"
                        :disabled="flow.saving"
                        ><el-radio
                          v-for="option in item.options"
                          :key="option.id"
                          :value="option.id"
                          >{{
                            item.type === "judge" ? option.text : option.id
                          }}</el-radio
                        ></el-radio-group
                      >
                      <div v-else-if="item.type === 'blank'" class="blank-refs">
                        <el-input
                          v-for="(_, blankIndex) in item.reference as string[]"
                          :key="blankIndex"
                          v-model="(item.reference as string[])[blankIndex]"
                          :placeholder="`第 ${blankIndex + 1} 空`"
                          :disabled="flow.saving"
                        />
                      </div>
                      <el-input
                        v-else
                        v-model="item.reference as string"
                        type="textarea"
                        :rows="3"
                        :disabled="flow.saving" /></el-form-item
                    ><el-form-item label="评分说明"
                      ><el-input
                        v-model="item.rubric"
                        type="textarea"
                        :rows="2"
                        :disabled="
                          flow.saving
                        " /></el-form-item></el-form></el-collapse-item
              ></el-collapse>
            </div>
          </section>
        </div>
        <aside class="panel question-bank">
          <div class="panel-header">
            <h3>从题库选题</h3>
            <span class="muted">{{ flow.questions.length }} 题</span>
          </div>
          <div class="bank-filters">
            <el-input
              v-model="bankSearch"
              placeholder="搜索题目或知识点"
              clearable
              aria-label="搜索可选题目"
            /><el-select
              v-model="bankType"
              placeholder="全部题型"
              clearable
              aria-label="可选题型"
              ><el-option
                v-for="(label, value) in questionLabels"
                :key="value"
                :label="label"
                :value="value"
            /></el-select>
          </div>
          <div class="bank-list">
            <div
              v-for="question in bank"
              :key="question.id"
              class="bank-question"
            >
              <div class="bank-question-top">
                <el-tag size="small" type="info">{{
                  questionLabels[question.type]
                }}</el-tag
                ><span class="muted">{{ question.defaultScore }} 分</span>
              </div>
              <p>{{ question.stem }}</p>
              <el-button
                size="small"
                :type="
                  paper.items.some((item) => item.sourceId === question.id)
                    ? 'info'
                    : 'primary'
                "
                plain
                :disabled="
                  flow.saving ||
                  paper.items.some((item) => item.sourceId === question.id)
                "
                @click="flow.addQuestion(paper, question)"
                >{{
                  paper.items.some((item) => item.sourceId === question.id)
                    ? "已加入"
                    : "＋ 加入试卷"
                }}</el-button
              >
            </div>
            <div v-if="!bank.length" class="empty-state">
              <p>没有找到匹配的题目</p>
              <el-button
                link
                type="primary"
                @click="router.push('/demo/teacher/questions')"
                >前往题库新增题目</el-button
              >
            </div>
          </div>
        </aside>
      </div>
      <el-dialog
        v-model="preview"
        :title="paper.title || '试卷预览'"
        width="860px"
        ><div class="preview-paper">
          <p class="muted">
            共 {{ paper.items.length }} 题 · 满分 {{ total }} 分
          </p>
          <p class="preview-description">{{ paper.description }}</p>
          <div
            v-for="(item, index) in paper.items"
            :key="item.id"
            class="preview-question"
          >
            <div class="preview-question-heading">
              <strong>{{ index + 1 }}. {{ questionLabels[item.type] }}</strong
              ><span>{{ item.score }} 分</span>
            </div>
            <QuestionContent :question="item" />
            <div class="preview-input">
              <AnswerInput
                :question="item"
                :model-value="blankAnswer(item)"
                disabled
              />
            </div>
          </div></div
      ></el-dialog>
    </template>
  </div>
</template>

<style scoped>
.catalog-alert {
  margin-bottom: 16px;
}
.paper-toolbar {
  padding: 20px 24px;
  gap: 16px;
}
.paper-title {
  font-size: 15px;
  font-weight: 600;
}
.paper-description {
  font-size: 12px;
  margin-top: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.context-note {
  margin-top: 18px;
  font-size: 13px;
}
.editor-loading {
  padding: 32px;
  min-height: 360px;
}
.paper-editor {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 310px;
  gap: 24px;
  align-items: start;
}
.paper-main {
  min-width: 0;
}
.paper-settings {
  padding: 0 24px 8px;
  margin-bottom: 24px;
}
.paper-settings .panel-header {
  padding-inline: 0;
}
.panel-header h3 {
  margin: 0;
  font-size: 15px;
}
.panel-header h3 span {
  font-weight: 400;
  font-size: 13px;
  margin-left: 8px;
}
.score-total {
  color: #0f766e;
}
.paper-items {
  overflow: hidden;
}
.paper-item {
  padding: 24px;
  border-top: 1px solid #edf0f3;
}
.item-top {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.item-number {
  font-size: 19px;
  font-weight: 600;
  color: #0f766e;
}
.item-tools {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-left: auto;
}
.item-tools .el-input-number {
  width: 100px;
}
.item-tools .el-button + .el-button {
  margin-left: 0;
}
.item-edit {
  margin-top: 20px;
}
.item-edit :deep(.el-collapse-item__header) {
  font-size: 12px;
  color: #0f766e;
}
.blank-refs {
  display: grid;
  gap: 10px;
  width: 100%;
}
.question-bank {
  position: sticky;
  top: 20px;
  overflow: hidden;
}
.bank-filters {
  padding: 0 16px 16px;
  display: grid;
  gap: 10px;
}
.bank-list {
  max-height: calc(100vh - 310px);
  overflow: auto;
}
.bank-question {
  padding: 16px;
  border-top: 1px solid #edf0f3;
}
.bank-question p {
  line-height: 1.7;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 10px 0 12px;
}
.bank-question-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.preview-input {
  margin-top: 18px;
}
.preview-description {
  white-space: pre-line;
  line-height: 1.8;
}
.preview-question {
  padding: 24px 0;
  border-top: 1px solid #e5e7eb;
}
.preview-question-heading {
  display: flex;
  justify-content: space-between;
  margin-bottom: 14px;
}
@media (max-width: 1350px) {
  .paper-editor {
    grid-template-columns: minmax(0, 1fr) 280px;
    gap: 16px;
  }
  .paper-item {
    padding: 18px;
  }
  .item-tools {
    width: 100%;
    margin-top: 4px;
  }
}
</style>
