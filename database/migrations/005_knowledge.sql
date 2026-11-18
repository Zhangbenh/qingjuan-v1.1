-- 标准知识目录及题目关联。迁移只建立结构；现有题目由审阅后的目录清单另行回填。
-- 不改写题干、旧 knowledge_tags 或历史试卷快照。

CREATE FUNCTION public.qj_knowledge_name_valid(value text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT value IS NOT NULL AND char_length(value) BETWEEN 1 AND 50
    AND position('/' IN value) = 0
    AND translate(value,
      U&'\0009\000A\000B\000C\000D\001C\001D\001E\001F\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000', '') = value;
$$;

CREATE FUNCTION public.qj_knowledge_sources_valid(value jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
DECLARE item jsonb;
BEGIN
  IF value IS NULL OR jsonb_typeof(value) <> 'array' OR jsonb_array_length(value) > 20 THEN
    RETURN false;
  END IF;
  FOR item IN SELECT * FROM jsonb_array_elements(value) LOOP
    IF jsonb_typeof(item) <> 'object'
      OR NOT (item ?& ARRAY['title','url','location'])
      OR item - ARRAY['title','url','location'] <> '{}'::jsonb
      OR jsonb_typeof(item->'title') <> 'string'
      OR jsonb_typeof(item->'url') <> 'string'
      OR jsonb_typeof(item->'location') <> 'string'
      OR char_length(item->>'title') NOT BETWEEN 1 AND 200
      OR char_length(item->>'url') NOT BETWEEN 1 AND 2000
      OR (item->>'url') !~ '^https?://[^[:space:]]+$'
      OR char_length(item->>'location') > 200 THEN
      RETURN false;
    END IF;
  END LOOP;
  RETURN true;
END $$;

CREATE TABLE public.knowledge_nodes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  node_type text NOT NULL CHECK (node_type IN ('book','unit','lesson','point')),
  parent_id uuid,
  parent_type text GENERATED ALWAYS AS (
    CASE node_type WHEN 'unit' THEN 'book' WHEN 'lesson' THEN 'unit' WHEN 'point' THEN 'lesson' END
  ) STORED,
  name text NOT NULL CHECK (public.qj_knowledge_name_valid(name)),
  sort_order integer NOT NULL DEFAULT 1 CHECK (sort_order > 0),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  subject text,
  publisher text,
  edition text,
  grade_level smallint,
  volume text,
  content_scope text,
  description text,
  boundary text,
  source_refs jsonb,
  created_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  updated_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(updated_at)),
  UNIQUE (id,node_type),
  CONSTRAINT knowledge_parent_type FOREIGN KEY (parent_id,parent_type)
    REFERENCES public.knowledge_nodes(id,node_type) ON DELETE RESTRICT,
  CONSTRAINT knowledge_parent_shape CHECK (
    (node_type='book' AND parent_id IS NULL) OR (node_type<>'book' AND parent_id IS NOT NULL)
  ),
  CONSTRAINT knowledge_book_attributes CHECK (
    (node_type='book'
      AND subject IS NOT NULL AND char_length(subject) BETWEEN 1 AND 50 AND btrim(subject)<>''
      AND publisher IS NOT NULL AND char_length(publisher) BETWEEN 1 AND 100 AND btrim(publisher)<>''
      AND edition IS NOT NULL AND char_length(edition) BETWEEN 1 AND 100 AND btrim(edition)<>''
      AND grade_level IS NOT NULL AND grade_level BETWEEN 1 AND 12
      AND volume IS NOT NULL AND volume IN ('上册','下册','全一册'))
    OR (node_type<>'book' AND subject IS NULL AND publisher IS NULL AND edition IS NULL
      AND grade_level IS NULL AND volume IS NULL)
  ),
  CONSTRAINT knowledge_point_attributes CHECK (
    (node_type='point' AND content_scope IS NOT NULL
      AND content_scope IN ('textbook','textbook_extension','project_extension')
      AND description IS NOT NULL AND char_length(description) BETWEEN 1 AND 2000
      AND btrim(description)<>'' AND boundary IS NOT NULL AND char_length(boundary)<=2000
      AND source_refs IS NOT NULL AND public.qj_knowledge_sources_valid(source_refs))
    OR (node_type<>'point' AND content_scope IS NULL AND description IS NULL
      AND boundary IS NULL AND source_refs IS NULL)
  )
);
CREATE UNIQUE INDEX knowledge_book_identity_idx ON public.knowledge_nodes
  (subject,publisher,edition,grade_level,volume) WHERE node_type='book';
