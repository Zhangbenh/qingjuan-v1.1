<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import AnswerInput from "../../shared/components/AnswerInput.vue";
import { blankAnswer, fullScore, questionLabels } from "../../domain/types";
import { usePublish } from "./flows";

const flow = usePublish(),
  route = useRoute(),
  router = useRouter(),
  preview = ref(false);
const form = reactive({
  title: "",
  instructions:
    "请独立完成作答。提交前检查是否有遗漏题目，确认提交后不可修改。",
  paperId: typeof route.query.paperId === "string" ? route.query.paperId : "",
  classIds: [] as string[],
});
const paper = computed(() => flow.papers.find((p) => p.id === form.paperId));
const selectedClasses = computed(() =>
  flow.classes.filter((c) => form.classIds.includes(c.id)),
);
const studentCount = computed(
  () => flow.students.filter((s) => form.classIds.includes(s.classId)).length,
);
watch(
  () => form.paperId,
  (value, old) => {
    const previous = flow.papers.find((p) => p.id === old);
    if (!form.title || form.title === previous?.title)
      form.title = flow.papers.find((p) => p.id === value)?.title || "";
  },
);
onMounted(async () => {
  await flow.load();
  if (!form.paperId && flow.papers[0]) form.paperId = flow.papers[0].id;
  if (paper.value && !form.title) form.title = paper.value.title;
});
async function publish() {
  const task = await flow.publish(form);
  if (task) {
    ElMessage.success("任务已发布至本机演示");
    await router.push(`/demo/teacher/tasks/${task.id}/overview`);
  }
}
</script>

<template>
  <div class="app-page">
    <PageHeading
      eyebrow="NEW ASSIGNMENT"
      title="发布试卷"
      description="选择试卷和班级，将准备好的内容送到学生的任务列表。"
      ><template #actions
        ><el-button @click="router.push('/demo/teacher/papers')"
          >返回试卷</el-button
        ></template
      ></PageHeading
    >
    <el-alert
      v-if="flow.error"
      :title="flow.error"
      type="error"
      show-icon
      :closable="false"
      class="catalog-alert"
    />
    <div v-loading="flow.loading" class="publish-layout">
      <section class="panel publish-form">
        <div class="panel-header">
          <h3>发布设置</h3>
          <span class="muted">手动发布 · 手动结束</span>
        </div>
        <el-form label-position="top" @submit.prevent="publish"
          ><el-form-item label="选择试卷" required
            ><el-select
              v-model="form.paperId"
              placeholder="选择一份已保存的试卷"
              :disabled="flow.saving"
              style="width: 100%"
              ><el-option
                v-for="record in flow.papers"
                :key="record.id"
                :label="record.title"
                :value="record.id" /></el-select
          ></el-form-item>
          <p v-if="!flow.papers.length && !flow.loading" class="muted">
            还没有试卷。<el-button
              link
              type="primary"
              @click="router.push('/demo/teacher/papers/new/edit')"
              >先创建一份试卷</el-button
            >
          </p>
          <el-form-item label="任务名称" required
            ><el-input
              v-model="form.title"
              placeholder="学生将看到这个任务名称"
              :disabled="flow.saving" /></el-form-item
          ><el-form-item label="发布班级" required
            ><el-checkbox-group
              v-model="form.classIds"
              :disabled="flow.saving"
              class="class-options"
              ><el-checkbox
                v-for="classroom in flow.classes"
                :key="classroom.id"
                :value="classroom.id"
                border
                ><span>{{ classroom.name }}</span
                ><span class="class-count"
                  >{{
                    flow.students.filter((s) => s.classId === classroom.id)
                      .length
                  }}
                  人</span
                ></el-checkbox
              ></el-checkbox-group
            >
            <p v-if="!flow.classes.length && !flow.loading" class="muted">
              还没有班级。<el-button
                link
                type="primary"
                @click="router.push('/demo/teacher/classes')"
                >前往维护班级</el-button
              >
            </p></el-form-item
          ><el-form-item label="作答说明"
            ><el-input
              v-model="form.instructions"
              type="textarea"
              :rows="4"
              :disabled="flow.saving"
          /></el-form-item>
          <div class="publish-notice">
            <strong>发布后立即开放作答</strong>
            <p>
              本次任务固定试卷内容和学生名单。之后修改题库、试卷模板或班级，不会改变本次任务。
            </p>
            <p>需要结束作答时，由教师在任务概览中手动结束。</p>
          </div>
          <div class="publish-actions">
            <el-button
              :disabled="flow.saving"
              @click="router.push('/demo/teacher/papers')"
              >取消</el-button
            ><el-button
              type="primary"
              :loading="flow.saving"
              :disabled="
                flow.loading || !paper || !paper.items.length || !studentCount
              "
              @click="publish"
              >确认发布任务</el-button
            >
          </div></el-form
        >
      </section>
      <aside class="panel publish-summary">
        <div class="panel-header"><h3>发布前检查</h3></div>
        <div class="summary-body">
          <p class="eyebrow">PAPER PREVIEW</p>
          <h2>{{ paper?.title || "尚未选择试卷" }}</h2>
          <p class="muted summary-description">
            {{ paper?.description || "选择试卷后在这里核对内容。" }}
          </p>
          <div class="summary-metrics">
            <div>
              <strong>{{ paper?.items.length || 0 }}</strong
              ><span>题目</span>
            </div>
            <div>
              <strong>{{ paper ? fullScore(paper) : 0 }}</strong
              ><span>满分</span>
            </div>
            <div>
              <strong>{{ studentCount }}</strong
              ><span>应交人数</span>
            </div>
          </div>
          <el-button
            :disabled="!paper || !paper.items.length"
            style="width: 100%"
            @click="preview = true"
            >预览试卷内容</el-button
          >
          <div class="summary-section">
            <span class="muted">接收班级</span>
            <div class="selected-class-tags">
              <el-tag
                v-for="classroom in selectedClasses"
                :key="classroom.id"
                type="info"
                >{{ classroom.name }}</el-tag
              ><span v-if="!selectedClasses.length" class="muted"
                >尚未选择</span
              >
            </div>
          </div>
          <div class="summary-section">
            <span class="muted">数据位置</span>
            <p class="local-note">本机浏览器 · 虚构演示数据</p>
            <p class="muted small-note">
              可切换演示学生查看任务；其他电脑不会收到本次发布。
            </p>
          </div>
        </div>
      </aside>
    </div>
    <el-dialog
      v-model="preview"
      :title="paper?.title || '试卷预览'"
      width="820px"
      ><template v-if="paper"
        ><p class="muted">
          共 {{ paper.items.length }} 题 · 满分 {{ fullScore(paper) }} 分
        </p>
        <div
          v-for="(question, index) in paper.items"
          :key="question.id"
          class="preview-question"
        >
          <div class="preview-question-heading">
            <strong>{{ index + 1 }}. {{ questionLabels[question.type] }}</strong
            ><span>{{ question.score }} 分</span>
          </div>
          <QuestionContent :question="question" />
          <div class="preview-input">
            <AnswerInput
              :question="question"
              :model-value="blankAnswer(question)"
              disabled
            />
          </div></div></template
    ></el-dialog>
  </div>
