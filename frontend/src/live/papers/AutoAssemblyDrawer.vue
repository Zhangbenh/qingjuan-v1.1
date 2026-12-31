<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import BlocksView from "../questions/BlocksView.vue";
import { questionLabels, type QuestionType } from "../questions/types";
import { compareKnowledgeIds } from "../knowledge/ordering";
import { useAutoAssembly } from "./auto-assembly-flow";
import { layoutLessonColumns } from "./lesson-columns";
import { lessonCheckState, pointIdsAfterLessonTick, pointIdsAfterPointCount, pointIdsAfterUnitTick, unitCheckState } from "./lesson-selection";
import { assemblyCatalogLessons, catalogMap, descendantPoints } from "./scope-selection";
import { formatMasteryRate, masteryScopePoints } from "./mastery-allocation";
import type { AutoAssemblyDrawItem, AutoAssemblyPoint } from "./types";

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
const panelWidth = ref(0);
const assemblyPanelWidth = "var(--assembly-panel-width)";
const gradeNames = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"];
function gradeLabel(grade: number) {
  return `${gradeNames[grade] ?? grade}年级`;
}
const drawerSize = computed(() => viewportWidth.value <= 720 ? "100%" : assemblyPanelWidth);
const widePanel = computed(() => panelWidth.value >= 720);
const noticeMeasure = ref<HTMLElement>();
function drawerPanel() { return document.querySelector(".assembly-drawer-panel") as HTMLElement | null; }
function syncSidebarWidth() {
  const shell = document.querySelector(".live-shell");
  const width = shell ? getComputedStyle(shell).getPropertyValue("--live-sidebar-width").trim() : "";
  const sidebar = width || "0px";
  document.documentElement.style.setProperty("--live-sidebar-width", sidebar);
  drawerPanel()?.style.setProperty("--live-sidebar-width", sidebar);
  noticeMeasure.value?.style.setProperty("--live-sidebar-width", sidebar);
}
function syncDrawerChrome() {
  syncSidebarWidth();
  const panel = drawerPanel();
  const body = panel?.querySelector(".el-drawer__body") as HTMLElement | null;
  if (!panel || !body) return;
  panelWidth.value = panel.getBoundingClientRect().width;
  panel.style.setProperty("--assembly-scrollbar-gutter", `${Math.max(0, body.offsetWidth - body.clientWidth)}px`);
  const footer = panel.querySelector(".el-drawer__footer") as HTMLElement | null;
  const notices = panel.querySelector(".assembly-notices") as HTMLElement | null;
  const preview = noticeMeasure.value;
  if (preview && footer) {
    const footerStyle = getComputedStyle(footer);
    preview.style.width = `${footer.clientWidth}px`;
    preview.style.paddingLeft = footerStyle.paddingLeft;
    preview.style.paddingRight = footerStyle.paddingRight;
  }
  const noticeHeight = notices?.getBoundingClientRect().height || preview?.getBoundingClientRect().height || 0;
  panel.style.setProperty("--assembly-bottom-reserve", `${noticeHeight > 0 ? noticeHeight + 8 : 0}px`);
  panel.style.setProperty("--assembly-scrollbar-gutter", `${Math.max(0, body.offsetWidth - body.clientWidth)}px`);
}
function measure() {
  viewportWidth.value = window.innerWidth;
  syncSidebarWidth();
  scheduleDrawerChrome();
}
let shellObserver: MutationObserver | undefined;
onMounted(() => {
  window.addEventListener("resize", measure);
  const shell = document.querySelector(".live-shell");
  if (shell) {
    shellObserver = new MutationObserver(() => measure());
    shellObserver.observe(shell, { attributes: true, attributeFilter: ["style", "class"] });
  }
  syncSidebarWidth();
});
onBeforeUnmount(() => {
  window.removeEventListener("resize", measure);
  shellObserver?.disconnect();
  unbindScrollGuard();
  unlockPageScroll();
});

let lastTouchY = 0;
let scrollGuardBound = false;
let pageScrollLocked = false;
let lockedScrollX = 0;
let lockedScrollY = 0;
let restoringScroll = false;
let nativeScrollIntoView: typeof Element.prototype.scrollIntoView | null = null;
function keepLockedScroll() {
  if (!pageScrollLocked || restoringScroll) return;
  if (window.scrollX !== lockedScrollX || window.scrollY !== lockedScrollY) {
    restoringScroll = true;
    window.scrollTo(lockedScrollX, lockedScrollY);
    restoringScroll = false;
  }
}
function lockPageScroll() {
  if (pageScrollLocked) return;
  pageScrollLocked = true;
  lockedScrollX = window.scrollX;
  lockedScrollY = window.scrollY;
  nativeScrollIntoView = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = function scrollIntoViewWithoutMovingPage(this: Element, arg?: boolean | ScrollIntoViewOptions) {
    if (arg === undefined) nativeScrollIntoView!.call(this);
    else nativeScrollIntoView!.call(this, arg);
    keepLockedScroll();
  };
  window.addEventListener("scroll", keepLockedScroll);
}
function unlockPageScroll() {
  if (!pageScrollLocked) return;
  pageScrollLocked = false;
  window.removeEventListener("scroll", keepLockedScroll);
  if (nativeScrollIntoView) Element.prototype.scrollIntoView = nativeScrollIntoView;
  nativeScrollIntoView = null;
  window.scrollTo(lockedScrollX, lockedScrollY);
}
function scrollableFrom(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return null;
  const panel = document.querySelector(".assembly-drawer-panel");
  const popper = target.closest(".el-popper, .knowledge-options");
  const root = popper ?? (panel?.contains(target) ? panel : null);
  if (!root) return null;
  let node: HTMLElement | null = target;
  while (node && root.contains(node)) {
    const style = window.getComputedStyle(node);
    const overflowY = style.overflowY;
    const marked = node.classList.contains("el-select-dropdown__wrap") || node.classList.contains("el-scrollbar__wrap");
    if ((/(auto|scroll)/.test(overflowY) || marked) && node.scrollHeight > node.clientHeight + 1) return node;
    node = node.parentElement;
  }
  return null;
}
function canScrollFurther(element: HTMLElement, deltaY: number) {
  if (deltaY < 0) return element.scrollTop > 0;
  return element.scrollTop + element.clientHeight < element.scrollHeight - 1;
}
function guardPageScroll(event: WheelEvent | TouchEvent, deltaY: number) {
  if (!props.modelValue) return;
  const target = event.target;
  if (!(target instanceof Node)) return;
  const overlay = document.querySelector(".assembly-drawer-overlay");
  const panel = document.querySelector(".assembly-drawer-panel");
  const inScope = !!(overlay?.contains(target)) || !!(panel?.contains(target)) || !!(target instanceof Element && target.closest(".el-popper, .knowledge-options"));
  if (!inScope) return;
  const scrollable = scrollableFrom(target);
  if (scrollable && canScrollFurther(scrollable, deltaY)) return;
  event.preventDefault();
}
function onWheel(event: WheelEvent) { guardPageScroll(event, event.deltaY); }
function onTouchStart(event: TouchEvent) { lastTouchY = event.touches[0]?.clientY ?? 0; }
function onTouchMove(event: TouchEvent) {
  const current = event.touches[0]?.clientY ?? lastTouchY;
  const deltaY = lastTouchY - current;
  lastTouchY = current;
  guardPageScroll(event, deltaY);
}
function onScrollKey(event: KeyboardEvent) {
  if (!props.modelValue) return;
  const keyDelta = event.key === "ArrowDown" || event.key === "PageDown" || event.key === "End" || event.key === " " ? 1
    : event.key === "ArrowUp" || event.key === "PageUp" || event.key === "Home" ? -1
    : 0;
  if (!keyDelta) return;
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  if (target.closest("input, textarea, select, [contenteditable='true']")) return;
  if (event.key === " " && target.closest("button, a, [role='button'], [role='checkbox'], [role='option']")) return;
  const overlay = document.querySelector(".assembly-drawer-overlay");
  const panel = document.querySelector(".assembly-drawer-panel");
  const inScope = !!(overlay?.contains(target)) || !!(panel?.contains(target)) || !!target.closest(".el-popper, .knowledge-options");
  if (!inScope) return;
  const scrollable = scrollableFrom(target);
  if (scrollable && canScrollFurther(scrollable, keyDelta)) return;
  event.preventDefault();
  keepLockedScroll();
}
function bindScrollGuard() {
  if (scrollGuardBound) return;
  scrollGuardBound = true;
  document.addEventListener("wheel", onWheel, { passive: false, capture: true });
  document.addEventListener("touchstart", onTouchStart, { passive: true, capture: true });
  document.addEventListener("touchmove", onTouchMove, { passive: false, capture: true });
  document.addEventListener("keydown", onScrollKey, true);
}
function unbindScrollGuard() {
  if (!scrollGuardBound) return;
  scrollGuardBound = false;
  document.removeEventListener("wheel", onWheel, true);
  document.removeEventListener("touchstart", onTouchStart, true);
  document.removeEventListener("touchmove", onTouchMove, true);
  document.removeEventListener("keydown", onScrollKey, true);
}

