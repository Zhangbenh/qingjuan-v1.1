<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import PageHeading from "../../shared/components/PageHeading.vue";
import { uid, type Classroom, type Student } from "../../domain/types";
import { useClasses, subscribeChanges } from "./flows";

const flow = useClasses(),
  route = useRoute(),
  router = useRouter();
const selected = ref(
    typeof route.query.classId === "string" ? route.query.classId : "",
  ),
  search = ref(typeof route.query.q === "string" ? route.query.q : ""),
  classDialog = ref(false),
  studentDialog = ref(false);
const classForm = reactive<Classroom>({ id: "", name: "", description: "" });
const studentForm = reactive<Student>({
  id: "",
  name: "",
  number: "",
  classId: "",
});
const current = computed(() =>
  flow.classes.find((c) => c.id === selected.value),
);
const filtered = computed(() =>
  flow.students.filter(
    (s) =>
      (!selected.value || s.classId === selected.value) &&
      `${s.name} ${s.number}`.includes(search.value),
  ),
);
let unsubscribe: () => void;
onMounted(async () => {
  await flow.load();
  if (!selected.value && flow.classes[0]) selected.value = flow.classes[0].id;
  unsubscribe = subscribeChanges(() => {
    if (!classDialog.value && !studentDialog.value) flow.load();
  });
});
onUnmounted(() => unsubscribe?.());
watch([selected, search], () =>
  router.replace({
    query: {
      ...route.query,
      classId: selected.value || undefined,
      q: search.value || undefined,
    },
  }),
);
watch(
  () => route.query.q,
  (value) => {
    search.value = typeof value === "string" ? value : "";
  },
);
watch(
  () => route.query.classId,
  (value) => {
    if (typeof value === "string") selected.value = value;
  },
);
function editClass(record?: Classroom) {
  Object.assign(
    classForm,
    record ? { ...record } : { id: uid("class"), name: "", description: "" },
  );
  flow.error = "";
  classDialog.value = true;
}
function editStudent(record?: Student) {
  Object.assign(
    studentForm,
    record
      ? { ...record }
      : {
          id: uid("student"),
          name: "",
          number: "",
          classId: selected.value || flow.classes[0]?.id || "",
        },
  );
  flow.error = "";
  studentDialog.value = true;
}
async function saveClass() {
  if (await flow.saveClass(classForm)) {
    selected.value = classForm.id;
    classDialog.value = false;
    ElMessage.success("已保存至本机演示");
  }
}
async function saveStudent() {
  if (await flow.saveStudent(studentForm)) {
    selected.value = studentForm.classId;
    studentDialog.value = false;
    ElMessage.success("已保存至本机演示");
  }
}
async function removeStudent(student: Student) {
  try {
    await ElMessageBox.confirm(
      `从当前名单中移除「${student.name}」？已经发布的任务名单保留发布时的记录。`,
      "移除学生",
      { type: "warning", confirmButtonText: "移除", cancelButtonText: "取消" },
    );
    if (await flow.removeStudent(student.id)) ElMessage.success("已移除学生");
  } catch {
    /* User cancelled. */
  }
}
function classSize(id: string) {
  return flow.students.filter((s) => s.classId === id).length;
}
</script>

