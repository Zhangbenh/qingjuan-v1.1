\set ON_ERROR_STOP on

-- Only manage.py's random verification database contains these synthetic records.
CREATE TEMP TABLE timing_test_results(label text PRIMARY KEY);
CREATE FUNCTION pg_temp.timing_assert(condition boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %', label; END IF;
  INSERT INTO timing_test_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.timing_failure(command text, label text, expected_state text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE failure_code text;
BEGIN
  BEGIN
    EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS failure_code=RETURNED_SQLSTATE;
    IF failure_code<>expected_state THEN
      RAISE EXCEPTION 'Unexpected failure [%] for %',failure_code,label;
    END IF;
    INSERT INTO timing_test_results VALUES(label);
    RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;

SELECT pg_temp.timing_assert(
 (SELECT count(*)=3 AND bool_and(is_nullable='YES') FROM information_schema.columns
  WHERE table_schema='public' AND table_name='tasks'
   AND column_name IN ('opens_at','closes_at','time_limit_minutes')),
 'three timing columns are nullable');
SELECT pg_temp.timing_assert(
 (SELECT count(*)=2 FROM information_schema.columns WHERE table_schema='public' AND table_name='tasks'
  AND column_name IN ('opens_at','closes_at') AND data_type='timestamp with time zone')
 AND (SELECT data_type='integer' FROM information_schema.columns WHERE table_schema='public'
  AND table_name='tasks' AND column_name='time_limit_minutes'),
 'instants use timezone-aware timestamps and duration uses int32');
SELECT pg_temp.timing_assert(
 NOT EXISTS(SELECT FROM public.tasks WHERE opens_at IS NOT NULL OR closes_at IS NOT NULL OR time_limit_minutes IS NOT NULL),
 'pre-existing test publications remain manual with all timing null');
SELECT pg_temp.timing_assert(
 (SELECT count(*)=11 FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'),
 'timing adds no business or worker table');

INSERT INTO public.users(id,name,login_name,password_hash,role)
VALUES('40000000-0000-4000-8000-000000000001','时限验证教师（虚构）','timing_teacher','test-only-not-a-login-secret','teacher');
INSERT INTO public.papers(id,title,subject,created_by)
VALUES('40000000-0000-4000-8000-000000000002','时限验证卷','科学','40000000-0000-4000-8000-000000000001');
INSERT INTO public.paper_items(paper_id,sort_order,score,question_snapshot)
SELECT '40000000-0000-4000-8000-000000000002',1,5,question_snapshot FROM public.paper_items LIMIT 1;
UPDATE public.papers SET status='locked' WHERE id='40000000-0000-4000-8000-000000000002';

CREATE FUNCTION pg_temp.timing_insert(extra_columns text, extra_values text) RETURNS text
LANGUAGE sql AS $$
 SELECT 'INSERT INTO public.tasks(paper_id,title,published_by,published_at' || extra_columns || ') VALUES('
 || '''40000000-0000-4000-8000-000000000002'',''时限虚构任务'',''40000000-0000-4000-8000-000000000001'',''2030-01-01T00:00:00Z'''
 || extra_values || ')';
$$;

-- Each NULL combination remains independently useful; no default deadlines are inferred.
DO $$
DECLARE columns text; values text;
BEGIN
 FOR columns,values IN VALUES
  ('',''),
  (',opens_at',',''2029-12-31T23:00:00Z'''),
  (',opens_at',',''2030-01-02T00:00:00Z'''),
  (',closes_at',',''2030-01-02T00:00:00Z'''),
  (',time_limit_minutes',',1'),
  (',time_limit_minutes',',2147483647'),
  (',opens_at,closes_at,time_limit_minutes',',''2030-01-01T08:00:00+08:00'',''2030-01-02T08:00:00+08:00'',30')
 LOOP
  EXECUTE pg_temp.timing_insert(columns,values);
 END LOOP;
END $$;
SELECT pg_temp.timing_assert(
 (SELECT count(*)=7 FROM public.tasks WHERE published_by='40000000-0000-4000-8000-000000000001'),
 'all independent null combinations and int32 maximum are accepted');
SELECT pg_temp.timing_assert(
 (SELECT opens_at='2030-01-01T00:00:00Z'::timestamptz AND closes_at='2030-01-02T00:00:00Z'::timestamptz
  FROM public.tasks WHERE published_by='40000000-0000-4000-8000-000000000001' AND time_limit_minutes=30),
 'different UTC offsets persist as the same instants');

SELECT pg_temp.timing_failure(pg_temp.timing_insert(',closes_at',',''2030-01-01T00:00:00Z'''),
 'deadline must follow publication exactly at boundary','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',closes_at',',''2029-12-31T23:59:59.999999Z'''),
 'deadline cannot precede publication','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',opens_at,closes_at',',''2030-01-02'',''2030-01-02'''),
 'equal planned open and close are rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',opens_at,closes_at',',''2030-01-03'',''2030-01-02'''),
 'reversed planned window is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',opens_at',',''infinity'''),
 'infinite opening is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',opens_at',',''-infinity'''),
 'negative infinite opening is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',closes_at',',''infinity'''),
 'infinite deadline is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',time_limit_minutes',',0'),
 'zero duration is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',time_limit_minutes',',-1'),
 'negative duration is rejected','23514');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',time_limit_minutes',',2147483648'),
 'overflow beyond int32 is rejected','22003');
