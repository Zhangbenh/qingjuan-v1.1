\set ON_ERROR_STOP on

-- 仅在 manage.py 创建的临时库执行；成功回执与人物都是固定虚构样例。
CREATE TEMP TABLE import_test_results (label text PRIMARY KEY);
GRANT INSERT ON import_test_results TO qingjuan_app;

CREATE FUNCTION pg_temp.import_assert(condition boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'ASSERTION FAILED: %', label;
  END IF;
  INSERT INTO import_test_results VALUES (label);
END $$;

CREATE FUNCTION pg_temp.import_expect_failure(command text, label text, expected_state text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE failure_code text;
BEGIN
  BEGIN
    EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS failure_code = RETURNED_SQLSTATE;
    IF failure_code <> expected_state THEN
      RAISE EXCEPTION 'Unexpected failure [%] for %', failure_code, label;
    END IF;
    INSERT INTO import_test_results VALUES (label);
    RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %', label;
END $$;

INSERT INTO public.users (id,name,login_name,password_hash,role)
VALUES
 ('30000000-0000-4000-8000-000000000001','导入验证教师甲（虚构）','import_receipt_teacher_a','test-only-not-a-login-secret','teacher'),
 ('30000000-0000-4000-8000-000000000002','导入验证教师乙（虚构）','import_receipt_teacher_b','test-only-not-a-login-secret','teacher');

CREATE TEMP TABLE import_teacher_times AS
SELECT id,updated_at FROM public.users WHERE login_name LIKE 'import_receipt_teacher_%';

INSERT INTO public.question_imports (teacher_id,package_id,content_hash,result_json)
VALUES ('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000010',
 repeat('a',64),'{"questionCount":1,"mediaCount":0,"items":[{"importKey":"fictional-q1","questionId":"30000000-0000-4000-8000-000000000101"}]}');

SELECT pg_temp.import_assert(
 (SELECT count(*)=6 AND bool_and(is_nullable='NO') FROM information_schema.columns
  WHERE table_schema='public' AND table_name='question_imports'),
 'receipt has exactly six non-null columns');
SELECT pg_temp.import_assert(
 NOT EXISTS(SELECT FROM information_schema.columns
  WHERE table_schema='public' AND table_name='question_imports' AND column_name IN ('updated_at','status')),
 'receipt has no mutable timestamp or pending state');
SELECT pg_temp.import_assert(
 (SELECT id IS NOT NULL AND isfinite(created_at) AND created_at <= clock_timestamp()
  FROM public.question_imports WHERE package_id='30000000-0000-4000-8000-000000000010'),
 'database generates receipt identity and finite creation time');
SELECT pg_temp.import_assert(
 (SELECT count(*)=11 FROM information_schema.tables
  WHERE table_schema='public' AND table_type='BASE TABLE'),
 'ten business tables coexist with one import receipt technical table');

SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000010',repeat('b',64),'{"items":[]}')
$q$,'teacher and package pair cannot be inserted twice','23505');
INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
VALUES('30000000-0000-4000-8000-000000000002','30000000-0000-4000-8000-000000000010',repeat('b',64),'{"items":[]}');
SELECT pg_temp.import_assert(
 (SELECT count(*)=2 FROM public.question_imports WHERE package_id='30000000-0000-4000-8000-000000000010'),
 'different teachers have separate package namespaces');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(id,teacher_id,package_id,content_hash,result_json)
 SELECT id,teacher_id,'30000000-0000-4000-8000-000000000011',content_hash,result_json
 FROM public.question_imports WHERE teacher_id='30000000-0000-4000-8000-000000000001'
$q$,'receipt primary key cannot be duplicated','23505');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000099','30000000-0000-4000-8000-000000000011',repeat('b',64),'{"items":[]}')
$q$,'receipt cannot refer to a missing teacher account','23503');
SELECT pg_temp.import_expect_failure($q$
 DELETE FROM public.users WHERE id='30000000-0000-4000-8000-000000000002'
$q$,'receipt preserves its referenced account','23503');

SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('A',64),'{"items":[]}')
$q$,'digest rejects uppercase hexadecimal','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',63),'{"items":[]}')
$q$,'digest rejects shortened values and padding','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('g',64),'{"items":[]}')
$q$,'digest rejects non-hexadecimal values','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',64),'[]')
$q$,'result must be an object','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',64),'{}')
$q$,'result must contain its items mapping','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',64),'{"items":null}')
$q$,'result items cannot be JSON null','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',64),'{"items":{}}')
$q$,'result items must be an array','23514');
SELECT pg_temp.import_expect_failure($q$
 INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json,created_at)
 VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000011',repeat('a',64),'{"items":[]}','infinity')
