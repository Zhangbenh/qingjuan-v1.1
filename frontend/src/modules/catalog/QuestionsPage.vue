<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import AnswerView from "../../shared/components/AnswerView.vue";
import AnswerInput from "../../shared/components/AnswerInput.vue";
import {
  blankAnswer,
  questionLabels,
  type Question,
  type QuestionType,
} from "../../domain/types";
import { newQuestion, useQuestions, subscribeChanges } from "./flows";

const flow = useQuestions(),
  route = useRoute(),
  router = useRouter();
const queryType = () =>
  typeof route.query.type === "string" && route.query.type in questionLabels
    ? (route.query.type as QuestionType)
    : "";
const search = ref(typeof route.query.q === "string" ? route.query.q : ""),
  type = ref<QuestionType | "">(queryType()),
  dialog = ref(false),
  preview = ref<Question | null>(null);
watch([search, type], () =>
  router.replace({
    query: {
      ...route.query,
      q: search.value || undefined,
      type: type.value || undefined,
    },
  }),
);
watch(
  () => route.query,
  () => {
    search.value = typeof route.query.q === "string" ? route.query.q : "";
    type.value = queryType();
  },
);
const form = reactive<Question>(newQuestion());
const tags = ref(""),
  files = ref<File[]>([]),
  urls = ref<string[]>([]),
  fileInput = ref<HTMLInputElement | null>(null);
const filtered = computed(() =>
  flow.items.filter(
    (q) =>
      (!type.value || q.type === type.value) &&
      (!search.value || `${q.stem} ${q.tags.join(" ")}`.includes(search.value)),
  ),
);
const questionTypes = Object.entries(questionLabels) as [
  QuestionType,
  string,
][];
let unsubscribe: () => void;
onMounted(() => {
  flow.load();
  unsubscribe = subscribeChanges(() => {
    if (!dialog.value) flow.load();
  });
});
onUnmounted(() => {
  unsubscribe?.();
  clearFiles();
});
function clearFiles() {
  urls.value.forEach((url) => URL.revokeObjectURL(url));
  urls.value = [];
  files.value = [];
  if (fileInput.value) fileInput.value.value = "";
}
function edit(question?: Question) {
  clearFiles();
  Object.assign(
    form,
    question ? JSON.parse(JSON.stringify(question)) : newQuestion(),
  );
  tags.value = form.tags.join("、");
  flow.error = "";
  dialog.value = true;
}
function changeType(value: QuestionType) {
  form.type = value;
  if (value === "judge") {
    form.options = [
      { id: "true", text: "正确" },
      { id: "false", text: "错误" },
    ];
    form.reference = "true";
  } else if (value === "single" || value === "multiple") {
    form.options = [
      { id: "A", text: "" },
      { id: "B", text: "" },
      { id: "C", text: "" },
      { id: "D", text: "" },
    ];
    form.reference = value === "multiple" ? [] : "A";
  } else {
    form.options = [];
    form.reference =
      value === "blank" ? Array.from({ length: form.blanks }, () => "") : "";
  }
}
function changeBlanks(value: number | undefined) {
  form.blanks = Math.max(1, value || 1);
  const previous = Array.isArray(form.reference) ? form.reference : [];
  form.reference = Array.from(
    { length: form.blanks },
    (_, index) => previous[index] || "",
  );
}
function addFiles(event: Event) {
  const selected = Array.from((event.target as HTMLInputElement).files || []);
  for (const file of selected) {
    if (form.mediaIds.length + files.value.length >= 4) {
      ElMessage.warning("每题最多添加四张图片");
      break;
    }
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      ElMessage.error("只支持 PNG、JPEG、WebP 图片");
      continue;
    }
    if (file.size > 5 * 1024 * 1024) {
      ElMessage.error("单张图片不能超过 5MB");
      continue;
    }
    files.value.push(file);
    urls.value.push(URL.createObjectURL(file));
  }
  if (fileInput.value) fileInput.value.value = "";
}
function removeFile(index: number) {
  URL.revokeObjectURL(urls.value[index]!);
  urls.value.splice(index, 1);
  files.value.splice(index, 1);
}
function addOption() {
  const existing = new Set(form.options.map((o) => o.id));
  let number = 65;
  while (existing.has(String.fromCharCode(number))) number++;
  form.options.push({ id: String.fromCharCode(number), text: "" });
}
function removeOption(index: number) {
  const removed = form.options.splice(index, 1)[0];
  if (!removed) return;
  if (Array.isArray(form.reference))
    form.reference = form.reference.filter((id) => id !== removed.id);
  else if (form.reference === removed.id) form.reference = "";
}
async function save() {
  form.tags = tags.value
    .split(/[、,，]/)
    .map((tag) => tag.trim())
    .filter(Boolean);
  if (await flow.save(form, files.value)) {
    ElMessage.success("已保存至本机演示");
    dialog.value = false;
    clearFiles();
  }
}
async function remove(question: Question) {
  try {
    await ElMessageBox.confirm(
      "删除题库中的这道题？已经加入试卷的副本不受影响。",
      "删除题目",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" },
    );
    if (await flow.remove(question.id)) ElMessage.success("已删除题目");
  } catch {
    /* User cancelled. */
  }
}
</script>

