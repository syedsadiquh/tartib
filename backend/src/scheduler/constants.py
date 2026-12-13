"""Technical (non-scheduling) time constants (SET-0).

Scheduling minutes, windows and thresholds live in the ``app_setting`` table and are
read through ``services/settings.py`` — never here. Only protocol/transport timeouts
belong in this module, and ``scripts/check_no_magic_numbers.py`` treats them as the
single allowed source of named integers.
"""

from __future__ import annotations

#: How long completed tasks stay in the default task list (BE-07).
TASK_DONE_RETENTION_DAYS = 7

#: Undo window after a destructive user action (BE-06).
UNDO_WINDOW_SEC = 15

#: Magic-link lifetime (BE-03).
MAGIC_LINK_TTL_MIN = 15

#: Lifetime of the signed passkey-ceremony challenge cookie (BE-04).
PASSKEY_CHALLENGE_TTL_MIN = 5

#: Random bytes in one WebAuthn challenge (BE-04).
PASSKEY_CHALLENGE_BYTES = 32

#: Browser ceremony timeout advertised in the WebAuthn options, in milliseconds (BE-04).
PASSKEY_TIMEOUT_MS = 60000

#: Cookie holding the signed challenge during a passkey ceremony (BE-04).
PASSKEY_COOKIE_NAME = "webauthn_challenge"

#: Magic-link requests allowed per rolling window (BE-03).
MAGIC_LINK_REQUESTS_PER_HOUR = 5

#: Window, in minutes, for the magic-link request allowance (BE-03).
RATE_LIMIT_WINDOW_MIN = 60

#: Entropy, in bytes, of session and magic-link tokens (BE-03).
AUTH_TOKEN_BYTES = 32

#: Google push channel lifetime we request, in seconds (IN-15; the provider's maximum).
GOOGLE_WATCH_TTL_SEC = 604800

#: A channel this close to expiry is renewed before Google drops it (IN-15).
GOOGLE_WATCH_RENEW_HOURS = 48

#: Entropy, in bytes, of the channel token Google echoes back to the webhook (IN-15).
GOOGLE_CHANNEL_TOKEN_BYTES = 32

#: Entropy, in bytes, of an agent token's random part (BE-21).
AGENT_TOKEN_BYTES = 32

#: Agent request rows kept in the rolling-hour window for the rate limit (BE-21).
AGENT_RATE_WINDOW_MIN = 60

#: Delay before the webhook's queued sync runs, so Google's write lands first (IN-15).
GOOGLE_WATCH_SYNC_DELAY_SEC = 1

#: Polling fallback while push channels are unhealthy (IN-15).
GOOGLE_WATCH_FALLBACK_INTERVAL_MIN = 1

#: Slack around a suggested habit window, on each side of the recurring series (BE-25).
ONBOARDING_WINDOW_PAD_MIN = 30

#: Master-key length behind ``APP_ENCRYPTION_KEY`` and the AES-256 key derived from it (D-77).
SECRET_KEY_BYTES = 32

#: AES-GCM nonce length, in bytes, for one sealed secret (D-77).
SECRET_NONCE_BYTES = 12

#: Version tag on secrets-at-rest ciphertext; legacy Fernet tokens carry none (D-77).
SECRET_CIPHERTEXT_PREFIX = b"v2"

#: Sliding browser-session lifetime (BE-03).
SESSION_TTL_DAYS = 30

#: Idle time after which a session's expiry is pushed forward again (BE-03).
SESSION_REFRESH_AFTER_DAYS = 1

#: Cookie and CSRF names the web client uses (04-backend-api §0.2).
SESSION_COOKIE_NAME = "sid"
SESSION_COOKIE_MAX_AGE_SEC = SESSION_TTL_DAYS * 24 * 60 * 60
CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "tartib"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: OAuth ``state`` parameter lifetime (IN-02).
OAUTH_STATE_TTL_MIN = 10

#: Refresh Google tokens this long before they expire (IN-02).
TOKEN_REFRESH_LEAD_MIN = 5

#: Queue retry backoff, in seconds, per attempt.
RETRY_BACKOFF_SEC = (5, 30, 120)

#: How often the worker polls the ``job`` table (06-worker-and-jobs, D-29).
JOB_POLL_INTERVAL_SEC = 1

#: SMTP socket timeout for one delivery attempt (IN-13).
SMTP_TIMEOUT_SEC = 10

#: Outbound calendar write attempts before the change is rolled back (IN-06).
CALENDAR_WRITE_ATTEMPTS = 2

#: Every route is mounted under this prefix (D-46). Routers compose it; nothing else
#: spells a version. ``/api/docs`` and ``/api/openapi.json`` stay outside it on purpose.
API_PREFIX = "/api/v1"
