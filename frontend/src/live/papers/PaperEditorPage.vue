<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { usePaperEditor } from "./editor-flow";
import { paperStatusLabels } from "./types";
import { paperKnowledgeCounts, paperStepState } from "./counts";
import { questionLabels } from "../questions/types";
import { loadTaughtScope } from "../taught-scope";
import QuestionFields from "../questions/QuestionFields.vue";
import QuestionPreview from "../questions/QuestionPreview.vue";
import QuestionBankBrowser from "../questions/QuestionBankBrowser.vue";
import AutoAssemblyDrawer from "./AutoAssemblyDrawer.vue";
import PaperColumnGrip from "./PaperColumnGrip.vue";
import PaperInfoDialog from "./PaperInfoDialog.vue";
import PaperPreview from "./PaperPreview.vue";
import DraftDecision from "../roster/DraftDecision.vue";
import TeacherBackLink from "../navigation/TeacherBackLink.vue";
import type { AutoAssemblyDrawItem } from "./types";
import type { PaperCreateMode } from "./PaperInfoDialog.vue";

const router = useRouter();
const {
  publishPaper, draft, detail, assets, selectedKey, moveTarget, moveTo, total, choices,
  dirty, showDraft, readonly, disabled, isNew, effectiveId, loading, saving, error, errorCode, notice, readFailed, uncertain, uncertainAction,
  blankPage, blankIndices, blankControlKey, previewMode, listLocation, guard, save, reload, allowWriteAgain, action, selectItem,
  moveItem, removeItem, addFiles, retryAsset, changeType, changeBlankCount, addOption, removeOption, moveOption, blankGroup, setPreview, previewPage, setPreviewPage,
  paperInfoError, applyPaperInfo, editingItem, itemEditError, openItemEditor, finishItemEdit, cancelItemEdit,
  pickerAdding, pickerError, pickerNotice, pickerSelected, pickerPreview, pickerPreviewLoading, pickerPreviewError,
  inPaperQuestionNumbers, togglePicker, addChosen, addAssembled, previewQuestion, closePickerPreview, openAutoAssembly,
} = usePaperEditor();

const showPickerSelection = ref(false);
const queueContent = ref<HTMLElement>();
const editInfoOpen = ref(false), infoBusy = ref(false);
const starting = computed(() => isNew.value && (!draft.title.trim() || !draft.subject));
const taughtGrades = ref<number[]>([]);
const countsOpen = ref(true);
onMounted(() => {
  void loadTaughtScope().then((scope) => { taughtGrades.value = scope.grades; }).catch(() => { taughtGrades.value = []; });
});
const knowledgeCounts = computed(() => paperKnowledgeCounts(draft.items));
const steps = computed(() => paperStepState({
  itemCount: draft.items.length,
  dirty: dirty.value,
  isNew: isNew.value,
  saved: !isNew.value && !!detail.value,
  published: detail.value?.status === "locked",
}));
const infoInitial = computed(() => {
  if (starting.value && taughtGrades.value.length === 1 && draft.gradeLevel == null) {
    return { title: draft.title, subject: draft.subject, description: draft.description, gradeLevel: taughtGrades.value[0] };
  }
  return draft;
});
const excludeQuestionIds = computed(() => [...inPaperQuestionNumbers.value.keys()]);
function questionOwnsExplanation(item: { explanationFromQuestion?: boolean; question: { content: { explanation?: string } } }) {
  return Boolean(item.explanationFromQuestion || item.question.content.explanation?.trim());
}
function frozenExplanation(item: { explanation?: string; question: { content: { explanation?: string } } }) {
  const owned = item.question.content.explanation;
  return owned?.trim() ? owned : (item.explanation ?? "");
}
const previewVisible = computed(() => showDraft.value && !starting.value && (previewMode.value || readonly.value));
const previewedPaper = ref<string>();
watch([effectiveId, previewVisible], ([paperId, visible], previous) => {
  if (visible || (previous?.[0] === "" && previewedPaper.value === "")) previewedPaper.value = paperId;
}, { immediate: true });
const selectedQuestionIds = computed(() => new Set(pickerSelected.value.map((row) => row.id)));
const pickerPreviewOpen = computed(() => pickerPreviewLoading.value || !!pickerPreview.value || !!pickerPreviewError.value);
const itemNumber = computed(() => draft.items.findIndex((item) => item.key === editingItem.value?.key) + 1);
const saveStatus = computed(() => saving.value ? "正在保存…" : uncertain.value ? "操作结果尚未确认"
  : loading.value && showDraft.value ? "正在读取试卷…"
  : dirty.value || isNew.value ? "尚未保存" : notice.value || "当前内容已读取");