<template>
  <div class="app-page">
    <PageHeading
      eyebrow="CONTENT LIBRARY"
      title="题库"
      description="把每一道好题整理清楚，让备卷更从容。"
      ><template #actions
        ><el-button type="primary" @click="edit()"
          >＋ 新增题目</el-button
        ></template
      ></PageHeading
    >
    <el-alert
      v-if="flow.error && !dialog"
      :title="flow.error"
      type="error"
      show-icon
      :closable="false"
      class="catalog-alert"
    />
    <section class="panel">
      <div class="toolbar catalog-toolbar">
        <el-input
          v-model="search"
          placeholder="搜索题干或知识点"
          clearable
          style="width: 300px"
          aria-label="搜索题目"
        /><el-select
          v-model="type"
          placeholder="全部题型"
          clearable
          style="width: 150px"
          aria-label="题型筛选"
          ><el-option
            v-for="[value, label] in questionTypes"
            :key="value"
            :label="label"
            :value="value" /></el-select
        ><span class="muted toolbar-count">共 {{ filtered.length }} 道题目</span
        ><el-button v-if="flow.error" @click="flow.load">重新加载</el-button>
      </div>
      <el-table
        v-loading="flow.loading"
        :data="filtered"
        empty-text="还没有题目，点击「新增题目」开始整理"
        row-key="id"
      >
        <el-table-column label="题目" min-width="320"
          ><template #default="{ row }"
            ><div class="question-title">{{ row.stem }}</div>
            <div class="question-meta">
              <el-tag
                v-for="tag in row.tags"
                :key="tag"
                size="small"
                type="info"
                >{{ tag }}</el-tag
              ><span v-if="row.mediaIds.length" class="muted"
                >含 {{ row.mediaIds.length }} 张配图</span
              >
            </div></template
          ></el-table-column
        >
        <el-table-column label="题型" width="110"
          ><template #default="{ row }">{{
            questionLabels[row.type as QuestionType]
          }}</template></el-table-column
        >
        <el-table-column label="默认分值" width="110"
          ><template #default="{ row }"
            >{{ row.defaultScore }} 分</template
          ></el-table-column
        >
        <el-table-column label="操作" width="190" fixed="right"
          ><template #default="{ row }"
            ><el-button link type="primary" @click="preview = row"
              >预览</el-button
            ><el-button link type="primary" @click="edit(row)">编辑</el-button
            ><el-button
              link
              type="danger"
              :disabled="flow.saving"
              @click="remove(row)"
              >删除</el-button
            ></template
          ></el-table-column
        >
      </el-table>
    </section>
    <el-dialog
      v-model="dialog"
      :title="
        flow.items.some((q) => q.id === form.id) ? '编辑题目' : '新增题目'
      "
      width="800px"
      :close-on-click-modal="false"
      :close-on-press-escape="!flow.saving"
      :show-close="!flow.saving"
      @closed="
        clearFiles();
        flow.error = '';
      "
    >
      <el-alert
        v-if="flow.error"
        :title="flow.error"
        type="error"
        show-icon
        :closable="false"
        class="catalog-alert"
      />
      <el-form label-position="top" @submit.prevent="save">
        <div class="form-columns">
          <el-form-item label="题型"
            ><el-select
              :model-value="form.type"
              :disabled="flow.saving"
              @update:model-value="changeType"
              ><el-option
                v-for="[value, label] in questionTypes"
                :key="value"
                :value="value"
                :label="label" /></el-select></el-form-item
          ><el-form-item label="默认分值"
            ><el-input-number
              v-model="form.defaultScore"
              :min="0.01"
              :step="0.5"
              :precision="2"
              :disabled="flow.saving"
          /></el-form-item>
        </div>
        <el-form-item label="题干" required
          ><el-input
            v-model="form.stem"
            type="textarea"
            :rows="4"
            placeholder="输入题目内容，支持换行"
            :disabled="flow.saving"
        /></el-form-item>
        <el-form-item label="题干配图"
          ><div class="image-editor">
            <div v-if="form.mediaIds.length" class="existing-images">
              <QuestionContent
                :question="{ ...form, stem: '', options: [] }"
                hide-type
              /><el-button
                v-for="(id, index) in form.mediaIds"
                :key="id"
                size="small"
                type="danger"
                plain
                :disabled="flow.saving"
                @click="form.mediaIds.splice(index, 1)"
                >移除原图 {{ index + 1 }}</el-button
              >
            </div>
            <div class="image-thumbnails">
              <div
                v-for="(url, index) in urls"
                :key="url"
                class="image-thumbnail"
              >
                <img :src="url" :alt="`新配图 ${index + 1}`" /><el-button
                  size="small"
                  :disabled="flow.saving"
                  @click="removeFile(index)"
                  >移除</el-button
                >
              </div>
            </div>
            <input
              ref="fileInput"
              class="hidden-file"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              multiple
              @change="addFiles"
            /><el-button
              :disabled="
                flow.saving || form.mediaIds.length + files.length >= 4
              "
              @click="fileInput?.click()"
              >添加图片</el-button
            ><span class="muted image-hint"
              >最多 4 张 · 每张不超过 5MB · 仅保存在本机</span
            >
          </div></el-form-item
        >
        <template v-if="form.type === 'single' || form.type === 'multiple'"
          ><el-form-item label="选项" required
            ><div class="option-editor">
              <div
                v-for="(option, index) in form.options"
                :key="option.id"
                class="option-row"
              >
                <span class="option-letter">{{ option.id }}</span
                ><el-input
                  v-model="option.text"
                  :aria-label="`选项 ${option.id}`"
                  :disabled="flow.saving"
                /><el-button
                  :disabled="flow.saving || form.options.length <= 2"
                  @click="removeOption(index)"
                  >移除</el-button
                >
              </div>
              <el-button :disabled="flow.saving" @click="addOption"
                >＋ 添加选项</el-button
              >
            </div></el-form-item
          ><el-form-item label="参考答案" required
            ><el-checkbox-group
              v-if="form.type === 'multiple'"
              v-model="form.reference as string[]"
              :disabled="flow.saving"
              ><el-checkbox
                v-for="option in form.options"
                :key="option.id"
                :value="option.id"
                >{{ option.id }}</el-checkbox
              ></el-checkbox-group
            ><el-radio-group
              v-else
              v-model="form.reference"
              :disabled="flow.saving"
              ><el-radio
                v-for="option in form.options"
                :key="option.id"
                :value="option.id"
                >{{ option.id }}</el-radio
              ></el-radio-group
            ></el-form-item
          ></template
        >
        <el-form-item v-else-if="form.type === 'judge'" label="参考答案"
          ><el-radio-group v-model="form.reference" :disabled="flow.saving"
            ><el-radio value="true">正确</el-radio
            ><el-radio value="false">错误</el-radio></el-radio-group
          ></el-form-item
        >
        <template v-else-if="form.type === 'blank'"
          ><el-form-item label="空位数量"
            ><el-input-number
              :model-value="form.blanks"
              :min="1"
              :max="20"
              :disabled="flow.saving"
              @change="changeBlanks" /></el-form-item
          ><el-form-item
            v-for="(_, index) in form.reference as string[]"
            :key="index"
            :label="`第 ${index + 1} 空参考答案`"
            required
            ><el-input
              v-model="(form.reference as string[])[index]"
              :disabled="flow.saving"
          /></el-form-item>
          <p class="muted">填空题按空位保存，提交后由教师评分。</p></template
        >
        <el-form-item v-else label="参考答案" required
          ><el-input
            v-model="form.reference as string"
            type="textarea"
            :rows="3"
            :disabled="flow.saving"
        /></el-form-item>
        <el-form-item label="评分说明"
          ><el-input
            v-model="form.rubric"
            type="textarea"
            :rows="2"
            placeholder="例如：控制变量 3 分，记录方法 2 分"
            :disabled="flow.saving"
        /></el-form-item>
        <el-form-item label="知识点标签"
          ><el-input
            v-model="tags"
            placeholder="用顿号或逗号分隔，如：控制变量、实验设计"
            :disabled="flow.saving"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button :disabled="flow.saving" @click="dialog = false"
          >取消</el-button
        ><el-button type="primary" :loading="flow.saving" @click="save"
          >保存题目</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      :model-value="!!preview"
      title="题目预览"
      width="760px"
      @update:model-value="preview = null"
      ><template v-if="preview"
        ><el-tag>{{ questionLabels[preview.type] }}</el-tag
        ><QuestionContent :question="preview" />
        <div class="preview-input">
          <AnswerInput
            :question="preview"
            :model-value="blankAnswer(preview)"
            disabled
          />
        </div>
        <div class="preview-answer">
          <h4>参考答案</h4>
          <AnswerView :question="preview" :answer="preview.reference" />
          <h4>评分说明</h4>
          <p>{{ preview.rubric || "未填写评分说明" }}</p>
        </div></template
      ></el-dialog
    >
  </div>
</template>

<style scoped>
.catalog-alert {
  margin-bottom: 16px;
}
.catalog-toolbar {
  padding: 20px 24px;
  gap: 12px;
}
.toolbar-count {
  margin-left: auto;
}
.question-title {
  white-space: pre-line;
  line-height: 1.7;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.question-meta {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 8px;
}
.form-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
.option-editor {
  width: 100%;
}
.option-row {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 10px;
}
.option-letter {
  font-weight: 600;
  width: 18px;
}
.image-editor {
  width: 100%;
}
.image-thumbnails {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.image-thumbnail {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.image-thumbnail img {
  height: 90px;
  width: 140px;
  object-fit: contain;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
}
.image-hint {
  margin-left: 12px;
  font-size: 12px;
}
.hidden-file {
  display: none;
}
.existing-images {
  margin-bottom: 14px;
}
.preview-input {
  margin-top: 20px;
}
.preview-answer {
  padding: 16px 20px;
  background: #f7faf9;
  border-radius: 8px;
  margin-top: 24px;
}
.preview-answer h4 {
  margin: 0 0 8px;
}
.preview-answer h4:not(:first-child) {
  margin-top: 20px;
}
</style>
