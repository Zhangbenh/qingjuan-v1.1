\set ON_ERROR_STOP on

-- 仅在 manage.py 创建的隔离测试库执行；会话凭据和人物均为固定虚构样例。
CREATE TEMP TABLE foundation_test_results (label text PRIMARY KEY);
CREATE FUNCTION pg_temp.foundation_assert(condition boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF condition IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'ASSERTION FAILED: %', label;
  END IF;
  INSERT INTO foundation_test_results VALUES (label);
END $$;

CREATE FUNCTION pg_temp.foundation_expect_failure(command text, label text, expected_state text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE failure_code text;
BEGIN
  BEGIN
    EXECUTE command;
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS failure_code = RETURNED_SQLSTATE;
    IF failure_code <> expected_state THEN
      RAISE EXCEPTION 'Unexpected failure [%] for %', failure_code, label;
    END IF;
    INSERT INTO foundation_test_results VALUES (label);
    RETURN;
  END;
  RAISE EXCEPTION 'EXPECTED REJECTION DID NOT OCCUR: %', label;
END $$;

INSERT INTO public.users(id,name,login_name,password_hash,role,created_at,updated_at)
VALUES ('20000000-0000-4000-8000-000000000001','基础验证教师（虚构）',
 'foundation_teacher','test-only-not-a-login-secret','teacher',
 '2026-01-01T00:00:00Z',now() + interval '1 day');

CREATE TEMP TABLE foundation_times AS
SELECT id,created_at,updated_at FROM public.users
WHERE id='20000000-0000-4000-8000-000000000001';
UPDATE public.users SET name='基础验证教师二（虚构）',updated_at='2000-01-01'
WHERE id='20000000-0000-4000-8000-000000000001';
SELECT pg_temp.foundation_assert(
 (SELECT u.updated_at = t.updated_at + interval '1 microsecond'
  AND u.created_at=t.created_at FROM public.users u JOIN foundation_times t USING(id)),
 'future existing timestamp advances by one microsecond despite caller value');
UPDATE foundation_times SET updated_at=(SELECT updated_at FROM public.users WHERE id=foundation_times.id);
UPDATE public.users SET name=name WHERE id='20000000-0000-4000-8000-000000000001';
SELECT pg_temp.foundation_assert(
 (SELECT u.updated_at > t.updated_at FROM public.users u JOIN foundation_times t USING(id)),
 'successive updates strictly advance timestamp');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE public.users SET id='20000000-0000-4000-8000-000000000099'
 WHERE id='20000000-0000-4000-8000-000000000001'
$q$,'record identity remains immutable','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE public.users SET created_at=created_at + interval '1 second'
 WHERE id='20000000-0000-4000-8000-000000000001'
$q$,'creation time remains immutable','23514');

INSERT INTO auth.sessions(id,token_hash,csrf_token,created_at,last_seen_at,idle_expires_at,absolute_expires_at)
VALUES ('20000000-0000-4000-8000-000000000010',repeat('a',64),repeat('A',43),
 now(),now(),now()+interval '15 minutes',now()+interval '15 minutes');
INSERT INTO auth.sessions(id,token_hash,user_id,csrf_token,created_at,authenticated_at,last_seen_at,idle_expires_at,absolute_expires_at)
VALUES ('20000000-0000-4000-8000-000000000011',repeat('b',64),
 '20000000-0000-4000-8000-000000000001',repeat('B',43),
 now(),now(),now(),now()+interval '30 minutes',now()+interval '12 hours');
-- 允许保存历史已超时会话，以便状态判定、维护清理及恢复验证。
INSERT INTO auth.sessions(id,token_hash,csrf_token,created_at,last_seen_at,idle_expires_at,absolute_expires_at)
VALUES ('20000000-0000-4000-8000-000000000012',repeat('c',64),repeat('C',43),
 now()-interval '1 hour',now()-interval '1 hour',now()-interval '45 minutes',now()-interval '45 minutes');

SELECT pg_temp.foundation_assert((SELECT count(*)=3 FROM auth.sessions),
 'anonymous authenticated and expired sessions persist');
SELECT pg_temp.foundation_expect_failure($q$
 INSERT INTO auth.sessions(token_hash,csrf_token,last_seen_at,idle_expires_at,absolute_expires_at)
 VALUES(repeat('a',64),repeat('D',43),now(),now()+interval '1 minute',now()+interval '1 minute')
$q$,'session credential digest is unique','23505');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET token_hash='raw-cookie-value' WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'only sha256 hexadecimal credential digests accepted','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET csrf_token='short' WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'csrf token length is checked','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET csrf_token=repeat('+',43) WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'csrf token alphabet is base64url','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET user_id='20000000-0000-4000-8000-000000000001'
 WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'authenticated user requires authentication time','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET user_id=NULL WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'anonymous session cannot retain authentication time','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET user_id='20000000-0000-4000-8000-000000000099'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'session user must exist','23503');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET last_seen_at=created_at-interval '1 microsecond'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'last seen cannot precede creation','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET idle_expires_at=absolute_expires_at+interval '1 second'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'idle expiration cannot exceed absolute expiration','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET idle_expires_at=last_seen_at
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'valid request timestamp must precede expiration','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET authenticated_at=created_at-interval '1 second'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'authentication cannot precede session creation','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET idle_expires_at=absolute_expires_at-interval '1 minute'
 WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'anonymous session has a fixed common expiry','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET absolute_expires_at='infinity',idle_expires_at='infinity'
 WHERE id='20000000-0000-4000-8000-000000000010'
