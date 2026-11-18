\set ON_ERROR_STOP on
-- 固定虚构数据，只由管理命令在独立随机验证库执行。
CREATE TEMP TABLE draft_test_results(label text PRIMARY KEY);
GRANT INSERT ON draft_test_results TO qingjuan_app;
CREATE FUNCTION pg_temp.rid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
  SELECT ('70000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid;
$$;
CREATE FUNCTION pg_temp.rassert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
  INSERT INTO draft_test_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.rfail(command text,label text,expected_state text DEFAULT '23514') RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text; message text;
BEGIN
  BEGIN EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,message=MESSAGE_TEXT;
    IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %: %',code,label,message; END IF;
    INSERT INTO draft_test_results VALUES(label); RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;

CREATE TEMP TABLE legacy_question_confirmation AS SELECT id,updated_at FROM public.questions;
SELECT pg_temp.rassert(NOT EXISTS(SELECT FROM questions WHERE recognition_job_id IS NOT NULL OR source_item_key IS NOT NULL OR confirmed_by IS NOT NULL OR confirmed_at IS NOT NULL),'old questions have no fabricated source or confirmation');
SELECT pg_temp.rassert((SELECT count(*)=14 FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'),'fourteen public tables after task addition');
SELECT pg_temp.rassert(NOT public.qj_question_valid('{"question_type":null,"subject":"科学","stem":[],"options":[],"blank_count":null,"reference_answer":null,"rubric":"","knowledge_tags":[]}')
 AND public.qj_draft_question_valid('{"question_type":null,"subject":"科学","stem":[],"options":[],"blank_count":null,"reference_answer":null,"rubric":"","knowledge_tags":[]}'),'complete snapshot validator is strict while draft validator allows unknown values');

INSERT INTO question_recognition_jobs(id,teacher_id,request_id,subject,book_id,input_hash,source_files,items)
VALUES(pg_temp.rid(10),'00000000-0000-4000-8000-000000000001',pg_temp.rid(11),'科学','50000000-0000-4000-8000-000000000010',repeat('a',64),
 '[{"fileId":"70000000-0000-4000-8000-000000000012","itemKey":"source-1"}]','[{"itemKey":"source-1","status":"pending"}]');
SELECT pg_temp.rassert((SELECT status='queued' AND run_kind='initial' AND attempt_count=0 AND run_id IS NOT NULL FROM question_recognition_jobs WHERE id=pg_temp.rid(10)),'recognition task defaults are ready for bounded processing');
SELECT pg_temp.rfail($q$INSERT INTO question_recognition_jobs(teacher_id,request_id,subject,book_id,input_hash,source_files,items) SELECT teacher_id,request_id,subject,book_id,input_hash,source_files,items FROM question_recognition_jobs WHERE id=pg_temp.rid(10)$q$,'same teacher request identity is unique','23505');
SELECT pg_temp.rfail($q$INSERT INTO question_recognition_jobs(teacher_id,request_id,subject,book_id,input_hash,source_files,items) SELECT teacher_id,pg_temp.rid(13),subject,'50000000-0000-4000-8000-000000000012',input_hash,source_files,items FROM question_recognition_jobs WHERE id=pg_temp.rid(10)$q$,'recognition must select a book not a lesson');
SELECT pg_temp.rfail($q$INSERT INTO question_recognition_jobs(teacher_id,request_id,subject,book_id,input_hash,source_files,items) SELECT teacher_id,pg_temp.rid(13),'数学',book_id,input_hash,source_files,items FROM question_recognition_jobs WHERE id=pg_temp.rid(10)$q$,'recognition book subject is enforced');
SELECT pg_temp.rfail($q$UPDATE question_recognition_jobs SET request_id=pg_temp.rid(99) WHERE id=pg_temp.rid(10)$q$,'recognition request identity immutable');
SELECT pg_temp.rfail($q$UPDATE question_recognition_jobs SET source_files='[{}]' WHERE id=pg_temp.rid(10)$q$,'recognition source metadata immutable');
SELECT pg_temp.rfail($q$UPDATE question_recognition_jobs SET source_files='[]' WHERE id=pg_temp.rid(10)$q$,'empty source set rejected');
SELECT pg_temp.rfail($q$UPDATE question_recognition_jobs SET status='imported' WHERE id=pg_temp.rid(10)$q$,'recognition uses processing states only');
CREATE TEMP TABLE recognition_time AS SELECT updated_at FROM question_recognition_jobs WHERE id=pg_temp.rid(10);
UPDATE question_recognition_jobs SET status='running',attempt_count=attempt_count+1 WHERE id=pg_temp.rid(10);
SELECT pg_temp.rassert((SELECT j.updated_at>t.updated_at FROM question_recognition_jobs j CROSS JOIN recognition_time t WHERE id=pg_temp.rid(10)),'recognition edit time advances strictly');

INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status,recognition_job_id,source_item_key)
VALUES(pg_temp.rid(100),NULL,'科学','[]','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft',pg_temp.rid(10),'source-1');
SELECT pg_temp.rassert((SELECT question_type IS NULL AND reference_answer IS NULL AND default_score IS NULL AND blank_count IS NULL AND status='draft' FROM questions WHERE id=pg_temp.rid(100)),'draft preserves actual unknown fields without fake defaults');
SELECT pg_temp.rassert(NOT EXISTS(SELECT FROM question_knowledge_links WHERE question_id=pg_temp.rid(100)),'draft can have zero knowledge points');
SELECT pg_temp.rfail($q$INSERT INTO questions(question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status,recognition_job_id,source_item_key) SELECT question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status,recognition_job_id,source_item_key FROM questions WHERE id=pg_temp.rid(100)$q$,'recognition source cannot create a second question','23505');
SELECT pg_temp.rfail($q$INSERT INTO questions(question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status,recognition_job_id,source_item_key) VALUES(NULL,'科学','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000002','draft',pg_temp.rid(10),'source-2')$q$,'recognition source belongs to same teacher','23503');
SELECT pg_temp.rfail($q$UPDATE questions SET status='archived' WHERE id=pg_temp.rid(100)$q$,'draft cannot bypass confirmation via archive');
SELECT pg_temp.rfail($q$UPDATE questions SET status='active' WHERE id=pg_temp.rid(100)$q$,'incomplete draft cannot activate');
SELECT pg_temp.rfail($q$UPDATE questions SET recognition_job_id=NULL,source_item_key=NULL WHERE id=pg_temp.rid(100)$q$,'question recognition source immutable');
SELECT pg_temp.rfail($q$UPDATE questions SET created_by='00000000-0000-4000-8000-000000000002' WHERE id=pg_temp.rid(100)$q$,'question creator immutable');
SELECT pg_temp.rfail($q$UPDATE questions SET confirmed_by=created_by,confirmed_at=clock_timestamp() WHERE id=pg_temp.rid(100)$q$,'draft confirmation cannot be forged');
SELECT pg_temp.rfail($q$UPDATE questions SET question_type='unknown' WHERE id=pg_temp.rid(100)$q$,'unknown type uses null not invented enum');
SELECT pg_temp.rfail($q$UPDATE questions SET default_score=0 WHERE id=pg_temp.rid(100)$q$,'draft supplied score must remain positive');
SELECT pg_temp.rfail($q$UPDATE questions SET default_score='NaN' WHERE id=pg_temp.rid(100)$q$,'draft score cannot be non-finite');
SELECT pg_temp.rfail($q$UPDATE questions SET blank_count=-1 WHERE id=pg_temp.rid(100)$q$,'draft blank count cannot be negative');
SELECT pg_temp.rfail($q$UPDATE questions SET stem='{}' WHERE id=pg_temp.rid(100)$q$,'draft blocks remain arrays');
SELECT pg_temp.rfail($q$UPDATE questions SET options='[{"id":"A","content":[]},{"id":"A","content":[]}]' WHERE id=pg_temp.rid(100)$q$,'draft option identifiers unique');
SELECT pg_temp.rfail($q$UPDATE questions SET stem='[{"type":"html","text":"<b>wrong</b>"}]' WHERE id=pg_temp.rid(100)$q$,'draft accepts plain content blocks only');
SELECT pg_temp.rfail($q$UPDATE questions SET stem='[{"type":"image","media_id":"not-a-uuid"}]' WHERE id=pg_temp.rid(100)$q$,'draft media identifier is strict');
SELECT pg_temp.rfail($q$UPDATE questions SET stem='[{"type":"image","media_id":"70000000-0000-4000-8000-000000000999"}]' WHERE id=pg_temp.rid(100)$q$,'draft cannot reference missing media','23503');
SELECT pg_temp.rfail($q$UPDATE questions SET reference_answer='true'::jsonb WHERE id=pg_temp.rid(100)$q$,'unknown answer cannot be arbitrary JSON boolean');
SELECT pg_temp.rfail($q$INSERT INTO questions(question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status,source_item_key) VALUES(NULL,'科学','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft','orphan-key')$q$,'recognition source columns must be paired');
SELECT pg_temp.rfail($q$INSERT INTO questions(question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status,confirmed_by,confirmed_at) VALUES(NULL,'科学','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft','00000000-0000-4000-8000-000000000001',clock_timestamp())$q$,'new question cannot fabricate confirmation history');
SELECT pg_temp.rfail($q$INSERT INTO questions(id,question_type,subject,stem,blank_count,reference_answer,default_score,created_by,status) VALUES(pg_temp.rid(102),NULL,'科学','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft'); INSERT INTO question_knowledge_links(question_id,point_id,created_by) SELECT pg_temp.rid(102),id,'00000000-0000-4000-8000-000000000001' FROM knowledge_nodes WHERE id BETWEEN '50000000-0000-4000-8000-000000000100' AND '50000000-0000-4000-8000-000000000120'; SET CONSTRAINTS ALL IMMEDIATE$q$,'draft cannot exceed twenty selected knowledge points');
INSERT INTO papers(id,title,subject,created_by) VALUES(pg_temp.rid(50),'草稿来源保护验证卷','科学','00000000-0000-4000-8000-000000000001');
SELECT pg_temp.rfail($q$INSERT INTO paper_items(paper_id,source_question_id,sort_order,score,question_snapshot) VALUES(pg_temp.rid(50),pg_temp.rid(100),1,2,'{"question_type":"essay","subject":"科学","stem":[{"type":"text","text":"完整但未确认的来源"}],"options":[],"blank_count":0,"reference_answer":"答案","rubric":"","knowledge_tags":[]}')$q$,'draft cannot be a paper source even with a complete client snapshot');
SELECT pg_temp.rfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.rid(100),'50000000-0000-4000-8000-000000000012','00000000-0000-4000-8000-000000000001')$q$,'draft cannot select a non-point knowledge node');
SELECT pg_temp.rfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.rid(100),'50000000-0000-4000-8000-000000000200','00000000-0000-4000-8000-000000000001')$q$,'draft cannot select another subject');
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
VALUES(pg_temp.rid(100),'50000000-0000-4000-8000-000000000100','00000000-0000-4000-8000-000000000001');
UPDATE questions SET question_type='essay',stem='[{"type":"text","text":"虚构可确认草稿"}]',blank_count=0,reference_answer='"参考答案"',default_score=2 WHERE id=pg_temp.rid(100);
UPDATE knowledge_nodes SET status='inactive' WHERE id='50000000-0000-4000-8000-000000000012';
SELECT pg_temp.rfail($q$UPDATE questions SET status='active' WHERE id=pg_temp.rid(100)$q$,'draft activation rechecks already associated inactive ancestors');
UPDATE knowledge_nodes SET status='active' WHERE id='50000000-0000-4000-8000-000000000012';
UPDATE questions SET status='active' WHERE id=pg_temp.rid(100);
SELECT pg_temp.rassert((SELECT status='active' AND confirmed_by=created_by AND confirmed_at IS NOT NULL FROM questions WHERE id=pg_temp.rid(100)),'activation preserves id and establishes server confirmation');
CREATE TEMP TABLE confirmation_time AS SELECT confirmed_at FROM questions WHERE id=pg_temp.rid(100);
SELECT pg_temp.rfail($q$UPDATE questions SET status='draft' WHERE id=pg_temp.rid(100)$q$,'active cannot downgrade to incomplete draft');
SELECT pg_temp.rfail($q$UPDATE questions SET reference_answer=NULL WHERE id=pg_temp.rid(100)$q$,'active full answer rule remains enforced');
SELECT pg_temp.rfail($q$DELETE FROM questions WHERE id=pg_temp.rid(100)$q$,'active physical deletion is rejected');
UPDATE questions SET status='archived' WHERE id=pg_temp.rid(100);
UPDATE knowledge_nodes SET status='inactive' WHERE id='50000000-0000-4000-8000-000000000012';
UPDATE questions SET status='active' WHERE id=pg_temp.rid(100);
SELECT pg_temp.rassert((SELECT q.confirmed_at=t.confirmed_at FROM questions q CROSS JOIN confirmation_time t WHERE q.id=pg_temp.rid(100)),'historical restore preserves confirmation and inactive links');
UPDATE knowledge_nodes SET status='active' WHERE id='50000000-0000-4000-8000-000000000012';

INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.rid(101),NULL,'科学','[]','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft');
DELETE FROM questions WHERE id=pg_temp.rid(101);
SELECT pg_temp.rassert(NOT EXISTS(SELECT FROM questions WHERE id=pg_temp.rid(101)),'manual draft can be physically deleted');
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status,recognition_job_id,source_item_key)
VALUES(pg_temp.rid(103),NULL,'科学','[]','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft',pg_temp.rid(10),'source-2');
SELECT pg_temp.rfail($q$DELETE FROM questions WHERE id=pg_temp.rid(103)$q$,'recognized draft cannot be deleted without source tombstone');
UPDATE question_recognition_jobs SET items=items||jsonb_build_array(jsonb_build_object(
  'itemKey','source-2','status','discarded','questionId',NULL,'discardedQuestionId',pg_temp.rid(999)::text)) WHERE id=pg_temp.rid(10);
SELECT pg_temp.rfail($q$DELETE FROM questions WHERE id=pg_temp.rid(103)$q$,'another question tombstone cannot authorize recognized draft deletion');
UPDATE question_recognition_jobs SET items=jsonb_build_array(items->0,jsonb_build_object(
  'itemKey','source-2','status','discarded','questionId',NULL,'discardedQuestionId',pg_temp.rid(103)::text)) WHERE id=pg_temp.rid(10);