$q$,'creation time cannot be infinite','23514');

-- 每个字段均实际验证 SQL NULL，不能仅凭字段字典认为已生效。
DO $$
DECLARE column_name text;
BEGIN
  FOREACH column_name IN ARRAY ARRAY['id','teacher_id','package_id','content_hash','result_json','created_at'] LOOP
    PERFORM pg_temp.import_expect_failure(
      format('INSERT INTO public.question_imports(id,teacher_id,package_id,content_hash,result_json,created_at) VALUES(%s,%s,%s,%s,%s,%s)',
       CASE WHEN column_name='id' THEN 'NULL' ELSE '''30000000-0000-4000-8000-000000000020''' END,
       CASE WHEN column_name='teacher_id' THEN 'NULL' ELSE '''30000000-0000-4000-8000-000000000001''' END,
       CASE WHEN column_name='package_id' THEN 'NULL' ELSE '''30000000-0000-4000-8000-000000000020''' END,
       CASE WHEN column_name='content_hash' THEN 'NULL' ELSE 'repeat(''a'',64)' END,
       CASE WHEN column_name='result_json' THEN 'NULL' ELSE '''{"items":[]}''' END,
       CASE WHEN column_name='created_at' THEN 'NULL' ELSE 'now()' END),
      'non-null receipt column: ' || column_name, '23502');
  END LOOP;
END $$;

SELECT pg_temp.import_assert(
 has_table_privilege('qingjuan_app','public.question_imports','SELECT')
 AND has_table_privilege('qingjuan_app','public.question_imports','INSERT')
 AND NOT has_table_privilege('qingjuan_app','public.question_imports','UPDATE')
 AND NOT has_table_privilege('qingjuan_app','public.question_imports','DELETE')
 AND NOT has_table_privilege('qingjuan_app','public.question_imports','TRUNCATE')
 AND NOT has_table_privilege('qingjuan_app','public.question_imports','REFERENCES')
 AND NOT has_table_privilege('qingjuan_app','public.question_imports','TRIGGER'),
 'application receipt privileges are read and append only');

SET ROLE qingjuan_app;
BEGIN;
INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000030',repeat('c',64),'{"questionCount":1,"mediaCount":0,"items":[{"importKey":"fictional-q2","questionId":"30000000-0000-4000-8000-000000000102"}]}');
COMMIT;
SELECT pg_temp.import_assert(
 (SELECT count(*)=1 FROM public.question_imports WHERE package_id='30000000-0000-4000-8000-000000000030'),
 'application can insert and read a committed receipt');
SELECT pg_temp.import_expect_failure($q$
 UPDATE public.question_imports SET content_hash=repeat('d',64)
 WHERE package_id='30000000-0000-4000-8000-000000000030'
$q$,'application cannot update a successful receipt','42501');
SELECT pg_temp.import_expect_failure($q$
 DELETE FROM public.question_imports WHERE package_id='30000000-0000-4000-8000-000000000030'
$q$,'application cannot delete a successful receipt','42501');
SELECT pg_temp.import_expect_failure($q$
 TRUNCATE public.question_imports
$q$,'application cannot truncate receipt history','42501');
SELECT pg_temp.import_expect_failure($q$
 SELECT id FROM public.question_imports FOR UPDATE
$q$,'receipt reads do not require or permit an update lock','42501');
BEGIN;
INSERT INTO public.question_imports(teacher_id,package_id,content_hash,result_json)
VALUES('30000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000031',repeat('d',64),'{"items":[]}');
ROLLBACK;
SELECT pg_temp.import_assert(
 NOT EXISTS(SELECT FROM public.question_imports WHERE package_id='30000000-0000-4000-8000-000000000031'),
 'failed import transaction leaves no successful receipt');
RESET ROLE;

SELECT pg_temp.import_assert(
 (SELECT bool_and(u.updated_at=t.updated_at) FROM public.users u JOIN import_teacher_times t USING(id)),
 'receipt insertion never advances teacher profile timestamps');

SELECT 'PASS ' || count(*) || ' import receipt SQL assertions' FROM import_test_results;
