import { randomBytes, randomUUID } from 'node:crypto';
import { test, expect, type BrowserContext, type Page } from '@playwright/test';
import type { PaperDetail, PaperSaveResult } from '../src/live/papers/types';
import type { StudentView } from '../src/live/student/types';
const baseURL=process.env.QINGJUAN_E2E_BASE_URL||'http://127.0.0.1:5180';
const teacher={login:process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,password:process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD};
const student={login:process.env.QINGJUAN_E2E_STUDENT_LOGIN,password:process.env.QINGJUAN_E2E_STUDENT_PASSWORD};
const studentB={login:process.env.QINGJUAN_E2E_STUDENT_B_LOGIN,password:process.env.QINGJUAN_E2E_STUDENT_B_PASSWORD};
const serialized=process.env.QINGJUAN_E2E_STUDENT_FIXTURE;
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE!=='1'||!serialized||![teacher,student,studentB].every(c=>c.login&&c.password),'只使用临时库和注入的学生夹具');
test.setTimeout(90_000);const fixture=serialized?JSON.parse(serialized):{},suffix=randomBytes(4).toString('hex');
async function login(page:Page,credentials=student){await page.goto('/live/login');await page.getByLabel('账号',{exact:true}).fill(credentials.login!);await page.getByLabel('密码',{exact:true}).fill(credentials.password!);await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page.getByTestId('live-identity')).toBeVisible();}
async function headers(context:BrowserContext){const me=await context.request.get('/api/v1/me');expect(me.status()).toBe(200);return{'X-CSRF-Token':(await me.json()).csrfToken,Origin:baseURL,Referer:`${baseURL}/live/teacher/tasks`};}
async function publish(context:BrowserContext,title:string,timing:Record<string,unknown>={},paperId=fixture.paperId){const response=await context.request.get(`/api/v1/teacher/papers/${paperId}`);expect(response.status()).toBe(200);const paper=await response.json();const result=await context.request.post('/api/v1/teacher/tasks',{headers:await headers(context),data:{requestId:randomUUID(),paperId:paper.id,expectedPaperUpdatedAt:paper.updatedAt,classIds:[fixture.classId],title,instructions:'独立完成五题型验证',...timing}});expect(result.status()).toBe(201);return(await result.json()).task;}
async function singleChoicePaper(context: BrowserContext, count: number) {
  const original = await context.request.get(`/api/v1/teacher/papers/${fixture.paperId}`);
  expect(original.status()).toBe(200);
  const paper: PaperDetail = await original.json();
  const item = paper.items[0]!;
  const { questionType, options, blankCount, referenceAnswer, rubric, knowledgePointIds } = item.content;
  const items = Array.from({ length: count }, (_, index) => ({
    paperItemId: null,
    clientItemKey: `student-navigation-${index + 1}`,
    sourceQuestionId: null,
    order: index + 1,
    score: item.score,
    content: {
      questionType, subject: paper.subject, options, blankCount, referenceAnswer, rubric, knowledgePointIds,
      stem: [{ type: 'text', text: `第${index + 1}题测试题干` }],
    },
  }));
  const created = await context.request.post('/api/v1/teacher/papers', {
    headers: await headers(context),
    data: { title: `单选布局验证-${randomUUID()}`, subject: paper.subject, description: '学生答题隔离测试', items },
  });
  expect(created.status(), await created.text()).toBe(201);
  const result: PaperSaveResult = await created.json();
  return result.paper.id;
}
async function begin(page:Page,id:string){await page.goto(`/live/student/tasks/${id}`);await page.getByRole('button',{name:'开始答题',exact:true}).click();await expect(page).toHaveURL(new RegExp(`/student/tasks/${id}/answer\\?q=`));await expect(page.locator('.student-question-meta')).toBeVisible();}
async function choose(page:Page,order:number){await page.getByTestId(`student-question-${order}`).click();await expect(page.locator('.student-question-meta')).toContainText(`第${order}题`);}
async function saved(page:Page){await expect(page.locator('.student-answer-bar')).toContainText('已保存至服务器');}
async function studentView(page: Page, id: string): Promise<StudentView> {
  const response = await page.request.get(`/api/v1/student/tasks/${id}`);
  expect(response.status()).toBe(200);
  return response.json();
}
let teacherContext:BrowserContext;
test.beforeEach(async({browser})=>{teacherContext=await browser.newContext({baseURL});await login(await teacherContext.newPage(),teacher);});
test.afterEach(async()=>{await teacherContext.close();});

const card=(page:Page,order:number)=>page.getByTestId(`student-question-${order}`);
async function current(page:Page,order:number){await expect(page.getByTestId('student-current-question')).toHaveAttribute('data-question-order',String(order));}

