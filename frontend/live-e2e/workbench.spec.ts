import { requestSessionCheck } from "./session-sync";
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";

mkdirSync("artifacts/workbench", { recursive: true });
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5187";
const raw = process.env.QINGJUAN_E2E_DASHBOARD_FIXTURE;
const fixture = raw ? JSON.parse(raw) : {};
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const otherTeacher = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !raw || ![teacher, otherTeacher, student].every(account => account.login && account.password), "工作台仅使用隔离数据库与虚构账号");
test.setTimeout(90_000);
const home = "/live/teacher/workbench";
const pending = (page: Page) => page.getByTestId("workbench-pending");
const recent = (page: Page) => page.getByTestId("workbench-recent");
const row = (page: Page, id: string, priority = true) => (priority ? pending(page) : recent(page)).locator(`[data-task-id="${id}"]`);
async function login(page: Page, account = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(account.login!);
  await page.getByLabel("密码", { exact: true }).fill(account.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function dashboard(page: Page) {
  const response = await page.request.get("/api/v1/teacher/dashboard");
  expect(response.status()).toBe(200);
  return response.json();
}
async function metrics(page: Page, expected: any) {
  for (const [key, field] of Object.entries({pending: "pendingSubmissions", open: "openTasks", submitted: "submittedSubmissions", graded: "gradedSubmissions"}))
    await expect(page.getByTestId(`workbench-metric-${key}`)).toHaveText(String(expected[field as string]));
}
async function ids(page: Page, priority = true) {
  return (priority ? pending(page) : recent(page)).locator("[data-task-id]").evaluateAll(elements => elements.map(element => element.getAttribute("data-task-id")));
}
async function capture(page: Page, name: string) {
  await expect(page.locator(".el-loading-mask:visible")).toHaveCount(0);
  await page.screenshot({path: `artifacts/workbench/${name}.png`, fullPage: true, animations: "disabled"});
}
async function compact(page: Page, value: boolean) {
  const toggle = page.getByTestId("live-sidebar-toggle");
  if (await toggle.getAttribute("aria-expanded") !== String(!value)) await toggle.click();
  await expect.poll(async () => Math.round((await page.getByTestId("live-sidebar").boundingBox())?.width || 0)).toBe(value ? 72 : 224);
}

test("教师登录、品牌、live根地址和角色纠正统一进入工作台，学生入口保持", async ({ page, browser }) => {
  await login(page);
  await expect(page).toHaveURL(new RegExp(`${home}$`));
  await expect(page.getByTestId("live-workbench")).toBeVisible();
  const nav = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await expect(nav.getByRole("link", {name: "工作台", exact: true})).toHaveAttribute("aria-current", "page");
  await expect(nav.locator('[aria-disabled="true"]')).toHaveCount(0);
  await page.goto("/live"); await expect(page).toHaveURL(new RegExp(`${home}$`));
  await page.goto("/live/login"); await expect(page).toHaveURL(new RegExp(`${home}$`));
  await page.goto("/live/student/tasks"); await expect(page).toHaveURL(new RegExp(`${home}$`));
  await page.goto("/live/account");
  await page.getByRole("link", { name: "青卷教师空间", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${home}$`));
  const context = await browser.newContext({baseURL});
  try {
    const child = await context.newPage(); await login(child, student);
    await expect(child).toHaveURL(/\/live\/student\/tasks$/);
    await child.goto("/live"); await expect(child).toHaveURL(/\/live\/student\/tasks$/);
    await child.goto(home); await expect(child).toHaveURL(/\/live\/student\/tasks$/);
    await expect(child.getByTestId("live-sidebar")).toHaveCount(0);
    expect((await child.request.get("/api/v1/teacher/dashboard")).status()).toBe(403);
  } finally { await context.close(); }
});

test("全历史指标正确，独立旧待阅不被最近五项截断，时间阶段和零分可见", async ({ page }) => {
  await login(page); await metrics(page, fixture.metrics);
  expect(await ids(page)).toEqual(fixture.pendingIds.slice(0, 5));
  expect(await ids(page, false)).toEqual(fixture.recentIds);
  await expect(row(page, fixture.taskIds[0])).toContainText("已结束");
  await expect(row(page, fixture.taskIds[9], false)).toContainText("已截止");
  await expect(row(page, fixture.taskIds[8], false)).toContainText("待开始");
  await expect(row(page, fixture.taskIds[10], false)).toContainText("开放中");
  await expect(row(page, fixture.taskIds[7], false).getByRole("link", {name: "查看与复核", exact: true})).toBeVisible();
  await expect(row(page, fixture.taskIds[10], false).getByRole("button", {name: "暂无可阅答卷", exact: true})).toBeDisabled();
  await expect(pending(page)).toContainText("最多显示5项");
  const data = await dashboard(page);
  expect(data.pendingSubmissions).toBe(data.submittedSubmissions - data.gradedSubmissions);
  expect(data.pendingTasks.map((task: any) => task.taskId)).toEqual(fixture.pendingIds.slice(0,5));
  expect(data.pendingTasks.some((task: any) => task.taskId === fixture.taskIds[0])).toBe(true);
  expect(data.recentTasks.some((task: any) => task.taskId === fixture.taskIds[0])).toBe(false);
  await capture(page, "history-1440");
});

test("从工作台进入收卷分析和阅卷，Logo离页仍保护评分草稿", async ({ page }) => {
  await login(page);
  const first = fixture.taskIds[0];
  await row(page, first).getByRole("link", {name: "查看收卷", exact: true}).click();
  await expect(page).toHaveURL(new RegExp(`/tasks/${first}/collection$`));
  await page.getByRole("link", {name: "青卷教师空间", exact: true}).click();
  await row(page, first).getByRole("link", {name: "统计分析", exact: true}).click();
  await expect(page.getByTestId("live-analysis-page")).toBeVisible();
  await expect(page.getByRole("navigation", {name: "真实服务导航", exact: true}).getByRole("link", {name: "学情分析", exact: true})).toHaveAttribute("aria-current", "page");
  await page.getByRole("link", {name: "青卷教师空间", exact: true}).click();
  const gradingLink = row(page, first).getByRole("link", {name: "开始阅卷", exact: true});
  expect(new URL(await gradingLink.getAttribute("href") || "", baseURL).searchParams.get("reviewStatus")).toBe("pending");
  await gradingLink.click();
  await expect(page.getByRole("group", {name: "本题得分", exact: true}).getByRole("radio").first()).toBeEnabled();
  await page.getByLabel("教师评语", {exact: true}).fill("从工作台进入的评分草稿");
  await expect(page.locator(".grading-actionbar")).toContainText("草稿已保存至服务器");
  await page.getByRole("link", {name: "青卷教师空间", exact: true}).click();
  let dialog = page.getByRole("dialog", {name: "本题还有评分草稿", exact: true});
  await dialog.getByRole("button", {name: "取消", exact: true}).click();
  await expect(page.getByLabel("教师评语", {exact: true})).toHaveValue("从工作台进入的评分草稿");
  await page.getByRole("link", {name: "青卷教师空间", exact: true}).click();
  dialog = page.getByRole("dialog", {name: "本题还有评分草稿", exact: true});
  await dialog.getByRole("button", {name: "保存草稿后切换", exact: true}).click();
  await expect(page).toHaveURL(new RegExp(`${home}$`));
  await metrics(page, fixture.metrics);
  const detail = await page.request.get(`/api/v1/teacher/tasks/${first}/answers/${fixture.firstAnswerId}`);
  expect(detail.status()).toBe(200);
  const answer = await detail.json(); expect(answer.score).toBeNull(); expect(answer.gradingDraft.comment).toBe("从工作台进入的评分草稿");
});

test("初读失败不伪装零数，同身份刷新失败保留旧统计，会话核验后重读且不持续轮询", async ({ page }) => {
  let fail = true, reads = 0, identityReads = 0;
  page.on("request", request => { if (new URL(request.url()).pathname === "/api/v1/me") identityReads++; });
  await page.route("**/api/v1/teacher/dashboard?**", async route => {
    reads++;
    if (fail) await route.fulfill({status:503,json:{error:{code:"DEPENDENCY_UNAVAILABLE",message:"工作台隔离测试读取失败"},traceId:"00000000-0000-4000-8000-000000000999"}});
    else await route.continue();
  });
  await login(page);
  await expect(page.getByRole("alert")).toContainText("服务暂时不可用");
  await expect(page.getByTestId("workbench-metric-pending")).toHaveCount(0);
  fail=false;
  await page.getByRole("button", {name:"重试读取工作台",exact:true}).click();
  await metrics(page, fixture.metrics);
  fail=true; await page.getByRole("button", {name:"刷新工作台",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("保留上次结果"); await metrics(page,fixture.metrics);
  fail=false;
  const identity=page.waitForResponse(r=>new URL(r.url()).pathname==="/api/v1/me"&&r.status()===200);
  await requestSessionCheck(page); await identity;
  await expect(page.getByRole("alert")).toHaveCount(0);
  const baseline=reads, identityBaseline=identityReads;
  await page.waitForTimeout(5300); expect(reads).toBe(baseline); expect(identityReads).toBe(identityBaseline);
});

test("空教师显示空态，匿名拒绝，跨标签换人丢弃迟到工作台数据", async ({ page, context, browser }) => {
  const anonymous=await browser.newContext({baseURL});
  try { const r=await anonymous.request.get("/api/v1/teacher/dashboard");expect(r.status()).toBe(401); } finally {await anonymous.close();}
  await login(page);
  await expect(page.getByRole("button",{name:"刷新工作台",exact:true})).toBeEnabled();
  let release!:()=>void, captured!:()=>void;
  const gate=new Promise<void>(r=>release=r),seen=new Promise<void>(r=>captured=r);
  let hold=true;
  await page.route("**/api/v1/teacher/dashboard?**",async route=>{
    if(!hold)return route.continue(); hold=false;
    const response=await route.fetch();captured();await gate;await route.fulfill({response});
  });
  await page.getByRole("button",{name:"刷新工作台",exact:true}).click();await seen;
  try {
    const other=await context.newPage();await other.goto("/live/account");
    await other.getByRole("button",{name:"退出登录",exact:true}).click();await expect(other).toHaveURL(/\/live\/login/);
    await expect(page).toHaveURL(/\/live\/login/);
    await login(other,otherTeacher);await expect(other.getByTestId("live-workbench")).toBeVisible();
    await metrics(other,{pendingSubmissions:0,openTasks:0,submittedSubmissions:0,gradedSubmissions:0});
    await expect(pending(other)).toContainText("暂无待阅答卷");await expect(recent(other)).toContainText("还没有发布任务");
    await expect(page.getByTestId("live-identity")).toContainText("验证教师乙");
  } finally { release(); }
  await metrics(page,{pendingSubmissions:0,openTasks:0,submittedSubmissions:0,gradedSubmissions:0});
  await expect(page.locator(`[data-task-id="${fixture.taskIds[0]}"]`)).toHaveCount(0);
  await capture(page,"empty-teacher");
});

test("三个桌面尺寸展开折叠均无整页溢出，指标和阅卷入口可操作", async ({ page }) => {
  await login(page);
  for(const [width,height]of[[1280,720],[1440,900],[1920,1080]]){
    await page.setViewportSize({width:width!,height:height!});
    for(const collapsed of[false,true]){
      await compact(page,collapsed);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      await expect(page.getByTestId("workbench-metric-pending")).toBeInViewport();
      const entry=row(page,fixture.taskIds[0]).getByRole("link",{name:"开始阅卷",exact:true});
      await entry.scrollIntoViewIfNeeded();await expect(entry).toBeInViewport();
      const card=await row(page,fixture.taskIds[0]).boundingBox(),side=await page.getByTestId("live-sidebar").boundingBox();
      expect(card&&side&&card.x>=side.x+side.width-1).toBeTruthy();
      await page.evaluate(()=>window.scrollTo(0,0));await capture(page,`${width}-${collapsed?"compact":"expanded"}`);
    }
  }
});

test("确认旧任务最后一题后返回重读，待阅移除且第六项补位，草稿不影响计数", async ({ page }) => {
  await login(page);
  const first=fixture.taskIds[0];
  await row(page,first).getByRole("link",{name:"开始阅卷",exact:true}).click();
  await expect(page.getByRole("group",{name:"本题得分",exact:true}).getByRole("radio").first()).toBeEnabled();
  await page.getByRole("group",{name:"本题得分",exact:true}).getByRole("radio",{name:"0分",exact:true}).check();
  await page.getByRole("button",{name:"确认评分",exact:true}).click();
  await expect(page.locator(".grading-formal")).toContainText("0分");
  const details=page.waitForResponse(r=>new URL(r.url()).pathname==="/api/v1/teacher/dashboard"&&r.status()===200);
  await page.getByRole("link",{name:"青卷教师空间",exact:true}).click(); await details;
  await metrics(page,{...fixture.metrics,pendingSubmissions:6,gradedSubmissions:2});
  expect(await ids(page)).toEqual(fixture.pendingIds.slice(1,6));
  await expect(row(page,first)).toHaveCount(0);
  await capture(page,"confirmed-refill");
});
