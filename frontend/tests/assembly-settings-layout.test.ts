import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const drawer = readFileSync(resolve("src/live/papers/AutoAssemblyDrawer.vue"), "utf8");

describe("自动组卷设置页布局", () => {
  it("删除出题范围下拉框，题目数量和每题分值左右并排且保留原控件", () => {
    expect(drawer).not.toContain("AssemblyScopePicker");
    expect(drawer).not.toContain('label="出题范围"');
    expect(drawer).toContain('class="assembly-settings-fields"');
    expect(drawer.indexOf('label="题目数量"')).toBeLessThan(drawer.indexOf('label="每题分值"'));
    expect(drawer).toContain('aria-label="自动组卷题目数量"');
    expect(drawer).toContain("<el-input-number");
    expect(drawer).toContain('aria-label="自动组卷每题分值"');
    expect(drawer).toContain('<el-input v-model="flow.scoreEach.value" aria-label="自动组卷每题分值"');
    expect(drawer).toContain(".assembly-settings-fields { display: flex; flex-wrap: nowrap;");
    expect(drawer).toContain('.assembly-body :deep(.el-form-item:has([aria-label="自动组卷每题分值"]) .el-input) { width: 160px; max-width: 100%; }');
  });

  it("单元可半选，课时勾选框不再使用半选", () => {
    expect(drawer).toContain(':indeterminate="unitCheck(unit.unitId) === \'partial\'"');
    expect(drawer).toContain('@change="() => toggleUnit(unit.unitId)"');
    const lessonCheckbox = drawer.slice(drawer.indexOf('class="lesson-scope-row"'), drawer.indexOf('class="lesson-expand"'));
    expect(lessonCheckbox).toContain('class="lesson-check"');
    expect(lessonCheckbox).not.toContain("indeterminate");
    expect(drawer).toContain(".lesson-columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));");
    expect(drawer).toContain(".lesson-scope-row { display: grid;");
    expect(drawer).not.toContain("lesson-scope-row { border");
  });

  it("未勾选课时也能展开，取消勾选后保持展开，并列出全部知识点", () => {
    expect(drawer).not.toContain("collapseLessons");
    expect(drawer).toContain("async function toggleLesson(lessonId: string)");
    expect(drawer).not.toContain("if (!flow.pointIds.value.some((pointId) => lessonPointIds(lessonId).includes(pointId))) return;");
    expect(drawer).toContain('v-for="point in item.lesson.points"');
    expect(drawer).toContain("pointCountValue(point.pointId)");
    expect(drawer).toContain("changePointCount(point.pointId, value)");
    expect(drawer).toContain("unitCheckState(groupedLessons.value.filter((lesson) => lesson.unitId === unitId).map((lesson) => lessonCheck(lesson.lessonId)))");
  });

  it("随机组卷显示自动合计和已定标记，并可全部重新分配", () => {
    expect(drawer).toContain("flow.totalModeLabel.value");
    expect(drawer).toContain("全部重新分配");
    expect(drawer).toContain("flow.releaseTotalFixed()");
    expect(drawer).toContain("flow.releasePointFixed(point.pointId)");
    expect(drawer).toContain("flow.redistributeAll()");
    expect(drawer).toContain('content="点击取消已定，改回自动分配"');
    expect(drawer).toContain("点击改回自动合计");
    expect(drawer).toContain("题数等于各知识点之和，修改题目数量后变为已定");
    expect(drawer).toContain('content="清除所有知识点的已定，按当前题目数量重新分配"');
    expect(drawer).toContain("<el-tooltip");
    expect(drawer).toContain(".count-mode-tag.fixed { border-color: #0f766e; background: #e7f4ef; cursor: pointer; }");
  });

  it("知识点已定标记单行显示，并给步进器留出固定宽度", () => {
    expect(drawer).toContain(".count-mode-tag { display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;");
    expect(drawer).toContain("white-space: nowrap; cursor: default; }");
    expect(drawer).toContain(".count-mode-slot { flex: 0 0 52px; width: 52px;");
    expect(drawer).toContain("flex-shrink: 0; white-space: nowrap; }");
    expect(drawer).toContain(".point-count-controls { display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 190px; flex-shrink: 0; flex-wrap: nowrap; }");
    expect(drawer).toContain(".point-count-row, .lesson-count-row { display: grid; grid-template-columns: minmax(0, 1fr) 88px minmax(196px, auto);");
    expect(drawer).toContain("container-name: assembly-drawer;");
    expect(drawer).toContain("@container assembly-drawer (max-width: 710px)");
    expect(drawer).not.toContain(".count-mode-slot { flex: 0 0 40px; width: 40px;");
  });
});
