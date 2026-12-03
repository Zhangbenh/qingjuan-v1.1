import { randomBytes, randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { test, expect, type BrowserContext, type Page } from '@playwright/test';
import type { Submission } from '../src/live/grading/types';
const baseURL=process.env.QINGJUAN_E2E_BASE_URL||'http://127.0.0.1:5180';
const teacher={login:process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,password:process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD};
const student={login:process.env.QINGJUAN_E2E_STUDENT_LOGIN,password:process.env.QINGJUAN_E2E_STUDENT_PASSWORD};
const studentB={login:process.env.QINGJUAN_E2E_STUDENT_B_LOGIN,password:process.env.QINGJUAN_E2E_STUDENT_B_PASSWORD};
const serialized=process.env.QINGJUAN_E2E_STUDENT_FIXTURE;
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE!=='1'||!serialized||![teacher,student,studentB].every(c=>c.login&&c.password),'只使用临时库和注入的学生夹具');
test.setTimeout(90_000);const fixture=serialized?JSON.parse(serialized):{},suffix=randomBytes(4).toString('hex');
async function submitLogin(page:Page,credentials=student){await page.getByLabel('账号',{exact:true}).fill(credentials.login!);await page.getByLabel('密码',{exact:true}).fill(credentials.password!);await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page.getByTestId('live-identity')).toBeVisible();}
async function login(page:Page,credentials=student){await page.goto('/live/login');await submitLogin(page,credentials);}
async function headers(context:BrowserContext){const me=await context.request.get('/api/v1/me');expect(me.status()).toBe(200);return{'X-CSRF-Token':(await me.json()).csrfToken,Origin:baseURL,Referer:`${baseURL}/live/teacher/tasks`};}
async function publish(context:BrowserContext,title:string,timing:Record<string,unknown>={},paperId=fixture.paperId){const response=await context.request.get(`/api/v1/teacher/papers/${paperId}`);expect(response.status()).toBe(200);const paper=await response.json();const result=await context.request.post('/api/v1/teacher/tasks',{headers:await headers(context),data:{requestId:randomUUID(),paperId:paper.id,expectedPaperUpdatedAt:paper.updatedAt,classIds:[fixture.classId],title,instructions:'独立完成五题型验证',...timing}});expect(result.status()).toBe(201);return(await result.json()).task;}
async function privatePaper(context:BrowserContext){
 const original=await context.request.get(`/api/v1/teacher/papers/${fixture.paperId}`);expect(original.status()).toBe(200);const paper=await original.json();const image=await context.request.get(`/api/v1/media/${fixture.mediaId}/content`);expect(image.status()).toBe(200);const upload=await context.request.post('/api/v1/teacher/media',{headers:await headers(context),multipart:{file:{name:'private-student-image.png',mimeType:'image/png',buffer:await image.body()}}});expect(upload.status()).toBe(201);const mediaId=(await upload.json()).mediaId;
 const blocks=(value:any[])=>value.map(block=>block.type==='image'?{...block,mediaId}:block);const items=paper.items.map((item:any,index:number)=>({paperItemId:null,clientItemKey:`own-${index}`,sourceQuestionId:null,order:index+1,score:item.score,explanation:index===0?reviewExplanation:undefined,content:{questionType:item.content.questionType,subject:paper.subject,stem:blocks(item.content.stem),options:item.content.options.map((option:any)=>({id:option.id,content:blocks(option.content)})),blankCount:item.content.blankCount,referenceAnswer:item.content.referenceAnswer,rubric:item.content.rubric,knowledgePointIds:item.content.knowledgePointIds}}));const created=await context.request.post('/api/v1/teacher/papers',{headers:await headers(context),data:{title:`独立题图卷-${randomUUID()}`,subject:paper.subject,description:'每个权限用例单独图片，不依赖其他任务',items}});expect(created.status(),await created.text()).toBe(201);return{paperId:(await created.json()).paper.id,mediaId};
}
async function begin(page:Page,id:string){await page.goto(`/live/student/tasks/${id}`);await page.getByRole('button',{name:'开始答题',exact:true}).click();await expect(page).toHaveURL(new RegExp(`/student/tasks/${id}/answer\\?q=`));await expect(page.locator('.student-question-meta')).toBeVisible();}
async function choose(page:Page,order:number){await page.getByTestId(`student-question-${order}`).click();await expect(page.locator('.student-question-meta')).toContainText(`第${order}题`);}
async function completeFiveQuestionPaper(page: Page) {
  await choose(page, 1);
  await page.getByRole('radio', { name: '选项A', exact: true }).press('Space');
  await choose(page, 2);
  await page.getByRole('checkbox', { name: '选项A', exact: true }).press('Space');
  await page.getByRole('checkbox', { name: '选项C', exact: true }).press('Space');
  await choose(page, 3);
  await page.getByRole('radio', { name: '正确', exact: true }).press('Space');
  await choose(page, 4);
  await page.getByLabel('第1空答案', { exact: true }).fill('水');
  await page.getByLabel('第2空答案', { exact: true }).fill('温度');
  await choose(page, 5);
  await page.getByLabel('简答题答案', { exact: true }).fill('依据实验说明');
}
async function saved(page:Page){await expect(page.locator('.student-answer-bar')).toContainText('已保存至服务器');}
async function studentView(page:Page,id:string){const r=await page.request.get(`/api/v1/student/tasks/${id}`);expect(r.status()).toBe(200);return r.json();}
const reviewExplanation = '这一题应根据题干条件逐项判断。\n选项甲符合题意。';
let teacherContext:BrowserContext;
test.beforeEach(async({browser})=>{teacherContext=await browser.newContext({baseURL});await login(await teacherContext.newPage(),teacher);});
test.afterEach(async()=>{await teacherContext.close();});

