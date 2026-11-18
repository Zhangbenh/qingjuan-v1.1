\set ON_ERROR_STOP on

-- 仅由 manage.py 在 qingjuan_verify_* 隔离库执行，所有人物和业务记录均为虚构。
-- 图片在这里仅验证数据库元信息及引用，不代表已经上传或验证图片文件内容。
CREATE TEMP TABLE contract_test_results (label text PRIMARY KEY);

CREATE FUNCTION pg_temp.test_id(n integer) RETURNS uuid
LANGUAGE sql IMMUTABLE AS $$
  SELECT ('00000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid;
$$;

CREATE FUNCTION pg_temp.test_assert(condition boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'ASSERTION FAILED: %', label;
  END IF;
  INSERT INTO contract_test_results VALUES (label);
END;
$$;

CREATE FUNCTION pg_temp.expect_failure(command text, label text, expected_state text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  failed boolean := false;
  failure_code text;
  failure_message text;
BEGIN
  BEGIN
    EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS
      failure_code = RETURNED_SQLSTATE,
      failure_message = MESSAGE_TEXT;
    -- 仅接受完整性约束或明确的业务拒绝，不把语法、字段名等错误当作通过。
    IF (expected_state IS NOT NULL AND failure_code <> expected_state)
       OR (expected_state IS NULL AND failure_code NOT IN ('23502', '23503', '23505', '23514', 'P0001', '22023')) THEN
      RAISE EXCEPTION 'Unexpected failure [%] for %: %', failure_code, label, failure_message;
    END IF;
    failed := true;
  END;
  IF NOT failed THEN
    RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %', label;
  END IF;
  INSERT INTO contract_test_results VALUES (label);
END;
$$;

INSERT INTO users (id, name, login_name, password_hash, role, identity_number)
VALUES
  (pg_temp.test_id(1), '陈老师（虚构）', 'test_teacher_chen', 'test-only-not-a-login-secret', 'teacher', NULL),
  (pg_temp.test_id(2), '周老师（虚构）', 'test_teacher_zhou', 'test-only-not-a-login-secret', 'teacher', NULL),
  (pg_temp.test_id(101), '林小禾（虚构）', 'test_student_lin', 'test-only-not-a-login-secret', 'student', 'TEST2026050101'),
  (pg_temp.test_id(102), '许小雨（虚构）', 'test_student_xu', 'test-only-not-a-login-secret', 'student', 'TEST2026050201');

INSERT INTO classes (id, name, school_year, grade_level, class_number, managed_by)
VALUES
  (pg_temp.test_id(201), '五年级一班（虚构）', '2026-2027', 5, 1, pg_temp.test_id(1)),
  (pg_temp.test_id(202), '五年级二班（虚构）', '2026-2027', 5, 2, pg_temp.test_id(2));

INSERT INTO class_members (id, class_id, user_id, subject, joined_at)
VALUES
  (pg_temp.test_id(211), pg_temp.test_id(201), pg_temp.test_id(1), '科学', '2026-09-01'),
  (pg_temp.test_id(212), pg_temp.test_id(202), pg_temp.test_id(1), '科学', '2026-09-01'),
  (pg_temp.test_id(213), pg_temp.test_id(202), pg_temp.test_id(2), '科学', '2026-09-01'),
  (pg_temp.test_id(214), pg_temp.test_id(201), pg_temp.test_id(101), NULL, '2026-09-01'),
  (pg_temp.test_id(215), pg_temp.test_id(202), pg_temp.test_id(102), NULL, '2026-09-01');

INSERT INTO media_files (id, original_name, storage_key, mime_type, size_bytes, uploaded_by)
VALUES (pg_temp.test_id(301), '虚构实验装置.png', 'contract-tests/instrument.png', 'image/png', 1024, pg_temp.test_id(1));

INSERT INTO questions (
  id, question_type, subject, stem, options, blank_count,
  reference_answer, rubric, knowledge_tags, default_score, created_by
)
VALUES
  (pg_temp.test_id(401), 'single', '科学',
   jsonb_build_array(jsonb_build_object('type', 'text', 'text', '选择正确的实验装置。'), jsonb_build_object('type', 'image', 'media_id', pg_temp.test_id(301)::text)),
   jsonb_build_array(jsonb_build_object('id', 'A', 'content', jsonb_build_array(jsonb_build_object('type', 'image', 'media_id', pg_temp.test_id(301)::text))), jsonb_build_object('id', 'B', 'content', jsonb_build_array(jsonb_build_object('type', 'text', 'text', '其他装置')))),
   0, '"A"', '完全匹配', '["实验装置"]', 20, pg_temp.test_id(1)),
  (pg_temp.test_id(402), 'multiple', '科学',
   '[{"type":"text","text":"选择需要保持相同的条件。"}]',
   '[{"id":"A","content":[{"type":"text","text":"水量"}]},{"id":"B","content":[{"type":"text","text":"纸张大小"}]},{"id":"C","content":[{"type":"text","text":"纸张种类"}]}]',
   0, '["A","B"]', '完全匹配，不计选项顺序', '["控制变量"]', 20, pg_temp.test_id(1)),
  (pg_temp.test_id(403), 'judge', '科学',
   '[{"type":"text","text":"实验记录应当真实。"}]', '[]',
   0, '"true"', '完全匹配', '["科学态度"]', 20, pg_temp.test_id(1)),
  (pg_temp.test_id(404), 'blank', '科学',
   '[{"type":"text","text":"水变成水蒸气叫____，水蒸气遇冷变成水叫____。"}]', '[]',
   2, '["蒸发","凝结"]', '每空10分，由教师确认', '["物态变化"]', 20, pg_temp.test_id(1)),
  (pg_temp.test_id(405), 'essay', '科学',
   '[{"type":"text","text":"比较纸张吸水性时，怎样控制条件并记录？"}]', '[]',
   0, '"控制水量和纸张大小，重复实验并记录结果。"', '控制条件、重复实验和记录', '["控制变量","实验记录"]', 20, pg_temp.test_id(1));

INSERT INTO papers (id, title, subject, description, created_by)
VALUES
  (pg_temp.test_id(501), '100分五题型虚构测验', '科学', '隔离测试', pg_temp.test_id(1)),
  (pg_temp.test_id(502), '5分非百分制虚构测验', '科学', '隔离测试', pg_temp.test_id(1));

INSERT INTO paper_items (id, paper_id, source_question_id, sort_order, score, question_snapshot)
SELECT pg_temp.test_id(600 + row_number() OVER (ORDER BY id)::integer),
       pg_temp.test_id(501), id, row_number() OVER (ORDER BY id), 20,
       jsonb_build_object(
         'question_type', question_type, 'subject', subject, 'stem', stem, 'options', options,
         'blank_count', blank_count, 'reference_answer', reference_answer,
         'rubric', rubric, 'knowledge_tags', knowledge_tags
       )
FROM questions;

INSERT INTO paper_items (id, paper_id, source_question_id, sort_order, score, question_snapshot)
SELECT pg_temp.test_id(611), pg_temp.test_id(502), id, 1, 5,
       jsonb_build_object(
         'question_type', question_type, 'subject', subject, 'stem', stem, 'options', options,
         'blank_count', blank_count, 'reference_answer', reference_answer,
         'rubric', rubric, 'knowledge_tags', knowledge_tags
       )
FROM questions WHERE id = pg_temp.test_id(405);

SELECT pg_temp.test_assert((SELECT count(DISTINCT question_type) = 5 FROM questions), 'all five question types');
SELECT pg_temp.test_assert((SELECT sum(score) = 100 FROM paper_items WHERE paper_id = pg_temp.test_id(501)), '100 point paper');
SELECT pg_temp.test_assert((SELECT sum(score) = 5 FROM paper_items WHERE paper_id = pg_temp.test_id(502)), 'non 100 point paper');

UPDATE questions SET stem = '[{"type":"text","text":"修改后的题库题干"}]', knowledge_tags = '["修改后的标签"]'
WHERE id = pg_temp.test_id(401);
SELECT pg_temp.test_assert(
  (SELECT question_snapshot->'stem'->0->>'text' = '选择正确的实验装置。' FROM paper_items WHERE id = pg_temp.test_id(601)),
  'bank changes do not change paper content'
);

UPDATE papers SET status = 'locked' WHERE id IN (pg_temp.test_id(501), pg_temp.test_id(502));

INSERT INTO tasks (id, paper_id, title, instructions, published_by, published_at)
VALUES
  (pg_temp.test_id(701), pg_temp.test_id(501), '第一次虚构发布', '独立完成', pg_temp.test_id(1), now()),
  (pg_temp.test_id(702), pg_temp.test_id(501), '第二次虚构发布', '独立完成', pg_temp.test_id(1), now());

INSERT INTO task_students (
  id, task_id, student_id, student_name_snapshot, student_number_snapshot,
  class_id, class_name_snapshot, school_year_snapshot, grade_level_snapshot
)
VALUES
  (pg_temp.test_id(801), pg_temp.test_id(701), pg_temp.test_id(101), '林小禾（虚构）', 'TEST2026050101', pg_temp.test_id(201), '五年级一班（虚构）', '2026-2027', 5),
  (pg_temp.test_id(802), pg_temp.test_id(701), pg_temp.test_id(102), '许小雨（虚构）', 'TEST2026050201', pg_temp.test_id(202), '五年级二班（虚构）', '2026-2027', 5),
  (pg_temp.test_id(803), pg_temp.test_id(702), pg_temp.test_id(101), '林小禾（虚构）', 'TEST2026050101', pg_temp.test_id(201), '五年级一班（虚构）', '2026-2027', 5);

UPDATE users SET name = '林小禾的新姓名（虚构）' WHERE id = pg_temp.test_id(101);
UPDATE classes SET name = '五年级一班的新名称（虚构）' WHERE id = pg_temp.test_id(201);
SELECT pg_temp.test_assert(
  (SELECT student_name_snapshot = '林小禾（虚构）' AND class_name_snapshot = '五年级一班（虚构）' FROM task_students WHERE id = pg_temp.test_id(801)),
  'published roster names stay unchanged'
);

SELECT pg_temp.expect_failure($sql$
  INSERT INTO users (name,login_name,password_hash,role,identity_number)
  VALUES ('重复学生','test_student_lin','test-hash','student','TEST_OTHER')
$sql$, 'login name is unique');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO users (name,login_name,password_hash,role)
  VALUES ('无学号学生','missing_number','test-hash','student')
$sql$, 'student number is required');
SELECT pg_temp.expect_failure($sql$
  UPDATE classes SET managed_by = pg_temp.test_id(101) WHERE id = pg_temp.test_id(201)
$sql$, 'class manager must be teacher');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO class_members (class_id,user_id,subject,joined_at)
  VALUES (pg_temp.test_id(201),pg_temp.test_id(102),'科学','2026-09-01')
$sql$, 'student membership cannot teach subject');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO media_files (original_name,storage_key,mime_type,size_bytes,uploaded_by)
  VALUES ('bad.gif','tests/bad.gif','image/gif',100,pg_temp.test_id(1))
$sql$, 'image format is restricted');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO media_files (original_name,storage_key,mime_type,size_bytes,uploaded_by)
  VALUES ('large.png','tests/large.png','image/png',5242881,pg_temp.test_id(1))
