# 青卷本地服务：账号、名单、题库、试卷与任务

当前保留 **A01—A75共75个操作编号，其中70项业务当前可用，图片识题A62—A66共5项已归档**。可用范围包含教师工作台、账号会话、班级学生、五题型题库、私有图片、手工组卷、发布任务、学生计时答题、教师阅卷、单次分析、逐题作答名单与成绩矩阵、学生跨任务分析、知识目录、ZIP批量导入及手工题库草稿。另有两个健康检查，班级与年级2个学情接口继续预留。[识题归档说明](../docs/question-recognition-archive.md)记录保留数据和恢复边界。

| 已实施编号 | 能力 | 数量 |
| --- | --- | --- |
| A01—A04 | 登录、退出、身份读取、本人改密 | 4 |
| A05 | 教师工作台全历史汇总、优先待阅及最近发布任务 | 1 |
| A06—A12 | 题库筛选、详情、新增、编辑、归档恢复及图片上传读取 | 7 |
| A13—A19 | 试卷筛选、详情、创建、整卷保存、复制、归档及删除草稿 | 7 |
| A20—A27 | 班级查询、详情、创建、改名、归档及任教配置 | 8 |
| A28—A35 | 学生名单、详情、新建、续班、编辑、转班、离班、重置密码 | 8 |
| A36—A40 | 本人任务、概览、发布、结束及收卷名单 | 5 |
| A41—A46 | 阅卷队列、答案、草稿、评分确认及连续批阅 | 6 |
| A47—A48 | 单次试卷分析与学生×题目成绩矩阵 | 2 |
| A49—A54、A75 | 学生任务、开始、逐题保存、提交、回执与收卷状态 | 7 |
| A55 | 标准ZIP整批导题、成功回执与原包重放 | 1 |
| A56—A60 | 知识目录与使用统计 | 5 |
| A61 | 本人草稿删除，继续可用 | 1 |
| A62—A66 | 已归档的图片识题任务、结果及原图，当前只返回不可用错误 | 5（归档） |
| A67—A68 | 授权学生选择、本人发布任务中的学生分析 | 2 |
| A69—A72 | V3 ZIP草稿、固定册书AI匹配、批次读取与主动重试 | 4 |

发布阶段新增A36—A40这5项，沿用此前账号、名单、题库、图片和试卷能力。完整字段仍以 [API 契约](../docs/api-reference.md) 为准。

## 启动

在项目根目录依次执行：

```sh
python3 database/manage.py up
uv sync --project backend --locked
uv --directory backend run python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers
```

另开终端启动网页：

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

打开 `http://127.0.0.1:5173/live/login`。原本的完整模拟演示仍在根页面，真实入口和演示身份互不代替。

Python 3.13 由 uv 管理，依赖固定在 `uv.lock`，不使用系统 Python 运行后端。启动命令显式进入后端目录并以模块运行，避免依赖本机隐藏 `.pth` 文件的可编辑安装路径；本机已复现Python3.13跳过这类隐藏文件，因此不能省略上述目录参数。上面的命令用于本机开发，保持单工作进程；腾讯云试运行已部署，运行配置、备份及回退见[部署记录](../docs/DEPLOYMENT.md)。

## 创建首个教师

```sh
uv --directory backend run python -m app.cli create-teacher
```

命令交互输入姓名、登录名及隐藏密码。密码为15—128字符，允许中文和空格，原样保存摘要；登录名3—64字符、以字母或数字开头，允许字母、数字、下划线、点和短横线。没有默认账号密码，启动服务不会创建账号。重复登录名会拒绝，不修改已有密码。

主库不灌入虚构班级或题目；新教师可直接录题和组卷，不要求先有班级或任教配置。发布须先在目标班配置本人对应学科任教，并有正常在籍学生。学生答题和教师人工阅卷已接入。测试样例只存在临时测试库及临时图片目录，原有真实账号和数据保留。

## 班级和名单操作

“我的班级”可创建班级并进入详情；详情提供“学生名单”和“任教配置”。班级名称可修改，学年、年级、班号建立后固定；负责人由服务器确定。班级详情额外返回只读的 `managedByName` 展示负责人姓名，不接受客户端更改负责人。

