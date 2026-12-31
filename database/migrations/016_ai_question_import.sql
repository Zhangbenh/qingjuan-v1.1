-- AI question-import keys, batches and items. Old ZIP import tables stay unchanged.
-- Drafts remain in questions; images remain in media_files.

CREATE TABLE public.ai_import_keys (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (btrim(name) <> '' AND char_length(name) <= 100),
  key_hash char(64) NOT NULL CHECK (key_hash ~ '^[0-9a-f]{64}$'),
  owner_admin_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  last_used_at timestamptz CHECK (last_used_at IS NULL OR isfinite(last_used_at)),
  revoked_at timestamptz CHECK (revoked_at IS NULL OR isfinite(revoked_at)),
  revoked_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  CONSTRAINT ai_import_keys_hash_key UNIQUE (key_hash),
  CONSTRAINT ai_import_keys_id_owner_key UNIQUE (id, owner_admin_id),
  CONSTRAINT ai_import_keys_revoke_pair CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))
);

CREATE TABLE public.ai_import_batches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_batch_id text NOT NULL CHECK (
    char_length(client_batch_id) BETWEEN 1 AND 64
    AND client_batch_id ~ '^[-_A-Za-z0-9\u4e00-\u9fff]+$'
  ),
  owner_admin_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  key_id uuid NOT NULL,
  book_id uuid NOT NULL REFERENCES public.knowledge_nodes(id) ON DELETE RESTRICT,
  batch_source_note text CHECK (
    batch_source_note IS NULL OR (btrim(batch_source_note) <> '' AND char_length(batch_source_note) <= 500)
  ),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'sealed', 'confirmed', 'withdrawn')),
  review_token_hash char(64) CHECK (review_token_hash IS NULL OR review_token_hash ~ '^[0-9a-f]{64}$'),
  review_digest char(64) CHECK (review_digest IS NULL OR review_digest ~ '^[0-9a-f]{64}$'),
  review_revision integer NOT NULL DEFAULT 0 CHECK (review_revision >= 0),
  review_invalidated boolean NOT NULL DEFAULT false,
  sealed_at timestamptz CHECK (sealed_at IS NULL OR isfinite(sealed_at)),
  confirmed_at timestamptz CHECK (confirmed_at IS NULL OR isfinite(confirmed_at)),
  confirmed_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  confirmed_key_id uuid REFERENCES public.ai_import_keys(id) ON DELETE RESTRICT,
  withdrawn_at timestamptz CHECK (withdrawn_at IS NULL OR isfinite(withdrawn_at)),
  withdrawn_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  withdrawn_key_id uuid REFERENCES public.ai_import_keys(id) ON DELETE RESTRICT,
  item_count integer NOT NULL DEFAULT 0 CHECK (item_count BETWEEN 0 AND 100),
  duplicate_count integer NOT NULL DEFAULT 0 CHECK (duplicate_count >= 0),
  withdrawn_count integer NOT NULL DEFAULT 0 CHECK (withdrawn_count >= 0),
  confirmed_count integer NOT NULL DEFAULT 0 CHECK (confirmed_count >= 0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  CONSTRAINT ai_import_batches_key_client_key UNIQUE (key_id, client_batch_id),
  CONSTRAINT ai_import_batches_key_owner_fk
    FOREIGN KEY (key_id, owner_admin_id) REFERENCES public.ai_import_keys(id, owner_admin_id),
  CONSTRAINT ai_import_batches_review_pair CHECK (
    (review_token_hash IS NULL) = (review_digest IS NULL)
  ),
  CONSTRAINT ai_import_batches_counts CHECK (
    duplicate_count + withdrawn_count + confirmed_count <= item_count
  ),
  CONSTRAINT ai_import_batches_status_shape CHECK (
    (
      status = 'draft'
      AND sealed_at IS NULL
      AND review_token_hash IS NULL
      AND review_digest IS NULL
      AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_key_id IS NULL
      AND withdrawn_at IS NULL AND withdrawn_by IS NULL AND withdrawn_key_id IS NULL
      AND confirmed_count = 0
    ) OR (
      status = 'sealed'
      AND sealed_at IS NOT NULL
      AND review_token_hash IS NOT NULL
      AND review_digest IS NOT NULL
      AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_key_id IS NULL
      AND withdrawn_at IS NULL AND withdrawn_by IS NULL AND withdrawn_key_id IS NULL
      AND confirmed_count = 0
    ) OR (
      status = 'confirmed'
      AND sealed_at IS NOT NULL
      AND review_token_hash IS NOT NULL
      AND review_digest IS NOT NULL
      AND confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_key_id IS NOT NULL
      AND withdrawn_at IS NULL AND withdrawn_by IS NULL AND withdrawn_key_id IS NULL
      AND confirmed_count >= 1
    ) OR (
      status = 'withdrawn'
      AND withdrawn_at IS NOT NULL AND withdrawn_by IS NOT NULL AND withdrawn_key_id IS NOT NULL
      AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_key_id IS NULL
      AND confirmed_count = 0
    )
  )
);
CREATE INDEX ai_import_batches_key_idx ON public.ai_import_batches (key_id, created_at DESC, id);

