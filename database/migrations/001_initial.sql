-- 青卷 v1：10 张业务表。事务边界与迁移校验由运行器管理。
-- 此文件只建结构，不插入演示账号、学生或业务记录。
SET LOCAL timezone = 'UTC';

CREATE FUNCTION public.qj_string_array(value jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE item jsonb;
BEGIN
  IF value IS NULL OR jsonb_typeof(value) <> 'array' THEN RETURN false; END IF;
  FOR item IN SELECT jsonb_array_elements(value) LOOP
    IF jsonb_typeof(item) <> 'string' THEN RETURN false; END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE FUNCTION public.qj_blocks_valid(blocks jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE block jsonb; meaningful boolean := false;
BEGIN
  IF blocks IS NULL OR jsonb_typeof(blocks) <> 'array' THEN RETURN false; END IF;
  FOR block IN SELECT jsonb_array_elements(blocks) LOOP
    IF jsonb_typeof(block) <> 'object' THEN RETURN false; END IF;
    IF block->>'type' = 'text' THEN
      IF jsonb_typeof(block->'text') IS DISTINCT FROM 'string' THEN RETURN false; END IF;
      meaningful := meaningful OR btrim(block->>'text') <> '';
    ELSIF block->>'type' = 'image' THEN
      IF jsonb_typeof(block->'media_id') IS DISTINCT FROM 'string'
         OR (block->>'media_id') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
         OR (block ? 'alt' AND jsonb_typeof(block->'alt') <> 'string') THEN RETURN false; END IF;
      meaningful := true;
    ELSE RETURN false;
    END IF;
  END LOOP;
  RETURN meaningful;
END $$;

-- 仅在通过块结构校验后使用；相同文件重复出现只算一张图。
CREATE FUNCTION public.qj_media_ids(content jsonb) RETURNS uuid[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT coalesce(array_agg(DISTINCT (block->>'media_id')::uuid), ARRAY[]::uuid[])
  FROM (
    SELECT jsonb_array_elements(content->'stem') AS block
    UNION ALL
    SELECT jsonb_array_elements(opt->'content')
    FROM jsonb_array_elements(content->'options') AS opt
  ) AS blocks WHERE block->>'type' = 'image'
$$;

CREATE FUNCTION public.qj_question_valid(content jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE opt jsonb; item jsonb; option_ids text[] := ARRAY[]::text[];
        answer_ids text[] := ARRAY[]::text[]; kind text; blanks integer;
BEGIN
  IF content IS NULL OR jsonb_typeof(content) <> 'object'
     OR NOT content ?& ARRAY['question_type','subject','stem','options','blank_count',
                             'reference_answer','rubric','knowledge_tags'] THEN RETURN false; END IF;
  kind := content->>'question_type';
  IF kind IS NULL OR kind NOT IN ('single','multiple','judge','blank','essay')
     OR jsonb_typeof(content->'subject') IS DISTINCT FROM 'string'
     OR btrim(content->>'subject') = ''
     OR NOT public.qj_blocks_valid(content->'stem')
     OR jsonb_typeof(content->'options') IS DISTINCT FROM 'array'
     OR jsonb_typeof(content->'blank_count') IS DISTINCT FROM 'number'
     OR (content->>'blank_count') !~ '^[0-9]{1,3}$'
     OR jsonb_typeof(content->'rubric') IS DISTINCT FROM 'string'
     OR NOT public.qj_string_array(content->'knowledge_tags') THEN RETURN false; END IF;
  blanks := (content->>'blank_count')::integer;
  FOR item IN SELECT jsonb_array_elements(content->'knowledge_tags') LOOP
    IF btrim(item #>> '{}') = '' THEN RETURN false; END IF;
  END LOOP;
  FOR opt IN SELECT jsonb_array_elements(content->'options') LOOP
    IF jsonb_typeof(opt) <> 'object'
       OR jsonb_typeof(opt->'id') IS DISTINCT FROM 'string'
       OR btrim(opt->>'id') = '' OR opt->>'id' = ANY(option_ids)
       OR NOT public.qj_blocks_valid(opt->'content') THEN RETURN false; END IF;
    option_ids := array_append(option_ids, opt->>'id');
  END LOOP;
  IF cardinality(public.qj_media_ids(content)) > 4 THEN RETURN false; END IF;
  IF kind IN ('single','multiple') THEN
    IF cardinality(option_ids) < 2 OR blanks <> 0 THEN RETURN false; END IF;
    IF kind = 'single' THEN
      RETURN jsonb_typeof(content->'reference_answer') = 'string'
             AND (content->>'reference_answer') = ANY(option_ids);
    END IF;
    IF NOT public.qj_string_array(content->'reference_answer')
       OR jsonb_array_length(content->'reference_answer') = 0 THEN RETURN false; END IF;
    FOR item IN SELECT jsonb_array_elements(content->'reference_answer') LOOP
      IF NOT (item #>> '{}') = ANY(option_ids) OR (item #>> '{}') = ANY(answer_ids) THEN RETURN false; END IF;
      answer_ids := array_append(answer_ids, item #>> '{}');
    END LOOP;
    RETURN true;
  END IF;
  IF cardinality(option_ids) <> 0 THEN RETURN false; END IF;
  IF kind = 'blank' THEN
    RETURN blanks > 0 AND public.qj_string_array(content->'reference_answer')
           AND jsonb_array_length(content->'reference_answer') = blanks;
  END IF;
  IF blanks <> 0 OR jsonb_typeof(content->'reference_answer') IS DISTINCT FROM 'string' THEN RETURN false; END IF;
  RETURN kind = 'essay' OR content->>'reference_answer' IN ('true','false');
END $$;

CREATE FUNCTION public.qj_answer_valid(answer jsonb, content jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE kind text := content->>'question_type'; item jsonb;
        seen text[] := ARRAY[]::text[]; ids text[];
BEGIN
  IF answer IS NULL THEN RETURN false; END IF;
  SELECT coalesce(array_agg(opt->>'id'),ARRAY[]::text[]) INTO ids
    FROM jsonb_array_elements(content->'options') AS opt;
  IF kind = 'multiple' THEN
    IF NOT public.qj_string_array(answer) THEN RETURN false; END IF;
    FOR item IN SELECT jsonb_array_elements(answer) LOOP
      IF NOT (item #>> '{}') = ANY(ids) OR (item #>> '{}') = ANY(seen) THEN RETURN false; END IF;
      seen := array_append(seen,item #>> '{}');
    END LOOP;
    RETURN true;
  ELSIF kind = 'blank' THEN
    RETURN public.qj_string_array(answer)
       AND jsonb_array_length(answer) = (content->>'blank_count')::integer;
  END IF;
  IF jsonb_typeof(answer) <> 'string' THEN RETURN false; END IF;
  IF kind = 'single' THEN RETURN answer #>> '{}' = '' OR (answer #>> '{}') = ANY(ids); END IF;
  IF kind = 'judge' THEN RETURN answer #>> '{}' IN ('','true','false'); END IF;
  RETURN kind = 'essay';
END $$;

CREATE FUNCTION public.qj_touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.id IS DISTINCT FROM OLD.id THEN
    RAISE EXCEPTION 'record id is immutable' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'creation time is immutable' USING ERRCODE = '23514';
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE TABLE public.users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (btrim(name) <> ''),
  login_name text NOT NULL CHECK (btrim(login_name) <> '' AND login_name = btrim(login_name)),
  password_hash text NOT NULL CHECK (btrim(password_hash) <> ''),
  role text NOT NULL CHECK (role IN ('teacher','student')),
  identity_number text UNIQUE CHECK (identity_number IS NULL OR btrim(identity_number) <> ''),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT users_student_number_required CHECK (role <> 'student' OR identity_number IS NOT NULL)
);
CREATE UNIQUE INDEX users_login_name_ci_key ON public.users (lower(login_name));

CREATE TABLE public.classes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (btrim(name) <> ''),
  school_year text NOT NULL CHECK (school_year ~ '^[0-9]{4}-[0-9]{4}$'),
  grade_level smallint NOT NULL CHECK (grade_level BETWEEN 1 AND 12),
  class_number smallint NOT NULL CHECK (class_number > 0),
  managed_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT classes_year_grade_number_key UNIQUE (school_year,grade_level,class_number)
);
CREATE INDEX classes_manager_idx ON public.classes(managed_by);
CREATE INDEX classes_year_grade_idx ON public.classes(school_year,grade_level);

CREATE TABLE public.class_members (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  class_id uuid NOT NULL REFERENCES public.classes(id) ON DELETE RESTRICT,
  user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  subject text CHECK (subject IS NULL OR btrim(subject) <> ''),
  joined_at timestamptz NOT NULL DEFAULT now(),
  left_at timestamptz CHECK (left_at IS NULL OR left_at >= joined_at),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX class_members_active_key
  ON public.class_members(class_id,user_id,coalesce(subject,'')) WHERE left_at IS NULL;
CREATE INDEX class_members_user_idx ON public.class_members(user_id,class_id);

CREATE TABLE public.media_files (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  original_name text NOT NULL CHECK (btrim(original_name) <> ''),
  storage_key text NOT NULL UNIQUE CHECK (btrim(storage_key) <> ''),
  mime_type text NOT NULL CHECK (mime_type IN ('image/png','image/jpeg','image/webp')),
  size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 5242880),
  uploaded_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX media_files_uploader_idx ON public.media_files(uploaded_by);

CREATE TABLE public.questions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  question_type text NOT NULL CHECK (question_type IN ('single','multiple','judge','blank','essay')),
  subject text NOT NULL CHECK (btrim(subject) <> ''),
  stem jsonb NOT NULL,
  options jsonb NOT NULL DEFAULT '[]',
  blank_count smallint NOT NULL DEFAULT 0 CHECK (blank_count BETWEEN 0 AND 999),
  reference_answer jsonb NOT NULL,
  rubric text NOT NULL DEFAULT '',
  knowledge_tags jsonb NOT NULL DEFAULT '[]',
  default_score numeric(8,2) NOT NULL CHECK (default_score > 0 AND default_score <> 'NaN'::numeric),
  created_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT questions_content_valid CHECK (public.qj_question_valid(jsonb_build_object(
    'question_type',question_type,'subject',subject,'stem',stem,'options',options,'blank_count',blank_count,
    'reference_answer',reference_answer,'rubric',rubric,'knowledge_tags',knowledge_tags)))
);
CREATE INDEX questions_owner_subject_type_idx ON public.questions(created_by,subject,question_type);
CREATE INDEX questions_tags_idx ON public.questions USING gin(knowledge_tags);

CREATE TABLE public.papers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  title text NOT NULL CHECK (btrim(title) <> ''),
  subject text NOT NULL CHECK (btrim(subject) <> ''),
  description text NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','locked','archived')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX papers_owner_status_idx ON public.papers(created_by,status);

CREATE TABLE public.paper_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  paper_id uuid NOT NULL REFERENCES public.papers(id) ON DELETE RESTRICT,
  source_question_id uuid REFERENCES public.questions(id) ON DELETE RESTRICT,
  sort_order integer NOT NULL CHECK (sort_order > 0),
  score numeric(8,2) NOT NULL CHECK (score > 0 AND score <> 'NaN'::numeric),
  question_snapshot jsonb NOT NULL CHECK (public.qj_question_valid(question_snapshot)),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT paper_items_order_key UNIQUE(paper_id,sort_order) DEFERRABLE INITIALLY IMMEDIATE
);
CREATE INDEX paper_items_source_idx ON public.paper_items(source_question_id);
CREATE INDEX paper_items_tags_idx ON public.paper_items USING gin ((question_snapshot->'knowledge_tags'));

CREATE TABLE public.tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  paper_id uuid NOT NULL REFERENCES public.papers(id) ON DELETE RESTRICT,
  title text NOT NULL CHECK (btrim(title) <> ''),
  instructions text NOT NULL DEFAULT '',
  published_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  published_at timestamptz NOT NULL DEFAULT now(),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  closed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT tasks_closed_time CHECK (
    (status = 'open' AND closed_at IS NULL) OR
    (status = 'closed' AND closed_at IS NOT NULL AND closed_at >= published_at))
);
CREATE INDEX tasks_teacher_status_time_idx ON public.tasks(published_by,status,published_at DESC);
CREATE INDEX tasks_paper_idx ON public.tasks(paper_id);

CREATE TABLE public.task_students (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id uuid NOT NULL REFERENCES public.tasks(id) ON DELETE RESTRICT,
  student_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  student_name_snapshot text NOT NULL CHECK (btrim(student_name_snapshot) <> ''),
  student_number_snapshot text NOT NULL CHECK (btrim(student_number_snapshot) <> ''),
  class_id uuid NOT NULL REFERENCES public.classes(id) ON DELETE RESTRICT,
  class_name_snapshot text NOT NULL CHECK (btrim(class_name_snapshot) <> ''),
  school_year_snapshot text NOT NULL CHECK (school_year_snapshot ~ '^[0-9]{4}-[0-9]{4}$'),
  grade_level_snapshot smallint NOT NULL CHECK (grade_level_snapshot BETWEEN 1 AND 12),
  status text NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started','draft','submitted')),
  started_at timestamptz,
  saved_at timestamptz,
  submitted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT task_students_task_student_key UNIQUE(task_id,student_id),
  CONSTRAINT task_students_state_times CHECK (
    (status = 'not_started' AND started_at IS NULL AND saved_at IS NULL AND submitted_at IS NULL) OR
    (status = 'draft' AND started_at IS NOT NULL AND submitted_at IS NULL) OR
    (status = 'submitted' AND started_at IS NOT NULL AND submitted_at IS NOT NULL)),
  CONSTRAINT task_students_time_order CHECK (
    (saved_at IS NULL OR saved_at >= started_at) AND
    (submitted_at IS NULL OR submitted_at >= started_at) AND
    (saved_at IS NULL OR submitted_at IS NULL OR saved_at <= submitted_at))
);
CREATE INDEX task_students_student_idx ON public.task_students(student_id,task_id);
CREATE INDEX task_students_collection_idx ON public.task_students(task_id,class_id,status);
CREATE INDEX task_students_grade_idx ON public.task_students(school_year_snapshot,grade_level_snapshot,class_id);

CREATE TABLE public.answer_records (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_student_id uuid NOT NULL REFERENCES public.task_students(id) ON DELETE RESTRICT,
  paper_item_id uuid NOT NULL REFERENCES public.paper_items(id) ON DELETE RESTRICT,
  answer_content jsonb NOT NULL,
  score numeric(8,2) CHECK (score IS NULL OR (score >= 0 AND score <> 'NaN'::numeric)),
  comment text NOT NULL DEFAULT '',
  graded_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  graded_at timestamptz,
  grading_source text CHECK (grading_source IN ('auto','teacher')),
  grading_draft jsonb,
  version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT answer_records_student_item_key UNIQUE(task_student_id,paper_item_id),
  CONSTRAINT answer_records_formal_grade_complete CHECK (
    (score IS NULL AND comment = '' AND graded_by IS NULL AND graded_at IS NULL AND grading_source IS NULL)
    OR (score IS NOT NULL AND graded_at IS NOT NULL AND grading_source IS NOT NULL AND
       ((grading_source = 'auto' AND graded_by IS NULL) OR
        (grading_source = 'teacher' AND graded_by IS NOT NULL))))
);
CREATE INDEX answer_records_item_idx ON public.answer_records(paper_item_id,task_student_id);
CREATE INDEX answer_records_pending_idx ON public.answer_records(task_student_id) WHERE score IS NULL;

CREATE FUNCTION public.qj_require_teacher(actor uuid) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT FROM public.users WHERE id = actor AND role = 'teacher') THEN
    RAISE EXCEPTION 'a teacher user is required' USING ERRCODE = '23514';
  END IF;
END $$;

CREATE FUNCTION public.qj_users_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.role IS DISTINCT FROM OLD.role THEN
    RAISE EXCEPTION 'user role is immutable in v1' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER users_guard BEFORE UPDATE ON public.users FOR EACH ROW EXECUTE FUNCTION public.qj_users_guard();

CREATE FUNCTION public.qj_classes_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM public.qj_require_teacher(NEW.managed_by);
  IF TG_OP = 'UPDATE' AND (NEW.school_year,NEW.grade_level,NEW.class_number)
      IS DISTINCT FROM (OLD.school_year,OLD.grade_level,OLD.class_number) THEN
    RAISE EXCEPTION 'class year, grade and number are immutable; create a new class' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER classes_guard BEFORE INSERT OR UPDATE ON public.classes FOR EACH ROW EXECUTE FUNCTION public.qj_classes_guard();

CREATE FUNCTION public.qj_class_members_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE member_role text; year_value text;
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.class_id,NEW.user_id,NEW.subject,NEW.joined_at)
      IS DISTINCT FROM (OLD.class_id,OLD.user_id,OLD.subject,OLD.joined_at) THEN
    RAISE EXCEPTION 'membership identity is immutable; close it and create a new relation' USING ERRCODE = '23514';
  END IF;
  SELECT role INTO member_role FROM public.users WHERE id = NEW.user_id FOR UPDATE;
  IF member_role = 'teacher' AND NEW.subject IS NULL THEN
    RAISE EXCEPTION 'teacher membership needs a subject' USING ERRCODE = '23514';
  ELSIF member_role = 'student' THEN
    IF NEW.subject IS NOT NULL THEN RAISE EXCEPTION 'student membership has no teaching subject' USING ERRCODE = '23514'; END IF;
    SELECT school_year INTO year_value FROM public.classes WHERE id = NEW.class_id;
    IF NEW.left_at IS NULL AND EXISTS (
      SELECT FROM public.class_members m JOIN public.classes c ON c.id=m.class_id
      WHERE m.user_id=NEW.user_id AND m.left_at IS NULL AND c.school_year=year_value AND m.id<>NEW.id
    ) THEN RAISE EXCEPTION 'a student has only one active class in a school year' USING ERRCODE = '23514'; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER class_members_guard BEFORE INSERT OR UPDATE ON public.class_members FOR EACH ROW EXECUTE FUNCTION public.qj_class_members_guard();

CREATE FUNCTION public.qj_media_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN PERFORM public.qj_require_teacher(NEW.uploaded_by); RETURN NEW; END IF;
  IF TG_OP = 'UPDATE' THEN
    IF (to_jsonb(NEW)-'updated_at') IS DISTINCT FROM (to_jsonb(OLD)-'updated_at') THEN
      RAISE EXCEPTION 'media metadata is immutable; create a new media id' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  IF EXISTS (SELECT FROM public.questions q WHERE OLD.id=ANY(public.qj_media_ids(jsonb_build_object('stem',q.stem,'options',q.options))))
     OR EXISTS (SELECT FROM public.paper_items p WHERE OLD.id=ANY(public.qj_media_ids(p.question_snapshot))) THEN
    RAISE EXCEPTION 'media is still referenced by a question or paper' USING ERRCODE = '23503';
  END IF;
  RETURN OLD;
END $$;
CREATE TRIGGER media_files_guard BEFORE INSERT OR UPDATE OR DELETE ON public.media_files FOR EACH ROW EXECUTE FUNCTION public.qj_media_guard();

CREATE FUNCTION public.qj_check_media(content jsonb) RETURNS void LANGUAGE plpgsql AS $$
DECLARE media uuid;
BEGIN
  IF NOT public.qj_question_valid(content) THEN RAISE EXCEPTION 'invalid question content' USING ERRCODE = '23514'; END IF;
  FOREACH media IN ARRAY public.qj_media_ids(content) LOOP
    -- Lock the metadata while adding a JSON reference, so concurrent deletion cannot pass unnoticed.
    PERFORM id FROM public.media_files WHERE id=media FOR KEY SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'question refers to missing media %', media USING ERRCODE = '23503'; END IF;
  END LOOP;
END $$;

CREATE FUNCTION public.qj_questions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM public.qj_require_teacher(NEW.created_by);
  PERFORM public.qj_check_media(jsonb_build_object('question_type',NEW.question_type,'subject',NEW.subject,
    'stem',NEW.stem,'options',NEW.options,'blank_count',NEW.blank_count,'reference_answer',NEW.reference_answer,
    'rubric',NEW.rubric,'knowledge_tags',NEW.knowledge_tags));
  RETURN NEW;
END $$;
CREATE TRIGGER questions_guard BEFORE INSERT OR UPDATE ON public.questions FOR EACH ROW EXECUTE FUNCTION public.qj_questions_guard();

CREATE FUNCTION public.qj_papers_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN RAISE EXCEPTION 'locked or archived papers cannot be deleted' USING ERRCODE = '23514'; END IF;
    RETURN OLD;
  END IF;
  PERFORM public.qj_require_teacher(NEW.created_by);
  IF TG_OP = 'INSERT' AND NEW.status <> 'draft' THEN
    RAISE EXCEPTION 'new papers start as drafts' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status <> 'draft' THEN
      IF (to_jsonb(NEW)-ARRAY['status','updated_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','updated_at'])
         OR NEW.status NOT IN ('locked','archived') OR (OLD.status='archived' AND NEW.status<>'archived') THEN
        RAISE EXCEPTION 'published paper is immutable; copy it for editing' USING ERRCODE = '23514';
      END IF;
    END IF;
    IF OLD.status='draft' AND NEW.status='locked' AND NOT EXISTS (SELECT FROM public.paper_items WHERE paper_id=NEW.id) THEN
      RAISE EXCEPTION 'cannot lock an empty paper' USING ERRCODE = '23514';
    END IF;
    IF NEW.subject IS DISTINCT FROM OLD.subject AND EXISTS (
      SELECT FROM public.paper_items WHERE paper_id=NEW.id AND question_snapshot->>'subject' <> NEW.subject
    ) THEN RAISE EXCEPTION 'paper and item subjects must agree' USING ERRCODE = '23514'; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER papers_guard BEFORE INSERT OR UPDATE OR DELETE ON public.papers FOR EACH ROW EXECUTE FUNCTION public.qj_papers_guard();

CREATE FUNCTION public.qj_paper_items_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent public.papers%ROWTYPE;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.paper_id IS DISTINCT FROM OLD.paper_id THEN
    RAISE EXCEPTION 'paper item cannot move to another paper' USING ERRCODE = '23514';
  END IF;
  SELECT * INTO parent FROM public.papers WHERE id=CASE WHEN TG_OP='DELETE' THEN OLD.paper_id ELSE NEW.paper_id END FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'paper does not exist' USING ERRCODE = '23503'; END IF;
  IF parent.status <> 'draft' THEN RAISE EXCEPTION 'items of a locked or archived paper are immutable' USING ERRCODE = '23514'; END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  IF NEW.question_snapshot->>'subject' IS DISTINCT FROM parent.subject THEN
    RAISE EXCEPTION 'paper and item subjects must agree' USING ERRCODE = '23514';
  END IF;
  PERFORM public.qj_check_media(NEW.question_snapshot);
  RETURN NEW;
END $$;
CREATE TRIGGER paper_items_guard BEFORE INSERT OR UPDATE OR DELETE ON public.paper_items FOR EACH ROW EXECUTE FUNCTION public.qj_paper_items_guard();

CREATE FUNCTION public.qj_tasks_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE paper_status text;
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'published tasks cannot be deleted' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' THEN
    IF (to_jsonb(NEW)-ARRAY['status','closed_at','updated_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','closed_at','updated_at'])
       OR (OLD.status='closed' AND (NEW.status,NEW.closed_at) IS DISTINCT FROM (OLD.status,OLD.closed_at)) THEN
      RAISE EXCEPTION 'task publication is immutable and closed tasks cannot reopen' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  PERFORM public.qj_require_teacher(NEW.published_by);
  SELECT status INTO paper_status FROM public.papers WHERE id=NEW.paper_id FOR UPDATE;
  IF paper_status IS DISTINCT FROM 'locked' THEN RAISE EXCEPTION 'task requires a locked paper' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tasks_guard BEFORE INSERT OR UPDATE OR DELETE ON public.tasks FOR EACH ROW EXECUTE FUNCTION public.qj_tasks_guard();

CREATE FUNCTION public.qj_task_students_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE task_status text; paper uuid;
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'published recipient records cannot be deleted' USING ERRCODE='23514'; END IF;
  SELECT status,paper_id INTO task_status,paper FROM public.tasks WHERE id=NEW.task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'task does not exist' USING ERRCODE='23503'; END IF;
  IF TG_OP='INSERT' THEN
    IF task_status<>'open' OR NEW.status<>'not_started' THEN RAISE EXCEPTION 'new recipients require an open task and not_started state' USING ERRCODE='23514'; END IF;
    IF NOT EXISTS (SELECT FROM public.users WHERE id=NEW.student_id AND role='student') THEN
      RAISE EXCEPTION 'recipient must be a student' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF (to_jsonb(NEW)-ARRAY['status','started_at','saved_at','submitted_at','updated_at'])
      IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','started_at','saved_at','submitted_at','updated_at']) THEN
    RAISE EXCEPTION 'recipient identity and publication snapshots are immutable' USING ERRCODE='23514';
  END IF;
  IF OLD.status='submitted' THEN RAISE EXCEPTION 'submitted recipient record is read only' USING ERRCODE='23514'; END IF;
  IF task_status<>'open' THEN RAISE EXCEPTION 'closed task does not accept student writes' USING ERRCODE='23514'; END IF;
  IF OLD.status='draft' AND NEW.status='not_started' THEN RAISE EXCEPTION 'attempt cannot return to not_started' USING ERRCODE='23514'; END IF;
  IF OLD.started_at IS NOT NULL AND NEW.started_at IS DISTINCT FROM OLD.started_at THEN
    RAISE EXCEPTION 'attempt start time is immutable' USING ERRCODE='23514';
  END IF;
  IF NEW.status='submitted' AND (
    SELECT count(*) FROM public.answer_records WHERE task_student_id=NEW.id
  ) <> (SELECT count(*) FROM public.paper_items WHERE paper_id=paper) THEN
    RAISE EXCEPTION 'submission must include an answer record for every paper item, including blanks' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER task_students_guard BEFORE INSERT OR UPDATE OR DELETE ON public.task_students FOR EACH ROW EXECUTE FUNCTION public.qj_task_students_guard();

CREATE FUNCTION public.qj_answer_records_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE recipient public.task_students%ROWTYPE; task_row public.tasks%ROWTYPE;
        item public.paper_items%ROWTYPE; draft_score numeric; draft_author uuid;
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'answer records are retained; save an empty answer instead' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' THEN
    IF (NEW.task_student_id,NEW.paper_item_id) IS DISTINCT FROM (OLD.task_student_id,OLD.paper_item_id) THEN
      RAISE EXCEPTION 'answer identity is immutable' USING ERRCODE='23514';
    END IF;
    IF NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'answer version must increment by one' USING ERRCODE='40001'; END IF;
  ELSIF NEW.version<>1 THEN RAISE EXCEPTION 'answer starts at version one' USING ERRCODE='23514'; END IF;
  SELECT t.* INTO task_row FROM public.tasks t JOIN public.task_students s ON s.task_id=t.id WHERE s.id=NEW.task_student_id FOR UPDATE OF t;
  IF NOT FOUND THEN RAISE EXCEPTION 'student task does not exist' USING ERRCODE='23503'; END IF;
  SELECT * INTO recipient FROM public.task_students WHERE id=NEW.task_student_id FOR UPDATE;
  SELECT * INTO item FROM public.paper_items WHERE id=NEW.paper_item_id;
  IF NOT FOUND OR item.paper_id<>task_row.paper_id THEN RAISE EXCEPTION 'answer item does not belong to this task paper' USING ERRCODE='23514'; END IF;
  IF recipient.status<>'submitted' AND task_row.status<>'open' THEN
    RAISE EXCEPTION 'closed task does not accept draft writes, including unchanged autosaves' USING ERRCODE='23514';
  END IF;
  IF NOT public.qj_answer_valid(NEW.answer_content,item.question_snapshot) THEN RAISE EXCEPTION 'answer shape does not match question type' USING ERRCODE='23514'; END IF;
  IF TG_OP='INSERT' OR NEW.answer_content IS DISTINCT FROM OLD.answer_content THEN
    IF recipient.status<>'draft' OR task_row.status<>'open' THEN RAISE EXCEPTION 'student answers require an open task and draft attempt' USING ERRCODE='23514'; END IF;
  END IF;
  IF (NEW.score IS NOT NULL OR NEW.grading_draft IS NOT NULL) AND recipient.status<>'submitted' THEN
    RAISE EXCEPTION 'only submitted answers can be graded' USING ERRCODE='23514';
  END IF;
  IF NEW.score > item.score THEN RAISE EXCEPTION 'score exceeds item maximum' USING ERRCODE='23514'; END IF;
  IF NEW.graded_by IS NOT NULL THEN PERFORM public.qj_require_teacher(NEW.graded_by); END IF;
  IF NEW.grading_draft IS NOT NULL THEN
    IF jsonb_typeof(NEW.grading_draft)<>'object'
       OR NOT NEW.grading_draft ?& ARRAY['score','comment','author_id','saved_at']
       OR jsonb_typeof(NEW.grading_draft->'score') NOT IN ('number','null')
       OR jsonb_typeof(NEW.grading_draft->'comment') IS DISTINCT FROM 'string'
       OR jsonb_typeof(NEW.grading_draft->'author_id') IS DISTINCT FROM 'string'
       OR jsonb_typeof(NEW.grading_draft->'saved_at') IS DISTINCT FROM 'string' THEN
      RAISE EXCEPTION 'invalid grading draft' USING ERRCODE='23514';
    END IF;
    BEGIN
      draft_author := (NEW.grading_draft->>'author_id')::uuid;
      PERFORM (NEW.grading_draft->>'saved_at')::timestamptz;
      draft_score := (NEW.grading_draft->>'score')::numeric;
    EXCEPTION WHEN invalid_text_representation OR invalid_datetime_format OR datetime_field_overflow THEN
      RAISE EXCEPTION 'invalid draft author, timestamp or score' USING ERRCODE='23514';
    END;
    PERFORM public.qj_require_teacher(draft_author);
    IF draft_score IS NOT NULL AND (draft_score<0 OR draft_score>item.score OR draft_score='NaN'::numeric OR scale(draft_score)>2) THEN
      RAISE EXCEPTION 'draft score outside range or precision' USING ERRCODE='23514';
    END IF;
  END IF;
  IF TG_OP='UPDATE' AND (NEW.score,NEW.comment,NEW.graded_by,NEW.graded_at,NEW.grading_source)
      IS DISTINCT FROM (OLD.score,OLD.comment,OLD.graded_by,OLD.graded_at,OLD.grading_source)
      AND NEW.grading_draft IS NOT NULL THEN
    RAISE EXCEPTION 'confirming a grade must clear the grading draft' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER answer_records_guard BEFORE INSERT OR UPDATE OR DELETE ON public.answer_records FOR EACH ROW EXECUTE FUNCTION public.qj_answer_records_guard();

DO $$ DECLARE table_name text; BEGIN
  FOREACH table_name IN ARRAY ARRAY['users','classes','class_members','questions','media_files',
                                  'papers','paper_items','tasks','task_students','answer_records'] LOOP
    EXECUTE format('CREATE TRIGGER z_touch BEFORE UPDATE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.qj_touch()', table_name);
  END LOOP;
END $$;

-- 字段说明同时写入 PostgreSQL 目录，便于数据库客户端直接查看。
DO $$
DECLARE field record;
        descriptions jsonb := '{
          "id":"唯一编号，默认生成 UUID；创建后不可修改",
          "created_at":"创建时间，含时区；创建后不可修改",
          "updated_at":"最近更新时间，由数据库触发器维护",
          "name":"用户姓名或班级名称",
          "login_name":"登录名；忽略大小写保持唯一，首尾不能有空格",
          "password_hash":"后端生成的密码摘要；不得保存明文密码",
          "role":"全局用户身份：teacher 或 student；首版创建后不可改变",
          "identity_number":"工号或学号；唯一；学生必填、教师可空",
          "status":"对象状态，取值及状态流转见本表约束与数据库契约",
          "school_year":"学年，例如 2026-2027；班级创建后不可修改",
          "grade_level":"年级，1至12；班级创建后不可修改",
          "class_number":"班号，正整数；同学年同年级内唯一",
          "managed_by":"班级维护负责教师编号",
          "class_id":"班级编号；学生任务中保存发布时的班级",
          "user_id":"班级成员的用户编号，身份从 users.role 读取",
          "subject":"学科；教师班级成员关系必填，学生成员关系为空",
          "joined_at":"加入班级关系时间，含时区",
          "left_at":"离开班级关系时间，未离开为空；转班保留旧关系",
          "original_name":"上传时的文件名",
          "storage_key":"稳定且唯一的图片存储位置；不是临时签名 URL",
          "mime_type":"image/png、image/jpeg 或 image/webp",
          "size_bytes":"原始文件字节数，1至5242880；媒体服务仍须验证实际文件",
          "uploaded_by":"上传图片的教师编号",
          "question_type":"single、multiple、judge、blank 或 essay",
          "stem":"题干图文块数组；支持 text 和 image",
          "options":"选项数组，每个选项含稳定 id 和图文 content；非选择题为空数组",
          "blank_count":"填空题空位数；其他题型为0",
          "reference_answer":"结构化参考答案，与题型对应；不得返回给学生接口",
          "rubric":"评分说明；不得返回给学生接口",
          "knowledge_tags":"知识点标签字符串数组；首版不表示掌握度算法",
          "default_score":"题库默认分值；加入试卷后由卷内分值独立维护",
          "created_by":"创建题目或试卷的教师编号",
          "title":"试卷或本次发布任务的名称",
          "description":"试卷说明",
          "paper_id":"试卷编号；发布任务只引用已锁定试卷",
          "source_question_id":"题库来源编号，仅用于追溯；允许直接编题时为空",
          "sort_order":"卷内题目顺序，正整数；同卷内唯一，可在事务内延迟约束后重排",
          "score":"分值，numeric(8,2)；卷内题目为满分，作答记录为已确认得分",
          "question_snapshot":"组卷时复制的题目完整内容，草稿可编辑、发布后冻结",
          "instructions":"本次发布的作答说明",
          "published_by":"任务发布教师编号",
          "published_at":"发布时间，含时区",
          "closed_at":"手动结束时间；open为空、closed必填",
          "task_id":"发布任务编号",
          "student_id":"学生的用户编号",
          "student_name_snapshot":"发布时复制的姓名，非空且不可随用户信息修改",
          "student_number_snapshot":"发布时复制的学号，非空；同一学生可出现在不同任务",
          "class_name_snapshot":"发布时复制的班级名称",
          "school_year_snapshot":"发布时复制的学年",
          "grade_level_snapshot":"发布时复制的年级",
          "started_at":"开始答题时间，未开始为空；首次设置后固定",
          "saved_at":"最近成功保存答案的时间，未保存可为空",
          "submitted_at":"提交时间，尚未提交为空",
          "task_student_id":"对应学生任务编号；与卷内题目共同唯一确定一条作答",
          "paper_item_id":"对应卷内题目编号；必须属于当前任务使用的试卷",
          "answer_content":"结构化学生答案；空白答案也按题型保存",
          "comment":"已确认的教师评语，默认空字符串",
          "graded_by":"确认评分教师编号；自动评分为空",
          "graded_at":"正式评分时间；尚未评分为空",
          "grading_source":"正式评分来源 auto 或 teacher；尚未评分为空",
          "grading_draft":"未确认评分草稿；不纳入统计；确认评分时清空",
          "version":"作答保存版本，初始1；每次更新必须增加1，后端还须校验旧版本"
        }'::jsonb;
BEGIN
  FOR field IN SELECT table_name,column_name FROM information_schema.columns
    WHERE table_schema='public' AND table_name IN ('users','classes','class_members','questions','media_files',
      'papers','paper_items','tasks','task_students','answer_records') LOOP
    EXECUTE format('COMMENT ON COLUMN public.%I.%I IS %L', field.table_name, field.column_name,
      coalesce(descriptions->>field.column_name,field.column_name));
  END LOOP;
END $$;

COMMENT ON TABLE public.users IS '教师和学生账号；密码摘要由后端生成；不代表已实现登录鉴权';
COMMENT ON TABLE public.classes IS '单校范围内某一学年的班级；managed_by 为名单维护负责人';
COMMENT ON TABLE public.class_members IS '任教或在班关系；身份来自 users.role；转班关闭旧关系保留历史';
COMMENT ON TABLE public.questions IS '可重复组卷的题库题目；图文块引用 media_files.id';
COMMENT ON TABLE public.media_files IS '不可原地替换的图片元数据；文件字节由后续媒体服务保存';
COMMENT ON TABLE public.papers IS '首次发布后锁定；修改时复制新卷；归档不解锁';
COMMENT ON TABLE public.paper_items IS '组卷时独立复制题目内容；发布后冻结内容、顺序和分值';
COMMENT ON TABLE public.tasks IS '一次实际发布；接收范围由 task_students 保存；无独立发布题目表';
COMMENT ON TABLE public.task_students IS '发布时创建完整名单及身份快照；一学生一任务一份作答';
COMMENT ON TABLE public.answer_records IS '学生任务乘卷内题目；正式评分与草稿分离；无评分为 NULL、零分为 0';
COMMENT ON COLUMN public.classes.managed_by IS '新增：有权维护班级及名单的教师编号，接口仍需验证调用者';
COMMENT ON COLUMN public.task_students.student_name_snapshot IS '新增：发布时复制 users.name，后续更名不改历史';
COMMENT ON COLUMN public.task_students.student_number_snapshot IS '新增：发布时复制 users.identity_number，同一学号可出现在多个任务';
COMMENT ON COLUMN public.paper_items.question_snapshot IS '含 question_type,subject,stem,options,blank_count,reference_answer,rubric,knowledge_tags';
COMMENT ON COLUMN public.answer_records.version IS '更新时使用 WHERE id=:id AND version=:expected_version 并设 version=version+1；零行表示冲突';
COMMENT ON COLUMN public.answer_records.grading_draft IS 'score,comment,author_id,saved_at；不进入统计，确认评分时清空';
COMMENT ON COLUMN public.answer_records.score IS 'numeric(8,2)；NULL 尚未评分；0 为已确认零分；不可超过卷内满分';
COMMENT ON COLUMN public.questions.stem IS '图文块数组：text{text} 或 image{media_id,alt?}；选项 content 使用相同格式';
COMMENT ON COLUMN public.media_files.storage_key IS '稳定且唯一的原文件位置；替换创建新 id 和新位置；不保存临时签名 URL';
