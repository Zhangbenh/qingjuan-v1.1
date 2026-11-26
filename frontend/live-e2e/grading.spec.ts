import { test, expect, type Page, type BrowserContext, type Request } from '@playwright/test';
import { requestSessionCheck } from './session-sync';
const baseURL=process.env.QINGJUAN_E2E_BASE_URL||'http://127.0.0.1:5181';
const teacher={login:process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,password:process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD};
const otherTeacher={login:process.env.QINGJUAN_E2E_TEACHER_B_LOGIN,password:process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD};
const student={login:process.env.QINGJUAN_E2E_STUDENT_LOGIN,password:process.env.QINGJUAN_E2E_STUDENT_PASSWORD};
const raw=process.env.QINGJUAN_E2E_GRADING_FIXTURE,fixture=raw?JSON.parse(raw):{};
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE!=='1'||!raw||![teacher,otherTeacher,student].every(c=>c.login&&c.password),'真实阅卷只使用独立临时数据库及图片目录');
test.setTimeout(90_000);
async function submitLogin(page:Page,credentials=teacher){await page.getByLabel('账号',{exact:true}).fill(credentials.login!);await page.getByLabel('密码',{exact:true}).fill(credentials.password!);await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page.getByTestId('live-identity')).toBeVisible();}
async function login(page:Page,credentials=teacher){await page.goto('/live/login');await submitLogin(page,credentials);}
async function headers(page:Page){const r=await page.request.get('/api/v1/me');expect(r.status()).toBe(200);return{'X-CSRF-Token':(await r.json()).csrfToken,Origin:baseURL,Referer:`${baseURL}/live/teacher/tasks/${fixture.taskId}/grading`};}
const path=(taskId=fixture.taskId)=>`/live/teacher/tasks/${taskId}/grading`;
function link(index:number,order=4,mode='student',reviewStatus='pending'){const row=fixture.students[index];return `${path()}?${new URLSearchParams({mode,reviewStatus,taskStudentId:row.taskStudentId,paperItemId:fixture.paperItemIds[order-1],answerId:row.answerIds[order-1]})}`;}
async function read(page:Page,answerId:string){const r=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/answers/${answerId}`);expect(r.status()).toBe(200);return r.json();}
async function open(page:Page,index:number,order=4,mode='student',status='pending'){await page.goto(link(index,order,mode,status));await expect(page.getByTestId('live-grading-answer')).toContainText(fixture.students[index].name);await expect(score(page).getByRole('radio').first()).toBeEnabled();}
const score=(page:Page)=>page.getByRole('group',{name:'本题得分',exact:true}),comment=(page:Page)=>page.getByLabel('教师评语',{exact:true});
async function selectScore(page:Page,value:string){
 const picker=score(page),cents=Math.round(Number(value)*100);
 const option=picker.getByRole('radio',{name:new RegExp(`^(?:满分)?${value.replace('.','\\.')}分$`)});
 if(!(await option.count())&&cents%50===0&&cents%100!==0)await picker.getByRole('checkbox',{name:'显示半分',exact:true}).check();
 if(await option.count())await option.check();
 else{
  await picker.getByRole('button',{name:'更多分值',exact:true}).click();
  const precise=page.getByRole('dialog',{name:'选择精确得分',exact:true}).getByRole('group',{name:'精确得分选择',exact:true});
  const labels=['整数个位','整数十位','整数百位','整数千位','整数万位','整数十万位'];
  for(let digit=0;digit<labels.length;digit++){const select=precise.getByLabel(labels[digit]!,{exact:true});if(await select.count())await select.selectOption(String(Math.floor(cents/100/10**digit)%10));}
  await precise.getByLabel('十分位',{exact:true}).selectOption(String(Math.floor(cents%100/10)));
  await precise.getByLabel('百分位',{exact:true}).selectOption(String(cents%10));
  await precise.getByRole('button',{name:'选择此分数',exact:true}).click();
 }
 await expect(picker).toHaveAttribute('data-selected-score',String(Number(value)));
}
async function saved(page:Page){await expect(page.locator('.grading-actionbar')).toContainText('草稿已保存至服务器');}
async function collapsed(page:Page,value:boolean){const toggle=page.getByTestId('live-sidebar-toggle');if(await toggle.getAttribute('aria-expanded')!==String(!value))await toggle.click();await expect(toggle).toHaveAttribute('aria-expanded',String(!value));await expect.poll(async()=>Math.round((await page.getByTestId('live-sidebar').boundingBox())?.width??0)).toBe(value?72:224);}
function isWrite(url:string,part='grading-draft'){return new URL(url).pathname.endsWith(`/${part}`);}
const isMe = (url: URL) => url.pathname === '/api/v1/me';

test('任务列表一步阅卷、概览待阅卡直达，空任务明确禁用',async({page})=>{
 await login(page);await page.setViewportSize({width:1280,height:720});await page.goto('/live/teacher/tasks');await collapsed(page,false);
 const row=page.getByRole('row').filter({has:page.getByRole('link',{name:'查看任务详情：真实教师阅卷验证',exact:true})});
 await expect(row).toHaveCount(1);const entry=row.getByRole('link',{name:/^开始阅卷/});await expect(entry).toContainText('21人待阅');await expect(entry).toBeInViewport();await page.screenshot({path:'test-results/grading-ux-task-list.png',fullPage:true,animations:'disabled'});
 const target=new URL(await entry.getAttribute('href')||'',baseURL);expect(target.pathname).toBe(path());expect(target.searchParams.get('mode')).toBe('student');expect(target.searchParams.get('reviewStatus')).toBe('pending');expect(target.searchParams.has('classId')).toBe(false);
 await entry.click();await expect(page).toHaveURL(/\/grading\?/);await expect(score(page).getByRole('radio').first()).toBeEnabled();
 await page.goto(`/live/teacher/tasks/${fixture.taskId}/overview`);await expect(page.getByText(/教师阅卷.*后续接入/)).toHaveCount(0);await expect(page.getByRole('link',{name:/^开始阅卷/})).toBeInViewport();await expect(page.getByTestId('task-pending-entry')).toBeInViewport();await page.screenshot({path:'test-results/grading-ux-overview.png',fullPage:true,animations:'disabled'});await page.getByTestId('task-pending-entry').click();await expect(page).toHaveURL(/\/grading\?/);expect(new URL(page.url()).searchParams.get('reviewStatus')).toBe('pending');
 await page.goto(`/live/teacher/tasks/${fixture.otherTaskId}/overview`);await expect(page.getByRole('button',{name:'暂无可阅答卷',exact:true})).toBeDisabled();
});

test('答案参考优先，三尺寸两种侧栏均可选分写评语，表单与原评分不变',async({page})=>{
 await login(page);await page.goto(`/live/teacher/tasks/${fixture.taskId}/collection`);await expect(page.getByRole('navigation',{name:'本次任务页面'}).getByRole('link')).toHaveCount(4);const collection=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/collection?pageSize=100`);expect((await collection.json()).items.filter((r:any)=>r.answerStatus==='submitted')).toHaveLength(22);await expect(page.getByRole('link',{name:'进入阅卷',exact:true}).first()).toBeVisible();
 await page.getByRole('link',{name:'教师阅卷',exact:true}).click();await expect(page).toHaveURL(/\/grading\?/);await expect(page.getByTestId('live-sidebar-toggle')).toHaveAttribute('aria-expanded','false');await expect(page.locator('.grading-counts')).toContainText('已交22人');await expect(page.locator('.grading-queue-item')).toHaveCount(20);await page.getByRole('button',{name:'加载下一页',exact:true}).click();await expect(page.locator('.grading-queue-item')).toHaveCount(1);
 await open(page,2,1,'student','all');await expect(page.getByTestId('live-grading-answer')).toContainText('0分 · 已阅');await expect(page.locator('.grading-formal')).toContainText('0分');await expect(page.getByRole('dialog',{name:'完整原题',exact:true})).toHaveCount(0);await expect(page.getByTestId('grading-student-pane')).toContainText('学生作答');await expect(page.getByTestId('grading-reference-pane')).toContainText('参考答案');await expect(page.getByTestId('grading-student-pane').locator('img')).toHaveCount(1);await expect(page.getByTestId('grading-reference-pane').locator('img')).toHaveCount(1);
 await expect.poll(async()=>page.locator('[data-testid="grading-student-pane"] img,[data-testid="grading-reference-pane"] img').evaluateAll(images=>images.every(image=>(image as HTMLImageElement).complete&&(image as HTMLImageElement).naturalWidth>0))).toBe(true);
 await score(page).evaluate(el=>el.setAttribute('data-grading-input','same-instance'));await comment(page).fill('布局切换时保留当前草稿');await saved(page);
 const authRequests: Request[] = [];
 const observeFocus = (request: Request) => { if(isMe(new URL(request.url()))) authRequests.push(request); };
 page.on('request', observeFocus);
 await page.evaluate(async()=>{
   window.dispatchEvent(new Event('focus'));
   document.dispatchEvent(new Event('visibilitychange'));
   await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
 });
 expect(authRequests).toHaveLength(0);
 page.off('request', observeFocus);
 await expect(score(page).getByRole('radio').first()).toBeEnabled();await expect(score(page)).toHaveAttribute('data-grading-input','same-instance');await expect(comment(page)).toHaveValue('布局切换时保留当前草稿');
 for(const[width,height]of[[1280,720],[1440,900],[1920,1080]]){await page.setViewportSize({width:width!,height:height!});for(const compact of[false,true]){await collapsed(page,compact);await expect(score(page)).toHaveAttribute('data-grading-input','same-instance');await expect(comment(page)).toHaveValue('布局切换时保留当前草稿');await expect(score(page).getByRole('radio',{name:'0分',exact:true})).toBeInViewport();await expect(comment(page)).toBeInViewport();await expect(page.getByTestId('grading-student-pane')).toBeInViewport();await expect(page.getByTestId('grading-reference-pane')).toBeInViewport();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);const bar=await page.locator('.grading-actionbar').boundingBox(),side=await page.getByTestId('live-sidebar').boundingBox(),panel=await page.locator('.grading-workspace').boundingBox();expect(bar&&side&&bar.x>=side.x+side.width-1&&bar.x+bar.width<=width!+1).toBeTruthy();expect(panel&&bar&&panel.y+panel.height<=bar.y).toBeTruthy();expect(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1)).toBe(true);await expect(page.getByRole('button',{name:'确认并继续',exact:true})).toBeInViewport();await page.screenshot({path:`test-results/grading-ux-${width}-${compact?'compact':'expanded'}.png`,fullPage:true,animations:'disabled'});}}
 await page.getByRole('link',{name:'任务概览',exact:true}).click();const decision=page.getByRole('dialog',{name:'本题还有评分草稿',exact:true});await decision.getByRole('button',{name:'放弃本题草稿',exact:true}).click();await expect(page).toHaveURL(/\/overview$/);await expect(page.getByTestId('live-sidebar-toggle')).toHaveAttribute('aria-expanded','true');
});

