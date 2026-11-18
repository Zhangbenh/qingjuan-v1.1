\set ON_ERROR_STOP on
-- 隔离库虚构目录；旧测试题只在这里补齐新关系，绝不作为正式教材目录。
CREATE TEMP TABLE knowledge_test_results(label text PRIMARY KEY);
CREATE FUNCTION pg_temp.kid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
  SELECT ('50000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid;
$$;
CREATE FUNCTION pg_temp.kassert(condition boolean,label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION FAILED: %',label; END IF;
  INSERT INTO knowledge_test_results VALUES(label);
END $$;
CREATE FUNCTION pg_temp.kfail(command text,label text,expected_state text DEFAULT '23514') RETURNS void LANGUAGE plpgsql AS $$
DECLARE code text; message text;
BEGIN
  BEGIN EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,message=MESSAGE_TEXT;
    IF code<>expected_state THEN RAISE EXCEPTION 'Unexpected [%] for %: %',code,label,message; END IF;
    INSERT INTO knowledge_test_results VALUES(label); RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %',label;
END $$;

BEGIN;
INSERT INTO knowledge_nodes(id,node_type,name,subject,publisher,edition,grade_level,volume,created_by,updated_by)
VALUES
 (pg_temp.kid(10),'book','五年级上册','科学','虚构测试出版社','隔离验证版',5,'上册','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001'),
 (pg_temp.kid(20),'book','五年级上册','数学','虚构测试出版社','隔离验证版',5,'上册','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001');
INSERT INTO knowledge_nodes(id,node_type,parent_id,name,created_by,updated_by)
SELECT pg_temp.kid(n),kind,pg_temp.kid(parent),name,'00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001'
FROM (VALUES(11,'unit',10,'第一单元'),(12,'lesson',11,'第1课测试'),(13,'lesson',11,'第2课测试'),
 (21,'unit',20,'第一单元'),(22,'lesson',21,'第1课测试')) v(n,kind,parent,name);
INSERT INTO knowledge_nodes(id,node_type,parent_id,name,content_scope,description,created_by,updated_by)
SELECT pg_temp.kid(n),'point',pg_temp.kid(CASE WHEN n=200 THEN 22 WHEN n=121 THEN 13 ELSE 12 END),
 '虚构知识点'||n,'textbook','只用于验证约束的虚构知识点',
 '00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001'
FROM generate_series(100,121) n
UNION ALL SELECT pg_temp.kid(200),'point',pg_temp.kid(22),'虚构数学知识点','textbook','虚构数学知识点',
 '00000000-0000-4000-8000-000000000001'::uuid,'00000000-0000-4000-8000-000000000001'::uuid;
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
SELECT id,pg_temp.kid(100),created_by FROM questions;
COMMIT;

CREATE FUNCTION pg_temp.kquestion(n integer,point integer DEFAULT 100) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO questions(id,question_type,subject,stem,reference_answer,default_score,created_by)
  VALUES(pg_temp.kid(n),'essay','科学','[{"type":"text","text":"虚构知识点测试题"}]','"虚构答案"',5,'00000000-0000-4000-8000-000000000001');
  IF point IS NOT NULL THEN
    INSERT INTO question_knowledge_links(question_id,point_id,created_by)
    VALUES(pg_temp.kid(n),pg_temp.kid(point),'00000000-0000-4000-8000-000000000001');
  END IF;
END $$;

SELECT pg_temp.kassert((SELECT count(*)=13 FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'),'exactly two business entities added');
SELECT pg_temp.kassert((SELECT bool_and(parent_type=CASE node_type WHEN 'unit' THEN 'book' WHEN 'lesson' THEN 'unit' WHEN 'point' THEN 'lesson' END) FROM knowledge_nodes WHERE parent_id IS NOT NULL),'parent type generated from node type');
SELECT pg_temp.kassert((SELECT bool_and(boundary='' AND source_refs='[]') FROM knowledge_nodes WHERE node_type='point'),'point optional metadata defaults without polluting other levels');
SELECT pg_temp.kassert((SELECT bool_and(point_type='point') FROM question_knowledge_links),'link target type is generated point');
SELECT pg_temp.kassert(NOT public.qj_knowledge_name_valid('有 空格') AND NOT public.qj_knowledge_name_valid(U&'有\3000空格')
 AND NOT public.qj_knowledge_name_valid(U&'有\00A0空格') AND NOT public.qj_knowledge_name_valid(E'有\t空格')
 AND NOT public.qj_knowledge_name_valid('目录/路径') AND public.qj_knowledge_name_valid('独立知识点'),'names reject ASCII and Unicode whitespace and concatenated paths');
SELECT pg_temp.kfail($q$INSERT INTO knowledge_nodes(node_type,parent_id,name,created_by,updated_by) VALUES('lesson',pg_temp.kid(10),'跳级课时','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001')$q$,'cannot skip a hierarchy level','23503');
SELECT pg_temp.kfail($q$INSERT INTO knowledge_nodes(node_type,parent_id,name,created_by,updated_by) VALUES('unit',NULL,'无上级单元','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001')$q$,'non-book parent required');
SELECT pg_temp.kfail($q$INSERT INTO knowledge_nodes(node_type,parent_id,name,created_by,updated_by) VALUES('unit',pg_temp.kid(10),'第一单元','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001')$q$,'sibling names unique','23505');
SELECT pg_temp.kfail($q$INSERT INTO knowledge_nodes(node_type,name,subject,publisher,edition,grade_level,volume,created_by,updated_by) SELECT node_type,'另一个显示名',subject,publisher,edition,grade_level,volume,created_by,updated_by FROM knowledge_nodes WHERE id=pg_temp.kid(10)$q$,'book identity unique independently of name','23505');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET parent_id=pg_temp.kid(13) WHERE id=pg_temp.kid(100)$q$,'point cannot move to another lesson');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET node_type='lesson' WHERE id=pg_temp.kid(100)$q$,'node category immutable');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET edition='另一个版本' WHERE id=pg_temp.kid(10)$q$,'book edition immutable');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET id=pg_temp.kid(999) WHERE id=pg_temp.kid(100)$q$,'node identity immutable');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET created_at=created_at-interval '1 day' WHERE id=pg_temp.kid(100)$q$,'node creation time immutable');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET created_by='00000000-0000-4000-8000-000000000002' WHERE id=pg_temp.kid(100)$q$,'node creator immutable');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET updated_by='00000000-0000-4000-8000-000000000101' WHERE id=pg_temp.kid(100)$q$,'catalogue actor must be a teacher');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET description='' WHERE id=pg_temp.kid(100)$q$,'point description required');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET content_scope='free_tag' WHERE id=pg_temp.kid(100)$q$,'point scope enumerated');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET subject='科学' WHERE id=pg_temp.kid(100)$q$,'only books carry subject identity');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET source_refs='[{"title":"资料","url":"file:///local","location":""}]' WHERE id=pg_temp.kid(100)$q$,'source URLs limited to HTTP and HTTPS');
SELECT pg_temp.kfail($q$UPDATE knowledge_nodes SET source_refs='[{"title":"资料","url":"https://example.org","location":"","extra":1}]' WHERE id=pg_temp.kid(100)$q$,'source objects reject unknown fields');
SELECT pg_temp.kfail($q$DELETE FROM knowledge_nodes WHERE id=pg_temp.kid(121)$q$,'even unused directory entries cannot be deleted');

