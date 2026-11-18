\set ON_ERROR_STOP on
-- manage.py runs the preparation branch on 005, then this file again on 006.
-- All identities below are fictional and only exist in qingjuan_verify_* databases.
CREATE TEMP TABLE attempt_test_results(label text PRIMARY KEY);
CREATE FUNCTION pg_temp.aid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
  SELECT ('60000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid;
$$;
CREATE FUNCTION pg_temp.aassert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
  INSERT INTO attempt_test_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.afail(command text,label text,expected_state text DEFAULT '23514')
RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text; message text;
BEGIN
  BEGIN EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,message=MESSAGE_TEXT;
    IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %: %',code,label,message; END IF;
    INSERT INTO attempt_test_results VALUES(label); RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;
CREATE FUNCTION pg_temp.anew(n integer,closing timestamptz DEFAULT NULL,
  minutes integer DEFAULT NULL,opening timestamptz DEFAULT NULL) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO public.tasks(id,paper_id,title,published_by,published_at,opens_at,closes_at,time_limit_minutes)
  VALUES(pg_temp.aid(n),pg_temp.aid(4),'虚构学生任务'||n,pg_temp.aid(1),
    '2031-01-01T00:00:00Z',opening,closing,minutes);
  INSERT INTO public.task_students(id,task_id,student_id,student_name_snapshot,student_number_snapshot,
    class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
  VALUES(pg_temp.aid(n+1),pg_temp.aid(n),pg_temp.aid(2),'计时验证学生（虚构）','ATTEMPT001',
    pg_temp.aid(3),'计时验证班','2030-2031',5);
END $$;

\if :{?student_attempts_prepare}
INSERT INTO public.users(id,name,login_name,password_hash,role,identity_number) VALUES
 (pg_temp.aid(1),'计时验证教师（虚构）','attempt_teacher','test-only-not-a-login-secret','teacher',NULL),
 (pg_temp.aid(2),'计时验证学生（虚构）','attempt_student','test-only-not-a-login-secret','student','ATTEMPT001');
INSERT INTO public.classes(id,name,school_year,grade_level,class_number,managed_by)
VALUES(pg_temp.aid(3),'计时验证班','2030-2031',5,1,pg_temp.aid(1));
INSERT INTO public.papers(id,title,subject,created_by)
VALUES(pg_temp.aid(4),'计时验证卷','科学',pg_temp.aid(1));
INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot)
VALUES(pg_temp.aid(5),pg_temp.aid(4),1,5,
 '{"question_type":"essay","subject":"科学","stem":[{"type":"text","text":"说明虚构实验方法"}],
 "options":[],"blank_count":0,"reference_answer":"虚构参考答案","rubric":"满分5分","knowledge_tags":[]}');
UPDATE public.papers SET status='locked' WHERE id=pg_temp.aid(4);
SELECT pg_temp.anew(100);
SELECT pg_temp.anew(200,'2031-01-01T00:10:00Z');
SELECT pg_temp.anew(300,NULL,10);
SELECT pg_temp.anew(400,'2031-01-01T00:10:00Z',10);
SELECT pg_temp.anew(500,'2031-01-01T00:10:00Z',5);
SELECT pg_temp.anew(600,'2031-01-01T00:10:00Z');
SELECT pg_temp.anew(700,'2031-01-01T00:10:00Z',5);
SELECT pg_temp.anew(800,NULL,NULL,'2031-01-01T00:01:00Z');
SELECT pg_temp.anew(900,NULL,5);
SELECT pg_temp.anew(1000);
UPDATE public.task_students SET status='draft',started_at='2031-01-01T00:02:00Z',
  saved_at='2031-01-01T00:03:00Z'
WHERE task_id BETWEEN pg_temp.aid(100) AND pg_temp.aid(1000) AND task_id<>pg_temp.aid(900);
INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
SELECT id,pg_temp.aid(5),'"升级前保存的答案"'::jsonb FROM public.task_students
WHERE task_id BETWEEN pg_temp.aid(100) AND pg_temp.aid(1000) AND status='draft';
UPDATE public.task_students SET status='submitted',submitted_at='2031-01-01T00:04:00Z'
WHERE task_id IN (pg_temp.aid(700),pg_temp.aid(1000));
UPDATE public.tasks SET status='closed',closed_at='2031-01-01T00:05:00Z' WHERE id=pg_temp.aid(600);
SELECT 'Prepared legacy student attempt fixtures on 005';
\else
SELECT pg_temp.aassert((SELECT count(*)=13 FROM information_schema.tables
 WHERE table_schema='public' AND table_type='BASE TABLE'),'006 adds no business table');
SELECT pg_temp.aassert((SELECT data_type='timestamp with time zone' FROM information_schema.columns
 WHERE table_schema='public' AND table_name='task_students' AND column_name='effective_deadline_at'),
 'effective deadline uses timestamptz');
SELECT pg_temp.aassert((SELECT data_type='text' FROM information_schema.columns
 WHERE table_schema='public' AND table_name='task_students' AND column_name='submission_source'),
 'submission source uses text');
SELECT pg_temp.aassert((SELECT effective_deadline_at='2031-01-01T00:10:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(201)),'legacy common deadline initialized');
SELECT pg_temp.aassert((SELECT effective_deadline_at='2031-01-01T00:12:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(301)),'legacy personal deadline initialized');
SELECT pg_temp.aassert((SELECT effective_deadline_at='2031-01-01T00:10:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(401)),'legacy common deadline wins when earlier');
SELECT pg_temp.aassert((SELECT effective_deadline_at='2031-01-01T00:07:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(501)),'legacy personal deadline wins when earlier');
SELECT pg_temp.aassert((SELECT status='draft' AND effective_deadline_at='2031-01-01T00:10:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(601)),'legacy closed draft is initialized but not submitted');
SELECT pg_temp.aassert((SELECT bool_and(effective_deadline_at IS NULL AND submission_source IS NULL)
 FROM task_students WHERE id IN(pg_temp.aid(101),pg_temp.aid(701),pg_temp.aid(801),
   pg_temp.aid(901),pg_temp.aid(1001))),'manual unstarted and legacy submitted metadata remains null');
SELECT pg_temp.aassert((SELECT count(*)=2 FROM task_students WHERE id IN(pg_temp.aid(701),pg_temp.aid(1001))
 AND status='submitted' AND submitted_at='2031-01-01T00:04:00Z'::timestamptz),
 'historic actual submission times and unknown sources preserved');
SELECT pg_temp.aassert((SELECT count(*)=1 FROM pg_indexes WHERE schemaname='public'
 AND tablename='task_students' AND indexname='task_students_due_idx'
 AND indexdef LIKE '%effective_deadline_at%' AND indexdef LIKE '%draft%'),
 'due scan has a partial deadline index');
SELECT pg_temp.aassert(has_column_privilege('qingjuan_app','public.task_students','effective_deadline_at','SELECT')
 AND has_column_privilege('qingjuan_app','public.task_students','submission_source','UPDATE')
 AND NOT has_table_privilege('qingjuan_app','public.task_students','TRUNCATE'),
 'new columns use existing restricted application privileges');
SELECT pg_temp.aassert((SELECT count(*)=2 FROM pg_trigger WHERE tgrelid='public.task_students'::regclass
 AND tgname IN('task_students_guard','z_touch') AND tgenabled='O'),
 'both recipient guards reenabled after controlled backfill');

CREATE FUNCTION pg_temp.astart(n integer,start_time timestamptz,deadline timestamptz DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 UPDATE task_students SET status='draft',started_at=start_time,effective_deadline_at=deadline
 WHERE id=pg_temp.aid(n+1);
END $$;
CREATE FUNCTION pg_temp.aanswer(n integer) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO answer_records(task_student_id,paper_item_id,answer_content)
 VALUES(pg_temp.aid(n+1),pg_temp.aid(5),'""');
END $$;

SELECT pg_temp.anew(2000);
SELECT pg_temp.astart(2000,'2031-01-01T00:02:00Z');
SELECT pg_temp.aassert((SELECT status='draft' AND effective_deadline_at IS NULL
 FROM task_students WHERE id=pg_temp.aid(2001)),'untimed first start retains null deadline');
SELECT pg_temp.anew(2010,'2031-01-01T00:10:00Z',5);
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:02:00Z')$q$,
 'timed start must supply deadline');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:02:00Z','2031-01-01T00:08:00Z')$q$,
 'timed start cannot extend deadline');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:02:00Z','2031-01-01T00:06:00Z')$q$,
 'timed start cannot invent earlier deadline');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:02:00Z','infinity')$q$,
 'infinite deadline rejected');
SELECT pg_temp.afail($q$UPDATE task_students SET effective_deadline_at='2031-01-01T00:07:00Z'
 WHERE id=pg_temp.aid(2011)$q$,'deadline cannot be assigned before start');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:10:00Z','2031-01-01T00:10:00Z')$q$,
 'starting exactly at common cutoff rejected');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2010,'2031-01-01T00:11:00Z','2031-01-01T00:10:00Z')$q$,
 'starting after common cutoff rejected');
SELECT pg_temp.astart(2010,'2031-01-01T00:02:00Z','2031-01-01T00:07:00Z');
SELECT pg_temp.aassert((SELECT effective_deadline_at='2031-01-01T00:07:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(2011)),'first start records earlier personal deadline');
CREATE TEMP TABLE attempt_token_before AS SELECT * FROM task_students WHERE id=pg_temp.aid(2011);
SELECT pg_temp.afail($q$UPDATE task_students SET effective_deadline_at=NULL WHERE id=pg_temp.aid(2011)$q$,
 'fixed deadline cannot be removed');
SELECT pg_temp.afail($q$UPDATE task_students SET effective_deadline_at=effective_deadline_at+interval '1 minute'
 WHERE id=pg_temp.aid(2011)$q$,'fixed deadline cannot change on refresh');
SELECT pg_temp.afail($q$UPDATE task_students SET started_at=started_at+interval '1 minute'
 WHERE id=pg_temp.aid(2011)$q$,'start time remains immutable');
SELECT pg_temp.afail($q$UPDATE task_students SET submission_source='student' WHERE id=pg_temp.aid(2011)$q$,
 'submission source cannot be assigned to a draft');
SELECT pg_temp.afail($q$UPDATE task_students SET student_name_snapshot='改写姓名' WHERE id=pg_temp.aid(2011)$q$,
 'new metadata does not weaken published identity snapshots');
SELECT pg_temp.aassert((SELECT to_jsonb(s)=to_jsonb(b) FROM task_students s
 JOIN attempt_token_before b USING(id)),'rejected edits preserve all fields and update token');

SELECT pg_temp.anew(2020,NULL,2147483647);
SELECT pg_temp.astart(2020,'2031-01-01T00:02:00Z',
 '2031-01-01T00:02:00Z'::timestamptz+make_interval(mins=>2147483647));
SELECT pg_temp.aassert((SELECT isfinite(effective_deadline_at) FROM task_students
 WHERE id=pg_temp.aid(2021)),'maximum int32 duration remains supported');
SELECT pg_temp.anew(2030,NULL,NULL,'2031-01-01T00:05:00Z');
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2030,'2031-01-01T00:04:59.999999Z')$q$,
 'start cannot precede planned opening');
SELECT pg_temp.anew(2040);
SELECT pg_temp.afail($q$SELECT pg_temp.astart(2040,'2030-12-31T23:59:59Z')$q$,
 'start cannot precede actual publication');

SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:04:00Z',
 submission_source='student' WHERE id=pg_temp.aid(2011)$q$,'submission still requires every answer including blank');
SELECT pg_temp.aanswer(2010);
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:04:00Z'
 WHERE id=pg_temp.aid(2011)$q$,'new submissions cannot use unknown historical source');
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:04:00Z',
 submission_source='teacher' WHERE id=pg_temp.aid(2011)$q$,'submission source is restricted');
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:07:00Z',
 submission_source='student' WHERE id=pg_temp.aid(2011)$q$,'manual submission exactly at cutoff rejected');
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:06:59.999999Z',
 submission_source='timeout' WHERE id=pg_temp.aid(2011)$q$,'timeout submission before cutoff rejected');
UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:06:59.999999Z',
 submission_source='student' WHERE id=pg_temp.aid(2011);
SELECT pg_temp.aassert((SELECT submission_source='student' AND
 submitted_at='2031-01-01T00:06:59.999999Z'::timestamptz FROM task_students WHERE id=pg_temp.aid(2011)),
 'manual submission retains actual time immediately before deadline');
SELECT pg_temp.afail($q$UPDATE task_students SET submission_source='timeout' WHERE id=pg_temp.aid(2011)$q$,
 'submitted source cannot change');
SELECT pg_temp.afail($q$UPDATE task_students SET submitted_at='2031-01-01T00:08:00Z'
 WHERE id=pg_temp.aid(2011)$q$,'submission time cannot change on retry');
SELECT pg_temp.afail($q$UPDATE answer_records SET answer_content='"迟到修改"',version=version+1
 WHERE task_student_id=pg_temp.aid(2011)$q$,'submitted answer remains read only');

SELECT pg_temp.anew(2050,'2031-01-01T00:10:00Z',5);
SELECT pg_temp.astart(2050,'2031-01-01T00:02:00Z','2031-01-01T00:07:00Z');
SELECT pg_temp.aanswer(2050);
UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:15:00Z',
 submission_source='timeout' WHERE id=pg_temp.aid(2051);