$q$,'unbounded session expiry is rejected','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET revoked_reason='logout'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'revocation reason requires time','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET revoked_at=now(),revoked_reason='unknown'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'revocation reason is constrained','23514');
SELECT pg_temp.foundation_expect_failure($q$
 UPDATE auth.sessions SET revoked_at=created_at-interval '1 microsecond',revoked_reason='logout'
 WHERE id='20000000-0000-4000-8000-000000000011'
$q$,'revocation cannot precede creation','23514');

UPDATE auth.sessions SET last_seen_at=last_seen_at+interval '1 minute',
 idle_expires_at=idle_expires_at+interval '1 minute'
WHERE id='20000000-0000-4000-8000-000000000011';
SELECT pg_temp.foundation_assert(
 (SELECT last_seen_at=created_at+interval '1 minute' FROM auth.sessions
  WHERE id='20000000-0000-4000-8000-000000000011'),
 'authenticated session activity can slide within absolute limit');
SELECT pg_temp.foundation_assert(
 (SELECT u.updated_at=t.updated_at+interval '1 microsecond'
  FROM public.users u JOIN foundation_times t USING(id)),
 'session activity never touches business updated_at');
UPDATE auth.sessions SET revoked_at=clock_timestamp(),revoked_reason='logout'
WHERE id='20000000-0000-4000-8000-000000000011';
SELECT pg_temp.foundation_assert(
 NOT EXISTS(SELECT FROM auth.sessions WHERE token_hash=repeat('b',64)
  AND revoked_at IS NULL AND idle_expires_at>now() AND absolute_expires_at>now()),
 'revoked credential is excluded from valid sessions');
SELECT pg_temp.foundation_assert(
 EXISTS(SELECT FROM auth.sessions WHERE token_hash=repeat('b',64) AND revoked_reason='logout'),
 'revoked session remains recorded');
SELECT pg_temp.foundation_assert(
 NOT EXISTS(SELECT FROM auth.sessions WHERE token_hash=repeat('c',64)
  AND revoked_at IS NULL AND idle_expires_at>now() AND absolute_expires_at>now()),
 'expired session is not valid even without revoked timestamp');

SELECT pg_temp.foundation_assert(has_schema_privilege('qingjuan_app','auth','USAGE')
 AND NOT has_schema_privilege('qingjuan_app','auth','CREATE'),
 'application can use auth schema but cannot create objects');
SELECT pg_temp.foundation_assert(has_table_privilege('qingjuan_app','auth.sessions','SELECT,INSERT,UPDATE,DELETE')
 AND NOT has_table_privilege('qingjuan_app','auth.sessions','TRUNCATE'),
 'application has only required session CRUD');
SELECT pg_temp.foundation_assert(NOT has_schema_privilege('qingjuan_app','infra','USAGE')
 AND NOT has_table_privilege('qingjuan_app','infra.schema_migrations','SELECT'),
 'application cannot inspect migration infrastructure');

-- 实际以应用角色跨事务读写，避免仅检验元数据授权。
SET ROLE qingjuan_app;
BEGIN;
INSERT INTO auth.sessions(id,token_hash,csrf_token,last_seen_at,idle_expires_at,absolute_expires_at)
VALUES('20000000-0000-4000-8000-000000000013',repeat('d',64),repeat('D',43),
 now(),now()+interval '15 minutes',now()+interval '15 minutes');
COMMIT;
BEGIN;
UPDATE auth.sessions SET revoked_at=clock_timestamp(),revoked_reason='restored'
WHERE id='20000000-0000-4000-8000-000000000013';
COMMIT;
RESET ROLE;
SELECT pg_temp.foundation_assert(
 (SELECT revoked_reason='restored' FROM auth.sessions
  WHERE id='20000000-0000-4000-8000-000000000013'),
 'application session writes and revocation persist across transactions');
SET ROLE qingjuan_app;
DELETE FROM auth.sessions WHERE id='20000000-0000-4000-8000-000000000013';
RESET ROLE;
SELECT pg_temp.foundation_assert(
 NOT EXISTS(SELECT FROM auth.sessions WHERE id='20000000-0000-4000-8000-000000000013'),
 'application can clean disposable sessions');

SELECT 'PASS ' || count(*) || ' foundation SQL assertions' FROM foundation_test_results;
