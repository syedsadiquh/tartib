# 00 — Roadmap & Progress Tracker

**Releases:** each milestone ends with the release shown in its heading (SemVer — see
`12-versioning.md`). Fixes between milestones ship as patch releases.

**How to use:** pick the first unchecked package whose dependencies are all checked, do it
fully (see `README.md` → "How an implementing agent must work"), then tick it here and add a short
note after the `—` if anything was surprising. Sizes: S ≤ 2 h · M ≈ ½ day · L ≈ 1 day.

The plan builds a **walking skeleton with fake Google first** (M0–M4). The app becomes usable
end-to-end in the browser at M7, with real Google from M5 onward. Real Google is deliberately not
on the critical path for the engine or UI.

```
M0 Foundation ─► M1 Data ─► M2 Engine ─────────────┐
                    │                               ▼
                    └──────► M3 Backend core ─► M4 Worker ─► M5 Real Google
                                   │                               │
M6 Web foundation (parallel, MSW mocks) ─► M7 Web core screens ◄───┘
                                   ▼
            M8 Agents & capture · M9 Notifications & PWA · M10 Backup & insights
                                   ▼
                          M11 Deploy & go-live ─► M12 Discord bot (optional)
```

**Parallel tracks** (if several agents work at once — never two on the same package or file):
- Track E (engine): M2 needs M0 + DB-02 (the test builders import `seed/defaults.py`); it touches only `backend/src/scheduler/engine/` and `backend/tests/engine/`.
- Track B (backend): M1 → M3 → M4 → M5.
- Track W (web): M6 can start after F-03 using MSW mocks built from the DTOs in `04-backend-api.md`;
  switch to the generated client as each endpoint lands.

---

## M0 — Foundation  →  release `v0.1.0`
- [x] F-01 Repo hygiene & Makefile — scaffold landed in `46ef9f7`; completed here: `web/.next/` ignored, `API_ORIGIN` documented in `.env.example`, dev section added to README
- [x] F-02 Backend skeleton & architecture guards — src layout on Python 3.15 (uv supplies it; system python is 3.9), console-script stubs and `constants.py` added per D-33, web make targets guarded per D-32; guards proven to fail on a planted `import sqlalchemy` and `datetime.now()`
- [x] F-03 Web skeleton — Next 16.4.6 / React 19.3 / Tailwind 4.3.3 scaffolded; `/api` rewrite + security headers proven against a live uvicorn (`server: uvicorn` on `/api/v1/health`); Vitest+MSW wired (4 tests) and `/` → `/today` verified. `make check` green with no SKIP lines — the D-32 guard retired itself as designed. Dropped `cacheComponents`/`partialPrefetching`/`next/font` from the scaffold (D-36)
- [x] F-04 Local dev stack — compose + `initdb/01-test-db.sql` had already landed in the scaffold and were untested; verified here end-to-end on Docker 29.8: PG 19 healthy on `:5433`, both `tartib` and `tartib_test` accept the app's own psycopg driver, mailpit answers 200 on `:8025`, and `PG_VERSION` sits under `/var/lib/postgresql/19`, proving the 18+ mount path. `psql` is not installed on this host, so the check used psycopg instead of the CLI the plan names. No code changes were needed
- [x] F-05 CI — four jobs in `.github/workflows/ci.yml`; green on PR #16 (`backend` 26 s, `web` 39 s, `openapi drift` 34 s, `e2e` skipped on a branch PR as designed). Dormant gates print `SKIP … (owned by …)` in the real logs, not just in the plan (D-37). First run failed because `uv sync` ran at the repo root instead of `backend/` — fixed in `8bfbced`; the coverage floor is the measured 20.66 % until M3
- [x] F-06 Conventional Commits & release-please — release-please opened its own PR on `main` and cut `v0.1.0` on 2026-11-23 (manifest, `CHANGELOG.md` and both version files bumped by the action, not by hand). `Release-As: 0.1.0` was carried by mini-PR #18 as the runbook prescribes; no commit linting ships (D-38) and scopes are areas (D-39). First tag came out `tartib-v0.1.0` — `include-component-in-tag: false` makes the next one `v0.2.0`

## M1 — Data  →  release `v0.2.0`
- [x] DB-01 ORM, mixins, migration 0001 — 40 tables across 12 modules; `0001` hand-edited for `btree_gist`, the deferrable placement exclusion and the partial unique indexes (autogenerate misses all three). `migrate` → `downgrade base` → re-`upgrade` proven on PG 19, and the four schema guarantees run against the real migration. Timestamps split into `CreatedAtMixin`/`UpdatedAtMixin` (D-41); `user_id` on 28 user-owned tables — no server default, so a missing tenant fails loudly — with the singleton constraints made per-user, so multi-user is additive later (D-42). Landed as the stack #142–#146
- [x] DB-02 Settings models & seeder — 14 section models in `services/settings_models.py` matching §3, every default imported from `seed/defaults.py` (SET-0), plus §4's 15 vocab rows; `scheduler-cli seed` prints `14 inserted / 0 existing` then `0 / 14`, and the API lifespan runs the same idempotent seeder. Strict `extra="forbid"`, the dev `owner@localhost` fallback and worker-startup seeding (deferred to WK-01 — no `worker/__main__.py` yet) are D-44.