watch(() => props.modelValue, (open) => {
  if (open) {
    void flow.openDrawer();
    bindScrollGuard();
    lockPageScroll();
  } else {
    unbindScrollGuard();
    unlockPageScroll();
    if (flow.open.value) flow.close();
  }
}, { immediate: true });
watch(flow.open, (open) => emit("update:modelValue", open));
watch(() => props.excludeIds.join(), () => {
  if (flow.open.value && flow.step.value === "settings" && flow.selectedPointIds.value.length) void flow.refreshScope();
});

function close() { flow.close(); }
function add() {
  const scrollX = window.scrollX;
  const scrollY = window.scrollY;
  emit("add", flow.drawn.value, flow.scoreEach.value);
  flow.close();
  const restore = () => {
    if (window.scrollX !== scrollX || window.scrollY !== scrollY) window.scrollTo(scrollX, scrollY);
  };
  requestAnimationFrame(() => requestAnimationFrame(restore));
}
type LessonGroup = { lessonId: string; lessonName: string; unitId: string; unitName: string; bookId: string; bookName: string; points: AutoAssemblyPoint[] };
const nodes = computed(() => catalogMap(flow.catalog.value));
function catalogPoint(pointId: string, lesson: { lessonId: string; lessonName: string; unitId: string; unitName: string; bookId: string; bookName: string }): AutoAssemblyPoint {
  const point = nodes.value.get(pointId);
  return {
    pointId,
    pointName: point?.name ?? pointId,
    lessonId: lesson.lessonId,
    lessonName: lesson.lessonName,
    unitId: lesson.unitId,
    unitName: lesson.unitName,
    bookId: lesson.bookId,
    bookName: lesson.bookName,
    usableCount: flow.scopePoints.value.find((row) => row.pointId === pointId)?.usableCount ?? usableByPoint.value[pointId] ?? 0,
  };
}
const usableByPoint = ref<Record<string, number>>({});
watch(() => flow.scopePoints.value, (points) => {
  const nextUsable = { ...usableByPoint.value };
  for (const point of points) nextUsable[point.pointId] = point.usableCount;
  usableByPoint.value = nextUsable;
}, { immediate: true });
const groupedLessons = computed(() => assemblyCatalogLessons(flow.catalog.value, props.subject, props.gradeLevel).map((lesson) => ({
  lessonId: lesson.lessonId,
  lessonName: lesson.lessonName,
  unitId: lesson.unitId,
  unitName: lesson.unitName,
  bookId: lesson.bookId,
  bookName: lesson.bookName,
  points: lesson.pointIds.map((pointId) => catalogPoint(pointId, lesson)),
})));
const expandedLessons = ref(new Set<string>());
watch(() => groupedLessons.value.map((group) => group.lessonId).join(), () => {
  const ids = new Set(groupedLessons.value.map((group) => group.lessonId));
  expandedLessons.value = new Set([...expandedLessons.value].filter((id) => ids.has(id)));
});
watch(() => props.modelValue, (open) => {
  if (!open) usableByPoint.value = {};
});
function lessonPointIds(lessonId: string) {
  return descendantPoints(lessonId, nodes.value, true).map((point) => point.id);
}
function unitPointIds(unitId: string) {
  return descendantPoints(unitId, nodes.value, true).map((point) => point.id);
}
function checkedPointIds() {
  return flow.mode.value === "mastery" ? flow.masteryScopeIds.value : flow.pointIds.value;
}
function lessonCheck(lessonId: string) {
  return lessonCheckState(lessonPointIds(lessonId), checkedPointIds());
}
function unitCheck(unitId: string) {
  return unitCheckState(groupedLessons.value.filter((lesson) => lesson.unitId === unitId).map((lesson) => lessonCheck(lesson.lessonId)));
}
async function ensurePointUsable(pointIds: readonly string[]) {
  if (!pointIds.some((id) => usableByPoint.value[id] == null)) return true;
  try {
    usableByPoint.value = { ...usableByPoint.value, ...(await flow.readPointUsable([...pointIds])) };
    return true;
  } catch {
    return false;
  }
}
async function setLessonChecked(lesson: LessonGroup, checked: boolean) {
  const pointIds = lessonPointIds(lesson.lessonId);
  if (!checked) {
    flow.setPointIds(pointIdsAfterLessonTick(checkedPointIds(), pointIds, false, usableByPoint.value));
    return;
  }
  if (!(await ensurePointUsable(pointIds))) return;
  const usable = flow.mode.value === "mastery" ? flow.masteryUsable() : usableByPoint.value;
  const allowed = flow.mode.value === "mastery" ? masteryScopePoints(pointIds, flow.masteryBands(), usable) : pointIds;
  const next = pointIdsAfterLessonTick(checkedPointIds(), allowed, true, usable)
    .sort((left, right) => compareKnowledgeIds(left, right, nodes.value));
  flow.setPointIds(next);
}
function setUnitChecked(unitId: string, checked: boolean) {
  const pointIds = unitPointIds(unitId);
  const current = checkedPointIds();
  const allowed = flow.mode.value === "mastery" && checked
    ? masteryScopePoints(pointIds, flow.masteryBands(), flow.masteryUsable())
    : pointIds;
  const next = pointIdsAfterUnitTick(current, checked ? allowed : pointIds, checked)
    .sort((left, right) => compareKnowledgeIds(left, right, nodes.value));
  flow.setPointIds(next);
}
function toggleUnit(unitId: string) {
  setUnitChecked(unitId, unitCheck(unitId) !== "checked");
}
function toggleLessonCheck(lesson: LessonGroup) {
  void setLessonChecked(lesson, lessonCheck(lesson.lessonId) !== "checked");
}
function fullLesson(lessonId: string) {
  return groupedLessons.value.find((lesson) => lesson.lessonId === lessonId) ?? { points: [] as { pointId: string; usableCount: number }[] };
}
function lessonUsable(group: { points: { pointId: string; usableCount: number }[] }) {
  return group.points.reduce((sum, point) => sum + point.usableCount, 0);
}
function lessonHasUsable(group: { points: { pointId: string }[] }) {
  return group.points.some((point) => usableByPoint.value[point.pointId] != null || flow.scopePoints.value.some((row) => row.pointId === point.pointId));
}
function pointCounted(pointId: string) {
  return usableByPoint.value[pointId] != null || flow.scopePoints.value.some((row) => row.pointId === pointId);
}
function pointSelected(pointId: string) {
  return flow.pointIds.value.includes(pointId);
}
function pointCountValue(pointId: string) {
  return pointSelected(pointId) ? (flow.pointCounts.value[pointId] ?? 0) : 0;
}
let totalEdited = false;
function commitTotalEdit(event: FocusEvent) {
  if (!totalEdited || flow.mode.value === "mastery") return;
  const input = event.target;
  if (!(input instanceof HTMLInputElement)) return;
  totalEdited = false;
  const value = Number(input.value);
  flow.setTotalCount(Number.isFinite(value) ? value : 0);
}
async function changePointCount(pointId: string, value: number | undefined) {
  const next = value ?? 0;
  if (flow.mode.value !== "mastery") {
    flow.setPointCount(pointId, next);
    return;
  }
  const selected = pointIdsAfterPointCount(flow.pointIds.value, pointId, next);
  if (selected.length !== flow.pointIds.value.length) {
    await flow.includePoint(pointId);
  }
  if (pointSelected(pointId)) flow.setPointCount(pointId, next);
}
function pointMax(point: { pointId: string; usableCount: number }) {
  if (!pointCounted(point.pointId)) return 999;
  return point.usableCount;
}
async function toggleLesson(lessonId: string) {
  const next = new Set(expandedLessons.value);
  if (!next.delete(lessonId)) {
    next.add(lessonId);
    await ensurePointUsable(lessonPointIds(lessonId));
  }
  expandedLessons.value = next;
}
const listedBookIds = computed(() => new Set(groupedLessons.value.map((lesson) => lesson.bookId)));
const multiBook = computed(() => listedBookIds.value.size > 1);
const unitColumns = computed(() => {
  const units: { key: string; unitId: string; bookName: string; unitName: string; lessons: LessonGroup[] }[] = [];
  for (const lesson of groupedLessons.value) {
    const key = `${lesson.bookId}:${lesson.unitId}`;
    const last = units[units.length - 1];
    if (!last || last.key !== key) units.push({ key, unitId: lesson.unitId, bookName: lesson.bookName, unitName: lesson.unitName, lessons: [lesson] });
    else last.lessons.push(lesson);
  }
  return units.map((unit) => ({
    key: unit.key,
    unitId: unit.unitId,
    bookName: unit.bookName,
    unitName: unit.unitName,
    ...layoutLessonColumns(unit.lessons, expandedLessons.value),
  }));
});
const previewGroups = computed(() => {
  const groups: { key: string; bookName: string; unitName: string; items: { item: AutoAssemblyDrawItem; number: number }[] }[] = [];
  flow.drawn.value.forEach((item, index) => {
    const point = flow.scopePoints.value.find((row) => row.pointId === item.pointId);
    const bookName = point?.bookName ?? "";
    const unitName = point?.unitName ?? item.unitName;
    const unitKey = `${point?.bookId ?? ""}:${point?.unitId ?? item.unitId}`;
    const last = groups[groups.length - 1];
    if (!last || last.key !== unitKey) groups.push({ key: unitKey, bookName, unitName, items: [] });
    groups[groups.length - 1]!.items.push({ item, number: index + 1 });
  });
  return groups;
});
function shortOptions(item: AutoAssemblyDrawItem) {
  return item.options.length > 1 && item.options.every((option) => option.content.length > 0 && option.content.every((block) => block.type === "text" && Array.from(block.text.trim()).length <= 36));
}
function isCorrect(item: AutoAssemblyDrawItem, optionId: string) {
  const answer = item.referenceAnswer;
  if (item.questionType === "multiple" && Array.isArray(answer)) return answer.includes(optionId);
  return answer === optionId;
}
function answerText(item: AutoAssemblyDrawItem) {
  const answer = item.referenceAnswer;
  if (item.questionType === "judge") return answer === "true" ? "正确" : "错误";
  if (Array.isArray(answer)) return item.questionType === "blank" ? answer.map((value, index) => `第${index + 1}空：${value || "（留空）"}`).join("；") : answer.join("、");
  return answer || "（留空）";
}
const drawDisabled = computed(() => props.disabled || flow.drawing.value || !!flow.drawBlockReason.value);
const settingsNoticeVisible = computed(() => !!(flow.error.value || flow.notice.value || flow.clampHint.value || flow.allocationHint.value || flow.bucketNotice.value));
function masteryRateText(pointId: string) {
  if (flow.mode.value !== "mastery") return "";
  const info = flow.masteryByPoint.value[pointId];
  if (!info) return flow.masteryLoading.value ? "读取中" : "";
  return formatMasteryRate(info);
}
const footerReason = computed(() => {
  if (flow.step.value !== "settings" || !drawDisabled.value || !flow.drawBlockReason.value) return "";
  if (flow.loading.value && !flow.hasDisplayedScope.value) return "";
  if (flow.drawBlockReason.value === flow.error.value || flow.drawBlockReason.value === flow.notice.value || flow.drawBlockReason.value === flow.clampHint.value) return "";
  return flow.drawBlockReason.value;
});
const reserveNotice = computed(() => {
  if (flow.step.value !== "settings") return "";
  const current = [flow.error.value, flow.notice.value, flow.clampHint.value, flow.allocationHint.value, flow.bucketNotice.value].filter(Boolean).join(" ");
  if (current) return current;
  const eligible = flow.scopePoints.value.filter((point) => point.usableCount > 0).length;
  if (eligible > 1 && (flow.totalCount.value ?? 0) >= eligible) return `1个知识点未分到，至少需要${eligible}道`;
  return "";
});
function scheduleDrawerChrome() {
  void nextTick(() => {
    syncDrawerChrome();
    requestAnimationFrame(syncDrawerChrome);
    window.setTimeout(syncDrawerChrome, 360);
  });
}
watch(
  [() => props.modelValue, () => flow.step.value, reserveNotice, settingsNoticeVisible, () => flow.scopePoints.value.length, expandedLessons, viewportWidth],
  () => { scheduleDrawerChrome(); },
);
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    title="自动组卷"
    :size="drawerSize"
    append-to-body
    :close-on-click-modal="false"
    :lock-scroll="false"
    aria-label="自动组卷"
    class="assembly-drawer-panel"
    modal-class="assembly-drawer-overlay"
    @close="close"
  >
    <div class="assembly-drawer">
      <ol class="assembly-steps" aria-label="自动组卷步骤">
        <li :class="{ current: flow.step.value === 'settings', done: flow.step.value === 'preview' }" :aria-current="flow.step.value === 'settings' ? 'step' : undefined">
          <button type="button" :disabled="flow.step.value !== 'preview' || flow.drawing.value" aria-label="返回设置" @click="flow.backToSettings">
            <span class="step-index">1</span>设置
          </button>
        </li>
        <li :class="{ current: flow.step.value === 'preview', done: flow.step.value === 'settings' && flow.canReturnToPreview.value }" :aria-current="flow.step.value === 'preview' ? 'step' : undefined">
          <button type="button" :disabled="flow.step.value !== 'settings' || !flow.canReturnToPreview.value" aria-label="查看预览" @click="flow.showPreview">
            <span class="step-index">2</span>预览
          </button>
        </li>
      </ol>
      <el-alert v-if="flow.catalogError.value" class="assembly-alert" :title="flow.catalogError.value" type="error" :closable="false" role="alert">
        <el-button link type="primary" @click="flow.loadCatalog">重试读取教材目录</el-button>
      </el-alert>
      <section v-if="flow.step.value === 'settings'" class="assembly-body" aria-label="自动组卷设置">
        <p v-if="!flow.catalogError.value && gradeLevel && !flow.books.value.length" class="muted">题库里还没有{{ gradeLabel(gradeLevel) }}的册书</p>
        <p v-else-if="!flow.catalogError.value && !flow.books.value.length" class="muted">暂无本学科教材目录，请先维护知识目录后再自动组卷。</p>
        <el-form v-else label-position="top" @submit.prevent>
          <div class="assembly-settings-fields">
            <el-form-item label="题目数量">
              <div class="total-count-field" @input="totalEdited = true" @focusout="commitTotalEdit">
                <el-input-number
                  :model-value="flow.totalCount.value ?? 0"
                  aria-label="自动组卷题目数量"
                  :min="0"
                  :max="999"
                  :value-on-clear="0"
                  :disabled="disabled"
                  @change="(value: number | undefined) => { totalEdited = false; flow.setTotalCount(value ?? 0); }"
                />
                <el-tooltip
                  v-if="flow.mode.value !== 'mastery'"
                  :content="flow.totalFixed.value ? '点击改回自动合计' : '题数等于各知识点之和，修改题目数量后变为已定'"
                  placement="top"
                >
                  <span class="count-mode-tip">
                    <button
                      type="button"
                      class="count-mode-tag"
                      :class="{ fixed: flow.totalFixed.value }"
                      :aria-label="flow.totalFixed.value ? '题目数量已定，点击改为自动合计' : '题目数量自动合计'"
                      :disabled="disabled || !flow.totalFixed.value"
                      @click="flow.releaseTotalFixed()"
                    >{{ flow.totalModeLabel.value }}</button>
                  </span>
                </el-tooltip>
              </div>
            </el-form-item>
            <el-form-item label="每题分值">
              <el-input v-model="flow.scoreEach.value" aria-label="自动组卷每题分值" :disabled="disabled" />
            </el-form-item>
          </div>
          <div class="assembly-mode-fields">
            <el-radio-group :model-value="flow.mode.value" aria-label="组卷方式" :disabled="disabled" @update:model-value="(value: string | number | boolean | undefined) => flow.setMode(value === 'mastery' ? 'mastery' : 'random')">
              <el-radio-button value="random">随机组卷</el-radio-button>
              <el-radio-button value="mastery">按掌握情况组卷</el-radio-button>
            </el-radio-group>
          </div>
          <div v-if="flow.mode.value === 'mastery'" class="assembly-mastery-fields">
            <el-radio-group :model-value="flow.masteryScope.value" aria-label="掌握情况范围" :disabled="disabled" @update:model-value="(value: string | number | boolean | undefined) => flow.setMasteryScope(value === 'class' ? 'class' : 'grade')">
              <el-radio-button value="grade">按年级</el-radio-button>
              <el-radio-button value="class">按班级</el-radio-button>
            </el-radio-group>
            <el-select
              v-if="flow.masteryScope.value === 'class'"
              :model-value="flow.masteryClassId.value"
              aria-label="掌握情况班级"
              placeholder="选择班级"
              :disabled="disabled || !flow.masteryClasses.value.length"
              @update:model-value="(value: string) => flow.setMasteryClass(value)"
            >
              <el-option v-for="item in flow.masteryClasses.value" :key="item.id" :value="item.id" :label="item.schoolYear + ' ' + item.name" />
            </el-select>
            <p v-if="flow.masteryScope.value === 'class' && !flow.masteryClasses.value.length" class="muted">没有可统计的本年级班级。</p>
            <div class="assembly-settings-fields mastery-count-fields">
              <el-form-item label="薄弱">
                <el-input-number :model-value="flow.bucketWanted.value.weak" aria-label="薄弱题量" :min="0" :max="999" :value-on-clear="0" :disabled="disabled" @change="(value: number | undefined) => flow.setBucketCount('weak', value ?? 0)" />
                <p class="muted mastery-bucket-hint">{{ flow.bucketHints.value.weak }}</p>
              </el-form-item>
              <el-form-item label="巩固">
                <el-input-number :model-value="flow.bucketWanted.value.consolidate" aria-label="巩固题量" :min="0" :max="999" :value-on-clear="0" :disabled="disabled" @change="(value: number | undefined) => flow.setBucketCount('consolidate', value ?? 0)" />
                <p class="muted mastery-bucket-hint">{{ flow.bucketHints.value.consolidate }}</p>
              </el-form-item>
              <el-form-item label="还没考过">
                <el-input-number :model-value="flow.bucketWanted.value.untested" aria-label="还没考过题量" :min="0" :max="999" :value-on-clear="0" :disabled="disabled" @change="(value: number | undefined) => flow.setBucketCount('untested', value ?? 0)" />
                <p class="muted mastery-bucket-hint">{{ flow.bucketHints.value.untested }}</p>
              </el-form-item>
            </div>
          </div>
        </el-form>
        <p v-if="flow.loading.value && !flow.hasDisplayedScope.value && !groupedLessons.length" role="status">正在统计可用题目…</p>
        <p v-else-if="!flow.catalogError.value && !groupedLessons.length && flow.books.value.length" class="muted">请先勾选出题范围。</p>
        <p v-else-if="flow.scopeFailed.value && !groupedLessons.length" class="muted">当前勾选的可用题数尚未统计成功。</p>
        <p v-else-if="flow.hasDisplayedScope.value" class="assembly-summary" role="status">{{ flow.summaryLine.value }}</p>
        <p v-else-if="!flow.selectedPointIds.value.length && groupedLessons.length" class="muted">请先勾选出题范围。</p>
        <div v-if="groupedLessons.length && flow.mode.value !== 'mastery'" class="assembly-count-toolbar">
          <el-tooltip content="清除所有知识点的已定，按当前题目数量重新分配" placement="top">
            <span class="count-mode-tip">
              <el-button link type="primary" :disabled="disabled || !flow.selectedPointIds.value.length" @click="flow.redistributeAll()">全部重新分配</el-button>
            </span>
          </el-tooltip>
        </div>
        <div v-if="groupedLessons.length" class="lesson-counts">
          <section v-for="unit in unitColumns" :key="unit.key" class="lesson-unit">
            <div class="lesson-unit-head">
              <el-checkbox
                class="lesson-check"
                :model-value="unitCheck(unit.unitId) === 'checked'"
                :indeterminate="unitCheck(unit.unitId) === 'partial'"
                :disabled="disabled"
                :aria-label="(multiBook ? unit.bookName + ' · ' : '') + unit.unitName"
                @click.stop
                @change="() => toggleUnit(unit.unitId)"
              />
              <h3>{{ multiBook ? unit.bookName + ' · ' : '' }}{{ unit.unitName }}</h3>
            </div>
            <div class="lesson-columns">
              <div v-for="side in (['left', 'right'] as const)" :key="side" class="lesson-column">
                <template v-for="item in unit[side]" :key="item.kind + item.lesson.lessonId">
                  <div v-if="item.kind === 'lesson'" class="lesson-scope-row">
                    <el-checkbox
                      class="lesson-check"
                      :model-value="lessonCheck(item.lesson.lessonId) === 'checked'"
                      :disabled="disabled"
                      :aria-label="item.lesson.lessonName"
                      @click.stop
                      @change="() => toggleLessonCheck(item.lesson)"
                    />
                    <button
                      type="button"
                      class="lesson-expand"
                      :aria-expanded="expandedLessons.has(item.lesson.lessonId)"
                      :aria-controls="'lesson-points-' + item.lesson.lessonId"
                      :aria-label="(expandedLessons.has(item.lesson.lessonId) ? '收起' : '展开') + item.lesson.lessonName"
                      @click="toggleLesson(item.lesson.lessonId)"
                    >
                      <span class="lesson-caret" aria-hidden="true">{{ expandedLessons.has(item.lesson.lessonId) ? "˅" : "›" }}</span>
                    </button>
                    <span class="lesson-name">{{ item.lesson.lessonName }}</span>
                    <span v-if="lessonHasUsable(fullLesson(item.lesson.lessonId))" class="lesson-usable">可用 {{ lessonUsable(fullLesson(item.lesson.lessonId)) }} 道</span>
                    <span v-else class="lesson-usable"></span>
                  </div>
                  <div v-else :id="'lesson-points-' + item.lesson.lessonId" class="lesson-points">
                    <div v-for="point in item.lesson.points" :key="point.pointId" class="point-count-row lesson-count-row" :class="{ empty: pointCounted(point.pointId) && point.usableCount <= 0, mastery: flow.mode.value === 'mastery' }">
                      <span class="point-name">{{ point.pointName }}</span>
                      <span v-if="flow.mode.value === 'mastery'" class="point-rate" :class="flow.masteryByPoint.value[point.pointId]?.band">{{ masteryRateText(point.pointId) }}</span>
                      <span v-if="pointCounted(point.pointId) && point.usableCount <= 0" class="point-empty">暂无题目</span>
                      <template v-else>
                        <span class="point-usable lesson-usable">可用 {{ pointCounted(point.pointId) ? point.usableCount : "…" }} 道</span>
                        <div class="point-count-controls">
                          <span v-if="flow.mode.value !== 'mastery'" class="count-mode-slot">
                            <el-tooltip v-if="flow.isPointFixed(point.pointId)" content="点击取消已定，改回自动分配" placement="top">
                              <span class="count-mode-tip">
                                <button
                                  type="button"
                                  class="count-mode-tag fixed"
                                  :aria-label="'取消' + point.pointName + '的已定'"
                                  :disabled="disabled"
                                  @click="flow.releasePointFixed(point.pointId)"
                                >已定</button>
                              </span>
                            </el-tooltip>
                          </span>
                          <el-input-number
                            :model-value="pointCountValue(point.pointId)"
                            :aria-label="point.pointName + '题数'"
                            :min="flow.locked.value.size ? Math.max(0, [...flow.locked.value].filter((id) => flow.drawn.value.find((row) => row.questionId === id)?.pointId === point.pointId).length) : 0"
                            :max="pointMax(point)"
                            :value-on-clear="0"
                            :disabled="disabled"
                            @change="(value: number | undefined) => changePointCount(point.pointId, value)"
                          />
                        </div>
                      </template>
                    </div>
                  </div>
                </template>
              </div>
            </div>
          </section>
        </div>
      </section>

      <section v-else class="assembly-body" aria-label="自动组卷预览">
        <el-alert v-if="flow.error.value" class="assembly-alert" :title="flow.error.value" type="error" :closable="false" role="alert" />
        <p v-if="flow.drawing.value" role="status">正在抽题…</p>
        <p v-else-if="!flow.drawn.value.length" class="muted">还没有抽出题目。</p>
        <section v-for="group in previewGroups" :key="group.key" class="preview-group">
          <h2>{{ multiBook ? group.bookName + ' · ' : '' }}{{ group.unitName }}（{{ group.items.length }}题）</h2>
          <article v-for="entry in group.items" :key="entry.item.questionId" class="preview-row">
            <header>
              <span class="preview-number">{{ entry.number }}</span>
              <div class="preview-scope-block">
                <p class="preview-scope">
                  <span class="preview-unit">{{ entry.item.unitName }}</span><span class="preview-scope-sep"> · </span><strong class="preview-lesson">{{ entry.item.lessonName }}</strong>
                </p>
                <p class="preview-point">知识点 · {{ entry.item.pointName }}</p>
              </div>
              <span class="preview-meta">{{ entry.item.questionType ? questionLabels[entry.item.questionType as QuestionType] : "题型待确定" }}</span>
              <span v-if="entry.item.recentlyUsed" class="preview-meta">最近用过 ·《{{ entry.item.recentlyUsed.paperTitle }}》</span>
            </header>
            <BlocksView :blocks="entry.item.stem" lazy-images />
            <div class="preview-options" :class="{ short: widePanel && shortOptions(entry.item) }">
              <div v-for="option in entry.item.options" :key="option.id" class="preview-option" :class="{ correct: isCorrect(entry.item, option.id) }">
                <strong>{{ option.id }}.</strong>
                <BlocksView :blocks="option.content" lazy-images />
                <span v-if="isCorrect(entry.item, option.id)" class="correct-mark">正确答案</span>
              </div>
            </div>
            <p v-if="entry.item.questionType === 'judge'" class="muted">判断题</p>
            <p v-if="entry.item.questionType === 'blank'" class="muted">共 {{ entry.item.blankCount }} 个空位</p>
            <section class="reference-panel">
              <h3>参考答案</h3>
              <p>{{ answerText(entry.item) }}</p>
              <template v-if="entry.item.explanation?.trim()">
                <h3>解题解析</h3>
                <p>{{ entry.item.explanation }}</p>
              </template>
            </section>
            <div class="preview-actions">
              <el-button class="preview-lock" :class="{ 'is-locked': flow.locked.value.has(entry.item.questionId) }" :aria-pressed="flow.locked.value.has(entry.item.questionId)" :aria-label="(flow.locked.value.has(entry.item.questionId) ? '取消锁定' : '锁定') + (entry.item.stemPreview || '图片题干')" @click="flow.toggleLock(entry.item.questionId)">
                {{ flow.locked.value.has(entry.item.questionId) ? "取消锁定" : "锁定" }}
              </el-button>
              <el-button :disabled="flow.locked.value.has(entry.item.questionId) || flow.drawing.value" :aria-label="'更换' + (entry.item.stemPreview || '图片题干')" @click="flow.swap(entry.item)">更换这题</el-button>
            </div>
          </article>
        </section>
      </section>
    </div>
    <template #footer>
      <div class="assembly-footer" :class="{ settings: flow.step.value === 'settings' }">
        <div v-if="flow.step.value === 'settings' && settingsNoticeVisible" class="assembly-notices">
          <el-alert v-if="flow.error.value" class="assembly-alert" :title="flow.error.value" type="error" :closable="false" role="alert">
            <el-button v-if="flow.scopeFailed.value" link type="primary" @click="flow.retryScope">重试</el-button>
          </el-alert>
          <el-alert v-if="flow.notice.value" class="assembly-alert" :title="flow.notice.value" type="warning" :closable="false" role="status" />
          <el-alert v-if="flow.clampHint.value" class="assembly-alert" :title="flow.clampHint.value" type="warning" :closable="false" role="status" />
          <el-alert v-if="flow.allocationHint.value" class="assembly-alert" :title="flow.allocationHint.value" type="warning" :closable="false" role="status" />
          <el-alert v-if="flow.bucketNotice.value" class="assembly-alert" :title="flow.bucketNotice.value" type="warning" :closable="false" role="status" />
        </div>
        <p v-if="footerReason" class="draw-block-reason" role="status">{{ footerReason }}</p>
        <el-button v-if="flow.step.value === 'settings'" type="primary" :disabled="drawDisabled" :loading="flow.drawing.value" @click="flow.startDraw">
          {{ flow.loading.value && !flow.hasDisplayedScope.value ? "正在统计可用题目…" : "开始抽题" }}
        </el-button>
        <template v-else>
          <el-button :disabled="flow.drawing.value" @click="flow.redraw">重抽未锁定题</el-button>
          <el-button type="primary" :disabled="!flow.drawn.value.length || flow.drawing.value" @click="add">加入试卷</el-button>
        </template>
      </div>
    </template>
  </el-drawer>
  <Teleport to="body">
    <div v-if="modelValue && reserveNotice" ref="noticeMeasure" class="assembly-notice-measure" :style="{ width: drawerSize }" aria-hidden="true">
      <el-alert class="assembly-alert" :title="reserveNotice" type="warning" :closable="false" />
    </div>
  </Teleport>
