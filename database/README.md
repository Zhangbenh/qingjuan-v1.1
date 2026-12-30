# 青卷数据库

本目录提供独立的 PostgreSQL 17 本地数据库、建表迁移与验证工具。

- **`public`业务表**：核心业务表负责账号、班级、题库、试卷、任务和作答评分；知识业务表为`knowledge_nodes`、`question_knowledge_links`；辅助表包括导入成功回执、历史图片识题任务、ZIP匹配批次／题目映射、管理员操作记录，以及AI导题的`ai_import_keys`、`ai_import_batches`、`ai_import_items`。
- `infra.schema_migrations` 是一张技术记录表，仅记录已执行迁移及文件校验值，不参与业务。
- `auth.sessions`是`public`之外的技术会话表，保存匿名CSRF引导和真实登录状态。
- `public.question_imports`保存教师／包编号、内容摘要与题目编号映射。应用只能读取和追加，不能修改、删除或清空。
- `public.question_import_jobs`与`question_import_items`保存V3 ZIP批次、固定册书、原题号映射与AI知识点建议；唯一可编辑题面仍在`questions`。应用可读取、新增、更新，不可删除或清空；重复迁移和恢复后重授权保留此限制。
- `public.question_recognition_jobs`保存私有原图元数据、识别状态和执行记录；应用可读取、新增和更新，不能物理删除或清空。题库当前编辑稿仍保存在`questions`，原图字节另存私有目录。
- 本地入口：`127.0.0.1:15433`；数据库：`qingjuan`；后端使用的账号：`qingjuan_app`。
- 使用独立 Docker Compose 项目及数据卷；PostgreSQL 镜像通过摘要锁定，见 [compose.yaml](compose.yaml)。
- **原前端演示仍使用 IndexedDB 数据。**真实服务使用独立入口，不将模拟身份或模拟记录自动导入数据库。数据库验证不代表 HTTP 接口已经验收。

## 启动和日常使用

需要 Python 3（标准库即可）、Docker 和 Docker Compose。在项目根目录执行：

```sh
python3 database/manage.py up
python3 database/manage.py status
```

`up` 会生成本地随机密码、启动数据库、执行尚未应用的迁移，并验证应用账号登录。重复执行会检查迁移，不会重复建表或清空数据。

凭据保存在项目根目录的 `.local-database/credentials.env`，目录权限为 `0700`，文件权限为 `0600`，已列入忽略规则。连接工具需要密码时在本机查看该文件即可；不要将文件复制进文档或提交到仓库。`qingjuan_admin` 只用于管理和迁移，后端应使用非超级用户 `qingjuan_app`。

```sh
# 查看状态、迁移、public表及技术会话数量
python3 database/manage.py status

# 进入本地管理 SQL 终端
python3 database/manage.py psql

# 应用新增迁移
python3 database/manage.py migrate

# 停止服务，保留数据卷
python3 database/manage.py stop
```

端口默认仅绑定本机。若启动前发现端口冲突，可以调整本地凭据文件中的 `QINGJUAN_DB_PORT`，然后重新执行 `up`。修改密码文件并不会自动改变已有 PostgreSQL 管理账号的密码；不要删除凭据文件来尝试重置已有数据库。

[pg_hba.conf](pg_hba.conf) 为所有 TCP 连接启用 SCRAM 密码认证，包含容器内的回环地址。容器内 Unix socket 仅用于本机 Docker 管理命令。`up` 和 `test` 同时检查正确密码可以登录、错误密码被拒绝，以及应用账号没有建库、改角色或改表权限。应用账号可以在 `auth.sessions` 执行必要的读取、插入、修改和清理，不能创建认证结构、清空整表或访问 `infra`。

首次需要下载公共镜像时，脚本会使用临时 Docker 客户端配置拉取，避免桌面凭据助手阻塞；不会修改现有 Docker 配置。

## 验证

```sh
python3 database/manage.py test
```

验证命令创建随机名称的 `qingjuan_verify_*` 临时数据库，应用与主库相同的迁移，然后执行契约测试和多连接并发测试。还会把非空测试库备份恢复到另一个临时库，逐表比较业务表、会话表及迁移记录，再验证恢复后的会话全部失效和重复撤销的幂等性。结束时仅删除这些临时库。虚构教师、学生、图片元数据、试卷、答案、分数和会话均留在临时库中，不写入主库。

