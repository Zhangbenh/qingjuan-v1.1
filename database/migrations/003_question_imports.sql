-- 批量导题成功回执；事务由 manage.py 管理，不包含任何教师或历史题目的登记数据。
-- 只保存已成功提交的批次结果，不保存 pending 状态或当前题面副本。

CREATE TABLE public.question_imports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  teacher_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  package_id uuid NOT NULL,
  content_hash char(64) NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  result_json jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  CONSTRAINT question_imports_teacher_package_key UNIQUE (teacher_id, package_id),
  CONSTRAINT question_imports_result_shape CHECK (
    jsonb_typeof(result_json) = 'object'
    AND result_json ? 'items'
    AND jsonb_typeof(result_json -> 'items') = 'array'
  )
);

COMMENT ON TABLE public.question_imports IS '教师批量导题成功回执；与题目、图片元数据同一事务提交；应用只读和追加，不更新或清理';
COMMENT ON COLUMN public.question_imports.id IS '服务器生成的导入回执编号';
COMMENT ON COLUMN public.question_imports.teacher_id IS '成功导入的教师；与 package_id 一起限定幂等范围';
COMMENT ON COLUMN public.question_imports.package_id IS '上传包内的稳定 UUID；同一教师相同编号只允许一个成功批次';
COMMENT ON COLUMN public.question_imports.content_hash IS '格式版本所定义的规范化题目和图片内容 SHA-256，小写十六进制';
COMMENT ON COLUMN public.question_imports.result_json IS '稳定批次统计及 items 编号映射；重放不与后来修改或归档的题目重新比对';
COMMENT ON COLUMN public.question_imports.created_at IS '服务器创建成功回执的时间；历史批次登记时不伪装为原导入时间';

REVOKE ALL ON public.question_imports FROM PUBLIC;
REVOKE ALL ON public.question_imports FROM qingjuan_app;
GRANT SELECT, INSERT ON public.question_imports TO qingjuan_app;
