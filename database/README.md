# 青卷数据库

本目录提供独立的 PostgreSQL 17 本地数据库、建表迁移与验证工具。

- **10 张业务表**位于 `public`，对应已经确认的题库、班级、试卷、任务和作答评分模型。
- `infra.schema_migrations` 是一张技术记录表，仅记录已执行迁移及文件校验值，不参与业务。
- `auth.sessions` 是技术会话表，保存匿名 CSRF 引导和真实登录状态；不计入 10 张业务表。
- 本地入口：`127.0.0.1:15433`；数据库：`qingjuan`；后续后端使用的账号：`qingjuan_app`。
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
# 查看状态、迁移、10 张业务表及技术会话数量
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

测试覆盖实际数据库约束和部分事务调用范例。数据库尚未提供用户身份认证、教师业务权限或 HTTP API；这些服务层规则见 [数据库契约](../docs/database-contract.md)，不能把 SQL 测试通过当作真实考试系统已经完成。

## 迁移规则

建表文件位于 `migrations/`，按文件名前缀排序。每个文件及其迁移记录在同一事务中执行：失败全部回滚，成功后记录 SHA-256 校验值。

- 已执行的迁移不得原地修改；后续修改新增 `002_*.sql` 等迁移。
- 校验值不匹配时脚本会停止，避免把被改写的旧文件误认为已应用。
- 迁移文件不要自行添加 `BEGIN` / `COMMIT`，事务由管理脚本控制。
- 技术迁移记录不开放给应用账号修改。
- `002_foundation` 建立技术会话表，并修正业务 `updated_at`：每次修改至少大于旧值一微秒，不接受客户端指定的更新时间。会话续期只修改会话表，不改变用户或班级的业务时间。
- 已发布试卷、历史作答及仍被引用的图片，通过约束与契约保护，日常操作使用归档。

## 备份

```sh
python3 database/manage.py backup
```

备份为 PostgreSQL 自定义格式，保存至 `.local-database/backups/`。它包含数据库结构、业务数据、技术会话及迁移记录，**不包含图片原文件，也不包含数据库登录角色的密码**。会话中的凭据摘要及 CSRF 令牌也属于私有内容，不分享备份。图片服务实现后，需要与媒体文件一起备份。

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
- [数据库契约测试](tests/001_contract.sql)
- [会话、权限及时间令牌测试](tests/002_foundation.sql)
