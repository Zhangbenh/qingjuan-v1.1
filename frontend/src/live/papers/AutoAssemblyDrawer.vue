<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useAutoAssembly } from "./auto-assembly-flow";
import type { AutoAssemblyDrawItem } from "./types";

const props = defineProps<{
  modelValue: boolean;
  subject: string;
  gradeLevel?: number | null;
  paperId: string;
  excludeIds: string[];
  disabled?: boolean;
}>();
const emit = defineEmits<{
  "update:modelValue": [open: boolean];
  add: [items: AutoAssemblyDrawItem[], scoreEach: string];
}>();

const flow = useAutoAssembly({
  subject: () => props.subject,
  gradeLevel: () => props.gradeLevel,
  paperId: () => props.paperId,
  excludeIds: () => props.excludeIds,
});

const viewportWidth = ref(typeof window === "undefined" ? 1440 : window.innerWidth);
const drawerSize = computed(() => viewportWidth.value <= 720 ? "100%" : "420px");
function measure() { viewportWidth.value = window.innerWidth; }
onMounted(() => window.addEventListener("resize", measure));
onBeforeUnmount(() => window.removeEventListener("resize", measure));

watch(() => props.modelValue, (open) => {
  if (open) void flow.openDrawer();
  else if (flow.open.value) flow.close();
}, { immediate: true });
watch(flow.open, (open) => emit("update:modelValue", open));
watch(() => [flow.bookId.value, flow.unitIds.value.join(), flow.lessonIds.value.join(), flow.totalCount.value, props.excludeIds.join()], () => {
  if (flow.open.value && flow.step.value === "settings") void flow.refreshScope();
});