$sql$, 'image size is restricted');
SELECT pg_temp.expect_failure($sql$
  UPDATE media_files SET storage_key = 'tests/replaced.png' WHERE id = pg_temp.test_id(301)
$sql$, 'image storage identity is immutable');
SELECT pg_temp.expect_failure($sql$
  UPDATE papers SET title = '改写历史试卷' WHERE id = pg_temp.test_id(501)
$sql$, 'locked paper title cannot change');
SELECT pg_temp.expect_failure($sql$
  UPDATE papers SET status = 'draft' WHERE id = pg_temp.test_id(501)
$sql$, 'locked paper cannot become draft');
SELECT pg_temp.expect_failure($sql$
  UPDATE paper_items SET score = 30 WHERE id = pg_temp.test_id(601)
$sql$, 'locked item score cannot change');
SELECT pg_temp.expect_failure($sql$
  UPDATE paper_items SET question_snapshot = jsonb_set(question_snapshot,'{rubric}','"new rubric"') WHERE id = pg_temp.test_id(601)
$sql$, 'locked item content cannot change');
SELECT pg_temp.expect_failure($sql$
  DELETE FROM paper_items WHERE id = pg_temp.test_id(601)
$sql$, 'locked item cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO task_students (task_id,student_id,student_name_snapshot,student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
  SELECT pg_temp.test_id(701), u.id, u.name, u.identity_number, c.id, c.name, c.school_year, c.grade_level
  FROM users u CROSS JOIN classes c WHERE u.id = pg_temp.test_id(101) AND c.id = pg_temp.test_id(201)
$sql$, 'one task student per task and user');
SELECT pg_temp.expect_failure($sql$
  UPDATE task_students SET student_name_snapshot = '改写历史姓名' WHERE id = pg_temp.test_id(801)
$sql$, 'published student identity cannot change');

