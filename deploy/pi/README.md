# 树莓派学生终端与增量云端发布

面向已存在的 Raspberry Pi OS Trixie / labwc / Chromium 学生终端，以及已运行的青卷云端。脚本不连接其他机器；由管理员在目标机器上执行。学生通过已实现的Pi登录页面正常输入账号和密码；源码、启动URL、命令参数和日志不保存学生密码，也不把设备密钥或token写进脚本。当前没有设备配对流程。

## 树莓派：先备份，再安装

将本目录放在树莓派的管理员私有暂存目录。以下命令中的 `DESKTOP_USER` 替换为**实际 Linux 桌面用户名**，不是学生姓名；不用把“陈铎文”改成系统账号。

```sh
sudo python3 pi_system.py backup --user DESKTOP_USER > /root/pi-backup-receipt.json
sudo python3 pi_system.py install --user DESKTOP_USER \
  --url https://zhangbenchley.cn/qingjuan/pi/ \
  --backup-receipt /root/pi-backup-receipt.json --input-mode native
```

备份要求先优雅退出 Chromium，保证浏览器 SQLite/profile 的一致性；备份是受限权限的配置、profile、软件包清单，不冒充可启动 SD 卡镜像。原 Wi-Fi、eth0、DSI、LightDM 自动登录和屏幕旋转设置只备份，不修改；不执行系统升级。安装只添加有清单的输入法软件包、专用 profile、两项用户服务和 labwc autostart 的标记块。默认不立即中断当前浏览器；下次桌面登录由 autostart 启动。

`install` 输出的 `state` 是回退入口；原始回执和日志位于 root 私有目录。桌面会话起来后，管理员可执行：

```sh
sudo -u DESKTOP_USER XDG_RUNTIME_DIR=/run/user/UID \
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/UID/bus \
  systemctl --user restart qingjuan-input.service qingjuan-kiosk.service
```

`UID` 用该桌面用户的实际数字 UID。GUI 会话环境应已由 labwc 导入；不要硬编码 `DISPLAY=:0` 或伪造 Wayland socket。`--start` 只供已有正确会话环境时显式立即启动。

### 输入法验收与固定回退

原生候选采用 Fcitx5 Pinyin + wvkbd，并使 Chromium 使用 Wayland text-input-v3。Fcitx5启动显式禁用cloudpinyin，只使用本地拼音词典，不默认发送在线拼音请求。不让 Squeekboard 和 Fcitx 抢同一输入法席位。wvkbd 不使用 `--auto`；原生组合必须验收软键盘的纯触摸唤起/收起、中文候选框、触摸选字和480×800下的遮挡，不能以“进程存在”代替可用性。

若原生模式未通过，固定回退为**仅 Chromium XWayland + Fcitx5 + Onboard**，labwc 桌面继续保留：

```sh
sudo python3 pi_system.py input-mode --user DESKTOP_USER --mode xwayland
```

回退也必须在屏幕上验证中文连续输入、标点、删除、候选翻页、中英切换和键盘收起后的继续答题。暂不自动选择最不确定的模式，也不切换整个系统到 X11。

Onboard的自动显示依赖可用的辅助功能总线，因此安装清单显式包含 `at-spi2-core`。Trixie仓库版本与最新上游Wayland实验代码不同，不能照搬最新README声称本机已支持。输入服务日志只记录先退出的组件名和退出码，不记录键入文本；正常停止不报故障。若Onboard返回0，先排除服务外残留的同用户单实例，若非0/信号退出再按实际journal诊断。窗口docking、force-to-top和auto-show参数须经实机验证后再固化。

### 恢复职责

