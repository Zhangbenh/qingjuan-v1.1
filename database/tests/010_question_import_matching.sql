\set ON_ERROR_STOP on
-- 固定虚构数据；manage.py 仅在隔离库执行本文件。
CREATE TEMP TABLE matching_results(label text PRIMARY KEY);
GRANT INSERT ON matching_results TO qingjuan_app;
CREATE FUNCTION pg_temp.mid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
 SELECT ('a1000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid;
$$;
CREATE FUNCTION pg_temp.massert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
 INSERT INTO matching_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.mfail(command text,label text,expected_state text DEFAULT '23514') RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text;
BEGIN
 BEGIN EXECUTE command;
 EXCEPTION WHEN OTHERS THEN
  GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE;
  IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %',code,label; END IF;
  INSERT INTO matching_results VALUES(label); RETURN;
 END;
 RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;

INSERT INTO question_import_jobs(id,teacher_id,package_id,book_id,content_hash,model,prompt_version)
VALUES(pg_temp.mid(1),'00000000-0000-4000-8000-000000000001',pg_temp.mid(2),
 '50000000-0000-4000-8000-000000000010',repeat('a',64),'test-model','matching-test-v1');
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.mid(10),NULL,'科学','[]','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000001','draft');
INSERT INTO question_import_items(id,job_id,import_key,source_number,question_id,run_id)
 SELECT pg_temp.mid(20),id,'q-1','001',pg_temp.mid(10),run_id FROM question_import_jobs WHERE id=pg_temp.mid(1);