test('原题按需展开，图文完整，同一道题切换学生保持展开',async({page})=>{
 await login(page);await open(page,12,1,'question','all');await expect(page.getByRole('dialog',{name:'完整原题',exact:true})).toHaveCount(0);await page.getByRole('button',{name:'查看完整原题',exact:true}).click();const drawer=page.getByRole('dialog',{name:'完整原题',exact:true});await expect(drawer).toBeVisible();await expect(drawer.locator('.real-question-preview img')).toHaveCount(2);await expect.poll(()=>drawer.locator('img').evaluateAll(images=>images.every(image=>(image as HTMLImageElement).complete&&(image as HTMLImageElement).naturalWidth>0))).toBe(true);
 const previous=fixture.students[12].name;await page.locator('.grading-queue-item').filter({hasNotText:previous}).first().click();await expect(page.getByTestId('live-grading-answer')).not.toContainText(previous);await expect(drawer).toBeVisible();expect(new URL(page.url()).searchParams.get('paperItemId')).toBe(fixture.paperItemIds[0]);await drawer.getByRole('button',{name:/关闭/}).first().click();await expect(drawer).toBeHidden();await expect(score(page).getByRole('radio').first()).toBeEnabled();
});

test('未选择不等于零分，精确小数选择及半分只保存草稿',async({page})=>{
 await login(page);await open(page,11);const id=fixture.students[11].answerIds[3];await expect(score(page)).toHaveAttribute('data-selected-score','');await expect(score(page).getByRole('radio',{checked:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'确认评分',exact:true})).toBeDisabled();await expect(page.getByRole('button',{name:'确认并继续',exact:true})).toBeDisabled();await expect(score(page).locator('input[type="text"],input[type="number"]')).toHaveCount(0);
 await score(page).getByRole('button',{name:'更多分值',exact:true}).click();const precise=page.getByRole('dialog',{name:'选择精确得分',exact:true}).getByRole('group',{name:'精确得分选择',exact:true});await precise.getByLabel('十分位',{exact:true}).selectOption('2');await precise.getByLabel('百分位',{exact:true}).selectOption('9');await expect(score(page)).toHaveAttribute('data-selected-score','');expect((await read(page,id)).gradingDraft).toBeNull();await precise.getByRole('button',{name:'选择此分数',exact:true}).click();await saved(page);expect((await read(page,id)).gradingDraft.score).toBe(.29);expect((await read(page,id)).score).toBeNull();
 await page.reload();await expect(score(page)).toHaveAttribute('data-selected-score','0.29');await expect(score(page).getByRole('radio',{name:'0.29分',exact:true})).toBeChecked();await selectScore(page,'0');await saved(page);const zero=await read(page,id);expect(zero.gradingDraft.score).toBe(0);expect(zero.score).toBeNull();await expect(page.getByRole('button',{name:'确认评分',exact:true})).toBeEnabled();await score(page).getByRole('button',{name:'清除选分',exact:true}).click();await saved(page);await expect(score(page)).toHaveAttribute('data-selected-score','');expect((await read(page,id)).gradingDraft.score).toBeNull();expect((await read(page,id)).score).toBeNull();await selectScore(page,'2.5');await saved(page);expect((await read(page,id)).gradingDraft.score).toBe(2.5);expect((await read(page,id)).score).toBeNull();await score(page).getByRole('radio',{name:'2.5分',exact:true}).focus();await score(page).getByRole('radio',{name:'2.5分',exact:true}).press('ArrowRight');await expect(score(page).getByRole('radio',{name:'3分',exact:true})).toBeChecked();await saved(page);const keyboardDraft=await read(page,id);expect(keyboardDraft.gradingDraft.score).toBe(3);expect(keyboardDraft.score).toBeNull();await page.getByRole('button',{name:'放弃本题草稿',exact:true}).first().click();await expect(score(page)).toHaveAttribute('data-selected-score','');const cleaned=await read(page,id);expect(cleaned.gradingDraft).toBeNull();expect(cleaned.score).toBeNull();
});