test('首次单选判断自动下一题，回看改选停留，键盘焦点随题移动',async({page})=>{
 const task=await publish(teacherContext,`自动前进-${suffix}`);await login(page);await page.bringToFront();await begin(page,task.taskId);
 await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await current(page,2);await expect(card(page,1)).toHaveAttribute('data-answer-status','complete');
 await expect(page.getByRole('region',{name:'第2题作答区',exact:true})).toBeFocused();await page.keyboard.press('Tab');await expect(page.getByRole('checkbox',{name:'选项A',exact:true})).toBeFocused();
 await choose(page,1);await page.getByRole('radio',{name:'选项B',exact:true}).press('Space');await page.waitForTimeout(650);await current(page,1);await expect(page.getByRole('radio',{name:'选项B',exact:true})).toBeChecked();
 await choose(page,3);await page.getByRole('radio',{name:'错误',exact:true}).press('Space');await current(page,4);await expect(card(page,3)).toHaveAttribute('data-answer-status','complete');await expect(page.getByRole('button',{name:'保存答案',exact:true})).toHaveCount(0);
});

test('多选填空简答不自动前进，清空和部分填写正确标注',async({page})=>{
 const task=await publish(teacherContext,`内容状态-${suffix}`);await login(page);await begin(page,task.taskId);await choose(page,2);
 const option=page.getByRole('checkbox',{name:'选项A',exact:true});await option.press('Space');await expect(card(page,2)).toHaveAttribute('data-answer-status','complete');await page.waitForTimeout(550);await current(page,2);await option.press('Space');await expect(card(page,2)).toHaveAttribute('data-answer-status','empty');
 await choose(page,4);await page.getByLabel('第1空答案',{exact:true}).fill('水');await expect(card(page,4)).toHaveAttribute('data-answer-status','partial');await page.getByLabel('第2空答案',{exact:true}).fill('温度');await expect(card(page,4)).toHaveAttribute('data-answer-status','complete');await page.waitForTimeout(550);await current(page,4);
 await page.getByLabel('第1空答案',{exact:true}).fill('');await page.getByLabel('第2空答案',{exact:true}).fill('');await expect(card(page,4)).toHaveAttribute('data-answer-status','empty');
 await choose(page,5);await page.getByLabel('简答题答案',{exact:true}).fill(' \n ');await expect(card(page,5)).toHaveAttribute('data-answer-status','empty');await page.getByLabel('简答题答案',{exact:true}).fill('保持条件不变');await expect(card(page,5)).toHaveAttribute('data-answer-status','complete');await page.waitForTimeout(550);await current(page,5);await expect(page.getByTestId('student-answer-progress')).toContainText('1 / 5');
});

test('慢保存不阻塞切题，未知回执独立标注，正式交卷等待处理',async({page})=>{
 const task=await publish(teacherContext,`慢网切题-${suffix}`);await login(page);await begin(page,task.taskId);let release!:()=>void,captured!:()=>void;const gate=new Promise<void>(r=>release=r),seen=new Promise<void>(r=>captured=r);let writes=0,submits=0;
 page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/submit'))submits++;});
 await page.route('**/api/v1/student/tasks/*/answers/*',async route=>{if(route.request().method()!=='PUT')return route.continue();writes++;const response=await route.fetch();if(writes===1){captured();await gate;await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'回执待确认'}}});}else await route.fulfill({response});});
 await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await seen;await current(page,2);await expect(card(page,1)).toHaveAttribute('data-save-state','saving');await page.getByRole('checkbox',{name:'选项A',exact:true}).press('Space');await choose(page,4);expect(writes).toBe(1);release();
 await expect(card(page,1)).toHaveAttribute('data-save-state','unknown');await expect(card(page,2)).toHaveAttribute('data-save-state','saved');await choose(page,1);await expect(page.getByRole('radio',{name:'选项A',exact:true})).toBeChecked();
 await choose(page,3);await page.getByRole('radio',{name:'正确',exact:true}).press('Space');await current(page,4);
 await page.getByLabel('第1空答案',{exact:true}).fill('水');await page.getByLabel('第2空答案',{exact:true}).fill('温度');
 await choose(page,5);await page.getByLabel('简答题答案',{exact:true}).fill('保持条件不变');
 await expect(card(page,5)).toHaveAttribute('data-save-state','saved');
 await expect(card(page,1)).toHaveAttribute('data-save-state','unknown');
 const confirmedWrites = writes;
 await page.getByRole('button',{name:'检查并交卷',exact:true}).click();await page.getByRole('button',{name:'确认交卷',exact:true}).click();expect(submits).toBe(0);await page.getByRole('button',{name:'返回检查',exact:true}).click();await choose(page,1);await page.getByRole('button',{name:'只核对服务器',exact:true}).click();await expect(card(page,1)).toHaveAttribute('data-save-state','saved');expect(writes).toBe(confirmedWrites);
});