DELETE FROM questions WHERE id=pg_temp.rid(103);
SELECT pg_temp.rassert(NOT EXISTS(SELECT FROM questions WHERE id=pg_temp.rid(103)),'recognized draft deletes only after exact source tombstone');
SELECT pg_temp.rassert((SELECT bool_and(q.updated_at=t.updated_at) FROM questions q JOIN legacy_question_confirmation t ON t.id=q.id),'pre-existing question timestamps remain unchanged');

SET ROLE qingjuan_app;
SELECT pg_temp.rassert(has_table_privilege(current_user,'public.question_recognition_jobs','SELECT') AND has_table_privilege(current_user,'public.question_recognition_jobs','INSERT') AND has_table_privilege(current_user,'public.question_recognition_jobs','UPDATE') AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','DELETE') AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','TRUNCATE'),'recognition jobs have only application select insert update');
SELECT pg_temp.rfail($q$DELETE FROM question_recognition_jobs WHERE id=pg_temp.rid(10)$q$,'application cannot delete recognition task','42501');
SELECT pg_temp.rfail($q$TRUNCATE question_recognition_jobs$q$,'application cannot truncate recognition tasks','42501');
RESET ROLE;
SELECT pg_temp.rfail($q$DELETE FROM question_recognition_jobs WHERE id=pg_temp.rid(10)$q$,'administrator must not casually delete retained recognition task');
SELECT 'PASS question draft and recognition contracts: '||count(*)||' checks' FROM draft_test_results;
