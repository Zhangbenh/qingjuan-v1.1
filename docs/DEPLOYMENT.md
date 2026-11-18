# 青卷腾讯云试运行部署记录

日期：2026-11-13。用户已授权将当前真实服务迁移至现有腾讯云，与个人网站共存。本次为首次部署，已完成数据恢复核对、独立服务启动及公网入口激活。

同日已增量发布独立[树莓派学生客户端](PI-CLIENT-DELIVERY.md)。当前API与原网页分别使用版本指针，Pi静态产物也独立发布；以下首次部署工件、迁移与负载数字保留为当时记录，最新Pi发布及验收状态以该交付记录为准。后续不能再把切换旧 `current` 当作已更新实际后端。

## 当前入口与数据归属

- 公开入口：<https://zhangbenchley.cn/qingjuan/>，跳转至 `/qingjuan/live/login`。
- 教师和学生使用真实账号登录，按角色进入教师工作台或学生任务。
- **云端数据库与私有文件现为试运行主数据。**本机数据库保留为开发副本，不会自动同步云端新增题目、名单、任务或作答；后续不得用本机旧备份覆盖云端业务数据。
- 本地开发、回归测试继续使用隔离验证库；部署不会把模拟演示的 IndexedDB 数据自动导入真实服务。
- 首次部署及私有迁移资料位于服务器 `/root/.cache/qingjuan-deploy/20261113T045936Z/`；本地审计目录为 `.local-deployment/20261113T045936Z/`。这些目录不由网站提供下载。

## 实际运行结构

| 项目 | 云端实际配置 |
| --- | --- |
| 腾讯云规格 | Ubuntu 26.04、x86_64、2vCPU、4GB内存、100GB磁盘、7Mbps带宽 |
| 原网页版本 | `/opt/qingjuan/current` → `/opt/qingjuan/releases/sha256-77701d2278a51ac45532`，`/var/www/qingjuan`保持原产物 |
| 当前API版本 | `/opt/qingjuan/api-current` → `/opt/qingjuan/api-releases/20261113T092423Z-a7f3a9b6` |
| Pi客户端版本 | `/opt/qingjuan/pi-client/current` → `/opt/qingjuan/pi-client/releases/20261113T092423Z-a7f3a9b6` |
| 独立Python | 3.13.13，安装于 `/opt/qingjuan/runtimes/`；系统Python 3.14保留 |
| 应用服务 | `qingjuan.service`，用户及组 `qingjuan`，单工作进程，异常重启 |
| 应用监听 | `127.0.0.1:18081`，只由Nginx转发 |
| 工作目录 | `/opt/qingjuan/api-current/backend`，由 `30-pi-api-release.conf` drop-in指定，通过 `python -m uvicorn app.main:create_app --factory` 启动 |
| 应用配置 | `/etc/qingjuan/backend.env`，root所有、0600，由systemd读取后交给应用进程 |
| 私有题图 | `/var/lib/qingjuan/media/`，`qingjuan`所有、目录0700、文件0600 |
| 识题原图 | `/var/lib/qingjuan/recognitions/`，权限同题图 |
| 数据父目录 | `/var/lib/qingjuan/`，root所有、0755；应用只获两类图片目录的写权限 |
| 运维目录 | `/opt/qingjuan/management/`，包含独立数据库管理副本 |
| 管理状态 | `/opt/qingjuan/management/.local-database` → `/var/lib/qingjuan/database-state` |
| PostgreSQL | 独立17.11容器 `qingjuan-database-postgres-1`，数据库 `qingjuan`，应用角色 `qingjuan_app` |
| 数据库监听 | 宿主机 `127.0.0.1:15433`，独立持久卷 |
| 公共入口 | 现有Nginx 80/443及主域HTTPS证书，新增 `/qingjuan/` 路径 |

应用不使用数据库管理员角色，数据库凭据、AI密钥及账号资料不记录在本文件中。systemd限制应用写入路径，源码、虚拟环境与运维配置由部署账号维护。

个人网站继续由 `personal-notebook.service` 监听 `127.0.0.1:18080`，沿用原SQLite、配置和 `/var/lib/personal-notebook/`。既有PostgreSQL18.6 main cluster继续监听5432，其配置与数据未修改；旧 `xzs-test.service` 保持停用。本次没有重启或替换个人网站应用。

## 发布包、数据库镜像与离线依赖

本次发布工件摘要来自私有 `release-checksums.json`：

| 工件 | SHA-256 |
| --- | --- |
| 代码发布包 | `77701d2278a51ac45532d0a3f04df2b5d5e3dad9822fff7b6d96af480c978354` |
| 私有迁移包 | `10901a181bcf31ab0ac65b86e0edd947f4da2e2dc91ff01d2b94504f8fe15ecb` |
| 首次部署脚本工件 | `c31d67b3435af457e60f9c66467316a1c7b5f3c5f322a1dae10b824bbff58696` |