test('手动定位和交卷检查立即取消自动切题',async({page})=>{
 const task=await publish(teacherContext,`取消自动切题-${suffix}`);await login(page);await begin(page,task.taskId);await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await choose(page,4);await page.waitForTimeout(600);await current(page,4);
 await page.getByLabel('第1空答案',{exact:true}).fill('水');await page.getByLabel('第2空答案',{exact:true}).fill('温度');
 await choose(page,2);await page.getByRole('checkbox',{name:'选项A',exact:true}).press('Space');
 await choose(page,5);await page.getByLabel('简答题答案',{exact:true}).fill('保持条件不变');
 await choose(page,3);await page.getByRole('radio',{name:'正确',exact:true}).press('Space');await page.getByRole('button',{name:'检查并交卷',exact:true}).click();await page.waitForTimeout(600);await current(page,3);await expect(page.getByRole('dialog',{name:'交卷检查',exact:true})).toBeVisible();await page.getByRole('button',{name:'返回检查',exact:true}).click();await current(page,3);
});

test('离页三选期间不自动切题，取消后保留本题答案',async({page})=>{
 const task=await publish(teacherContext,`离页取消跳题-${suffix}`);await login(page);await begin(page,task.taskId);await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await page.getByRole('link',{name:'← 我的试卷',exact:true}).click();const dialog=page.getByRole('dialog',{name:'还有未保存的答案',exact:true});await expect(dialog).toBeVisible();await page.waitForTimeout(650);await current(page,1);await dialog.getByRole('button',{name:'取消',exact:true}).click();await expect(page.getByRole('radio',{name:'选项A',exact:true})).toBeChecked();await page.waitForTimeout(500);await current(page,1);
});

test('最后一道单选不自动交卷，仍需明确检查确认',async({page})=>{
 const task=await publish(teacherContext,`末题确认-${suffix}`,{},await singleChoicePaper(teacherContext,1));await login(page);await begin(page,task.taskId);let submits=0;page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/submit'))submits++;});await expect(page.getByRole('button',{name:'检查并交卷',exact:true})).toHaveCount(0);await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await page.waitForTimeout(650);await current(page,1);await expect(card(page,1)).toHaveAttribute('data-answer-status','complete');await expect(page.getByRole('dialog')).toHaveCount(0);expect(submits).toBe(0);
 await page.getByRole('button',{name:'检查并交卷',exact:true}).click();await page.getByRole('button',{name:'确认交卷',exact:true}).click();await expect(page.getByTestId('live-student-receipt')).toBeVisible();expect(submits).toBe(1);
});

test('个人截止读回取消自动切题并停止新保存',async({page})=>{
 const task=await publish(teacherContext,`到期取消切题-${suffix}`,{timeLimitMinutes:1});await login(page);await begin(page,task.taskId);const path=`/api/v1/student/tasks/${task.taskId}`;
 await page.route(url=>url.pathname===path,async route=>{const response=await route.fetch(),value=await response.json();Object.assign(value,{serverNow:value.effectiveDeadlineAt,readOnly:true,canSave:false,canSubmit:false,autoSubmitPending:true});await route.fulfill({response,json:value});});let writes=0;page.on('request',r=>{if(r.method()==='PUT'&&r.url().includes(path+'/answers/'))writes++;});await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await expect(page.getByRole('radio',{name:'选项A',exact:true})).toBeDisabled();await page.waitForTimeout(650);await current(page,1);expect(writes).toBe(0);
});

