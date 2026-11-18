# API 第一阶段 GitHub 对照检查

本文件保留第一阶段纯设计检查的证据与取舍。此后账号、班级名单、题库图片、试卷及发布任务的39个接口已实施，当前运行结果另见 [后端验收](../backend/ACCEPTANCE.md)；下文“没有实现／测试后端”限定于当时的对照检查，不是当前工程状态。

日期：2026-11-10。检查对象是已经完成的 [API 契约](api-contract.md)、[字段定义](openapi.json) 与 [会话规则](auth-session.md)。本次直接阅读上游源码；没有运行这些项目，也没有实现或测试我们的 HTTP 后端。

**结论：现有 54 个接口的核心职责可以保留，没有发现需要推翻清单或新增业务表的依据。** 下列相似设计为我们的方案提供参考；存在差异的地方按本项目的“一次作答、教师主导、本轮不做历史重考”范围作出取舍，不能将上游实现描述为已经被我们复用或验证。

## 1. 来源与版本

| 项目 | 本次核查的固定提交 | 主要查看内容 |
| --- | --- | --- |
| [Moodle](https://github.com/moodle/moodle) | [`058099166981`](https://github.com/moodle/moodle/commit/0580991669815767026aea115a2053e2040378af) | 自动保存、交卷、动作序列、人工评分、待阅分页 |
| [PrairieLearn](https://github.com/PrairieLearn/PrairieLearn) | [`a18c5833443a`](https://github.com/PrairieLearn/PrairieLearn/commit/a18c5833443ada00c9b8f1011c82ac714a701a79) | 提交与评分记录、并发修改、会话和接口认证边界 |
| [学之思 XZS](https://github.com/mindskip/xzs) | [`743cdf1bf4a7`](https://github.com/mindskip/xzs/commit/743cdf1bf4a7681f6daa1150283edf58132680c0) | 任务卷的一次作答、逐题记录、待批状态、响应与安全配置 |
| [Online-Testing-Platform / OES](https://github.com/chachae/Online-Testing-Platform) | [`2fa912e3defa`](https://github.com/chachae/Online-Testing-Platform/commit/2fa912e3defa69b472b2e397bc6e49019c1e5b5d) | 按学生组织主观题、成绩分段与历史数据来源 |

版本号限定本次结论的适用范围，不表示对整个项目的质量或所有版本作出评价。

## 2. 保存、交卷与版本

### Moodle：保存与交卷分开，但动作序号不是我们的版本号

Moodle 的 `save_attempt` 和 `process_attempt` 分别处理自动保存和交卷，共用验证检查作答归属、权限和结束状态。[归属与状态校验](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/mod/quiz/classes/external.php#L1088-L1122)、[保存实现](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/mod/quiz/classes/external.php#L1508-L1546)、[提交实现](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/mod/quiz/classes/external.php#L1608-L1648)。

因此保留 A52“保存一道答案”和 A53“正式交卷”，每次都由服务器检查当前学生及任务状态。我们的提交请求使用已保存答案的版本清单，不再携带整卷旧答案，以免交卷时覆盖已经保存的新内容。

需要区分：Moodle 的 `sequencecheck` 根据实际动作步骤计算，会扣除自动保存步骤；普通动作序列不符会抛错，自动保存路径可能跳过不匹配项。`save_attempt` 的整体成功标记不能直接解释为每一道答案都按我们的规则完成了保存。[序号定义](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/question/engine/questionattempt.php#L436-L450)、[序列检查分支](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/question/engine/questionusage.php#L791-L824)。

我们的决定保持不变：`version` 属于一条逐题作答记录；每次实际修改加一，学生和教师共用。旧版本明确返回 `409 VERSION_CONFLICT`，不能跳过保存后仍告诉用户“已保存”。这是一项本项目规则，不能称为复制 Moodle 的步骤机制。

### XZS：一次作答与网络重试需要分别处理

XZS 在任务卷已经有作答记录时返回不能重复作答；提交控制器随后返回失败提示。[一次作答判断](https://github.com/mindskip/xzs/blob/743cdf1bf4a7681f6daa1150283edf58132680c0/source/xzs/src/main/java/com/mindskip/xzs/service/impl/ExamPaperAnswerServiceImpl.java#L65-L98)、[提交结果处理](https://github.com/mindskip/xzs/blob/743cdf1bf4a7681f6daa1150283edf58132680c0/source/xzs/src/main/java/com/mindskip/xzs/controller/student/ExamPaperAnswerController.java#L65-L82)。

我们保留每名学生每任务一次作答，但已经成功交卷的重试返回原回执。这可以处理“服务器已经保存，浏览器没有收到响应”的情况；它不等于允许第二次作答。仍须先验证本人身份和任务归属，不依据客户端传入的学生编号确认回执。

## 3. 教师阅卷与统计

| 对照发现 | 本项目决定 |
| --- | --- |
| Moodle 人工评分检查答卷已完成、评分权限、请求校验及分值范围，再保存。[源码](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/mod/quiz/comment.php#L31-L87) | A44—A46 每次检查任务发布教师、已提交状态及题目满分。评分草稿和正式评分分别保存；草稿不参与统计。此处查到的是 Moodle 页面提交流程，不能据此声称 Moodle 有与我们相同的持久评分草稿 API。 |
| Moodle 在待阅集合缩小后保持原分页位置，避免跳过剩余项。[源码](https://github.com/moodle/moodle/blob/0580991669815767026aea115a2053e2040378af/public/mod/quiz/report/grading/report.php#L142-L154) | A41 保留学生／题目两种明确单位和剩余队列规则，保存成功后再定位下一项；不能简单将页码加一。 |
| OES 把主观题记录按学生分组，读取学生、总分及各题内容组成阅卷对象。[源码](https://github.com/chachae/Online-Testing-Platform/blob/2fa912e3defa69b472b2e397bc6e49019c1e5b5d/oes-service/src/main/java/com/chachae/exam/service/impl/StuAnswerRecordServiceImpl.java#L68-L106) | A42 返回某学生整卷、A43 返回单题，支持按学生和按题阅卷。我们读取冻结题面与名单，不在历史阅卷中重新依赖可变题库和当前班级。 |
| XZS 同时保留作答总记录、逐题记录，并设置待批／完成状态。[源码](https://github.com/mindskip/xzs/blob/743cdf1bf4a7681f6daa1150283edf58132680c0/source/xzs/src/main/java/com/mindskip/xzs/service/impl/ExamPaperAnswerServiceImpl.java#L244-L266) | 保留任务参与、逐题答案、阅卷状态的分工；未评分用 `null` 表示，已确认零分用 `0`，整体均分仅纳入完整阅完的答卷。 |
| OES 的该成绩分析方法按固定原始分数划档，并用学生当前班级过滤。[源码](https://github.com/chachae/Online-Testing-Platform/blob/2fa912e3defa69b472b2e397bc6e49019c1e5b5d/oes-service/src/main/java/com/chachae/exam/service/impl/ScoreServiceImpl.java#L244-L285) | 保留按试卷满分换算分段，班级筛选使用发布时快照。40 分卷的 24 分按 60% 处理；学生转班不能改变旧任务的班级统计。 |

## 4. 会话与复杂度的取舍

XZS 的本次安全配置区分学生／管理接口，退出时使 HTTP 会话失效；同时配置了关闭 CSRF 和通配来源等设置。[源码](https://github.com/mindskip/xzs/blob/743cdf1bf4a7681f6daa1150283edf58132680c0/source/xzs/src/main/java/com/mindskip/xzs/configuration/spring/security/SecurityConfigurer.java#L80-L113)。我们借鉴真实身份下的入口划分，继续使用已定的同源 Cookie、写请求令牌和精确来源检查；角色判断后还须执行对象权限校验。

PrairieLearn 提供了另一组有用参照，但其支持的业务比本轮范围更多：

| 上游实际机制 | 我们的取舍 |
| --- | --- |
| 保存前锁定题目变体、检查题目及整份作答仍开放，再插入新的提交记录。[源码](https://github.com/PrairieLearn/PrairieLearn/blob/a18c5833443ada00c9b8f1011c82ac714a701a79/apps/prairielearn/src/lib/grading.ts#L92-L173) | 借鉴事务内再次检查状态；当前只更新每题的一条答案，不引入每次输入的提交历史。 |
| 人工评分比较 `instance_questions.modified_at`，参数可以为空，比较精度为毫秒，并锁定整份作答。[源码](https://github.com/PrairieLearn/PrairieLearn/blob/a18c5833443ada00c9b8f1011c82ac714a701a79/apps/prairielearn/src/lib/manualGrading.sql#L440-L482) | 这不是答案行的共享版本。我们的 `expectedVersion` 必填；其他资料的 `expectedUpdatedAt` 保留服务器完整精度，不能照搬截断规则。 |
| 并发冲突时仍可能记录评分任务，但跳过当前提交、题目及整卷分数更新。[源码](https://github.com/PrairieLearn/PrairieLearn/blob/a18c5833443ada00c9b8f1011c82ac714a701a79/apps/prairielearn/src/lib/manualGrading.ts#L684-L755) | 首轮不建评分任务历史。冲突返回 409、保留表单；正式分数、草稿、版本及统计不能被部分修改。 |
| 网页配置 PostgreSQL 会话存储与 HttpOnly Cookie，`/pl/api/` 则绕过会话，并在 CSRF 中间件处排除。[会话配置](https://github.com/PrairieLearn/PrairieLearn/blob/a18c5833443ada00c9b8f1011c82ac714a701a79/apps/prairielearn/src/server.ts#L173-L224)、[CSRF 路径例外](https://github.com/PrairieLearn/PrairieLearn/blob/a18c5833443ada00c9b8f1011c82ac714a701a79/apps/prairielearn/src/server.ts#L535-L537) | 我们的 `/api/v1` 是浏览器 Cookie 接口，不能按路径名字照搬免 CSRF 例外；继续执行已定来源和令牌校验。 |

本轮不引入多次提交历史、评分任务表、外部 API 令牌或微服务。后续若需要多次作答、评分追溯或外部接入，再分别设计这些能力。

## 5. 后端实施时必须验证

这些是本次对照后再次确认的验收要求，当前没有 HTTP 实测结果：

| 场景 | 必须达到的结果 |
| --- | --- |
| 两窗口同时保存同一道题 | 旧版本明确冲突；不能静默跳过后显示成功 |
| 交卷成功但响应丢失，随后任务关闭 | 重试取得原回执，不新增答卷，不改报关闭错误 |
| 草稿刚保存就确认评分 | 确认使用保存返回的新版本；不能串学生或提前切换 |
| 同一教师两个窗口同时修改评分 | 冲突请求不改变正式分数、评分草稿、版本或统计，不留下半次保存 |
| 阅掉一项后队列缩小，期间又有学生提交 | 剩余项和新到项都能找到，不按旧页码跳项 |
| 40 分试卷、零分、待阅及转班 | 分段、有效人数及冻结班级范围一致 |
| Cookie 登录后的写请求没有 CSRF，或访问他人的对象 | 按契约拒绝，不因路径含 `api` 或已通过角色检查而放行 |

本次仅补充来源、设计取舍和后续验收依据。54 个接口、126 个字段模型、10 张业务表及既有单版本规则不变；不编写后端、不执行迁移、不修改前端演示。

## 6. 任务时限对照与第一阶段取舍（2026-11-11）

上节结尾保留的是初次设计审查时的状态。当前A55后为55项目标／40项已实现，任务时限不增加API路径；本阶段实际检查另见后端验收。

| 上游源码观察 | 本项目采用的原则 |
| --- | --- |
| Moodle将开始后时长与统一关闭取较早值。[个人时限](https://github.com/moodle/moodle/blob/main/public/mod/quiz/accessrule/timelimit/rule.php#L47-L52) | 分开定义任务开放、统一截止与个人时长；个人时长不等于整任务剩余时间。 |
| Moodle另有后台扫描过期作答，并调用过期处理。[后台任务](https://github.com/moodle/moodle/blob/main/public/mod/quiz/classes/task/update_overdue_attempts.php) | 学生阶段需要持久、可重试的后台最终化；教师时间基础阶段没有后台进程，不把配置保存称为自动交卷。 |
| Canvas从实际开始计算个人结束，并受统一lock_at约束。[时限计算](https://github.com/instructure/canvas-lms/blob/master/app/models/quizzes/quiz.rb#L720-L750) | 时间属于某次发布和个人开始；同一模板可以重复使用不同时间，不修改试卷内容。 |
| PrairieLearn创建个人date_limit，并在服务器拒绝超时保存／评分。[创建](https://github.com/PrairieLearn/PrairieLearn/blob/c9d390531518401345043febddcae87723c4e8f9/apps/prairielearn/src/lib/assessment.sql#L21-L47)、[服务端检查](https://github.com/PrairieLearn/PrairieLearn/blob/c9d390531518401345043febddcae87723c4e8f9/apps/prairielearn/src/pages/studentInstanceQuestion/studentInstanceQuestion.ts#L203-L243) | 浏览器计时只是提示，未来每次学生写入都必须在服务器检查时间。 |
| PrairieLearn的autoClose扫描按modified_at判断不活动，并非按个人到期即时扫描。[后台SQL](https://github.com/PrairieLearn/PrairieLearn/blob/c9d390531518401345043febddcae87723c4e8f9/apps/prairielearn/src/cron/autoFinishExams.sql#L10-L38) | 不把“不活动清理”和“到期自动收卷”混为同一能力。 |
| 原OES使用页面倒计时触发表单提交。[学生页面](https://github.com/chachae/Online-Testing-Platform/blob/master/oes-core/src/main/resources/templates/student/exam/api/api.html#L3-L14) | 可参考显示方式；新系统时间判断与后续最终化均由服务器承担。 |

本轮选择先做三项NULL兼容字段、A38及查询扩展、availability和教师页面。保留status=open/closed与手动结束不代交；计时开始前题面和题图授权边界同步进入契约，A12新时间任务的图片读取已经按该边界实施。下一阶段才实施学生开始／保存／提交、个人有效截止和自动收卷，详见[任务说明](tasks.md)。