SELECT pg_temp.kquestion(501);
SELECT pg_temp.kfail($q$SELECT pg_temp.kquestion(502,NULL); SET CONSTRAINTS ALL IMMEDIATE$q$,'question cannot commit with zero points');
SELECT pg_temp.kfail($q$SELECT pg_temp.kquestion(503,NULL); INSERT INTO question_knowledge_links(question_id,point_id,created_by) SELECT pg_temp.kid(503),id,'00000000-0000-4000-8000-000000000001' FROM knowledge_nodes WHERE id BETWEEN pg_temp.kid(100) AND pg_temp.kid(120); SET CONSTRAINTS ALL IMMEDIATE$q$,'question cannot commit with twenty-one points');
SELECT pg_temp.kfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.kid(501),pg_temp.kid(12),'00000000-0000-4000-8000-000000000001')$q$,'question cannot link to a lesson');
SELECT pg_temp.kfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.kid(501),pg_temp.kid(200),'00000000-0000-4000-8000-000000000001')$q$,'new association cannot cross subjects');
SELECT pg_temp.kfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.kid(501),pg_temp.kid(100),'00000000-0000-4000-8000-000000000001')$q$,'question-point pair unique','23505');
SELECT pg_temp.kfail($q$UPDATE questions SET subject='数学' WHERE id=pg_temp.kid(501); SET CONSTRAINTS ALL IMMEDIATE$q$,'subject edit must leave final links consistent');
SELECT pg_temp.kfail($q$UPDATE question_knowledge_links SET point_id=pg_temp.kid(101) WHERE question_id=pg_temp.kid(501)$q$,'associations cannot be mutated in place');
CREATE TEMP TABLE knowledge_before AS SELECT id,updated_at FROM questions WHERE id=pg_temp.kid(501);
BEGIN;
DELETE FROM question_knowledge_links WHERE question_id=pg_temp.kid(501);
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
VALUES(pg_temp.kid(501),pg_temp.kid(101),'00000000-0000-4000-8000-000000000001'),
 (pg_temp.kid(501),pg_temp.kid(121),'00000000-0000-4000-8000-000000000001');
