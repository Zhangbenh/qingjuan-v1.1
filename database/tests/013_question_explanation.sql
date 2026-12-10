-- The explanation column is optional for validators. Old snapshots stay valid,
-- and a too-long value is rejected without changing the stored empty default.
DO $$
DECLARE sample uuid;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'questions' AND column_name = 'explanation'
      AND is_nullable = 'NO' AND data_type = 'text' AND column_default = '''''::text'
  ) THEN
    RAISE EXCEPTION 'questions.explanation must be text NOT NULL DEFAULT empty string';
  END IF;
  IF EXISTS (SELECT 1 FROM public.questions WHERE explanation IS DISTINCT FROM '') THEN
    RAISE EXCEPTION 'historic questions must keep an empty explanation';
  END IF;
  IF NOT public.qj_question_valid('{"question_type":"essay","subject":"科学","stem":[{"type":"text","text":"旧快照"}],"options":[],"blank_count":0,"reference_answer":"答案","rubric":"","knowledge_tags":[]}'::jsonb) THEN
    RAISE EXCEPTION 'old snapshot without explanation must stay valid';
  END IF;
  IF NOT public.qj_question_valid('{"question_type":"essay","subject":"科学","stem":[{"type":"text","text":"旧快照"}],"options":[],"blank_count":0,"reference_answer":"答案","rubric":"","knowledge_tags":[],"explanation":"额外键"}'::jsonb) THEN
    RAISE EXCEPTION 'snapshot explanation key must stay valid';
  END IF;
  IF public.qj_question_valid('{"question_type":"essay","subject":"科学","stem":[{"type":"text","text":"旧快照"}],"options":[],"blank_count":0,"reference_answer":"答案","knowledge_tags":[]}'::jsonb) THEN
    RAISE EXCEPTION 'rubric must remain required';
  END IF;
  IF NOT public.qj_draft_question_valid('{"question_type":null,"subject":"科学","stem":[],"options":[],"blank_count":null,"reference_answer":null,"rubric":"","knowledge_tags":[]}'::jsonb) THEN
    RAISE EXCEPTION 'draft validator must not require explanation';
  END IF;
  SELECT id INTO sample FROM public.questions LIMIT 1;
  IF sample IS NULL THEN
    RAISE EXCEPTION 'expected historic questions';
  END IF;
  BEGIN
    UPDATE public.questions SET explanation = repeat('解', 10001) WHERE id = sample;
    RAISE EXCEPTION 'explanation length check did not fire';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  IF (SELECT explanation FROM public.questions WHERE id = sample) <> '' THEN
    RAISE EXCEPTION 'rejected explanation must not persist';
  END IF;
END $$;