本命令只检查数据库约束、权限及部分事务调用范例，不承担HTTP身份或业务权限验收。当前后端已实现A01—A66，真实身份、会话、对象权限和业务API测试另见[后端验收](../backend/ACCEPTANCE.md)；不能用SQL测试代替接口和浏览器测试。

## 迁移规则

建表文件位于 `migrations/`，按文件名前缀排序。每个文件及其迁移记录在同一事务中执行：失败全部回滚，成功后记录 SHA-256 校验值。

- 已执行的迁移不得原地修改，后续结构修改使用新的递增编号迁移。
- 校验值不匹配时脚本会停止，避免把被改写的旧文件误认为已应用。
- 迁移文件不要自行添加 `BEGIN` / `COMMIT`，事务由管理脚本控制。
- 技术迁移记录不开放给应用账号修改。
- `002_foundation` 建立技术会话表，并修正业务 `updated_at`：每次修改至少大于旧值一微秒，不接受客户端指定的更新时间。会话续期只修改会话表，不改变用户或班级的业务时间。
- `003_question_imports` 新增成功导入回执，与题目、图片元数据在同一业务事务提交；没有pending状态和`updated_at`。同教师相同包编号只有一条成功回执，重放读取原编号，不因教师后来改题或归档而重建。重复迁移、恢复后重授权仍只授予应用`SELECT、INSERT`。
- `004_task_timing`为tasks新增可空opens_at、closes_at、time_limit_minutes及对应校验；新时间随发布不可变，旧任务均为NULL，保留旧业务字段和更新时间。整任务阶段按服务器时间派生，不因截止自动改status/closed_at。
- `005_knowledge`建立四层知识目录和题目具体点关联，保护启用链、同科选择和历史卷内副本；正式知识归属不再依赖自由标签文字。
- `006_student_attempts`为task_students增加effective_deadline_at和submission_source，更新保护函数及到期扫描索引。首次开始固定个人截止，来源为student或timeout；submitted_at保存实际收卷时刻。后台自然到期收卷、重启补偿以及教师结束前先收取已到期答卷均由服务执行，不由GET或数据库定时器执行。
- `007_question_drafts_recognition`建立图片识题任务，扩展questions草稿、来源及首次确认字段；草稿可不完整，正式题、卷内副本和历史答案继续受完整校验保护。未确认草稿不能组卷。
- `011_teacher_close_submission`允许服务器将教师提前收取的未到期答卷标为`teacher_close`，记录发起收卷时间。到期答卷仍标为`timeout`，迁移不更新已有答卷。
- `012_task_recipient_mode`为tasks增加`recipient_mode`，取值`class`或`students`，默认`class`。旧任务不回填名单，发布后该列不可修改。
- `013_question_explanation`为questions增加可选`explanation`，`text NOT NULL DEFAULT ''`，最长10000字符。旧题保持空串。该列不加入题目校验必填键。
- `015_paper_grade_level`为papers增加可空`grade_level`（1—12）。旧卷按已发布任务快照年级回填；任务年级不一致时取最近一次单一年级任务；仍空则按标题中的中文或阿拉伯数字年级及初一至高三匹配。不删除、不清空已有数据。
- `016_ai_question_import`新增`ai_import_keys`、`ai_import_batches`、`ai_import_items`。应用可读取、新增、更新，不可删除或清空。生产库若已有015结构但迁移记录未登记，须先只补记015再执行016，见[016上线备注](../docs/deploy-016-ai-question-import.md)。
- 已发布试卷、历史作答及仍被引用的图片，通过约束与契约保护，日常操作使用归档。

## 备份

```sh
python3 database/manage.py backup
```

备份为PostgreSQL自定义格式，保存至`.local-database/backups/`。它包含数据库结构、业务数据、导入回执、识题任务、技术会话及迁移记录，**不包含图片原文件，也不包含数据库登录角色的密码**。会话中的凭据摘要及CSRF令牌属于私有内容，不分享备份。备份时必须同时复制不可变媒体目录和识题原图目录，并核对数据库引用与文件字节；只备份数据库不能恢复完整图文内容。

恢复时先恢复到独立验证库，检查迁移、记录数、历史答卷和媒体引用，再安排正式恢复。正式恢复期间保持后端关闭，使用管理工具重新检查迁移及应用权限，并在重新开放后端前执行：

```sh
python3 database/manage.py migrate
python3 database/manage.py revoke-restored-sessions
```

