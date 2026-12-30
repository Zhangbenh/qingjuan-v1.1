# 016 上线备注：AI 导题、旧导入入口和 MCP

生产库已经具备 `015_paper_grade_level` 的结构（`papers.grade_level` 列已存在），但 `infra.schema_migrations` 目前只记到 014。升级程序按迁移记录判断是否执行 015。如果漏记 015 就直接跑后续迁移，会把 015 当成未执行并再次回填试卷年级。

## 上线前

1. 备份数据库和图片目录。
2. 只读核对：`papers.grade_level` 已存在，且迁移记录没有 `015_paper_grade_level`。
3. 核对仓库中 `database/migrations/015_paper_grade_level.sql` 的 SHA-256。
4. **经同意后**，只把 015 的版本名和文件校验值写入 `infra.schema_migrations`，**不要再次执行 015 的 SQL**。
5. 然后再执行 `016_ai_question_import.sql`。016 只新建 `ai_import_keys`、`ai_import_batches`、`ai_import_items` 三张表，不改旧导入表。
6. 安装后端依赖时包含已固定的 `mcp==2.4.1`。
7. 发布新的前端。题库页只保留「AI 导题」和「新增题目」。旧的批量导入页、导入校对页和图片识题页不再提供入口。待校对草稿仍在题库中。

补记示例（校验值以当时文件为准）：

```sql
INSERT INTO infra.schema_migrations(version, checksum)
VALUES (
  '015_paper_grade_level',
  '<sha256 of database/migrations/015_paper_grade_level.sql>'
);
```

本地开发库如果从未应用 015，按正常 `python3 database/manage.py migrate` 顺序执行即可，不必走补记。

## 这次一起上线的行为

- 管理员用登录会话打开 `/live/teacher/questions/ai-import`，查看批次、创建密钥、作废密钥。网页不代替「待校对草稿」里的确认。
- 导题客户端继续使用 Bearer 密钥调用 `/api/v1/ai-import/...`。
- MCP 客户端连接 `/api/v1/ai-import/mcp`，请求头同样是 `Authorization: Bearer <导题密钥>`。说明见 [ai-import-mcp.md](ai-import-mcp.md)。
- 旧接口 `POST /teacher/questions/import`、`/teacher/question-import-jobs` 及其运行接口，以及图片识题的创建、列表、详情、运行和原图接口，返回 410。处理代码、数据表和已有记录都保留。
- 旧 ZIP 匹配的后台任务不再启动，因为已经没有入口可以新建这类批次。已经留下的草稿，确认和删除仍走原来的题目接口。

## Nginx

现有 `/qingjuan/api/v1/` 已经反代到后端。MCP 的 Streamable HTTP 可能使用 `text/event-stream`。上线前核对该 location，必要时改成下面这样，然后 reload。没有服务器权限时，把这段交给负责 Nginx 的人，不要假设已经改过。

```nginx
location /qingjuan/api/v1/ {
    proxy_pass http://127.0.0.1:18081/api/v1/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}
```

如果现有配置已经关闭缓冲并允许较长读取时间，可以不改。改完后用 MCP 客户端连一次 `https://zhangbenchley.cn/qingjuan/api/v1/ai-import/mcp`，确认 `initialize` 和 `tools/list` 能返回。Host 必须是 `zhangbenchley.cn`，否则传输层会拒绝。

请求体上限仍按现有 51 MiB。MCP 上传 5 MiB 图片时，base64 请求大约 7 MiB，低于这个上限。

## 回退

1. 停用全部导题密钥。
2. 如需恢复旧批量导入和识题入口，把 `backend/app/legacy_routes.py` 里的 `LEGACY_IMPORT_HTTP_ENABLED` 和 `LEGACY_RECOGNITION_HTTP_ENABLED` 改回 `True`，并重新启动后端。识题仍受原来的归档开关约束。
3. 前端如需回到旧按钮，恢复题库页的「导入校对」「批量导入」和对应路由。
4. 三张 AI 导题表可以保留，不影响旧接口。已入库题目、导入记录和图片不删除。
5. 代码回退到上一版时，先确认旧前端和旧接口重新一起发布，避免页面还在调用已经关闭的接口。