test('我的试卷默认收起筛选，直接显示说明，点击开始才计时', async ({ page }) => {
  const title = `任务入口-${suffix}`;
  const endedTitle = `已结束试卷-${suffix}`;
  const instructions = '独立完成五题型验证。\n答题前请仔细审题。';
  const task = await publish(teacherContext, title, { timeLimitMinutes: 30, instructions });
  const ended = await publish(teacherContext, endedTitle);
  const closed = await teacherContext.request.post(`/api/v1/teacher/tasks/${ended.taskId}/close`, {
    headers: await headers(teacherContext),
  });
  expect(closed.status()).toBe(200);

  const taskPath = `/live/student/tasks/${task.taskId}`;
  const listPath = '/api/v1/student/tasks';
  const startPath = `${listPath}/${task.taskId}/start`;
  const listInstructionFlags: (string | null)[] = [];
  let detailReads = 0;
  let starts = 0;
  page.on('request', request => {
    const url = new URL(request.url());
    if (request.method() === 'GET' && url.pathname === listPath) {
      listInstructionFlags.push(url.searchParams.get('includeInstructions'));
    }
    if (request.method() === 'GET' && url.pathname.startsWith(`${listPath}/`)) detailReads++;
    if (request.method() === 'POST' && url.pathname === startPath) starts++;
  });
  await login(page);
  await expect(page.getByRole('heading', { name: '我的试卷', exact: true })).toBeVisible();
  const row = page.getByRole('row').filter({ has: page.getByText(title, { exact: true }) });
  const endedRow = page.getByRole('row').filter({ has: page.getByText(endedTitle, { exact: true }) });
  const filter = page.getByRole('button', { name: '筛选', exact: true });
  const keyword = page.getByRole('textbox', { name: '我的试卷关键词', exact: true });
  await expect(filter).toHaveAttribute('aria-expanded', 'false');
  expect(await filter.evaluate(button => button.getBoundingClientRect().height)).toBeGreaterThanOrEqual(34);
  await expect(keyword).not.toBeVisible();
  for (const name of ['题量', '满分', '限时', '说明']) {
    await expect(page.getByRole('columnheader', { name, exact: true })).toBeVisible();
  }
  await expect(row.getByRole('cell', { name: '5题', exact: true })).toBeVisible();
  await expect(row.getByRole('cell', { name: '25分', exact: true })).toBeVisible();
  await expect(row.getByRole('cell', { name: /^30\s*分钟\s*开始后计时$/ })).toBeVisible();
  await expect(row.getByRole('cell', { name: '可开始', exact: true })).toBeVisible();
  const noteCell = row.getByRole('cell').filter({ has: page.getByText(instructions, { exact: true }) });
  const note = noteCell.getByText(instructions, { exact: true });
  await expect(note).toBeVisible();
  expect((await note.textContent())?.trim()).toBe(instructions);
  await expect(note).toHaveCSS('white-space', 'pre-wrap');
  await expect(row.getByRole('button', { name: '答题说明', exact: true })).toHaveCount(0);
  await expect(page).toHaveURL(url => url.pathname === '/live/student/tasks');
  expect(listInstructionFlags).toEqual(['true']);
  expect(detailReads).toBe(0);
  expect(starts).toBe(0);
  await expect(endedRow.getByRole('cell', { name: '已结束 · 未提交', exact: true })).toBeVisible();
  await expect(endedRow.getByRole('link', { name: '查看任务', exact: true })).toBeVisible();
  await expect(endedRow.getByRole('button', { name: '开始答题', exact: true })).toHaveCount(0);

  await filter.click();
  await expect(filter).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('combobox', { name: '我的作答状态', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '刷新', exact: true })).toBeVisible();
  await keyword.fill(title);
  await page.getByRole('button', { name: '查询试卷', exact: true }).click();
  await expect(filter).toHaveAttribute('aria-expanded', 'false');
  await expect(keyword).not.toBeVisible();
  await expect(page).toHaveURL(url => url.pathname === '/live/student/tasks' && url.searchParams.get('keyword') === title);
  await expect(endedRow).toHaveCount(0);
  await filter.click();
  await expect(keyword).toHaveValue(title);

  await expect(note).toBeVisible();
  expect(listInstructionFlags).toEqual(['true', 'true']);
  expect(detailReads).toBe(0);
  expect(await studentView(page, task.taskId)).toMatchObject({ answerStatus: 'not_started', startedAt: null, questions: [] });
  expect(starts).toBe(0);
  await row.getByRole('button', { name: '开始答题', exact: true }).click();
  await expect(page).toHaveURL(url => url.pathname === `${taskPath}/answer`);
  expect(starts).toBe(1);
  const attempt = await studentView(page, task.taskId);
  expect(attempt.startedAt).toBeTruthy();

  await page.getByRole('link', { name: '← 我的试卷', exact: true }).click();
  await row.getByRole('link', { name: '继续答题', exact: true }).click();
  await expect(page).toHaveURL(url => url.pathname === `${taskPath}/answer`);
  expect(starts).toBe(1);
  expect((await studentView(page, task.taskId)).startedAt).toBe(attempt.startedAt);

  await completeFiveQuestionPaper(page);
  await page.getByRole('button', { name: '检查并交卷', exact: true }).click();
  await page.getByRole('button', { name: '确认交卷', exact: true }).click();
  await expect(page.getByTestId('live-student-receipt')).toBeVisible();
  await page.getByRole('button', { name: '返回我的试卷', exact: true }).click();
  await expect(row.getByRole('cell', { name: '已提交', exact: true })).toBeVisible();
  await row.getByRole('link', { name: '查看回执', exact: true }).click();
  await expect(page).toHaveURL(url => url.pathname === `${taskPath}/receipt`);
});