UPDATE task_students SET status = 'draft', started_at = now(), saved_at = now()
WHERE id IN (pg_temp.test_id(801), pg_temp.test_id(803));

INSERT INTO answer_records (id, task_student_id, paper_item_id, answer_content)
VALUES
  (pg_temp.test_id(901), pg_temp.test_id(801), pg_temp.test_id(601), '"A"'),
  (pg_temp.test_id(902), pg_temp.test_id(801), pg_temp.test_id(602), '["B","A"]'),
  (pg_temp.test_id(903), pg_temp.test_id(801), pg_temp.test_id(603), '"true"'),
  (pg_temp.test_id(904), pg_temp.test_id(801), pg_temp.test_id(604), '["",""]'),
  (pg_temp.test_id(905), pg_temp.test_id(801), pg_temp.test_id(605), '""'),
  (pg_temp.test_id(906), pg_temp.test_id(803), pg_temp.test_id(601), '"B"'),
  (pg_temp.test_id(907), pg_temp.test_id(803), pg_temp.test_id(602), '[]'),
  (pg_temp.test_id(908), pg_temp.test_id(803), pg_temp.test_id(603), '""'),
  (pg_temp.test_id(909), pg_temp.test_id(803), pg_temp.test_id(604), '["",""]'),
  (pg_temp.test_id(910), pg_temp.test_id(803), pg_temp.test_id(605), '""');