SELECT pg_temp.timing_failure(pg_temp.timing_insert(',time_limit_minutes',',''NaN'''),
 'NaN duration is rejected','22P02');

CREATE TEMP TABLE timing_before AS
SELECT id,opens_at,closes_at,time_limit_minutes,created_at,updated_at FROM public.tasks
WHERE published_by='40000000-0000-4000-8000-000000000001';
SELECT pg_temp.timing_failure($q$
 UPDATE public.tasks SET opens_at='2030-01-04' WHERE published_by='40000000-0000-4000-8000-000000000001'
$q$,'opening cannot change after publication','23514');
SELECT pg_temp.timing_failure($q$
 UPDATE public.tasks SET closes_at='2030-01-05' WHERE published_by='40000000-0000-4000-8000-000000000001'
$q$,'deadline cannot change after publication','23514');
SELECT pg_temp.timing_failure($q$
 UPDATE public.tasks SET time_limit_minutes=2 WHERE published_by='40000000-0000-4000-8000-000000000001'
$q$,'duration cannot change after publication','23514');
SELECT pg_temp.timing_failure($q$
 UPDATE public.tasks SET opens_at=NULL,closes_at=NULL,time_limit_minutes=NULL
 WHERE published_by='40000000-0000-4000-8000-000000000001' AND time_limit_minutes=30
$q$,'timed publication cannot be converted to legacy manual timing','23514');
SELECT pg_temp.timing_assert(
 NOT EXISTS(SELECT FROM timing_before b JOIN public.tasks t USING(id)
  WHERE (b.opens_at,b.closes_at,b.time_limit_minutes,b.created_at,b.updated_at)
   IS DISTINCT FROM (t.opens_at,t.closes_at,t.time_limit_minutes,t.created_at,t.updated_at)),
 'failed timing changes preserve fields and timestamps atomically');

UPDATE public.tasks SET status='closed',closed_at='2030-01-01T00:00:01Z'
WHERE published_by='40000000-0000-4000-8000-000000000001';
SELECT pg_temp.timing_assert(
 NOT EXISTS(SELECT FROM timing_before b JOIN public.tasks t USING(id)
  WHERE (b.opens_at,b.closes_at,b.time_limit_minutes,b.created_at)
   IS DISTINCT FROM (t.opens_at,t.closes_at,t.time_limit_minutes,t.created_at)),
 'manual close preserves planned timing even before opening');
SELECT pg_temp.timing_failure($q$
 UPDATE public.tasks SET status='open',closed_at=NULL
 WHERE published_by='40000000-0000-4000-8000-000000000001'
$q$,'timed closed tasks cannot reopen','23514');
SELECT pg_temp.timing_failure($q$
 DELETE FROM public.tasks WHERE published_by='40000000-0000-4000-8000-000000000001'
$q$,'timing does not weaken publication deletion guard','23514');

SELECT 'PASS ' || count(*) || ' task timing SQL assertions' FROM timing_test_results;
