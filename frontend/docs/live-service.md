# 真实服务入口

已接入 A01–A04、A06–A35，共34项能力。真实登录不会把原演示教学流程改成真实业务。

| 页面 | 功能 | 数据入口 |
|---|---|---|
| `/live/login` | 匿名会话引导、真实账号登录 | `GET /me` → `POST /auth/login` |
| `/live/account` | 当前本人资料、改密、退出 | `GET /me`、`PUT /me/password`、`POST /auth/logout` |
| `/live/teacher/classes` | 可见班级筛选、分页、刷新恢复 | `GET /teacher/classes` |
| `/live/teacher/classes/:classId` | 学生名单、任教配置双标签、学生资料与关系维护 | A21–A35 |
| `/live/teacher/questions` | 我的题库、筛选分页、预览、归档恢复 | A06、A07、A10 |
| `/live/teacher/questions/new`、`/live/teacher/questions/:questionId/edit` | 五题型完整编辑、题干和选项图文、稳定图片引用 | A07–A12 |
| `/live/teacher/papers` | 我的试卷、筛选分页、整卷预览 | A13、A14 |
| `/live/teacher/papers/new`、`/live/teacher/papers/:paperId/edit` | 批量选题、卷内改题/配图、排序计分、整卷保存、复制/归档/删除 | A14–A19 |

接口统一加 `/api/v1` 前缀。教师进入班级页，学生仅进入账户页。负责人按返回的 `allowedActions`、`canManage` 操作；普通任课教师只看基本名单及任教信息，不显示登录名与维护按钮。页面入口的限制用于界面导航，服务端仍须独立执行权限检查。

## 职责与会话边界

- `src/live/types.ts`：对应接口字段，使用契约中的 camelCase，不沿用演示模型。
- `src/live/http.ts`：同源 Cookie、JSON 和 CSRF 请求头、错误码及网络错误；每次调用只请求一次。
- `src/live/session.ts`：当前身份、内存 CSRF、会话刷新和失效、按会话代次丢弃迟到响应、标签页同步。
- `src/live/class-filters.ts`：筛选与网址相互转换；校验页码、年级和连续学年。
- 页面：登录表单、账户与密码表单、班级列表；不访问 IndexedDB。
- `src/live/roster/api.ts`：独立的班级与学生数据访问，所有请求复用会话安全请求能力。
- `src/live/roster/types.ts`、`validation.ts`：班级/名单/任教契约及表单约束。
- `src/live/roster/draft-guard.ts`：统一保存、放弃、取消切换与离页提醒，也用于退出前确认。
- `src/live/roster/flows.ts`：班级详情读取、学生/任教编辑草稿、权限范围、保存及刷新顺序，保留打开时的编辑基线。
- `src/live/roster/ClassDetailPage.vue`：组合班级详情、学生资料抽屉及维护表单；`CreateClassDialog.vue` 用于列表新建班级。

不把身份、密码、CSRF 写入 localStorage、sessionStorage 或 IndexedDB。浏览器管理 HttpOnly Cookie；CSRF 留在当前页面内存。首次进入、刷新和重新聚焦时通过 `/me` 确认当前账户；没有定时心跳。标签页通过 BroadcastChannel 通知重新确认，不广播身份或令牌。

确认账户期间以遮罩隐藏工作区并停止写入，原用户的表单仅留在内存中；同用户恢复时保留输入，确认换人/失效时销毁。核验连接失败允许重试，不解除遮罩。旧请求不能更新新账户页面。改密及退出仅在服务返回成功后清除本地身份。网络失败不会自动重复任何写请求，用户核实状态后主动重试。密码按原文发送，不去除空格。新密码按 Unicode 字符数校验 15–128 字符。

班级新建由用户填写名称、学年、年级与班号；建立后只改名称。新建学生填写姓名、账号、学号及初始密码，不随机生成、不回显密码。学生列表无账号及编辑基线，维护前须读取 A29。停用保留在班关系，离班只结束关系；转班/续班绑定原 `membershipId`，目标从自己负责的使用中班级分页选择。任教配置一次提交完整教师/学科集合，空集合明确确认。