const workspace = ref<HTMLElement>();
const workspaceWidth = ref(0), viewportWidth = ref(0);
const directoryCollapsed = ref(false);
const preferredDirectory = ref<number>(), preferredPaper = ref<number>();
const directoryMinimum = 120, bankMinimum = 200, paperMinimum = 280;
const directoryGutter = 10, paperGutter = 12;
const stacked = computed(() => viewportWidth.value > 0 && viewportWidth.value <= 1000);
const requestedDirectory = computed(() => preferredDirectory.value ?? Math.min(144, Math.max(122, viewportWidth.value * 0.1)));
const requestedPaper = computed(() => preferredPaper.value ?? workspaceWidth.value * 0.52);
const columns = computed(() => {
  const afterBank = workspaceWidth.value - bankMinimum;
  const paperSpace = stacked.value ? 0 : paperGutter + paperMinimum;
  const directory = Math.min(requestedDirectory.value, Math.max(directoryMinimum, afterBank - directoryGutter - paperSpace));
  const directorySpace = directoryCollapsed.value ? 0 : directory + directoryGutter;
  const paperMaximum = Math.max(paperMinimum, afterBank - directorySpace - paperGutter);
  const paper = Math.min(paperMaximum, Math.max(paperMinimum, requestedPaper.value));
  const directoryMaximum = Math.max(directoryMinimum, afterBank - directoryGutter - (stacked.value ? 0 : paper + paperGutter));
  return { directory, directoryMaximum, paper, paperMaximum };
});
// CSS can reflow the defaults immediately as the window changes size.
const columnStyle = computed(() => ({
  "--directory-width": workspaceWidth.value && (preferredDirectory.value !== undefined || columns.value.directory !== requestedDirectory.value)
    ? `${columns.value.directory}px` : undefined,
  "--directory-gutter": `${directoryGutter}px`,
  "--paper-width": workspaceWidth.value && (preferredPaper.value !== undefined || columns.value.paper !== requestedPaper.value)
    ? `${columns.value.paper}px` : undefined,
  "--paper-gutter": `${paperGutter}px`,
}));

watch(workspace, (element, _old, onCleanup) => {
  if (!element) return;
  const measure = () => {
    viewportWidth.value = window.innerWidth;
    const width = element.getBoundingClientRect().width;
    if (width > 0) workspaceWidth.value = width;
  };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(element);
  window.addEventListener("resize", measure);
  onCleanup(() => {
    observer.disconnect();
    window.removeEventListener("resize", measure);
  });
}, { flush: "post" });

function resizeDirectory(width?: number) {
  // Keep a paper width already limited by the viewport in place as the directory shrinks.
  if (!stacked.value && columns.value.paper < requestedPaper.value) preferredPaper.value = columns.value.paper;
  preferredDirectory.value = width;
}

watch(pickerNotice, (message) => {
  const list = queueContent.value;
  const row = list?.querySelector(".paper-queue-row.selected");
  if (!message || !list || !row) return;
  const container = list.getBoundingClientRect(), item = row.getBoundingClientRect();
  if (item.top < container.top || item.height + 16 > list.clientHeight) list.scrollTop += item.top - container.top - 8;
  else if (item.bottom > container.bottom) list.scrollTop += item.bottom - container.bottom + 8;
}, { flush: "post" });