test('五题型图文真实答题、提交回执与阅卷后错题回顾，三个桌面尺寸',async({page})=>{
 const asset=await privatePaper(teacherContext),task=await publish(teacherContext,`学生闭环-${suffix}`,{},asset.paperId);await login(page);await expect(page).toHaveURL(/\/live\/student\/tasks$/);await expect(page.getByTestId('live-sidebar')).toHaveCount(0);await begin(page,task.taskId);await expect(page.locator('.student-question img')).toHaveCount(2);await page.getByRole('radio',{name:'选项B',exact:true}).press('Space');await choose(page,2);await page.getByRole('checkbox',{name:'选项A',exact:true}).press('Space');await page.getByRole('checkbox',{name:'选项C',exact:true}).press('Space');await choose(page,3);await page.getByRole('radio',{name:'正确',exact:true}).press('Space');await choose(page,4);await page.getByLabel('第1空答案',{exact:true}).fill('水');await page.getByLabel('第2空答案',{exact:true}).fill('温度');await choose(page,5);await page.getByLabel('简答题答案',{exact:true}).fill('依据实验说明');await saved(page);await page.reload();await expect(page.locator('.student-question-meta')).toContainText('第5题');await expect(page.getByLabel('简答题答案',{exact:true})).toHaveValue('依据实验说明');
 for(const[width,height]of[[1280,720],[1440,900],[1920,1080]]){await page.setViewportSize({width:width!,height:height!});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await expect(page.getByRole('button',{name:'检查并交卷',exact:true})).toBeInViewport();await page.screenshot({path:`test-results/live-student-answer-${width}.png`,fullPage:true,animations:'disabled'});}
 const detail = await studentView(page, task.taskId);
 expect(JSON.stringify(detail)).not.toMatch(/referenceAnswer|explanation|rubric|gradingDraft|knowledgePointIds/);
 expect(detail.answers).toHaveLength(5);
 const receiptPath = `/live/student/tasks/${task.taskId}/receipt`;
 const receiptRead = () => page.waitForResponse(response => {
   const url = new URL(response.url());
   return response.request().method() === 'GET' &&
     url.pathname === `/api/v1/student/tasks/${task.taskId}/receipt` &&
     url.searchParams.get('includeReviewPath') === 'true';
 });
 const receipt = page.getByTestId('live-student-receipt');
 const percentScore = receipt.getByTestId('student-receipt-percent');
 const rawScore = receipt.getByTestId('student-receipt-raw');
 const reviewLayout = page.getByTestId('student-review-layout');
 const reviewDetails = reviewLayout.getByTestId('student-review-question-detail');
 const knowledge = reviewLayout.getByTestId('student-review-knowledge');
 async function expectGrading() {
   await expect(receipt.getByText('阅卷中', { exact: true })).toBeVisible();
   await expect(percentScore).toHaveCount(0);
   await expect(rawScore).toHaveCount(0);
   await expect(reviewDetails).toHaveCount(0);
   await expect(knowledge).toHaveCount(0);
   await expect(page.getByText('参考答案', { exact: true })).toHaveCount(0);
 }
 await page.getByRole('button', { name: '检查并交卷', exact: true }).click();
 await expect(page.getByRole('dialog', { name: '交卷检查', exact: true })).toContainText('已完整作答5题');
 const pendingRead = receiptRead();
 await page.getByRole('button', { name: '确认交卷', exact: true }).click();
 await expect(page).toHaveURL(url => url.pathname === receiptPath);
 const pendingResponse = await pendingRead;
 expect(pendingResponse.status()).toBe(200);
 expect(await pendingResponse.json()).toMatchObject({ result: { status: 'grading' }, review: null });
 await expect(receipt).toContainText('本人主动交卷');
 await expect(receipt.getByText('本次成绩', { exact: true })).toBeVisible();
 await expectGrading();

 const submitted = await studentView(page, task.taskId);
 expect(submitted.questions).toBeUndefined();
 expect(submitted.answers).toBeUndefined();
 const image = await page.request.get(`/api/v1/media/${asset.mediaId}/content`);
 expect([403, 404]).toContain(image.status());
 const teacherTaskPath = `/api/v1/teacher/tasks/${task.taskId}`;
 const collect = await teacherContext.request.get(`${teacherTaskPath}/collection`);
 expect(collect.status()).toBe(200);
 const row = (await collect.json()).items.find((r: any) => r.student.studentId === fixture.studentAId);
 expect(row).toMatchObject({ answerStatus: 'submitted', gradedCount: 3, totalScore: null });

 const submissionResponse = await teacherContext.request.get(`${teacherTaskPath}/submissions/${row.taskStudentId}`);
 expect(submissionResponse.status()).toBe(200);
 const submission: Submission = await submissionResponse.json();
 expect(submission.answers.map(answer => [answer.order, answer.score])).toEqual([[1, 0], [2, 5], [3, 5], [4, null], [5, null]]);
 const gradingHeaders = await headers(teacherContext);
 async function grade(order: number, score: number) {
   const answer = submission.answers.find(item => item.order === order)!;
   const response = await teacherContext.request.put(`${teacherTaskPath}/answers/${answer.answerId}/grade`, {
     headers: gradingHeaders,
     data: { score, comment: '', expectedVersion: answer.version },
   });
   expect(response.status(), await response.text()).toBe(200);
 }
 await grade(4, 2);
 const partialRead = receiptRead();
 await page.reload();
 const partialResponse = await partialRead;
 expect(partialResponse.status()).toBe(200);
 expect(await partialResponse.json()).toMatchObject({ result: { status: 'grading' }, review: null });
 await expectGrading();
 await grade(5, 3);
 expect((await studentView(page, task.taskId)).taskStatus).toBe('open');

 await page.getByRole('button', { name: '返回我的试卷', exact: true }).click();
 const submittedRow = page.getByRole('row').filter({ has: page.getByText(task.title, { exact: true }) });
 const viewReceipt = submittedRow.getByRole('link', { name: '查看回执', exact: true });
 await expect(viewReceipt).toBeVisible();
 await expect(submittedRow.getByText('查看成绩', { exact: true })).toHaveCount(0);
 const gradedRead = receiptRead();
 await viewReceipt.click();
 await expect(page).toHaveURL(url => url.pathname === receiptPath);
 const gradedResponse = await gradedRead;
 expect(gradedResponse.status()).toBe(200);
 const graded = await gradedResponse.json();
 expect(graded.result).toEqual({ status: 'graded', totalScore: 15, fullScore: 25 });
 expect(graded.review).toMatchObject([
   { question: { order: 1, questionType: 'single' }, answerContent: 'B', referenceAnswer: 'A', explanation: reviewExplanation, score: 0 },
   { question: { order: 4, questionType: 'blank' }, score: 2 },
   { question: { order: 5, questionType: 'essay' }, score: 3 },
 ]);
 expect(JSON.stringify(graded.review)).not.toMatch(/rubric|gradingDraft|knowledgePointIds/);
 const pointNames = ['观察', '控制变量'];
 for (const item of graded.review) {
   expect(item.knowledgePoints).toHaveLength(2);
   expect(item.knowledgePoints).toEqual(expect.arrayContaining(pointNames.map(name => ({
     id: expect.any(String), name, lessonName: '第1课验证课',
     path: { unitId: expect.any(String), unitName: '验证单元', unitOrder: 1,
       lessonId: expect.any(String), lessonOrder: 1, pointOrder: 1 },
   }))));
 }
 await expect(percentScore).toHaveText(/^60\s*分$/);
 await expect(rawScore).toHaveText(/^原卷得分\s*15\s*\/\s*25$/);
 await expect(reviewLayout.getByRole('heading', { name: '错题回顾', exact: true })).toBeVisible();
 await expect(reviewLayout.getByText('3 道失分题', { exact: true })).toBeVisible();
 await expect(reviewDetails).toHaveCount(6);
 for (const name of pointNames) {
   const group = reviewLayout.getByRole('region', { name, exact: true });
   await expect(group.getByTestId('student-review-original').getByText(/^真实学生验证题 \d+ · \w+$/)).toHaveText([
     '真实学生验证题 1 · single',
     '真实学生验证题 4 · blank',
     '真实学生验证题 5 · essay',
   ]);
 }
 await expect(reviewDetails.getByText('我的作答', { exact: true })).toHaveCount(6);
 await expect(reviewDetails.getByText('参考答案', { exact: true })).toHaveCount(6);
 const reviewDetail = reviewDetails.first();
 await expect(reviewDetail.getByText('答错', { exact: true })).toBeVisible();
 await expect(reviewDetails.getByText('部分得分', { exact: true })).toHaveCount(4);
 await expect(reviewDetail.getByText('我的作答', { exact: true })).toBeVisible();
 await expect(reviewDetail.getByText('参考答案', { exact: true })).toBeVisible();
 await expect(reviewDetail).toContainText(/本题得分\s*0\s*\/\s*5\s*分/);
 const explanations = reviewDetails.getByTestId('student-review-explanation');
 await expect(explanations).toHaveCount(6);
 await expect(explanations.first().getByText('选项甲符合题意。', { exact: false })).toBeVisible();
 await expect(explanations.first().locator('.explanation-text')).toHaveText(reviewExplanation, { useInnerText: true });
 await expect(explanations.getByText('按实验条件与记录评分。', { exact: true })).toHaveCount(4);
 const original = reviewDetail.getByTestId('student-review-original');
 for (const label of ['选项甲', '选项乙', '选项丙']) {
   await expect(original.getByText(label, { exact: true })).toBeVisible();
 }
 const reviewImages = original.getByRole('img', { name: '实验配图', exact: true });
 await expect(reviewImages).toHaveCount(2);
 await expect.poll(() => reviewImages.evaluateAll(images =>
   images.every(image => (image as HTMLImageElement).naturalWidth > 0),
 )).toBe(true);

 const knowledgeHeading = knowledge.getByRole('heading', { name: '失分考点目录', exact: true });
 await expect(knowledgeHeading).toBeVisible();
 const directoryUnit = knowledge.locator('.unit-list > li');
 await expect(directoryUnit.getByRole('heading', { name: '验证单元', level: 3 })).toBeVisible();
 const directoryLesson = directoryUnit.locator('.lesson-list > li');
 await expect(directoryLesson.getByRole('heading', { name: '第1课验证课', level: 4 })).toBeVisible();
 const pointSection = (name: string) => knowledge.locator('.point').filter({
   has: page.getByRole('heading', { name, level: 5, exact: true }),
 });
 for (const name of pointNames) await expect(pointSection(name).getByRole('link')).toHaveCount(3);
 await expect(knowledge.getByRole('button')).toHaveCount(0);
 const receiptBox = (await receipt.boundingBox())!;
 const reviewBox = (await reviewLayout.boundingBox())!;
 const detailBox = (await reviewDetail.boundingBox())!;
 const knowledgeBox = (await knowledge.boundingBox())!;
 expect(reviewBox.y).toBeGreaterThanOrEqual(receiptBox.y + receiptBox.height);
 expect(detailBox.x).toBeGreaterThanOrEqual(knowledgeBox.x + knowledgeBox.width);

 await page.setViewportSize({ width: 1280, height: 720 });
 const directoryList = knowledge.locator('.unit-list');
 await expect.poll(() => directoryList.evaluate(list => list.scrollHeight - list.clientHeight)).toBeLessThanOrEqual(1);
 const scrollPositions = () => reviewLayout.evaluate(layout => ({
   page: window.scrollY,
   question: layout.querySelector('[data-testid="student-review-question-detail"]')!.getBoundingClientRect().top,
   directory: layout.querySelector('[data-testid="student-review-knowledge"] .unit-list')!.scrollTop,
 }));
 const questionHeading = reviewLayout.getByRole('heading', { name: '错题回顾', exact: true });
 for (const heading of [questionHeading, knowledgeHeading]) {
   await page.evaluate(() => window.scrollTo(0, 0));
   await heading.hover();
   const before = await scrollPositions();
   await page.mouse.wheel(0, 440);
   await expect.poll(async () => {
     const after = await scrollPositions();
     const distance = after.page - before.page;
     return distance >= 350 &&
       Math.abs(before.question - after.question - distance) <= 1 && after.directory === 0;
   }).toBe(true);
 }
 const targets = new Set<string>();
 for (const name of pointNames) {
   const target = reviewLayout.getByRole('region', { name, exact: true }).getByTestId('student-review-question-detail').first();
   const link = pointSection(name).getByRole('link', { name: /^第\s*1\s*题$/ });
   const targetId = (await target.getAttribute('id'))!;
   targets.add(targetId);
   await expect(link).toHaveAttribute('href', `#${targetId}`);
   await link.click();
   await expect(target).toBeFocused();
   await expect(target).toBeInViewport();
   await expect(link).toHaveAttribute('aria-current', 'location');
 }
 expect(targets.size).toBe(2);
 const firstQuestion = reviewDetails.first();
 const lastId = await reviewDetails.last().getAttribute('id');
 const lastLink = knowledge.locator(`a[href="#${lastId}"]`);
 await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
 await expect(lastLink).toHaveAttribute('aria-current', 'location');
 const firstId = await firstQuestion.getAttribute('id');
 const firstLink = knowledge.locator(`a[href="#${firstId}"]`);
 await firstQuestion.evaluate(question => question.scrollIntoView({ block: 'start' }));
 await expect(firstLink).toHaveAttribute('aria-current', 'location');
 await expect(knowledge.locator('a[aria-current]')).toHaveCount(1);

 await page.setViewportSize({ width: 780, height: 800 });
 await page.evaluate(() => window.scrollTo(0, 0));
 const narrowDirectory = (await knowledge.boundingBox())!;
 expect((await firstQuestion.boundingBox())!.y).toBeGreaterThan(narrowDirectory.y + narrowDirectory.height);
 expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.body.clientWidth)).toBe(true);

 // Exercise a synthetic long directory with the same receipt and no extra data writes.
 const laterUnit = randomUUID(), laterLesson = randomUUID();
 const extraPoints = Array.from({ length: 18 }, (_, index) => ({
   id: randomUUID(), name: `补充考点 ${index + 1}`, lessonName: '第1课验证课',
   path: { unitId: laterUnit, unitName: '后续单元', unitOrder: 2, lessonId: laterLesson, lessonOrder: 1, pointOrder: index + 1 },
 })).reverse();
 await page.route(`**/api/v1/student/tasks/${task.taskId}/receipt?includeReview=true&includeReviewPath=true`, route => route.fulfill({
   json: { ...graded, review: [
     { ...graded.review[0], knowledgePoints: [...extraPoints, ...graded.review[0].knowledgePoints] },
     graded.review[1],
     { ...graded.review[2], knowledgePoints: [] },
   ] },
 }));
 await page.setViewportSize({ width: 1280, height: 360 });
 await page.reload();
 await page.evaluate(() => window.scrollTo(0, 0));
 await expect(knowledge.getByRole('heading', { level: 3 })).toHaveText(['验证单元', '后续单元']);
 await expect(knowledge.getByRole('heading', { name: '第1课验证课', level: 4 })).toHaveCount(2);
 await expect(knowledge.getByRole('heading', { level: 5 })).toHaveCount(21);
 const orderedPoints = knowledge.getByRole('heading', { name: /^补充考点 \d+$/, level: 5 });
 await expect(orderedPoints).toHaveText(Array.from({ length: 18 }, (_, index) => `补充考点 ${index + 1}`));
 await expect.poll(() => directoryList.evaluate(list => list.scrollHeight - list.clientHeight)).toBeGreaterThan(100);
 await expect(knowledge).toHaveCSS('position', 'sticky');
 await expect(knowledge).toHaveCSS('top', '90px');
 await questionHeading.hover();
 const beforeScroll = await scrollPositions();
 await page.mouse.wheel(0, 440);
 await expect.poll(async () => (await scrollPositions()).page - beforeScroll.page).toBeGreaterThanOrEqual(350);
 const stickyPosition = async () => Math.abs((await knowledge.boundingBox())!.y - 90);
 await expect.poll(stickyPosition).toBeLessThanOrEqual(2);
 const stickyHeadingTop = (await knowledgeHeading.boundingBox())!.y;
 const firstScroll = await scrollPositions();
 await page.mouse.wheel(0, 440);
 await expect.poll(async () => {
   const current = await scrollPositions();
   const distance = current.page - firstScroll.page;
   return distance >= 350 && Math.abs(firstScroll.question - current.question - distance) <= 2;
 }).toBe(true);
 await expect.poll(stickyPosition).toBeLessThanOrEqual(2);
 await expect.poll(async () => Math.abs((await knowledgeHeading.boundingBox())!.y - stickyHeadingTop)).toBeLessThanOrEqual(2);

 await directoryList.hover();
 const beforeDirectoryScroll = await scrollPositions();
 await page.mouse.wheel(0, 150);
 await expect.poll(async () => (await scrollPositions()).directory - beforeDirectoryScroll.directory).toBeGreaterThan(100);
 expect(Math.abs((await scrollPositions()).page - beforeDirectoryScroll.page)).toBeLessThanOrEqual(2);

 const farLink = pointSection('补充考点 18').getByRole('link', { name: /^第\s*1\s*题$/ });
 await farLink.click();
 await expect(farLink).toHaveAttribute('aria-current', 'location');
 await expect(reviewLayout.getByRole('region', { name: '补充考点 18', exact: true })
   .getByTestId('student-review-question-detail')).toBeFocused();
 await directoryList.evaluate(list => { list.scrollTop = 0; });
 await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
 const finalLink = pointSection('未标注考点').getByRole('link', { name: /^第\s*5\s*题$/ });
 await expect(finalLink).toHaveAttribute('aria-current', 'location');
 await expect(finalLink).toBeInViewport();
 await expect.poll(() => directoryList.evaluate(list => {
   const active = list.querySelector('a[aria-current="location"]')?.getBoundingClientRect();
   const top = list.getBoundingClientRect().top + list.clientTop;
   return list.scrollTop > 0 && !!active && active.top >= top - 1
     && active.bottom <= top + list.clientHeight + 1;
 })).toBe(true);
 await expect.poll(() => page.evaluate(() =>
   document.documentElement.scrollHeight - window.innerHeight - window.scrollY,
 )).toBeLessThanOrEqual(2);
});