该维护命令只把未撤销的恢复会话标为 `restored`，包含匿名会话；不删除用户、作答或原有撤销记录，重复执行不会改变已撤销记录。随后所有用户重新登录。正常启动和普通迁移不会撤销会话。管理工具未提供删除主库或删除数据卷的快捷命令。

## 配套文件

- [数据库契约与字段说明](../docs/database-contract.md)
- [API 清单与关键规则](../docs/api-contract.md)
- [API 参数、返回及错误参考](../docs/api-reference.md)
- [登录会话契约](../docs/auth-session.md)
- [首次建库验收记录](ACCEPTANCE.md)
- [初始建表迁移](migrations/001_initial.sql)
- [基础服务迁移](migrations/002_foundation.sql)
- [导入成功回执迁移](migrations/003_question_imports.sql)
- [任务时限基础迁移](migrations/004_task_timing.sql)
- [数据库契约测试](tests/001_contract.sql)
- [会话、权限及时间令牌测试](tests/002_foundation.sql)
- [导入回执约束及只追加权限测试](tests/003_question_imports.sql)

## 005知识点实体

新增四层目录与题目具体点关联，已执行001—004保持原字节。`migrate`只建立结构，审定229节点及37题回填由默认只读的`tools/knowledge/migrate_catalog.py`单独执行。目录DELETE与关联UPDATE权限在重复迁移后仍保持撤销。最终每题1—20点、学科一致、停用新选及编辑令牌由数据库兜底。完整字段和操作边界见[知识点契约](../docs/knowledge.md)，迁移验收见[记录](../docs/knowledge-acceptance.md)。


## 006学生计时与自动交卷

新增学生任务个人有效截止和提交来源两列，不新增业务表，不修改001—005。旧timed draft按原开始和任务时限补算截止，异常历史拒绝整笔升级，原字段与更新时间保持；旧已交来源保持NULL。新开始同时填写精确有效截止，新提交明确student/timeout。后台及HTTP行为见[学生答题](../docs/student-tasks.md)，实际验收见[学生阶段验收](../docs/student-attempts-acceptance.md)。

执行`python3 database/manage.py test`会使用随机隔离库分阶段验证旧字段、异常升级回滚、231条SQL断言、10组并发、权限、重复迁移及非空备份恢复，不向主库灌入测试记录。

## 007题库草稿与图片识题任务

新增`question_recognition_jobs`，只保存原图元数据、处理进度、原始AI结果和建议；教师唯一的编辑内容继续保存在`questions`。任务由应用读取、创建和更新，禁止物理删除和清空；重复迁移及恢复后重新授权仍保持该限制。

题目增加`draft`状态。草稿的题型、答案、分值、空位数量可为空，知识点允许0—20个；数组结构、图片引用和选项编号保持校验。可用及归档题仍走原完整规则，试卷快照所用的完整校验函数不放宽。草稿转可用重新检查全部知识点启用链，数据库记录首次确认人和时间；旧题不补造来源和确认记录。

来源任务和稳定项编号成对保存、同教师且组合唯一，支持识别重试防重复。草稿不能直接归档，可用／归档题不能降级或物理删除；卷内来源也不能引用未确认草稿。删除识别草稿还需由服务在同一事务记录来源已丢弃；数据库核对来源项、丢弃题号及清空的当前题号，拒绝绕过标记直接删除。删除触发器只读核对，不额外获取任务锁，保留教师→任务→题目的锁顺序。

最新隔离数据库验证包含283条SQL断言（新增52条）、10组并发、007升级前后原字段与时间一致检查、重复迁移、非空备份恢复和权限复核。正式迁移前必须先备份数据库、媒体和当前未提交工作；管理命令不自动导入测试题或调用AI。

## 版本3 ZIP匹配增量

[010迁移](migrations/010_question_import_matching.sql)只新增两张表，不更新历史题目、试卷、任务、答案、图片或会话。测试先逐表比较010前后完整行和时间，再验证批次幂等、册书及来源不可变、建议不更新题面、删除草稿留墓碑、严格递增时间及最小权限。

配置及使用见[ZIP知识点匹配](../docs/question-import-matching.md)。旧识题仍归档，V2只追加成功回执不变。主库应用010前须备份数据库、不可变图片目录与工作文件，并在隔离库完成恢复核对；后端不自动执行迁移。