## M2 — Engine (pure)  ← the crown jewel; do not rush  →  release `v0.3.0`
- [x] EN-01 Types & rule codes — 38 codes and 10 categories transcribed into `rules.py` (five placement codes deliberately carry no title, i.e. the UI does not log them), every §4 dataclass in `types.py` with a tz-aware check in `__post_init__`, and `EngineInvariantError` plus the `check()` stub EN-12 fills. `mypy --strict` green on `engine/`, new tests at 100 % coverage; `Interval` sits in `types.py` and `plan`/`diff` join `engine/__init__` with EN-11/EN-13 (D-45)
- [x] EN-02 Time primitives & builders — interval algebra, DST-aware local grid rounding, occupancy tracking, and seeded-default input builders; 100 % `timeutil.py` line coverage and CI green on PR #169
- [x] EN-03 Frames & office gate — added `frames.py` for day overrides, planning windows and the precedence-aware office gate, with four regression tests; D-47 accepted on PR #170. `make check` green (2026-12-11)
- [x] EN-04 Meetings, pinned, frozen — added `State` plus deterministic meeting/pinned/frozen occupancy and conflict logging; D-48 records the minimal state/meeting-ID mapping proposal. 5 package tests, 98% fixed-module coverage, and `make check` green (2026-12-11)
- [x] EN-05 Prayers & qada — added deterministic preferred placement, protected-core shifts with meeting transition gaps, qada stacking/caps, drift flags, and late-night pending-qada placement. `prayers.py` has 100% line coverage; `make check` green (196 backend, 4 web tests; 2026-12-11)
- [x] EN-06 Habits — added ordered weekly occurrence placement, nearest ideal-time moves, grid-rounded compression, no-room flags, and fixed/completed occurrence protection; D-49 records same-day window handling when `not_after <= not_before`. 12 package tests, 100% module coverage, `make check` green (208 backend, 4 web tests; 2026-12-11)
- [x] EN-07 Chunking — added grid-aligned atomic/auto/subtask chunk selection and ordered small-unit merging, including D-25’s whole-small-task rule. 18 package cases, 100% module coverage, `make check` green (226 backend, 4 web tests; 2026-12-11)
- [x] EN-08 Ordering & dependencies — added first-hit task eligibility gates and stable Kahn ordering by flagged/deadline/priority/creation/id, with dependency-chain propagation and cycle blocking. 8 package tests, 99% module coverage, `make check` green (234 backend, 4 web tests; 2026-12-11)
- [x] EN-09 Task slot search — added buffered grid search with hint retention, pinned/frozen work accounting, dependency ready-times, partial and atomic outcomes, and D-24 overflow. D-50 records placement-ID diagnostics for pinned blockers. 25 package tests, 97% module coverage, `make check` green (259 backend, 4 web tests; 2026-12-11)
- [x] EN-10 Minimal shrink — added deadline-only minimal habit shrinking with head/tail evaluation, hard-habit blocker logs, floor protection, and task flag metrics; A3/A4 paths and edge cases pass.
- [x] EN-11 Planner orchestration & precedence — added public `plan()` with configured phase order, stable output and flags, and conditional task explanations; pinned/prayer, A9, precedence reorder, office gate, and non-default settings cases pass.
- [x] EN-12 Invariant checker — enforce the nine §7 guarantees with stable error codes for overlap, rank, chunk, office, deadline, habit, qada, grid, task-result, and time-window violations; 13 malformed-output cases pass, and D-51 proposes the diagnostic code vocabulary.
- [x] EN-13 Diff, classification, requires — added exact-match removal, stable grouped pairing/IDs, D-14 safety classes, and transitive requires closure; 16 focused cases cover all decision classes and plan-to-current idempotence. D-52 records the proposed Change representation and delta rules.
- [x] EN-14 What-if — added pure counterfactual planning with task placement deltas, new chunk starts, flag changes, and freed intervals; A5 skip payoff and unchanged-plan cases pass, and `make check` is green (2026-12-11)
- [x] EN-15 Acceptance & property suite — added A1–A5/A9 acceptance coverage, Hypothesis determinism/idempotence/bounds/completeness properties, and the 60-task/8-habit/30-meeting benchmark; optimized interval normalization and task slot validation. Engine coverage is 96 %, perf stays under 500 ms, and `make check` is green (2026-12-11)

