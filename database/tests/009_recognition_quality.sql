\set ON_ERROR_STOP on
-- Fictional records only; database/manage.py invokes this in a random verification database.
CREATE TEMP TABLE quality_test_results(label text PRIMARY KEY);
CREATE TEMP TABLE quality_test_jobs(kind text PRIMARY KEY,id uuid NOT NULL UNIQUE);
GRANT INSERT ON quality_test_results TO qingjuan_app;
GRANT SELECT ON quality_test_jobs TO qingjuan_app;
CREATE FUNCTION pg_temp.qassert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
  INSERT INTO quality_test_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.qfail(command text,label text,expected_state text DEFAULT '23514') RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text; message text;
BEGIN
  BEGIN EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,message=MESSAGE_TEXT;
    IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %: %',code,label,message; END IF;
    INSERT INTO quality_test_results VALUES(label); RETURN;
  END;
  RAISE EXCEPTION 'Expected failure: %',label;
END $$;
DO $$
DECLARE original public.question_recognition_jobs%ROWTYPE; kind text; new_id uuid;
BEGIN
  SELECT * INTO STRICT original FROM public.question_recognition_jobs ORDER BY id LIMIT 1;
  FOREACH kind IN ARRAY ARRAY['initial','retry_failed','recognize','knowledge','quality'] LOOP
    INSERT INTO public.question_recognition_jobs(teacher_id,request_id,subject,book_id,input_hash,source_files,items,run_kind)
    VALUES(original.teacher_id,gen_random_uuid(),original.subject,original.book_id,repeat('9',64),
      '[{"fileId":"90000000-0000-4000-8000-000000000001","itemKey":"quality-1"}]',
      '[{"itemKey":"quality-1","status":"pending"}]',kind) RETURNING id INTO new_id;
    INSERT INTO quality_test_jobs VALUES(kind,new_id);
  END LOOP;
  INSERT INTO public.question_recognition_jobs(teacher_id,request_id,subject,book_id,input_hash,source_files,items)
  VALUES(original.teacher_id,gen_random_uuid(),original.subject,original.book_id,repeat('8',64),
    '[{"fileId":"90000000-0000-4000-8000-000000000002","itemKey":"default-1"}]',
    '[{"itemKey":"default-1","status":"pending"}]') RETURNING id INTO new_id;
  INSERT INTO quality_test_jobs VALUES('default',new_id);
END $$;
SELECT pg_temp.qassert((SELECT count(*)=5 FROM quality_test_jobs f JOIN public.question_recognition_jobs j ON j.id=f.id WHERE f.kind<>'default' AND j.run_kind=f.kind),'quality plus all four original run kinds accepted');
SELECT pg_temp.qassert((SELECT j.run_kind='initial' FROM quality_test_jobs f JOIN public.question_recognition_jobs j ON j.id=f.id WHERE f.kind='default'),'default run kind remains initial');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET run_kind='unknown' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'unknown run kind remains rejected');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET run_kind='Quality' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality run kind is exact and case sensitive');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET run_kind=NULL WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'run kind remains nonnull','23502');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET teacher_id='00000000-0000-4000-8000-000000000002' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality run cannot reassign teacher ownership');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET request_id=gen_random_uuid() WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality run cannot change request identity');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET source_files='[{}]' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality run cannot replace immutable source input');
SELECT pg_temp.qfail($q$UPDATE public.question_recognition_jobs SET status='verified' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality does not invent a processing state');
SELECT pg_temp.qfail($q$DELETE FROM public.question_recognition_jobs WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'quality task remains retained against administrator deletion');
CREATE TEMP TABLE quality_test_time AS SELECT j.updated_at FROM quality_test_jobs f JOIN public.question_recognition_jobs j ON j.id=f.id WHERE f.kind='quality';
UPDATE public.question_recognition_jobs SET attempt_count=attempt_count+1 WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality');
SELECT pg_temp.qassert((SELECT j.updated_at>t.updated_at FROM quality_test_jobs f JOIN public.question_recognition_jobs j ON j.id=f.id CROSS JOIN quality_test_time t WHERE f.kind='quality'),'quality task retains strictly increasing write timestamp');
SET ROLE qingjuan_app;
SELECT pg_temp.qassert(has_table_privilege(current_user,'public.question_recognition_jobs','SELECT') AND has_table_privilege(current_user,'public.question_recognition_jobs','INSERT') AND has_table_privilege(current_user,'public.question_recognition_jobs','UPDATE') AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','DELETE') AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','TRUNCATE'),'application task permissions unchanged');
UPDATE public.question_recognition_jobs SET run_kind='quality' WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='recognize');
SELECT pg_temp.qassert((SELECT j.run_kind='quality' FROM quality_test_jobs f JOIN public.question_recognition_jobs j ON j.id=f.id WHERE f.kind='recognize'),'application can persist an authorized quality run');
SELECT pg_temp.qfail($q$DELETE FROM public.question_recognition_jobs WHERE id=(SELECT id FROM quality_test_jobs WHERE kind='quality')$q$,'application cannot delete quality task','42501');
RESET ROLE;
SELECT 'PASS recognition quality migration: '||count(*)||' checks' FROM quality_test_results;
