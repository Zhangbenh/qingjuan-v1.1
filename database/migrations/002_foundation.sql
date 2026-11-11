-- 基础服务：可撤销会话及可靠的业务更新时间令牌。
-- 事务由 manage.py 统一管理；本迁移不创建任何业务账号或演示记录。

CREATE SCHEMA auth;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;

CREATE TABLE auth.sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  user_id uuid REFERENCES public.users(id) ON DELETE RESTRICT,
  csrf_token text NOT NULL CHECK (csrf_token ~ '^[A-Za-z0-9_-]{43}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  authenticated_at timestamptz,
  last_seen_at timestamptz NOT NULL,
  idle_expires_at timestamptz NOT NULL,
  absolute_expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoked_reason text,
  CONSTRAINT sessions_identity_consistent CHECK (
    (user_id IS NULL AND authenticated_at IS NULL)
    OR (user_id IS NOT NULL AND authenticated_at IS NOT NULL)
  ),
  CONSTRAINT sessions_time_order CHECK (
    isfinite(created_at) AND isfinite(last_seen_at)
    AND isfinite(idle_expires_at) AND isfinite(absolute_expires_at)
    AND created_at <= last_seen_at
    AND last_seen_at < idle_expires_at
    AND idle_expires_at <= absolute_expires_at
    AND (authenticated_at IS NULL OR (
      isfinite(authenticated_at)
      AND created_at <= authenticated_at AND authenticated_at <= last_seen_at
    ))
  ),
  CONSTRAINT sessions_anonymous_fixed_expiry CHECK (
    user_id IS NOT NULL OR idle_expires_at = absolute_expires_at
  ),
  CONSTRAINT sessions_revocation_consistent CHECK (
    (revoked_at IS NULL AND revoked_reason IS NULL)
    OR (revoked_at IS NOT NULL AND revoked_reason IS NOT NULL
      AND isfinite(revoked_at) AND revoked_at >= created_at
      AND revoked_reason IN (
        'logout', 'password_changed', 'password_reset', 'disabled',
        'expired', 'replaced', 'restored'
      ))
  )
);

CREATE INDEX sessions_user_active_idx ON auth.sessions(user_id)
  WHERE user_id IS NOT NULL AND revoked_at IS NULL;
CREATE INDEX sessions_expiration_idx ON auth.sessions(idle_expires_at)
  WHERE revoked_at IS NULL;
CREATE INDEX sessions_revoked_idx ON auth.sessions(revoked_at)
  WHERE revoked_at IS NOT NULL;

COMMENT ON SCHEMA auth IS '基础服务的技术认证结构，与业务表及迁移记录隔离';
COMMENT ON TABLE auth.sessions IS '匿名CSRF引导与已登录会话；保存随机凭据摘要，撤销后不得作为有效登录使用';
COMMENT ON COLUMN auth.sessions.id IS '内部会话编号，不作为浏览器Cookie凭据';
COMMENT ON COLUMN auth.sessions.token_hash IS '原始32字节随机会话凭据的SHA-256小写十六进制摘要，不存原凭据';
COMMENT ON COLUMN auth.sessions.user_id IS '已登录用户；匿名会话为空';
COMMENT ON COLUMN auth.sessions.csrf_token IS '独立32字节随机令牌的无填充base64url文本，仅通过本会话返回，不记录日志';
COMMENT ON COLUMN auth.sessions.created_at IS '服务器创建时间';
COMMENT ON COLUMN auth.sessions.authenticated_at IS '登录时间；匿名会话为空';
COMMENT ON COLUMN auth.sessions.last_seen_at IS '最近有效业务请求时间；与业务updated_at无关';
COMMENT ON COLUMN auth.sessions.idle_expires_at IS '服务器空闲到期时间，不晚于绝对到期；匿名会话不滑动';
COMMENT ON COLUMN auth.sessions.absolute_expires_at IS '服务器最晚到期时间；具体时长由服务配置，不在SQL写死';
COMMENT ON COLUMN auth.sessions.revoked_at IS '撤销时间；为空也不代表未超时，读取仍必须检查两个到期时间';
COMMENT ON COLUMN auth.sessions.revoked_reason IS '撤销原因；restored表示从备份恢复后统一作废旧凭据';

GRANT USAGE ON SCHEMA auth TO qingjuan_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON auth.sessions TO qingjuan_app;
REVOKE ALL ON SCHEMA infra FROM qingjuan_app;

CREATE OR REPLACE FUNCTION public.qj_touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.id IS DISTINCT FROM OLD.id THEN
    RAISE EXCEPTION 'record id is immutable' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'creation time is immutable' USING ERRCODE = '23514';
  END IF;
  NEW.updated_at := greatest(clock_timestamp(), OLD.updated_at + interval '1 microsecond');
  RETURN NEW;
END $$;

COMMENT ON FUNCTION public.qj_touch() IS '保留业务编号与创建时间不可变；每次UPDATE的updated_at严格大于旧值至少一微秒';