CREATE TABLE public.ai_import_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id uuid NOT NULL REFERENCES public.ai_import_batches(id) ON DELETE RESTRICT,
  import_key text NOT NULL CHECK (import_key ~ '^[A-Za-z0-9_-]{1,64}$'),
  question_id uuid UNIQUE REFERENCES public.questions(id) ON DELETE SET NULL,
  original_question_id uuid,
  status text NOT NULL CHECK (status IN ('draft', 'skipped_duplicate', 'confirmed', 'withdrawn')),
  request_hash char(64) NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  source_note text CHECK (
    source_note IS NULL OR (btrim(source_note) <> '' AND char_length(source_note) <= 500)
  ),
  duplicate_question_id uuid,
  duplicate_info jsonb CHECK (duplicate_info IS NULL OR jsonb_typeof(duplicate_info) = 'object'),
  warnings_json jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(warnings_json) = 'array'),
  response_json jsonb NOT NULL CHECK (jsonb_typeof(response_json) = 'object'),
  confirmed_at timestamptz CHECK (confirmed_at IS NULL OR isfinite(confirmed_at)),
  confirmed_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  confirmed_via text CHECK (confirmed_via IS NULL OR confirmed_via IN ('ai_api', 'web')),
  withdrawn_at timestamptz CHECK (withdrawn_at IS NULL OR isfinite(withdrawn_at)),
  withdrawn_by uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  withdrawn_via text CHECK (withdrawn_via IS NULL OR withdrawn_via IN ('ai_api', 'web')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
  CONSTRAINT ai_import_items_batch_key UNIQUE (batch_id, import_key),
  CONSTRAINT ai_import_items_status_shape CHECK (
    (
      status IN ('draft', 'confirmed')
      AND question_id IS NOT NULL
      AND original_question_id IS NOT NULL
      AND question_id = original_question_id
      AND duplicate_question_id IS NULL
      AND duplicate_info IS NULL
      AND withdrawn_at IS NULL AND withdrawn_by IS NULL AND withdrawn_via IS NULL
      AND (
        (status = 'draft' AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_via IS NULL)
        OR (status = 'confirmed' AND confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_via IS NOT NULL)
      )
    ) OR (
      status = 'skipped_duplicate'
      AND question_id IS NULL
      AND original_question_id IS NULL
      AND duplicate_question_id IS NOT NULL
      AND duplicate_info IS NOT NULL
      AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_via IS NULL
      AND withdrawn_at IS NULL AND withdrawn_by IS NULL AND withdrawn_via IS NULL
    ) OR (
      status = 'withdrawn'
      AND question_id IS NULL
      AND original_question_id IS NOT NULL
      AND duplicate_question_id IS NULL
      AND duplicate_info IS NULL
      AND confirmed_at IS NULL AND confirmed_by IS NULL AND confirmed_via IS NULL
      AND withdrawn_at IS NOT NULL AND withdrawn_by IS NOT NULL AND withdrawn_via IS NOT NULL
    )
  )
);
CREATE INDEX ai_import_items_batch_idx ON public.ai_import_items (batch_id, created_at, id);
CREATE INDEX ai_import_items_duplicate_idx ON public.ai_import_items (duplicate_question_id);
CREATE INDEX ai_import_items_original_idx ON public.ai_import_items (original_question_id);