COMMIT;
SELECT pg_temp.kassert((SELECT count(*)=2 FROM question_knowledge_links WHERE question_id=pg_temp.kid(501)),'temporary zero associations allowed inside a valid replacement transaction');
SELECT pg_temp.kassert((SELECT q.updated_at>b.updated_at FROM questions q JOIN knowledge_before b USING(id)),'association-only change advances question conflict token');
SELECT pg_temp.kassert((SELECT count(DISTINCT p.parent_id)=2 FROM question_knowledge_links k JOIN knowledge_nodes p ON p.id=k.point_id WHERE k.question_id=pg_temp.kid(501)),'one question supports multiple lessons and independent points');
UPDATE knowledge_nodes SET status='inactive' WHERE id=pg_temp.kid(12);
UPDATE questions SET rubric='停用目录后仍可保留旧关联' WHERE id=pg_temp.kid(501);
SELECT pg_temp.kassert((SELECT count(*)=2 FROM question_knowledge_links WHERE question_id=pg_temp.kid(501)),'deactivation preserves existing relationships and edits');
SELECT pg_temp.kfail($q$INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES(pg_temp.kid(501),pg_temp.kid(102),'00000000-0000-4000-8000-000000000001')$q$,'new selection requires active ancestor chain');
UPDATE knowledge_nodes SET status='active' WHERE id=pg_temp.kid(12);
SELECT pg_temp.kquestion(504);
DELETE FROM questions WHERE id=pg_temp.kid(504);
SELECT pg_temp.kassert(NOT EXISTS(SELECT FROM question_knowledge_links WHERE question_id=pg_temp.kid(504)),'legal question deletion cascades only relationship rows');
SELECT pg_temp.kfail($q$DELETE FROM questions WHERE id='00000000-0000-4000-8000-000000000401'$q$,'existing paper reference still blocks question deletion','23503');
SELECT pg_temp.kassert(NOT has_table_privilege('qingjuan_app','knowledge_nodes','DELETE')
 AND NOT has_table_privilege('qingjuan_app','question_knowledge_links','UPDATE')
 AND has_table_privilege('qingjuan_app','question_knowledge_links','DELETE'),'application catalogue and relationship privileges preserved');
SELECT 'PASS knowledge contracts: '||count(*)||' checks' FROM knowledge_test_results;