负责人可配置任课教师，也可以把自己加入任教配置；负责身份不自动代表任教学科资格。任课教师仅能读取有任教关系班级的必要资料，不能看到学生账号维护字段或修改名单。

学生新建需输入姓名、学号、登录名和15—128字符初始密码。学号保留前导零，密码不回显。新增账号和入班一起成功或回滚；学号／登录名冲突不会接管已有账号。编辑、停用、启用和重置密码均从学生详情执行；停用和重置撤销目标学生全部旧登录，启用不复活旧会话。

转班限同一学年、不同班；续班限更晚学年。来源和目标均须由当前教师负责，操作从来源学生进入，不提供全局账号认领。离班只结束关系，保留账号和历史；离班后重新接管、跨负责人调动仍不提供。班级存在任何未结束学生关系时不能归档，包括停用和未来生效关系；归档后只读。

编辑使用服务器原样返回的更新时间令牌。冲突保留输入，由用户核对后重新加载；写入成功但随后刷新失败时，只重试读取，不重复写入。窗口聚焦重新核验身份时，同用户保留内存草稿并暂停操作，确认换人或失效则清除。

## 运行配置

| 配置 | 默认及含义 |
| --- | --- |
| 数据库 | `qingjuan_app` 连接 `127.0.0.1:15433/qingjuan`；读取私密文件时只提取应用密码和端口，不加载管理员密码 |
| `QINGJUAN_DATABASE_URL` | 可显式提供应用账号连接信息；不写进前端、文档或命令行参数 |
| `QINGJUAN_ALLOWED_ORIGINS` | 默认 `http://127.0.0.1:5173`；精确来源，多个值用逗号分隔 |
| `QINGJUAN_COOKIE_SECURE` | 默认 `false`，仅允许 loopback 开发；设为 `true` 使用正式安全 Cookie 名称和 Secure 属性 |
| `QINGJUAN_EXTERNAL_PATH_PREFIX` | 默认空；子路径部署设为 `/qingjuan`，仅为返回的题图及识题原图地址增加前缀。只接受由英文字母、数字、短横线、下划线组成的路径段，不接受末尾斜线、编码或完整域名。内部API仍为`/api/v1`，反代负责去除公开前缀；Cookie仍使用`Path=/` |
| `QINGJUAN_RATE_IP_LIMIT` | 默认30，同一IP在窗口内的登录尝试总数；学校共享出口须按试用人数和重试余量配置 |
| `QINGJUAN_RATE_ACCOUNT_LIMIT` | 默认5，同一账号在窗口内的失败次数及正在验证的尝试上限 |
| `QINGJUAN_RATE_WINDOW_SECONDS` | 默认300，登录限流窗口秒数；三项限流配置均须正整数，单工作进程内生效 |
| `QINGJUAN_BACKEND_URL` | 前端开发代理目标，默认 `http://127.0.0.1:8000` |
| `QINGJUAN_MEDIA_ROOT` | 私有图片目录，默认项目根目录`.local-media/`；不公开挂载、不进入版本管理，测试必须覆盖至临时目录 |

数据库结构由管理工具迁移；后端进程不自动迁移、不使用管理员账号、不读取迁移记录。环境连接串拒绝非应用账号；连接池另核查实际角色及管理权限，误填管理账号不会被当作正常应用连接。连接池最多5个连接，获取连接和连接服务器均有超时。数据库中断时 `/health/live` 仍能响应，`/health/ready` 和业务请求明确返回503。就绪检查同时要求004任务时间列、006学生截止/提交来源列及007识题任务与草稿列存在。

## 模块与职责

