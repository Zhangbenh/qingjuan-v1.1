# 独立树莓派学生客户端交付记录

日期：2026-11-13。独立客户端及兼容后端已发布，软件与本台样机验收完成；正式入口登录陈铎文，3/3次物理冷启动均由用户确认90秒内进入。此结论不含27人整班承载验收。

## 使用方式与职责

- 正式入口：<https://zhangbenchley.cn/qingjuan/pi/>。
- `frontend-pi/` 独立开发、构建和发布；原 `frontend/`、依赖、产物及云端网页发布指针保持原样。
- 同一后端、题库、学生、任务和作答数据。Pi 只提供学生功能，当次样机使用设备专用登录名预填；页面姓名、学生编号和权限取自服务器。
- Pi 使用独立凭据：服务端在连续365天未使用时拒绝旧凭据，正常授权使用更新最近使用时间；浏览器成功核验时续365天Cookie。退出只影响当前通道；改密、教师重置、停用或角色变化撤销该用户相关会话。清除浏览器资料也需重新登录。
- 启动脚本、网址与日志没有学生密码。设备保存专用浏览器会话；该用户/root的本机访问权限仍能读取其资料，不是磁盘加密。

## 已完成的验证

| 范围 | 证据与结果 |
|---|---|
| 后端 | 最后修正版683项测试通过，另82项认证定向回归通过；包含原网页兼容、Pi通道隔离、CSRF、365天精确边界/旧凭据重放拒绝、撤销与权限 |
| Pi前端 | 34项单测、7项生产浏览器测试通过；480×800、五题型、固定操作区、折叠答题卡、图片放大、键盘避让 |
| 真实API隔离验收 | 8/8通过、页面异常0；包含五题型/教师读回、保存响应丢失、版本冲突、未知交卷、双页互斥、跨浏览器重启、唯一/多份草稿、真实一分钟到时收卷 |
| 正式只读回归 | 原网页登录和时限结构兼容；Pi365天Cookie、双通道不兜底、学生禁止教师接口、临时Pi退出不影响网页会话均通过；正式答题写入0 |
| 原网页保护 | 本地404个原前端文件摘要不变；云端旧网页指针与149个网页文件受发布保护；个人网站正常 |
| 实机 | 已回退原桌面并重新安装；五题型保存及交卷回执、Wi-Fi断网落盘、浏览器自动拉起、设备断网重启后联网恢复同一学生第5题草稿通过。正式账号只读验证成功，任务0、正式答案写入0 |
| 现场触摸 | 用户确认键盘无遮挡、中英切换及退格正常；使用软键盘大号选1—选4/上页下页按钮选字，用户复测确认“能正常选字和翻页”。不宣称上方候选窗口支持直接触摸 |
| 云端回退 | 已实际撤回Pi入口、恢复原后端，再发布修正版；原网页指针不变、隔离入口保留，数据库未恢复或覆盖。含完整备份/运维配置归档检查的22项发布/回退保护测试通过 |
| 三次冷启动 | 3/3次物理重开通过，三条不同新boot ID与正式学生身份/持久资料已核对。每次均由用户确认90秒内进入陈铎文页面；未记录精确启动秒数，较晚SSH采样的uptime不作为启动耗时。后两次无调试参数且9222关闭 |

所有真实答题和交卷验收均使用隔离数据库及专门试卷。正式账号当前任务列表为空，因此正式环境只验证登录、读取和页面运行，没有向正式任务写入测试答案。本次样机验证不等于27人整班承载测试；另一独立负载测试曾出现默认登录配置下25/27成功，不能描述为全部通过。

本机保存成功仍不等于服务器收到。重连先核验身份及版本；保存结果未知先读回核对，交卷结果未知保持锁定且不自动重发。到时自动收卷仅包含截止前服务器已保存的答案。

## 备份与恢复证据

私有证据根目录：`../.local-deployment/pi-20261113T080239Z/`，不入Git、不公开上传。

| 文件 | 内容与验证 |
|---|---|
| `source-before.tar.gz`、`baseline.json` | 修改前当前源码及未提交内容；655源文件、404原前端文件作为保护基线 |
| `pi-before.tar.gz`、`verification.json`、软件包清单 | 启动、DSI、网络、桌面、输入法及软件清单；554文件/79,714,929字节，SHA256 `829434279e2f1ebacaa2a89c6e34dd85c24a34d5191b1e43cd85154e85700334`；不是可启动SD镜像 |
| `cloud-before.tar.gz`、`cloud-backup-verification.json` | 发布前数据/配置备份在隔离数据库恢复，14个业务表和41张私有图片核对一致；原网页149文件另核摘要。该阶段归档当时未含旧网页产物与旧API源码，现以如下旧版本代码补充包配套保留。SHA256 `69330786c5de819ddd4554ddef841c44348a323701c2e515a5be5f04eeb84e71` |
| `cloud-legacy-release.tar.gz` | 对始终保留的不可变旧release补存267个代码/网页文件，全部逐文件核对归档清单；SHA256 `327de85f95d881bd0dd090af5065ccdb2a952a095512bd3a2e924aaf11777266`。不复制可由锁文件重建的虚拟环境 |
| `cloud-complete-v5.tar.gz`、`cloud-complete-v5-verification.json` | 当前完整应用备份，含数据库、私有图片、应用配置、实际API源码、原网页149产物、Pi产物、锁文件、008及7个运维配置文件/链接/drop-in/启用状态。SHA256 `223170fb3364ee08eac16f6882fbfcc6341240eb8545ab608204587c7644375b`。归档摘要、网页/运维文件逐文件摘要、实际API/Pi代码与版本已核对。完整数据库恢复演练对应发布前数据备份，不冒充对当前归档又做一次恢复 |
| `cloud-final-state.json`、`cloud-final.tar.gz` | 代码切换及回退状态与阶段备份，记录三个版本；阶段归档SHA256 `eeadcaacd4e23b9fc60aa00536dc3035fedd402a7e755c5008eb3feffa555cc8`，最新完整归档使用上一行v5 |
| `cloud-rollback-rehearsal.json` | 真实云端代码与入口回退、隔离入口保留验证；没有恢复数据库 |
| `delivery-source-manifest.json`、`qingjuan-pi-delivery-source-20261113.tar.gz` | 最终213个纯源码文件及包内清单，不含凭据、依赖和构建产物；摘要见finalchecks.json |
| `finalchecks.json` | 三次冷启动确认、源码/原前端保护及证据文件摘要；不代表27人整班承载通过 |
| `integration-manifest.json`、`integration-apply-result.json` | 仅11修改+51新增安全集成，保留其他聊天已有改动；另有后续输入辅助脚本的精确补丁记录 |
| `local-acceptance/browser-real/summary.json` | 真实API隔离验收摘要及19张截图 |
| `prod-readonly-regression-final.json`、`pi-evidence/` | 正式最终只读回归和实机截图/记录 |
| `device-cloud-validation.json` | 实机五题交卷后的教师服务读回全部匹配；正式14个业务表与发布前恢复库摘要一致；临时入口/端口关闭，测试会话全撤销 |