</template>

<style scoped>
.assembly-drawer { display: flex; flex-direction: column; gap: 12px; min-width: 0; flex: 0 0 auto; container-type: inline-size; container-name: assembly-drawer; }
.assembly-drawer > *,
.assembly-notices,
.assembly-alert { flex: 0 0 auto; }
.assembly-notices { display: flex; flex-direction: column; gap: 8px; }
.assembly-alert { overflow: visible; align-items: flex-start; height: auto; padding: 6px 10px; }
.assembly-alert :deep(.el-alert__content),
.assembly-alert :deep(.el-alert__title) { overflow: visible; white-space: normal; line-height: 1.45; }
.assembly-body { min-width: 0; }
.assembly-steps { display: flex; gap: 12px; margin: 0; padding: 0; list-style: none; color: #536b70; }
.assembly-steps li { display: flex; }
.assembly-steps button { display: flex; align-items: center; gap: 6px; min-height: 32px; margin: 0; padding: 4px 8px; border: 0; border-radius: 999px; background: transparent; color: #536b70; font: inherit; cursor: default; }
.assembly-steps button:not(:disabled) { cursor: pointer; }
.assembly-steps button:not(:disabled):hover { background: #e7f4ef; color: #176347; }
.assembly-steps button:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.assembly-steps li.current button { background: #0f766e; color: #fff; font-weight: 700; }
.assembly-steps li.done button:not(:disabled) { background: #e7f4ef; color: #176347; }
.step-index { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 50%; background: #dce7e8; color: #31555c; font-size: 12px; }
.assembly-steps li.current .step-index { background: #fff; color: #0f766e; }
.assembly-steps li.done button:not(:disabled) .step-index { background: #176347; color: #fff; }
.assembly-settings-fields { display: flex; flex-wrap: nowrap; gap: 8px 32px; align-items: flex-start; }
.assembly-settings-fields :deep(.el-form-item) { margin-bottom: 12px; }
.total-count-field { display: flex; align-items: center; gap: 8px; min-width: 0; }
.count-mode-tag { display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; min-height: 22px; margin: 0; padding: 0 8px; border: 1px solid #b7cdc8; border-radius: 999px; background: #f3f8f6; color: #0f766e; font: inherit; font-size: 12px; line-height: 1; white-space: nowrap; cursor: default; }
.count-mode-tag.fixed { border-color: #0f766e; background: #e7f4ef; cursor: pointer; }
.count-mode-tag:disabled { cursor: default; }
.count-mode-tip { display: inline-flex; align-items: center; justify-content: center; max-width: 100%; }
.count-mode-tip:has(.count-mode-tag.fixed:not(:disabled)) { cursor: pointer; }
.count-mode-tag:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.assembly-count-toolbar { display: flex; justify-content: flex-end; margin: 0 0 4px; }
.assembly-count-toolbar :deep(.el-button) { padding: 0; height: auto; font-size: 13px; }
.point-count-controls { display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 190px; flex-shrink: 0; flex-wrap: nowrap; }
.count-mode-slot { flex: 0 0 52px; width: 52px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; white-space: nowrap; }
.point-count-controls :deep(.el-input-number) { flex: 0 0 132px; flex-shrink: 0; }
.assembly-mode-fields, .assembly-mastery-fields { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; margin: 0 0 12px; }
.assembly-mastery-fields :deep(.el-select) { width: min(280px, 100%); }
.mastery-count-fields { flex-wrap: wrap; }
.mastery-count-fields :deep(.el-form-item) { flex: 1 1 180px; max-width: 100%; }
.mastery-count-fields :deep(.el-form-item__content) { display: flex; flex-direction: column; align-items: flex-start; }
.mastery-bucket-hint { margin: 6px 0 0; max-width: 240px; font-size: 12px; line-height: 1.45; }
.point-rate { color: #536b70; font-size: 13px; white-space: nowrap; }
.point-rate.weak { color: #8a5a12; }
.point-rate.consolidate { color: #0f766e; }
.lesson-counts { display: flex; flex-direction: column; gap: 12px; }
.lesson-unit { min-width: 0; }
.lesson-unit-head { display: flex; align-items: center; gap: 4px; margin: 0 0 8px; }
.lesson-unit h3 { margin: 0; font-size: 14px; }
.lesson-columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; align-items: start; }
@container assembly-drawer (max-width: 710px) {
  .lesson-columns { grid-template-columns: minmax(0, 1fr); }
}
.lesson-column { display: flex; flex-direction: column; min-width: 0; }
.lesson-scope-row { display: grid; grid-template-columns: auto 14px minmax(0, 1fr) auto; gap: 4px; align-items: center; width: 100%; margin: 0; padding: 4px 0; }
.lesson-check { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; margin: 0; }
.lesson-check :deep(.el-checkbox__label) { display: none; padding: 0; }
.lesson-expand { display: inline-flex; align-items: center; justify-content: center; width: 14px; margin: 0; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; cursor: pointer; }
.lesson-expand:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.lesson-caret { color: #536b70; font-size: 14px; line-height: 1; }
.lesson-name { min-width: 0; overflow-wrap: break-word; word-break: keep-all; }
.lesson-usable { color: #536b70; font-size: 13px; text-align: right; white-space: nowrap; }
.lesson-points { display: flex; flex-direction: column; gap: 4px; margin: 2px 0 6px 6px; padding: 0 0 0 8px; border-left: 2px solid #d5e4e1; }
.point-count-row, .lesson-count-row { display: grid; grid-template-columns: minmax(0, 1fr) 88px minmax(196px, auto); gap: 8px; align-items: center; }
.point-count-row.mastery { grid-template-columns: minmax(0, 1fr) auto 88px 132px; }
.point-count-row.empty { grid-template-columns: minmax(0, 1fr) auto; }
.point-count-row.mastery.empty { grid-template-columns: minmax(0, 1fr) auto auto; }
.point-name { min-width: 0; overflow-wrap: break-word; word-break: keep-all; }
.point-usable { color: #536b70; font-size: 13px; text-align: right; }
.point-empty { color: #8a5a12; font-size: 13px; }
.point-count-row :deep(.el-input-number) { width: 132px; max-width: 100%; }
.preview-group { min-width: 0; margin-bottom: 14px; }
.preview-group h2 { margin: 0 0 8px; color: #174940; font-size: 15px; font-weight: 650; line-height: 1.4; overflow-wrap: anywhere; }
.preview-row { border: 1px solid #dce7e8; border-radius: 7px; padding: 10px; margin-bottom: 10px; min-width: 0; }
.preview-row header { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; min-width: 0; }
.preview-number { flex: 0 0 auto; color: #075d53; font-size: 16px; font-weight: 700; line-height: 1.45; }
.preview-scope-block { flex: 1 1 12em; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.preview-scope { margin: 0; padding: 8px 10px; border-radius: 6px; background: #e7f4ef; color: #0f766e; font-size: 16px; line-height: 1.45; overflow-wrap: anywhere; }
.preview-unit { font-weight: 600; color: #0f766e; }
.preview-scope-sep { font-weight: 600; color: #0f766e; }
.preview-lesson { font-weight: 700; color: #075d53; }
.preview-point { margin: 0; padding: 0 10px; color: #0f766e; font-size: 15px; font-weight: 650; line-height: 1.45; overflow-wrap: anywhere; }
.preview-meta { color: #536b70; font-size: 12px; font-weight: 400; }
.preview-options { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.preview-option { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; gap: 8px; border: 1px solid #e2e9eb; border-radius: 6px; padding: 6px 8px; margin: 0; min-width: 0; }
.preview-option :deep(.block-text) { margin-bottom: 0; line-height: 1.45; }
.preview-options.short { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.preview-option.correct { border-color: #0f766e; background: #f3f8f6; }
.correct-mark { color: #0f766e; font-size: 12px; font-weight: 700; }
.reference-panel { margin-top: 12px; padding: 12px; background: #f3f8f6; border-radius: 6px; }
.reference-panel h3 { margin: 0 0 6px; font-size: 14px; }
.reference-panel p { margin: 0 0 8px; white-space: pre-wrap; overflow-wrap: anywhere; }
.preview-actions, .assembly-footer { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.preview-actions { gap: 12px; margin-top: 12px; }
.preview-actions :deep(.el-button) {
  min-width: 112px;
  min-height: 40px;
  height: 40px;
  margin: 0;
  padding: 0 16px;
  border: 1px solid #3f5f59;
  background: #fff;
  color: #1c3330;
  font-size: 16px;
  transition: none;
}
.preview-actions :deep(.el-button.preview-lock) { width: 112px; }
.preview-actions :deep(.el-button.is-disabled) {
  border-color: #7d9892;
  background: #f7faf9;
  color: #314844;
}
.assembly-body :deep(.el-form-item:has([aria-label="自动组卷每题分值"]) .el-input) { width: 160px; max-width: 100%; }
.assembly-footer { justify-content: flex-end; }
.assembly-footer.settings { flex-direction: column; align-items: stretch; }
.assembly-footer.settings .el-button { align-self: flex-end; }
.draw-block-reason { margin: 0; color: #8a5a12; font-size: 13px; line-height: 1.4; }
.muted { color: #536b70; }
.assembly-summary { margin: 0; line-height: 1.45; overflow-wrap: anywhere; }
@media (max-width: 720px) {
  .assembly-summary { min-height: calc(1.45em * 2); }
  .assembly-settings-fields { gap: 8px 16px; }
  .mastery-bucket-hint { max-width: 100%; }
  .lesson-columns { gap: 0 8px; }
  .lesson-scope-row { grid-template-columns: 32px 12px minmax(0, 1fr) auto; gap: 2px; }
  .lesson-check { width: 32px; height: 32px; }
  .point-count-row, .lesson-count-row, .point-count-row.mastery { grid-template-columns: minmax(0, 1fr); }
  .point-count-row.empty, .point-count-row.mastery.empty { grid-template-columns: minmax(0, 1fr); }
  .point-usable, .point-empty, .point-rate { text-align: left; white-space: normal; }
  .point-count-row :deep(.el-input-number) { justify-self: end; }
  .point-count-controls { justify-content: flex-end; }
  .total-count-field { flex-wrap: wrap; }
  .assembly-steps button { min-height: 40px; }
}
</style>
<style>
:root {
  --assembly-page-width: calc(100vw - var(--live-sidebar-width, 0px));
  --assembly-panel-width: min(var(--assembly-page-width), max(640px, calc(var(--assembly-page-width) * 5 / 7)));
}
@media (max-width: 720px) {
  :root { --assembly-panel-width: 100vw; }
}
.assembly-drawer-overlay.el-overlay {
  left: 0;
  right: auto;
  width: 100vw;
  max-width: none;
  overflow: hidden;
  overscroll-behavior: none;
}
.assembly-notice-measure {
  position: fixed;
  left: 0;
  top: 0;
  width: var(--assembly-panel-width);
  padding: 0 20px;
  visibility: hidden;
  pointer-events: none;
  z-index: -1;
}
.assembly-notice-measure .assembly-alert { overflow: visible; align-items: flex-start; height: auto; padding: 6px 10px; }
.assembly-notice-measure .el-alert__content,
.assembly-notice-measure .el-alert__title { overflow: visible; white-space: normal; line-height: 1.45; }
@media (max-width: 720px) {
  .assembly-notice-measure { width: 100vw; padding: 0 16px; }
}
.assembly-drawer-panel.el-drawer.rtl { right: 0; --assembly-body-pad-x: 20px; --assembly-scrollbar-gutter: 0px; --assembly-bottom-reserve: 0px; }
.assembly-drawer-panel .preview-actions .el-button.preview-lock.is-locked,
.assembly-drawer-panel .preview-actions .el-button.preview-lock.is-locked:hover,
.assembly-drawer-panel .preview-actions .el-button.preview-lock.is-locked:focus,
.assembly-drawer-panel .preview-actions .el-button.preview-lock.is-locked:focus-visible,
.assembly-drawer-panel .preview-actions .el-button.preview-lock.is-locked:active {
  border-color: #0f766e;
  background: #0f766e;
  color: #fff;
}
.assembly-drawer-panel .el-drawer__header { margin-bottom: 8px; }
.assembly-drawer-panel .el-drawer__body {
  display: flex;
  flex-direction: column;
  overflow: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
  padding-left: var(--assembly-body-pad-x);
  padding-right: var(--assembly-body-pad-x);
  padding-bottom: calc(20px + var(--assembly-bottom-reserve));
}
.assembly-drawer-panel .el-drawer__footer {
  border-top: 1px solid #e0e8e5;
  padding: 10px calc(var(--assembly-body-pad-x) + var(--assembly-scrollbar-gutter)) 10px var(--assembly-body-pad-x);
}
@media (min-width: 721px) {
  body.qj-compact .assembly-drawer-panel.el-drawer.rtl {
    width: var(--assembly-panel-width) !important;
    max-width: var(--assembly-panel-width) !important;
  }
}
@media (max-width: 720px) {
  .assembly-drawer-panel.el-drawer.rtl { --assembly-body-pad-x: 16px; }
  .assembly-drawer-panel .el-drawer__header { margin-bottom: 4px; padding: 12px 16px 0; }
  .assembly-drawer-panel .el-drawer__body { padding: 8px var(--assembly-body-pad-x) calc(8px + var(--assembly-bottom-reserve)); }
  .assembly-drawer-panel .el-drawer__footer { padding: 8px calc(var(--assembly-body-pad-x) + var(--assembly-scrollbar-gutter)) 8px var(--assembly-body-pad-x); }
}
</style>