## M3 — Backend core (fake Google)  →  release `v0.4.0`
- [x] WK-01 Job queue (needed early: every mutation enqueues a replan) — queue service and worker entry point were absent; added debounced enqueueing, skip-locked claims, retry handling and concurrency coverage
- [x] BE-01 App factory & errors — the health-only factory lacked startup validation, error handlers and request context; added migration gating, structured IDs, and generated OpenAPI/Swagger docs with tested 400 schemas
- [x] BE-28 API route versioning (D-46) — versioned paths, unversioned docs, wildcard rewrite and MSW coverage were already in place; audited them, clarified WEB-04 base composition in proposed D-53, and `make check` is green
- [x] BE-02 Actor, activity, audit — the plan put sessions before attribution context; D-54 records actor-first calls, implemented for activity, audit and stamping with AGT-6 tests
- [x] BE-05 Settings read service — no validated reader or engine projection existed; added section-aware validation, session memoization and full projection from stored settings/vocabulary, with `make check` green
- [x] BE-06 Undo & idempotency — implemented actor-bound 15-second inverses, registered handlers, atomic 48-hour idempotent JSON replay, replan enqueueing, and documented the versioned undo route in Swagger/OpenAPI; `make check` green
- [x] IN-01 Crypto & secrets — added Fernet-backed encrypted storage, allow-listed env fallbacks, user-only metadata/write APIs, redacted audit records, and detailed Swagger/OpenAPI schemas; corrected Google client ID storage contract in D-56; `make check` green (2026-12-11)
- [x] IN-13 Email sender — the plan gave one sentence and no files; added `integrations/email.py` with stdlib SMTP, STARTTLS-when-advertised, encrypted `smtp_password` resolution, a typed unconfigured path (D-57) and Magic-link composition, plus 6 focused tests; no route is added here, BE-03 owns the endpoint
- [x] BE-03 Sessions & magic link — added HMAC-hashed session and single-use magic-link tokens, a sliding 30-day cookie, CSRF-checked cookie resolution in `get_actor`, owner-only `/auth/me`, session list/revoke/logout and `scheduler-cli login-link`; D-58 records the token-secret, rate-limit, redirect and error-code choices; Swagger documents every operation; `make check` green (2026-12-12)
- [x] BE-04 Passkeys — `auth/passkey.py` registers and verifies WebAuthn credentials with a signed five-minute challenge cookie, public sign-in options that issue the BE-03 session cookie, label/timestamp listing, guarded last-passkey deletion (409 `LAST_LOGIN_METHOD`) and an audited `PATCH /auth/me` rename; D-59 records the ceremony choices; Swagger documents every operation; `make check` green (2026-12-12)
- [x] BE-07 Tasks CRUD — on `feat/tasks-crud`: create, list (filters, sorts, tab counters), read,
  patch (replace-semantics subtasks, cycle check, `inbox↔backlog` moves) and soft delete with undo,
  all with gates and subject calendar inference; D-60/D-61 record the interpretations; Swagger
  documents every operation; `make check` green (2026-12-12)
- [x] BE-08 Subtasks & dependencies — `POST /tasks/{id}/subtasks/{sid}/toggle` moves `logged_min` by
  the subtask weight (clamped to the estimate) and returns an undo token; dropping a subtask through
  `PATCH` shrinks `est_min` to the retained weight (D-62); the dedupe `ON CONFLICT` predicate is now
  literal SQL so psycopg's prepared statements stop rejecting it; `make check` green (2026-12-12)
- [x] BE-09 Progress, defer, state — `POST /tasks/{id}/progress` (minutes, done or subtask ticks with
  TSK-4 state settling), `POST /tasks/{id}/defer` (deadline shifting, immediate replan, no penalty)
  and `POST /tasks/{id}/state` (transition table), each returning an undo token; D-63 records the
  semantics and the `plan_run_id` gap until BE-13; `make check` green (2026-12-12)
- [x] BE-10 Habits CRUD — create/read/list/edit/archive with SET-9 defaults, the hard-habit rule
  (HAB-2), `INVALID_WINDOW`/`MIN_ABOVE_IDEAL`/`UNKNOWN_VOCAB` validation, streak and
  `skip_warning` reporting, and a 409 `CONFIRM_REQUIRED` delete that keeps history (HAB-11); D-64
  records the payload extension and threshold constant; `make check` green (2026-12-12)
- [x] BE-11 Habit log/skip/streaks/reactivate — `services/streaks.py` owns `on_done`/`on_skip`/
  `on_missed`/`recompute`; log (tick or minutes, partial stays scheduled), skip `today`/`until` with
  ordered skips that stop at the break (A6, A7), skip-preview with HAB-8a's exact message and freed
  blocks, reactivate at streak 0 keeping history; both mutations undoable; D-65 records the payoff
  wording until BE-13; `make check` green (2026-12-12)
