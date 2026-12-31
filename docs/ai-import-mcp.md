# 青卷 AI 导题 MCP

MCP 与导题接口使用同一把 Bearer 密钥、同一套权限、限流和审计。工具只调用现有导题服务，不另写一套规则。

## 连接

- 本地：`http://127.0.0.1:8000/api/v1/ai-import/mcp`
- 线上：`https://zhangbenchley.cn/qingjuan/api/v1/ai-import/mcp`
- 传输：Streamable HTTP
- 请求头：`Authorization: Bearer <导题密钥>`
- 不要同时带登录 Cookie。带了 Cookie 的请求会被拒绝。

密钥在教师端「AI 导题」页创建。明文只显示一次。作废后这把密钥立即失效。

## 工具

| 工具 | 作用 |
| --- | --- |
| `whoami` | 查看当前密钥和权限 |
| `list_books` | 列出册书 |
| `list_knowledge_points` | 列出一册书的知识点，参数 `bookId` |
| `check_duplicate` | 检查完全重复或相似题 |
| `upload_image` | 用 `dataBase64` 或 `httpsUrl` 上传图片，单张不超过 5 MiB |
| `get_image` | 返回图片元数据和一张小预览 |
| `submit_question` | 提交一道草稿 |
| `list_batches` | 列出本密钥的批次 |
| `get_batch` | 查看批次题目 |
| `get_question` | 查看一道题 |
| `update_question` | 修改仍为草稿的题目 |
| `withdraw_question` | 撤回一道草稿 |
| `seal_batch` | 封批并返回校对令牌 |
| `confirm_batch` | 用 `reviewToken` 确认入库 |
| `withdraw_batch` | 撤回未确认批次 |

`httpsUrl` 只接受 https。服务器会拒绝内网、回环和链路本地地址，超时 10 秒，并且最多读取 5 MiB。

网页上的批次列表是只读的。确认草稿仍在题库「待校对草稿」中完成；MCP 客户端也可以在核对后调用 `seal_batch` 和 `confirm_batch`。

封批后如果改动或撤回题目，或在网页上单独确认、编辑、删除、归档本批题目，接口、MCP 和网页都会把批次显示为待重新封批（`needs_reseal`），原清单失效。此时仍可继续改题，但不能确认入库。须重新调用 `seal_batch`，把新清单展示给用户，得到明确同意后再确认。已封批筛选不包含待重新封批的批次。

连接成功后，初始化结果里的 `instructions` 会给出简要规则。完整说明在资源 `qingjuan://guide/ai-import`，提示 `import_questions` 返回同一份内容。确认入库前，必须先把封批清单展示给用户，并得到用户在对话中明确同意。