test('限时开始前不发题，关闭网页后服务器自动收卷，未开始同学不交零分',async({page,context})=>{
 const asset=await privatePaper(teacherContext);const me=await teacherContext.request.get('/api/v1/me'),now=Date.parse((await me.json()).serverTime);const task=await publish(teacherContext,`后台自动交卷-${suffix}`,{timeLimitMinutes:30,closesAt:new Date(now+12_000).toISOString()},asset.paperId);await login(page);await page.goto(`/live/student/tasks/${task.taskId}`);const before=await studentView(page,task.taskId);expect(before.questions).toEqual([]);expect(before.answers).toEqual([]);expect(before.questionCount).toBe(5);expect((await page.request.get(`/api/v1/media/${asset.mediaId}/content`)).status()).toBe(404);await page.getByRole('button',{name:'开始答题',exact:true}).click();await expect(page).toHaveURL(/\/answer\?q=/);const first=await studentView(page,task.taskId);const again=await context.request.post(`/api/v1/student/tasks/${task.taskId}/start`,{headers:await headers(context)});expect(again.status()).toBe(200);expect((await again.json()).startedAt).toBe(first.startedAt);await page.getByRole('radio',{name:'选项A',exact:true}).press('Space');await saved(page);
 await expect(page.getByRole('button', { name: '检查并交卷', exact: true })).toHaveCount(0);
 await page.close();
 await expect.poll(async()=>{const r=await teacherContext.request.get(`/api/v1/teacher/tasks/${task.taskId}/collection`);const items=(await r.json()).items;return items.find((v:any)=>v.student.studentId===fixture.studentAId).answerStatus;},{timeout:25_000}).toBe('submitted');const next=await context.newPage();await next.goto(`/live/student/tasks/${task.taskId}/receipt`);await expect(next.getByTestId('live-student-receipt')).toContainText('到时由系统自动交卷');const collection=await teacherContext.request.get(`/api/v1/teacher/tasks/${task.taskId}/collection`);expect((await collection.json()).items.find((v:any)=>v.student.studentId===fixture.studentBId).answerStatus).toBe('not_started');
});

