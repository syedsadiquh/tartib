# Security policy

Tartib holds OAuth tokens for a real Google Calendar, so a flaw here can read or rewrite
someone's schedule. Please report privately — **never** in a public issue.

## Reporting

Use GitHub's [private vulnerability reporting](https://github.com/syedsadiquh/tartib/security/advisories/new).
Include what you did, what happened, and the version from the app footer or `/api/health`.

There is no bounty and no SLA. As a single-maintainer project, expect an answer when there is
one worth giving.

## In scope

- Token handling, encryption at rest (`APP_ENCRYPTION_KEY`), session or passkey bypass
- The calendar writer writing outside the calendars it owns, or outside the app's own events
- Any path that puts a secret in a log, an error response, or the engine log
- Injected or untrusted input reaching the scheduler, capture parser, or Notion mirror

## Cryptography

The app **generates and verifies no RSA or elliptic-curve keys**. Stored secrets are sealed with
AES-256-GCM under a key derived from `APP_ENCRYPTION_KEY`; session and magic-link tokens are
HMAC-SHA256 keyed by `APP_SESSION_SECRET`. AES-256 keeps a 128-bit margin against Grover's search,
so no symmetric primitive here needs replacing for the post-quantum transition. The asymmetric
crypto that remains is protocol-owned and cannot be swapped out: WebAuthn passkey signatures
(ES256/EdDSA, spec + authenticator hardware), Web push VAPID (ES256, RFC 8292), and the peer
certificates behind Google, SMTP and TLS (hybrid X25519MLKEM768 key exchange is already negotiated
by OpenSSL 3.5 and Go/Caddy). Rationale and the full inventory: `docs/decisions.md`, D-77.

## Out of scope

- Reports from automated scanners with no demonstrated impact
- Missing headers on a deployment that is not this repo's (see `docs/runbook.md`)
- Bugs that are merely wrong scheduling — those are ordinary issues