- [x] IN-07 Prayer times & drift — `AlAdhanTimes` port with one range call per month, `%d-%m-%Y`
  paths, strict row-date validation, cache → NOAA cross-check fallback with
  `PRAYER_TIMES_UNAVAILABLE`, drift only for computed prayers, method-name/angle tables in
  `seed/defaults.py`; recorded fixtures, no live network in tests; D-66 records the result type and
  exception split; `make check` green (2026-12-12)
- [x] BE-12 Prayers service — added prayer instance upserts, Jummah substitution, day/week APIs,
  drift/location flags, prayed/qada actions, placement release, undo and replan; D-67 records the
  calendar-writer sequencing gap, which must be closed when IN-06 lands before M3 is complete
- [x] BE-13 Snapshot & plan run — deterministic snapshots, serialized dry runs, calendar gating,
  flag/log persistence, 24-hour rejection suppression and plan review routes; D-65 payoff now
  names the task a skip enables. D-68 tracks released-interval context for the apply/worker path;
  `make check` green (469 backend, 4 web tests; 2026-12-12)
- [x] IN-04 Calendar port + fake — added the typed CalendarPort, Google API adapter, and
  process fake with dev calendars, sync tokens, ownership markers, pagination, 429 retries and
  failure injection; `make check` green (476 backend, 4 web tests; 2026-12-12)
- [x] IN-06 Outbound writer with rollback — shared retrying writer, reverse journal rollback,
  restored event ID repair; prayer actions now use this writer and preserve DB state on write
  failure; D-67 resolved by implementation and D-69 defines rollback result; `make check` green
  (483 backend, 4 web tests; 2026-12-12)
- [x] BE-14 Apply plan — transactional provider writes, reverse rollback and failed-run alerting;
  dependency-closed partial applies, D-28 overrides, attribution, activity/log rows, safe auto-apply
  and released-interval handoff; D-69 rollback IDs repaired in a separate transaction; `make check`
  green (488 backend, 4 web tests; 2026-12-12)
- [x] BE-15 Placements move/pin/+15m — move pins authoritatively through the shared writer; create,
  unpin, detail/history and task/habit progress actions include undo; past work logs against the
  task or occurrence, partial past spans split at the current instant; D-15 meeting overlaps stay
  visible; A9 snapshot and prayer overlap tests pass; `make check` green (491 backend, 4 web tests;
  2026-12-12)
- [x] BE-17 Today & Week read models — batched timeline/meeting reads, proposed-change overlays,
  weekday summaries and <=8-query API coverage; D-70 proposes next-prayer progress semantics;
  `make check` green (492 backend, 4 web tests; 2026-12-12)
- [x] BE-18 Log & activity APIs — descending `(ts,id)` keyset pagination, actor/category filters,
  stable category counts and AI/AUTO activity markers; D-71 records cursor/count scope; `make check`
  green (494 backend, 4 web tests; 2026-12-12)
- [x] BE-16 Decisions & day overrides — grouped current flags, A4 counterfactuals for all four
  levers, actor-attributed day-window CRUD and undo; D-72 proposes group/selection semantics;
  `make check` green (497 backend, 4 web tests; 2026-12-12)
- [x] BE-19 Settings write/export/import/preview — optimistic section writes/reset, redacted
  backup/import, precedence what-if and audit history; D-73 preserves unmatched host routes;
  `make check` green (500 backend, 4 web tests; 2026-12-12)
- [x] BE-20 Vocabulary API — stable keys with editable labels, complete reorder validation,
  in-use delete counts/disable, effort buffer updates, and audit/re-plan; D-74 records identity and
  calendar-option semantics; `make check` green (503 backend, 4 web tests; 2026-12-12)
- [x] BE-26 Test-only seed endpoint — `POST /__test/seed/{scenario}` wipes every table but the
  owner row and loads one of five named scenarios, `POST /__test/clock` freezes the process clock,
  and the router is mounted only for `APP_ENV=test`; the truncate/load logic sits in
  `services/test_support.py` because routers may not import models (D-76)
- [x] BE-27 Instant re-plan & live version (D-29) — migration `0002` adds the statement-level
  `bump_data_version()` triggers on the twelve schedule tables, `GET /api/v1/version` answers from
  one statement, replan payloads merge released intervals, and a test audits every mutating route
  for its replan call; D-75 fixes the payload windows and D-76 defers the in-process latency test
  to WK-02, which owns the `replan` handler