- `app/modules/auth`：路由、账号与会话流程、账号及会话 SQL。
- `app/modules/classes`：班级、任教、学生及关系维护的路由／流程／SQL；投影严格区分负责人和任课教师。
- `app/modules/questions`：本人题库、五型内容与精确分值校验、编辑令牌、归档恢复及图文映射。
- `app/modules/media`：静态图片解码校验、私有不可覆盖文件、元数据事务补偿、师生图片授权与只读核对。
- `app/modules/papers`：本人试卷、完整卷内副本、编号映射、事务重排与换科、复制、归档及草稿删除。
- `app/modules/tasks`：发布前时间校验、请求防重复、锁卷和固定名单事务、任务／收卷一致读取及结束。
- `app/modules/analytics`：只读汇总正式评分、冻结题目表现和当前页成绩矩阵；每个响应使用一致读取，不保存统计结果。
- `app/modules/question_imports`：有界ZIP解析、规范摘要、全量校验、稳定图片编号、整批事务与只追加成功回执。
- `app/modules/question_recognitions`：归档的原图、历史识题任务及兼容模型；当前不启动识别。
- `app/modules/question_import_jobs`：V3 ZIP普通草稿、固定册书候选、独立知识点建议、运行租约及主动重试。
- `app/config.py`、`db.py`：配置和连接池；业务处理层统一管理事务。
- `app/main.py`、`errors.py`、`security.py`：组装、统一错误、请求追踪、来源与CSRF、密码摘要和限流。

班级总数、列表和人数在同一 SQL 快照内生成。角色校验不能替代对象权限；前端按钮也不能替代后端检查。会话续期不更新用户资料时间。

十种名单管理写入先在同一事务取得 `pg_advisory_xact_lock(175034,1)`，再锁内验权及锁定目标记录；全程复用该连接。低频管理写入因此排队，避免任教关系触发器反向锁用户产生死锁。只读查询、登录及本人改密不反向等待这把管理锁。成员变化同时维护相关班级时间，未变化的任教关系保留编号与加入时间；旧任务快照和答案不改。本阶段没有新增表或迁移。

所有写请求检查精确来源及当前会话的CSRF。登录先 `/me` 获取匿名会话；成功轮换 Cookie 和CSRF。退出撤销当前会话；改密与撤销本人全部会话在同一事务完成。锁顺序为用户后会话，保存失败回滚。

登录限流为账号5次失败／5分钟、IP30次尝试／5分钟，线程安全、容量有上限，并为正在验证的同账号请求预留名额。此计数在进程重启后清空，多进程或多实例运行前必须替换为共享存储。启动明确使用 `--no-proxy-headers`，避免Uvicorn默认信任loopback转发头后改写实际来源；本阶段不信任客户端自报的代理IP。

自动接口文档默认关闭。错误沿用既定 `error/traceId` 格式，保留405的 `Allow` 头。访问日志只记录服务器追踪编号、方法、状态和时长；请使用上面的 `--no-access-log`，避免通用访问日志记录查询字符串。密码、Cookie、CSRF、SQL和连接信息不回显。

## 真实题库与图片

打开`/live/teacher/questions`。列表筛选和分页保留在网址，预览单独读取完整题目。新建／编辑为完整工作页，题干和选项可混排文字与图片，支持五题型参考答案、评分说明和知识点。默认单选四个空选项、5分，学科和正确答案由教师填写。

题库限本人维护。正式题归档后只读，恢复后再编辑，不物理删除；未确认草稿可删除，识图来源同时记录丢弃标记。完整保存及状态修改检查服务器原样更新时间，冲突保留输入，不自动覆盖。题库修改不会联动卷内副本，本阶段不实现题目版本历史。

图片仅静态PNG/JPEG/WebP，单张5 MiB、2500万像素，每题题干及选项合计最多4张不同图片。A11只接受一个file字段、总请求6 MiB，其他JSON保持2 MiB。后端识别真实格式并完整解码，不信扩展名，不重新编码原字节；新增引用限本人上传，已有合法旧题引用由服务器核对。

文件完整落盘后提交元数据；已知回滚补偿，提交结果未知时保留并核对。A12鉴权后返回原字节和私有不可缓存响应；学生以冻结任务及题面可读状态授权，提交后的任务不再授予题面图片权限。移除块、替换图和归档都不删除旧文件，图片缺失明确报错。

```sh
uv --directory backend run python -m app.cli check-media
```