SELECT pg_temp.test_assert(
  (SELECT count(*) = 2 FROM answer_records WHERE paper_item_id = pg_temp.test_id(601)),
  'two releases can share paper item without sharing answers'
);
SELECT pg_temp.expect_failure($sql$
  INSERT INTO answer_records (task_student_id,paper_item_id,answer_content)
  VALUES (pg_temp.test_id(801),pg_temp.test_id(601),'"B"')
$sql$, 'one answer per student task and paper item');
SELECT pg_temp.expect_failure($sql$
  INSERT INTO answer_records (task_student_id,paper_item_id,answer_content)
  VALUES (pg_temp.test_id(801),pg_temp.test_id(611),'"跨卷答案"')
$sql$, 'answer cannot reference another paper');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '"Z"', version = version + 1 WHERE id = pg_temp.test_id(901)
$sql$, 'single choice must use existing option');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '["A","A"]', version = version + 1 WHERE id = pg_temp.test_id(902)
$sql$, 'multiple choice cannot repeat option');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = 'true', version = version + 1 WHERE id = pg_temp.test_id(903)
$sql$, 'judge answer uses canonical string');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '["蒸发"]', version = version + 1 WHERE id = pg_temp.test_id(904)
$sql$, 'blank answer count matches blank count');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '["不是简答文字"]', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'essay answer is a string');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '"未增加版本号"' WHERE id = pg_temp.test_id(905)
$sql$, 'answer update must increment version', '40001');