test('未开放任务不可开始，教师路由和学生路由按身份隔离',async({page})=>{
 const task=await publish(teacherContext,`未开放-${suffix}`,{opensAt:new Date(Date.now()+3_600_000).toISOString(),timeLimitMinutes:1});await login(page);await page.goto(`/live/student/tasks/${task.taskId}`);await expect(page.getByRole('button',{name:'开始答题',exact:true})).toBeDisabled();expect((await studentView(page,task.taskId)).questions).toEqual([]);await page.goto('/live/teacher/papers');await expect(page).toHaveURL(/\/live\/student\/tasks$/);await expect(page.getByTestId('live-sidebar')).toHaveCount(0);const other=teacherContext.pages()[0]!;await other.goto(`/live/student/tasks/${task.taskId}`);await expect(other).toHaveURL(/\/live\/teacher\/workbench$/);
});

test('个人时长在说明页到期后自动核对并更新入口，不轮询或补交（受控服务器读回）',async({page})=>{
 const task=await publish(teacherContext,`说明页个人截止-${suffix}`,{timeLimitMinutes:1});
 await login(page);await begin(page,task.taskId);
 let reads=0,writes=0;
 const path=`/api/v1/student/tasks/${task.taskId}`;
 page.on('request',request=>{if(new URL(request.url()).pathname.startsWith(path+'/')&&request.method()!=='GET')writes++;});
 await page.route(url=>url.pathname===path,async route=>{
  if(route.request().method()!=='GET')return route.continue();
  const response=await route.fetch();expect(response.status()).toBe(200);
  const value=await response.json();expect(value.answerStatus).toBe('draft');expect(value.closesAt).toBeNull();
  reads++;
  // Keep the real task/assignment and contract. Rebase the read-only server
  // response near its fixed personal deadline so this display check does not
  // need to wait a full minute or change database timing protections.
  const deadline=Date.parse(value.effectiveDeadlineAt);
  value.serverNow=new Date(deadline-(reads===1?2000:0)).toISOString();
  if(reads>1)Object.assign(value,{readOnly:true,canSave:false,canSubmit:false,autoSubmitPending:true});
  await route.fulfill({response,json:value});
 });
 await page.goto(`/live/student/tasks/${task.taskId}`);
 await expect(page.getByRole('button',{name:'继续答题',exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:'查看作答状态',exact:true})).toBeVisible();
 expect(reads).toBe(2);
 await page.waitForTimeout(3300);
 expect(reads).toBe(2);expect(writes).toBe(0);
});

