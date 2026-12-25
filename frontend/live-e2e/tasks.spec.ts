import { pointFor, inputContent } from "./knowledge-support";
import { chooseSubject, subjectField } from "./subject-select";
import { randomBytes, randomUUID } from "node:crypto";
import { test, expect, type Page } from "@playwright/test";
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || ![teacher,teacherB,student].every(c => c.login && c.password), "真实任务测试只使用临时数据库与环境账号");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
const isPublish = (url: URL) => url.pathname === "/api/v1/teacher/tasks";
async function login(page: Page, credentials = teacher) { await page.goto("/live/login"); await page.getByLabel("账号",{exact:true}).fill(credentials.login!); await page.getByLabel("密码",{exact:true}).fill(credentials.password!); await page.getByRole("button",{name:"登录",exact:true}).click(); await expect(page.getByTestId("live-identity")).toBeVisible(); }
async function headers(page: Page) { const response = await page.request.get("/api/v1/me"); expect(response.status()).toBe(200); return { "X-CSRF-Token":(await response.json()).csrfToken, Origin:baseURL, Referer:`${baseURL}/live/teacher/tasks/new` }; }
async function question(page: Page, text: string) { const point = await pointFor(page); const response = await page.request.post("/api/v1/teacher/questions",{headers:await headers(page),data:{defaultScore:5,content:{questionType:"essay",subject:"科学",stem:[{type:"text",text}],options:[],blankCount:0,referenceAnswer:"依据现象说明",rubric:"按证据评分",knowledgePointIds:[point.id]}}}); expect(response.status()).toBe(201); return response.json(); }
async function createPaper(page: Page, label: string) { const q = await question(page, label); const response = await page.request.post("/api/v1/teacher/papers",{headers:await headers(page),data:{title:label,subject:"科学",description:"发布验收用卷",items:[{paperItemId:null,clientItemKey:"one",sourceQuestionId:q.id,order:1,score:.29,content:inputContent(q.content)}]}}); expect(response.status()).toBe(201); return (await response.json()).paper; }
async function start(page: Page, paperId: string, title: string, both = false) { await page.goto(`/live/teacher/tasks/new?paperId=${paperId}`); await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).not.toHaveValue(""); await page.getByRole("textbox",{name:"发布任务名称",exact:true}).fill(title); await expect(page.getByRole("checkbox",{name:"发布给验证一班",exact:true})).toBeEnabled(); await page.getByRole("checkbox",{name:"发布给验证一班",exact:true}).press("Space"); if(both){await expect(page.getByRole("checkbox",{name:"发布给验证二班",exact:true})).toBeEnabled();await page.getByRole("checkbox",{name:"发布给验证二班",exact:true}).press("Space");} }
async function confirmPublish(page: Page) { await page.getByRole("button",{name:"确认发布任务",exact:true}).click(); await page.getByRole("dialog",{name:"确认发布任务",exact:true}).getByRole("button",{name:"确认发布",exact:true}).click(); }
async function taskId(page: Page) { await expect(page).toHaveURL(/\/live\/teacher\/tasks\/[0-9a-f-]+\/overview$/); return new URL(page.url()).pathname.split("/").at(-2)!; }
async function setCollapsed(page: Page, collapsed: boolean) {
  const toggle=page.getByTestId("live-sidebar-toggle");
  if(await toggle.getAttribute("aria-expanded")!==String(!collapsed))await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded",String(!collapsed));
  await expect.poll(async()=>Math.round((await page.getByTestId("live-sidebar").boundingBox())?.width??0)).toBe(collapsed?72:224);
}
async function readTask(page: Page,id:string) { const response = await page.request.get(`/api/v1/teacher/tasks/${id}`); expect(response.status()).toBe(200); return response.json(); }
const beijingTime=(value:string)=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).format(new Date(value));
async function fillTiming(page:Page,label:string,value:string){const input=page.getByLabel(label,{exact:true});await input.fill(value);await input.press("Tab");await expect(input).toHaveValue(value);}
async function serverTime(page:Page){const response=await page.request.get("/api/v1/me");expect(response.status()).toBe(200);return Date.parse((await response.json()).serverTime);}