PostgreSQL使用Docker官方 `17.11-alpine3.24` 的原生 `linux/amd64` 内容：

- 官方多架构索引：`sha256:3540c0362c809df084ffac0ae69fe794515f9de92692f02178bcdce0ef0302ac`。
- 官方amd64子manifest：`sha256:4717f90960a225c2d1c5dac50508c401230f693ff626e06e84e6db0a68ded508`。
- 云端containerd导入后，管理副本Compose的 `image` **实际固定为上述 `sha256:4717f909...` 完整manifest ID**。这是云端运行引用，不应替换成config blob ID。
- config blob摘要为 `sha256:aac5ed9e090c8b3e134bf1dcf3f9fe0787a29cecdf7867de8b53b5d8abc3eef2`，仅用于内容核对；此环境不能把它当作可inspect的运行镜像ID。
- 离线镜像压缩包SHA-256：`8d3c9aaea59d4e01164421e66e358dc088904e461b2d4c0a625aa5a4b28a8656`。本机原数据库镜像、标签和运行容器保持原样。

独立Python运行时由uv在云端安装。云端DockerHub与PyPI下载超时后，数据库镜像和Python运行依赖改用本地从官方来源获取的镜像及Linux/Python3.13兼容wheel，校验摘要后私有传输。运行依赖按 `uv.lock` 导出并保存到带hash的 `requirements-runtime.txt`，先离线安装，再核对锁定环境。以下为操作模板，先把三个变量中的占位名称替换为新release和已校验离线工件的实际路径：

```sh
qingjuan_release_dir=/opt/qingjuan/releases/NEW_RELEASE
qingjuan_wheels_dir=/root/.cache/qingjuan-deploy/NEW_PACKAGE/wheels
qingjuan_requirements_file=/root/.cache/qingjuan-deploy/NEW_PACKAGE/requirements-runtime.txt
/opt/qingjuan/tools/bin/uv pip sync --python "$qingjuan_release_dir/backend/.venv/bin/python" \
  --offline --no-index --find-links "$qingjuan_wheels_dir" \
  --require-hashes "$qingjuan_requirements_file"
/opt/qingjuan/tools/bin/uv sync --project "$qingjuan_release_dir/backend" \
  --locked --no-dev --no-install-project --offline
```

独立运行时和新虚拟环境须先准备好。服务从后端源码工作目录以模块启动，不依赖可编辑安装，也不需要线上运行Vite。前端使用 `npm run build -- --base=/qingjuan/` 生成生产产物。

**`deploy/cloud_install.py` 是本次首次安装工具，不能作为日常更新脚本重复执行。**它会检查既有目录、创建数据位置及恢复迁移包；后续更新按下文的新release流程处理。

## Nginx、同源与会话

现有主域vhost `/etc/nginx/sites-available/xzs-test` 增加：

```nginx
include /etc/nginx/qingjuan.locations.conf;
```

该include只处理青卷前缀，原个人网站的其余路径继续沿用原转发。转发关系如下：

```text
/qingjuan/live/...          → 青卷前端及页面回退
/qingjuan/assets/...        → 带前缀的生产静态资源
/qingjuan/templates/...     → 导入模板
/qingjuan/pi/...            → 独立Pi客户端及其页面回退、静态资源
/qingjuan/api/v1/...        → 127.0.0.1:18081/api/v1/...
```

前端路由、资源、模板与API均按同一个公开前缀生成地址。后端内部路由及权限匹配仍为 `/api/v1`，Nginx去掉公开前缀后转发；Uvicorn不设置额外 `root_path`。题图与识题原图由业务鉴权后返回，私有目录不设置静态alias。

实际应用配置包括：

```text
QINGJUAN_ALLOWED_ORIGINS=https://zhangbenchley.cn
QINGJUAN_COOKIE_SECURE=true
QINGJUAN_EXTERNAL_PATH_PREFIX=/qingjuan
QINGJUAN_RATE_IP_LIMIT=150
QINGJUAN_RATE_ACCOUNT_LIMIT=5
QINGJUAN_RATE_WINDOW_SECONDS=300
```

原网页Cookie仍为 `__Host-qj_session`；Pi使用独立 `__Host-qj_pi_session`，均为Secure、HttpOnly、SameSite=Lax、`Path=/`。Pi共享学生/图片请求显式选择Pi通道，两种Cookie不互相兜底。限流计数仍在单工作进程中；增加workers或多实例前须改为共享控制。