function showInfo() {
  paperInfoError.value = "";
  editInfoOpen.value = true;
}
function closeInfo(open: boolean) {
  if (open || infoBusy.value) return;
  if (starting.value) void router.push(listLocation.value);
  else editInfoOpen.value = false;
}
async function confirmInfo(info: { title: string; subject: string; description: string; gradeLevel?: number | null }, createMode?: PaperCreateMode) {
  if (infoBusy.value) return;
  infoBusy.value = true;
  try {
    if (await applyPaperInfo(info)) {
      editInfoOpen.value = false;
      if (createMode === "auto") openAutoAssembly.value = true;
    }
  } finally {
    infoBusy.value = false;
  }
}
async function addDrawn(items: AutoAssemblyDrawItem[], scoreEach: string) {
  const scrollX = window.scrollX;
  const scrollY = window.scrollY;
  await addAssembled(items, scoreEach);
  if (window.scrollX !== scrollX || window.scrollY !== scrollY) window.scrollTo(scrollX, scrollY);
}
function showAutoAssembly() {
  openAutoAssembly.value = false;
  void Promise.resolve().then(() => { openAutoAssembly.value = true; });
}
function paperMenu(command: "reload" | "copy" | "archive" | "delete") {
  if (command === "reload") void reload();
  else void action(command);
}
</script>