<template>
  <div class="app-page">
    <PageHeading
      eyebrow="CLASSROOMS"
      title="班级与学生"
      description="维护清楚的班级名单，让每一次发卷都有明确对象。"
      ><template #actions
        ><el-button type="primary" @click="editClass()"
          >＋ 新建班级</el-button
        ></template
      ></PageHeading
    >
    <el-alert
      v-if="flow.error && !classDialog && !studentDialog"
      :title="flow.error"
      type="error"
      show-icon
      :closable="false"
      class="catalog-alert"
    />
    <div v-loading="flow.loading" class="class-layout">
      <aside class="panel class-list">
        <div class="panel-header">
          <h3>我的班级</h3>
          <span class="muted">{{ flow.classes.length }} 个</span>
        </div>
        <button
          v-for="classroom in flow.classes"
          :key="classroom.id"
          class="class-choice"
          :class="{ selected: classroom.id === selected }"
          @click="selected = classroom.id"
        >
          <span class="class-avatar">{{ classroom.name.slice(0, 1) }}</span
          ><span
            ><strong>{{ classroom.name }}</strong
            ><small>{{ classSize(classroom.id) }} 位学生</small></span
          ><span
            v-if="classroom.id === selected"
            class="selected-indicator"
          ></span>
        </button>
        <div v-if="!flow.classes.length" class="empty-state">
          <p>还没有班级</p>
          <el-button link type="primary" @click="editClass()"
            >创建第一个班级</el-button
          >
        </div>
      </aside>
      <section class="panel roster-panel">
        <div class="class-summary">
          <div>
            <p class="eyebrow">CLASS ROSTER</p>
            <h2>{{ current?.name || "班级名单" }}</h2>
            <p class="muted">
              {{
                current?.description ||
                "学生信息仅用于本机演示，请勿录入真实敏感信息。"
              }}
            </p>
          </div>
          <el-button v-if="current" @click="editClass(current)"
            >编辑班级</el-button
          >
        </div>
        <div class="toolbar roster-toolbar">
          <el-input
            v-model="search"
            placeholder="搜索姓名或学号"
            clearable
            style="width: 280px"
            aria-label="搜索学生"
          /><span class="muted">{{ filtered.length }} 位学生</span
          ><el-button
            type="primary"
            :disabled="!flow.classes.length"
            @click="editStudent()"
            >＋ 添加学生</el-button
          >
        </div>
        <el-table
          :data="filtered"
          empty-text="这个班级还没有学生，点击「添加学生」维护名单"
          row-key="id"
          ><el-table-column label="学生" min-width="180"
            ><template #default="{ row }"
              ><div class="student-name">
                <span class="student-avatar">{{ row.name.slice(-2) }}</span
                ><strong>{{ row.name }}</strong>
              </div></template
            ></el-table-column
          ><el-table-column
            prop="number"
            label="学号"
            min-width="140"
          /><el-table-column label="所属班级" min-width="150"
            ><template #default="{ row }">{{
              flow.classes.find((c) => c.id === row.classId)?.name || "未分班"
            }}</template></el-table-column
          ><el-table-column label="操作" width="140" fixed="right"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="editStudent(row)"
                >编辑</el-button
              ><el-button
                link
                type="danger"
                :disabled="flow.saving"
                @click="removeStudent(row)"
                >移除</el-button
              ></template
            ></el-table-column
          ></el-table
        >
        <p class="roster-note muted">
          名单调整只影响之后发布的任务，已发布任务保留发布时的学生范围。
        </p>
      </section>
    </div>
    <el-dialog
      v-model="classDialog"
      :title="
        flow.classes.some((c) => c.id === classForm.id)
          ? '编辑班级'
          : '新建班级'
      "
      width="500px"
      :close-on-click-modal="false"
      :show-close="!flow.saving"
      :close-on-press-escape="!flow.saving"
      ><el-alert
        v-if="flow.error"
        :title="flow.error"
        type="error"
        show-icon
        :closable="false"
        class="catalog-alert"
      /><el-form label-position="top" @submit.prevent="saveClass"
        ><el-form-item label="班级名称" required
          ><el-input
            v-model="classForm.name"
            placeholder="例如：五年级一班"
            :disabled="flow.saving" /></el-form-item
        ><el-form-item label="班级说明"
          ><el-input
            v-model="classForm.description"
            type="textarea"
            :rows="3"
            placeholder="课程或班级备注（选填）"
            :disabled="flow.saving" /></el-form-item></el-form
      ><template #footer
        ><el-button :disabled="flow.saving" @click="classDialog = false"
          >取消</el-button
        ><el-button type="primary" :loading="flow.saving" @click="saveClass"
          >保存班级</el-button
        ></template
      ></el-dialog
    >
    <el-dialog
      v-model="studentDialog"
      :title="
        flow.students.some((s) => s.id === studentForm.id)
          ? '编辑学生'
          : '添加学生'
      "
      width="500px"
      :close-on-click-modal="false"
      :show-close="!flow.saving"
      :close-on-press-escape="!flow.saving"
      ><el-alert
        v-if="flow.error"
        :title="flow.error"
        type="error"
        show-icon
        :closable="false"
        class="catalog-alert"
      /><el-form label-position="top" @submit.prevent="saveStudent"
        ><el-form-item label="姓名" required
          ><el-input
            v-model="studentForm.name"
            placeholder="输入虚构姓名"
            :disabled="flow.saving" /></el-form-item
        ><el-form-item label="学号" required
          ><el-input
            v-model="studentForm.number"
            placeholder="学号需唯一"
            :disabled="flow.saving" /></el-form-item
        ><el-form-item label="班级" required
          ><el-select
            v-model="studentForm.classId"
            placeholder="选择班级"
            :disabled="flow.saving"
            style="width: 100%"
            ><el-option
              v-for="classroom in flow.classes"
              :key="classroom.id"
              :label="classroom.name"
              :value="classroom.id" /></el-select></el-form-item></el-form
      ><template #footer
        ><el-button :disabled="flow.saving" @click="studentDialog = false"
          >取消</el-button
        ><el-button type="primary" :loading="flow.saving" @click="saveStudent"
          >保存学生</el-button
        ></template
      ></el-dialog
    >
  </div>
</template>

<style scoped>
.catalog-alert {
  margin-bottom: 16px;
}
.class-layout {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}
.class-list {
  overflow: hidden;
}
.class-list h3 {
  margin: 0;
  font-size: 15px;
}
.class-choice {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  border: 0;
  border-top: 1px solid #edf0f3;
  background: white;
  padding: 20px;
  text-align: left;
  cursor: pointer;
  color: #374151;
  position: relative;
  font: inherit;
}
.class-choice:hover {
  background: #f8faf9;
}
.class-choice.selected {
  background: #f0f9f7;
  color: #0f766e;
}
.class-choice strong {
  display: block;
  font-size: 14px;
}
.class-choice small {
  display: block;
  color: #6b7280;
  margin-top: 6px;
  font-size: 12px;
}
.class-avatar {
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: #e8efef;
  color: #496968;
  font-size: 17px;
  font-weight: 600;
}
.selected .class-avatar {
  background: #d6eeea;
  color: #0f766e;
}
.selected-indicator {
  position: absolute;
  right: 0;
  width: 3px;
  height: 30px;
  background: #0f766e;
  border-radius: 3px;
}
.class-summary {
  display: flex;
  gap: 16px;
  align-items: start;
  justify-content: space-between;
  padding: 24px;
  border-bottom: 1px solid #edf0f3;
}
.class-summary h2 {
  margin: 8px 0;
  font-size: 22px;
  letter-spacing: -0.5px;
}
.class-summary p {
  margin: 0;
  line-height: 1.7;
}
.roster-toolbar {
  padding: 20px 24px;
  gap: 16px;
}
.roster-toolbar .el-button {
  margin-left: auto;
}
.student-name {
  display: flex;
  align-items: center;
  gap: 12px;
}
.student-avatar {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  font-size: 11px;
  background: #f0f3f6;
  color: #5d6f7d;
}
.roster-note {
  padding: 0 24px;
  margin: 20px 0;
  font-size: 12px;
}
.roster-panel {
  overflow: hidden;
}
</style>
