-- 图片识题任务与题库草稿。旧题、旧卷和已执行迁移不回写。
SET LOCAL timezone = 'UTC';

CREATE TABLE public.question_recognition_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  teacher_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  request_id uuid NOT NULL,
  subject text NOT NULL CHECK (btrim(subject) <> '' AND char_length(subject) <= 64),
  book_id uuid NOT NULL REFERENCES public.knowledge_nodes(id) ON DELETE RESTRICT,
  input_hash char(64) NOT NULL CHECK (input_hash ~ '^[0-9a-f]{64}$'),
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','partially_failed','failed')),
  source_files jsonb NOT NULL CHECK (jsonb_typeof(source_files) = 'array' AND jsonb_array_length(source_files) BETWEEN 1 AND 10),
  items jsonb NOT NULL CHECK (jsonb_typeof(items) = 'array' AND jsonb_array_length(items) BETWEEN 1 AND 10),
  run_id uuid NOT NULL DEFAULT gen_random_uuid(),
  run_kind text NOT NULL DEFAULT 'initial' CHECK (run_kind IN ('initial','retry_failed','recognize','knowledge')),
  run_item_keys jsonb NOT NULL DEFAULT '[]' CHECK (public.qj_string_array(run_item_keys)),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  lease_expires_at timestamptz CHECK (lease_expires_at IS NULL OR isfinite(lease_expires_at)),
  error_json jsonb CHECK (error_json IS NULL OR jsonb_typeof(error_json) = 'object'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  UNIQUE(teacher_id,request_id),
  UNIQUE(id,teacher_id)
);
CREATE INDEX recognition_jobs_queue_idx ON public.question_recognition_jobs(status,created_at,id);
CREATE INDEX recognition_jobs_teacher_idx ON public.question_recognition_jobs(teacher_id,created_at DESC,id);

CREATE FUNCTION public.qj_recognition_jobs_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE book_type text; book_subject text;
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'recognition tasks are retained; physical deletion is not allowed' USING ERRCODE='23514';
  END IF;
  PERFORM public.qj_require_teacher(NEW.teacher_id);
  IF TG_OP='UPDATE' THEN
    IF (NEW.teacher_id,NEW.request_id,NEW.subject,NEW.book_id,NEW.input_hash,NEW.source_files)
       IS DISTINCT FROM
       (OLD.teacher_id,OLD.request_id,OLD.subject,OLD.book_id,OLD.input_hash,OLD.source_files) THEN
      RAISE EXCEPTION 'recognition ownership and input are immutable' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  SELECT node_type,subject INTO book_type,book_subject FROM public.knowledge_nodes WHERE id=NEW.book_id;
  IF book_type IS DISTINCT FROM 'book' OR book_subject IS DISTINCT FROM NEW.subject THEN
    RAISE EXCEPTION 'recognition book must match its subject' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER recognition_jobs_guard BEFORE INSERT OR UPDATE OR DELETE ON public.question_recognition_jobs
  FOR EACH ROW EXECUTE FUNCTION public.qj_recognition_jobs_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.question_recognition_jobs
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

ALTER TABLE public.questions
  DROP CONSTRAINT questions_status_check,
  DROP CONSTRAINT questions_content_valid,
  ALTER COLUMN question_type DROP NOT NULL,
  ALTER COLUMN blank_count DROP NOT NULL,
  ALTER COLUMN reference_answer DROP NOT NULL,
  ALTER COLUMN default_score DROP NOT NULL,
  ADD COLUMN recognition_job_id uuid,
  ADD COLUMN source_item_key text,
  ADD COLUMN confirmed_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  ADD COLUMN confirmed_at timestamptz,
  ADD CONSTRAINT questions_status_check CHECK (status IN ('draft','active','archived')),
  ADD CONSTRAINT question_recognition_source_shape CHECK (
    (recognition_job_id IS NULL AND source_item_key IS NULL) OR
    (recognition_job_id IS NOT NULL AND source_item_key IS NOT NULL AND btrim(source_item_key) <> '' AND char_length(source_item_key) <= 100)),
  ADD CONSTRAINT question_recognition_owner FOREIGN KEY(recognition_job_id,created_by)
    REFERENCES public.question_recognition_jobs(id,teacher_id) ON DELETE RESTRICT,
  ADD CONSTRAINT question_recognition_source_unique UNIQUE(recognition_job_id,source_item_key),
  ADD CONSTRAINT question_confirmation_shape CHECK (
    (confirmed_by IS NULL AND confirmed_at IS NULL) OR
    (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL AND isfinite(confirmed_at)));