test('后台保存真实提交后503只核对不重写，输入保留',async({page})=>{
 const task=await publish(teacherContext,`保存未知-${suffix}`);await login(page);await begin(page,task.taskId);await choose(page,5);let writes=0;await page.route('**/api/v1/student/tasks/*/answers/*',async route=>{if(route.request().method()!=='PUT')return route.continue();writes++;const response=await route.fetch();if(writes===1)await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'unknown'}}});else await route.fulfill({response});});await page.getByLabel('简答题答案',{exact:true}).fill('已实际保存但回执未知');await expect(page.getByText(/保存结果尚未确认/).first()).toBeVisible();expect(writes).toBe(1);await page.getByRole('button',{name:'只核对服务器',exact:true}).click();await saved(page);expect(writes).toBe(1);await expect(page.getByLabel('简答题答案',{exact:true})).toHaveValue('已实际保存但回执未知');
});

test('多标签同题冲突保留两份内容，人工选择后再保存',async({page,context})=>{
 const task=await publish(teacherContext,`双页冲突-${suffix}`);await login(page);await begin(page,task.taskId);await choose(page,5);const other=await context.newPage();await other.goto(page.url());await expect(other.getByLabel('简答题答案',{exact:true})).toBeVisible();let release!:()=>void;const gate=new Promise<void>(resolve=>{release=resolve;});let captured!:()=>void;const seen=new Promise<void>(resolve=>{captured=resolve;});await other.route('**/api/v1/student/tasks/*/answers/*',async route=>{captured();await gate;await route.continue();});await other.getByLabel('简答题答案',{exact:true}).fill('另一页面答案');await seen;await page.getByLabel('简答题答案',{exact:true}).fill('先保存页面答案');await saved(page);release();await expect(other.locator('.answer-conflict')).toContainText('先保存页面答案');await expect(other.locator('.answer-conflict')).toContainText('另一页面答案');await other.getByRole('button',{name:'确认保存本页答案',exact:true}).click();await saved(other);expect((await studentView(other,task.taskId)).answers.find((a:any)=>a.paperItemId===task.questions[4].paperItemId).answerContent).toBe('另一页面答案');
});