test('自动保存仅为草稿，正式零分确认后先同生下一题，再按after寻找剩余学生',async({page})=>{
 await login(page);await open(page,4);const id=fixture.students[4].answerIds[3],initial=await read(page,id);await selectScore(page,'0');await comment(page).fill('本题没有有效证据');await saved(page);const draft=await read(page,id);expect(draft.score).toBeNull();expect(draft.gradingDraft.score).toBe(0);expect(draft.version).toBeGreaterThan(initial.version);await page.getByRole('button',{name:'确认并继续',exact:true}).click();await expect(page).toHaveURL(new RegExp(`paperItemId=${fixture.paperItemIds[4]}`));await expect(page.getByTestId('live-grading-answer')).toContainText(fixture.students[4].name);expect((await read(page,id)).score).toBe(0);
 await selectScore(page,'4.5');await page.getByRole('button',{name:'确认并继续',exact:true}).click();await expect.poll(()=>new URL(page.url()).searchParams.get('taskStudentId')).not.toBe(fixture.students[4].taskStudentId);await expect(page).toHaveURL(/after=/);await expect.poll(()=>new URL(page.url()).searchParams.get('taskStudentId')).toMatch(/^[0-9a-f-]{36}$/);const nextStudent=new URL(page.url()).searchParams.get('taskStudentId')!;const nextResponse=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/submissions/${nextStudent}`);expect(nextResponse.status()).toBe(200);const nextSubmission=await nextResponse.json(),nextAnswer=nextSubmission.answers.find((answer:any)=>answer.score===null);expect(nextAnswer).toBeTruthy();await expect.poll(()=>new URL(page.url()).searchParams.get('paperItemId')).toBe(nextAnswer.paperItemId);await expect.poll(()=>new URL(page.url()).searchParams.get('answerId')).toBe(nextAnswer.answerId);await expect(page.getByTestId('live-grading-answer')).toContainText(`第${nextAnswer.order}题`);await expect(score(page).getByRole('radio').first()).toBeEnabled();await expect(page.getByTestId('live-grading-answer').getByRole('heading',{level:2})).toHaveText(nextAnswer.student.name+nextAnswer.student.number);await page.getByRole('button',{name:'上一份',exact:true}).click();if(nextAnswer.gradingDraft!==null){const decision=page.getByRole('dialog',{name:'本题还有评分草稿',exact:true});await expect(decision).toBeVisible();await decision.getByRole('button',{name:'保存草稿后切换',exact:true}).click();}await expect.poll(()=>new URL(page.url()).searchParams.get('taskStudentId')).toBe(fixture.students[4].taskStudentId);await expect.poll(()=>new URL(page.url()).searchParams.get('paperItemId')).toBe(fixture.paperItemIds[4]);await expect.poll(()=>new URL(page.url()).searchParams.get('answerId')).toBe(fixture.students[4].answerIds[4]);await expect(page.getByTestId('live-grading-answer')).toContainText('4.5分 · 已阅');
});

test('同人跨标签通知触发的核验期间暂停，恢复后只补存一次未发出的草稿', async ({ page }) => {
  await page.clock.install();
  await login(page);
  const index = 15;
  await open(page, index, 1, 'student', 'all');
  const answerId = fixture.students[index].answerIds[0];
  const initial = await read(page, answerId);
  expect(initial.score).not.toBeNull();
  expect(initial.gradingDraft).toBeNull();

  const draftPath = `/api/v1/teacher/tasks/${fixture.taskId}/answers/${answerId}/grading-draft`;
  const drafts: unknown[] = [];
  let formalWrites = 0;
  page.on('request', (request) => {
    if (request.method() !== 'PUT') return;
    const requestPath = new URL(request.url()).pathname;
    if (requestPath === draftPath) drafts.push(request.postDataJSON());
    if (isWrite(request.url(), 'grade')) formalWrites++;
  });

  let releaseCheck!: () => void;
  const checkHeld = new Promise<void>((resolve) => { releaseCheck = resolve; });
  await page.route(isMe, async (route) => {
    await checkHeld;
    await route.continue();
  });
  const note = '登录核验完成后补存这条评语';
  try {
    // Keep the one-second debounce from elapsing before the delayed auth request starts.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
    await comment(page).fill(note);
    const checking = page.waitForRequest((request) => isMe(new URL(request.url())));
    await requestSessionCheck(page);
    await checking;
    const cover = page.getByText('正在重新确认登录状态…', { exact: true });
    await expect(cover).toBeVisible();
    await page.clock.runFor(1_500);
    await expect(cover).toBeVisible();
    expect(drafts).toHaveLength(0);
    expect((await read(page, answerId)).version).toBe(initial.version);
  } finally {
    releaseCheck();
    await page.clock.resume();
  }

  await saved(page);
  await expect(comment(page)).toHaveValue(note);
  await page.clock.runFor(1_500);
  const stored = await read(page, answerId);
  expect(drafts).toEqual([{ score: initial.score, comment: note, expectedVersion: initial.version }]);
  expect(formalWrites).toBe(0);
  expect(stored).toMatchObject({
    answerId,
    version: initial.version + 1,
    score: initial.score,
    comment: initial.comment,
    gradedBy: initial.gradedBy,
    gradedAt: initial.gradedAt,
    gradingSource: initial.gradingSource,
    gradingDraft: { score: initial.score, comment: note },
  });
});

test('保存明确被登录拒绝后，同一教师重登回到原题并手动保存恢复的草稿', async ({ page, context }) => {
  await page.clock.install();
  await login(page);
  const index = 16;
  const row = fixture.students[index];
  const answerId = row.answerIds[3];
  const gradeBase = `/api/v1/teacher/tasks/${fixture.taskId}/answers/${answerId}`;
  await open(page, index, 4, 'student', 'all');
  const initial = await read(page, answerId);
  const draftStatuses: number[] = [];
  let formalWrites = 0;
  page.on('response', response => {
    if(response.request().method()==='PUT'&&new URL(response.url()).pathname===`${gradeBase}/grading-draft`)draftStatuses.push(response.status());
  });
  page.on('request', request => { if(request.method()==='PUT'&&isWrite(request.url(),'grade'))formalWrites++; });

  const note = '重新登录后继续这道题';
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await selectScore(page,'2');
  await comment(page).fill(note);
  await context.clearCookies();
  const rejected = page.waitForResponse(response =>
    new URL(response.url()).pathname===`${gradeBase}/grading-draft`&&response.status()===401,
  );
  await page.getByRole('button',{name:'保存草稿',exact:true}).click();
  expect((await (await rejected).json()).error.code).toBe('SESSION_REQUIRED');
  await expect(page).toHaveURL(/\/live\/login(?:\?|$)/);
  await expect(comment(page)).toHaveCount(0);

  const submissionRead = page.waitForResponse(response =>
    new URL(response.url()).pathname===`/api/v1/teacher/tasks/${fixture.taskId}/submissions/${row.taskStudentId}`&&response.status()===200,
  );
  await submitLogin(page);
  await submissionRead;
  await expect.poll(() => new URL(page.url()).searchParams.get('answerId')).toBe(answerId);
  await expect(comment(page)).toHaveValue(note);
  await expect(score(page)).toHaveAttribute('data-selected-score','2');
  await expect(page.locator('.grading-actionbar')).toContainText('已恢复未保存');
  const updatedNote = `${note}，补充反馈`;
  await comment(page).fill(updatedNote);
  await page.clock.runFor(1_500);
  expect(draftStatuses).toEqual([401]);
  expect((await read(page,answerId)).version).toBe(initial.version);

  await page.getByRole('button',{name:'保存草稿',exact:true}).click();
  await saved(page);
  expect(draftStatuses).toEqual([401,200]);
  expect(formalWrites).toBe(0);
  expect(await read(page,answerId)).toMatchObject({
    version:initial.version+1,
    score:initial.score,
    gradingDraft:{score:2,comment:updatedNote},
  });
});

test('正式评分响应未知且会话丢失，教师重登后只读取核对结果', async ({ page, context }) => {
  await login(page);
  const index = 17;
  const answerId = fixture.students[index].answerIds[3];
  await open(page,index,4,'student','all');
  await selectScore(page,'3');
  await page.getByRole('button',{name:'保存草稿',exact:true}).click();
  await saved(page);
  const before = await read(page,answerId);
  let formalWrites = 0;
  await page.route('**/grade',async route => {
    formalWrites++;
    const applied = await route.fetch();
    expect(applied.status()).toBe(200);
    await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'结果未知'}}});
  });
  await page.getByRole('button',{name:'确认评分',exact:true}).click();
  await expect(page.locator('.grading-actionbar')).toContainText('操作结果待核对');
  await context.clearCookies();
  await page.getByRole('button',{name:'核对本题操作结果',exact:true}).last().click();
  await expect(page).toHaveURL(/\/live\/login(?:\?|$)/);
  await submitLogin(page);
  await expect.poll(() => new URL(page.url()).searchParams.get('answerId')).toBe(answerId);
  await expect(page.getByTestId('live-grading-answer')).toContainText('3分 · 已阅');
  await expect(page.getByRole('button',{name:'核对本题操作结果',exact:true})).toHaveCount(0);
  expect(formalWrites).toBe(1);
  expect(await read(page,answerId)).toMatchObject({version:before.version+1,score:3,gradingDraft:null});
});

test('服务器草稿刷新恢复，切题和离页三选只保存或放弃草稿，不确认成绩',async({page})=>{
 await login(page);await open(page,1,5);await expect(score(page)).toHaveAttribute('data-selected-score','');await expect(comment(page)).not.toHaveValue('');const initial=await read(page,fixture.draftAnswerId);await page.getByRole('button',{name:'放弃本题草稿',exact:true}).first().click();await expect(comment(page)).toHaveValue('');const discarded=await read(page,fixture.draftAnswerId);expect(discarded.gradingDraft).toBeNull();expect(discarded.version).toBe(initial.version+1);expect(discarded.score).toBeNull();
 await selectScore(page,'2');await comment(page).fill('仅草稿，不是正式成绩');await page.getByRole('link',{name:'账户',exact:true}).click();let decision=page.getByRole('dialog',{name:'本题还有评分草稿',exact:true});await decision.getByRole('button',{name:'取消',exact:true}).click();await expect(comment(page)).toHaveValue('仅草稿，不是正式成绩');await page.getByRole('link',{name:'账户',exact:true}).click();decision=page.getByRole('dialog',{name:'本题还有评分草稿',exact:true});await decision.getByRole('button',{name:'保存草稿后切换',exact:true}).click();await expect(page).toHaveURL(/\/live\/account$/);expect((await read(page,fixture.draftAnswerId)).score).toBeNull();
 await open(page,1,5);await expect(score(page)).toHaveAttribute('data-selected-score','2');await expect(comment(page)).toHaveValue('仅草稿，不是正式成绩');await page.reload();await expect(comment(page)).toHaveValue('仅草稿，不是正式成绩');await page.getByRole('button',{name:'批阅第4题',exact:true}).click();await page.getByRole('dialog',{name:'本题还有评分草稿',exact:true}).getByRole('button',{name:'放弃本题草稿',exact:true}).click();await expect(page.getByTestId('live-grading-answer')).toContainText('第4题');expect((await read(page,fixture.draftAnswerId)).gradingDraft).toBeNull();expect((await read(page,fixture.draftAnswerId)).score).toBeNull();
});

test('双页面版本冲突保留双方内容，明确确认才采用新版本；不能静默删除他页草稿',async({page,context})=>{
 await login(page);await open(page,6);const other=await context.newPage();await other.goto(page.url());await expect(score(other).getByRole('radio').first()).toBeEnabled();let release!:()=>void,captured!:()=>void;const gate=new Promise<void>(r=>release=r),seen=new Promise<void>(r=>captured=r);await other.route('**/grading-draft',async route=>{if(route.request().method()!=='PUT')return route.continue();captured();await gate;await route.continue();});await selectScore(other,'2');await comment(other).fill('第二页内容');await other.getByRole('button',{name:'保存草稿',exact:true}).click();await seen;await selectScore(page,'3');await comment(page).fill('第一页内容');await page.getByRole('button',{name:'保存草稿',exact:true}).click();await saved(page);release();await expect(other.locator('.grading-conflict')).toContainText('第一页内容');await expect(other.locator('.grading-conflict')).toContainText('第二页内容');const before=await read(page,fixture.students[6].answerIds[3]);await other.getByRole('button',{name:'放弃本题草稿',exact:true}).first().click();expect((await read(page,before.answerId)).version).toBe(before.version);await other.getByRole('button',{name:'将本页内容保存为草稿',exact:true}).click();await saved(other);expect((await read(page,before.answerId)).gradingDraft.comment).toBe('第二页内容');await other.close();
});

test('真实草稿和正式评分成功但503，仅核对A43，不重发评分',async({page})=>{
 await login(page);await open(page,7);let drafts=0,grades=0;await page.route('**/grading-draft',async route=>{if(route.request().method()!=='PUT')return route.continue();drafts++;await route.fetch();await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'unknown'}}});});await selectScore(page,'1.5');await page.getByRole('button',{name:'保存草稿',exact:true}).click();await expect(page.locator('.grading-actionbar')).toContainText('操作结果待核对');expect(drafts).toBe(1);await page.getByRole('button',{name:'核对本题操作结果',exact:true}).last().click();await saved(page);expect(drafts).toBe(1);await page.unroute('**/grading-draft');await page.route('**/grade',async route=>{grades++;await route.fetch();await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'unknown'}}});});await page.getByRole('button',{name:'确认评分',exact:true}).click();await expect(page.locator('.grading-actionbar')).toContainText('操作结果待核对');await page.getByRole('button',{name:'核对本题操作结果',exact:true}).last().click();await expect(page.getByTestId('live-grading-answer')).toContainText('1.5分 · 已阅');await page.getByRole('button',{name:'刷新阅卷',exact:true}).click();await page.getByRole('button',{name:'确认评分',exact:true}).click();expect(grades).toBe(1);
});

test('正式评分成功而队列刷新失败，仅重读；新范围读取失败不能继续评旧学生',async({page})=>{
 await login(page);await open(page,8);let failQueue=false,grades=0;await page.route('**/grading-queue?*',async route=>{if(failQueue){failQueue=false;await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'queue unavailable'}}});}else await route.continue();});await page.route('**/grade',async route=>{grades++;await route.continue();});await selectScore(page,'4');await page.getByRole('button',{name:'保存草稿',exact:true}).click();await saved(page);failQueue=true;await page.getByRole('button',{name:'确认并继续',exact:true}).click();await expect(page.getByText(/评分已确认，队列刷新失败/)).toBeVisible();await page.getByRole('button',{name:'只刷新队列与详情',exact:true}).click();await page.getByRole('button',{name:'确认评分',exact:true}).click();expect(grades).toBe(1);
 await page.route('**/grading-queue?*',async route=>{if(new URL(route.request().url()).searchParams.has('classId'))await route.fulfill({status:503,json:{error:{code:'DEPENDENCY_UNAVAILABLE',message:'scope unavailable'}}});else await route.continue();});const detail=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}`),classes=(await detail.json()).classes;await expect(page.getByRole('combobox',{name:'阅卷班级',exact:true})).toBeEnabled();await page.getByRole('combobox',{name:'阅卷班级',exact:true}).press('Enter');await expect(page.getByRole('combobox',{name:'阅卷班级',exact:true})).toHaveAttribute('aria-expanded','true');await page.getByRole('option',{name:classes[0].name,exact:true}).click();await expect(score(page)).toHaveCount(0);await expect(page.getByRole('button',{name:'确认评分',exact:true})).toBeDisabled();await expect(page.getByRole('button',{name:'保存草稿',exact:true})).toBeDisabled();
});