CREATE UNIQUE INDEX knowledge_sibling_name_idx ON public.knowledge_nodes(parent_id,name)
  WHERE parent_id IS NOT NULL;
CREATE INDEX knowledge_children_idx ON public.knowledge_nodes(parent_id,sort_order,id);

CREATE FUNCTION public.qj_knowledge_node_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'knowledge directory entries cannot be deleted; disable them instead' USING ERRCODE='23514';
  END IF;
  PERFORM public.qj_require_teacher(NEW.created_by);
  PERFORM public.qj_require_teacher(NEW.updated_by);
  IF TG_OP='INSERT' AND NEW.node_type='point' THEN
    NEW.boundary := coalesce(NEW.boundary,'');
    NEW.source_refs := coalesce(NEW.source_refs,'[]'::jsonb);
  END IF;
  IF TG_OP='UPDATE' AND (
    NEW.node_type IS DISTINCT FROM OLD.node_type OR NEW.parent_id IS DISTINCT FROM OLD.parent_id
    OR NEW.created_by IS DISTINCT FROM OLD.created_by
    OR NEW.subject IS DISTINCT FROM OLD.subject OR NEW.publisher IS DISTINCT FROM OLD.publisher
    OR NEW.edition IS DISTINCT FROM OLD.edition OR NEW.grade_level IS DISTINCT FROM OLD.grade_level
    OR NEW.volume IS DISTINCT FROM OLD.volume
  ) THEN
    RAISE EXCEPTION 'knowledge identity, hierarchy and book edition are immutable' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER knowledge_node_guard BEFORE INSERT OR UPDATE OR DELETE ON public.knowledge_nodes
  FOR EACH ROW EXECUTE FUNCTION public.qj_knowledge_node_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.knowledge_nodes
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

CREATE TABLE public.question_knowledge_links (
  question_id uuid NOT NULL REFERENCES public.questions(id) ON DELETE CASCADE,
  point_id uuid NOT NULL,
  point_type text GENERATED ALWAYS AS ('point'::text) STORED,
  created_by uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(created_at)),
  PRIMARY KEY (question_id,point_id),
  FOREIGN KEY (point_id,point_type) REFERENCES public.knowledge_nodes(id,node_type) ON DELETE RESTRICT
);
CREATE INDEX question_knowledge_point_idx ON public.question_knowledge_links(point_id,question_id);

CREATE FUNCTION public.qj_knowledge_link_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE question_subject text; ancestor record; chain_count integer := 0; book_subject text;
BEGIN
  IF TG_OP='UPDATE' THEN
    RAISE EXCEPTION 'knowledge links are immutable; insert and delete the difference' USING ERRCODE='23514';
  END IF;
  IF TG_OP='DELETE' THEN
    -- A cascading delete may already have removed the owning question.
    PERFORM 1 FROM public.questions WHERE id=OLD.question_id FOR UPDATE;
    RETURN OLD;
  END IF;
  PERFORM public.qj_require_teacher(NEW.created_by);
  SELECT subject INTO question_subject FROM public.questions WHERE id=NEW.question_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'knowledge link question does not exist' USING ERRCODE='23503';
  END IF;
  -- Lock the whole chain, including status, in a stable order. A concurrent
  -- deactivation either finishes first or waits until this selection commits.
  FOR ancestor IN
    WITH RECURSIVE chain AS (
      SELECT id,parent_id FROM public.knowledge_nodes WHERE id=NEW.point_id
      UNION ALL
      SELECT n.id,n.parent_id FROM public.knowledge_nodes n JOIN chain c ON n.id=c.parent_id
    )
    SELECT n.id,n.node_type,n.status,n.subject FROM public.knowledge_nodes n
    JOIN chain c ON c.id=n.id ORDER BY n.id FOR SHARE OF n
  LOOP
    chain_count := chain_count+1;
    IF ancestor.status<>'active' THEN
      RAISE EXCEPTION 'knowledge point and all ancestors must be active for a new selection' USING ERRCODE='23514';
    END IF;
    IF ancestor.node_type='book' THEN book_subject := ancestor.subject; END IF;
  END LOOP;
  IF chain_count<>4 OR book_subject IS NULL THEN
    RAISE EXCEPTION 'a complete fourth-level knowledge point is required' USING ERRCODE='23514';
  END IF;
  IF book_subject<>question_subject THEN
    RAISE EXCEPTION 'knowledge book subject must match question subject' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER knowledge_link_guard BEFORE INSERT OR UPDATE OR DELETE ON public.question_knowledge_links
  FOR EACH ROW EXECUTE FUNCTION public.qj_knowledge_link_guard();