CREATE FUNCTION public.qj_require_active_admin(actor uuid) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.users
    WHERE id = actor AND role = 'teacher' AND status = 'active' AND is_admin
  ) THEN
    RAISE EXCEPTION 'active administrator is required' USING ERRCODE = '23514';
  END IF;
END $$;

CREATE FUNCTION public.qj_ai_import_keys_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'AI import keys are retained' USING ERRCODE = '23514';
  END IF;
  PERFORM public.qj_require_active_admin(NEW.owner_admin_id);
  IF TG_OP = 'UPDATE' THEN
    IF (NEW.name, NEW.key_hash, NEW.owner_admin_id)
       IS DISTINCT FROM (OLD.name, OLD.key_hash, OLD.owner_admin_id) THEN
      RAISE EXCEPTION 'AI import key identity is immutable' USING ERRCODE = '23514';
    END IF;
    IF OLD.revoked_at IS NOT NULL AND (
      NEW.revoked_at IS DISTINCT FROM OLD.revoked_at OR NEW.revoked_by IS DISTINCT FROM OLD.revoked_by
    ) THEN
      RAISE EXCEPTION 'revoked AI import keys cannot be restored' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ai_import_keys_guard BEFORE INSERT OR UPDATE OR DELETE ON public.ai_import_keys
  FOR EACH ROW EXECUTE FUNCTION public.qj_ai_import_keys_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.ai_import_keys
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

CREATE FUNCTION public.qj_ai_import_batches_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE key_row public.ai_import_keys%ROWTYPE;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'AI import batches are retained' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF (NEW.key_id, NEW.owner_admin_id, NEW.client_batch_id, NEW.book_id, NEW.batch_source_note)
       IS DISTINCT FROM (OLD.key_id, OLD.owner_admin_id, OLD.client_batch_id, OLD.book_id, OLD.batch_source_note) THEN
      RAISE EXCEPTION 'AI import batch ownership is immutable' USING ERRCODE = '23514';
    END IF;
    IF OLD.status IN ('confirmed', 'withdrawn') AND NEW.status IS DISTINCT FROM OLD.status THEN
      RAISE EXCEPTION 'finished AI import batches cannot reopen' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'draft' AND NEW.status NOT IN ('draft', 'sealed', 'withdrawn') THEN
      RAISE EXCEPTION 'AI import batch status transition is not allowed' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'sealed' AND NEW.status NOT IN ('sealed', 'confirmed', 'withdrawn') THEN
      RAISE EXCEPTION 'AI import batch status transition is not allowed' USING ERRCODE = '23514';
    END IF;
    IF OLD.status IN ('confirmed', 'withdrawn') AND NEW IS DISTINCT FROM OLD THEN
      RAISE EXCEPTION 'finished AI import batches cannot change' USING ERRCODE = '23514';
    END IF;
  ELSE
    SELECT * INTO key_row FROM public.ai_import_keys WHERE id = NEW.key_id;
    IF key_row.id IS NULL OR key_row.revoked_at IS NOT NULL OR key_row.owner_admin_id <> NEW.owner_admin_id THEN
      RAISE EXCEPTION 'AI import batch requires an active matching key' USING ERRCODE = '23514';
    END IF;
    PERFORM public.qj_require_active_admin(NEW.owner_admin_id);
    IF NOT EXISTS (
      SELECT 1 FROM public.knowledge_nodes WHERE id = NEW.book_id AND node_type = 'book'
    ) THEN
      RAISE EXCEPTION 'AI import book must be a book node' USING ERRCODE = '23514';
    END IF;
    IF NEW.status <> 'draft' THEN
      RAISE EXCEPTION 'AI import batches start as draft' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ai_import_batches_guard BEFORE INSERT OR UPDATE OR DELETE ON public.ai_import_batches
  FOR EACH ROW EXECUTE FUNCTION public.qj_ai_import_batches_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.ai_import_batches
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

