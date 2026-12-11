# 014 上线备注：管理员字段

迁移 `014_admin_role.sql` 只增加 `users.is_admin`（默认否）和 `admin_audit_log`。它不修改任何已有行，也不把任何人设为管理员。

## 把 benchley.zhang 设为管理员

在迁移成功、服务仍停止时单独执行。语句包在事务里，影响行数不是 1 就整段回滚。

```sql
BEGIN;
DO $$
DECLARE affected integer;
BEGIN
  UPDATE public.users
  SET is_admin = true
  WHERE lower(login_name) = 'benchley.zhang'
    AND role = 'teacher'
    AND status = 'active';
  GET DIAGNOSTICS affected = ROW_COUNT;
  IF affected <> 1 THEN
    RAISE EXCEPTION 'expected exactly 1 row for benchley.zhang, got %', affected;
  END IF;
END $$;
COMMIT;
```

执行后核对：

```sql
SELECT id, login_name, role, status, is_admin
FROM public.users
WHERE lower(login_name) = 'benchley.zhang';
```

新环境或应急入口也可以用维护命令 `grant-admin`，它同样要求恰好更新一行在用教师。

## 回滚

1. 第一级：把程序指针切回 v1.1.7。旧程序忽略新字段和新表，不需要执行下面的脚本。
2. 第二级：只有在明确要求去掉新字段时，先备份，再执行 `database/rollback_014.sql`。该脚本只删除 014 增加的触发器、函数、约束、字段和操作记录表。
3. 第三级：用上线前的完整备份恢复整库。这会丢失备份之后的新数据。

注意：发布工具要求线上迁移记录是候选包的子集。切回 v1.1.7 之后如果还要用旧包重新发布，需要先做第二级。