命令只读核对并输出JSON，不创建目录、不修复或删除；正常执行退出0，无法完成退出1。缺失、异常路径及不可读列为完整性问题，未引用媒体和孤立文件保守列出供核对。文件夹备份与数据库备份须一同保存，恢复后重新核对并撤销恢复会话。详细保存、权限、补偿、审计及依赖来源见 [题库与图片说明](../docs/question-media.md)。

## 真实试卷与手工组卷

打开`/live/teacher/papers`。新建页选择学科后，从本人同科可用题库选题；题目加入时独立复制，之后卷内改题不修改题库。可保存空草稿，整卷最多999题、JSON最多2 MiB。预览读取当前草稿，默认隐藏参考答案。

草稿允许编辑、复制、归档及无引用时删除；锁定只读、复制、归档；归档不可恢复，只能复制为新草稿。首次发布会自动锁卷，没有独立手动锁定入口。每次整卷保存使用原样时间令牌并一次提交，编号映射、父卷和全部题目一起更新；不自动重发结果不明的写请求。图片按每题最多四张校验，整卷共用文件队列；移除、换图及删草稿不删除原图片。详细契约和操作见 [试卷与组卷说明](../docs/papers.md)。

## 真实发布与收卷名单

打开`/live/teacher/tasks`，从试卷列表／编排或“发布任务”进入，选已保存的非空草稿或锁定卷，选择本人当前任教对应学科的同学年使用中班级。每班至少一名正常在籍学生，负责人身份不自动代表发布资格。任务名默认试卷名、说明默认空。

A38新增必填`expectedPaperUpdatedAt`，首发在锁卷后比较，变化返回409，重新预览确认再发布。`requestId`首次复用为任务编号，同编号同业务参数可安全重放；已成功重放不受旧令牌、现行任教、名单或试卷归档影响。省略`studentIds`仍为整班。指定学生可以同时提交多个同学年班级，并带上每人确认时所在班级；只写入选中的人。每个班至少要有一名被选中的学生，且当前在籍班必须与确认时一致，否则整次退回，不改各班人数。`tasks.recipient_mode`用于区分整班和指定学生并核对重试。任一人失去资格则整次退回。成功重放不重新核对这份班级对照。任务、姓名学号与班级快照和锁卷在同一事务成功或回滚，不创建答案。

任务详情开放概览、收卷、阅卷和分析。名单与历史权限依发布快照及发布教师，转班、停用、改名或撤销任教不改旧分配。结束作用于全部班级，同一事务收取所有已开始的答卷后再关闭；关闭时已自然到期的来源为`timeout`，其余为`teacher_close`，未开始者保持未提交。重复结束保留原时间，不重开。真实学生登录进入我的试卷；操作与时限见[学生答题](../docs/student-tasks.md)。

已发出待确认的发布记录按用户保存在标签页sessionStorage；网络、5xx或非法响应先用原编号核对，也可主动同编号同参数重试，不能因404就换号重复发布。普通表单不持久化，离开不自动发布。详细操作与验收见 [发布任务说明](../docs/tasks.md)。

### 任务时间基础

先备份并应用004迁移，再重启服务。A38扩展可空opensAt、closesAt和timeLimitMinutes，配置发布后冻结、纳入同编号参数核对；缺省和NULL等价。旧任务不回填时间或改变状态。首发在锁内重新取实际时间；原截止已过且原任务未创建时返回409 PUBLISH_WINDOW_EXPIRED，成功旧请求仍优先重放。

A36、A37及发布结果提供服务器时点与待开始／开放中／已截止／已结束阶段；持久status仍为open/closed。整项任务到期派生expired，不写closedAt；学生有效截止由006固定，后台收取已开始者的已保存答案，未开始不代交。当前63项业务可用，图片识题5项已归档。页面不设置持续轮询或登录保活；新时限任务题图按开放与开始状态授权，旧任务权限保持。

## 会话维护

```sh
uv --directory backend run python -m app.cli cleanup-sessions
uv --directory backend run python -m app.cli revoke-restored-sessions
```

第一条清理已到绝对期限的会话，保留尚未绝对过期的撤销记录。第二条在数据库恢复后撤销恢复出的会话，避免旧凭据重新有效；不修改业务数据。数据库管理工具也提供同名恢复撤销命令。恢复流程应在恢复库上检查数据、撤销会话后再恢复服务。