test("收卷保存与提交时间在海外时区和UTC浏览器中仍统一为北京时间", async ({ browser }) => {
  const raw = process.env.QINGJUAN_E2E_COLLECTION_FIXTURE;
  test.skip(!raw, "收卷状态使用隔离数据库夹具");
  const fixture = JSON.parse(raw!);
  for (const timezoneId of ["America/New_York", "UTC"]) {
    const context = await browser.newContext({ baseURL, timezoneId });
    try {
      const page = await context.newPage();
      await login(page);
      const query = new URLSearchParams({ keyword: fixture.zeroName });
      const response = await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/collection?${query}`);
      expect(response.status()).toBe(200);
      const result = await response.json();
      expect(result.items).toHaveLength(1);
      const record = result.items[0];
      expect(record.savedAt).not.toBeNull();
      expect(record.submittedAt).not.toBeNull();
      await page.goto(`/live/teacher/tasks/${fixture.taskId}/collection?${query}`);
      const row = page.locator(".el-table__body tbody tr");
      await expect(row).toHaveCount(1);
      await expect(row.getByRole("cell").nth(3)).toContainText(`${beijingTime(record.savedAt)} 北京时间`);
      await expect(row.getByRole("cell").nth(4)).toContainText(`${beijingTime(record.submittedAt)} 北京时间`);
      expect(await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone)).toBe(timezoneId);
      await page.screenshot({ path: `test-results/cleanup-collection-${timezoneId.replaceAll("/", "-")}.png`, fullPage: true, animations: "disabled" });
    } finally { await context.close(); }
  }
});


test("从试卷发布到固定名单、任务预览与整个任务结束，保留迁移后外壳",async({page})=>{
  await login(page);const paper=await createPaper(page,`发布闭环-${suffix}`);await page.goto(`/live/teacher/papers?keyword=${encodeURIComponent(paper.title)}`);await page.getByRole("button",{name:"发布任务",exact:true}).click();await expect(page).toHaveURL(new RegExp(`/tasks/new\\?paperId=${paper.id}`));
  const classResponse=await page.request.get("/api/v1/teacher/classes?scope=teaching&status=active&pageSize=100");expect(classResponse.status()).toBe(200);const picked=(await classResponse.json()).items.filter((c:any)=>["验证一班","验证二班"].includes(c.name));expect(picked).toHaveLength(2);const expected=picked.reduce((n:number,c:any)=>n+c.eligibleStudentCount,0),expectedClassA=picked.find((c:any)=>c.name==="验证一班").eligibleStudentCount;expect(picked.some((c:any)=>c.studentCount>c.eligibleStudentCount)).toBe(true);
  await page.getByRole("textbox",{name:"发布任务名称",exact:true}).fill(`真实任务-${suffix}`);await page.getByRole("textbox",{name:"发布任务说明",exact:true}).fill("发布之后按固定名单收卷");await expect(page.getByRole("checkbox",{name:"发布给验证一班",exact:true})).toBeEnabled();await page.getByRole("checkbox",{name:"发布给验证一班",exact:true}).press("Space");await page.getByRole("checkbox",{name:"发布给验证二班",exact:true}).press("Space");
  const nav=page.getByRole("navigation",{name:"真实服务导航",exact:true});await expect(nav.getByRole("link",{name:"试卷任务",exact:true})).toHaveAttribute("aria-current","page");
  await expect(page.getByText("答题到时或教师提前结束时，系统会收取已开始学生的已保存答案。未开始的学生保留为未提交。", { exact: true })).toBeVisible();
  await expect(page.getByText(/学生真实答题.*后续接入/)).toHaveCount(0);
  const titleField=page.getByRole("textbox",{name:"发布任务名称",exact:true});await titleField.evaluate(el=>el.setAttribute("data-input-instance","publish-stable"));
  for(const [width,height]of[[1280,720],[1440,900],[1920,1080]]){
    await page.setViewportSize({width:width!,height:height!});
    for(const collapsed of[false,true]){
      await setCollapsed(page,collapsed);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      await expect(titleField).toHaveAttribute("data-input-instance","publish-stable");await expect(titleField).toHaveValue(`真实任务-${suffix}`);
      const button=await page.getByRole("button",{name:"确认发布任务",exact:true}).boundingBox(),sidebar=await page.getByTestId("live-sidebar").boundingBox();
      expect(button&&sidebar&&button.x>=sidebar.x+sidebar.width&&button.x+button.width<=width!+1&&button.y>=0&&button.y+button.height<=height!+1).toBeTruthy();
      await page.screenshot({path:`test-results/live-task-publish-${width}-${collapsed?'compact':'expanded'}.png`,fullPage:true,animations:"disabled"});
    }
  }
  await confirmPublish(page);const id=await taskId(page);const task=await readTask(page,id);expect(task.progress.expected).toBe(expected);expect(task.classes).toHaveLength(2);expect(task.paper.status).toBe("locked");expect(task.progress.submitted).toBe(0);await expect(page.getByRole("button",{name:"暂无可阅答卷",exact:true})).toBeDisabled();
  await page.getByRole("button",{name:"查看任务试卷",exact:true}).click();const preview=page.getByRole("dialog",{name:"任务试卷预览",exact:true});await expect(preview.getByRole("heading",{name:paper.title,exact:true})).toBeVisible();await preview.getByRole("button",{name:"关闭此对话框",exact:true}).click();
  await page.getByRole("link",{name:"收卷名单",exact:true}).click();await expect(page.locator(".el-table__body tbody tr")).toHaveCount(expected);await expect(page.getByText("验证学生",{exact:true})).toBeVisible();await expect(page.getByText("停用学生",{exact:true})).toHaveCount(0);const taskTabs=page.getByRole("navigation",{name:"本次任务页面",exact:true});await expect(taskTabs.getByRole("link")).toHaveCount(4);await expect(taskTabs.getByRole("link",{name:"任务概览",exact:true})).toBeVisible();await expect(taskTabs.getByRole("link",{name:"收卷名单",exact:true})).toBeVisible();await expect(taskTabs.getByRole("link",{name:"教师阅卷",exact:true})).toBeVisible();await expect(taskTabs.getByRole("link",{name:"分析",exact:true})).toBeVisible();await expect(page.getByRole("button",{name:"进入阅卷",exact:true})).toHaveCount(0);
  const collected=await page.request.get(`/api/v1/teacher/tasks/${id}/collection?pageSize=100`);expect(collected.status()).toBe(200);const assigned=await collected.json();expect(assigned.items).toHaveLength(expected);expect(assigned.items.every((r:any)=>r.answerStatus==="not_started"&&r.submittedAt===null&&r.totalScore===null)).toBe(true);
  for(const [width,height]of[[1280,720],[1440,900],[1920,1080]]){
    await page.setViewportSize({width:width!,height:height!});
    for(const collapsed of[false,true]){await setCollapsed(page,collapsed);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:`test-results/live-task-collection-${width}-${collapsed?'compact':'expanded'}.png`,fullPage:true,animations:"disabled"});}
  }
  await page.getByRole("combobox",{name:"收卷班级",exact:true}).press("Enter");await page.getByRole("option",{name:"验证一班",exact:true}).click();await page.getByRole("button",{name:"查询收卷名单",exact:true}).click();await expect(page.locator(".el-table__body tbody tr")).toHaveCount(expectedClassA);await page.reload();await expect(page.locator(".collection-filters .el-select").first()).toContainText("验证一班");
  await page.getByRole("button",{name:"结束整个任务",exact:true}).click();const close=page.getByRole("dialog",{name:"结束整个任务（全部班级）",exact:true});await expect(close).toContainText("全部接收班级");await close.getByRole("button",{name:"确认结束并收卷",exact:true}).click();await expect(page.getByRole("button",{name:"结束整个任务",exact:true})).toHaveCount(0);const ended=await readTask(page,id);expect(ended.status).toBe("closed");const twice=await page.request.post(`/api/v1/teacher/tasks/${id}/close`,{headers:await headers(page)});expect((await twice.json()).closedAt).toBe(ended.closedAt);
});

test("未保存试卷经guard保存后进入真实发布页，定时归正不会拉回编辑",async({page})=>{
  await login(page);
  const text=`新建发布来源-${suffix}`;
  await question(page,text);
  await page.goto("/live/teacher/papers/new");
  const newPaper=page.getByRole("dialog",{name:"新建试卷",exact:true});
  await newPaper.getByRole("textbox",{name:"试卷名称",exact:true}).fill(`未存试卷发布-${suffix}`);
  await chooseSubject(subjectField(newPaper,"试卷学科"),"科学");
  await newPaper.getByRole("button",{name:"手动选题",exact:true}).click();
  await expect(newPaper).toBeHidden();
  const picker=page.getByTestId("paper-picker");
  await picker.getByRole("combobox",{name:"搜索范围",exact:true}).selectOption("all");
  await picker.getByRole("textbox",{name:"题库关键词",exact:true}).fill(text);
  await picker.getByRole("button",{name:"查询题目",exact:true}).click();
  await expect(picker.getByRole("button",{name:"加入卷末",exact:true})).toHaveCount(1);
  await picker.getByRole("button",{name:"加入卷末",exact:true}).click();
  await expect(picker.getByText("本卷已有 1 题",{exact:true})).toBeVisible();
  let creates=0;page.on("request",r=>{if(r.method()==="POST"&&new URL(r.url()).pathname==="/api/v1/teacher/papers")creates++;});await page.getByRole("button",{name:"发布任务",exact:true}).click();await page.getByRole("button",{name:"保存后切换",exact:true}).click();await expect(page).toHaveURL(/\/tasks\/new\?paperId=[0-9a-f-]+$/);await expect(page.getByRole("heading",{name:"发布试卷任务",exact:true})).toBeVisible();await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toHaveValue(`未存试卷发布-${suffix}`);expect(creates).toBe(1);
});

test("试卷变化409保留旧预览和参数，显式重新核对后才能发布",async({page})=>{
  await login(page);const paper=await createPaper(page,`发布冲突-${suffix}`);await start(page,paper.id,`冲突任务-${suffix}`);const edited={title:`另一窗口改卷-${suffix}`,subject:paper.subject,description:paper.description,items:paper.items.map((item: any) => ({...item,content:inputContent(item.content)})),expectedUpdatedAt:paper.updatedAt};const change=await page.request.put(`/api/v1/teacher/papers/${paper.id}`,{headers:await headers(page),data:edited});expect(change.status()).toBe(200);const updated=(await change.json()).paper;
  await confirmPublish(page);await expect(page.getByText(/旧核对版本和设置保留/)).toBeVisible();await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toHaveValue(`冲突任务-${suffix}`);await expect(page.getByRole("button",{name:"确认发布任务",exact:true})).toBeDisabled();await page.getByRole("button",{name:"预览发布试卷",exact:true}).click();const preview=page.getByRole("dialog",{name:"发布试卷预览",exact:true});await expect(preview.getByRole("heading",{name:paper.title,exact:true})).toBeVisible();await preview.getByRole("button",{name:"关闭此对话框",exact:true}).click();
  await page.getByRole("button",{name:"重新核对最新试卷",exact:true}).click();await page.getByRole("dialog",{name:"重新核对试卷",exact:true}).getByRole("button",{name:"确认",exact:true}).click();await expect(page.getByRole("button",{name:"确认发布任务",exact:true})).toBeEnabled();const request=page.waitForRequest(r=>r.method()==="POST"&&isPublish(new URL(r.url())));await confirmPublish(page);expect((await request).postDataJSON().expectedPaperUpdatedAt).toBe(updated.updatedAt);const id=await taskId(page);expect((await readTask(page,id)).paperTitle).toBe(updated.title);
});

test("503后刷新恢复原请求，404核对后手工同ID重试只产生一个任务",async({page})=>{
  page.on("dialog",dialog=>dialog.accept());await login(page);const paper=await createPaper(page,`未知发布-${suffix}`);await start(page,paper.id,`未知任务-${suffix}`);const bodies:any[]=[];let first=true;await page.route(url=>isPublish(url),async route=>{if(route.request().method()!=="POST")return route.continue();bodies.push(route.request().postDataJSON());if(first){first=false;await route.fetch();await route.fulfill({status:503,json:{error:{code:"DEPENDENCY_UNAVAILABLE",message:"receipt unknown"}}});}else await route.continue();});
  await confirmPublish(page);await expect(page.getByText(/发布结果尚未确认/)).toBeVisible();expect(bodies).toHaveLength(1);await page.route(`**/api/v1/teacher/tasks/${bodies[0].requestId}`,route=>route.fulfill({status:404,json:{error:{code:"RESOURCE_NOT_FOUND",message:"暂时未读到"}}}));await page.evaluate(()=>{for(let i=0;i<sessionStorage.length;i++){const key=sessionStorage.key(i)!;if(!key.startsWith("qingjuan-publish-pending:v1:"))continue;const record=JSON.parse(sessionStorage.getItem(key)!);record.version=1;delete record.body.opensAt;delete record.body.closesAt;delete record.body.timeLimitMinutes;sessionStorage.setItem(key,JSON.stringify(record));}});await page.reload();await expect(page.getByText(/仍可能有发布请求/)).toBeVisible();expect(await page.evaluate(()=>{for(let i=0;i<sessionStorage.length;i++){const key=sessionStorage.key(i)!;if(key.startsWith("qingjuan-publish-pending:v1:"))return JSON.parse(sessionStorage.getItem(key)!).version;}return null;})).toBe(2);await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toHaveValue(`未知任务-${suffix}`);await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toBeDisabled();expect(bodies).toHaveLength(1);
  await page.unroute(`**/api/v1/teacher/tasks/${bodies[0].requestId}`);await page.getByRole("button",{name:"同一请求重试",exact:true}).click();await page.getByRole("dialog",{name:"重试原发布请求",exact:true}).getByRole("button",{name:"同一请求重试",exact:true}).click();const id=await taskId(page);expect(id).toBe(bodies[0].requestId);expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);const query=await page.request.get(`/api/v1/teacher/tasks?keyword=${encodeURIComponent(`未知任务-${suffix}`)}`);expect((await query.json()).total).toBe(1);
});

test("任务试卷预览拒绝草稿DTO，结束回执未知后只读取核对",async({page})=>{
  await login(page);const paper=await createPaper(page,`预览保护-${suffix}`);await start(page,paper.id,`预览保护任务-${suffix}`);await confirmPublish(page);const id=await taskId(page);
  await page.route(`**/api/v1/teacher/papers/${paper.id}`,async route=>{const response=await route.fetch();const dto=await response.json();await route.fulfill({response,json:{...dto,status:"draft"}});});await page.getByRole("button",{name:"查看任务试卷",exact:true}).click();const preview=page.getByRole("dialog",{name:"任务试卷预览",exact:true});await expect(preview.getByRole("alert")).toContainText("不匹配");await expect(preview.locator(".paper-preview")).toHaveCount(0);await preview.getByRole("button",{name:"关闭此对话框",exact:true}).click();
  let closes=0;await page.route(`**/api/v1/teacher/tasks/${id}/close`,async route=>{closes++;await route.fetch();await route.fulfill({status:503,json:{error:{code:"DEPENDENCY_UNAVAILABLE",message:"close unknown"}}});});await page.getByRole("button",{name:"结束整个任务",exact:true}).click();await page.getByRole("dialog",{name:"结束整个任务（全部班级）",exact:true}).getByRole("button",{name:"确认结束并收卷",exact:true}).click();await expect(page.getByText(/结束结果尚未确认/)).toBeVisible();await expect(page.getByRole("button",{name:"结束整个任务",exact:true})).toBeDisabled();await page.getByRole("button",{name:"重新读取任务",exact:true}).click();await expect(page.getByRole("button",{name:"结束整个任务",exact:true})).toHaveCount(0);expect(closes).toBe(1);
});

test("任务归发布者，其他教师与学生不能进入；普通离开不会发布",async({page,browser})=>{
  await login(page);const paper=await createPaper(page,`任务权限-${suffix}`);await start(page,paper.id,`权限任务-${suffix}`);await page.getByRole("link",{name:"返回任务列表",exact:true}).click();const leave=page.getByRole("dialog",{name:"离开发布设置",exact:true});await leave.getByRole("button",{name:"继续填写",exact:true}).click();await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toHaveValue(`权限任务-${suffix}`);await confirmPublish(page);const id=await taskId(page);
  for(const credentials of[teacherB,student]){const context=await browser.newContext({baseURL});try{const other=await context.newPage();await login(other,credentials);const response=await context.request.get(`/api/v1/teacher/tasks/${id}`);expect([403,404]).toContain(response.status());await other.goto(`/live/teacher/tasks/${id}/overview`);if(credentials===student){await expect(other).toHaveURL(/\/live\/student\/tasks$/);await expect(other.getByTestId("live-sidebar")).toHaveCount(0);}else{await expect(other.getByRole("heading",{name:`权限任务-${suffix}`,exact:true})).toHaveCount(0);await expect(other.getByRole("button",{name:"结束整个任务",exact:true})).toHaveCount(0);}}finally{await context.close();}}
});

test("真实收卷夹具区分零分、待阅和未交，筛选不缩小scope人数",async({page})=>{
  const serialized=process.env.QINGJUAN_E2E_COLLECTION_FIXTURE;test.skip(!serialized,"收卷状态夹具须由临时库runner注入");const fixture=JSON.parse(serialized!);await login(page);await page.goto(`/live/teacher/tasks/${fixture.taskId}/collection`);await expect(page.locator(".collection-metrics")).toContainText(`范围应交 ${fixture.expected}`);await expect(page.locator(".collection-metrics")).toContainText(`已交 ${fixture.submitted}`);
  await page.getByRole("textbox",{name:"收卷姓名学号",exact:true}).fill(fixture.zeroName);await page.getByRole("button",{name:"查询收卷名单",exact:true}).click();const row=page.locator(".el-table__body tbody tr");await expect(row).toHaveCount(1);await expect(row.getByRole("cell",{name:"0",exact:true})).toBeVisible();await expect(row.getByRole("link",{name:"查看与复核",exact:true})).toBeVisible();await expect(row).not.toContainText("待阅");await expect(page.locator(".collection-metrics")).toContainText(`范围应交 ${fixture.expected}`);
  await page.getByRole("textbox",{name:"收卷姓名学号",exact:true}).fill(fixture.pendingName);await page.getByRole("button",{name:"查询收卷名单",exact:true}).click();await expect(row).toHaveCount(1);await expect(row.getByRole("cell",{name:"待阅",exact:true})).toBeVisible();await expect(row.getByRole("link",{name:"进入阅卷",exact:true})).toBeVisible();
  await page.getByRole("textbox",{name:"收卷姓名学号",exact:true}).fill(fixture.draftName);await page.getByRole("button",{name:"查询收卷名单",exact:true}).click();await expect(row).toHaveCount(1);await expect(row).toContainText("答题中");await expect(row).toContainText("未提交");await expect(row).not.toContainText("0分");await expect(row.getByRole("link",{name:/进入阅卷|查看与复核/})).toHaveCount(0);await page.reload();await expect(page.getByRole("textbox",{name:"收卷姓名学号",exact:true})).toHaveValue(fixture.draftName);
});


test("北京时间时限发布、三尺寸侧栏保留输入，改电脑钟与静置不改变服务器状态或自动保活",async({page})=>{
  await page.clock.install({time:new Date()});await login(page);const paper=await createPaper(page,`时限布局-${suffix}`);await start(page,paper.id,`时限布局任务-${suffix}`);
  const now=await serverTime(page),opensAt=new Date(now+3_600_000).toISOString(),closesAt=new Date(now+7_200_000).toISOString();
  await fillTiming(page,"发布开放时间（北京时间）",beijingTime(opensAt));await fillTiming(page,"发布截止时间（北京时间）",beijingTime(closesAt));await page.getByLabel("发布个人答题时长",{exact:true}).fill("30");
  const input=page.getByLabel("发布截止时间（北京时间）",{exact:true});await input.evaluate(el=>el.setAttribute("data-input-instance","timing-stable"));
  for(const[width,height]of[[1280,720],[1440,900],[1920,1080]]){await page.setViewportSize({width:width!,height:height!});for(const collapsed of[false,true]){await setCollapsed(page,collapsed);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await expect(input).toHaveAttribute("data-input-instance","timing-stable");await expect(input).toHaveValue(beijingTime(closesAt));await expect(page.getByLabel("发布个人答题时长",{exact:true})).toHaveValue("30");await input.scrollIntoViewIfNeeded();await page.screenshot({path:`test-results/live-task-timing-${width}-${collapsed?'compact':'expanded'}.png`,fullPage:true,animations:"disabled"});}}
  const request=page.waitForRequest(r=>r.method()==="POST"&&isPublish(new URL(r.url())));await confirmPublish(page);const sent=(await request).postDataJSON();expect(Date.parse(sent.opensAt)).toBe(Math.floor(Date.parse(opensAt)/1000)*1000);expect(Date.parse(sent.closesAt)).toBe(Math.floor(Date.parse(closesAt)/1000)*1000);expect(sent.timeLimitMinutes).toBe(30);
  const id=await taskId(page);await expect(page.getByText("待开始",{exact:true})).toBeVisible();await expect(page.locator(".timing-facts")).toContainText("30分钟（首次开始后）");await expect(page.locator(".timing-facts")).toContainText(`${beijingTime(closesAt)} 北京时间`);
  let reads=0;page.on("request",r=>{if(r.method()==="GET"&&new URL(r.url()).pathname===`/api/v1/teacher/tasks/${id}`)reads++;});
  await page.clock.setFixedTime(new Date("2099-01-01T00:00:00Z"));await page.clock.fastForward(90_000);await expect(page.getByText("待开始",{exact:true})).toBeVisible();expect(reads).toBe(0);
  await page.getByRole("button",{name:"刷新任务",exact:true}).click();await expect.poll(()=>reads).toBe(1);await expect(page.getByText("待开始",{exact:true})).toBeVisible();
  const detail=await readTask(page,id);expect(detail.status).toBe("open");expect(detail.availability).toBe("scheduled");expect(detail.timeLimitMinutes).toBe(30);
});

test("实际时间跨越开放与截止只派生availability，不写closed或伪造提交",async({page})=>{
  await login(page);const paper=await createPaper(page,`跨时限-${suffix}`);const classes=await page.request.get("/api/v1/teacher/classes?scope=teaching&status=active&pageSize=100");expect(classes.status()).toBe(200);const target=(await classes.json()).items.find((c:any)=>c.name==="验证一班");const now=await serverTime(page),id=randomUUID();
  const response=await page.request.post("/api/v1/teacher/tasks",{headers:await headers(page),data:{requestId:id,paperId:paper.id,expectedPaperUpdatedAt:paper.updatedAt,classIds:[target.id],title:`真实跨时限任务-${suffix}`,instructions:"",opensAt:new Date(now+5_000).toISOString(),closesAt:new Date(now+9_000).toISOString(),timeLimitMinutes:30}});expect(response.status()).toBe(201);
  await page.goto(`/live/teacher/tasks/${id}/overview`);await expect(page.getByText("待开始",{exact:true})).toBeVisible();await expect(page.getByText("开放中",{exact:true})).toBeVisible({timeout:12_000});await expect(page.getByText("已截止",{exact:true})).toBeVisible({timeout:12_000});
  const result=await readTask(page,id);expect(result.availability).toBe("expired");expect(result.status).toBe("open");expect(result.closedAt).toBeNull();expect(result.progress.submitted).toBe(0);
  await page.goto(`/live/teacher/tasks?status=open&keyword=${encodeURIComponent(`真实跨时限任务-${suffix}`)}`);await expect(page.locator(".el-table__body tbody tr")).toHaveCount(1);await expect(page.locator(".task-filters .el-select").first()).toContainText("未结束（含待开始/已截止）");await expect(page.locator(".el-table__body tbody tr")).toContainText("已截止");
});

test("刷新恢复未知发布后到期拒绝可调整时间重新选班，主动新编号成功",async({page})=>{
  page.on("dialog",dialog=>dialog.accept());await login(page);const paper=await createPaper(page,`到期恢复-${suffix}`);await start(page,paper.id,`到期恢复任务-${suffix}`);const closesAt=new Date(await serverTime(page)+5_000).toISOString();await fillTiming(page,"发布截止时间（北京时间）",beijingTime(closesAt));await page.getByLabel("发布个人答题时长",{exact:true}).fill("30");
  const bodies:any[]=[];let first=true;await page.route(url=>isPublish(url),async route=>{if(route.request().method()!=="POST")return route.continue();bodies.push(route.request().postDataJSON());if(first){first=false;await route.fulfill({status:503,json:{error:{code:"DEPENDENCY_UNAVAILABLE",message:"unknown before receipt"}}});}else await route.continue();});
  await confirmPublish(page);await expect(page.getByText(/发布结果尚未确认/)).toBeVisible();await page.reload();await expect(page.getByText(/仍可能有发布请求/)).toBeVisible();await expect.poll(()=>Date.now(),{timeout:10_000}).toBeGreaterThan(Date.parse(closesAt));
  await page.getByRole("button",{name:"同一请求重试",exact:true}).click();await page.getByRole("dialog",{name:"重试原发布请求",exact:true}).getByRole("button",{name:"同一请求重试",exact:true}).click();await expect(page.getByText(/服务器确认原请求未建立任务/)).toBeVisible();expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
  await expect(page.getByRole("checkbox",{name:"发布给验证一班",exact:true})).toBeEnabled();await expect(page.getByLabel("发布个人答题时长",{exact:true})).toHaveValue("30");await expect(page.getByRole("textbox",{name:"发布任务名称",exact:true})).toHaveValue(`到期恢复任务-${suffix}`);
  await fillTiming(page,"发布截止时间（北京时间）",beijingTime(new Date(await serverTime(page)+3_600_000).toISOString()));await page.getByRole("checkbox",{name:"发布给验证一班",exact:true}).press("Space");expect(bodies).toHaveLength(2);await confirmPublish(page);const id=await taskId(page);expect(bodies).toHaveLength(3);expect(id).not.toBe(bodies[0].requestId);expect((await readTask(page,id)).timeLimitMinutes).toBe(30);
});
