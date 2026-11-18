# 青卷 v1.0 候选版

首轮发布范围为单校、单班邀请试用。候选版由一个 Git 提交生成网页、API 和树莓派三个产物。本机业务数据及密码属于独立运行环境。线上升级、完整备份恢复和课堂并发验收在下一阶段单独进行。

## 从干净检出构建

在候选提交的独立干净检出中运行下列命令。目标应是检出之外一个尚不存在的目录。构建依赖使用仓库中的锁文件，准备 Node、npm、uv 和 `.python-version` 指定的 Python。

```sh
uv run --no-project --python 3.13 python deploy/release_candidate.py --source . --version v1.0.0-rc.1 --output ../qingjuan-v1.0.0-rc.1
uv run --no-project --python 3.13 python deploy/release_candidate.py --verify ../qingjuan-v1.0.0-rc.1
```

候选目录结构如下。

| 路径 | 内容 |
| --- | --- |
| `manifest.json` | 版本、Git 提交及每个发布文件的 SHA-256 |
| `components/web/` | `/qingjuan/` 网页及公开导入模板 |
| `components/api/` | 后端源码、依赖锁及数据库管理和迁移所需文件 |
| `components/pi/` | `/qingjuan/pi/` 学生终端静态文件和服务工作线程 |

源代码检出保留回归所需的题目导入样例。发布目录仅收录运行所需文件，账户清单、数据库备份、媒体目录、测试报告及设备指定账号保留在各自的私有位置。公共树莓派配置使用空的登录名。设备自己的预填配置按[终端使用说明](../frontend-pi/README.md)管理。后端的运行环境必须在目标 Linux 架构上根据锁文件重新构建或提供同架构的离线依赖工件。

## 核对迁移和隔离切换

从待升级数据库以只读方式取出 `infra.schema_migrations` 的版本与 SHA-256，保存为 `{版本: 校验值}` 的 JSON 对象。候选工具校验账本确为候选迁移的连续前缀，然后列出尚未执行的迁移。已经执行的迁移必须逐文件原字节匹配。

```sh
uv run --no-project --python 3.13 python deploy/release_state.py plan --artifact ../qingjuan-v1.0.0-rc.1 --ledger ../applied-migrations.json
uv run --no-project --python 3.13 python deploy/release_state.py init --stage ../release-rehearsal
uv run --no-project --python 3.13 python deploy/release_state.py switch --stage ../release-rehearsal --artifact ../qingjuan-v1.0.0-rc.1 --ledger ../applied-migrations.json --component web --component api
```

切换 API 前，传入的账本必须已经包含该版本所需的迁移。`switch` 输出回退收据，`rollback` 接受收据和需要退回的组件。网页、API、树莓派可独立演练，同一轮切换网页和 API 前先核对版本兼容性。隔离切换工具只操作带标记的演练目录中的版本指针。实际服务、代理和数据库由下一阶段的隔离升级流程验收。

```sh
uv run --no-project --python 3.13 python deploy/release_state.py rollback --stage ../release-rehearsal --receipt "<switch 输出的收据路径>" --component web --component api
```

现有 `deploy/pi/cloud_release.py` 是旧树莓派增量部署工具，仍对应迁移 008。云端候选版升级需要用实际账本确认缺失迁移，用最新完整备份恢复到受限环境，并检查已有答卷、评分和题图。程序回退使用已验证兼容的上一套版本，保留已经应用的迁移和升级后产生的数据。见[云端恢复与回退约定](DEPLOYMENT.md#后续更新与回退)。

## 隔离检查范围

候选版需要通过契约检查、数据库迁移与恢复、后端回归、双前端单测和类型检查、网页与树莓派浏览器回归，以及发布包和指针演练。业务写入测试使用生成的虚构数据、独立 Docker 项目和环回端口。正式课堂的登录、带图答题及交卷容量由单独的受控试用验证。