<template>
  <section class="paper-editor-page">
    <header class="paper-bar" aria-label="试卷信息">
      <div class="paper-identification">
        <TeacherBackLink :to="listLocation" compact>← 我的试卷</TeacherBackLink>
        <h1 :title="draft.title">{{ draft.title || (isNew ? '新建试卷' : '试卷') }}</h1>
        <div v-if="showDraft && !starting" class="paper-stats">
          <span>{{ draft.subject }}</span>
          <span>{{ draft.items.length }} 题</span>
          <span>{{ total ?? '待核对' }} 分</span>
          <span v-if="detail && detail.status !== 'draft'">{{ paperStatusLabels[detail.status] }}</span>
        </div>
      </div>
      <div v-if="!starting" class="paper-actions">
        <span class="save-status" :class="{ unsaved: dirty || uncertain || isNew }" :title="saveStatus" role="status">{{ saveStatus }}</span>
        <el-button v-if="showDraft && !readonly" size="small" :disabled="disabled || pickerAdding" @click="showAutoAssembly">自动组卷</el-button>
        <el-button v-if="showDraft && !readonly" size="small" :disabled="disabled || pickerAdding" @click="showInfo">修改试卷信息</el-button>
        <el-button v-if="showDraft && !readonly" size="small" :disabled="loading || saving" @click="setPreview(!previewMode)">
          {{ previewMode ? '返回编排' : '整卷预览' }}
        </el-button>
        <el-button v-if="showDraft && detail?.status !== 'archived'" size="small"
          :disabled="loading || saving || readFailed || uncertain || pickerAdding || !draft.items.length" @click="publishPaper">发布任务</el-button>
        <el-button v-if="showDraft && !readonly" size="small" type="primary" :aria-busy="saving" :disabled="disabled || pickerAdding" @click="save()">
          保存整卷
        </el-button>
        <el-dropdown :class="{ 'paper-menu-pending': !effectiveId }" :disabled="!effectiveId" trigger="click" placement="bottom-end" @command="paperMenu">
          <el-button size="small" :disabled="!effectiveId || saving || pickerAdding">更多</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="reload">重新读取试卷</el-dropdown-item>
              <el-dropdown-item v-if="detail?.allowedActions.includes('copy')" command="copy" :disabled="readFailed || uncertain">复制为新草稿</el-dropdown-item>
              <el-dropdown-item v-if="detail?.allowedActions.includes('archive')" command="archive" :disabled="readFailed || uncertain">归档试卷</el-dropdown-item>
              <el-dropdown-item v-if="detail?.allowedActions.includes('delete')" command="delete" :disabled="readFailed || uncertain">删除草稿</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="paper-alert" role="alert">
      <el-button v-if="effectiveId && (readFailed || uncertain || ['UPDATE_CONFLICT', 'PAPER_LOCKED', 'STATE_CONFLICT'].includes(errorCode))"
        link type="primary" :disabled="saving" @click="reload">读取最新试卷</el-button>
      <template v-if="uncertainAction === 'copy' || uncertain && !effectiveId">
        <router-link :to="listLocation" target="_blank" rel="noopener" class="back-link">另开试卷列表核对</router-link>
        <el-button link type="primary" @click="allowWriteAgain">已核对，允许再次操作</el-button>
      </template>
    </el-alert>
    <el-alert v-if="readonly && detail" :title="detail.status === 'archived' ? '试卷已归档，不能恢复。如需修改，请复制为新草稿。' : '试卷已锁定，内容只读。如需修改，请复制为新草稿。'"
      type="info" :closable="false" class="paper-alert" />
    <div v-if="loading && !showDraft" role="status" class="paper-alert muted">正在读取试卷…</div>

    <ol v-if="showDraft && !starting" class="paper-steps" aria-label="组卷步骤">
      <li v-for="(step, index) in steps" :key="step.key" :class="{ current: step.current, done: step.done }" :aria-current="step.current ? 'step' : undefined"><span class="step-index">{{ index + 1 }}</span>{{ step.label }}<span v-if="index < steps.length - 1" aria-hidden="true"> → </span></li>
    </ol>

    <template v-if="showDraft && !starting">
      <el-card v-if="previewVisible || previewedPaper === effectiveId" v-show="previewVisible" shadow="never" class="paper-preview-card">
        <PaperPreview class="paper-preview-scroll" tabindex="0" aria-label="整卷预览内容"
          :draft="draft" :assets="assets" :page="previewPage" :active="previewVisible" @page="setPreviewPage" />
      </el-card>
      <div v-if="!readonly" v-show="!previewMode" ref="workspace" class="paper-workspace" :style="columnStyle">
        <section class="paper-picker" data-testid="paper-picker" aria-label="从题库选题">
          <el-alert v-if="pickerError" :title="pickerError" type="error" :closable="false" class="picker-feedback" role="alert" />
          <QuestionBankBrowser :key="draft.subject" v-model:directory-collapsed="directoryCollapsed" :paper-subject="draft.subject"
            :paper-grade="draft.gradeLevel" :except-paper-id="effectiveId" :paper-question-numbers="inPaperQuestionNumbers" :saving="pickerAdding">
            <template #directory-divider>
              <PaperColumnGrip class="directory-divider" label="调整知识目录宽度" controls="paper-knowledge-directory"
                :width="columns.directory" :minimum="directoryMinimum" :maximum="columns.directoryMaximum" :direction="1"
                @resize="resizeDirectory" @reset="resizeDirectory()" />
            </template>
            <template #selection="{ row }">
              <el-checkbox :model-value="selectedQuestionIds.has(row.id)"
                :aria-label="'选择题目' + (row.stemPreview || '图片题面')" :disabled="pickerAdding || disabled"
                @change="(value: string | number | boolean) => togglePicker(row, Boolean(value))" />
            </template>
            <template #actions="{ row }">
              <el-button link type="primary" :disabled="pickerAdding || disabled" @click="previewQuestion(row)">预览题目</el-button>
              <el-button size="small" :type="inPaperQuestionNumbers.has(row.id) ? 'default' : 'primary'" plain
                :disabled="pickerAdding || disabled" @click="addChosen([row])">
                {{ inPaperQuestionNumbers.has(row.id) ? '再次加入' : '加入卷末' }}
              </el-button>
            </template>
          </QuestionBankBrowser>
          <section v-if="showPickerSelection" id="paper-picker-selection-panel" class="picker-selection"
            aria-label="待加入题目清单" data-testid="paper-picker-selection">
            <h3>待加入题目清单</h3>
            <ol v-if="pickerSelected.length">
              <li v-for="row in pickerSelected" :key="row.id">
                <div class="picker-picked-row">
                  <span :title="row.stemPreview">{{ row.stemPreview || '图片题面' }}</span>
                  <el-button link type="primary" :disabled="pickerAdding || disabled" :aria-label="'取消勾选' + (row.stemPreview || '图片题面')" @click="togglePicker(row, false)">取消勾选</el-button>
                </div>
              </li>
            </ol>
            <p v-else class="muted">勾选题目后，可在这里核对加入顺序。</p>
          </section>
          <div class="picker-footer">
            <div class="picker-totals">
              <span>本卷已有 {{ draft.items.length }} 题</span>
              <strong aria-live="polite">已选 {{ pickerSelected.length }} 题</strong>
              <el-button link type="primary" :aria-expanded="showPickerSelection" aria-controls="paper-picker-selection-panel"
                @click="showPickerSelection = !showPickerSelection">{{ showPickerSelection ? '收起清单' : '查看清单' }}</el-button>
            </div>
            <span v-if="pickerNotice" class="picker-notice" role="status">{{ pickerNotice }}</span>
            <el-button type="primary" size="small" :disabled="!pickerSelected.length || disabled" :loading="pickerAdding"
              @click="addChosen(pickerSelected)">将 {{ pickerSelected.length }} 题加入卷末</el-button>
          </div>
        </section>

        <PaperColumnGrip class="paper-divider" label="调整试卷宽度" controls="paper-queue-pane"
          :width="columns.paper" :minimum="paperMinimum" :maximum="columns.paperMaximum" :direction="-1"
          @resize="preferredPaper = $event" @reset="preferredPaper = undefined" />
        <aside id="paper-queue-pane" class="paper-queue" aria-label="试卷缩略">
          <header class="paper-queue-heading">
            <h2>试卷缩略</h2>
            <span>{{ draft.items.length }} 题 · {{ total ?? '分值待核对' }}{{ total === null ? '' : ' 分' }}</span>
          </header>
          <section class="paper-counts" aria-label="本卷知识点统计">
            <button type="button" class="counts-toggle" :aria-expanded="countsOpen" aria-controls="paper-knowledge-counts" @click="countsOpen = !countsOpen">
              {{ countsOpen ? '收起单元课时统计' : '展开单元课时统计' }}
            </button>
            <div v-if="countsOpen" id="paper-knowledge-counts">
              <p>共 {{ knowledgeCounts.totalQuestions }} 题 · {{ total ?? '分值待核对' }}{{ total === null ? '' : ' 分' }}</p>
              <p v-if="!knowledgeCounts.units.length && !knowledgeCounts.lessons.length" class="muted">加入题目后，这里会按单元和课时统计题量。</p>
              <ul v-if="knowledgeCounts.units.length">
                <li v-for="unit in knowledgeCounts.units" :key="unit.id">{{ unit.name }} {{ unit.count }} 题</li>
              </ul>
              <ul v-if="knowledgeCounts.lessons.length">
                <li v-for="lesson in knowledgeCounts.lessons" :key="lesson.id">{{ lesson.name }} {{ lesson.count }} 题</li>
              </ul>
            </div>
          </section>
          <div ref="queueContent" class="paper-queue-content">
            <p v-if="!draft.items.length" class="queue-empty">从题库加入题目后，可在这里调整题序和分值。</p>
            <article v-for="(item, index) in draft.items" :key="item.key" class="paper-queue-row" :class="{ selected: selectedKey === item.key }">
              <header class="queue-card-header">
                <div class="queue-question-heading">
                  <strong>第 {{ index + 1 }} 题</strong>
                  <span>{{ questionLabels[item.question.content.questionType] }}</span>
                  <span>{{ item.scoreInput }} 分</span>
                </div>
                <div class="queue-actions">
                  <el-button link type="primary" :aria-label="'编辑第' + (index + 1) + '题'" :disabled="disabled" @click="openItemEditor(item)">编辑</el-button>
                  <el-button link :aria-label="'第' + (index + 1) + '题上移'" :disabled="disabled || index === 0" @click="moveItem(index, -1)">上移</el-button>
                  <el-button link :aria-label="'第' + (index + 1) + '题下移'" :disabled="disabled || index === draft.items.length - 1" @click="moveItem(index, 1)">下移</el-button>
                  <el-popover placement="bottom-end" trigger="click" :width="240" @show="selectItem(item)">
                    <div class="move-target">
                      <el-input v-model="moveTarget" aria-label="移动目标题号" inputmode="numeric" placeholder="目标题号" :disabled="disabled"
                        @keydown.enter.prevent="moveTo" />
                      <el-button size="small" :disabled="disabled" @click="moveTo">移至指定题号</el-button>
                    </div>
                    <template #reference><el-button link :disabled="disabled || draft.items.length < 2">移至</el-button></template>
                  </el-popover>
                  <el-button link type="danger" :aria-label="'移除第' + (index + 1) + '题'" :disabled="disabled" @click="removeItem(index)">移除</el-button>
                </div>
              </header>
              <QuestionPreview class="queue-question" :question="item.question" :assets="assets" hide-heading lazy-images />
            </article>
          </div>
        </aside>
      </div>
    </template>

    <PaperInfoDialog :model-value="starting || editInfoOpen" :mode="starting ? 'create' : 'edit'" :initial="infoInitial"
      :busy="infoBusy" :error="paperInfoError" @update:model-value="closeInfo" @apply="confirmInfo" />
    <AutoAssemblyDrawer v-model="openAutoAssembly" :subject="draft.subject" :grade-level="draft.gradeLevel" :paper-id="effectiveId"
      :exclude-ids="excludeQuestionIds" :disabled="disabled || pickerAdding" @add="addDrawn" />

    <el-dialog :model-value="!!editingItem" :title="'编辑第 ' + itemNumber + ' 题'" width="min(840px, calc(100vw - 40px))" top="6vh"
      append-to-body :close-on-click-modal="false" @close="cancelItemEdit">
      <div v-if="editingItem" class="paper-item-dialog">
        <el-alert v-if="itemEditError" :title="itemEditError" type="error" :closable="false" class="item-error" role="alert" />
        <QuestionFields :key="editingItem.key" :draft="editingItem.question" :assets="assets" :choices="choices"
          v-model:score-input="editingItem.scoreInput" :disabled="disabled" :blank-page="blankPage" :blank-indices="blankIndices"
          :blank-control-key="blankControlKey" score-label="本卷分值" score-aria="卷内题目分值" hide-explanation
          @change-type="changeType" @change-blank-count="changeBlankCount" @add-option="addOption" @remove-option="removeOption"
          @move-option="moveOption" @blank-group="blankGroup" @files="addFiles" @retry-asset="retryAsset" />
        <el-card v-if="questionOwnsExplanation(editingItem)" shadow="never" class="paper-item-explanation">
          <h2>解题解析</h2>
          <p class="muted">这道题已有题目解析。卷上另写的解析不会使用，请到题目中修改。</p>
          <p class="frozen-explanation">{{ frozenExplanation(editingItem) }}</p>
        </el-card>
        <el-card v-else shadow="never" class="paper-item-explanation">
          <el-form label-position="top" @submit.prevent>
            <el-form-item label="解题解析">
              <el-input v-model="editingItem.explanation" aria-label="解题解析" type="textarea" :rows="4"
                :disabled="disabled" placeholder="可留空，整卷阅完后在学生错题回顾中显示。" />
            </el-form-item>
          </el-form>
        </el-card>
      </div>
      <template #footer>
        <el-button @click="cancelItemEdit">取消</el-button>
        <el-button type="primary" :disabled="disabled" @click="finishItemEdit">完成编辑</el-button>
      </template>
    </el-dialog>
    <el-dialog :model-value="pickerPreviewOpen" title="题目预览" width="min(680px, calc(100vw - 40px))" top="7vh"
      append-to-body :close-on-click-modal="false" @close="closePickerPreview">
      <div class="picker-preview" v-loading="pickerPreviewLoading">
        <el-alert v-if="pickerPreviewError" :title="pickerPreviewError" type="error" :closable="false" />
        <QuestionPreview v-else-if="pickerPreview" :question="pickerPreview" show-reference lazy-images />
      </div>
    </el-dialog>
    <DraftDecision :model-value="guard.visible.value" @choose="guard.settle" />
  </section>