CREATE FUNCTION public.qj_ai_import_items_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch public.ai_import_batches%ROWTYPE; question public.questions%ROWTYPE;
        book_subject text; question_xmin xid;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'AI import items are retained' USING ERRCODE = '23514';
  END IF;
  SELECT * INTO batch FROM public.ai_import_batches WHERE id = NEW.batch_id;
  IF batch.id IS NULL THEN
    RAISE EXCEPTION 'AI import item requires a batch' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF (NEW.batch_id, NEW.import_key, NEW.request_hash, NEW.source_note, NEW.original_question_id,
        NEW.duplicate_question_id, NEW.duplicate_info)
       IS DISTINCT FROM
       (OLD.batch_id, OLD.import_key, OLD.request_hash, OLD.source_note, OLD.original_question_id,
        OLD.duplicate_question_id, OLD.duplicate_info) THEN
      RAISE EXCEPTION 'AI import item provenance is immutable' USING ERRCODE = '23514';
    END IF;
    IF OLD.question_id IS NOT NULL AND NEW.question_id IS NULL THEN
      NEW.status := 'withdrawn';
      NEW.withdrawn_at := coalesce(NEW.withdrawn_at, clock_timestamp());
      NEW.withdrawn_by := coalesce(NEW.withdrawn_by, batch.owner_admin_id);
      NEW.withdrawn_via := coalesce(NEW.withdrawn_via, 'web');
    ELSIF NEW.question_id IS DISTINCT FROM OLD.question_id THEN
      RAISE EXCEPTION 'AI import item question mapping is immutable' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'draft' AND NEW.status NOT IN ('draft', 'confirmed', 'withdrawn') THEN
      RAISE EXCEPTION 'AI import item status transition is not allowed' USING ERRCODE = '23514';
    END IF;
    IF OLD.status <> 'draft' AND NEW.status IS DISTINCT FROM OLD.status THEN
      RAISE EXCEPTION 'finished AI import items cannot revive' USING ERRCODE = '23514';
    END IF;
  ELSE
    IF batch.status <> 'draft' THEN
      RAISE EXCEPTION 'AI import items can only be added to a draft batch' USING ERRCODE = '23514';
    END IF;
    IF (SELECT count(*) FROM public.ai_import_items WHERE batch_id = NEW.batch_id) >= 100 THEN
      RAISE EXCEPTION 'AI import batch is full' USING ERRCODE = '23514';
    END IF;
    IF NEW.status NOT IN ('draft', 'skipped_duplicate') THEN
      RAISE EXCEPTION 'new AI import items start as draft or skipped_duplicate' USING ERRCODE = '23514';
    END IF;
    IF NEW.status = 'draft' THEN
      -- SELECT * INTO a table row type drops system columns, so xmin must be read explicitly.
      SELECT * INTO question FROM public.questions WHERE id = NEW.question_id;
      SELECT xmin INTO question_xmin FROM public.questions WHERE id = NEW.question_id;
      SELECT subject INTO book_subject FROM public.knowledge_nodes WHERE id = batch.book_id;
      IF question.id IS NULL
         OR question.status <> 'draft'
         OR question.created_by <> batch.owner_admin_id
         OR question.subject <> book_subject
         OR question_xmin <> pg_current_xact_id()::xid THEN
        RAISE EXCEPTION 'AI import items can only bind a draft created in the same transaction'
          USING ERRCODE = '23514';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ai_import_items_guard BEFORE INSERT OR UPDATE OR DELETE ON public.ai_import_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_ai_import_items_guard();
CREATE TRIGGER z_touch BEFORE UPDATE ON public.ai_import_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_touch();