Nginx覆盖客户端自带的转发IP头，Uvicorn只信任 `127.0.0.1` 代理。JSON、单图、ZIP与识题上传继续由后端执行原有限额，Nginx允许最大51MiB完整请求。静态资源已启用gzip与长期缓存，页面HTML重新验证缓存。

执行Nginx reload成功后，旧worker可能短暂继续返回旧入口或404。切换验收须轮询 `/qingjuan/live/login`，直到HTML实际包含 `/qingjuan/assets/`，再检查页面、资源和API，不能仅凭reload命令退出成功判定生效。

## 本次已完成的核验及范围

| 核验 | 结果 |
| --- | --- |
| 本地隔离后端 | 648项通过，含公开前缀、媒体地址、识题上下文、限流配置与Cookie规则 |
| 本地前端 | 460项单测通过，类型检查及生产构建通过 |
| 本地真实业务浏览器 | 106项通过，使用临时数据库、虚构身份及临时媒体 |
| 原模拟演示浏览器 | 14项通过，使用隔离5194服务 |
| 迁移与恢复 | 14张业务表、7份迁移记录及41份题图完整摘要一致；识题原图本次为0份 |
| 个人网站保留 | 原有5篇已发布内容、51份文件及数据库/文件摘要核对保持一致 |
| 真实公网入口 | 18项检查全部通过，包含页面/深链接、API权限、模板及2项gzip资源检查 |
| 真实反代限流 | 151次请求携带151个不同伪造转发IP；150次返回401、1次返回429，5并发下未能绕过同源IP额度 |
| 服务重启 | 仅重启青卷后恢复可用；个人网站与既有PG18保持独立 |
| 自动完整备份 | 切换前与验收后共2份完整备份成功，`qingjuan-backup.timer` 已启用，下次为2026-11-14 03:30北京时间 |
| 真实公网账号与读取 | 1名教师和27名学生全部登录成功；学生最大并发5，27人验证7.154秒，整组8.696秒；业务写入0 |
| 真实图片与权限 | 教师私有原图字节SHA、MIME及private/no-store一致；匿名图片401、师生跨角色请求403、退出后401 |

证据位于私有目录中的 `local-migration-verification.json`、`public-verification.json`、`proxy-rate-verification.json`、`live-all-students-verification.json` 及镜像/依赖清单。原演示结果位于 `frontend/artifacts/deployment/demo-e2e-summary.json`。公开入口与真实账号测试未向主业务数据写入样例题目或作答，只产生必要的技术会话。

教师读取37道题、2个可见班级；目标班27名学生及管理/发布权限响应正常。工作台读到既有1项开放任务、0项待阅、1份已交和1份已阅；这些为原有记录的读取核对，未执行发布或评分写入。27名学生均成功获得学生身份并读取本人任务，失败0人。

账号验收后再次完成最终核对：14张业务表、7份迁移、41份媒体、两份源配置摘要仍与迁移基线一致；个人网站数据库及全部文件摘要保持原样。青卷、个人网站、Nginx、Docker、既有PG18及备份timer均为active，PG17容器健康。此时可用内存约2744.6MiB；青卷本轮服务内存峰值约398MiB、当前约76MiB，未发生异常自动重启。私有报告在服务器操作目录的`final-verification.json`。

上述首次部署验收尚未包含正式线上交卷、阅卷全流程或计费AI调用，当时真实学生验证的最大并发为5。501班没有自动加入旧任务的冻结名单，教师需向该班发布新任务后学生才会收到试卷。

2026-11-13追加了[27人整班隔离压力验收](class-load-acceptance-20261113.md)：从当前云端数据库克隆独立副本，沿用正式代码、单进程、5个连接及3秒等待上限，通过临时HTTPS路径验证真实账号。预先分批登录后的27人同步三轮保存共2,430次，27人同时交卷、重复交卷及27人到期自动收卷均通过；两项任务共1,620条答案逐条审计无差异，正式业务、迁移、媒体及个人网站文件摘要保持一致。

当前配置仍不能认定为无条件支持整班齐登录：原3秒等待配置下27人首轮登录为25成功、2次503；仅在隔离副本延长等待至10秒的对照中达到27／27成功，正式配置未调整。27人集中首次下载核心资源P95约19.7秒；题图集中下载期间出现一次约4秒且未收到HTTP状态的个人网站公网探针异常，后续恢复。试运行应提前加载页面、分批确认登录，并继续处理登录排队与共享带宽问题。此次没有验证27台实体设备、学校无线网络或长时稳定性。

追加验收后临时路由已移除、Nginx配置精确恢复，临时服务及端口关闭、验证会话撤销；私有验证数据库与证据保留。正式青卷服务未重启，个人网站及青卷均正常运行。

## 日常检查与完整备份