## 题库运维

`qj-ops` 用应用账号读题库，并在显式提交时调用应用自己的题目和知识点服务。命令不打印环境文件里的连接串、口令或用户行。册书和批次都用 UUID。`python -m app.ops` 与 `qj-ops` 是同一个入口。

只读命令使用只读事务：

```sh
uv --directory backend run qj-ops baseline
uv --directory backend run qj-ops pkg validate 包.zip --book <册书UUID>
uv --directory backend run qj-ops match-status --job <批次UUID>
uv --directory backend run qj-ops kp-review --job <批次UUID> -o kp_review.csv
```

`baseline` 输出各状态题数、各层知识点数量、关联数，以及题目、知识点、关联和三者合成的全库指纹。指纹查询受应用连接 5 秒语句时限约束。`pkg validate` 调用服务器自己的 `parse_v3` / `validate_v3`，不写库，也不保留媒体编号。`match-status` 输出该批次的进度和失败条目。`kp-review` 把批次里的草稿、AI 建议、该册知识点和题目的 `updatedAt` 写到一个新的 CSV；目标文件已存在时拒绝覆盖。

`confirm`、`kp-add` 和 `import` 默认在同一个事务里演练后回滚。`--apply` 才提交，并且必须同时给出已存在的审计目录和一份 12 小时内的备份记录。命令不会自己做备份。

```sh
uv --directory backend run qj-ops confirm 计划.csv --job <批次UUID> --login <教师登录名>
uv --directory backend run qj-ops confirm 计划.csv --job <批次UUID> --login <教师登录名> --apply --backup 备份.json --audit-dir /var/log/qingjuan-ops
uv --directory backend run qj-ops kp-add 计划.json --login <维护教师登录名> --apply --backup 备份.json --audit-dir /var/log/qingjuan-ops
uv --directory backend run qj-ops import 包.zip --book <册书UUID> --login <教师登录名>
uv --directory backend run qj-ops import 包.zip --book <册书UUID> --login <教师登录名> --apply --backup 备份.json --audit-dir /var/log/qingjuan-ops
```

确认计划只有三列：`questionId`、`knowledgePointIds`（分号分隔）、`expectedUpdatedAt`。它只改这些草稿的知识点，再经题目服务确认。目标必须是该批次里的草稿；已可用、已归档或不在该批次的题目会被拒绝。`kp-add` 的 JSON 必须带 `approval.id`、`approval.approvedAt` 和 `approval.statement`，并且只插入新的具体知识点。

`import` 调用应用自己的 `QuestionImportJobService.create`。登录名是这位教师的真实登录名，媒体编号也按该教师计算。同一教师、同一 `packageId`、同一内容再次提交会重放，不新建题目或媒体；内容不同则拒绝。包里的 `request.content.explanation` 写入 `questions.explanation`，不写入评分说明。导入后的批次状态是 `queued`。本机若已有匹配进程在跑，提交成功后会按现有规则开始匹配并产生同样的模型费用。演练会回滚批次，不会留下待匹配任务。

备份记录是一份 JSON，含 `id` 和 `createdAt`。它可以只给出一份归档：

```json
{"id":"qingjuan-20261208T051102Z-ef93d9e6b1eb","createdAt":"2026-12-08T05:11:02Z","archive":{"path":"/var/backups/qingjuan/qingjuan-20261208T051102Z-ef93d9e6b1eb.tar.gz","sha256":"<64位小写十六进制>"}}
```

也可以继续给出 `database` 和 `media` 两个文件的 `path` 与 `sha256`。两种写法不能同时出现。摘要必须是文件字节的 sha256，超过 12 小时或超前 5 分钟都拒绝提交。命令不读取 systemd 日志，也不启动 `qingjuan-backup.service`。提交前会先写下 `pending` 的回滚清单和审计行，提交成功后再记 `committed`。审计不包含口令、口令摘要或题干全文。若已有可用题或已有知识点的指纹发生变化，整次操作回滚。

