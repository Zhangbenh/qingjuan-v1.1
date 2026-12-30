\set ON_ERROR_STOP on
CREATE TEMP TABLE ai_import_results(label text PRIMARY KEY);
GRANT INSERT ON ai_import_results TO qingjuan_app;
CREATE FUNCTION pg_temp.aid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
 SELECT ('a1600000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid;
$$;
CREATE FUNCTION pg_temp.aiassert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
 INSERT INTO ai_import_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.aifail(command text,label text,expected_state text DEFAULT '23514') RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text;
BEGIN
 BEGIN EXECUTE command;
 EXCEPTION WHEN OTHERS THEN
  GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE;
  IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %',code,label; END IF;
  INSERT INTO ai_import_results VALUES(label); RETURN;
 END;
 RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;

UPDATE users SET is_admin=true WHERE id='00000000-0000-4000-8000-000000000001';
INSERT INTO ai_import_keys(id,name,key_hash,owner_admin_id)
VALUES(pg_temp.aid(1),'验证导题密钥',repeat('a',64),'00000000-0000-4000-8000-000000000001');
SELECT pg_temp.aiassert((SELECT revoked_at IS NULL FROM ai_import_keys WHERE id=pg_temp.aid(1)), 'new key starts active');
SELECT pg_temp.aifail($q$INSERT INTO ai_import_keys(name,key_hash,owner_admin_id) VALUES('重复哈希',repeat('a',64),'00000000-0000-4000-8000-000000000001')$q$, 'key hash is unique','23505');
SELECT pg_temp.aifail($q$UPDATE ai_import_keys SET key_hash=repeat('b',64) WHERE id=pg_temp.aid(1)$q$, 'key hash is immutable');
SELECT pg_temp.aifail($q$DELETE FROM ai_import_keys WHERE id=pg_temp.aid(1)$q$, 'keys cannot be deleted');

INSERT INTO ai_import_batches(id,client_batch_id,owner_admin_id,key_id,book_id)
VALUES(pg_temp.aid(2),'batch-01','00000000-0000-4000-8000-000000000001',pg_temp.aid(1),'50000000-0000-4000-8000-000000000010');
SELECT pg_temp.aifail($q$INSERT INTO ai_import_batches(client_batch_id,owner_admin_id,key_id,book_id) VALUES('batch-01','00000000-0000-4000-8000-000000000001',pg_temp.aid(1),'50000000-0000-4000-8000-000000000010')$q$, 'key and client batch id are unique','23505');
SELECT pg_temp.aifail($q$UPDATE ai_import_batches SET book_id='50000000-0000-4000-8000-000000000012' WHERE id=pg_temp.aid(2)$q$, 'batch book is immutable');

BEGIN;
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.aid(10),'single','科学','[{"type":"text","text":"验证草稿"}]','[{"id":"A","content":[{"type":"text","text":"甲"}]},{"id":"B","content":[{"type":"text","text":"乙"}]}]',0,'"A"',2,'00000000-0000-4000-8000-000000000001','draft');
INSERT INTO ai_import_items(id,batch_id,import_key,question_id,original_question_id,status,request_hash,response_json)
VALUES(pg_temp.aid(20),pg_temp.aid(2),'q001',pg_temp.aid(10),pg_temp.aid(10),'draft',repeat('c',64),'{"result":"created"}');
COMMIT;
SELECT pg_temp.aiassert((SELECT item_count=1 AND duplicate_count=0 FROM ai_import_batches WHERE id=pg_temp.aid(2)), 'batch counts follow inserted items');
INSERT INTO questions(id,question_type,subject,stem,options,blank_count,reference_answer,default_score,created_by,status)
VALUES(pg_temp.aid(11),'single','科学','[{"type":"text","text":"旧草稿"}]','[{"id":"A","content":[{"type":"text","text":"甲"}]},{"id":"B","content":[{"type":"text","text":"乙"}]}]',0,'"A"',2,'00000000-0000-4000-8000-000000000001','draft');
SELECT pg_temp.aifail($q$INSERT INTO ai_import_items(batch_id,import_key,question_id,original_question_id,status,request_hash,response_json) VALUES(pg_temp.aid(2),'q-old',pg_temp.aid(11),pg_temp.aid(11),'draft',repeat('d',64),'{"result":"created"}')$q$, 'items cannot bind a question from another transaction');
SELECT pg_temp.aifail($q$DELETE FROM ai_import_items WHERE id=pg_temp.aid(20)$q$, 'items cannot be deleted');
SELECT pg_temp.aifail($q$UPDATE ai_import_items SET import_key='q002' WHERE id=pg_temp.aid(20)$q$, 'import key is immutable');

DELETE FROM questions WHERE id=pg_temp.aid(10);
SELECT pg_temp.aiassert((SELECT question_id IS NULL AND status='withdrawn' AND original_question_id=pg_temp.aid(10) FROM ai_import_items WHERE id=pg_temp.aid(20)), 'deleting a draft keeps a withdrawn tombstone');
SELECT pg_temp.aiassert((SELECT withdrawn_count=1 AND item_count=1 FROM ai_import_batches WHERE id=pg_temp.aid(2)), 'withdrawn count follows tombstone');
SELECT pg_temp.aifail($q$UPDATE ai_import_items SET status='draft',question_id=pg_temp.aid(10) WHERE id=pg_temp.aid(20)$q$, 'withdrawn items cannot revive');

SELECT pg_temp.aiassert((SELECT count(*)=20 FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'), 'three AI import tables extend seventeen existing public tables');
SELECT pg_temp.aiassert(has_table_privilege('qingjuan_app','ai_import_keys','SELECT') AND has_table_privilege('qingjuan_app','ai_import_batches','INSERT') AND has_table_privilege('qingjuan_app','ai_import_items','UPDATE') AND NOT has_table_privilege('qingjuan_app','ai_import_keys','DELETE') AND NOT has_table_privilege('qingjuan_app','ai_import_batches','TRUNCATE') AND NOT has_table_privilege('qingjuan_app','ai_import_items','DELETE'), 'application has only necessary AI import privileges');
SET ROLE qingjuan_app;
SELECT pg_temp.aifail($q$DELETE FROM ai_import_batches WHERE id=pg_temp.aid(2)$q$, 'application cannot delete batch history','42501');
SELECT pg_temp.aifail($q$TRUNCATE ai_import_items$q$, 'application cannot truncate item history','42501');
RESET ROLE;
SELECT pg_temp.aiassert(has_table_privilege('qingjuan_app','qj_question_import_sources','SELECT'), 'source view is readable by the application');
SELECT 'PASS '||count(*)||' AI question import SQL assertions' FROM ai_import_results;
