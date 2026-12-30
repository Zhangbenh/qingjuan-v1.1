# 016 上线备注：AI 导题表与 015 迁移记录

生产库已经具备 `015_paper_grade_level` 的结构（`papers.grade_level` 列已存在），但 `infra.schema_migrations` 目前只记到 014。升级程序按迁移记录判断是否执行 015。如果漏记 015 就直接跑后续迁移，会把 015 当成未执行并再次回填试卷年级。

## 上线前

1. 备份数据库和图片目录。
2. 只读核對：`papers.grade_level` 已存在，且迁移记录没有 `015_paper_grade_level`。
3. 核對仓库中 `database/migrations/015_paper_grade_level.sql` 的 SHA-256。
4. **经同意后**，只把 015 的版本名和文件校验值写入 `infra.schema_migrations`，**不要再次执行 015 的 SQL**。
5. 然后再执行 `016_ai_question_import.sql`。016 只新建 `ai_import_keys`、`ai_import_batches`、`ai_import_items` 三张表，不改旧导入表。

补记示例（校验值以当时文件为准）：

```sql
INSERT INTO infra.schema_migrations(version, checksum)
VALUES (
  '015_paper_grade_level',
  '<sha256 of database/migrations/015_paper_grade_level.sql>'
);
```

本地开发库如果从未应用 015，按正常 `python3 database/manage.py migrate` 顺序执行即可，不必走补记。

## 回退

停用导题密钥并切回上一版代码。三张新表可以保留，不影响旧接口。已入库题目、导入记录和图片不删除。