UPDATE answer_records
SET answer_content = '"保持水量和纸张大小相同，记录吸水时间。"', version = version + 1
WHERE id = pg_temp.test_id(905) AND version = 1;
SELECT pg_temp.test_assert(
  (SELECT version = 2 AND score IS NULL FROM answer_records WHERE id = pg_temp.test_id(905)),
  'saved draft remains ungraded'
);
DO $$
DECLARE affected integer;
BEGIN
  UPDATE answer_records SET answer_content = '"迟到的答案"', version = version + 1
  WHERE id = pg_temp.test_id(905) AND version = 1;
  GET DIAGNOSTICS affected = ROW_COUNT;
  PERFORM pg_temp.test_assert(affected = 0, 'stale expected version updates no record');
END;
$$;

UPDATE task_students SET status = 'submitted', submitted_at = now(), saved_at = now()
WHERE id = pg_temp.test_id(801);

SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '"提交后改写"', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'submitted answer is read only');
SELECT pg_temp.expect_failure($sql$
  UPDATE task_students SET status = 'draft', submitted_at = NULL WHERE id = pg_temp.test_id(801)
$sql$, 'submitted task cannot return to draft');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET score = -1, comment = '', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'negative grade is rejected');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET score = 21, comment = '', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'grade above item maximum is rejected');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET score = 'NaN', comment = '', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'NaN grade is rejected');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET score = 4, comment = '', graded_by = pg_temp.test_id(101), graded_at = now(), grading_source = 'teacher', version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'grader must be teacher');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET score = 4, comment = '', graded_by = NULL, graded_at = now(), grading_source = NULL, version = version + 1 WHERE id = pg_temp.test_id(905)
$sql$, 'confirmed grade requires explicit source');

UPDATE answer_records
SET score = 20, comment = '', graded_at = now(), grading_source = 'auto', version = version + 1
WHERE id IN (pg_temp.test_id(901),pg_temp.test_id(902),pg_temp.test_id(903));
UPDATE answer_records
SET score = 0, comment = '空白答案，确认零分', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', version = version + 1
WHERE id = pg_temp.test_id(904);

SELECT pg_temp.test_assert(
  (SELECT count(*) FILTER (WHERE score = 0) = 1 AND count(*) FILTER (WHERE score IS NULL) = 1 FROM answer_records WHERE task_student_id = pg_temp.test_id(801)),
  'zero grade is distinct from ungraded'
);
SELECT pg_temp.test_assert(
  (SELECT CASE WHEN count(score) = (SELECT count(*) FROM paper_items WHERE paper_id = pg_temp.test_id(501)) THEN sum(score) ELSE NULL END IS NULL
   FROM answer_records WHERE task_student_id = pg_temp.test_id(801)),
  'partly graded submission has no complete total'
);

UPDATE answer_records
SET grading_draft = jsonb_build_object('score',4,'comment','待确认','author_id',pg_temp.test_id(1)::text,'saved_at',now()), version = version + 1
WHERE id = pg_temp.test_id(905);
SELECT pg_temp.test_assert(
  (SELECT score IS NULL AND grading_draft IS NOT NULL FROM answer_records WHERE id = pg_temp.test_id(905)),
  'grading draft does not mark an ungraded answer as graded'
);
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records
  SET grading_draft = jsonb_build_object('score',21,'comment','越界草稿','author_id',pg_temp.test_id(1)::text,'saved_at',now()), version = version + 1
  WHERE id = pg_temp.test_id(905)
$sql$, 'grading draft obeys item maximum');

UPDATE answer_records
SET score = 4, comment = '补充重复实验', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', grading_draft = NULL, version = version + 1
WHERE id = pg_temp.test_id(905);
UPDATE answer_records
SET grading_draft = jsonb_build_object('score',4.5,'comment','拟调整，尚未确认','author_id',pg_temp.test_id(1)::text,'saved_at',now()), version = version + 1
WHERE id = pg_temp.test_id(905);