```sh
sudo systemctl status qingjuan.service qingjuan-backup.timer --no-pager
sudo journalctl -u qingjuan.service --since '15 minutes ago' --no-pager
curl --fail http://127.0.0.1:18081/health/live
curl --fail http://127.0.0.1:18081/health/ready
sudo python3 /opt/qingjuan/management/database/manage.py status
sudo systemctl list-timers qingjuan-backup.timer --all --no-pager
```

完整备份每天北京时间03:30运行，明确时区 `Asia/Shanghai`，保存到 `/var/backups/qingjuan/`。目录root所有、0700，归档0600，文件名以UTC时间标记；脚本不自动删除旧备份。

手动执行同一完整备份：

```sh
sudo systemctl start qingjuan-backup.service
sudo journalctl -u qingjuan-backup.service -n 10 --no-pager
```

成功日志只输出归档路径、SHA-256及大小。备份先执行PostgreSQL自定义格式dump，再复制不可变题图和识题原图，并包含 `/etc/qingjuan/`、数据库状态凭据、实际API源码、原网页及Pi产物、版本指针与锁定/迁移资料。`operations/manifest.json` 及对应私有内容保存青卷Nginx include、共享vhost/链接、三项青卷unit及本应用drop-in、备份脚本与启用状态；配置采样漂移会拒绝发布。该白名单不递归复制TLS私钥或个人站env。先dump后复制可能带入较新的未引用图片，已提交数据库引用的原文件会保留。

归档完整写入私有临时目录后原子发布；失败不生成成功归档，只清理该次新建的临时目录。`database/manage.py backup` 仍是**数据库单独备份**，日常完整备份应使用上述service。版本元数据用于选择匹配代码；代码发布包和旧release目录也须保留。

恢复先在独立验证库和独立文件目录中演练，核对迁移、业务记录、历史答卷与图片摘要。正式恢复期间停止青卷写入，保留恢复前的新备份，使用受限应用角色重新检查权限；恢复出的匿名及登录会话须撤销后再开放。完成恢复并核验后，管理命令为：

```sh
sudo python3 /opt/qingjuan/management/database/manage.py migrate
sudo python3 /opt/qingjuan/management/database/manage.py revoke-restored-sessions
sudo systemctl start qingjuan.service
```

这些步骤仅作用于青卷PG17与私有内容，不使用个人网站SQLite或已有PG18进行恢复。

## 后续更新与回退

v1.0 候选版从独立的干净检出生成网页、API、Pi 工件和校验清单，先对照迁移账本并演练组件切换。操作说明见[候选版准备与验证](release-candidate.md)。本节记录现有云端目录与恢复边界，正式切换须使用隔离环境演练后的方案。

1. 以云端主数据生成完整备份；在隔离环境验证新代码及新增迁移。原网页、API与Pi客户端分别核对实际版本；Pi构建base为 `/qingjuan/pi/`。
2. 后端部署到新 `/opt/qingjuan/api-releases/<版本>/`，Pi静态文件部署到 `/opt/qingjuan/pi-client/releases/<版本>/`；校验hash，建立独立Python3.13虚拟环境。原网页仅在明确更新它时单独发布，不能顺带切旧 `current` 或改 `/var/www/qingjuan`。数据库、图片和配置仍留在固定持久位置。
3. 如有新增迁移，先停止青卷，核对恢复点，再把新增迁移同步到管理副本并执行 `migrate`。已执行迁移保持原字节。不要直接用本机 `database/` 覆盖云端管理目录，云端Compose仍须固定实际导入的amd64 manifest ID，并保留管理状态链接和持久卷。
4. 后端原子切换 `api-current` 并重启同一个 `qingjuan.service`；Pi静态版本切换 `pi-client/current`。若改Nginx则先 `nginx -t` 再reload，等待实际HTML和资源切换后再验收。独立Pi更新流程及保护检查见 `deploy/pi/README.md`，不要重复运行首次安装脚本。
5. 核对青卷存活/就绪、登录和必要业务读取，同时复查个人网站关键页面。保留上一release与恢复资料。

如只撤回Pi终端，按[Pi回退记录](PI-CLIENT-DELIVERY.md)处理独立入口、API兼容版本及设备桌面，不停止整个青卷来影响原网页。若确需撤下整个青卷试运行，才停止 `qingjuan.service` 并精确移除主域vhost中的青卷include；执行 `nginx -t` 后reload，保留数据库、图片、配置及备份。不要还原整份旧个人网站vhost来回退青卷。

后续代码回退可分别切回上一API/Pi版本，但必须先确认数据库结构兼容；回退Nginx只恢复自己的Pi标记块，保留当前其他配置。恢复数据库须单独评估切换后的新作答和题目如何保留。程序回退不覆盖业务数据；保留已应用008及新作答。日常更新和回退不重复运行首次迁移安装器，不删除持久卷，不重新初始化账号。