test('按题连续队列使用after答案，全部队列末尾停止，未交作答不成为零分答案',async({page})=>{
 await login(page);await open(page,9,4,'question');await selectScore(page,'5');await page.getByRole('button',{name:'确认并继续',exact:true}).click();await expect(page).toHaveURL(new RegExp(`after=${fixture.students[9].answerIds[3]}`));await expect(page.getByTestId('live-grading-answer')).not.toContainText(fixture.students[9].name);const response=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/grading-queue?mode=question&reviewStatus=all&paperItemId=${fixture.paperItemIds[3]}&pageSize=100`);expect(response.status()).toBe(200);const last=(await response.json()).items.at(-1);await page.goto(`${path()}?${new URLSearchParams({mode:'question',reviewStatus:'all',paperItemId:fixture.paperItemIds[3],answerId:last.answerId,taskStudentId:last.taskStudentId})}`);await expect(score(page).getByRole('radio').first()).toBeEnabled();await selectScore(page,'0');await page.getByRole('button',{name:'确认并继续',exact:true}).click();await expect(page.getByText(/已到当前队列末尾/)).toBeVisible();expect(new URL(page.url()).searchParams.get('answerId')).toBe(last.answerId);
 for(const id of fixture.unsubmittedTaskStudentIds){const unsubmitted=await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/submissions/${id}`);expect(unsubmitted.status()).toBe(409);expect((await unsubmitted.json()).error.code).toBe('NOT_SUBMITTED');}
});

