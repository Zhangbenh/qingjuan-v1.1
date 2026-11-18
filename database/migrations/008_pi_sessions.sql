-- Independent Pi student sessions; existing web sessions retain their original deadlines.
ALTER TABLE auth.sessions
  ADD COLUMN policy text NOT NULL DEFAULT 'web'
    CHECK (policy IN ('web', 'pi_anonymous', 'pi_remembered')),
  ALTER COLUMN idle_expires_at DROP NOT NULL,
  ALTER COLUMN absolute_expires_at DROP NOT NULL;

ALTER TABLE auth.sessions DROP CONSTRAINT sessions_time_order;
ALTER TABLE auth.sessions ADD CONSTRAINT sessions_time_order CHECK (
  isfinite(created_at) AND isfinite(last_seen_at)
  AND created_at <= last_seen_at
  AND (authenticated_at IS NULL OR (
    isfinite(authenticated_at)
    AND created_at <= authenticated_at AND authenticated_at <= last_seen_at
  ))
  AND (
    (policy = 'pi_remembered'
      AND user_id IS NOT NULL AND authenticated_at IS NOT NULL
      AND idle_expires_at IS NULL AND absolute_expires_at IS NULL)
    OR
    (policy IN ('web', 'pi_anonymous')
      AND idle_expires_at IS NOT NULL AND absolute_expires_at IS NOT NULL
      AND isfinite(idle_expires_at) AND isfinite(absolute_expires_at)
      AND last_seen_at < idle_expires_at AND idle_expires_at <= absolute_expires_at)
  )
);
ALTER TABLE auth.sessions ADD CONSTRAINT sessions_pi_anonymous_identity CHECK (
  policy <> 'pi_anonymous' OR user_id IS NULL
);

COMMENT ON COLUMN auth.sessions.policy IS
  'web: unchanged web session; pi_anonymous: short Pi CSRF bootstrap; pi_remembered: revocable student-only Pi session without server idle/age expiry';
COMMENT ON COLUMN auth.sessions.idle_expires_at IS
  'Finite web/anonymous idle deadline; NULL only for authenticated pi_remembered sessions';
COMMENT ON COLUMN auth.sessions.absolute_expires_at IS
  'Finite web/anonymous absolute deadline; NULL only for authenticated pi_remembered sessions';
