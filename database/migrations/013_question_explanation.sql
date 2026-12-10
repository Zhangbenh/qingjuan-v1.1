-- Optional explanation on the question itself. Historic rows stay empty.
-- The column is not part of qj_question_valid / qj_draft_question_valid,
-- so old question snapshots remain valid without this key.

ALTER TABLE public.questions
  ADD COLUMN explanation text NOT NULL DEFAULT '',
  ADD CONSTRAINT questions_explanation_length CHECK (char_length(explanation) <= 10000);

COMMENT ON COLUMN public.questions.explanation IS
  '可选解题解析，默认空串。不加入题目校验必填键，也不回填旧题。组卷时非空白题目解析优先于卷上教师解析，写入 paper_items.question_snapshot.explanation；已写入的快照不随题库后改而变。';
