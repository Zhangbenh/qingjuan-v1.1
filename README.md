# 青卷 · 教师主导刷题系统

核心流程：维护题目 → 手工组卷 → 发布给班级 → 学生提交 → 教师收卷阅卷 → 查看分析。

- [前端启动与演示说明](frontend/README.md)：Vue 3桌面前端，包含真实管理入口和保留的IndexedDB完整演示。
- [真实服务启动](backend/README.md)：账号会话、班级学生管理、题库图片与手工组卷；网页入口 `/live/login`。
- [真实服务验收](backend/ACCEPTANCE.md)：真实数据库、接口、权限与浏览器闭环测试结果。
- [题库与图片说明](docs/question-media.md)：图文编辑、私有文件、权限、保存补偿和只读核对。
- [试卷与组卷说明](docs/papers.md)：选题、卷内修改、整卷保存、复制及归档边界。
- [五年级50题导入预览](import-packages/grade5-science-a3-v1/preview.html)：A3图文对齐版的离线核对包，尚未入库；[构建与校验工具](tools/exam_import/README.md)。
- [数据库启动与管理](database/README.md)：独立 PostgreSQL 17、10 张业务表、迁移及隔离验证。
- [数据库契约规则](docs/database-contract.md)：字段、关系、状态、权限边界、事务与统计规则。
- [API 清单与关键规则](docs/api-contract.md)：54 个首轮接口、3 个预留接口，以及审查补充的权限、版本、重试和阅卷队列规则。
- [API 参数与返回字段](docs/api-reference.md)：逐接口字段、模型和错误对应；配套 [登录会话规则](docs/auth-session.md) 与 [OpenAPI 文件](docs/openapi.json)。
- [API 的 GitHub 对照检查](docs/api-github-review.md)：Moodle、PrairieLearn、XZS、OES 的源码依据、差异与取舍。
- [数据库验收记录](database/ACCEPTANCE.md)：实际建库与测试结果。

真实入口已通过后端连接PostgreSQL，累计开放A01—A04、A06—A35共34个业务接口；原完整演示仍使用IndexedDB。其余20个目标业务接口及长期学情接口尚未实现。同目录的OES、Moodle保留为参考项目。
