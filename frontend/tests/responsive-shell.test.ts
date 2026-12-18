import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  compactShellEnabled,
  dialogFrame,
  dialogWidth,
  drawerWidth,
  navDrawerVisible,
  teacherSidebarWidth,
  viewportBand,
} from "../src/live/layout/responsive";

describe("教师端视口分档", () => {
  it("390、360 与 767 是手机，768 与 1023 是平板，1024 与 1440 是桌面", () => {
    expect(viewportBand(360)).toBe("phone");
    expect(viewportBand(390)).toBe("phone");
    expect(viewportBand(767)).toBe("phone");
    expect(viewportBand(768)).toBe("tablet");
    expect(viewportBand(1023)).toBe("tablet");
    expect(viewportBand(1024)).toBe("desktop");
    expect(viewportBand(1440)).toBe("desktop");
  });
});

describe("侧栏宽度与导航抽屉", () => {
  it("桌面沿用展开 224 与折叠 72，不受平板展开状态影响", () => {
    expect(teacherSidebarWidth("desktop", false, false)).toBe("224px");
    expect(teacherSidebarWidth("desktop", false, true)).toBe("224px");
    expect(teacherSidebarWidth("desktop", true, true)).toBe("72px");
  });

  it("平板默认窄栏，展开后回到 224", () => {
    expect(teacherSidebarWidth("tablet", false, false)).toBe("72px");
    expect(teacherSidebarWidth("tablet", true, false)).toBe("72px");
    expect(teacherSidebarWidth("tablet", false, true)).toBe("224px");
  });

  it("手机内容区不让出侧栏，抽屉只在打开时占位", () => {
    expect(teacherSidebarWidth("phone", false, false)).toBe("0px");
    expect(teacherSidebarWidth("phone", true, true)).toBe("0px");
    expect(navDrawerVisible("phone", true)).toBe(true);
    expect(navDrawerVisible("phone", false)).toBe(false);
    expect(navDrawerVisible("tablet", true)).toBe(false);
    expect(navDrawerVisible("desktop", true)).toBe(false);
  });
});

describe("紧凑壳层只覆盖登录与教师端", () => {
  it("学生路由和学生身份保持原布局", () => {
    expect(compactShellEnabled(null, false)).toBe(true);
    expect(compactShellEnabled("teacher-a:teacher", false)).toBe(true);
    expect(compactShellEnabled("student-a:student", false)).toBe(false);
    expect(compactShellEnabled("student-a:student", true)).toBe(false);
    expect(compactShellEnabled("teacher-a:teacher", true)).toBe(false);
  });
});

describe("弹窗与抽屉宽度", () => {
  it("手机铺满视口，平板不超过原宽度的比例上限，桌面保持原宽度", () => {
    expect(dialogFrame("phone")).toBe("fullscreen");
    expect(dialogFrame("tablet")).toBe("capped");
    expect(dialogFrame("desktop")).toBe("desktop");
    expect(dialogWidth(500, 390, "phone")).toBe(390);
    expect(dialogWidth(920, 768, "tablet")).toBe(Math.min(920, 768 * 0.92));
    expect(dialogWidth(500, 768, "tablet")).toBe(500);
    expect(dialogWidth(980, 1440, "desktop")).toBe(980);
    expect(drawerWidth(760, 390, "phone")).toBe(390);
    expect(drawerWidth(640, 390, "phone")).toBe(390);
    expect(drawerWidth(760, 800, "tablet")).toBe(Math.min(760, 800 * 0.9));
    expect(drawerWidth(460, 900, "tablet")).toBe(460);
    expect(drawerWidth(760, 1440, "desktop")).toBe(760);
  });
});

describe("紧凑样式全部锁在桌面以下", () => {
  const css = readFileSync(new URL("../src/styles/responsive.css", import.meta.url), "utf8");
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");

  it("顶层只有媒体查询，且没有桌面断点覆盖", () => {
    const topLevel = withoutComments
      .replace(/@media[^{]*\{(?:[^{}]|\{[^{}]*\})*\}/g, "")
      .trim();
    expect(topLevel).toBe("");
    expect(css).toContain("@media (max-width: 1023px)");
    expect(css).toContain("@media (max-width: 767px)");
    expect(css).toContain("@media (min-width: 768px) and (max-width: 1023px)");
    expect(css).not.toContain("@media (min-width: 1024px)");
  });

  it("取消 1024 最小宽度只发生在紧凑壳层", () => {
    expect(css).toContain("body.qj-compact");
    expect(css).toMatch(/body\.qj-compact\s*\{\s*min-width:\s*0;/);
    expect(css).toContain("width: 100% !important");
    expect(css).toContain("92vw");
    expect(css).toContain("90vw");
    expect(css).toContain("min-height: 44px");
    expect(css).toContain("background: #fff !important");
    expect(css).toContain("animation: none");
    expect(css).toContain("data-label");
    expect(css).toContain(".qj-col-extra");
  });

  it("手机解除表格最大高度，平板和桌面仍保留原有滚动高度", () => {
    const phone = css.slice(css.indexOf("@media (max-width: 767px)"), css.indexOf("@media (min-width: 768px) and (max-width: 1023px)"));
    const tablet = css.slice(css.indexOf("@media (min-width: 768px) and (max-width: 1023px)"));
    expect(phone).toMatch(/body\.qj-compact \.el-table \{[^}]*max-height:\s*none !important;[^}]*height:\s*auto !important;[^}]*overflow:\s*visible !important;/);
    expect(phone).toMatch(/\.el-scrollbar__wrap,[\s\S]*?\.el-scrollbar__view \{[^}]*max-height:\s*none !important;/);
    expect(tablet).not.toMatch(/\.el-table \{[^}]*max-height:\s*none/);
    expect(css).not.toContain("@media (min-width: 1024px)");
  });

  it("平板和手机让试卷分析标题换行，避免顶栏按钮被挤出视口", () => {
    const shared = css.slice(css.indexOf("@media (max-width: 1023px)"), css.indexOf("@media (max-width: 767px)"));
    expect(shared).toContain("flex-wrap: wrap");
    expect(shared).toContain("min-width: 0");
    expect(shared).toMatch(/\.analysis-title h1 \{[^}]*overflow-wrap:\s*anywhere;/);
    expect(shared).toMatch(/\.analysis-header-actions \{[^}]*flex-shrink:\s*1;/);
  });
});