test('交卷回执未知保持只读，读取原回执后不重复交卷', async ({ page }) => {
  const task = await publish(teacherContext, `交卷未知-${suffix}`);
  await login(page);
  await begin(page, task.taskId);
  await completeFiveQuestionPaper(page);
  let submits = 0;
  await page.route('**/api/v1/student/tasks/*/submit', async route => {
    submits++;
    await route.fetch();
    await route.fulfill({ status: 503, json: { error: { code: 'DEPENDENCY_UNAVAILABLE', message: 'unknown' } } });
  });
  await page.getByRole('button', { name: '检查并交卷', exact: true }).click();
  const review = page.getByRole('dialog', { name: '交卷检查', exact: true });
  await expect(review).toContainText('已完整作答5题');
  expect(submits).toBe(0);
  await review.getByRole('button', { name: '确认交卷', exact: true }).click();
  await expect(page.getByText(/提交结果尚未确认/).first()).toBeVisible();
  await expect(review).toBeHidden();
  await page.getByRole('button', { name: '核对提交回执', exact: true }).click();
  await expect(page.getByTestId('live-student-receipt')).toBeVisible();
  expect(submits).toBe(1);
});

test('断网答案仅当前页面保留，离开三选取消不丢，重连核对后保存',async({page,context})=>{
 const task=await publish(teacherContext,`断网保存-${suffix}`);await login(page);await begin(page,task.taskId);await choose(page,5);await context.setOffline(true);await page.getByLabel('简答题答案',{exact:true}).fill('断网当前页答案');await expect(page.getByText(/保存结果尚未确认/).first()).toBeVisible();await page.getByRole('link',{name:'账户',exact:true}).click();const decision=page.getByRole('dialog',{name:'还有未保存的答案',exact:true});await expect(decision).toBeVisible();await decision.getByRole('button',{name:'取消',exact:true}).click();await expect(page.getByLabel('简答题答案',{exact:true})).toHaveValue('断网当前页答案');await context.setOffline(false);await page.getByRole('button',{name:'核对并重试保存',exact:true}).click();await saved(page);await page.reload();await expect(page.getByLabel('简答题答案',{exact:true})).toHaveValue('断网当前页答案');
});