媒体文件不在数据库事务里。`import` 在调用创建之前，用这位教师和包内容算出将要写入的存储键。演练结束或提交失败后，只删除“本次新出现且落在这些键上”的文件。已经存在的文件，以及无法证明是本命令创建的新文件，都保留。成功提交时把这些新路径写入回滚清单，不删除。

## 测试与契约

```sh
python3 database/manage.py test
uv run --project backend pytest backend/tests
uv run --project backend ruff check backend/app backend/tests
uv run --project backend ruff format --check backend/app backend/tests
uv run --project backend python docs/tools/check_api_contract.py
uv run --project backend python backend/tests/run_live_e2e.py
```

测试使用随机 `qingjuan_verify_*` 临时数据库，复用真正迁移和应用权限；不会给主库插入样例账号。浏览器运行器自动按各spec逐组启动独立的临时库、图片目录、后端和5180前端，每组结束后清理。这样不会因功能测试累计登录而误触生产限流，生产30次／5分钟规则保持不变；全部通过后另用新临时服务验证伪造转发头不能绕过429。可在运行器后传Playwright参数定位单项，例如`--grep 改密失败`。原模拟演示的Playwright回归仍单独运行。

- [实际验收结果](ACCEPTANCE.md)
- [API 契约](../docs/api-contract.md)
- [登录与会话规则](../docs/auth-session.md)
- [GitHub 对照与取舍](../docs/api-github-review.md)

## 真实ZIP批量导入

题库的「批量导入」使用 V3。新批次先存完整草稿，再匹配知识点。首次请求接受时返回 202，原包原册书重放返回 200。V2 停止接受。A55 仅保留已登记 V1 原包的回执核对。部署前按管理流程应用已有迁移，详见[导入说明](../docs/question-import.md)。

## 标准知识点目录

005建立四层`knowledge_nodes`及题目关联`question_knowledge_links`。录题只传`knowledgePointIds`，返回四类独立标签；题库筛选采用节点编号，历史卷内知识归属冻结。教师可读目录，维护权限独立配置。

`QINGJUAN_KNOWLEDGE_MAINTAINER_IDS`为逗号分隔教师UUID；显式环境变量优先，显式空串禁用目录维护。未设置时只从私人`.local-database/knowledge-maintainers.env`读取同名字段，缺省无维护人。本机初始授权仅37题创建教师。不要将私人配置提交仓库。

数据结构、接口和回退见[知识点契约](../docs/knowledge.md)，真实迁移及测试证据见[验收](../docs/knowledge-acceptance.md)。


## 学生答题与自动收卷运行

学生登录进入 `/live/student/tasks`。自然到期由后台收卷，默认每5秒扫描，每批处理50份答卷，重启时会补收积压答卷。教师确认结束时，服务器统一收取本任务已开始的草稿，保留已经正式提交的答卷和尚未开始的记录。迁移011增加教师提前收卷来源，学生网页通过A75核对本人回执。操作和恢复见[学生答题](../docs/student-tasks.md)。

QINGJUAN_AUTO_SUBMIT_ENABLED=false仅供隔离测试/维护；关闭后台仍拒绝过期写入，但待收卷需恢复后台。测试可配置QINGJUAN_AUTO_SUBMIT_INTERVAL_SECONDS和QINGJUAN_AUTO_SUBMIT_BATCH_SIZE。本机默认不需额外队列或启动命令。升级前备份，验收见[学生阶段](../docs/student-attempts-acceptance.md)。

## 教师阅卷

A41—A46已接入真实服务，入口为任务详情的“阅卷”。只允许发布教师批改已提交作答；支持按学生、按题目、1秒自动保存评分草稿、放弃草稿及明确确认评分。草稿不改变成绩；确认后按冻结满分验证，允许正式零分，未全部阅完不返回整卷总分。任务结束后仍可阅卷。无新增表或迁移，001—006保持原样。使用及版本规则见[教师阅卷](../docs/teacher-grading.md)，实际检查见[阅卷验收](../docs/teacher-grading-acceptance.md)。


## 题库草稿与识题归档