编辑基线固定为打开表单时的服务器原始时间字符串，包含微秒；后台刷新不会替换草稿基线。409保留输入并提示重新核对。写入成功后关闭表单，再刷新人数及列表；刷新失败明确告知已保存，只重试读取。表单关闭、切学生/标签/路由以及退出时，未保存修改提供保存、放弃、取消；刷新和关闭浏览器使用原生提醒。密码从不放入网址或浏览器持久存储。

重置密码会推进学生的账号更新时间，成功后的读取同时刷新 A29，取得新编辑基线；读取失败时停用维护按钮并提供仅重读入口，不重新提交重置。续班目标学年改变会立即清除旧目标并作废未完成查询，保存时再次核对目标实际学年。新建结果因网络或响应错误无法确认时保留输入，提示先查询学年班号或姓名学号再决定是否重试。

## 本地代理

```sh
QINGJUAN_BACKEND_URL=http://127.0.0.1:8000 npm run dev
```

此变量只供 Vite 服务器使用。代理保留浏览器 Origin，后端允许来源应包含实际前端地址（普通开发为 `http://127.0.0.1:5173`）。生产环境应由同源反向代理转发 `/api/v1`，不能把 Vite 开发服务器当作生产部署。

## 验证

```sh
npm test
npm run build
npm run test:e2e
```

`tests/live.test.ts` 验证匿名引导、CSRF、写请求不重发、并发登录、注销与改密失败、身份切换后迟到响应、会话撤销和筛选网址。原有演示 E2E 独立保留。

`tests/roster.test.ts` 验证同用户/换用户工作区边界、PATCH与微秒基线、409错误字段、密码输入边界，以及转班/续班/离班和完整任教配置的请求契约。`live-e2e/roster.spec.ts` 通过临时库真实接口完成名单链、只读权限、保草稿/冲突及保存成功但刷新失败场景。

题库模块与媒体传输见 [questions.md](questions.md)。`tests/questions.test.ts` 验证五型、图片数量/格式/像素、原始分值、未知写结果、图文顺序和multipart/Blob边界；`live-e2e/questions.spec.ts` 覆盖真实闭环、权限、上传复用、409、创建后退出失败和503恢复。该题库阶段真实套件合计14项；本次试卷增加6项，验收结果另见acceptance.md。凭据仍只来自临时环境；图片文件也使用临时媒体目录。

真实端到端测试由临时数据库和临时后端提供账号，通过环境变量注入，不使用内置主库账号。`backend/tests/run_live_e2e.py` 默认为四个spec分别准备独立的数据库、API进程与媒体目录，顺序执行并清理，不修改生产限流来适应测试。各临时组执行：

```sh
npm run test:e2e:live
```

运行条件：`QINGJUAN_E2E_DISPOSABLE=1`、`QINGJUAN_BACKEND_URL`，以及 `QINGJUAN_E2E_TEACHER_A_LOGIN/PASSWORD`、`QINGJUAN_E2E_TEACHER_B_LOGIN/PASSWORD`、`QINGJUAN_E2E_STUDENT_LOGIN/PASSWORD`。缺少临时库标记或凭据会跳过；标记存在但未指定临时服务则拒绝运行。前端测试服务默认使用5180，可通过 `QINGJUAN_E2E_BASE_URL` 改端口。真实测试禁用 trace，避免表单凭据写入跟踪文件。


试卷模块详见[papers.md](papers.md)。`tests/papers.test.ts`和`tests/paper-flow.test.ts`验证副本、ID映射、整数分、整卷边界及失败恢复；`live-e2e/papers.spec.ts`通过临时真实服务验证五型组卷、跨题图片、复制归档删除、409、503、批选与权限。DELETE仅使用查询中的原样更新时间和CSRF，不发送JSON请求体。试卷发布未在本阶段接入。

当前最终验证为85项单元测试、20项真实浏览器测试以及类型/生产构建通过；独立真实HTTP验证确认转发头不能绕过IP登录限流。完整时间与截图见[验收记录](acceptance.md)。