test('教师和学生隔离，跨任务深链不展示旧答案',async({page,browser})=>{
 await login(page);await open(page,10);await page.goto(`${path(fixture.otherTaskId)}?mode=question&paperItemId=${fixture.paperItemIds[3]}&answerId=${fixture.students[10].answerIds[3]}&taskStudentId=${fixture.students[10].taskStudentId}`);await expect(score(page)).toHaveCount(0);await expect(page.getByRole('button',{name:'确认评分',exact:true})).toBeDisabled();
 for(const credentials of[otherTeacher,student]){const context:BrowserContext=await browser.newContext({baseURL});const other=await context.newPage();await login(other,credentials);const response=await other.request.get(`/api/v1/teacher/tasks/${fixture.taskId}/answers/${fixture.pendingAnswerId}`);expect(response.status()).toBe(credentials===student?403:404);await other.goto(path());if(credentials===student){await expect(other).toHaveURL(/\/live\/student\/tasks$/);await expect(other.getByTestId('live-sidebar')).toHaveCount(0);}else{await expect(score(other)).toHaveCount(0);}await context.close();}
 await open(page,10);await comment(page).fill('换身份必须移除的旧教师草稿');await page.getByRole('button',{name:'保存草稿',exact:true}).click();await saved(page);const peer=await page.context().newPage();await peer.goto('/live/account');await peer.getByRole('button',{name:'退出登录',exact:true}).click();await expect(peer).toHaveURL(/\/live\/login/);await expect(page).toHaveURL(/\/live\/login/);await login(peer,student);await expect(page).toHaveURL(/\/live\/student\/tasks$/);await expect(score(page)).toHaveCount(0);await expect(page.getByText('参考与评分',{exact:true})).toHaveCount(0);await expect(page.getByTestId('live-sidebar')).toHaveCount(0);await expect(page.locator('.grading-answer-scroll img')).toHaveCount(0);
});