</template>

<style scoped>
.catalog-alert {
  margin-bottom: 16px;
}
.publish-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 350px;
  gap: 24px;
  align-items: start;
  max-width: 1300px;
}
.panel-header h3 {
  margin: 0;
  font-size: 15px;
}
.publish-form .el-form {
  padding: 0 24px 24px;
}
.class-options {
  display: grid;
  gap: 10px;
  width: 100%;
}
.class-options :deep(.el-checkbox) {
  margin: 0;
  width: 100%;
  height: 48px;
}
.class-options :deep(.el-checkbox__label) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
.class-count {
  color: #6b7280;
  font-size: 12px;
}
.publish-notice {
  padding: 16px 18px;
  border: 1px solid #dcebe7;
  background: #f5faf8;
  border-radius: 8px;
  margin: 8px 0 24px;
  color: #315e57;
}
.publish-notice strong {
  font-size: 13px;
}
.publish-notice p {
  font-size: 12px;
  line-height: 1.8;
  margin: 7px 0 0;
}
.publish-actions {
  display: flex;
  justify-content: flex-end;
}
.publish-summary {
  overflow: hidden;
}
.summary-body {
  padding: 0 24px 24px;
}
.summary-body h2 {
  font-size: 20px;
  line-height: 1.5;
  margin: 10px 0;
}
.summary-description {
  line-height: 1.7;
  white-space: pre-line;
}
.summary-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  padding: 20px 0;
  gap: 10px;
}
.summary-metrics div {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.summary-metrics strong {
  font-size: 25px;
  letter-spacing: -1px;
  color: #243d43;
}
.summary-metrics span {
  font-size: 12px;
  color: #6b7280;
}
.summary-section {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid #edf0f3;
}
.summary-section > .muted {
  font-size: 12px;
}
.selected-class-tags {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.local-note {
  font-size: 13px;
  margin: 10px 0 5px;
}
.small-note {
  font-size: 12px;
  line-height: 1.8;
}
.preview-input {
  margin-top: 18px;
}
.preview-question {
  border-top: 1px solid #e5e7eb;
  padding: 24px 0;
}
.preview-question-heading {
  display: flex;
  justify-content: space-between;
  margin-bottom: 14px;
}
</style>