SELECT pg_temp.aassert((SELECT submission_source='timeout' AND
 submitted_at='2031-01-01T00:15:00Z'::timestamptz AND
 effective_deadline_at='2031-01-01T00:07:00Z'::timestamptz
 FROM task_students WHERE id=pg_temp.aid(2051)),
 'timeout records actual processing time without rewriting deadline');
UPDATE answer_records SET score=0,comment='已确认零分',graded_by=pg_temp.aid(1),
 graded_at='2031-01-01T00:16:00Z',grading_source='teacher',version=version+1
 WHERE task_student_id=pg_temp.aid(2051);
SELECT pg_temp.aassert((SELECT score=0 AND version=2 FROM answer_records
 WHERE task_student_id=pg_temp.aid(2051)),'submitted timeout answers remain gradable');
SELECT pg_temp.aanswer(2000);
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:15:00Z',
 submission_source='timeout' WHERE id=pg_temp.aid(2001)$q$,'untimed attempt cannot time out');
UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:15:00Z',
 submission_source='student' WHERE id=pg_temp.aid(2001);
SELECT pg_temp.aassert((SELECT submission_source='student' AND effective_deadline_at IS NULL
 FROM task_students WHERE id=pg_temp.aid(2001)),'untimed manual submission remains supported');

SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:15:00Z',
 submission_source='timeout' WHERE id=pg_temp.aid(601)$q$,'closed legacy draft cannot be retroactively submitted');
SELECT pg_temp.anew(2060,'2031-01-01T00:10:00Z',5);
SELECT pg_temp.astart(2060,'2031-01-01T00:02:00Z','2031-01-01T00:07:00Z');
SELECT pg_temp.aanswer(2060);
UPDATE tasks SET status='closed',closed_at='2031-01-01T00:05:00Z' WHERE id=pg_temp.aid(2060);
SELECT pg_temp.afail($q$UPDATE task_students SET status='submitted',submitted_at='2031-01-01T00:15:00Z',
 submission_source='timeout' WHERE id=pg_temp.aid(2061)$q$,'early manual close preserves draft even after natural deadline');
SELECT pg_temp.afail($q$INSERT INTO answer_records(task_student_id,paper_item_id,answer_content)
 VALUES(pg_temp.aid(901),pg_temp.aid(5),'""')$q$,'unstarted recipient does not become a zero score submission');
SELECT pg_temp.afail($q$UPDATE task_students SET submission_source='student' WHERE id=pg_temp.aid(701)$q$,
 'historic submitted unknown source stays immutable');
SELECT 'PASS '||count(*)||' student attempt SQL assertions' FROM attempt_test_results;
\endif
