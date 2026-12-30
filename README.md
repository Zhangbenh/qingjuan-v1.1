# 青卷 · 教师主导刷题系统

核心流程：维护题目 → 手工组卷 → 发布给班级 → 学生提交 → 教师收卷阅卷 → 查看分析。

腾讯云试运行入口：<https://zhangbenchley.cn/qingjuan/>。云端现为试运行主数据，本机保留开发副本；[部署、备份与回退记录](docs/DEPLOYMENT.md)。

- [前端启动与演示说明](frontend/README.md)：Vue 3桌面前端，包含真实管理入口和保留的IndexedDB完整演示。
- [教师工作台](docs/teacher-workbench.md)：默认教师首页、全历史收卷与阅卷概况、独立优先待阅任务。
- [真实服务启动](backend/README.md)：账号会话、班级学生、题库图片、组卷与发布任务；网页入口 `/live/login`。
- [真实服务验收](backend/ACCEPTANCE.md)：真实数据库、接口、权限与浏览器闭环测试结果。
- [首轮收尾验收](docs/first-round-cleanup-acceptance.md)：个人截止提示、创建异常核对、统一时间及契约文档修正。
- [题库与图片说明](docs/question-media.md)：图文编辑、私有文件、权限、保存补偿和只读核对。
- [图片识题归档说明](docs/question-recognition-archive.md)：识题API、后台和入口已停用；现有草稿通过手工校对维护。
- [批量导入说明](docs/question-import.md)：旧 V3 ZIP 流程及已登记旧包的回执核对。当前网页入口已关闭，接口返回 410。
- [AI 导题 MCP](docs/ai-import-mcp.md)：用 Bearer 密钥连接 `/api/v1/ai-import/mcp`。
- [016 上线与回退](docs/deploy-016-ai-question-import.md)：AI 导题、旧入口关闭和 Nginx 流式转发。
- [试卷与组卷说明](docs/papers.md)：选题、卷内修改、整卷保存、复制及归档边界。
- [发布任务说明](docs/tasks.md)：同科发布、固定名单、时间配置、派生状态、重复请求及手动结束。
- [真实前端统一外壳](docs/frontend-shell-unification.md)：原设计基线、教师导航、布局适配及保护边界。
- [五年级50题导入预览](import-packages/grade5-science-a3-v1/preview.html)：A3图文对齐版的离线核对包，尚未入库；[构建与校验工具](tools/exam_import/README.md)。
- [数据库启动与管理](database/README.md)：独立 PostgreSQL 17、原业务表、知识目录、导入回执与识题任务、迁移及隔离验证。
- [数据库契约规则](docs/database-contract.md)：字段、关系、状态、权限边界、事务与统计规则。
- [API 清单与关键规则](docs/api-contract.md)：85项当前可用业务接口、5个已归档识题接口、班级学情R02和年级学情R03已实现，以及权限、版本、重试和阅卷队列规则。
- [API 参数与返回字段](docs/api-reference.md)：逐接口字段、模型和错误对应；配套 [登录会话规则](docs/auth-session.md) 与 [OpenAPI 文件](docs/openapi.json)。
- [API 的 GitHub 对照检查](docs/api-github-review.md)：Moodle、PrairieLearn、XZS、OES 的源码依据、差异与取舍。
- [数据库验收记录](database/ACCEPTANCE.md)：实际建库与测试结果。

真实入口已通过后端连接PostgreSQL。保留A01—A90共90个操作编号，其中85项当前可用，图片识题A62—A66共5项已归档；题库通过手工录题和 AI 导题维护；旧 ZIP 导入和识题接口返回 410，代码与数据保留。原完整演示仍使用IndexedDB。班级学情R02和年级学情R03已实现。同目录的OES、Moodle保留为参考项目。

任务时间基础支持计划开放、统一截止及个人时长配置。教师端根据服务器时间显示待开始、开放中、已截止或已结束；到期不自动改写任务status；真实学生可开始、保存、提交，后台按个人截止收取已保存答案并在重启后补偿。详见[学生答题](docs/student-tasks.md)。

知识点采用四层标准目录及题目具体点关联；录题只传编号，独立标签由服务器生成，历史试卷冻结。见[知识点实体、契约与迁移](docs/knowledge.md)。

侧栏“学情分析”现为单次分析与成绩矩阵的主入口，先选择一次发布任务，任务详情继续保留快捷入口。仅正式评分计入统计，矩阵先只读核查，再明确进入阅卷改分；教师端学生分析已接入历次任务、成绩变化与冻结知识点表现，班级、年级分析继续占位。详见[单次分析说明](docs/task-analysis.md)、[学生分析说明](docs/student-analysis.md)和[学生分析验收](docs/student-analysis-acceptance.md)。

当前题库入口是「AI 导题」和「新增题目」。草稿在题库「待校对草稿」中确认。旧 V3 ZIP 说明见[ZIP知识点匹配说明](docs/question-import-matching.md)，对应接口当前返回 410。