test('常见桌面尺寸下答题卡状态、计时与卡片下方交卷入口可见', async ({ page }) => {
  const task = await publish(teacherContext, `桌面状态布局-${suffix}`);
  await login(page);
  await begin(page, task.taskId);
  await page.getByRole('radio', { name: '选项A', exact: true }).press('Space');
  await current(page, 2);
  await choose(page, 4);
  await page.getByLabel('第1空答案', { exact: true }).fill('部分填写');

  const answerCard = page.getByRole('complementary', { name: '答题卡', exact: true });
  const reviewRegion = page.getByTestId('student-review-region');
  const review = page.getByRole('button', { name: '检查并交卷', exact: true });
  await expect(page.getByRole('button', { name: /^(上一题|下一题)$/ })).toHaveCount(0);
  await expect(card(page, 1)).toContainText('已答');
  await expect(card(page, 2)).toContainText('未答');
  await expect(card(page, 4)).toContainText('未完成');
  await expect(review).toHaveCount(0);

  await choose(page, 2);
  await page.getByRole('checkbox', { name: '选项A', exact: true }).press('Space');
  await choose(page, 3);
  await page.getByRole('radio', { name: '正确', exact: true }).press('Space');
  await current(page, 4);
  await choose(page, 5);
  await page.getByLabel('简答题答案', { exact: true }).fill('保持条件不变');
  await expect(review).toHaveCount(0);
  await choose(page, 4);
  const lastBlank = page.getByLabel('第2空答案', { exact: true });
  await lastBlank.fill('温度');
  await expect(review).toBeVisible();
  await lastBlank.fill('');
  await expect(review).toHaveCount(0);
  await lastBlank.fill('温度');
  await expect(answerCard.locator('xpath=following-sibling::*[1]').and(reviewRegion)).toHaveCount(1);

  const sizes = [[1024, 640], [1280, 720], [1440, 900], [1920, 1080]] as const;
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await expect(card(page, 1)).toContainText('已答');
    await expect(card(page, 2)).toContainText('已答');
    await expect(card(page, 4)).toContainText('已答');
    await expect(page.getByRole('timer')).toBeInViewport();
    await expect(answerCard).toBeInViewport();
    await expect(review).toBeInViewport();

    const cardBox = (await answerCard.boundingBox())!;
    const reviewBox = (await review.boundingBox())!;
    expect(Math.abs(reviewBox.x - cardBox.x)).toBeLessThanOrEqual(2);
    expect(Math.abs(reviewBox.width - cardBox.width)).toBeLessThanOrEqual(2);
    const gap = reviewBox.y - cardBox.y - cardBox.height;
    expect(gap).toBeGreaterThanOrEqual(24);
    await page.screenshot({ path: `test-results/live-student-navigation-${width}.png`, fullPage: true, animations: 'disabled' });
  }
});

test('70 题答题卡可独立滚到底部，最后一题答完后滚动不会触发交卷', async ({ page }) => {
  const task = await publish(teacherContext, `长卷交卷区-${suffix}`, {}, await singleChoicePaper(teacherContext, 70));
  await page.setViewportSize({ width: 1280, height: 720 });
  await login(page);
  await begin(page, task.taskId);
  const scroll = page.getByTestId('student-question-scroll');
  const review = page.getByRole('button', { name: '检查并交卷', exact: true });
  const dialog = page.getByRole('dialog', { name: '交卷检查', exact: true });
  await expect(card(page, 70)).toBeAttached();
  await expect(review).toHaveCount(0);

  const draft = await studentView(page, task.taskId);
  if (draft.answerStatus !== 'draft') throw new Error('长卷测试需要已开始的答卷');
  const requestHeaders = await headers(page.context());
  for (const question of draft.questions.slice(0, -1)) {
    const response = await page.request.put(`/api/v1/student/tasks/${task.taskId}/answers/${question.paperItemId}`, {
      headers: requestHeaders,
      data: { expectedVersion: 0, answerContent: 'A' },
    });
    expect(response.status(), await response.text()).toBe(201);
  }

  await page.reload();
  await expect(page.getByTestId('student-answer-progress')).toContainText('69 / 70');
  await expect(review).toHaveCount(0);
  await scroll.hover();
  await page.mouse.wheel(0, 2_000);
  await expect(card(page, 70)).toBeInViewport();
  await expect(dialog).toHaveCount(0);
  await choose(page, 70);
  await page.getByRole('radio', { name: '选项A', exact: true }).press('Space');
  await saved(page);
  await expect(review).toBeInViewport();
  await expect(page.getByTestId('student-review-region')).toContainText('检查并交卷');
  const scrollBox = (await scroll.boundingBox())!;
  const reviewBox = (await review.boundingBox())!;
  expect(reviewBox.y - scrollBox.y - scrollBox.height).toBeGreaterThanOrEqual(24);
  await scroll.hover();
  await page.mouse.wheel(0, -2_000);
  await expect(card(page, 1)).toBeInViewport();
  await page.mouse.wheel(0, 2_000);
  await expect(card(page, 70)).toBeInViewport();
  await choose(page, 70);
  await expect(dialog).toHaveCount(0);

  const previousScrollTop = await scroll.evaluate(element => element.scrollTop);
  const touch = await page.context().newCDPSession(page);
  const x = Math.round(scrollBox.x + scrollBox.width / 2);
  const startY = Math.round(scrollBox.y + scrollBox.height - 18);
  const endY = Math.round(reviewBox.y + reviewBox.height / 2);
  await touch.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 1 });
  try {
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y: startY }] });
    for (const fraction of [0.25, 0.5, 0.75, 1]) {
      const y = Math.round(startY + (endY - startY) * fraction);
      await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y }] });
    }
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect.poll(() => scroll.evaluate(element => element.scrollTop)).toBeLessThan(previousScrollTop);
    await expect(dialog).toHaveCount(0);
  } finally {
    await touch.send('Emulation.setTouchEmulationEnabled', { enabled: false });
    await touch.detach();
  }
});