- `qingjuan-kiosk.service` 只监督浏览器主进程：退出后5秒再启动；不按网络超时刷新或杀浏览器。
- 每次浏览器启动先打开仅监听127.0.0.1的短暂等待页。它只检查公开页面可达性，不缓存私有数据或凭据；进入远程答题后不控制答题页。断网重启会等待联网确认，再由应用恢复草稿；不猜测Chromium内部缓存目录是否ready。
- 已缓存的程序壳、草稿、重连和补交属于 Pi 客户端；冷启动等待页不替代其离线机制。
- 专用 Chromium profile 保留会话与应用存储，不用无痕模式，不清除草稿，不关闭浏览器 sandbox。
- 专用profile单独使用 `--password-store=basic`，并关闭浏览器保存密码/自动密码登录，避免无人值守启动弹出系统keyring创建或解锁窗口；不修改全局keyring，不保存系统密码。basic不提供系统钥匙串的静态存储保护；会话文件依赖专用profile的0700目录权限和设备管理边界，具有该Linux用户/root权限的人仍可能读取会话。教师可在服务端撤销学生会话；不能把本方案称为磁盘加密。[Chromium官方说明](https://chromium.googlesource.com/chromium/src/+/main/docs/linux/password_storage.md)
- 不同时再配 lwrespawn、cron 或多个浏览器看门狗。

仅供真实设备验收时，可临时向用户服务管理器设置 `QINGJUAN_PI_DEBUG_PORT`（1024–65535）。运行时只添加绑定127.0.0.1的调试端口，默认不开放；通过SSH本地转发验证，验收后移除此环境变量并重启服务。不要将它写入正式配置、开放公网端口或添加远程允许源通配符。

配置回退：

```sh
sudo python3 pi_system.py rollback --state /var/lib/qingjuan-pi/RUN/state.json
```

如果正式管理备份晚于首次apt诊断安装，`packages-before.tsv`可能已包含新装Fcitx。此时将更早的 `dpkg-query -W -f='${binary:Package}\t${Version}\n'` TSV作为 `--original-package-list EARLY.tsv` 传给backup、install或本次rollback；脚本保留独立副本、来源路径和sha256，按这份真正早期清单决定是否屏蔽新包自启，不覆盖已有备份证据。

只回退本脚本管理的文件，不覆盖网络、DSI 或原有桌面配置；包括此前诊断修改的fcitx `config`、`classicui.conf`、`pinyin.conf`及新增 `qingjuan-touch` 主题精确目录、`QingjuanPhone.onboard`布局文件。兼容早期receipt中较小的managedPaths清单。dconf只从既有receipt的 `dconf-before.ini`恢复 `/org/onboard/` 与单个 `/org/gnome/desktop/interface/toolkit-accessibility`：原来未显式设置的键恢复为默认状态，不全量加载dconf，不覆盖壁纸等无关偏好。执行前原子保存当前所选偏好；如所选恢复失败，尝试还原执行前所选偏好并报错。新增软件包保留，不执行宽泛的 `autoremove`；若原始清单无 Fcitx，会保留 Hidden 覆盖项防止新包在桌面自启。重新登录桌面完成恢复。恢复 SD 镜像属于另一个明确的操作。

## 云端：保留原网页的增量发布

**只有一个统一业务后端 `qingjuan.service`。** 旧 `/opt/qingjuan/current` 与 `/var/www/qingjuan` 继续指向原网页产物。实际后端改由：

```text
/opt/qingjuan/api-releases/<id>/backend
/opt/qingjuan/api-current -> api-releases/<id>
/etc/systemd/system/qingjuan.service.d/30-pi-api-release.conf
```

此后后端发布也须沿 `api-current` 更新；不能只更新旧 `current` 后就声称后端更新。Pi 网页独立放在 `/opt/qingjuan/pi-client/releases/<id>` 与 `pi-client/current`，公开入口 `/qingjuan/pi/`；复用原 `/qingjuan/api/v1/` API前缀。

准备已审阅的完整源码目录 `SOURCE`，其内含 `backend/app`、后端锁文件、`database/migrations`、数据库 compose/pg_hba 与更新后的 `deploy/backup_cloud.py`。`PI_DIST` 是以 `/qingjuan/pi/` 为 base 构建的独立静态产物目录。不要把 `.env`、私钥、node_modules、旧 frontend/dist 或数据库 dump 放进源码发布包。

```sh
sudo python3 SOURCE/deploy/pi/cloud_release.py deploy \
  --source SOURCE --pi-dist PI_DIST \
  --backup-script /opt/qingjuan/management/backup_cloud.py \
  --installed-backup-script /opt/qingjuan/management/backup_cloud.py \
  --public-origin https://zhangbenchley.cn
```

如刚完成完整备份，可附加 `--backup-receipt /root/PRIVATE/receipt.json`，回执需包含 `backup` 和 `sha256`；脚本仍检查归档 hash、PGDMP 及完整备份结构。不能传数据库单独备份替代。

已有审阅的离线缓存时，可成对增加以下参数，避免慢速PyPI：

```sh
  --wheelhouse /root/.cache/qingjuan-deploy/20261113T045936Z/offline-wheels/linux-wheels \
  --runtime-requirements /root/.cache/qingjuan-deploy/20261113T045936Z/offline-wheels/requirements-runtime.txt
```

离线复用的硬条件是新后端uv.lock与原 `/opt/qingjuan/current/backend/uv.lock` 字节完全一致。脚本在本次私有audit目录冻结requirements和wheel副本，记录所有缓存文件的来源、大小、SHA256；仅requirements/同一锁文件哈希中列出的wheel进入find-links，未列出的额外文件记录但不用于安装。首先新建venv，执行 `uv pip sync --offline --no-index --find-links ... --require-hashes ...`，随后执行 `uv sync --locked --no-dev --no-install-project --offline` 对齐锁文件。最后从新backend工作目录验证`app`实际来自新源码，不把旧release已安装的项目代码当作新API。离线输入缺失、锁不同、哈希或导入路径不符均在停正式服务前拒绝；产物清单为本次audit的 `offline-artifacts.json`。

发布阶段：

1. 验证完整备份、原网页/网站/媒体/环境边界；将新 API 和 Pi 静态资源放入独立不可混用目录，先构建新后端环境。
2. 核对线上迁移账本的每项 checksum 与发布包一致。只允许一个新增 `008_*`；不重跑首次安装、pg_restore、001–007或种子数据。
3. 短暂停现有统一后端，事务及同一 advisory lock 下执行008，并核对已有 public 业务记录未改变。
4. 原网页指针不动；原子切换 API/Pi 指针、写可回退 drop-in、在现 nginx include 内追加专属标记块。静态 assets 和静态扩展名缺失返回404，页面路由才允许入口回退。
5. 测试 nginx 后重启同一后端，确认 ready、Pi HTML/缺失资源/旧登录页，校验原网页、网站、媒体仍一致。
6. 更新日常完整备份脚本，区分真实 API、独立 Pi 与原 web 三个版本；后端锁文件/迁移来自 API，前端锁文件来自旧 web。执行并校验一次新完整备份，确认包含008及正确版本元数据。

发布失败自动尝试代码和配置回退，状态保留在 `/root/.cache/qingjuan-pi-release/<id>/state.json`。人工回退：

```sh
sudo python3 SOURCE/deploy/pi/cloud_release.py rollback \
  --state /root/.cache/qingjuan-pi-release/RUN/state.json
```

恢复原服务 drop-in、nginx、备份脚本、部署元数据和API/Pi指针；不删除任何版本，不恢复旧 dump，不回滚/删除008或业务数据。旧网页/原网站产物是恒定保护边界。不要用旧备份覆盖发布后学生作答。

## 本地静态检查与实际验收

### 正式发布前的隔离云验收

`acceptance_cloud.py`只创建独立 `qingjuan_verify_pi_*` 数据库，从已校验完整归档的dump恢复；克隆专用环境强制拒绝生产DSN写入。完整媒体也从同一归档复制，不读取/输出用户密码。将新后端源复制到 `/opt/qingjuan/pi-acceptance/<id>/source`，先校验新旧后端锁文件一致，再受控链接已安装的旧venv；应用导入路径始终优先新源码。

为本次验收单独编译客户端：base 为 `/qingjuan/__pi_acceptance_20261113/pi/`，API 为 `/qingjuan/__pi_acceptance_20261113/api/v1`。不能复用正式dist后仅靠nginx替换路径。

```sh
sudo python3 SOURCE/deploy/pi/acceptance_cloud.py prepare \
  --source SOURCE --pi-dist TEST_DIST --backup-receipt RECEIPT.json \
  --student-login INVITED_STUDENT_LOGIN --port 18105 \
  --prefix /qingjuan/__pi_acceptance_20261113
```

脚本在clone中为该学生当前班级创建常规/1分钟到期两份试卷与任务，每份包含五题型及现有真实题图；只输出公开URL、学生/任务ID、状态与fixture路径。临时普通cookie和Pi cookie均使用本次唯一名称，原正式cookie不会成为验收身份。临时后端仅监听127.0.0.1，独立systemd服务与nginx精确前缀，不重启/改写正式后端；生产业务、原网页、网站和媒体hash作前后保护校验。同一未清理prefix拒绝重复prepare。

```sh
sudo python3 SOURCE/deploy/pi/acceptance_cloud.py cleanup --state PRIVATE_STATE.json
```

cleanup只停止记录的临时服务、撤除自己的nginx include、撤销clone会话；保留隔离数据库、fixture、dump和私有证据，不删除正式数据，不用旧dump覆盖生产。首次prepare失败也保留状态，并尝试撤除临时服务/入口。原生触摸、网络与真实浏览器行为仍须主操作者在隔离URL实测。

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --project backend --locked python deploy/pi/test_release_guards.py
python3 deploy/pi/pi_system.py --help
python3 deploy/pi/cloud_release.py --help
```

离线测试只覆盖迁移拒绝、路径切换、资源404规则、无凭据URL与备份版本分离，不代替设备或云端验收。真实验收由主操作者执行：三次重启、中文触摸输入、主进程退出5秒恢复、启动断网/答题断网恢复、草稿恢复与无重复提交；云端先使用既有 `deploy/class_load_server.py` 的隔离验证环境，禁止把负载数据写生产。若迁移008改变表集合，隔离验证脚本原有14表断言需另行适配，不能跳过保护断言直接往生产压测。