SELECT pg_temp.test_assert(
  (SELECT score = 4 AND (grading_draft->>'score')::numeric = 4.5 FROM answer_records WHERE id = pg_temp.test_id(905)),
  'grading draft does not change confirmed grade'
);
SELECT pg_temp.test_assert(
  (SELECT sum(score) = 64 FROM answer_records WHERE task_student_id = pg_temp.test_id(801)),
  'statistics use confirmed grades only'
);
SELECT pg_temp.test_assert(
  (SELECT score IS NULL FROM answer_records WHERE id = pg_temp.test_id(906)),
  'other release stays ungraded'
);

UPDATE tasks SET status = 'closed', closed_at = now()
WHERE id IN (pg_temp.test_id(701),pg_temp.test_id(702));
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = '"A"', version = version + 1 WHERE id = pg_temp.test_id(906)
$sql$, 'closed task rejects draft answer save');
SELECT pg_temp.expect_failure($sql$
  UPDATE answer_records SET answer_content = answer_content, version = version + 1 WHERE id = pg_temp.test_id(906)
$sql$, 'closed task also rejects unchanged draft save');
SELECT pg_temp.expect_failure($sql$
  UPDATE task_students SET status = 'submitted', submitted_at = now() WHERE id = pg_temp.test_id(803)
$sql$, 'closed task rejects new submission');
SELECT pg_temp.expect_failure($sql$
  UPDATE tasks SET status = 'open', closed_at = NULL WHERE id = pg_temp.test_id(701)
$sql$, 'closed task cannot reopen');

UPDATE answer_records
SET score = 4.5, comment = '复核后确认', graded_by = pg_temp.test_id(1), graded_at = now(), grading_source = 'teacher', grading_draft = NULL, version = version + 1
WHERE id = pg_temp.test_id(905);
SELECT pg_temp.test_assert(
  (SELECT score = 4.5 AND grading_draft IS NULL FROM answer_records WHERE id = pg_temp.test_id(905)),
  'closed task still permits grading and draft confirmation'
);
SELECT pg_temp.test_assert(
  (WITH totals AS (
     SELECT s.id, CASE WHEN s.status = 'submitted' AND count(a.score) = (SELECT count(*) FROM paper_items WHERE paper_id = pg_temp.test_id(501)) THEN sum(a.score) ELSE NULL END AS total
     FROM task_students s LEFT JOIN answer_records a ON a.task_student_id = s.id
     WHERE s.task_id = pg_temp.test_id(701) GROUP BY s.id, s.status
   ) SELECT count(total) = 1 AND avg(total) = 64.5 FROM totals),
  'average includes complete submitted papers only'
);
SELECT pg_temp.test_assert(
  (SELECT answer_content = '"B"' FROM answer_records WHERE id = pg_temp.test_id(906)),
  'closing preserves unsubmitted draft'
);

SELECT pg_temp.expect_failure($sql$
  DELETE FROM users WHERE id = pg_temp.test_id(101)
$sql$, 'referenced student cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  DELETE FROM classes WHERE id = pg_temp.test_id(201)
$sql$, 'referenced class cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  DELETE FROM tasks WHERE id = pg_temp.test_id(701)
$sql$, 'published task cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  DELETE FROM papers WHERE id = pg_temp.test_id(501)
$sql$, 'published paper cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  DELETE FROM media_files WHERE id = pg_temp.test_id(301)
$sql$, 'referenced image cannot be deleted');
SELECT pg_temp.expect_failure($sql$
  UPDATE users SET created_at = created_at - interval '1 day' WHERE id = pg_temp.test_id(101)
$sql$, 'creation timestamp is immutable');

UPDATE papers SET status = 'archived' WHERE id = pg_temp.test_id(501);
SELECT pg_temp.expect_failure($sql$
  UPDATE papers SET status = 'draft' WHERE id = pg_temp.test_id(501)
$sql$, 'archiving does not unlock paper');

SELECT pg_temp.test_assert(
  (SELECT count(*) = 10 FROM information_schema.tables WHERE table_schema = 'public'
    AND table_type = 'BASE TABLE' AND table_name <> 'question_imports'),
  'exactly ten public business tables'
);

SELECT format('PASS database contract: %s assertions', count(*)) AS result
FROM contract_test_results;