题库可保存不完整手工草稿，完整校验后确认为可用，保留同一题号。已有识题来源草稿也按手工流程校对；确认仍执行题型、答案、分值、媒体和知识点启用链检查。标准ZIP通过A55导入完整题目。

图片识题A62—A66、后台执行器、识图专用质量核对和前端入口已归档。已有密钥或识题环境变量不会启动本版本识题任务。历史任务、原图、建议、质量记录及已有题面保留。恢复须显式修改代码并重新验收，详见[归档说明](../docs/question-recognition-archive.md)。

A47／A48继续提供单次分析与分页成绩矩阵，详见[单次分析说明](../docs/task-analysis.md)。

## 教师工作台

A05一次一致读取本人全部历史任务的四项指标，以及独立的最早待阅、最近发布两个有界列表。正式零分有效、评分草稿不计入，任务结束后仍可继续阅卷。默认教师首页为`/live/teacher/workbench`，学生首页不变。没有新表、字段、迁移或统计缓存。完整计算与读取恢复规则见[工作台说明](../docs/teacher-workbench.md)，执行证据见[工作台验收](../docs/teacher-workbench-acceptance.md)。


图片识题历史质量流程见[归档设计说明](../docs/question-recognition.md#内容质量检查与有限纠正2026-11-16)，当前版本不执行该流程。

## V3 ZIP与AI知识点匹配

[使用、文件及流程](../docs/question-import-matching.md)与[版本3格式校验](../docs/question-import-v3.schema.json)独立于已归档图片识题。先按管理流程备份并应用010，后端就绪检查要求新两表存在。没有AI配置仍可上传完整题面并保存普通草稿，教师可在固定册书内手动补选及确认。AI匹配不更新教师正文或正式关联。

知识点匹配使用独立的私有配置文件`.local-database/knowledge-matching.env`，权限设为600，环境变量优先。默认使用北京兼容接口`https://dashscope.aliyuncs.com/compatible-mode/v1`和模型`qwen3.7-plus`。服务随正常后端一起启动独立匹配执行器。

| 配置 | 含义 |
| --- | --- |
| `QINGJUAN_MATCHING_ENABLED` | 是否启动匹配，设false关闭；关闭不妨碍保存或手工确认草稿 |
| `QINGJUAN_MATCHING_API_KEY` | 独立匹配密钥，只有后端读取 |
| `QINGJUAN_MATCHING_BASE_URL` | 模型兼容REST地址，默认北京地域 |
| `QINGJUAN_MATCHING_MODEL` | 默认`qwen3.7-plus`，显式配置优先 |
| `QINGJUAN_MATCHING_TIMEOUT_SECONDS` | 单次请求超时，默认120秒 |
| `QINGJUAN_MATCHING_INTERVAL_SECONDS` | 后台轮询间隔，默认2秒 |
| `QINGJUAN_MATCHING_USE_EXISTING_AI` | 显式设true才复用受限`ai.env`的既有密钥与地址。匹配模型仍由 `QINGJUAN_MATCHING_MODEL` 或默认值指定，图片识题保持归档 |

未配置密钥时A69仍保存完整草稿，任务显示服务待配置；A72明确返回503 `MATCHING_NOT_CONFIGURED`。每题一次正常调用，至多一次已知格式错误纠正；超时或未知计费不自动重发。单次完整目录最多2000点、600KB，超限明确失败，不截断到某一部分。批次主动运行最多100次，每次运行通过requestId重放；模型费用依据供应商实际用量单独核验。

AI知识点新推荐使用`zip-v3-knowledge-4`。通常推荐1个直接考查点，最多3个，无可靠匹配时留空待核对。模型使用请求内短编号，服务端映射回正式编号。文字线索充分的纯文字题使用最多24个同册候选，含图或线索不足时使用整册目录。含图时根据关键图上事实和直接设问匹配，仅给已复核的易混候选附加区分说明。当前建议全部有可核对的题面原文依据、且无疑点的纯文字题可预填，其余保留给教师核对。预填资格随建议保存，历史响应与存储仍兼容20项，人工维护仍允许1—20点。切换代码前确认匹配队列空闲，再重启本机后端使新规则生效。
