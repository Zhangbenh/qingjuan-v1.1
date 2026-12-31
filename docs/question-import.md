# 题目批量导入

当前网页不再提供「批量导入」，`POST /teacher/questions/import` 和导入任务接口返回 410。下面保留旧 V3 ZIP 流程，便于需要时按[上线与回退说明](deploy-016-ai-question-import.md)恢复。恢复前，从「我的题库」选择「批量导入」，先选择册书，再上传 V3 ZIP。服务器整批保存题库草稿，教师校对知识点后逐题确认。新包的格式、五题型示例、提交限制、重试与批次查看见[版本3导入说明](question-import-matching.md)。

V2 上传已停用。A55 和 A69 都会对 V2 文件返回 422，错误位置为 `version`。此前已经导入的题目、媒体和回执保留。

## 已登记的 V1 原包回执

维护接口 A55 只供核对已登记的 V1 原包。使用 `POST /api/v1/teacher/questions/import`，multipart 只接受 `file`，需要有效教师会话、来源和 CSRF。同一教师、包编号和内容摘要匹配时返回 200，新增题目和图片均为 0。原摘要规则沿用 V1。换内容返回 409，未登记的 V1 包返回 422 `IMPORT_VERSION_CONVERSION_REQUIRED`。

## 历史37题登记

维护命令仅用于已审核的37题／40图本机旧批次，默认只读核验。先备份数据库及图片目录，生成标准ZIP，保留旧批次编号；逐项检查可信本机回执、教师、原题和图片完整字节。任何不一致都停止，不重导题、不补缺题。

```bash
uv run --project backend python tools/exam_import/build_upload_package.py --source import-packages/grade5-science-a3-independent-v2 --package-id 61291c2e-b8b8-5905-b708-03547da174c9 --legacy-receipt-only --output import-packages/grade5-science-a3-upload-v1.zip
uv run --project backend python tools/exam_import/register_legacy_import.py --teacher teacher --zip import-packages/grade5-science-a3-upload-v1.zip --receipt .local-imports/grade5-independent-teacher-import.json
```

确认核验后同一命令加 `--apply`，只插成功回执。已登记再次执行不产生新行，也不要求题目保持初始内容。旧私人数据不进入迁移或公共示例。恢复后撤销会话，再核对媒体引用及本回执。
