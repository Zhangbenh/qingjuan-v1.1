-- V3 ZIP 入库草稿与知识点匹配。题面仍仅保存在 questions；不改写历史记录。
CREATE TABLE public.question_import_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  teacher_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  package_id uuid NOT NULL,
  book_id uuid NOT NULL REFERENCES public.knowledge_nodes(id) ON DELETE RESTRICT,
  content_hash char(64) NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  media_count integer NOT NULL DEFAULT 0 CHECK (media_count BETWEEN 0 AND 400),
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','partially_failed','failed')),
  run_id uuid NOT NULL DEFAULT gen_random_uuid(),
  run_kind text NOT NULL DEFAULT 'initial' CHECK (run_kind IN ('initial','retry_failed','rematch')),
  run_item_keys jsonb NOT NULL DEFAULT '[]' CHECK (public.qj_string_array(run_item_keys)),
  run_requests jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(run_requests)='object'),
  model text NOT NULL CHECK (btrim(model)<>'' AND char_length(model)<=100),
  prompt_version text NOT NULL CHECK (btrim(prompt_version)<>'' AND char_length(prompt_version)<=100),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count>=0),
  lease_until timestamptz CHECK (lease_until IS NULL OR isfinite(lease_until)),
  error_json jsonb CHECK (error_json IS NULL OR jsonb_typeof(error_json)='object'),
  started_at timestamptz CHECK (started_at IS NULL OR isfinite(started_at)),
  finished_at timestamptz CHECK (finished_at IS NULL OR isfinite(finished_at)),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  CONSTRAINT question_import_jobs_teacher_package_key UNIQUE(teacher_id,package_id)
);
CREATE INDEX question_import_jobs_teacher_idx ON public.question_import_jobs(teacher_id,created_at DESC,id);
CREATE INDEX question_import_jobs_queue_idx ON public.question_import_jobs(status,created_at,id);

CREATE TABLE public.question_import_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES public.question_import_jobs(id) ON DELETE RESTRICT,
  import_key text NOT NULL CHECK (btrim(import_key)<>'' AND char_length(import_key)<=100),
  source_number text CHECK (source_number IS NULL OR (btrim(source_number)<>'' AND char_length(source_number)<=100)),
  question_id uuid REFERENCES public.questions(id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','matched','failed','discarded','confirmed')),
  suggestions_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(suggestions_json)='array' AND jsonb_array_length(suggestions_json)<=20),
  based_on_updated_at timestamptz CHECK (based_on_updated_at IS NULL OR isfinite(based_on_updated_at)),
  run_id uuid NOT NULL,
  error_json jsonb CHECK (error_json IS NULL OR jsonb_typeof(error_json)='object'),
  warnings_json jsonb NOT NULL DEFAULT '[]' CHECK (public.qj_string_array(warnings_json)),
  usage_json jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(usage_json)='object'),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count>=0),
  discarded_at timestamptz CHECK (discarded_at IS NULL OR isfinite(discarded_at)),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  CONSTRAINT question_import_items_job_key UNIQUE(job_id,import_key),
  CONSTRAINT question_import_items_question_key UNIQUE(question_id),
  CONSTRAINT question_import_items_discard_state CHECK (
    (status='discarded')=(question_id IS NULL) AND (status='discarded')=(discarded_at IS NOT NULL)
  )
);
CREATE INDEX question_import_items_job_idx ON public.question_import_items(job_id,created_at,id);

CREATE FUNCTION public.qj_question_import_jobs_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'import matching jobs are retained' USING ERRCODE='23514';
  END IF;
  PERFORM public.qj_require_teacher(NEW.teacher_id);
  IF TG_OP='UPDATE' THEN
    IF (NEW.teacher_id,NEW.package_id,NEW.book_id,NEW.content_hash,NEW.media_count)
       IS DISTINCT FROM (OLD.teacher_id,OLD.package_id,OLD.book_id,OLD.content_hash,OLD.media_count) THEN
      RAISE EXCEPTION 'import ownership, book and input are immutable' USING ERRCODE='23514';
    END IF;
  ELSIF NOT EXISTS(SELECT FROM public.knowledge_nodes WHERE id=NEW.book_id AND node_type='book') THEN
    RAISE EXCEPTION 'import book must be a book node' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER question_import_jobs_guard BEFORE INSERT OR UPDATE OR DELETE ON public.question_import_jobs
  FOR EACH ROW EXECUTE FUNCTION public.qj_question_import_jobs_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.question_import_jobs
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

CREATE FUNCTION public.qj_question_import_items_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_id uuid; book_subject text;
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'import source mappings are retained' USING ERRCODE='23514';
  END IF;
  IF TG_OP='UPDATE' THEN
    IF (NEW.job_id,NEW.import_key,NEW.source_number) IS DISTINCT FROM (OLD.job_id,OLD.import_key,OLD.source_number)
       OR (NEW.question_id IS DISTINCT FROM OLD.question_id AND NEW.question_id IS NOT NULL)
       OR (OLD.status='discarded' AND NEW.status<>'discarded') THEN
      RAISE EXCEPTION 'import source mapping is immutable and discarded items cannot revive' USING ERRCODE='23514';
    END IF;
    -- ON DELETE SET NULL establishes the durable tombstone in the same transaction.
    IF OLD.question_id IS NOT NULL AND NEW.question_id IS NULL THEN
      NEW.status := 'discarded';
      NEW.discarded_at := coalesce(NEW.discarded_at,clock_timestamp());
    END IF;
  END IF;
  SELECT j.teacher_id,b.subject INTO owner_id,book_subject
    FROM public.question_import_jobs j JOIN public.knowledge_nodes b ON b.id=j.book_id WHERE j.id=NEW.job_id;
  IF NEW.question_id IS NOT NULL AND NOT EXISTS(
    SELECT FROM public.questions q WHERE q.id=NEW.question_id AND q.created_by=owner_id
      AND (q.subject=book_subject OR (TG_OP='UPDATE' AND q.status<>'draft'))
  ) THEN
    RAISE EXCEPTION 'import item ownership must match; inserted and draft items must retain book subject' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER question_import_items_guard BEFORE INSERT OR UPDATE OR DELETE ON public.question_import_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_question_import_items_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.question_import_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

COMMENT ON TABLE public.question_import_jobs IS 'V3 ZIP草稿批次及独立知识点匹配运行；teacher/package幂等，book与输入固定；不保存可编辑题面';
COMMENT ON TABLE public.question_import_items IS '包内题号到唯一题库题的映射及AI知识点建议；删除草稿保留discarded墓碑，不重建';
COMMENT ON COLUMN public.question_import_jobs.run_requests IS 'requestId到runId/action/importKeys的稳定重放记录；主动重试不重复启动计费任务';
COMMENT ON COLUMN public.question_import_items.based_on_updated_at IS '建议所基于的服务器题目更新时间；采用前必须仍匹配';
COMMENT ON COLUMN public.question_import_items.suggestions_json IS '仅知识点建议、路径、理由与依据；不直接写入question_knowledge_links';
REVOKE ALL ON public.question_import_jobs,public.question_import_items FROM PUBLIC,qingjuan_app;
GRANT SELECT,INSERT,UPDATE ON public.question_import_jobs,public.question_import_items TO qingjuan_app;