## M4 — Worker  →  release `v0.5.0`
- [x] WK-02 Scheduled jobs (register only jobs whose handlers exist) — nothing existed to schedule:
  `worker/schedules.py` now carries the `JobSpec` registry and `run_tracked`, which commits a
  `started` row, runs the handler in its own transaction and closes the row `ok`/`failed` with the
  exception class name; `hourly_plan` and `prayer_instances` are the only two whose handlers exist,
  the other eleven arrive with their packages (IN-05, WK-03/04/05, IN-08, BE-24, DP-07, `purge`) —
  D-78 records the deferrals, the fire-time `scheduled_for` and why a failure is recorded rather
  than alerted until WK-04
- [x] WK-03 Nightly habit rollover — `habits.rollover_misses` marks yesterday's undecided occurrences
  `missed` through `streaks.on_missed` (streak reset, habit stays active), creating the row when the
  lazy path never made one, logging `HAB_MISSED` under category `system` plus an activity entry, and
  leaving ended/archived habits and done/skipped rows untouched; `habit_rollover` registers at 00:05
  local. Idempotent — the second pass finds nothing to do. D-79 records the rule code and the three
  implicit behaviours.

Note: in M3, `scheduler-cli seed --dev-calendars` creates the fake calendars (02-data-model §4A)
so plans can be applied end-to-end before real Google exists.

## M5 — Real Google (IN-05 also registers its `calendar_sync` job in WK-02's schedule)  →  release `v0.6.0`
- [x] IN-02 OAuth connect/status/disconnect — `integrations/google/oauth.py` owns the PKCE
  handshake, the id_token check, refresh and revoke, each network call behind a seam so tests
  drive the real paths; `services/google.py` stores the tokens encrypted (D-77), keeps a refresh
  token Google did not re-issue, and audits `connect`/`disconnect` without recording a token.
  The callback answers with a redirect, never a JSON error, because it is the browser's landing
  page; an `invalid_grant` on refresh marks the row `revoked` so the UI can prompt a reconnect.
- [x] IN-03 Calendar discovery & routing — `integrations/google/calendars.py` lists the account
  through the port; `services/calendars.py` upserts by `google_calendar_id` with `read_meetings`
  and `writable` false on a new calendar (no guessing), clears `writable` when Google demotes the
  role, and resolves `calendars.seed_names` plus subject `meta.default_calendar` names to ids by
  exact case-insensitive summary — an unmatched name stays a name and shows as unrouted.
  `GET /calendars`, `GET /calendars/routing` and `PATCH /calendars/{id}` expose it; the OAuth
  callback queues `discover_calendars`, the first job kind registered outside the cron list.
- [x] IN-05 Inbound sync — `services/calendar_sync.py` reads every enabled calendar the app reads
  or writes under the same advisory lock as apply, incrementally where a sync token exists and
  over the planning window otherwise, falling back to a full read on `410 GONE`. A meeting becomes
  an `external_event` unless it is declined or cancelled; a block the owner moved in Google is
  pinned (`owner='user'`, `PINNED_LEFT_ALONE` in the log, CAL-3); one they deleted is released;
  a stray app event is recorded in `calendar_orphan` and never deleted directly. Any change queues
  a debounced `calendar_change` re-plan. `POST /sync/calendar` runs it on demand and the
  `calendar_sync` job runs it every `google.sync_interval_min`.
- [x] IN-15 Google push notifications (two-way sync) — the port gained `watch_events`/`stop_channel`
  (real client, fake and `WatchHandle`), `services/calendar_watch.py` opens one channel per
  calendar that is read or written, renews inside a 48-hour margin and stops the channel it
  replaces; `POST /api/v1/google/webhook` authenticates on the channel id plus a sha256 token
  hash, answers 200 to the `sync` handshake, and queues one debounced `sync_calendar` job for
  `exists`/`not_exists`; the daily `google_watch_renew` job keeps channels alive and an
  unhealthy watch drops polling to one minute; disconnecting Google stops every channel (D-84).
- [x] BE-25 Onboarding support — `GET /onboarding/state` reads the four flags in
  `settings.general.onboarded_steps` (a missing flag counts as not done) and `POST
  /onboarding/step` writes one through the audited settings writer, so the settings audit trail
  names who finished it; `GET /onboarding/habit-suggestions` reads the planning window of every
  calendar the app reads or writes, groups the instances by `recurringEventId` and proposes the
  median duration, the weekdays, the earliest start and latest end with 30 minutes of slack and
  the most common start time. Nothing is created until the owner accepts (D-85).
- [x] IN-12 LLM client — `integrations/llm.py` posts `{base_url}/chat/completions` through httpx
  with `response_format=json_object`, `temperature=0` and the settings timeout, and folds every
  failure (transport, non-200, non-JSON, empty choices) into one `LlmUnavailable`;
  `services/capture/llm_parse.py` renders `services/capture/prompt.txt` with today, the timezone
  and the enabled vocabulary keys, reads the API key from the secret store and returns
  `LlmParseResult(rows, used, error)` so BE-22 can fall back and still report `llm_used=false`.
  Only the model and the token counts are logged (D-86).