CREATE FUNCTION public.qj_ai_import_refresh_counts() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target uuid;
BEGIN
  target := coalesce(NEW.batch_id, OLD.batch_id);
  UPDATE public.ai_import_batches SET
    item_count = (SELECT count(*) FROM public.ai_import_items WHERE batch_id = target),
    duplicate_count = (SELECT count(*) FROM public.ai_import_items WHERE batch_id = target AND status = 'skipped_duplicate'),
    withdrawn_count = (SELECT count(*) FROM public.ai_import_items WHERE batch_id = target AND status = 'withdrawn')
  WHERE id = target AND status IN ('draft', 'sealed');
  RETURN NULL;
END $$;
CREATE TRIGGER ai_import_items_counts AFTER INSERT OR UPDATE ON public.ai_import_items
  FOR EACH ROW EXECUTE FUNCTION public.qj_ai_import_refresh_counts();

CREATE FUNCTION public.qj_ai_import_counts_match() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch public.ai_import_batches%ROWTYPE; actual_items integer; actual_dup integer; actual_wd integer;
BEGIN
  SELECT * INTO batch FROM public.ai_import_batches WHERE id = NEW.id;
  SELECT count(*),
         count(*) FILTER (WHERE status = 'skipped_duplicate'),
         count(*) FILTER (WHERE status = 'withdrawn')
    INTO actual_items, actual_dup, actual_wd
    FROM public.ai_import_items WHERE batch_id = NEW.id;
  IF batch.item_count <> actual_items
     OR batch.duplicate_count <> actual_dup
     OR batch.withdrawn_count <> actual_wd THEN
    RAISE EXCEPTION 'AI import batch counts must match items' USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER ai_import_batches_counts_match
  AFTER INSERT OR UPDATE ON public.ai_import_batches
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION public.qj_ai_import_counts_match();

CREATE VIEW public.qj_question_import_sources AS
SELECT q.id AS question_id,
       CASE
         WHEN ai.original_question_id IS NOT NULL THEN 'ai_import'
         WHEN v3.question_id IS NOT NULL THEN 'zip_v3'
         WHEN legacy.question_id IS NOT NULL THEN 'zip_v1'
         ELSE 'manual'
       END AS source_kind,
       ai.batch_id AS ai_batch_id,
       ai.import_key AS ai_import_key,
       v3.job_id AS zip_v3_job_id,
       v3.import_key AS zip_v3_import_key
FROM public.questions q
LEFT JOIN public.ai_import_items ai
  ON ai.original_question_id = q.id OR ai.question_id = q.id
LEFT JOIN public.question_import_items v3 ON v3.question_id = q.id
LEFT JOIN LATERAL (
  SELECT q.id AS question_id
  FROM public.question_imports receipt
  CROSS JOIN LATERAL jsonb_array_elements(receipt.result_json->'items') AS entry(item)
  WHERE q.id::text = entry.item->>'questionId' AND q.created_by = receipt.teacher_id
  LIMIT 1
) legacy ON true;

COMMENT ON TABLE public.ai_import_keys IS 'AI导题密钥；只保存哈希，绑定启用中的管理员';
COMMENT ON TABLE public.ai_import_batches IS '一轮AI导题批次；随第一道成功处理的题创建';
COMMENT ON TABLE public.ai_import_items IS '批次内每道题的幂等记录；撤回后保留墓碑';
COMMENT ON VIEW public.qj_question_import_sources IS '按题目编号同时查询新旧导入来源；不搬迁历史数据';

REVOKE ALL ON public.ai_import_keys, public.ai_import_batches, public.ai_import_items FROM PUBLIC, qingjuan_app;
GRANT SELECT, INSERT, UPDATE ON public.ai_import_keys, public.ai_import_batches, public.ai_import_items TO qingjuan_app;
REVOKE ALL ON public.qj_question_import_sources FROM PUBLIC, qingjuan_app;
GRANT SELECT ON public.qj_question_import_sources TO qingjuan_app;