test('教师提前结束后答题页自动进入正式回执，未开始学生保留未提交', async ({ page, context }) => {
 const task = await publish(teacherContext, `手动结束-${suffix}`);
 await login(page);
 await begin(page, task.taskId);
 await choose(page, 5);
 await page.getByLabel('简答题答案', { exact: true }).fill('已保存的本人草稿');
 await saved(page);
 await expect(page.getByRole('button', { name: '检查并交卷', exact: true })).toHaveCount(0);
 await page.bringToFront();
 const statusPath = `/api/v1/student/tasks/${task.taskId}/submission-status`;
 const collected = page.waitForResponse(async response => new URL(response.url()).pathname === statusPath
  && response.status() === 200 && (await response.json()).receipt?.submissionSource === 'teacher_close');
 const closed = await teacherContext.request.post(`/api/v1/teacher/tasks/${task.taskId}/close`, {
  headers: await headers(teacherContext),
 });
 expect(closed.status()).toBe(200);
 await collected;
 await expect(page).toHaveURL(url => url.pathname === `/live/student/tasks/${task.taskId}/receipt`);
 await expect(page.getByTestId('live-student-receipt')).toContainText('教师结束后由系统自动交卷');
 const read = await studentView(page, task.taskId);
 expect(read.answerStatus).toBe('submitted');
 expect(read.receipt.submissionSource).toBe('teacher_close');

 const other = await context.newPage();
 await other.goto('/live/account');
 await other.getByRole('button', { name: '退出登录', exact: true }).click();
 await expect(other).toHaveURL(/\/live\/login/);
 await login(other, studentB);
 await page.bringToFront();
 await page.evaluate(() => window.dispatchEvent(new Event('focus')));
 await expect(page.getByTestId('live-identity')).toContainText('学生');
 await expect(page.getByTestId('live-student-receipt')).toHaveCount(0);
 await expect(page.getByTestId('live-sidebar')).toHaveCount(0);
 const personal = await studentView(page, task.taskId);
 expect(personal.taskStudentId).not.toBe(read.taskStudentId);
 expect(personal).toMatchObject({ answerStatus: 'not_started', taskStatus: 'closed', canStart: false });
 expect(JSON.stringify(personal)).not.toContain('已保存的本人草稿');
});

test('答题保存遇到真实会话过期，同账号重登回原题并主动保存恢复的答案', async ({ page, context }) => {
  const python = process.env.QINGJUAN_E2E_PYTHON;
  test.skip(!python, '真实过期验证需要临时库运行器');
  const task = await publish(teacherContext, `会话过期恢复-${suffix}`);
  await login(page);
  await begin(page, task.taskId);
  await choose(page, 5);
  const original = new URL(page.url());
  const refreshed = page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/student/tasks/${task.taskId}` && response.status() === 200);
  const focusChecks: string[] = [];
  const observeFocus = (request: { url(): string }) => {
    if (new URL(request.url()).pathname === '/api/v1/me') focusChecks.push(request.url());
  };
  page.on('request', observeFocus);
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await refreshed;
  await expect(page).toHaveURL(original.href);
  expect(focusChecks).toEqual([]);
  page.off('request', observeFocus);
  const csrfToken = (await headers(context))['X-CSRF-Token'];
  execFileSync(python!, ['-c', `
import json, os, re, sys
import psycopg
from psycopg.conninfo import conninfo_to_dict

dsn = os.environ['QINGJUAN_DATABASE_URL']
details = conninfo_to_dict(dsn)
login, token = json.load(sys.stdin)
if (os.getenv('QINGJUAN_E2E_DISPOSABLE') != '1' or details.get('host') != '127.0.0.1'
        or not re.fullmatch(r'qingjuan_verify_api_[0-9a-f]{12}', details.get('dbname', ''))
        or login != 'fixture.student'):
    raise SystemExit('This check is restricted to the disposable E2E student session')
with psycopg.connect(dsn) as connection:
    result = connection.execute('''
        UPDATE auth.sessions AS s SET created_at = NOW() - INTERVAL '4 minutes',
            authenticated_at = NOW() - INTERVAL '3 minutes', last_seen_at = NOW() - INTERVAL '2 minutes',
            idle_expires_at = NOW() - INTERVAL '1 minute'
        FROM public.users AS u
        WHERE u.id = s.user_id AND u.login_name = %s AND s.csrf_token = %s
            AND s.policy = 'web' AND s.revoked_at IS NULL
    ''', (login, token))
    if result.rowcount != 1:
        raise SystemExit('Expected exactly one disposable browser session')
`], { input: JSON.stringify([student.login, csrfToken]), stdio: ['pipe', 'ignore', 'pipe'] });
  const answerPath = `/api/v1/student/tasks/${task.taskId}/answers/${original.searchParams.get('q')}`;
  const isSave = (url: string, method: string) => method === 'PUT' && new URL(url).pathname === answerPath;
  let writes = 0;
  page.on('request', request => { if (isSave(request.url(), request.method())) writes++; });
  const rejected = page.waitForResponse(response => isSave(response.url(), response.request().method()));
  const field = page.getByLabel('简答题答案', { exact: true });
  await field.fill('过期前尚未保存的答案');
  const response = await rejected;
  expect(response.status()).toBe(401);
  expect(await response.json()).toMatchObject({ error: { code: 'SESSION_EXPIRED' } });
  await expect(page).toHaveURL(/\/live\/login/);
  await expect(page.getByRole('alert')).toContainText('登录已过期');
  expect(new URL(page.url()).searchParams.has('returnTo')).toBe(false);
  await submitLogin(page);
  await expect(page).toHaveURL(original.href);
  await expect(field).toHaveValue('过期前尚未保存的答案');
  const save = page.getByRole('button', { name: '保存恢复的答案', exact: true });
  await expect(save).toBeEnabled();
  expect(writes).toBe(1);
  await save.click();
  await saved(page);
  expect(writes).toBe(2);
  expect((await studentView(page, task.taskId)).answers.find((answer: any) => answer.paperItemId === original.searchParams.get('q'))?.answerContent)
    .toBe('过期前尚未保存的答案');
});