- [x] BE-21 Agent tokens, scopes, limits, proposals — `sch_` tokens are stored as sha256 plus a
  display prefix and shown once; `auth/scopes.py` allows exactly read, tasks.create, tasks.edit,
  blocks.move and plan.apply and rejects tasks.delete/habits/settings by name; `api/deps.py`
  resolves `Authorization: Bearer` into `agent:<name>` (401 unknown or revoked, 429 with
  `Retry-After` past the hourly limit or the daily row cap) and requires `read` on safe methods;
  `services/agents.gate` executes a mutating call marked auto-approved, or stores the exact payload
  as an `agent_proposal` and answers 202; approving replays it through the same service with
  `auto_approved=false`, so the record carries AI but not AUTO; the owner-only token, activity and
  proposal routes round it out (D-87).
- [x] BE-22 NL capture & bulk import (needed by WEB-14) — `services/capture/parser.py` reads one
  line into a `DraftRow` (duration rounded to the slot grid, priority words, `before|by|due`
  deadlines in the settings zone, subject → its default calendar and effort, `after <title>`
  dependencies among the rows of one paste) and splits a paste on lines, bullets, numbered lists
  and `|` columns (D-89); `services/capture/bulk.py` stores a paste as a draft `import_batch` with
  the review header's stats, edits one row and recomputes its issues, commits each included row
  through `tasks_service.create` under a savepoint with per-row `created`/`rejected` and optional
  `then_plan`, and discards a draft (D-90); `POST /tasks/bulk` `mode=commit` is the agent's
  one-shot path — `batch_max` enforced, written at once when `tasks.create` is auto-approved, else
  a `bulk_create` proposal beside an `import_batch(source='agent')` the owner approves in the same
  review table (D-91).