function close() {
  flow.close();
}
function add() {
  emit("add", flow.drawn.value, flow.scoreEach.value);
  flow.close();
}
const visibleLessons = computed(() => flow.lessons.value.filter((item) => !flow.unitIds.value.length || flow.unitIds.value.includes(item.parentId || "")));
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    title="自动组卷"
    :size="drawerSize"
    append-to-body
    :close-on-click-modal="false"
    aria-label="自动组卷"
    @close="close"
  >
    <div class="assembly-drawer">
      <p class="assembly-steps" aria-label="自动组卷步骤">
        <span :class="{ current: flow.step.value === 'settings' }">1 设置</span>
        <span :class="{ current: flow.step.value === 'preview' }">2 预览</span>
      </p>
      <el-alert v-if="flow.catalogError.value" :title="flow.catalogError.value" type="error" :closable="false" role="alert">
        <el-button link type="primary" @click="flow.loadCatalog">重试读取教材目录</el-button>
      </el-alert>
      <el-alert v-if="flow.error.value" :title="flow.error.value" type="error" :closable="false" role="alert" />

      <section v-if="flow.step.value === 'settings'" aria-label="自动组卷设置">
        <p v-if="!flow.catalogError.value && !flow.books.value.length" class="muted">暂无本学科教材目录，请先维护知识目录后再自动组卷。</p>
        <el-form v-else label-position="top" @submit.prevent>
          <el-form-item label="教材">
            <el-select v-model="flow.bookId.value" aria-label="自动组卷教材" :disabled="disabled || flow.loading.value" @change="flow.changeBook()">
              <el-option v-for="book in flow.books.value" :key="book.id" :value="book.id" :label="book.name" />
            </el-select>
          </el-form-item>
          <el-form-item label="单元">
            <el-select v-model="flow.unitIds.value" aria-label="自动组卷单元" multiple :disabled="disabled || !flow.bookId.value" placeholder="可选一个或多个单元">
              <el-option v-for="unit in flow.units.value" :key="unit.id" :value="unit.id" :label="unit.name" />
            </el-select>
          </el-form-item>
          <el-form-item label="课时">
            <el-select v-model="flow.lessonIds.value" aria-label="自动组卷课时" multiple :disabled="disabled || !flow.bookId.value" placeholder="可不选，默认使用所选单元的全部课时">
              <el-option v-for="lesson in visibleLessons" :key="lesson.id" :value="lesson.id" :label="lesson.name" />
            </el-select>
          </el-form-item>
          <el-form-item label="题目数量">
            <el-input-number v-model="flow.totalCount.value" aria-label="自动组卷题目数量" :min="1" :max="999" :disabled="disabled" />
          </el-form-item>
          <el-form-item label="每题分值">
            <el-input v-model="flow.scoreEach.value" aria-label="自动组卷每题分值" :disabled="disabled" />
          </el-form-item>
        </el-form>
        <p v-if="flow.loading.value" role="status">正在统计可用题目…</p>
        <p v-else-if="!flow.selectedLessonIds.value.length" class="muted">请先选择单元或课时。</p>
        <p v-else role="status">所选范围目前有 {{ flow.usableCount.value }} 道可用题，最多可抽取 {{ flow.maxCount.value }} 道。</p>
        <div v-if="flow.scopeLessons.value.length" class="lesson-counts">
          <div v-for="lesson in flow.scopeLessons.value" :key="lesson.lessonId" class="lesson-count-row">
            <span>{{ lesson.unitName }} · {{ lesson.lessonName }}（可用 {{ lesson.usableCount }} 道）</span>
            <el-input-number
              :model-value="flow.lessonCounts.value[lesson.lessonId] ?? 0"
              :aria-label="lesson.lessonName + '题数'"
              :min="0"
              :max="lesson.usableCount"
              :disabled="disabled"
              @change="(value: number | undefined) => { flow.lessonCounts.value = { ...flow.lessonCounts.value, [lesson.lessonId]: Number(value ?? 0) }; void flow.refreshScope(true); }"
            />
          </div>
        </div>
        <el-button type="primary" :disabled="disabled || flow.drawing.value || !flow.selectedLessonIds.value.length" :loading="flow.drawing.value" @click="flow.startDraw">开始抽题</el-button>
      </section>

      <section v-else aria-label="自动组卷预览">
        <p v-if="flow.drawing.value" role="status">正在抽题…</p>
        <p v-else-if="!flow.drawn.value.length" class="muted">还没有抽出题目。</p>
        <article v-for="item in flow.drawn.value" :key="item.questionId" class="preview-row">
          <header>
            <strong>{{ item.unitName }} · {{ item.lessonName }}</strong>
            <span v-if="item.recentlyUsed">最近用过 ·《{{ item.recentlyUsed.paperTitle }}》</span>
            <span v-if="flow.locked.value.has(item.questionId)">已锁定</span>
          </header>
          <p>{{ item.stemPreview || "图片题干" }}</p>
          <div class="preview-actions">
            <el-button size="small" :aria-pressed="flow.locked.value.has(item.questionId)" :aria-label="(flow.locked.value.has(item.questionId) ? '取消锁定' : '锁定') + (item.stemPreview || '图片题干')" @click="flow.toggleLock(item.questionId)">
              {{ flow.locked.value.has(item.questionId) ? "取消锁定" : "锁定" }}
            </el-button>
            <el-button size="small" :disabled="flow.locked.value.has(item.questionId) || flow.drawing.value" :aria-label="'更换' + (item.stemPreview || '图片题干')" @click="flow.swap(item)">更换这题</el-button>
          </div>
        </article>
        <div class="preview-footer">
          <el-button @click="flow.backToSettings">返回设置</el-button>
          <el-button :disabled="flow.drawing.value" @click="flow.redraw">重抽未锁定题</el-button>
          <el-button type="primary" :disabled="!flow.drawn.value.length || flow.drawing.value" @click="add">加入试卷</el-button>
        </div>
      </section>
    </div>
  </el-drawer>
</template>

<style scoped>
.assembly-drawer { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.assembly-steps { display: flex; gap: 12px; margin: 0; color: #536b70; }
.assembly-steps .current { color: #0f766e; font-weight: 700; }
.lesson-counts { display: flex; flex-direction: column; gap: 8px; }
.lesson-count-row { display: flex; justify-content: space-between; gap: 8px; align-items: center; flex-wrap: wrap; }
.lesson-count-row span { min-width: 0; overflow-wrap: anywhere; }
.preview-row { border: 1px solid #dce7e8; border-radius: 7px; padding: 10px; }
.preview-row header { display: flex; flex-wrap: wrap; gap: 8px; color: #536b70; font-size: 12px; }
.preview-row p { margin: 6px 0; overflow-wrap: anywhere; }
.preview-actions, .preview-footer { display: flex; flex-wrap: wrap; gap: 8px; }
.muted { color: #536b70; }
</style>
