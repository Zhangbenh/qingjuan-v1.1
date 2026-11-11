# API 第一阶段校验记录

日期：2026-11-10。状态：**第一阶段设计与静态校验完成，后端尚未实现。**

本文件保留第一阶段的历史范围与校验摘要。随后基础服务已实现A01—A04、A20及技术会话表；当前状态与真实运行结果见 [基础服务验收](../backend/ACCEPTANCE.md)。补充405公共错误后的OpenAPI摘要记录于该验收，以下旧摘要不代表当前文件内容。

本阶段不启动后端、不创建会话表、不修改或执行迁移。校验涉及 OpenAPI、请求／返回模型、示例、错误码及文档链接，不等同于 HTTP 权限和业务事务验收。

## 交付范围

| 内容 | 交付位置 |
| --- | --- |
| 54 个接口的路径、查询、请求头、请求体和成功／失败返回 | [接口参考](api-reference.md) |
| 126 个字段模型，包含必填、可空、枚举、长度、范围及内嵌字段 | [字段模型](api-models.md) |
| HTTP 状态、稳定错误码、错误字段和前端恢复方式 | [错误码](api-errors.md) |
| 登录、退出、改密、重置、超时、Cookie 与 CSRF | [登录会话规则](auth-session.md) |
| 可校验的接口定义 | [OpenAPI 3.1](openapi.json) |
| 26 个合法与 22 个非法模型样例 | [固定虚构样例](api-examples.json) |

学生、班级、年级长期学情的 3 个接口仍为预留，不在 OpenAPI 的有效路径中生成空实现。

## 本轮实际校验结果

| 检查 | 结果 |
| --- | --- |
| OpenAPI 3.1 结构及本地模型引用 | 通过 |
| 与既定清单逐项比对 | 54 个方法与路径一致；另有 3 个预留 |
| 路径必填参数、请求体、CSRF 声明、错误码与 HTTP 对应 | 通过 |
| 正向／反向模型校验 | 48／48 通过；使用十进制数校验分值精度 |
| 学生字段范围、已提交分支、发布重试标记 | 通过静态检查 |
| 文档文件链接、模型锚点、JSON 代码块 | 通过；15 个 JSON 代码块可解析 |
| 前端源码、数据库 SQL 与运行配置 | 与本轮开始时的 51 个文件摘要一致，未修改 |
| HTTP 接口、登录、权限、并发事务、前端联调 | 未执行；待后端实现后验收 |

会话规则和学生提交后数据范围另经只读交叉核查，未发现阻塞性矛盾。模型校验只证明样例符合或不符合声明，不证明运行中的权限和事务已经生效。

2026-11-10 又对照 Moodle、PrairieLearn、XZS、OES 的固定 GitHub 提交，检查保存／交卷、阅卷、并发、统计和认证边界，见 [源码对照报告](api-github-review.md)。未发现需要调整 54 个接口或字段模型的阻塞问题；补充了共享版本与上游机制的区别、冲突不得部分修改，以及 Cookie 接口不能照搬免 CSRF 例外的说明。OpenAPI 文件内容不变，静态检查仍通过；这些结论不代替 HTTP 实测。

校验工具：`openapi-spec-validator 0.7.2`、`jsonschema 4.25.1`；版本见 [工具依赖](tools/requirements.txt)。校验脚本为文档工具，不包含 HTTP 服务或数据库连接。

本次通过校验的 `openapi.json` SHA-256：

```text
5fcc5597634a457505e55ed3e261e5f3e948eb71e73328bc21f75fcc58391609
```

## 维护与复查

[OpenAPI](openapi.json) 是字段与错误定义的主文件；修改后运行生成器，同步接口参考、字段模型和错误码文档。业务规则与会话说明需要一起核对，不能只修改生成后的 Markdown。

在项目根目录执行：

```sh
python3 docs/tools/build_api_docs.py
python3 -m venv /tmp/qingjuan-contract-validate-venv
/tmp/qingjuan-contract-validate-venv/bin/python -m pip install -r docs/tools/requirements.txt
/tmp/qingjuan-contract-validate-venv/bin/python docs/tools/check_api_contract.py
```

## 留给后端阶段的工作

后续才创建技术会话表、补足严格变化的更新时间、实现账号初始化与受控维护，以及 54 个 HTTP 接口。具体事务、权限和失败恢复验收见 [API 契约](api-contract.md) 与 [会话验收要求](auth-session.md#9-后端阶段验收要求)。现有前端演示继续使用 IndexedDB，本轮未切换数据来源。