SELECT pg_temp.massert((SELECT status='queued' AND media_count=0 AND run_requests='{}'::jsonb FROM question_import_jobs WHERE id=pg_temp.mid(1)), 'new job has independent queued run without editable content');
SELECT pg_temp.massert((SELECT suggestions_json='[]'::jsonb AND usage_json='{}'::jsonb FROM question_import_items WHERE id=pg_temp.mid(20)), 'new draft starts without invented suggestions or usage');
SELECT pg_temp.massert(NOT EXISTS(SELECT FROM question_knowledge_links WHERE question_id=pg_temp.mid(10)), 'creating matching item does not select knowledge points');
SELECT pg_temp.mfail($q$INSERT INTO question_import_jobs(teacher_id,package_id,book_id,content_hash,model,prompt_version) SELECT teacher_id,package_id,book_id,content_hash,model,prompt_version FROM question_import_jobs WHERE id=pg_temp.mid(1)$q$, 'teacher package identity is unique','23505');
SELECT pg_temp.mfail($q$UPDATE question_import_jobs SET book_id='50000000-0000-4000-8000-000000000012' WHERE id=pg_temp.mid(1)$q$, 'chosen book is immutable');
SELECT pg_temp.mfail($q$UPDATE question_import_jobs SET content_hash=repeat('b',64) WHERE id=pg_temp.mid(1)$q$, 'canonical package identity is immutable');
SELECT pg_temp.mfail($q$UPDATE question_import_jobs SET media_count=1 WHERE id=pg_temp.mid(1)$q$, 'original media count is immutable');
SELECT pg_temp.mfail($q$UPDATE question_import_jobs SET status='active' WHERE id=pg_temp.mid(1)$q$, 'job state cannot represent question approval');
SELECT pg_temp.mfail($q$UPDATE question_import_jobs SET run_requests='[]' WHERE id=pg_temp.mid(1)$q$, 'run replay history must remain object');
SELECT pg_temp.mfail($q$UPDATE question_import_items SET suggestions_json='{}' WHERE id=pg_temp.mid(20)$q$, 'suggestions remain separate array');
SELECT pg_temp.mfail($q$UPDATE question_import_items SET import_key='changed' WHERE id=pg_temp.mid(20)$q$, 'source key immutable');
SELECT pg_temp.mfail($q$UPDATE question_import_items SET job_id=pg_temp.mid(99) WHERE id=pg_temp.mid(20)$q$, 'source cannot move between batches');
CREATE TEMP TABLE matching_times AS SELECT updated_at FROM question_import_jobs WHERE id=pg_temp.mid(1);
UPDATE question_import_jobs SET status='running',attempt_count=1,lease_until=clock_timestamp()+interval '1 minute' WHERE id=pg_temp.mid(1);
SELECT pg_temp.massert((SELECT j.updated_at>t.updated_at FROM question_import_jobs j CROSS JOIN matching_times t WHERE j.id=pg_temp.mid(1)), 'job edits advance timestamp strictly');
UPDATE question_import_items SET status='matched',suggestions_json='[{"knowledgePointId":"50000000-0000-4000-8000-000000000100","reason":"虚构测试依据","evidence":"题干","path":["虚构册书","虚构知识点"]}]' WHERE id=pg_temp.mid(20);
SELECT pg_temp.massert((SELECT status='draft' AND reference_answer IS NULL FROM questions WHERE id=pg_temp.mid(10)), 'AI suggestion update cannot overwrite question content or activate it');
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.mid(12),NULL,'科学','[]','[]',NULL,NULL,NULL,'00000000-0000-4000-8000-000000000002','draft');
SELECT pg_temp.mfail($q$INSERT INTO question_import_items(job_id,import_key,question_id,run_id) SELECT id,'foreign-teacher',pg_temp.mid(12),run_id FROM question_import_jobs WHERE id=pg_temp.mid(1)$q$, 'source cannot bind another teacher question');
BEGIN;
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.mid(11),'essay','科学','[{"type":"text","text":"仅用于验证确认后正常改科"}]','[]',0,'"虚构答案"',2,'00000000-0000-4000-8000-000000000001','draft');
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
VALUES(pg_temp.mid(11),'50000000-0000-4000-8000-000000000100','00000000-0000-4000-8000-000000000001');
INSERT INTO question_import_items(job_id,import_key,question_id,run_id)
SELECT id,'confirmed-change-subject',pg_temp.mid(11),run_id FROM question_import_jobs WHERE id=pg_temp.mid(1);
UPDATE questions SET status='active' WHERE id=pg_temp.mid(11);
UPDATE question_import_items SET status='confirmed' WHERE question_id=pg_temp.mid(11);
DELETE FROM question_knowledge_links WHERE question_id=pg_temp.mid(11);
UPDATE questions SET subject='数学' WHERE id=pg_temp.mid(11);
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
VALUES(pg_temp.mid(11),'50000000-0000-4000-8000-000000000200','00000000-0000-4000-8000-000000000001');
UPDATE question_import_items SET usage_json='{"callCount":1}' WHERE question_id=pg_temp.mid(11);
COMMIT;
SELECT pg_temp.massert((SELECT i.status='confirmed' AND i.usage_json->>'callCount'='1' AND q.subject='数学' FROM question_import_items i JOIN questions q ON q.id=i.question_id WHERE q.id=pg_temp.mid(11)), 'confirmed question may change subject while late usage remains writable');
SELECT pg_temp.mfail($q$DELETE FROM question_import_jobs WHERE id=pg_temp.mid(1)$q$, 'batch history retained');
SELECT pg_temp.mfail($q$DELETE FROM question_import_items WHERE id=pg_temp.mid(20)$q$, 'source mapping retained');
DELETE FROM questions WHERE id=pg_temp.mid(10);
SELECT pg_temp.massert((SELECT question_id IS NULL AND status='discarded' AND discarded_at IS NOT NULL FROM question_import_items WHERE id=pg_temp.mid(20)), 'deleting draft atomically preserves source tombstone');
SELECT pg_temp.mfail($q$UPDATE question_import_items SET status='queued',question_id=pg_temp.mid(10),discarded_at=NULL WHERE id=pg_temp.mid(20)$q$, 'discarded item cannot be regenerated or rebound');
SELECT pg_temp.massert((SELECT count(*)=16 FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'), 'two matching tables extend fourteen existing public tables');
SELECT pg_temp.massert(NOT EXISTS(SELECT FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('question_import_jobs','question_import_items') AND column_name IN ('content','stem','options','reference_answer')), 'batch tables do not create second editable question copy');
SELECT pg_temp.massert(has_table_privilege('qingjuan_app','question_import_jobs','SELECT') AND has_table_privilege('qingjuan_app','question_import_jobs','INSERT') AND has_table_privilege('qingjuan_app','question_import_jobs','UPDATE') AND NOT has_table_privilege('qingjuan_app','question_import_jobs','DELETE') AND NOT has_table_privilege('qingjuan_app','question_import_items','DELETE') AND NOT has_table_privilege('qingjuan_app','question_import_items','TRUNCATE'), 'application has only necessary matching table privileges');
SET ROLE qingjuan_app;
SELECT pg_temp.mfail($q$DELETE FROM question_import_jobs WHERE id=pg_temp.mid(1)$q$, 'application cannot delete batch history','42501');
SELECT pg_temp.mfail($q$TRUNCATE question_import_items$q$, 'application cannot truncate source history','42501');
RESET ROLE;
SELECT 'PASS '||count(*)||' ZIP knowledge matching SQL assertions' FROM matching_results;