CREATE FUNCTION public.qj_draft_blocks_valid(blocks jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE block jsonb;
BEGIN
  IF blocks IS NULL OR jsonb_typeof(blocks) IS DISTINCT FROM 'array' OR jsonb_array_length(blocks)>200 THEN RETURN false; END IF;
  FOR block IN SELECT jsonb_array_elements(blocks) LOOP
    IF jsonb_typeof(block) IS DISTINCT FROM 'object' THEN RETURN false; END IF;
    IF block->>'type'='text' THEN
      IF (block-'type'-'text') <> '{}'::jsonb OR jsonb_typeof(block->'text') IS DISTINCT FROM 'string'
         OR char_length(block->>'text')>50000 THEN RETURN false; END IF;
    ELSIF block->>'type'='image' THEN
      IF (block-'type'-'media_id'-'alt') <> '{}'::jsonb
         OR jsonb_typeof(block->'media_id') IS DISTINCT FROM 'string'
         OR (block->>'media_id') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
         OR (block ? 'alt' AND (jsonb_typeof(block->'alt') IS DISTINCT FROM 'string' OR char_length(block->>'alt')>300)) THEN RETURN false; END IF;
    ELSE RETURN false;
    END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE FUNCTION public.qj_draft_question_valid(content jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE opt jsonb; ids text[] := ARRAY[]::text[]; kind text; blanks jsonb; answer jsonb;
BEGIN
  IF content IS NULL OR jsonb_typeof(content) IS DISTINCT FROM 'object'
    OR NOT content ?& ARRAY['question_type','subject','stem','options','blank_count','reference_answer','rubric','knowledge_tags'] THEN RETURN false; END IF;
  kind:=content->>'question_type'; blanks:=content->'blank_count'; answer:=content->'reference_answer';
  IF (kind IS NOT NULL AND kind NOT IN ('single','multiple','judge','blank','essay'))
     OR jsonb_typeof(content->'subject') IS DISTINCT FROM 'string' OR btrim(content->>'subject')=''
     OR NOT public.qj_draft_blocks_valid(content->'stem')
     OR jsonb_typeof(content->'options') IS DISTINCT FROM 'array' OR jsonb_array_length(content->'options')>20
     OR jsonb_typeof(content->'rubric') IS DISTINCT FROM 'string' OR char_length(content->>'rubric')>10000
     OR NOT public.qj_string_array(content->'knowledge_tags') THEN RETURN false; END IF;
  IF blanks IS DISTINCT FROM 'null'::jsonb AND
     (jsonb_typeof(blanks) IS DISTINCT FROM 'number' OR blanks::text !~ '^[0-9]{1,3}$') THEN RETURN false; END IF;
  IF answer IS DISTINCT FROM 'null'::jsonb THEN
    IF jsonb_typeof(answer)='string' THEN
      IF char_length(answer #>> '{}')>20000 THEN RETURN false; END IF;
    ELSIF NOT public.qj_string_array(answer) OR jsonb_array_length(answer)>999 THEN RETURN false;
    END IF;
  END IF;
  FOR opt IN SELECT jsonb_array_elements(content->'options') LOOP
    IF jsonb_typeof(opt) IS DISTINCT FROM 'object' OR (opt-'id'-'content') <> '{}'::jsonb
      OR jsonb_typeof(opt->'id') IS DISTINCT FROM 'string' OR opt->>'id' !~ '^[A-Za-z0-9_-]{1,16}$'
      OR opt->>'id'=ANY(ids) OR NOT public.qj_draft_blocks_valid(opt->'content') THEN RETURN false; END IF;
    ids:=array_append(ids,opt->>'id');
  END LOOP;
  RETURN cardinality(public.qj_media_ids(content))<=4;
END $$;

ALTER TABLE public.questions ADD CONSTRAINT questions_content_valid CHECK (
  CASE WHEN status='draft' THEN public.qj_draft_question_valid(jsonb_build_object(
    'question_type',question_type,'subject',subject,'stem',stem,'options',options,'blank_count',blank_count,
    'reference_answer',reference_answer,'rubric',rubric,'knowledge_tags',knowledge_tags))
  ELSE question_type IS NOT NULL AND blank_count IS NOT NULL AND reference_answer IS NOT NULL
    AND default_score IS NOT NULL AND public.qj_question_valid(jsonb_build_object(
    'question_type',question_type,'subject',subject,'stem',stem,'options',options,'blank_count',blank_count,
    'reference_answer',reference_answer,'rubric',rubric,'knowledge_tags',knowledge_tags)) END);

CREATE FUNCTION public.qj_draft_check_media(content jsonb) RETURNS void LANGUAGE plpgsql AS $$
DECLARE media uuid;
BEGIN
  IF NOT public.qj_draft_question_valid(content) THEN
    RAISE EXCEPTION 'invalid draft structure' USING ERRCODE='23514';
  END IF;
  FOREACH media IN ARRAY public.qj_media_ids(content) LOOP
    PERFORM id FROM public.media_files WHERE id=media FOR KEY SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'draft refers to missing media' USING ERRCODE='23503'; END IF;
  END LOOP;
END $$;

-- Confirmation is a fresh selection; draft associations have no inactive-history exemption.
CREATE FUNCTION public.qj_confirm_knowledge(question uuid, question_subject text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE count_points integer; ancestor record; root_subject text;
BEGIN
  SELECT count(*) INTO count_points FROM public.question_knowledge_links WHERE question_id=question;
  IF count_points NOT BETWEEN 1 AND 20 THEN
    RAISE EXCEPTION 'confirmation requires 1 to 20 knowledge points' USING ERRCODE='23514';
  END IF;
  FOR ancestor IN
    WITH RECURSIVE chain AS (
      SELECT p.id,p.parent_id FROM public.question_knowledge_links k JOIN public.knowledge_nodes p ON p.id=k.point_id WHERE k.question_id=question
      UNION
      SELECT n.id,n.parent_id FROM public.knowledge_nodes n JOIN chain c ON n.id=c.parent_id
    ) SELECT n.id,n.node_type,n.status,n.subject FROM public.knowledge_nodes n JOIN chain c ON c.id=n.id ORDER BY n.id FOR SHARE OF n
  LOOP
    IF ancestor.status<>'active' OR (ancestor.node_type='book' AND ancestor.subject IS DISTINCT FROM question_subject) THEN
      RAISE EXCEPTION 'all confirmation knowledge ancestors must be active and match subject' USING ERRCODE='23514';
    END IF;
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION public.qj_questions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE content jsonb;
BEGIN
  IF TG_OP='DELETE' THEN
    IF OLD.status<>'draft' THEN RAISE EXCEPTION 'only draft questions can be deleted' USING ERRCODE='23514'; END IF;
    -- The service already holds teacher -> job -> question locks and records
    -- this tombstone before DELETE. Check without taking a reverse job lock.
    IF OLD.recognition_job_id IS NOT NULL AND NOT EXISTS (
      SELECT FROM public.question_recognition_jobs j
      CROSS JOIN LATERAL jsonb_array_elements(j.items) item
      WHERE j.id=OLD.recognition_job_id AND j.teacher_id=OLD.created_by
        AND item->>'itemKey'=OLD.source_item_key AND item->>'status'='discarded'
        AND item->>'discardedQuestionId'=OLD.id::text AND item->'questionId'='null'::jsonb
    ) THEN
      RAISE EXCEPTION 'record the exact recognition source discard before deleting its draft' USING ERRCODE='23514';
    END IF;
    RETURN OLD;
  END IF;
  PERFORM public.qj_require_teacher(NEW.created_by);
  IF TG_OP='INSERT' THEN
    IF NEW.confirmed_by IS NOT NULL OR NEW.confirmed_at IS NOT NULL THEN
      RAISE EXCEPTION 'confirmation fields are established by draft activation only' USING ERRCODE='23514';
    END IF;
    IF NEW.recognition_job_id IS NOT NULL AND NEW.status<>'draft' THEN
      RAISE EXCEPTION 'recognized questions start as drafts' USING ERRCODE='23514';
    END IF;
  ELSE
    IF (NEW.created_by,NEW.recognition_job_id,NEW.source_item_key) IS DISTINCT FROM
       (OLD.created_by,OLD.recognition_job_id,OLD.source_item_key) THEN
      RAISE EXCEPTION 'question ownership and recognition source are immutable' USING ERRCODE='23514';
    END IF;
    IF (OLD.status='draft' AND NEW.status NOT IN ('draft','active')) OR
       (OLD.status IN ('active','archived') AND NEW.status NOT IN ('active','archived')) THEN
      RAISE EXCEPTION 'question state transition is not allowed' USING ERRCODE='23514';
    END IF;
    IF OLD.status='draft' AND NEW.status='active' THEN
      PERFORM public.qj_confirm_knowledge(NEW.id,NEW.subject);
      NEW.confirmed_by:=NEW.created_by; NEW.confirmed_at:=clock_timestamp();
    ELSIF (NEW.confirmed_by,NEW.confirmed_at) IS DISTINCT FROM (OLD.confirmed_by,OLD.confirmed_at) THEN
      RAISE EXCEPTION 'confirmation history is immutable' USING ERRCODE='23514';
    END IF;
  END IF;
  content:=jsonb_build_object('question_type',NEW.question_type,'subject',NEW.subject,
    'stem',NEW.stem,'options',NEW.options,'blank_count',NEW.blank_count,'reference_answer',NEW.reference_answer,
    'rubric',NEW.rubric,'knowledge_tags',NEW.knowledge_tags);
  IF NEW.status='draft' THEN
    IF NEW.confirmed_by IS NOT NULL OR NEW.confirmed_at IS NOT NULL THEN
      RAISE EXCEPTION 'draft is not confirmed' USING ERRCODE='23514';
    END IF;
    PERFORM public.qj_draft_check_media(content);
  ELSE
    PERFORM public.qj_check_media(content);
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER questions_guard ON public.questions;
CREATE TRIGGER questions_guard BEFORE INSERT OR UPDATE OR DELETE ON public.questions
  FOR EACH ROW EXECUTE FUNCTION public.qj_questions_guard();

CREATE OR REPLACE FUNCTION public.qj_knowledge_question_valid(question uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE question_subject text; question_status text; link_count integer; subjects_match boolean;
BEGIN
  SELECT subject,status INTO question_subject,question_status FROM public.questions WHERE id=question FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  SELECT count(*),bool_and(b.subject=question_subject) INTO link_count,subjects_match
    FROM public.question_knowledge_links k
    JOIN public.knowledge_nodes p ON p.id=k.point_id
    JOIN public.knowledge_nodes l ON l.id=p.parent_id
    JOIN public.knowledge_nodes u ON u.id=l.parent_id
    JOIN public.knowledge_nodes b ON b.id=u.parent_id
    WHERE k.question_id=question;
  IF (question_status='draft' AND link_count>20) OR
     (question_status<>'draft' AND link_count NOT BETWEEN 1 AND 20) OR
     (link_count>0 AND subjects_match IS DISTINCT FROM true) THEN
    RAISE EXCEPTION 'question knowledge count or subject is invalid for its state' USING ERRCODE='23514';
  END IF;
END $$;

-- Existing paper snapshots stay complete; no new source may be an unconfirmed draft.
-- Archived sources remain usable when preserving/copying an existing frozen snapshot.
CREATE FUNCTION public.qj_paper_source_draft_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.source_question_id IS NOT NULL THEN
    PERFORM id FROM public.questions WHERE id=NEW.source_question_id AND status='draft' FOR KEY SHARE;
    IF FOUND THEN RAISE EXCEPTION 'draft questions cannot be paper sources' USING ERRCODE='23514'; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER paper_items_source_draft_guard BEFORE INSERT OR UPDATE ON public.paper_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_paper_source_draft_guard();

COMMENT ON TABLE public.question_recognition_jobs IS '图片识题任务：原图、AI原始结果与建议；教师唯一编辑副本保存在questions';
COMMENT ON COLUMN public.questions.recognition_job_id IS '识题来源任务，与source_item_key唯一；无来源的历史题保持NULL';
COMMENT ON COLUMN public.questions.source_item_key IS '服务器在接收源图时分配的稳定来源项，不由模型生成';
COMMENT ON COLUMN public.questions.confirmed_at IS '草稿首次转可用的服务器时间；旧题不回填';
REVOKE ALL ON public.question_recognition_jobs FROM PUBLIC;
GRANT SELECT,INSERT,UPDATE ON public.question_recognition_jobs TO qingjuan_app;
REVOKE DELETE,TRUNCATE ON public.question_recognition_jobs FROM qingjuan_app;