CREATE FUNCTION public.qj_knowledge_link_touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE public.questions SET updated_at=clock_timestamp()
    WHERE id=CASE WHEN TG_OP='DELETE' THEN OLD.question_id ELSE NEW.question_id END;
  RETURN NULL;
END $$;
CREATE TRIGGER knowledge_link_touch AFTER INSERT OR DELETE ON public.question_knowledge_links
  FOR EACH ROW EXECUTE FUNCTION public.qj_knowledge_link_touch();

CREATE FUNCTION public.qj_knowledge_question_valid(question uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE question_subject text; link_count integer; subjects_match boolean;
BEGIN
  SELECT subject INTO question_subject FROM public.questions WHERE id=question FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  SELECT count(*),bool_and(b.subject=question_subject) INTO link_count,subjects_match
    FROM public.question_knowledge_links k
    JOIN public.knowledge_nodes p ON p.id=k.point_id
    JOIN public.knowledge_nodes l ON l.id=p.parent_id
    JOIN public.knowledge_nodes u ON u.id=l.parent_id
    JOIN public.knowledge_nodes b ON b.id=u.parent_id
    WHERE k.question_id=question;
  IF link_count NOT BETWEEN 1 AND 20 OR subjects_match IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'each question requires 1 to 20 knowledge points from the same subject' USING ERRCODE='23514';
  END IF;
END $$;

CREATE FUNCTION public.qj_knowledge_question_constraint() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_TABLE_NAME='questions' THEN
    PERFORM public.qj_knowledge_question_valid(NEW.id);
  ELSE
    PERFORM public.qj_knowledge_question_valid(
      CASE WHEN TG_OP='DELETE' THEN OLD.question_id ELSE NEW.question_id END);
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER question_knowledge_required AFTER INSERT OR UPDATE ON public.questions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.qj_knowledge_question_constraint();
CREATE CONSTRAINT TRIGGER question_knowledge_consistent AFTER INSERT OR DELETE ON public.question_knowledge_links
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.qj_knowledge_question_constraint();

COMMENT ON TABLE public.knowledge_nodes IS '四层标准目录：册书、单元、课时、具体知识点；不可删除或移动，停用保留历史关联';
COMMENT ON TABLE public.question_knowledge_links IS '题目与第四层知识点的多对多关联；一题最终关联1至20点，独立标签由祖先目录派生';
COMMENT ON COLUMN public.questions.knowledge_tags IS '旧版自由标签，仅为迁移及旧历史兼容；新题目读取和写入以question_knowledge_links为准';
REVOKE ALL ON public.knowledge_nodes FROM PUBLIC;
GRANT SELECT,INSERT,UPDATE ON public.knowledge_nodes TO qingjuan_app;
REVOKE DELETE ON public.knowledge_nodes FROM qingjuan_app;
GRANT SELECT,INSERT,DELETE ON public.question_knowledge_links TO qingjuan_app;
REVOKE UPDATE ON public.question_knowledge_links FROM qingjuan_app;