</template>

<style scoped>
:global(html:has(.paper-editor-page)) { scrollbar-gutter: stable; }
.paper-editor-page { min-width: 0; }
.paper-bar { position: sticky; top: var(--live-header-height, 72px); z-index: 12; display: flex; justify-content: space-between; align-items: center; gap: 8px 16px; flex-wrap: wrap; padding: 9px 12px; border: 1px solid #dce7e8; border-radius: 8px; background: white; }
.paper-identification, .paper-stats, .paper-actions { display: flex; align-items: center; gap: 8px 12px; min-width: 0; }
.paper-identification { flex-wrap: wrap; flex: 1 1 320px; }
.paper-identification h1 { margin: 0; min-width: 0; max-width: min(100%, 380px); color: #25414a; font-size: 17px; line-height: 1.4; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.back-link { color: #0f766e; font-size: 13px; white-space: nowrap; }
.paper-stats, .save-status { color: #536b70; font-size: 12px; }
.paper-stats { flex-wrap: wrap; gap: 3px 8px; }
.paper-stats span { white-space: nowrap; }
.paper-actions { flex-wrap: wrap; justify-content: flex-end; gap: 6px 8px; }
.paper-actions .el-button { margin: 0; }
.save-status { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.save-status.unsaved { color: #7a4b00; font-size: 14px; font-weight: 800; background: #ffe8a3; border: 1px solid #d4a017; border-radius: 6px; padding: 5px 10px; }
.paper-steps { display: flex; flex-wrap: wrap; gap: 6px 14px; margin: 10px 0 0; padding: 8px 12px; list-style: none; border: 1px solid #dce7e8; border-radius: 8px; background: #fff; color: #536b70; font-size: 13px; }
.paper-steps li { display: inline-flex; align-items: center; gap: 6px; padding: 2px 6px; border-radius: 999px; }
.paper-steps li.current { background: #0f766e; color: #fff; font-weight: 750; }
.paper-steps li.done { background: #e7f4ef; color: #176347; }
.paper-steps .step-index { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px; border-radius: 50%; background: #dce7e8; color: #31555c; font-size: 12px; }
.paper-steps li.current .step-index { background: #fff; color: #0f766e; }
.paper-steps li.done .step-index { background: #176347; color: #fff; }
.paper-counts { padding: 8px 12px; border-bottom: 1px solid #e9eeef; background: #f7fbfa; }
.counts-toggle { border: 0; background: transparent; color: #0f766e; font: inherit; font-size: 13px; cursor: pointer; padding: 0; }
.paper-counts p, .paper-counts ul { margin: 6px 0 0; color: #536b70; font-size: 12px; }
.paper-counts ul { padding-left: 18px; }
.paper-menu-pending { visibility: hidden; }
.paper-alert { margin: 10px 0; }
.paper-item-explanation { margin-top: 20px; }
.frozen-explanation { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.paper-item-explanation :deep(.el-form-item) { margin-bottom: 0; }
.paper-workspace, .paper-preview-card { margin-top: 12px; height: max(445px, calc(100dvh - 228px)); }
.paper-workspace { display: grid; grid-template-columns: minmax(0, 1fr) var(--paper-gutter) var(--paper-width, 52%); }
.paper-preview-card :deep(.el-card__body) { height: 100%; padding: 0; }
.paper-preview-scroll { height: 100%; overflow: auto; overscroll-behavior: contain; scrollbar-gutter: stable; padding: var(--el-card-padding); }
.paper-preview-scroll:focus-visible { outline: 2px solid #0f766e; outline-offset: -2px; }
.paper-preview-scroll :deep(.question-image img), .paper-preview-scroll :deep(.image-placeholder) {
  box-sizing: border-box;
  width: 100%;
  height: clamp(180px, 42dvh, 320px);
  background: #f7f9f9;
}
.paper-preview-scroll :deep(.question-image img) { object-fit: scale-down; }
.paper-preview-scroll :deep(.image-placeholder) { display: grid; place-items: center; }
.paper-picker, .paper-queue { min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.paper-picker { gap: 8px; }
.picker-feedback { flex: 0 0 auto; }
.picker-footer { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px 10px; padding: 7px 10px; border: 1px solid #dce7e8; border-radius: 7px; background: #fff; }
.picker-totals { display: flex; align-items: center; flex-wrap: wrap; gap: 3px 10px; }
.picker-footer .el-button { margin: 0; }
.picker-notice { color: #176347; font-size: 12px; }
.picker-selection { flex: 0 1 auto; min-height: 42px; max-height: min(148px, 21dvh); overflow: auto; border: 1px solid #dce6e5; border-radius: 6px; background: #fff; }
.picker-selection h3 { margin: 0; padding: 8px 10px 4px; color: #24484a; font-size: 14px; }
.picker-selection ol { margin: 0; padding: 0 10px 5px 32px; }
.picker-selection li { padding: 2px 0; }
.picker-selection li + li { border-top: 1px solid #edf0f2; }
.picker-picked-row { display: flex; gap: 12px; justify-content: space-between; align-items: center; }
.picker-picked-row span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.picker-picked-row .el-button { flex-shrink: 0; }
.picker-selection > p { margin: 0; padding: 4px 10px 8px; }

.paper-queue { border: 1px solid #dfe7ea; border-radius: 8px; background: #fff; overflow: hidden; }
.paper-queue-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 12px; border-bottom: 1px solid #e9eeef; }
.paper-queue-heading h2 { margin: 0; font-size: 15px; color: #273d44; }
.paper-queue-heading span, .queue-empty { color: #536b70; font-size: 13px; }
.paper-queue-content { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 9px; background: #f5f8f8; }
.queue-empty { margin: 8px 4px; line-height: 1.5; }
.paper-queue-row { border: 1px solid #bfcfd1; border-radius: 6px; padding: 10px 12px; background: #fff; }
.paper-queue-row + .paper-queue-row { margin-top: 8px; }
.paper-queue-row.selected { border-color: #4c9c90; background: #f4faf8; }
.queue-card-header { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 4px 12px; margin-bottom: 8px; }
.queue-question-heading { display: flex; align-items: baseline; flex-wrap: wrap; gap: 3px 9px; color: #536b70; font-size: 12px; }
.queue-question-heading strong { font-size: 14px; color: #25414a; }
.queue-question-heading span { white-space: nowrap; }
.queue-actions { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.queue-actions .el-button { margin: 0; font-size: 13px; }
.queue-question { color: #243942; }
.queue-question :deep(.block-text) { margin: 0; font-size: 14px; line-height: 1.6; }
.queue-question :deep(.block-text + .block-text) { margin-top: 6px; }
.queue-question :deep(.preview-option) { grid-template-columns: auto minmax(0, 1fr); margin: 5px 0 0; padding: 5px 8px; }
.queue-question :deep(.question-image) { margin: 7px 0; }
.queue-question :deep(.question-image img) { box-sizing: border-box; }
.queue-question > :deep(.muted) { margin: 6px 0 0; }
.move-target { display: flex; gap: 8px; align-items: center; }
.picker-preview, .paper-item-dialog { max-height: calc(82dvh - 120px); overflow: auto; }
.picker-preview { min-height: 72px; }
.paper-item-dialog { padding-right: 8px; }
.item-error { margin: 0 0 10px; }

@media (max-width: 1000px) {
  .paper-workspace { grid-template-columns: minmax(0, 1fr); gap: var(--paper-gutter); height: auto; }
  .paper-workspace > .paper-divider { display: none; }
  .paper-picker { height: max(490px, calc(100dvh - 190px)); }
  .paper-queue-content { max-height: 50dvh; }
}
@media print {
  .paper-preview-card, .paper-preview-card :deep(.el-card__body), .paper-preview-scroll { height: auto; overflow: visible; }
}
</style>