## M6 — Web foundation  →  release `v0.7.0`
- [x] WEB-01 Tokens, fonts, theme — Figma sheet is canonical (D-96): `tokens.css` (20 tokens × 2 themes, 10 type levels, squircle radii, shadows, motion), `blockStyles.ts`, `theme.ts` with a pre-paint script, Plus Jakarta Sans + JetBrains Mono via `next/font`; preview at `/design-preview` with `/__design` as a dev-only alias (D-98)
- [x] WEB-02 Component library — complete across slices (#263–#270): Button, IconButton, Badge, MarkerAI/Auto, Time, Duration, Card/Section/Stat, Kbd, Skeleton/EmptyState/ErrorState; overlays (Sheet, Drawer, Popover, DropdownMenu, ContextMenu, ConfirmDialog); form controls (Switch, Checkbox, Select, Combobox, NumberStepper, TimeInput, DateInput); interaction primitives (Chip, LongPress, SegmentedProgress, StreakDots, Toaster + `toastUndo`). Every component renders in both themes at `/__design`, each with tests
- [x] WEB-04 API client & hooks — client (#271), `lib/time.ts` (#272), query hooks (#273) and mutations (#274). Typed `openapi-fetch` client (`X-Requested-With`, `Idempotency-Key` on writes, `ApiError` from the envelope, 401 → `/login?next=`), `qk` factory, query-client defaults (30 s / refocus / 1 query retry / 0 mutation retry); zone-explicit date maths proven under three device timezones; read hooks per feature; mutations for subtask toggle, progress, task state, habit log/skip and prayer prayed, with optimistic patches only where the arithmetic is exact (toggle, minutes) and `toastUndo` carrying the server's own label on every undo token
- [x] WEB-03 Shells, nav, precedence rail, shortcuts — `shell/` (#275): `DesktopShell` (rail 220/56 px, header with the ⇄ re-plan badge off `today.plan.ask_count`, `⌘N` capture) and `MobileShell` (large title, avatar sheet for Insights/Log/Decisions/Settings, 56 px capture FAB, five-tab bar), precedence rail reading the user's own order from `/settings`, `useBreakpoint` over `matchMedia`, `shortcuts.ts` as a pure table + matcher (`⌘K`, `⌘N`/`c`, `⌘R`/`r`, `g t|w|k|h|p`, `?`) with a `?` help sheet, `(app)/layout.tsx` guard via `/auth/me`
- [x] WEB-05 Auth screens — `/login` (#279): email → "Check your inbox" (the 202 means the form never says whether the address exists), passkey sign-in via `@simplewebauthn/browser` with the options/verify round trip and a cancelled ceremony treated as nothing, `features/auth/AddPasskeyCard` offered once per device while `has_passkey` is false (dismissal in `localStorage`, capability via `useSyncExternalStore` so nothing flashes), `(auth)` layout. Session list in Settings → Account ships with WEB-24
- [x] WEB-06 Command palette — `cmdk` at ⌘K or `?palette=1` (#280): navigation, actions (capture, review, re-plan), habits with the three skip variants (today ↵ / until tomorrow ⌥↵ / until end of week), tasks (done, defer to tomorrow, open), prayers (mark prayed), and a task-shaped query (`2h DBMS before fri`) offered first as "Add task “…”" → capture prefilled. Items are built by a pure `paletteItems.ts`, so what a query produces is tested without a dialog; day keys come from the server's `today`, never `Date.now()` in render
- [x] WEB-07 Errors, toasts, offline banner — `(app)/error.tsx` (retry re-renders the segment, digest shown), `global-error.tsx` (own `<html>`, inline styles because the stylesheet may be what failed), `not-found.tsx`, `shell/OfflineBanner.tsx` on `online`/`offline`, and the toaster mounted once in the root layout so the login screen reports errors too (#277)
- [x] WEB-28 Live refresh — `api/hooks/useLiveVersion.ts` (#278): polls `/version` at 5 s visible, 1 s for 20 s after any mutation settles (subscribed on the mutation cache, so future mutations inherit it), off while hidden with an immediate check on focus/online; a `data_version` bump invalidates today, all weeks, plan, all task lists, habits, all prayer days and decisions; `usePulseOnIncrease` rings the ⇄ badge on 0 → n
- [x] F-07 Version surfaces (health, footer, mismatch banner) — `/health` now returns `app_version` (from distribution metadata, not the drifting `__version__` literal) and `git_sha` from the build arg (`GIT_SHA` in the typed `Env`) (#281); web shows "Tartib v… · API v…" in Settings and a banner when major.minor differ, fed by `NEXT_PUBLIC_APP_VERSION` set from `package.json` in `next.config.ts`

## M7 — Web core screens  →  release `v0.8.0`
- [x] WEB-10 Today — `features/today`: stat strip, day timeline (shared `BlockCard`/`Timeline`/`BlockDrawer`), in-progress card with +15m/+30m/Done, habits today (tick/skip), next prayer (mobile), up-next, engine notices, flags card to `/decisions`; loader/error/empty states; proposal ghosts land with WEB-20
- [x] WEB-13 Tasks list — `features/tasks`: tabbed server-filtered list (All/Inbox/Scheduled/Overdue/Flagged/Backlog/Done/By agent/Auto-approved/Created by me, tab→query mapping in `useTasks`), grouped sections, search (`/` focuses), desktop table (subject/est/priority/calendar/deadline/split/last-change, overdue red, <24h amber, AI/AUTO markers), row Done/Defer/Backlog/Delete, multi-select bulk (backlog/defer), mobile cards with swipe-left-to-backlog; capture wiring lands with WEB-14
- [x] WEB-14 Capture — `features/capture`: local parser ported from the backend with shared parity fixtures (no network while typing), Quick Capture sheet (Figma 1:12723/12886) with live chips, manual Title/Estimate/Priority + More options (Deadline/Effort/Split/Min chunk/Subject/Calendar/Depends on/Defer until), subtasks with weight sum, Notes, explicit AI parse (AI-changed fields underlined), Enter = save, ⌘Enter = save & plan → `?review=1`; mounted in the shell (⌘N, FAB, `?capture=1`, palette, tasks "+ New task")
- [x] WEB-15 Task detail drawer — `/tasks/:id` in-flow drawer (`features/tasks/TaskDetailDrawer`): inline-editable title, priority/est/due/state chips + AI/AUTO markers, subtasks (toggle, weights sum, split editor), placement strip, save-on-change properties (effort/estimate/logged/deadline/split/min chunk/depends-on/buffer/calendar/subject), blocked-by flag detail, activity history, Pin time / Split / Skip / Done footer
- [x] WEB-17 Habits & editor — `features/habits`: header counts, habit cards (weekday letters, ideal→min, window, streak dots, compression/warning status, hard-habit label), Tick/Skip today, Ended section with Reactivate, collapsed Archived, "Under pressure" explainer panel, editor sheet (days, durations, window, priority, compressible switch disabled for hard habits, calendar; create + save-on-change PATCH), delete via confirm dialog
- [x] WEB-18 Skip / skip-until / delete / reactivate — skip-until sheet (quick picks + date picker, server consequence preview with streak-end warning and freed blocks before confirming, confirm label changes when the streak ends), long-press on a habit card opens it, streak states on cards (held at 1 skip, warning + "1 left" pill at 2), reactivate sheet (today/tomorrow with best-streak stats); delete shipped with WEB-17
- [x] WEB-19 Prayers — `features/prayers`: header (location/method/timezone/precedence overlap note), today's list with status text (next countdown, done, shifted with moved times, qada), fixed/computed tags, next-7-days grid, rule card, per-prayer config card, drift-guard card, mobile next-prayer countdown ring; prayer sheet with Mark prayed and qada "Move earlier & mark prayed"
- [x] WEB-11 Week grid (desktop, drag = pin) — `features/week`: settings-week columns with office shading, done/deadline/overload headers, blocks by time; dnd-kit drag for task chunks/habits (snapped to slot granularity, refused over prayers/qada with an inline reason, allowed over meetings), tray drag creates placements pinned, block ⋯ menu (Open/Pin here/Unpin/Mark done/Defer-or-Skip/Extend-Shorten 30m), BlockDrawer on click
- [x] WEB-12 Week agenda (mobile) — grouped day list (accent TODAY header, done totals, red FLAGGED overload headers, "would shrink" notes on compressed habits), tap → BlockDrawer, swipe-left → defer task / skip habit with undo, sticky OVERLOAD footer to `/decisions`; rendered below md in place of the grid
- [x] WEB-20 Plan review on the calendar (ghost overlay) — ghosts on Today/Week/agenda with persisted toggle (#305); review panel (desktop side panel, mobile sheet, `?review=1`): accept-all default with requires-closure unchecking, Not now reject, Later-date defer+replan, ghost-drag overrides ("will be pinned"), auto-apply-safe toggle, hard-confirm apply with per-kind summary; nothing writes until Apply confirms
- [x] WEB-21 Decisions — `features/decisions`: grouped overload cards (needs/placed/short, FLAGGED, lazy levers with clears-flag marks, one-tap apply + undo, "if you do nothing" note, shrink-rule side panel), needs-fields inline editors (est/priority/calendar patch in place), blocked cards with Unpin for pinned conflicts, agent proposals Approve/Reject, prayer-drift card, honest empty state; rail badge count wired from the decisions query
- [x] WEB-22 Engine log — `features/log`: range Today|Week (timezone-aware local-midnight bounds), category chips with server counts (Shrinks/Held/Prayers/Released/Flags/Pins/Apply) + actor filter, cursor paging on scroll, rows with category badges, effect summaries, AI/AUTO markers and live-token Undo; rows expand inline (rule/actor/effect) — the log DTO carries no subject id for a subject drawer
- [x] WEB-24 Settings — shell with grouped nav + live-save header (#309); Precedence with preview-gated save + Prayers (#310); Calendars/routing, Google account + write-only secrets, Notifications, Backup (export/import dry-run), Monitoring thresholds + secrets, Agent defaults, Account & security (passkeys/sessions/display name), Audit log, Vocabularies (tabs, rename/reorder, disable-on-409, subject meta, create)
- [x] WEB-27 Onboarding — first-run wizard at `/onboarding` (auth gate redirects until all steps handled, fails open on state-read errors): Connect Google → Location & method (geolocation or lat/lon, seeded method default, saves prayers section) → Office hours quick editor → Calendars & seed habits (read/writable ticks, routes summary, recurring-series suggestions with editable ideal/min, accept creates the habit); every step skippable (marks handled, progress server-side), Finish runs the first plan and opens `/week?review=1`; read-only until then

## M8 — Agents & capture (UI)  →  release `v0.9.0`
- [ ] WEB-16 Bulk import & review —
- [ ] WEB-25 Agent access —

## M9 — Notifications & PWA  →  release `v0.10.0`
- [ ] IN-10 Web Push —
- [ ] IN-11 Discord alerts —
- [ ] WK-04 Notifications dispatcher —
- [ ] WK-05 Heartbeat & watchdog —
- [ ] WEB-08 PWA shell —
- [ ] WEB-09 Offline outbox —
- [ ] WEB-26 Push subscription & actions —

## M10 — Backup, insights, recurrence  →  release `v0.11.0`
- [ ] IN-08 Notion mirror —
- [ ] IN-09 Notion restore —
- [ ] BE-23 Insights —
- [ ] WEB-23 Insights screen —
- [ ] BE-24 Recurring tasks —

## M11 — Deploy & go-live  →  release `v1.0.0`
- [ ] DP-01 Dockerfiles —
- [ ] DP-02 Compose with memory caps —
- [ ] DP-03 Caddyfile —
- [ ] DP-04 Secrets & .env —
- [ ] DP-05 VPS bootstrap —
- [ ] DP-06 Deploy script —
- [ ] DP-07 Backups —
- [ ] IN-14 Drive upload for pg_dump (optional) —
- [ ] DP-08 Runbook —
- [ ] DP-09 Vercel deployment of the web app —
- [ ] Manual verification checklist (11-testing.md §4) —

## M12 — Optional  →  release `v1.1.0`
- [ ] BOT-01 Bot skeleton —
- [ ] BOT-02 Commands —
- [ ] BOT-03 Packaging —

---

## Out of scope (do not build — requirements §3)
Meetings/booking links, multi-user, AI prioritisation, native apps, 7-column week on mobile,
importing from Todoist/Linear/Asana.