本地开发数据库在增量008前另备份为 `.local-database/backups/qingjuan-20261113T090740Z-ca82d2.dump`；仅数据库，图片原位保留。001—007校验一致，迁移未重放种子数据或覆盖业务数据。

## 云端版本与回退

当前发布编号：`20261113T092423Z-a7f3a9b6`。

- 原网页继续使用 `/opt/qingjuan/current` 和 `/var/www/qingjuan`，未切换。
- API由 `/opt/qingjuan/api-current` 指向独立 `api-releases/`，仍是原 `qingjuan.service`；今后更新后端应沿此指针发布。
- Pi由 `/opt/qingjuan/pi-client/current` 指向独立版本，入口 `/qingjuan/pi/`。
- 原个人网站服务独立保留。
- 日常完整备份脚本已更新，核验实际API进程目录，分别记录三个版本。
- 后续完整备份已包含原网页实际产物和本应用白名单运维配置，管理脚本SHA256为 `5c5a1ce74dd56d6fbc2a3370894b495a2a1bd36ecb4f5a88eaa2cdfe041af2a4`。

云端回退入口：

```sh
sudo python3 /root/.cache/qingjuan-pi/20261113T080239Z/production-v3/source/deploy/pi/cloud_release.py rollback \
  --state /root/.cache/qingjuan-pi-release/20261113T092423Z-a7f3a9b6/state.json
sudo install -m 700 /root/.cache/qingjuan-pi/20261113T080239Z/complete-backup-v5/backup_cloud.py \
  /opt/qingjuan/management/backup_cloud.py
```

本次发布前两个新指针均不存在：回退会撤除新增Pi入口、恢复原后端。只回退代码、入口指针及自己管理的配置块，保留当前其他Nginx设置、008及发布后的作答。不能用旧数据库覆盖新作答。完整恢复须在独立库演练后安排，且恢复旧快照后撤销旧会话。

回退工具会恢复原备份脚本快照，所以上述第二条命令重新安装已验证的完整归档脚本；它兼容仅有旧网页/API共同指针的结构，不会更改网页、数据库或运行中的API。

备份的 `operations/manifest.json` 记录Nginx青卷include、共享vhost及链接、三项青卷服务/定时器与本应用drop-in、备份脚本的实际内容和权限/启用状态。采样前后不一致会拒绝发布。此为本应用恢复资料，不是整机镜像；不递归复制Nginx/系统目录、TLS私钥或个人网站私密配置。普通回退仍只修改自己的Pi标记块；共享vhost整份快照用于灾难恢复核对。

## 树莓派配置与维护

Pi 4B 2GB，Trixie，Waveshare 3.5inch DSI LCD(H)，480×800。桌面继续使用labwc，仅Chromium采用XWayland与Fcitx5/Onboard；拼音使用本地词典，禁用云拼音。原DSI、Wi-Fi和有线配置保留；有线仅本地通信、无默认网关，Wi-Fi承担公网。

两项用户服务 `qingjuan-kiosk.service`、`qingjuan-input.service` 从labwc启动。浏览器退出后5秒重启，网络故障不强制刷新答题页。专用Chromium目录保留Cookie和IndexedDB；全新/断网启动先等待联网核验本人，之后恢复草稿。

当前安装回退状态：`/var/lib/qingjuan-pi/20261113T090204Z-e9d5bff0/state.json`。配置回退已实机演练并看见原桌面：

```sh
sudo python3 /home/zhangbenchley/qingjuan-pi-setup-20261113/pi_system.py rollback \
  --state /var/lib/qingjuan-pi/20261113T090204Z-e9d5bff0/state.json \
  --original-package-list /var/backups/qingjuan-pi/20261113T080239Z/packages-before.txt
```

输入法设置可重复执行 `python3 input_setup.py apply`，首次配置原子保存基线，重复执行不覆盖原始基线。回退仅恢复管理范围内的配置，不覆盖网络、DSI、壁纸等无关偏好；新装软件包保留而不宽泛卸载。

隔离云入口、服务及端口已经关闭，隔离会话已全撤销，验证库及私有证据保留。第1次冷启动后已删除临时调试drop-in、清除用户管理器调试变量、重新启动浏览器；实际主进程无调试参数、9222关闭、Mac转发已撤，生产资料未变。临时学生密码文件已删除。设备保持正式入口正常运行，三次物理冷启动均通过；用户逐次确认不超过90秒，精确启动耗时未测量。
