# Decision Log

Every place where the plans resolve an ambiguity, a contradiction, or a gap in
`01-requirements.md` / `02-engine-spec.md` is recorded here. **The requirements docs stay the
source of truth for product rules; this file records how the build interprets them.**

Implementing agents: if you hit a new ambiguity, **stop, add an entry here with status
`PROPOSED`, and choose the most conservative option** (the one that writes less, moves less, and
flags more). Never silently invent a rule.

Status values: `ACCEPTED` (owner agreed or it is a direct consequence of the spec) ·
`PROPOSED` (planner's call — owner should confirm; build may proceed with it).

---

## D-01 — Engine is built from the spec as a pure module · ACCEPTED (owner, 2026-11-22)

**Decision.** Build a **pure, deterministic engine package** (`backend/src/scheduler/engine/`)
from `02-engine-spec.md`, with every acceptance scenario (A1–A10) and every invariant as an
automated test. No earlier scripts are reused: every rule must be data-driven from Postgres
(**SET-0**), and the core rules (qada stacking, minimal shrink, per-occurrence streaks,
editable precedence) are specified here for the first time.

## D-02 — Frontend is Next.js on Vercel (free); API stays on the VPS · ACCEPTED (owner, 2026-11-22)

**Superseded proposal:** Vite SPA served by Caddy. **Owner's decision:** Next.js deployed on
**Vercel (Hobby, free)**. This also takes the web build and static hosting off the 1 GB VPS.

How it fits together:
- Next.js **App Router**; every screen is a client component (`"use client"`) using TanStack
  Query against the API, so no server component ever needs the user's cookie. Server
  components are used only for layouts and static shells.
- **Same-origin API through Vercel rewrites:** `next.config.ts` rewrites `/api/:path*` →
  `${API_ORIGIN}/api/:path*` (the VPS, e.g. `https://tartib-api.duckdns.org`). The browser only
  ever talks to `https://tartib.vercel.app`, so the session cookie, CSRF header, passkeys (RP id =
  Vercel host) and the Google OAuth callback (`https://tartib.vercel.app/api/google/callback`) all
  work without CORS.
- The API host is still public (Caddy + Let's Encrypt on DuckDNS) because Vercel and Google's
  push webhooks (D-29) must reach it. Every route still requires a session or an agent token.
- PWA via **Serwist** (`@serwist/next`); manifest via `app/manifest.ts`; fonts via `next/font`.
- Verify at build time: Vercel's limits for external rewrites (timeout, body size). Plan apply
  normally finishes in a few seconds, well inside them.

> **SUPERSEDED — do not implement.** Earlier proposal, kept for history:
> The docs mention Next.js. The app is single-user, behind auth, with no SEO and no SSR value,
> and NFR-10 caps the whole stack at ~1 GB. A Next.js server costs 150–250 MB RAM for nothing.
> **Decision:** Vite + React + TypeScript, built to static files and served by Caddy. Zero
> runtime memory. Same component ecosystem.

## D-03 — "App" means the installable PWA · ACCEPTED

Requirements §3 makes native apps a non-goal. The "mobile app" is the same web codebase with
a mobile layout (< 768 px), installable to the home screen, with Web Push. The typed API client
lives in `web/src/api/` and is generated from OpenAPI, so a future native client could reuse
the contract.

## D-04 — Process split: `api`, `worker`, `db`, `caddy` (+ optional `bot`) · ACCEPTED

NFR-1 lists API, worker, Postgres, Caddy. APScheduler runs in the **worker** process only (never
inside uvicorn workers, which would double-fire jobs). The API enqueues work in a Postgres
`job` table; the worker polls it. No Redis.

## D-05 — Minimum chunk applies to task chunks only · ACCEPTED (owner, 2026-11-22)

FR-3 says "no block shorter than 30 minutes", yet the defaults include Qur'an 15m, Skincare PM
10m, and prayers of 20–25m. **Decision:** `min_chunk_min` governs **task chunks** (and the
remainder rule of TSK-4). Habits use their own `min_min`/`ideal_min`; prayers use their own
duration.

## D-06 — Prayer preferred time is always valid; edge protection governs shifts · ACCEPTED (owner, 2026-11-22)

PRY-2 says a prayer must fit in `[window_start+10, window_end−10]`, but A1 uses Dhuhr at 13:00
with window 13:00–14:00, so the preferred time itself would be illegal. **Decision:** if the
preferred slot `[anchor, anchor+duration]` is free, the prayer is placed there. When it must
**shift**, every candidate must lie fully inside the protected core.

## D-07 — Prayer-after-meeting transition gap (default 5m) · ACCEPTED (owner, 2026-11-22)

A1 expects Dhuhr to move to **13:20**, not 13:15, after a meeting ending at 13:15, and it fits
inside the core (13:10–13:50). The only consistent reading is a short transition gap.
**Decision:** setting `prayers.meeting_gap_min` (default **5**). When a prayer shifts to avoid
a meeting, it must start ≥ `meeting.end + gap` (or end ≤ `meeting.start − gap`). A1 then yields
13:20 exactly.

## D-08 — "Flagged" is a flag on the task, not a lifecycle state · ACCEPTED (owner, 2026-11-22)

§19 lists `flagged` as a task state; TSK-3 does not. A task can be `scheduled` (3h placed) **and**
flagged (30m short) at the same time (TSK-5), so the flag is orthogonal. **Decision:**
`task.state` ∈ {inbox, scheduled, in_progress, partial, done, skipped, backlog}; the flag is
`task.flag_code` + `task.flag_reason` + `task.flag_short_min` (null when not flagged). The UI
filter "Flagged" queries `flag_code IS NOT NULL`.

## D-09 — Task slot order: earliest-first by default, configurable · ACCEPTED (owner, 2026-11-22)

Engine spec §7 reads as "deadline day first, then earlier days", ENG-1 reads as "any free slot,
then earlier days". The mockups show tasks placed early. **Decision:** setting
`block_rules.placement_order` ∈ {`earliest_first` (default), `deadline_first`}. Earliest-first
keeps slack for later re-plans. The owner can flip it.

## D-10 — Stickiness: a block keeps its previous slot when still valid · ACCEPTED (owner, 2026-11-22)

ENG-5 (pre-clean) plus a from-scratch planner causes churn: one new task can move ten blocks.
**Decision:** previous engine placements are passed to the engine as **hints only** (not as
occupied time). When a **task** is processed, its previous slots are tried first if they are
still entirely valid. Then the normal search runs. Habits do **not** use hints: they always aim
for their ideal time, so a habit pushed aside by a meeting returns to its ideal slot once the
meeting is gone. This keeps ENG-4 idempotence and cuts noise
in the review sheet.

## D-11 — Shrinking frees time from the habit's tail or head, never the middle · ACCEPTED (owner, 2026-11-22)

HAB-3 defines *how much* to shrink, not *where*. **Decision:** the engine evaluates shrinking from
the end (habit keeps its start) and from the start (habit keeps its end), and picks the option
that needs the smaller shrink (ties → tail). The freed span is merged with adjacent free time.
The shortfall includes the buffer the task chunk needs after it.

## D-12 — Atomic tasks are all-or-nothing · ACCEPTED (owner, 2026-11-22)

TSK-5 ("schedule what fits") conflicts with split = Atomic. **Decision:** atomic tasks are
placed whole or not at all. If not, they are flagged with the full shortfall. Shrink may still
be used to make room.

## D-13 — Dependencies: a dependent may be scheduled after a *fully placed* dependency · ACCEPTED (owner, 2026-11-22)

TSK-7 says "never schedules before its dependencies complete", but the review mockup schedules
W2D2 (depends on W2D1) in the same import. **Decision:** a dependent task may be placed only
**after the end (+ buffer) of its dependency's last placed chunk**, and only if the dependency is
`done` or **fully placed** in this run. If the dependency is flagged, blocked or unplaced, the
dependent is blocked with `TASK_BLOCKED_DEPENDENCY` and the chain is shown.

## D-14 — Diff classification: smart auto-apply of new blocks · ACCEPTED (owner, 2026-11-22)

RPL-3 lists only same-day moves and habit shrinks as Safe. The owner chose: **new blocks are
added automatically when it is clearly safe; anything that isn't clearly safe waits for review**,
and review happens **on the calendar** (D-28). The owner explicitly enabled auto-apply, so
`block_rules.auto_apply_safe` defaults to **true** (RPL-4 satisfied: it is the user's choice,
switchable off in the review header and in Settings).

**Decision:**
- `create` → **safe** only when *all* of these hold (setting `block_rules.auto_apply_creates`
  = `when_safe`, the default; `never` makes every create ask):
  1. it displaces nothing — its `requires` list is empty (it only uses free time);
  2. no habit was shrunk to make room for it in this run (block meta `shrunk_for_task_id`);
  3. its task is not flagged in this run and the chunk is not overflow (`meta.overflow`);
  4. it starts at least `block_rules.safe_create_lead_min` (default **60**) after now — a
     block that is about to start always gets a look;
  5. it is a task chunk, habit or prayer of a source that already had placements before, **or**
     a task created by the user (tasks created by an agent without auto-approve never reach
     here; agent-created tasks with auto-approve are still marked AI/AUTO).
  6. **Exception: time the user just released.** If the re-plan was triggered by the user freeing
     time (habit skip, qada/prayer marked prayed early, task done/skipped/deferred, block removed),
     the job carries the released intervals. A create that lies **entirely inside** a released
     interval is **safe even when its task is flagged and even if it starts within the lead time**,
     as long as rules 1–2 hold. The skip toast already told the user what the freed time enables
     (HAB-12), so the flagged task schedules itself at once (D-17).
  Otherwise → **ask**.
- `move` same day → safe · `move` across days → ask
- `resize` of a habit (shrink **or** restore) → safe · `resize` of a task chunk → ask
- `delete` because the source was completed / skipped / deleted / deferred **by the user** → safe (cleanup)
- `delete` for any other reason → ask
- prayer shift/qada within the same day → safe, **unless** the prayer has a drift flag → ask
- anything touching a pinned block → never emitted

## D-15 — Pinned blocks vs higher ranks · ACCEPTED (owner, 2026-11-22, amended)

**Owner's amendment:** placing a block over a **meeting** is legitimate. The owner may skip a
meeting, or attend passively while doing other work, and wants to put the block they actually
worked on there, including **after the fact**. So:
- A pinned block overlapping a **meeting** raises **no flag**. It is shown with an
  "over meeting" marker, and both stay on the calendar.
- A pinned block overlapping a **prayer or qada** still raises `PINNED_CONFLICT`, because prayers
  never yield (PRY-7).
- The user can create or move a task or habit block into the **past** (e.g. over the meeting they
  sat through). That counts as **logged work**: task `logged_min` or habit `actual_min`
  increases (BE-15).

Original text (still applies except where amended above):



The engine never moves a pinned block (ENG-3). If a pinned block overlaps a higher-ranked item
(meeting, prayer), the higher item is still placed as if the pinned block weren't there. The
pinned block gets a `PINNED_CONFLICT` flag for the user to resolve. The DB no-overlap
constraint excludes pinned rows. FR-7's "no double-booking" therefore covers every block the
**engine** creates.

## D-16 — Precedence is data: the generic rule · ACCEPTED (owner, 2026-11-22)

SET-5 makes the order editable. **Decision:** the engine places categories **in precedence
order**. When placing rank *R*, everything already placed (ranks above *R*) is an obstacle.
Fixed categories (meetings, pinned) are "placed" at their own rank. A higher-ranked placement
may overlap a lower-ranked fixed block, which is then flagged. `office_hours` is a constraint,
not a block: it applies its High-effort exclusion to every category ranked below it.

## D-17 — Missed occurrence resets streak but does not end the habit · ACCEPTED (owner, 2026-11-22, clarified)

**Owner's clarification of intent:** skipping exists so that when a habit was shrunk to its floor
and a task is **still short and flagged**, the owner can skip the habit and the task
**immediately and automatically** takes the freed time. That is D-14 rule 6: creates inside
time the user just released are auto-applied. Skipping still costs the streak: **3 consecutive
skipped occurrences reset it**, including the occurrences covered by a "skip until" span longer
than 3 days, and the picker warns before confirming (HAB-7, HAB-8, HAB-8a, unchanged). As in the
requirements, the third skip also marks the habit ended, with a one-tap Reactivate.

Original text (still applies except where amended above):



HAB-9: a miss "breaks the streak immediately". HAB-7: three consecutive skips "end" the habit.
**Decision:** a miss sets `streak_current = 0` and leaves the habit `active`. Only the skip
threshold sets `state = ended`. The skip counter is reset by a *done* log only. A miss does not
reset it.

## D-18 — Google OAuth client credentials: UI-editable, encrypted at rest · ACCEPTED (owner, 2026-11-22)

SET-0/SET-1 want Google credentials editable in the UI; NFR-6 wants secrets in env.
**Decision:** only the **master key** `APP_ENCRYPTION_KEY` lives in env (plus DB password).
The OAuth client id/secret, tokens, Notion token and LLM key may be entered in Settings and are
stored encrypted with that key. Env vars, if present, act as defaults.

## D-19 — Natural-language capture: deterministic parser first, LLM optional · ACCEPTED (owner, 2026-11-22, extended)

**Owner's extension:** the deterministic (no-AI) parsing also helps the **manual form**:
- The Estimate field accepts `1h30`, `1h 30m`, `90m`, `1.5h`.
- The Deadline field accepts `fri`, `tomorrow`, `tomorrow 5pm`, `next week`, `25 nov`.
- Typing a title like "DBMS revision before fri, high" fills **only empty** fields, each marked
  *inferred* with × to clear.

No network call and no model are involved (CAP-5 holds). The parser is one shared TS module
(`web/src/features/capture/parse.ts`), and its cases are mirrored by the backend parser tests.

Original text (still applies except where amended above):



CAP-7 confines AI to NL capture. **Decision:** a local rule-based parser (durations, "before
Fri", priority words, subject keywords) always runs first. The LLM is called only when NL
capture is enabled in Settings **and** the user submits a free-text line. The LLM output goes
through the same draft form (CAP-8). With no key configured, NL capture still works at reduced
accuracy.

## D-20 — Recurring tasks are materialised instances · ACCEPTED (owner, 2026-11-22)

TSK-9 gives no model. **Decision:** a task may carry `recurrence` (`{freq: daily|weekly,
interval, weekdays?, count?, until?}`). The worker materialises plain task instances into the
planning window (each with its own deadline = end of its occurrence day unless configured).
Instances are normal tasks, so they never compress anything special.

## D-21 — Day-edge overrides implement "Make time" · ACCEPTED

OVL-2 "make time (extend the day's edge)" is stored as a `day_override` row (`date`,
`earliest_block`, `latest_block_end`). Office hours are never edited (OFF-3).

## D-22 — Undo is server-side · ACCEPTED (owner, 2026-11-22)

UX-2 needs a 10-second undo. Every reversible mutation returns an `undo_token`. The server stores
the inverse operation for 15 s (5 s grace beyond the toast). `POST /api/undo/{token}` applies it.

## D-23 — Login: passkey primary, magic link fallback, CLI recovery link · ACCEPTED (owner, 2026-11-22)

SET-13 asks for passkey or magic link. Magic link needs an email sender (SMTP settings). For a
first boot with nothing configured, `scheduler-cli login-link` prints a one-time link to the
server console. This is the only CLI step, and it is about auth, not Google (SET-1 is
unaffected).

## D-24 — Overflow after the deadline (TSK-5 step 4) · ACCEPTED (owner, 2026-11-22)

TSK-5 says that if time never opens, the remainder "splits to later free time, keeping its flag".
**Decision:** after normal search and shrinking, any remaining minutes are placed in free time
**after the deadline** (still inside the planning window), as chunks with `meta.overflow=true`
and rule `TASK_OVERFLOW`. The task keeps its `TASK_PARTIAL_FLAGGED` flag and its before-deadline
shortfall. When time opens before the deadline, the next plan moves the work there and deletes
the overflow chunk (A5 still holds). Engine invariant 4 exempts overflow chunks.

## D-25 — Tasks shorter than the minimum chunk · ACCEPTED (owner, 2026-11-22)

FR-3 says no block under 30m, yet the mockups show 20m tasks ("Inbox triage 20m").
**Decision:** (a) a task whose **whole estimate** is below `min_chunk_min` is placed whole at its
own length, because it cannot be split smaller than itself; (b) a **remainder** left by partial
progress (TSK-4) is rounded **up** to `min_chunk_min` ("re-chunked to ≥ 30m"). No split ever
creates a piece smaller than the minimum.

## D-26 — Everything the engine places sits on the slot grid · ACCEPTED (owner, 2026-11-22)

Owner: the grid is **5 minutes**; any multiple of 5 within the hour is valid (e.g. 18:35–19:20).
`slot_granularity_min` defaults to 5 and cannot be set below 5.


Durations that are not multiples of `slot_granularity_min` would produce off-grid blocks. **Decision:**
the API rejects estimates, weights, habit durations and progress minutes that are not multiples
of the grid (422 `NOT_ON_GRID`). The engine also rounds task needs and habit lengths **up** to
the grid, defensively. Prayers keep their configured anchors (e.g. 15:35) and are exempt from the
grid invariant.

## D-27 — Prayed-early release is a user action, not an engine change · ACCEPTED (owner, 2026-11-22)

PRY-6 frees time when a qada or prayer is marked prayed early. **Decision:** the API truncates
(or removes) the prayer's block and writes that to Google at once (BE-12), then triggers a
re-plan. The engine never emits blocks for prayed prayers. Any leftover engine block for one is a
safe `PRECLEAN_SOURCE_CLOSED` delete.

## D-28 — Plan review happens on the calendar · ACCEPTED (owner, 2026-11-22)

The owner found the list-only review sheet hard to read: a list of times doesn't show the whole
picture. **Decision:** proposed changes are drawn **on Today and Week** as hollow, dashed "ghost"
blocks at their new position. A moved block keeps a faded copy at its old position with a
connector, and a removed block is shown struck through. The list stays as a compact side panel
(desktop) or bottom bar (mobile) for keyboard use and for flags. On every ghost the owner can:
**Accept**, **Not now** (suppress that change for 24 h), **Later date** (defer the task —
Tomorrow / Next week / pick a date — which re-plans at once), or **drag** it to another slot
(accept there, pinned). Blocks that were auto-applied carry the AUTO marker, and their drawer
offers *Later date* and *Move*, so reversing an automatic decision is one tap. Applying still
asks for the single hard confirm (UX-3).

## D-29 — Near-instant re-planning and two-way sync · ACCEPTED (owner, 2026-11-22)

The owner wants an updated plan within seconds of any change, not at the next hourly run.
Changes must appear in Google Calendar directly, and Google-side changes must flow back.
**Decision:**
1. **Every change triggers a re-plan** (tasks, habits, prayers, settings, vocab, drag/pin,
   agent writes, calendar sync). `block_rules.replan_debounce_sec` defaults to **2** s, enough
   to coalesce a burst of edits. The worker polls the queue every **1 s**. The hourly run stays
   as a safety net only.
2. **Safe changes go to Google immediately.** Auto-apply is on (D-14), so typical latency from
   edit to Google Calendar is about 3–6 s. Ask-level changes appear instantly in the app as ghost
   blocks (D-28) and reach Google after one tap.
3. **Google → app via push notifications.** The app registers `events.watch` channels for
   every enabled calendar that feeds meetings or is writable. Google calls
   `POST /api/google/webhook` on the API host. The handler verifies the channel token and
   enqueues an incremental sync of that calendar (run within ~1 s), which triggers a re-plan if
   anything relevant changed. Channels are renewed before expiry. Polling every
   `google.sync_interval_min` (default **5**) remains as a fallback if webhooks fail. If Google
   refuses the webhook host, polling drops to every 1 minute automatically.
4. **The open app refreshes itself.** A Postgres trigger bumps a single `data_version` counter on
   every schedule-relevant write. The web client polls `GET /api/version` every 5 s while
   visible (every 1 s for 20 s after the user's own mutation) and refetches when the version
   changes. This works through Vercel rewrites, unlike long-lived streams.

## D-30 — Latest stable versions everywhere · ACCEPTED (owner, 2026-11-22)

The owner wants the stack current going into v1 and kept current afterwards. **Decision:**
- Baseline: Python 3.15, PostgreSQL 19, Node 26 LTS, Next.js 16, React 19, Tailwind 4.3,
  SQLAlchemy 2.1, psycopg 3.3, FastAPI, Pydantic 2, TanStack Query 5.
- Exception: APScheduler stays on 3.x, because 4.0 is still a pre-release with a different
  API. Revisit when 4.0 is stable.
- Postgres 18+ features used: built-in `uuidv7()` for all primary keys (no `pgcrypto`).
- Policy (01-architecture "Version policy"): latest stable at implementation time, exact pins in
  lockfiles, weekly Renovate PRs gated by CI, and no pre-releases.
- Checked: all compiled Python dependencies (psycopg-binary, pydantic-core, cryptography, uvloop,
  httptools) resolve as binary wheels for Python 3.15 on linux/x86_64.

## D-31 — Semantic Versioning for the whole repo · ACCEPTED (owner, 2026-11-22)

The owner chose `vMAJOR.MINOR.PATCH` with the standard rules. **Decision:**
- One version for backend, web and bot.
- Before 1.0: each completed roadmap milestone is a MINOR release (`v0.1.0` … `v0.11.0`); fixes
  are PATCH; breaking changes bump MINOR and are flagged.
- `v1.0.0` ships when the go-live checklist is green, after `-rc` soak builds.
- From 1.0: MAJOR = incompatible public API change (HTTP API, rule codes, settings export,
  Notion layout, manual migrations), MINOR = compatible feature, PATCH = fix.
- Conventional Commits (scope = work-package ID) plus release-please produce tags, GitHub
  Releases and `CHANGELOG.md`. Details: `docs/plans/12-versioning.md`.

## D-32 — Web make targets no-op until F-03 exists · PROPOSED (F-02)

F-02's *Done when* is "`make check` passes on the empty skeleton", but `make check`
(`lint` → `typecheck` → `test`) invokes `pnpm` inside `web/`, which has no `package.json`
until F-03. Without a guard the gate is unachievable, and F-03 is not F-02's dependency.

**Decision:** the four web-facing targets (`lint`, `typecheck`, `test-web`, `test-e2e`)
guard on `web/package.json` and print `SKIP … (F-03)` when it is absent. The guard is
keyed to that file, so it disappears by itself the moment F-03 lands — nothing to remove
later, and CI (F-05) still runs the real command once the app exists.

Trade-off accepted: a green `make check` during M0 says nothing about the web app. The
skip line is printed on every run so it can never be mistaken for a pass.

## D-33 — F-02 creates three files its Files list omits · PROPOSED (F-02)

F-02 lists `config.py`, `clock.py`, `db.py`, `api/app.py`, `tests/test_architecture.py`
and `scripts/check_no_magic_numbers.py`, but its own steps require three more modules:

- `constants.py` — `check_no_magic_numbers.py` must read the allow-list of technical
  timeouts from somewhere, and ARCH §3 already places this file in the layout. Populated
  with only the transport timeouts named in F-02 step 7 (undo, magic link, OAuth state,
  token refresh, retry backoff), plus the queue poll interval and calendar write attempts
  from D-29/IN-06. No scheduling value lives here (SET-0).
- `cli.py` — `pyproject.toml` declares `scheduler-cli = "scheduler.cli:main"`; the entry
  point must resolve. Ships as a parser that errors on unknown commands; each package adds
  its own subcommand when it owns one.
- `engine/__init__.py` — `mypy src/scheduler/engine` and the architecture test both walk
  that path, and EN-01 fills the package.

**Decision:** ship all three as the minimum that makes F-02's stated gate pass, with no
behaviour beyond that. Conservative: no command is implemented, no scheduling constant is
introduced, no engine symbol is defined.

## D-34 — Branch names describe the change; the package ID stays in the commit scope · PROPOSED (F-02)

`AGENTS.md` and `12-versioning.md` require the work-package ID as the Conventional Commit
scope. Neither prescribes branch naming, and branches like `feat/F-02-…` read as code
rather than as a change.

**Decision:** (the commit-scope rule in this entry is superseded by D-39: areas, not
package codes)
**Decision:** branches are `type/kebab-description` cut from `develop`
(`feat/backend-skeleton`), and the package ID appears only in the commit scope
(`feat(F-02): …`) and the PR title. The roadmap line remains the authoritative
package → change mapping, so nothing depends on the branch name.

## D-35 — Prayer times come from the AlAdhan API, not a local library · PROPOSED (owner request, 2026-11-23)

The owner asked to replace `adhanpy` with the **AlAdhan prayer-times API**
(`https://api.aladhan.com/v1`, contract: their OpenAPI v1 document). PRY-1/PRY-8 do not
name an implementation, so the product rules are unchanged; IN-07's implementation and one
settings field change.

**Decision.**
- `integrations/prayer_times.py` becomes a port (`PrayerTimes.times(days, cfg)`) with an
  `AlAdhanTimes` httpx client and a `FrozenTimes` fake; the API is the **reference** value.
- `PrayerSettings.method` (an `adhanpy` enum name string) becomes **`method_id: int = 1`**
  — the AlAdhan `method` id (1 = University of Islamic Sciences, Karachi, which preserves
  the old `KARACHI` default and the 18°/18° angles the plan's cross-check assumes).
  `madhab` is unchanged in the settings and is sent as AlAdhan `school` (0 shafi, 1 hanafi).
  Nothing has shipped, so no data migration is needed; DB-02 seeds `method_id`.
- **Dates go in the path as `DD-MM-YYYY`.** Verified against the live API on 2026-11-23:
  `timings/2026-11-23` returns **2023** timings for that day/month, and
  `calendar/from/2026-11-20/to/2026-12-04` returns `500 SERVER_ERROR`, while the same
  requests with `23-11-2026` / `20-11-2026` are correct. The client therefore formats the
  path dates itself and **rejects any response whose date is not the one requested**.
- One range request per calendar month (`/calendar/from/{start}/to/{end}`) with
  `iso8601=true` and `timezonestring={settings tz}`, so times arrive tz-aware; the API's
  11-month range cap never applies to our 14-day planning window.
- The API's per-prayer `tune` string is **not** used: `PrayerConfig.computed_offset_min`
  already tunes the anchor, and two tuning knobs would silently double-apply.
- **No Postgres cache table.** The in-process cache plus the in-house NOAA computation as
  fallback keeps IN-07 self-contained (DB-01 has no schema for it) and keeps PRY-8's
  disagreement visible instead of burying it in stale rows.
- Failure path is the conservative one: cache → NOAA cross-check with
  `PRAYER_TIMES_UNAVAILABLE` (never a silently shifted prayer, never a missing one).
  Unknown `method_id` → no cross-check, flag `PRAYER_DRIFT_UNVERIFIED`.
- `adhanpy` is removed from `backend/pyproject.toml` and `uv.lock`; `solar.py` stays.

**Trade-off accepted:** an external service is now on the rendering path for computed
prayers. It is unauthenticated, cheap (one call per month per config), and the fallback
path means an outage degrades to in-house timings plus a visible flag rather than a gap.

**Deferred — calculation options the owner will need (owner note, 2026-11-23).** The owner
wants the app to expose the rest of AlAdhan's calculation surface, not just method and
madhab: `latitudeAdjustmentMethod` (1–3), `tune` (nine per-prayer minute offsets),
`shafaq` (method 3 only) and `midnightMode` (0/1). IN-07 ships defaults only; the settings
model and the settings screen grow the optional fields in a later package (see the table in
`05-integrations.md` § IN-07). They are optional with the API's own defaults so saved
settings stay valid, and `solar.py`'s per-method angle table must gain an entry for every
`method_id` offered in the UI — otherwise the drift guard reports
`PRAYER_DRIFT_UNVERIFIED`. Recorded now so the backend settings skeleton is shaped for it;
nothing is implemented in this change.

## D-36 — F-03 pins Node 26 / pnpm 12 and drops two scaffold defaults · PROPOSED (F-03)

Three choices F-03 had to make that the plans either contradict or leave open.

**Decision.**
- **pnpm 12, not 10.** `01-architecture.md` §2 still says "pnpm 10 (via corepack)", but
  accepted decision D-30 says *latest stable, pinned in the lockfile*. The registry's current
  stable is 12.14.0 and `web/package.json` pins it via `packageManager`. §2's table row is
  stale — it should be read as "pnpm 12" and corrected when that table is next edited.
- **Node 26 via `.nvmrc`, enforced only where it matters.** This machine's default `node` is
  22.14; Node 26 LTS is what the plan pins. `web/.nvmrc` = `26`, `engines.node` = `>=26.0.0`.
  `engines` alone is advisory (pnpm does not enforce it for scripts, and `engine-strict` only
  guards installs), so the **test** scripts run `scripts/check-node.mjs` first: a wrong
  interpreter now fails with "web needs Node 26+ (running 22.14.0)" and the `nvm use` hint
  instead of dying inside undici. The reason is real, not stylistic — MSW 3 pulls undici 8,
  which binds `zlib.createZstdDecompress`, absent before Node 22.19; on 22.14 the vitest fork
  pool dies with "Cannot read properties of undefined (reading 'bind')" and reports **zero
  tests**, which reads as a broken suite. `pnpm dev` / `build` still run on older Node, since
  Next only needs 20.9.
- **Two `create-next-app` defaults removed:** `cacheComponents` and `partialPrefetching`.
  Neither is in the plan, both constrain how future pages may use dynamic APIs (suspense
  boundaries, no `dynamic = "force-dynamic"`), and no screen needs them. Adding them later
  is a one-line change per flag if a cache-heavy screen wants it.
- **No `next/font` in the skeleton.** The scaffold's Geist setup made `next build` depend on
  a Google Fonts fetch. WEB-01 introduces Inter + JetBrains Mono through `tokens.css` and
  `next/font` deliberately, with the fallback stack the plan already specifies.

**Trade-off accepted:** the web app builds and tests without network access to Google, at the
cost of a system-UI stack for the two packages until WEB-01 lands.

**Note on headers:** `next.config.ts` `headers()` applies to app routes but **not** to the
`/api/*` rewrite — verified: `/today` returns the full CSP/HSTS set, `/api/health` passes
through uvicorn's headers untouched. API responses therefore get their security headers from
Caddy (DP-03) and FastAPI (BE-01), not from the web app.

## D-37 — F-05 runs the gates it can: four of them start dormant · PROPOSED (F-05)

`11-testing.md` §3 lists five CI gates. Three of them cannot be satisfied at M0 without doing
work the roadmap schedules for later packages, and one names infrastructure that does not
exist yet. **Decision:** ship every gate as a real step, and let the ones that cannot bind
print a visible `SKIP … (owned by <package>)` and exit 0 — the same pattern D-32 used for the
web targets, so nothing passes silently and nothing must be edited to switch a gate on.

1. **Total backend coverage starts at 20 %, not 80 %.** Measured on the skeleton: **20.66 %**
   over 121 statements. The four uncovered modules are F-02's stubs (`config.py`, `db.py`,
   `cli.py`, `constants.py`); testing them belongs to the packages that put behaviour in them
   (DB-01, BE-01, IN-01), not to a CI package. The floor sits in
   `[tool.coverage.report] fail_under` so it blocks backsliding from today, and the plan's
   80 % binds from M3, when `services/` exists. Raise it in the same commit as each package
   that adds tests — never lower it.
2. **Per-package gates are live but dormant.** `engine/` ≥ 95 % and `services/` ≥ 85 % exist
   as steps that SKIP while those directories contain no modules with statements. Today both
   are empty (`engine/__init__.py` only, `services/` has no files), and any `--fail-under`
   against them reports 0 % and fails — verified, not assumed.
3. **Web coverage (≥ 70 % on `features/` and `lib/`) is not wired yet.** Neither directory
   exists until WEB-1x; a coverage threshold over an empty include is a red gate with no
   signal. It arrives with the first screen package.
4. **The e2e job runs Playwright's own webServer (`pnpm dev`), not the compose stack.**
   §3 says "against `docker compose` stack with `FAKE_GOOGLE=1`", but the production compose
   file is DP-01/DP-02 and `FAKE_GOOGLE=1` alone provides no stack. The foundation smoke spec
   needs only the Next server. Revisit when DP-02 lands; the job already runs only on `main`
   and on PRs labelled `e2e`.
5. **The OpenAPI drift check SKIPs until `web/src/api/schema.d.ts` exists** (BE-01 emits the
   spec, WEB-04 commits the generated types). The step is written, not merely planned.

**Also decided here:** the backend job pins `TZ=UTC` (FR-6 — a test that only passes in IST
must fail), the `postgres:19` service is started even though no test touches the database yet
so DB-01 inherits a working job, and pnpm is installed with `pnpm/action-setup` reading
`package_json_file: web/package.json` because **Node 26 no longer bundles corepack** — the
plan's `corepack enable` path is not available on the pinned runtime.

**Trade-off accepted:** a green CI at M0 does not yet prove the 80 %-coverage or web-coverage
intentions. Every dormant gate names its owner on every run, and this entry is the record of
when each one starts to bind.

## D-38 — F-06 ships release-please only; commit style stays a convention · PROPOSED (F-06)

`12-versioning.md` §3 and F-06's *Files* list also call for a `commitlint.yml` workflow and a
`commitlint.config.js` that lint PR titles and commit subjects. Owner's call: Conventional
Commits is a rule for whoever *writes* the commits (agents, per `AGENTS.md` and D-34) — not a
project guarantee worth a CI gate. The plan sections are updated to match this entry.

**Decision.**
- **No commit-linting workflow or config ships.** F-06 is release-please, the version reset and
  the runbook. The convention is enforced by review.
- **`bot/pyproject.toml` is dropped from `extra-files`.** §3's config lists it, but `bot/`
  contains only a README, and release-please fails on a missing `extra-file` path. Add it back
  in BOT-01 together with the bot's version bump.
- **Both versions reset `0.1.0` → `0.0.0`** (F-06 step 3), including `backend/uv.lock`, which
  records the local package's version — that file has to move with the change. This is the last
  hand-edit of either version; release-please owns them from now on.
- `docs/runbook.md` documents the `Release-As` footer flow that pins a milestone to its exact
  version (`chore(release): M0 complete` + `Release-As: 0.1.0`).

**Not verifiable here:** F-06's *Done when* ("merging a `feat(F-06)` PR produces a Release PR
proposing `v0.0.1`") needs a push to `main`; release-please only runs there. The first real
Release PR appears at the M0 `develop` → `main` merge, so the roadmap line records what was
built and what stays unproven instead of claiming a pass.

**If commit linting is ever wanted again:** `scope-enum` compares the scope by exact string, so
`["F-06"]` passes while `[/^[A-Z]+-\d+$/]` fails for the same message (verified against
`@commitlint/cli`), and a custom rule needs a plugin resolvable from `node_modules` — a plain
script over `git log --no-merges` is less machinery than bending commitlint to it.

**Trade-off accepted:** nothing catches a malformed commit subject, and release-please silently
omits it from the changelog — a worse changelog is cheaper than a gate the owner does not want.

## D-39 — Commit scopes are areas, not work-package codes · PROPOSED (owner, 2026-11-23)

D-34 and `AGENTS.md` required the roadmap package code as the commit scope, and the first M0
packages were committed that way (`ci(F-05): …`, `docs(F-03): …`). The owner rejects it: `F-03`
and `BE-27` read as internal ticket numbers in `git log`, which is exactly where a reader looks
for what happened. A commit cannot be labelled with something only the roadmap understands.

**Decision.** The scope is an **area**, from a fixed list, or omitted when the change is
repo-wide:

`engine` · `api` · `worker` · `web` · `db` · `deploy` · `bot` · `ci` · `docs` · `plans` ·
`release` · `deps` · `repo`

`feat(engine): prayer placement…`, `fix(api): …`, `chore(release): …`, `ci: …`.
The package ID lives in the PR body, the roadmap line and this log — never in the commit
subject or the PR title (that half of D-34 stands). Breaking changes use
`feat(engine)!:` plus the `BREAKING CHANGE:` footer.

**Consequences.**
- `AGENTS.md`, `12-versioning.md` §3 and D-34 are updated in this change, so the next agent
  does not follow the stale line.
- Merged history is **not** rewritten: the M0 commits keep their codes. Their intent is still
  readable from the roadmap, which is the authoritative package → change mapping.
- Nothing enforces this (D-38), so it is review-enforced like the rest of the convention.

## D-40 — release-please bumps `uv.lock` too; CI fails on a stale lock · PROPOSED (owner, 2026-11-26)

`backend/uv.lock` records the distribution's own version in its `[[package]]` entry for
`scheduler`. `release-please-config.json` bumped `backend/pyproject.toml` and
`web/package.json` but not the lock, so every release left the lock one version behind: at
`3a3cff8` (v0.1.0) pyproject said `0.1.0` while the lock still said `0.0.0`. The first local
`uv run` afterwards rewrote it, so the drift surfaced as a dirty tree rather than as a failure.

**Why no gate caught it.** The backend job installs with `uv sync --frozen`, which tolerates the
mismatch — measured by bumping a copy's pyproject to `0.1.1` and watching `uv sync --frozen`
exit 0 while installing `scheduler==0.1.1`. Only `uv lock --check` reports the drift.

**Decision.** Two changes, both in this PR:
1. `backend/uv.lock` is a release-please `extra-file` of type `toml` with
   `jsonpath: $.package[?(@.name.value=='scheduler')].version`. The `.value` is required:
   release-please's TOML parser tags every scalar, so the natural `@.name=='scheduler'` filter
   matches nothing and silently no-ops (release-please#2455, #2561). Verified against
   release-please's own `GenericToml` updater at 17.6.0: it rewrites exactly one line.
2. The backend CI job runs `uv lock --check` before `uv sync --frozen`, so a stale lock fails
   loudly instead of passing silently.

**Naming.** The jsonpath uses `scheduler` because that is the distribution name in
`pyproject.toml`; `tartib` is the package name release-please reads from the manifest. The two
are deliberately different and the lock follows the distribution name.

## D-41 — Timestamps split into `CreatedAtMixin` and `UpdatedAtMixin` · PROPOSED (DB-01)

02-data-model §1 names one `TimestampMixin` carrying both `created_at` and `updated_at`. The
tables do not agree with that: `engine_log`, `activity` and `audit_entry` are append-only and
have no `updated_at`; `app_setting` is the reverse — it has `updated_at` and no `created_at`
(the seeder creates the row, so the creation instant is not part of the contract).

**Decision.** Two mixins, `CreatedAtMixin` and `UpdatedAtMixin`, plus `TimestampMixin` as the
combination for tables that carry both. Each table picks the one its DDL in §2 actually lists.
The alternative — one mixin with a nullable `updated_at` — would have hidden the difference in
the schema and let a caller forget to set it.

**Consequences.** `TimestampMixin` remains the name the plan uses, so nothing in the plan text
had to change. `AttributionMixin` stays the same and stays applied only where §2 marks `[attr]`.

## D-42 — Single-user now, tenant key in the schema from day one · PROPOSED (owner, 2026-11-26)

The owner asked for the data layer to keep multi-user and multi-calendar reachable in a later
phase. Requirements §3 still puts multi-user out of scope, so the goal is not to build it — it is
to avoid the rewrite that a later multi-user phase would otherwise force.

**What actually blocks a second user today** is not the absence of a `user_id`; it is the
singleton assumptions: `google_account` has `CHECK (id = 1)`, `app_setting` keys on `section`
alone, `vocab_item` is unique on `(kind, key)`, `secret` keys on `name`, `day_override` keys on
`date`, `notification_log` dedupes globally, and `plan_run` allows one proposed run in the whole
database. Those are the things that turn "add a user" into "migrate every table".

**Decision.** Every table that belongs to a person carries `user_id uuid NOT NULL REFERENCES
user_account(id)`, and the singleton constraints become per-user. There is deliberately **no
server default**: an insert that forgets the tenant key fails loudly during development instead of
quietly landing in the owner's data. DB-02 seeds one `user_account` row (`OWNER_ID`), and every
write from then on names the user explicitly. Pure children of a user-owned row (`subtask`,
`habit_occurrence`, `task_dependency`, `external_event`, `agent_request_log`, `calendar_watch`,
`idempotency_key`, `job`, `scheduled_run`, `heartbeat`, `data_version`) reach the user through
their parent and do not carry the column.

**Why not nullable.** A nullable tenant key means every query must handle NULL and every future
join has a "no owner" branch. A NOT NULL column with no default makes the single-user case exact
and the multi-user case additive: insert the row, name the user, and no query needs a filter it
does not want yet. The cost is that every fixture and service must pass the id — paid once, at
development time, where a missing tenant is visible.

**Consequences.**
- 28 tables gain `user_id`; the seven singleton constraints above become composite or per-user.
- The migration seeds nothing — `user_account` is DB-02's job — but the test fixtures insert the
  owner row and pass `user_id=OWNER_ID` explicitly, because the FK rejects a row without it.
- Multi-calendar was already reachable: `calendar` is one row per Google calendar and has no
  singleton constraint. Nothing changed for it.
- The engine stays pure: `user_id` is a column the services pass in, not something the engine
  reads.

---

## D-43 — The tracker closes packages on merge to `develop`; PRs carry no milestone · PROPOSED (owner, 2026-11-26)

**Problem.** GitHub only auto-closes an issue when its closing PR merges into the repository's
**default** branch. This repo's default branch is `main`; integration happens on `develop`. So a PR
with `Closes #31` merged into `develop` left the issue open, the board item in `Todo`, and the
roadmap ticked — three sources disagreeing about the same package.

**Second problem.** `tracker.yml` copied the linked issue's milestone onto each PR. GitHub's
milestone progress bar counts *every* closed item carrying that milestone, PRs included, so M1 —
Data showed 7/9 ≈ 78 % while neither of its two work packages was done. A metric that counts
merged PRs as finished packages is worse than no metric.

**Decision.** A merged PR into `develop` closes the work-package issues its body claims with
`Closes #N` / `Fixes #N` / `Resolves #N`, with reason *completed*. `Part of #N` and plain mentions
never close — a slice is not the package. The "Item closed" project workflow then moves the board
item to `Done`, so Status is never set by hand. Merges into `main` are left to GitHub's own
auto-close. PRs no longer inherit a milestone: milestones live on issues only.

**Why close on merge to `develop` rather than at release.** The roadmap ticks a package when its
work lands on `develop`, and the board is meant to mirror the roadmap. Closing at release would
leave finished packages looking open for the whole release cycle, and the promotion PR would have
to be generated from the release's merged PRs to carry the closing refs — more machinery for a
worse signal. The cost is that "closed" means "merged to `develop`", not "shipped"; the release
view is what tells you what shipped.

**Consequences.**
- `.github/workflows/tracker.yml` gains a `close-packages` job on `pull_request: closed`; the
  `label-and-link` job skips that event.
- `Part of #N` no longer produces a GitHub "Linked pull requests" entry — only `Closes #N` does.
  Slices of a package stay invisible on the board by design; the package's own PR is the one that
  links.
- The milestone progress bar is trustworthy again: it counts issues, so it reads "packages done".
- Do not read a milestone's percentage as project progress while a release is in flight; count the
  roadmap's checkboxes or the board's `Done` column.

---

## D-44 — DB-02 settings: strict models, a dev owner email, and startup wiring · PROPOSED (DB-02)

**Problem.** §3 of `02-data-model.md` fixes every field and default but not the three things an
implementation must still decide: what a section does with an unknown key, what the seeder writes
when `OWNER_EMAIL` is blank, and how "run the seeder at API **and worker** startup" is satisfied
while `scheduler/worker/__main__.py` does not exist yet (WK-01 owns it).

**Decision.**
1. **Unknown keys are rejected** (`extra="forbid"` on every section and nested model). A stale key
   in `app_setting.data` is a typo or a dropped migration; ignoring it lets the owner believe a
   setting took effect when nothing read it. The cost is that a future field must be added to the
   model in the same change as any stored row using it — which is what we want.
2. **A blank `OWNER_EMAIL` seeds `owner@localhost`** and the CLI prints the email it used.
   `APP_ENV=prod` already refuses to boot with a blank `OWNER_EMAIL` (`config.py`), so the fallback
   can only reach a dev/test database, where it makes `make seed` work on a fresh clone with no
   `.env`. An existing owner row is never rewritten: the summary reports the stored email.
3. **The API lifespan runs the seeder now**; the worker's call lands with WK-01, which creates the
   worker entry point. Wiring a `bootstrap()` nobody calls would be dead code, and `make dev-worker`
   is already broken until that package lands.

**Also fixed by this package** (validators beyond the literal spec text, all conservative — they
reject instead of guessing): `precedence.order` must be a permutation with `backlog` last;
`prayers` must contain each of the six names exactly once (disable a prayer, never drop it);
`mode=fixed` requires `fixed_time` and `mode=computed` forbids it; `min_chunk_min ≤ max_chunk_min`;
`slot_granularity_min` is a positive multiple of 5 (D-26); `earliest_block < latest_block_end`;
`working_hours.days` covers weekdays 1–7 exactly.

**Consequences.**
- BE-05 reads sections through `SECTION_MODELS`; adding a section means adding it there once — the
  seeder, the startup path and the read side all key off that dict.
- A user who wants fewer prayers sets `enabled=false`; the engine can rely on six anchors.

## D-45 — EN-01 types: where `Interval` lives, and which codes are silent · PROPOSED (EN-01)

**Problem.** `02-engine-spec.md` fixes the rule table (§3) and the data types (§4–§5) but leaves four
things to the implementation: which module owns `Interval` (§5.1 puts it with the *primitives*,
which are EN-02, yet §4's `PlanInput.released` needs the type now), whether a zero-length interval
is legal, where the invariant error class lives, and how "this rule is not logged" is represented.
It also implies `engine/__init__` exports `plan` and `diff`, which do not exist until EN-11/EN-13.

**Decision.**
1. **`Interval` ships in `types.py` now**, with only the shape and its validation. The set algebra
   (`merge`, `subtract`, `fit`, …) is EN-02's, in whatever module that package creates; `types.py`
   re-exports whatever it needs. Doing it the other way round would mean a stub module in M2's
   first package that only exists to satisfy an import.
2. **`start == end` is legal, `start > end` raises.** An empty interval is the honest result of a
   subtraction that removes everything, and code that has to special-case it is where off-by-one
   placement bugs live. Construction is the only place the order is checked.
3. **`EngineInvariantError` lives in `invariants.py`**, next to the `check()` that raises it. A
   separate `errors.py` for one class would be a file every future package has to remember.
4. **A code the UI does not log carries an empty title template**, and `is_logged` is exactly "the
   template is non-empty". The five are `MEETING_FIXED`, `HABIT_PLACED`, `TASK_KEPT_SLOT`,
   `TASK_PLACED_EARLIER_DAY`, `TASK_DEFERRED` — the normal-case placements that need no explaining.
   The log still stores the code for all 38; only the rendering is empty, so a future UI can show
   them behind a "verbose" toggle without a migration.
5. **Naive datetimes raise `ValueError` in `__post_init__`**, not `assert` (stripped under `-O`, and
   this is exactly the class of bug that must never reach production) and not a `ValidationError`
   (the engine may not import pydantic — rule 4 of `AGENTS.md`).
6. **`engine/__init__` exports the types, the rules and the error only.** `plan` and `diff` are
   added by EN-11 and EN-13 when the modules exist; importing a name that is not there yet is how
   a package gets written against a stub it will never fix.

**Consequences.**
- EN-02 adds the interval algebra without touching `types.py`'s validation, and can grow a dedicated
  `timeutil.py` if it wants one — nothing outside the package imports `Interval` from a module path.
- EN-12 fills `check()`; the signature it validates against is already pinned by a test.
- A rename of any `RuleCode` breaks stored `log.code` rows. D-01 makes the enum the contract, so the
  value is asserted to equal the name (`test_rule_codes_serialise_as_their_names`).

## D-46 — Every route is versioned under `/api/v1` · ACCEPTED (owner, 2026-12-06)

**Problem.** The plans put every route directly under `/api` (`04-backend-api.md` §0), which leaves
no room for a second contract: a v2 would have to overwrite v1 in place, and by then the paths are
already stored outside the repo. Two of them are pinned by third parties — the OAuth redirect URL
in the Google Cloud console, and the push address handed to Google when a watch channel is created
(`events.watch.address`). Renaming either after go-live silently breaks sync until the console and
every channel are re-registered. The Next.js rewrite, by contrast, is already a wildcard
(`/api/:path*`), so the proxy layer costs nothing to version.

**Decision.**
1. **Every route lives under `/api/v1`.** `API_PREFIX` in `constants.py` is the only place the
   version is spelled; routers compose it (`APIRouter(prefix=f"{API_PREFIX}/tasks")`) and no route
   string outside `api/routers/` names a version.
2. **`/api/docs` and `/api/openapi.json` stay unversioned** — `make gen-api`, the drift check and
   every OpenAPI tool pin them. Generated `schema.d.ts` carries the versioned paths, so a client
   built against the wrong version fails the typecheck rather than at runtime.
3. **The rewrite stays `/api/:path*`**; the web client's base URL is `/api/v1`. Adding v2 later
   needs no Vercel change.
4. **A breaking change mounts v2 beside v1**, leaves v1 frozen for one release, then deletes its
   router tree. Services are untouched: only the router layer differs between versions.
5. **The two externally pinned paths move to v1 now and stay v1 forever**: `…/api/v1/google/callback`
   (console) and `…/api/v1/google/webhook` (watch channel). When v2 ships they remain as aliases,
   because we cannot retire an address we do not control.
6. **No compatibility alias for the bare `/api/…` paths.** Nothing external depends on them yet; a
   404 is the honest answer, and `test_routes_are_versioned_and_tools_are_not` pins it so a future
   "helpful" shim cannot quietly reintroduce ambiguity.

**Consequences.**
- Every plan document that names a route was updated in the same change (04, 05, 07–12, the
  deployment and runbook notes, and the endpoint list in `01-requirements.md` §API sketch).
- Earlier entries in *this* file keep the paths they were written with — the log is append-only
  history, and D-46 supersedes their URL spelling.
- `backend/tests/api/test_health.py` now asserts the prefix comes from `API_PREFIX` and that
  `/api/health` is gone; the web MSW fake answers `/api/v1/health` so the scaffold matches.
- If a Google console redirect URI was ever registered under the unversioned path, add the v1 URL
  before the next `POST /api/v1/google/connect`; `redirect_uri_mismatch` is the only failure mode.

## D-47 — Frame helper API · ACCEPTED (owner, 2026-12-11; merged with EN-03 PR #170)

**Problem.** The EN-03 plan specifies the frame calculations and `task_allowed` behavior, but not
the Python return type or callable signatures for `frames.py`.

**Decision.** `build_frames(inp)` returns a frozen `DayFrames` value containing the
planning dates, ordered tuples of per-date frame and optional office intervals, and the rounded
window bounds. The tuple representation keeps the result immutable using only the engine's
allowed standard-library imports.
`task_allowed(inp, frames, day, effort_key)` returns an `IntervalSet`, clipped to the frame and
`window_start`, with the office interval subtracted only when `office_hours` precedes `tasks` and
the effort is not allowed during office hours. An unrecognized effort key is treated as not
office-allowed, preserving the office exclusion.

**Consequences.** This keeps the helper pure and lets later placement phases reuse one computed
set of frames. The EN-03 implementation and tests follow this API.

## D-48 — EN-04 work state and meeting references · PROPOSED (EN-04)

**Problem.** The planner pseudocode constructs `State(inp)`, and the EN-04 tests call `place_fixed`
on a State, but no module or fields for that shared work state are specified. `Meeting.id` is a
string, while `Occupied.ref` and `Flag.subject_id` require UUIDs.

**Proposed decision.** Add the smallest shared mutable `State` in `engine/state.py` with input,
computed frames, occupancy, flags, log, and the set of pinned placement IDs already logged in this
run. Normalize each meeting ID to a UUID5 using a fixed namespace before storing it in occupancy
or a flag. Keep the original meeting ID unchanged in `PlanInput`.

**Consequences.** The state is internal to a single pure plan run and does not change persisted or
HTTP identifiers. Later packages may extend it when their phases need more work lists.

## D-49 — Habit windows do not cross midnight · PROPOSED (EN-06)

**Problem.** The EN-06 pseudocode constructs a same-date interval from `not_before` and `not_after`,
but does not define what to do when `not_after` is earlier than or equal to `not_before`.

**Proposed decision.** Treat that window as empty for this occurrence, place no habit block, and
raise `HABIT_NO_ROOM`. Do not silently interpret the end as the following date.

**Consequences.** The engine follows the plan's same-day window model until overnight habits are
explicitly specified. The occurrence remains visible through a flag for the owner to correct.

## D-50 — Preserve fixed placement IDs in occupancy · PROPOSED (EN-09)

**Problem.** Task search must explain `TASK_BLOCKED_PINNED` using pinned placement IDs, while
dependency and prayer logic also need the fixed block's `ref_type` and `ref_id`. `Occupied.ref`
can hold only the latter pair.

**Proposed decision.** Keep the current reference pair and add an optional internal
`Occupied.placement_id`; fixed pinned/frozen blocks populate it, while meetings and engine-created
blocks leave it empty. Use it only when reporting pinned placement blockers.

**Consequences.** Diagnostics can identify the user-moved placement without changing the
`FixedBlock`, `PlanInput`, persisted identifiers, or HTTP contracts.

## D-51 — Invariant error-code names · PROPOSED (EN-12)

**Problem.** Engine §7 lists the guarantees that `check()` must enforce but does not name the
codes carried by `EngineInvariantError`. The EN-12 issue requires a distinct, testable code for
each failure without defining the vocabulary.

**Proposed decision.** Use stable `INV_*` codes that name the violated guarantee, including
`INV_BLOCK_OVERLAP`, `INV_TASK_PROTECTED_OVERLAP`, `INV_PINNED_PRECEDENCE`,
`INV_TASK_CHUNK_TOO_SHORT`, `INV_OFFICE_GATE`, `INV_TASK_AFTER_DEADLINE`,
`INV_OVERFLOW_BEFORE_DEADLINE`, `INV_HABIT_LENGTH`, `INV_QADA_BEFORE_ISHA`,
`INV_BLOCK_OFF_GRID`, `INV_TASK_RESULT_MISSING`, and `INV_BLOCK_IN_PAST`. Separate overlap
contexts such as frozen blocks and duplicate task results retain their own `INV_*` codes.

**Consequences.** Callers and tests can identify the broken guarantee without parsing error text.
These codes are internal diagnostics; they do not alter persisted data or API contracts.

## D-52 — Diff value shape and classification inputs · PROPOSED (EN-13)

**Problem.** Engine §8 defines the serialized Change fields and ID digest but does not add a
`Change` dataclass to §4. It also leaves `delta_min` behavior for create/delete rows implicit.
The pure engine input has no task-origin field; D-14 instead says non-approved agent tasks never
reach diff classification.

**Proposed decision.** Define a frozen `Change` in `types.py` with the §8.3 fields and optional
`Interval` values for `from` and `to`. Compute IDs as `c_` plus the first 12 hex digits of SHA-1
over `kind|group_key|from|to`, where each interval is the pair of its ISO start/end values and a
missing interval is empty. For `delta_min`, use target-minus-source start for moves, length delta
for resizes, positive duration for creates, and negative duration for deletes. Diff classification
assumes the service has filtered out agent-created tasks that lack auto-approval, as D-14 requires.

**Consequences.** IDs and delta values are deterministic for the same typed input. The dataclass
is an engine return type, while API serialization can map the intervals to the `from` and `to`
objects in §8.3.

## D-53 — Compose the web client base with versioned OpenAPI paths · PROPOSED (BE-28)

**Problem.** D-46 says the web client's base is `/api/v1`, while WEB-04 uses
`openapi-fetch` with a root base URL and generated schema paths such as `/api/v1/health`. The
installed client builds request URLs by concatenating `baseUrl` and the schema path, so using
both prefixes would request `/api/v1/api/v1/...`.

**Proposed decision.** Keep the complete `/api/v1/...` paths in the generated OpenAPI schema and
use `/` (same-origin root) as `openapi-fetch`'s base URL. Treat `/api/v1` as the API route prefix,
not as a second client base path. WEB-04 owns the client implementation.

**Consequences.** The Next.js wildcard rewrite continues to proxy versioned requests without
duplicating the prefix. The OpenAPI schema remains the canonical path source; v2 can be added as
a parallel path tree without changing the client origin.

## D-54 — Actor context is the first argument to mutating service helpers · PROPOSED (BE-02)

**Problem.** The BE-02 plan listed `session` before `ActorContext` for activity, audit and
attribution helpers, while the repository rule requires every mutating service to receive the
actor context first.

**Proposed decision.** Put `ActorContext` first in `activity.record`, `audit.record` and
`stamp`, followed by the session or target object. Keep the actor visible at every call site so
attribution cannot be omitted while constructing a write.

**Consequences.** BE-02's service signatures differ from the original argument order in the plan;
later packages must use the actor-first signatures.

## D-55 — Undo follows the versioned API prefix · PROPOSED (BE-06)

D-22 predates the API versioning decision and names `POST /api/undo/{token}`. D-46 later requires
every application route to use `/api/v1`; the BE-06 plan and route table use the versioned path.

**Proposed decision.** The undo endpoint is `POST /api/v1/undo/{token}`. This applies D-46 to
D-22 without changing the undo token or behavior contract.

**Consequences.** FastAPI's generated schema exposes only the versioned route; clients follow the
same prefix as every other versioned API operation.

## D-56 — Google client ID belongs in the encrypted secret store · PROPOSED (IN-01)

**Problem.** D-18 says the Google client ID is encrypted in the `secret` table, but the
`GoogleSettings` schema and IN-02 flow also allowed `google.client_id` in ordinary app settings.
That creates a plaintext path for a credential D-18 classified for encryption.

**Proposed decision.** Resolve `google_client_id` through `services.secrets.get`, with
`GOOGLE_CLIENT_ID` as its environment fallback. Keep a null-only `google.client_id` field solely
for compatibility with seeded settings; reject non-null plaintext values. Add `google_client_id`
to the encrypted secret allow-list.

**Consequences.** OAuth consumers use the encrypted store consistently with D-18. Existing
non-null plaintext values fail validation visibly instead of being returned by a settings read.

## D-57 — SMTP is disabled by a blank host, not by a missing flag · PROPOSED (IN-13)

**Problem.** IN-13 says "if SMTP is not configured" the magic-link route falls back to the console
link, but `SMTP_HOST` has a default (`localhost`) and no plan says how "not configured" is
detected. A real provider also needs STARTTLS while Mailpit does not support it.

**Decision.** Treat a blank `SMTP_HOST` as "email disabled" and raise `EmailNotConfigured` with the
exact console-fallback line; Mailpit and providers are distinguished by the server's own
`STARTTLS` capability rather than a second env flag. Credentials come from the encrypted
`smtp_password` secret when a session is available, then `SMTP_PASSWORD`. The socket timeout is
`SMTP_TIMEOUT_SEC` in `constants.py` (SET-0).

**Consequences.** Deployments that want email must set a host explicitly; dev keeps working against
Mailpit unchanged. A provider that requires implicit TLS (port 465) is not supported and would need
its own transport option, recorded here rather than guessed at.

## D-58 — Session and magic-link tokens: one secret, HMAC, no unkeyed fallback · PROPOSED (BE-03)

**Problem.** BE-03 names `APP_SESSION_SECRET` only in the architecture table and never says what
the API does when it is blank. The plan also leaves open how "5/hour" is counted without a second
store, where `/verify` redirects, and which error code an unauthenticated caller sees
(`01-architecture` lists `UNAUTHENTICATED`, BE-02 shipped `AUTH_REQUIRED`).

**Decision.** Session and magic-link tokens carry 32 bytes of entropy and are persisted only as an
HMAC-SHA256 keyed by `APP_SESSION_SECRET`; a blank secret raises `AUTH_NOT_CONFIGURED` (500)
instead of degrading to an unkeyed hash. The rate limit counts magic-link rows minted in the last
hour, so a wrong address is not limited but also never reveals a match. `/verify` redirects to
`APP_BASE_URL/` (the web origin, not the API host). The existing `AUTH_REQUIRED` code stays;
`UNAUTHENTICATED` becomes an alias decision for the v2 audit. `Secure` is set on the cookie only in
`APP_ENV=prod`, so local HTTP development works.

**Consequences.** Every deployment that wants browser login must set `APP_SESSION_SECRET`
(`.env.example` already shows the generator). Rotating it invalidates every session and every
unused magic link at once — acceptable for a single-user app and worth stating in the runbook.

## D-59 — Passkey challenges live in a signed cookie; RP id is the `APP_BASE_URL` host · PROPOSED (BE-04)

**Problem.** BE-04 says "store challenge in a signed short-lived cookie" but does not name the
signer, the cookie scope, the code returned on a duplicate authenticator, or what "no email/SMTP
login is possible" means concretely.

**Decision.** The challenge is 32 random bytes signed with HMAC-SHA256 over
`APP_SESSION_SECRET` (`challenge.timestamp.signature`) and carried in `webauthn_challenge`
(`HttpOnly; SameSite=Lax; Path=/api/v1/auth`, 5 minutes) — no table, no cleanup job. RP id is the
host of `APP_BASE_URL` with the port stripped and the origin is `APP_BASE_URL` verbatim, so a
`localhost:3000` dev setup and the production domain both work. Registration answers 201 and
duplicates return 409 `CONFLICT_PASSKEY_EXISTS`; login failures are 401 (`PASSKEY_UNKNOWN` for an
unrecognised rawId, `PASSKEY_INVALID` for a failed assertion). "Email login possible" is
`SMTP_HOST` being non-blank, matching D-57; `scheduler-cli login-link` is a recovery path, not a
login method the UI can rely on.

**Consequences.** A stolen challenge cookie is useless without the matching authenticator and
expires in five minutes. Rotating `APP_SESSION_SECRET` also aborts in-flight passkey ceremonies.
Passkey registration is bound to the exact `APP_BASE_URL`; changing the domain requires re-enrolment.

## D-60 — Task capture: gates, inference and the 422 documentation fix · PROPOSED (BE-07 slice 1)

**Problem.** BE-07 defines the gates and the inference rule but not what "overdue" or "done older
than 7 days" mean in the counters, nor which tiebreaker keeps list ordering deterministic. While
documenting domain rejections we also found `custom_openapi()` deleting **every** 422 response, so
routes that declare 422 `UNKNOWN_VOCAB`/`NOT_ON_GRID` lost their Swagger entry.

**Decision.** `gates` is recomputed on every read in this order: `missing_estimate`,
`missing_priority`, `missing_calendar`, `dependency_incomplete`, `deferred` — where a dependency
counts as complete only in `done`/`skipped` and `deferred` is judged against the settings timezone.
`overdue` counts non-terminal tasks whose deadline has passed. Done tasks leave the default list
after `TASK_DONE_RETENTION_DAYS` (7) unless `done` is requested explicitly. Every ordering adds
`task.id` as the tiebreaker. Calendar inference uses `subject.meta.default_calendar_id` and gives up
silently (leaving the gate) when that calendar is missing, rather than picking another one (SET-3).
`custom_openapi()` now replaces 422 only when it is FastAPI's `HTTPValidationError`; declared
domain-rule 422 responses survive.

**Consequences.** Clients can rely on stable ordering and on the counters matching the tabs. Domain
rejections are now visible in Swagger as the `ErrorEnvelope` shape they actually return; the
automatic body-validation 422 still documents as 400, matching the handler.

## D-61 — Task edits, state moves and soft delete · PROPOSED (BE-07 slice 2)

**Problem.** BE-07 lists the transitions but not which endpoint may perform them, leaves `TaskPatch`
undefined beyond "all fields optional", and says `DELETE` "removes its future placements in the next
plan" without saying whether the service touches placements itself.

**Decision.** `PATCH /tasks/{id}` applies only the fields present in the body and treats an explicit
`null` as a clear. It may only move `inbox↔backlog`; `inbox→scheduled` stays with the planner and
everything else belongs to the BE-09 action endpoints, so any other move answers 422
`INVALID_TRANSITION`. `subtasks` uses replace semantics keyed by `subtask.id` (unknown ids are 422
`UNKNOWN_SUBTASK`), and an `est_min` edit is re-checked against the retained weights. Dependencies are
re-validated for existence and against cycles with a DFS over the whole graph (422 `DEPENDENCY_CYCLE`).
`DELETE` only sets `archived_at`; placements are left to the diff, which emits
`PRECLEAN_SOURCE_CLOSED`, keeping rule 7 intact. Deleting is user-only (403 `FORBIDDEN_ACTOR`) and
registers a `tasks.unarchive` inverse so `POST /undo/{token}` restores it inside 15 seconds.

**Consequences.** A user can always undo a deletion, and no task edit can create a dependency cycle or
strand an estimate that disagrees with its subtasks. Agents can edit but never delete, so a misbehaving
agent cannot erase history. Editing `subject_key` only re-infers the calendar while the current one was
inferred or absent — an explicit `calendar_id` is never overwritten by inference.

## D-62 — Subtask toggles, scope drops and the dedupe prepared-statement bug · PROPOSED (BE-08)

**Problem.** TSK-8 says a tick reduces the remaining estimate "proportionally" but not whether that
moves `logged_min` or a separate counter, and rule 3's "weights sum to `est_min`" makes dropping a
subtask impossible to express without also rewriting the estimate. Building the toggle also exposed a
latent job-queue bug: `enqueue()` passed a bind-parameter predicate as the `ON CONFLICT` inference
clause, which PostgreSQL rejects (`InvalidColumnReference`) as soon as psycopg prepares the statement —
after five executions on one connection, so it only surfaced once a test file warmed the pool.

**Decision.** A toggle flips `done` and moves `logged_min` by `weight_min`, clamped to `0..est_min`;
`remaining_min` stays `est_min - logged_min`, so the segmented bar and the number never disagree. The
undo inverse stores the previous flag and `logged_min`. When `PATCH` replaces subtasks with at least
one `dropped` row and the caller did not send `est_min`, the estimate shrinks to the retained weight —
a scope cut, never a silent growth. If `est_min` is sent, the strict equality rule applies. `enqueue()`
now passes the index predicate as literal SQL, matching `ix_job_dedupe_queued` byte for byte.

**Consequences.** Ticking work and dropping scope both lower the estimate the planner sees, with no
fourth progress counter to keep in sync. The regression test enqueues the same dedupe key eight times
so the prepared-statement path is exercised in CI rather than in production.

## D-63 — Progress, deferral and state actions · PROPOSED (BE-09)

**Problem.** The plan gives three action endpoints but leaves several behaviours open: what `minutes`
does when it overshoots the estimate, whether `partial` applies to a task with no running block, what a
`done` transition does to `logged_min`, whether `skipped` stamps `completed_at`, and how `replan_now`
can return a `plan_run_id` before the plan-run service (BE-13) exists.

**Decision.** `progress` takes exactly one of `minutes`, `done` or `subtask_ids` (anything else is 400).
Minutes are clamped to `0..est_min`; hitting the estimate finishes the task. State settles as `done`
when nothing remains, `in_progress` when an active block covers the current instant, otherwise
`partial` once minutes are logged. `done: true` spends the estimate and stamps `completed_at`;
`skipped` is terminal but leaves `completed_at` null, and the only exit is back to `inbox`. `defer`
rejects past dates (`DEFER_IN_PAST`), shifts the deadline only with `move_deadline`, records no penalty
or streak (HAB-8b), and with `replan_now` forces the coalesced replan job's `run_after` to now, since
the queue otherwise keeps the later time. `plan_run_id` stays null until BE-13 adds a synchronous
planner; the field is in the contract now so the UI can adopt it without another migration. `TaskOut`
gains `completed_at` so the client can render finished work without a second call.

**Consequences.** Progress, defer and state all behave predictably and reversibly inside the 15-second
window. The `plan_run_id` gap is explicit and tracked on the roadmap, so a null there means "planner
still async", not a bug. Adding `completed_at` to `TaskOut` is additive for the generated client.

## D-64 — Habit edits, the skip threshold and archival · PROPOSED (BE-10)

**Problem.** BE-10 is titled "Habits CRUD" but defines only `HabitIn`/`HabitOut` and the delete rule;
there is no update contract. HAB-7's "three consecutive skipped occurrences" has no home in the
settings schema (SET-9 lists only the minimum, compressibility, window and priority), and HAB-11 says
"future occurrences deleted" without saying whether habit blocks are written to Google directly.

**Decision.** `PATCH /habits/{id}` accepts the same optional fields as `HabitIn`, applies only what was
sent, merges the window and the floor before re-validating, and re-applies HAB-2 so a habit edited to
its floor is hard and non-compressible. The break threshold lives as `HABIT_SKIP_BREAK_THRESHOLD` in
`seed/defaults.py` beside the other habit defaults, because SET-9 does not carry it as a user setting;
`skip_warning` is true at `threshold - 1`. Archival sets `state`/`archived_at`, deletes only future
`scheduled` occurrences and lets the next diff emit `PRECLEAN_SOURCE_CLOSED` block removals through the
calendar writer — no direct Google writes, no `missed` marks (HAB-11). `DELETE` requires `?confirm=true`
and otherwise answers 409 with the consequence text the UI shows (UX-3). Archive is permanent: no undo.

**Consequences.** Habit history survives deletion and the streak counters stay truthful, while the
planner is the only writer of calendar blocks. If the threshold ever needs to be user-tunable it moves
into a settings section and this constant becomes its default — a plan change, not a silent edit.

## D-65 — Skip payoff wording without a plan snapshot · PROPOSED (BE-11)

**Problem.** HAB-12 wants every skip to show what the freed time enables — the sketch text is
"frees 18:30 → W2D2 can start today". Producing that sentence needs a counterfactual plan run
(EN-14's `what_if`), which needs a `PlanInput` built from the database. That snapshot builder is
BE-13's deliverable, so at BE-11 time the API cannot name the task that would benefit.

**Decision.** `GET /habits/{id}/skip-preview` and `POST /habits/{id}/skip` report `frees` as the
stored placement intervals inside the span and word the payoff as
"Frees 18:30–19:15 today." — real, computed from rows the planner already wrote, and never
speculative. The "→ <task> can start today" clause is added in BE-13 when the snapshot builder
exists, in the service, with the interval list unchanged so the client keeps working.

**Consequences.** The payoff shown is always true, but it is immediately weaker than the sketch;
the client must not hard-code the sentence shape. Revisit this decision when BE-13 lands: the
`frees` array is already the right input for the enrichment, so only the message string changes.

## D-66 — The prayer-times port returns a report, and invalid data is never a fallback · PROPOSED (IN-07)

**Problem.** IN-07's sketch types the port as `times(days, cfg) -> dict[date, dict[str, datetime]]`,
but its own steps 5-6 need three more things from the same call: each day's `source` (api / cache /
crosscheck), the per-prayer `drift_min`, and the flags `PRAYER_DRIFT`, `PRAYER_DRIFT_UNVERIFIED` and
`PRAYER_TIMES_UNAVAILABLE`. Returning a bare mapping would force a second call or a mutable
"last result" attribute, and step 6 also says a wrong-year response must raise rather than be used —
which conflicts with the fallback path if both failures are one exception type.

**Decision.** `times()` returns `dict[date, PrayerDay]`, where `PrayerDay` carries `times` (the
mapping the plan described), `source`, `drift_min` and `flags`; consumers that only want times read
`day.times`. Failures are split: `PrayerTimesUnavailable` (timeouts, 5xx, 429, network) triggers the
fallback chain cache → cross-check → `PRAYER_TIMES_UNAVAILABLE`, while `PrayerTimesInvalid`
(a row whose date is not the one requested, an unparseable timing, a non-OK envelope, a 4xx) raises
out of the call and is never substituted — a silently wrong year is a silently wrong prayer (D-35).
Drift is computed only for `mode=computed` prayers: on the default settings that is Maghrib alone,
so fixed prayers show the API time and no flag. Probing the live API on 2026-12-12 showed the
ISO-dated request now answering year **2012** for `2026-12-12` (the plan recorded 2023); the year is
not fixed, which is exactly why the client compares dates instead of trusting a constant.

**Consequences.** BE-12 renders `source` and `flags` straight from this result, so an outage shows a
banner instead of a gap. Anything built on the documented `dict[str, datetime]` shape reads
`day.times` — the mapping itself is unchanged. If a later package needs a plainer port, `PrayerDay`
can grow a `Mapping` implementation rather than being replaced.

## D-67 — Prayer actions wait for the outbound writer · ACCEPTED (BE-12 / IN-06)

**Problem.** BE-12 requires the mark-prayed and move-qada endpoints to write their placement changes
to Google immediately through `services/calendar_writer.py`. That writer is owned by IN-06, which is
ordered after BE-12 and BE-13, and no calendar port exists until IN-04. Implementing a second writer
or reaching into Google from BE-12 would break the single-writer rule in `AGENTS.md`.

**Decision.** BE-12 updates the prayer and placement rows, stores a 15-second undo inverse, records
activity, and enqueues the `prayed` replan. It does not make an external calendar call. When IN-06
lands, prayer actions must call that shared writer in the same request before committing the DB
change; a writer failure must leave the DB unchanged. This is the smallest change that preserves
the data contract and the only permitted write path.

**Consequences.** IN-06 connected both prayer actions and their undo inverses to the shared writer.
Provider writes happen before the database mutation; a failure leaves prayer and placement rows
unchanged. The API reports the write failure. PRY-5/6 are unchanged and no direct Google client
calls were added.

## D-68 — Carry released time into re-plans · PROPOSED (BE-13)

**Problem.** D-14's safe-create exception depends on knowing which intervals a user just released.
The queue's current replan payload carries only a trigger, and the BE-13 snapshot currently gives
the engine an empty released list. Inferring released intervals from the resulting plan would
be circular and could silently auto-apply a change the user did not authorize.

**Decision.** Keep released intervals empty until the originating mutations can attach their exact
released spans to the replan job and the planning service can validate and project them. Do not
infer them from placements or enable D-14's release exception from a trigger name alone. Carrying
and consuming this context is required before M3 completion.

**Consequences.** A task that could safely use freshly released time waits for review for now.
BE-14 and its replan integration must close this gap; the engine's existing released-interval
behavior stays unchanged.

## D-69 — Return rollback errors and restored event IDs · ACCEPTED (IN-06 / BE-14)

**Problem.** IN-06 first specifies rollback as returning a list of errors, then requires it to
return the new event IDs for deleted events that had to be re-created. A deletion rollback
cannot preserve the original Google event ID, so BE-14 needs both results to keep its placement
rows synchronized.

**Decision.** Return a RollbackResult with errors and a restored_event_ids mapping keyed by
placement ID. Continue attempting every inverse operation after an individual rollback failure;
log any remaining failures at critical level so the caller can also alert.

**Consequences.** The shared writer returns both rollback errors and replacement IDs. BE-14 repairs
only the affected placement's event ID and ETag in a separate transaction; no other planned DB
changes are committed after rollback.
## D-70 — Next-prayer progress percentage · PROPOSED (2026-12-12)

BE-17 specifies `next_prayer.progress_pct` without defining its reference interval. Until the
owner decides otherwise, calculate it as elapsed time from the previous prayer's anchor to the
next prayer's scheduled start, clamped to 0–100. If a previous anchor is unavailable or the
interval is invalid, return 0. This value is display-only and does not change prayer scheduling.

## D-71 — Engine-log pagination and category counts · PROPOSED (2026-12-12)

BE-18 leaves cursor encoding, page size and the scope of `counts_by_category` unspecified.
Use an opaque URL-safe cursor containing the last `(ts, id)` pair and descending keyset
pagination, with a default page of 50 and a maximum of 100 rows. Counts cover all rows matching
the selected filters, independent of the cursor, so page navigation does not change the counts.
Invalid cursors return `400 INVALID_CURSOR`. Activity is returned newest first, with a maximum
of 100 rows. These choices affect only read presentation.

## D-72 — Decision-screen flag grouping and lever selection · PROPOSED (2026-12-12)

BE-16 names four flag groups but does not define membership or how candidate levers rank. Group
prayer subject flags as `prayer`; capacity shortfall flags with positive `short_min` as `overload`;
missing-fields/no-calendar task flags as `needs_fields`; all other task blockers as `blocked`.
For habit-skip and subtask-reduction previews, rank only candidates that clear the selected task's
flag, then prefer the least disruptive candidate (fewest skipped occurrences or smallest removed
subtask weight), with stable date/ID tie-breaks. Keep the lever unapplied until the owner acts.

## D-73 — Settings import calendar routing and merge safety · PROPOSED (2026-12-12)

BE-19 does not define how exported calendar UUIDs transfer to a host with different calendar
IDs, or whether import deletes local-only vocabulary. Export route targets by calendar name and
clear their UUID fields in the exported `calendars` section. On import, map a route only when one
enabled local calendar has the exact exported name; leave unmatched routes unchanged and report
them in the diff. Merge vocabulary entries by `(kind, key)`, add or update matching entries, and
preserve local-only entries. Import never deletes local data or any secret. This keeps backup
restore conservative when the destination host has not finished calendar discovery.

## D-74 — Vocabulary identity and calendar options · PROPOSED (2026-12-12)

BE-20 calls vocabulary CRUD without defining whether rename changes a stored key or whether
calendar options share this endpoint. Keep each vocabulary `key` immutable after creation and
implement rename as a label edit so existing task and habit references remain valid. Restrict
`/vocab/{kind}` to the four `vocab_item` kinds (`subject`, `priority`, `effort`, `split_mode`);
calendar options remain managed by the Calendar integration because they are persisted Calendar
records, not `vocab_item` rows. This follows the existing schema and avoids migration or reference
rewrites.

## D-75 — Live version payload and trigger upsert · PROPOSED (2026-12-12)

BE-27 names the `/api/v1/version` fields without defining their windows. Read `ask_count` from the
single `proposed` plan run (0 when none), and `safe_applied_last_min` as the number of
`safe`-classified changes accepted by plan runs applied within `SAFE_APPLIED_WINDOW_SEC` (60 s), so
the value answers "what changed just now" rather than "what did the last plan contain". `worker_ok`
is true only when `heartbeat(name='worker')` is younger than `WORKER_HEARTBEAT_STALE_SEC`; a missing
heartbeat reads as `false`, because WK-05 owns the writer. `last_plan_at` is the latest run's
`finished_at`. The trigger function upserts the single `data_version` row instead of only updating
it, because the test fixture truncates every table between tests and a plain `UPDATE` would then
bump nothing.

## D-76 — BE-27 end-to-end latency test belongs to WK-02 · PROPOSED (2026-12-12)

BE-27's tests ask that "an edit reaches the fake Google calendar in < 10 s" with the worker running
in-process. That needs a registered `replan` handler, which `06-worker-and-jobs.md` assigns to
WK-02, and `HANDLERS` is still empty in M3. BE-27 therefore ships the triggers, the version
endpoint, the coalescing tests and the mutating-route replan audit; the latency test lands in WK-02
together with the handler. BE-26's truncate/load logic also lives in `services/test_support.py`
rather than the router, because the architecture guard forbids routers importing `scheduler.models`.


## D-77 — Secrets at rest move to AES-256-GCM; the app owns no RSA or elliptic-curve keys · PROPOSED (2026-12-12)

**Problem.** IN-01 sealed `secret.value_enc` (and, later, Google refresh tokens) with Fernet:
AES-128-CBC plus HMAC-SHA256. Nothing in the app used RSA or ECC, but a 128-bit symmetric key has
a 64-bit post-quantum margin under Grover's algorithm, and the values it protects are long-lived
harvest-now-decrypt-later targets (Google refresh tokens, SMTP password, VAPID private key). No
decision recorded what the post-quantum posture of the app is meant to be.

**Decision.** Seal secrets with **AES-256-GCM** under an HKDF-SHA256-derived key, written as
`v2 || nonce(12) || ciphertext+tag`. `APP_ENCRYPTION_KEY` keeps its Fernet key format (32-byte
urlsafe base64), so no operator action and no key rotation is needed; pre-D-77 Fernet tokens are
still read by `decrypt()` and are rewritten as `v2` on the next write, with `is_legacy()` available
to callers that want to force a rewrap. Tampering or truncation raises the existing
`SecretDecryptionError` — the same error a wrong key produces, so nothing about key material leaks
through responses.

The corollary is the posture itself: **the app generates and verifies no asymmetric keys**, so
there is no RSA/ECDSA code to migrate to ML-KEM (FIPS 203) or ML-DSA (FIPS 204). Registration
options for passkeys now advertise only EdDSA (-8) and ES256 (-7); the `webauthn` library's default
list also offers RSASSA-PKCS1-v1_5-SHA256 (-257), which would enrol an RSA credential this app
could never rotate away from. The asymmetric crypto that remains is owned by protocols and
libraries, and cannot be replaced unilaterally:

| Where | Algorithm | Owner / why it stays |
|---|---|---|
| Passkeys (BE-04) | ES256 or EdDSA per credential | WebAuthn spec + authenticator hardware; FIDO2's PQC profile is still draft |
| Web push VAPID (IN-14) | ES256 (P-256) | RFC 8292 fixes the key type; pywebpush cannot sign otherwise |
| TLS 1.3 key exchange | hybrid X25519MLKEM768 where offered | OpenSSL 3.5 (backend) and Go/Caddy both select it by default; cert signatures stay ECDSA until CAs ship ML-DSA |
| Google OAuth/Calendar, SMTP | peer's certificates and JWT signatures | server-side; we only verify |

Session, magic-link and passkey-challenge tokens stay HMAC-SHA256 keyed by
`APP_SESSION_SECRET`: they are short-lived revocation-first bearer tokens, not harvestable
ciphertext, and symmetric MACs have no Shor attack.

**Consequences.** One format change with no migration step and no downtime. Rotation semantics are
unchanged — a new `APP_ENCRYPTION_KEY` still invalidates every stored secret at once. The residual
pre-quantum surface is documented rather than hidden: replacing VAPID or passkey signatures is a
protocol upgrade for the owner to schedule when FIDO2 publishes its PQC profile, and TLS certificate
signatures follow the CA/Browser Forum. `SECURITY.md` carries the short version for reporters.

## D-78 — WK-02 registers only the jobs it can run, and records failures instead of alerting · PROPOSED (2026-12-12)

WK-02's table names thirteen jobs; two have handlers today (`hourly_plan` → `planning.run`,
`prayer_instances` → `prayers.ensure_instances`). The other eleven are registered by the package
that writes their handler (IN-05, WK-03, WK-04, WK-05, IN-08, BE-24, DP-07, and the `purge`
sweep) — a job registered ahead of its handler fires into `UnknownJobKind` every hour and trains
the operator to ignore `scheduled_run`.

Three consequences worth writing down:

1. **`calendar_sync` is not registered although a fake Google exists.** The fake has no
   `sync_all` entry point that anything else consumes; registering a sync against it would write
   `external_event` rows no reader trusts yet. IN-05 lands the job together with the adapter.
2. **A failed run is recorded, not alerted.** `run_tracked` commits a `started` row, runs the
   handler in its own transaction, then marks `ok` or `failed` with the exception **class name**
   (messages can carry credentials, as in the queue). Alerting a human is `notifications_tick`
   (WK-04) — there is no notification table yet — so the failure surfaces in `scheduled_run.error`
   and the worker log, and WK-05's watchdog reads the same rows.
3. **`scheduled_for` is the fire time the wrapper stamps**, not the cron slot. APScheduler hands a
   slot to a listener, not to the callable, and the watchdog compares hour buckets, so a run at
   `10:00:00.4` still answers for the 10:00 slot. `misfire_grace_time` is NFR-3's five minutes.

The `started` row commits before the handler runs, deliberately: a job that hangs or kills the
process leaves evidence, which is the whole point of the table. The cost is three short
transactions per firing instead of one — irrelevant next to an hourly plan pass.

## D-79 — The nightly rollover mints `HAB_MISSED` and creates the occurrence it condemns · PROPOSED (2026-12-12)

WK-03 needs a rule code for the Log screen and three behaviours the plan leaves implicit. The code
is **`HAB_MISSED`**, category `system`, subject `("habit", id)`, title `"<name> missed — streak
reset"` — the plan's own example with the habit name substituted, so the Log reads the same in both
places. It is a contract from here on: renaming it breaks the Log's grouping.

1. **A missing occurrence is created, then missed.** Habits create occurrence rows lazily, so a
   habit that was never scheduled that day has no row to condemn. Creating it (state `scheduled`,
   `planned_min = ideal_min`, exactly as the lazy path does) before `streaks.on_missed` keeps the
   streak honest: without a row the miss would be invisible and the streak would survive a day the
   owner never earned. The alternative — skipping habits with no row — would make the rollover
   depend on whether the planner happened to run, which is not a property a streak should have.
2. **Only `state = 'active'` habits are considered** (HAB-11). An ended or archived habit was
   decided by the owner; marking it missed at midnight would rewrite a history the owner closed.
3. **The window is yesterday in the settings timezone, not UTC.** The job fires at 00:05 local, so
   a `now() - 1 day` computed in UTC would land on the wrong date for IST before 05:30 and judge a
   day that is still in progress.

A miss resets `streak_current` to 0 and leaves `streak_best` and `state` alone (HAB-9, D-17) —
`streaks.on_missed` already encodes that, and the tests pin it.

## D-80 — The changelog lists each change once: no merge-commit bodies, quiet sections, unique subjects · PROPOSED (2026-12-12)

`CHANGELOG.md` had 65 entries for 0.1.0–0.3.0, of which **28 were merge commits** (e.g. `f0cd855`,
which is `Merge pull request #168 …`). GitHub's merge commit repeats the branch's subject in its
body, and release-please parses that body line as a second conventional commit, so every PR
appeared twice under the same text. `git log` had the matching defect from the other end: eleven
commits all titled `fix(api): keep the calendar port and writer in this slice`, one per slice of a
stacked branch, which tells a reader nothing about which slice is which.

1. **Merge commits carry the PR title and nothing else.** The repository's merge-commit settings are
   `merge_commit_title = PR_TITLE` and `merge_commit_message = BLANK` (GitHub only allows
   `PR_TITLE`+`PR_BODY`, `PR_TITLE`+`BLANK` or `MERGE_MESSAGE`+`PR_TITLE`), so the merge commit's
   subject is the PR title and its body is empty — nothing for release-please to parse twice. The
   squash settings are `PR_TITLE`+`BLANK` for the same reason. Merge commits stay enabled:
   `back-merge.yml` depends on a real merge commit to share the tagged release commit with
   `develop`.
2. **Only product-facing sections are shown.** `changelog-sections` in
   `release-please-config.json` keeps `feat`, `fix`, `perf`, `revert` and `refactor` and hides
   `docs`, `test`, `ci`, `chore`, `style`, `build` and `deps`. Those commits still reach history
   and still bump the version; they just stop padding the release notes.
3. **One commit, one subject, never reused** (AGENTS.md). A reused subject makes `git log` and the
   changelog lie about how many changes a release contains, and it is unrecoverable after merge.

The existing 0.1.0–0.3.0 sections are left as they are: release-please only prepends, so rewriting
them would be cosmetic history editing, not a fix. The rule applies from the next release on.

## D-81 — IN-02 splits Google I/O from the connection rules, and the callback redirects · PROPOSED (2026-12-12)

The package named two files (`integrations/google/oauth.py`, `api/routers/google.py`), but the
architecture guard forbids a router from importing models or integrations, and the OAuth code both
talks to Google and writes `google_account`. It is split three ways: `oauth.py` owns every network
call and the credential object, `services/google.py` owns the rules (state lifetime, token storage,
audit, disconnect), and the router owns HTTP and maps service errors to the envelope.

1. **Network calls sit behind module-level seams** (`_fetch_token`, `_post_form`,
   `_verify_id_token`, `_refresh_credentials`). Tests patch one function per call and the real
   code paths — PKCE state, `credentials_from_session`, expiry handling — still execute. The
   alternative, patching google-auth internals, pins the test to a library version.
2. **`get_credentials` reconciles two datetime conventions.** `google.auth` compares `expiry`
   against a naive `utcnow`, so the stored aware timestamp is handed over as naive UTC and the
   refreshed expiry is re-stored aware. Mixing them raises `can't compare offset-naive and
   offset-aware datetimes` on every refresh, from library code that looks unrelated to the caller.
3. **The callback redirects on failure instead of returning 4xx.** It is the browser's landing
   page: a JSON error body strands the user on an API URL. Unknown, used and expired states, a
   denied consent and a failed exchange all land on `/settings/google?error=<code>`, and only
   the state (single use, ten minutes) authenticates that route.
4. **A re-connect keeps a refresh token Google chose not to re-issue.** Google omits
   `refresh_token` on some repeat consents; overwriting the stored one with `NULL` would leave a
   connected account that can never refresh, so the old ciphertext stays unless a new token
   arrives.
5. **Expired `oauth_state` rows are purged when a new handshake starts.** Abandoned clicks would
   otherwise accumulate one row per attempt with nothing to expire them.

## D-82 — Discovery resolves names by exact match, and the first queued job kind · PROPOSED (2026-12-12)

IN-03 leaves four things implicit that the code now decides.

1. **A route resolves only on an exact, case-insensitive summary match** (`Prayers` → `Prayers`).
   A near miss ("Prayer", "Tasks") stays a *name*, and the routing table reports `calendar_id:
   null` — SET-3 forbids guessing and a wrong calendar silently writes blocks into the owner's
   work calendar. Resolution re-runs on every discovery pass, so a calendar created later still
   wires itself up without a second first-run rule.
2. **A subject default resolves in place**, through `vocab.patch`, so the change is versioned,
   audited and bumps the vocabulary change counter like any other edit. Writes to the
   `calendars` section go through `settings_admin.patch` for the same reason (optimistic
   version, audit row) rather than a bare UPDATE.
3. **A demoted calendar loses `writable` immediately.** Google can turn a writer into a reader;
   the table's CHECK constraint would reject the row on the next save anyway, and leaving it
   writable would have the writer fail against Google on every apply. `read_meetings` and
   `treat_as_busy` are left alone — they are the owner's choices, not Google's.
4. **`discover_calendars` is the first queue-only job kind.** WK-02 registered only cron entries;
   discovery is triggered by the OAuth callback, so it is enqueued with a dedupe key and its
   handler is registered in the worker's `HANDLERS` map. `calendar_sync` is deliberately not
   queued here: IN-05 owns that handler, and a job kind without a handler is retried and then
   recorded as failed every hour.

## D-83 — IN-05 releases a deleted block, records orphans, and defers the restore guard · PROPOSED (2026-12-12)

The plan's algorithm leaves three behaviours to the implementer.

1. **A block the owner deleted in Google is `removed`, not punished.** The placement flips to
   `status='removed'` and an `deleted_in_google` activity row names it; no task counter is touched,
   because "remaining" is derived from the active chunks and the next plan simply proposes the
   work again. A habit occurrence stays `scheduled` — the conservative reading the plan asks for.
2. **Stray app events are recorded, never deleted.** An app-owned event whose `sch_pid` matches no
   placement becomes a `calendar_orphan` row and an activity entry; deleting it is a `delete`
   change with `PRECLEAN_ORPHAN` that the owner approves (IN-05, always `ask`). A cancelled stray
   event clears its own row, so a user who removes it by hand does not leave a phantom.
3. **The restore guard is deferred to IN-09.** The orphan scan is supposed to be disabled while a
   `restore_apply` backup run is in flight, but no `backup_run` kind exists yet, so the condition
   cannot be evaluated and no code is written for it. IN-09 adds the check with the restore flow it
   depends on; until then a sync during a restore would record orphans, which that operation
   already recreates.
4. **A declined meeting stops being an obstacle.** `response_status='declined'` removes the
   `external_event` row instead of storing it, so a meeting the owner refused does not block time.

## D-84 — Push channels speak through the port, and a failed watch *is* the polling fallback · PROPOSED (2026-12-13)

IN-15 sketches `integrations/google/watch.py` as the home of `ensure_watches()`, but the §3 guard
forbids integrations from importing models and routers from importing either, and the function
reads `calendar` rows and writes `calendar_watch`. The work is split: the port gained
`watch_events()` → `WatchHandle(channel_id, resource_id, expires_at)` and
`stop_channel(channel_id, resource_id)` (real client, fake and Protocol), and
`services/calendar_watch.py` owns the table, the 48-hour renewal margin, the token hash and the
webhook lookup. `integrations/google/watch.py` is not created; the plan file records the split.

1. **The channel token is stored as sha256, never in clear.** Google echoes it back on every
   notification; the webhook compares it with `hmac.compare_digest`. An unknown channel, a stopped
   channel, a missing token and a wrong token all answer the same 404, so the endpoint tells an
   attacker nothing about which check failed.
2. **A refused watch writes no error row.** Step 4 asks for `last_error` and a 1-minute fallback,
   but `calendar_watch` has no such column (§2.9) and a failed `events.watch` produces no
   `resource_id` to hang a row on. The absence of a healthy watch is therefore the fallback
   signal: `calendar_watch.sync_interval_minutes()` returns the 1-minute floor whenever any
   calendar that is read or written lacks a watch expiring > 48 h out, and the refusal logs one
   warning per pass. Adding a `last_error` column later is additive; inventing a placeholder
   `resource_id` to hold it would make the table lie.
3. **The new interval only takes effect when the worker registers its jobs.** APScheduler fixes an
   interval trigger at registration, so a watch that fails at 03:20 changes the stored decision but
   not the running schedule until the next worker start. The daily renewal job therefore logs the
   failure and the fallback, and the worker's next start polls every minute; a live reschedule is
   worth building when a heartbeat/watchdog exists to own it (WK-05).
4. **States other than `exists`/`not_exists` are acknowledged, not refused.** Google retries any
   non-2xx and a retry storm on an unknown state would be worse than an ignored ping; the
   `sync` handshake and anything unrecognised answer 200 with no side effect.

## D-85 — `CalendarEvent` carries `recurring_event_id`, and onboarding reads it read-only · PROPOSED (2026-12-13)

BE-25's habit suggestions need Google's `recurringEventId` to collapse expanded instances into one
series, and the port's `CalendarEvent` did not carry it: IN-04 lists the fields but the field only
matters to this package, so it was added rather than derived twice from `extendedProperties`.

1. **`recurring_event_id: str | None = None` on `CalendarEvent`, parsed by the real client.** It
   defaults to `None`, so every existing construction (fake, tests, sync) keeps working without a
   value that lies.
2. **Suggestions read; they never write.** The endpoint scans enabled calendars the app reads or
   writes, groups the instances in the planning window by series id, and returns proposal rows.
   Accepting one is the ordinary `POST /api/v1/habits`, so there is no second creation path to
   validate or audit.
3. **The window slack is a constant, not a setting.** The 30-minute `not_before`/`not_after`
   padding (`ONBOARDING_WINDOW_PAD_MIN`) is a presentation heuristic, not a scheduling rule the
   owner tunes; `habit_defaults.min_min` still caps `min_min`, and `planning_window_days` sets how
   far ahead the scan looks.
4. **Cancelled, all-day and one-off events are skipped.** A cancelled instance must not vote on a
   weekday, an all-day series has no clock window to suggest, and a one-off event is a task, not a
   habit.

## D-86 — The LLM client answers with a result object, not a bare row list · PROPOSED (2026-12-13)

IN-12 sketches `parse_tasks(text, vocab, today) -> list[dict]`, but BE-22 must report
`llm_used=false` together with the reason when the model cannot be asked (CAP-7's silent
fallback), and an empty list cannot carry that. The capture service therefore returns
`LlmParseResult(rows, used, error)`; callers that only want rows read `.rows`.

1. **One failure type.** `LlmUnavailable` covers transport errors, non-200 responses, a body
   that is not JSON, a message that is not the promised JSON object, and empty choices, so the
   caller has no provider-specific branch to keep current.
2. **The prompt is a `string.Template`, not `str.format`.** The prompt contains a JSON schema
   with `{`/`}` on almost every line; `.format` would either need every brace doubled or silently
   break when someone edits it. `$today` and friends are unambiguous.
3. **Content is never logged.** Only `model`, `prompt_tokens` and `completion_tokens` reach the
   log, which is enough to see cost and nothing that records what the owner typed (NFR-6).
4. **The client lives in `integrations/llm.py`, a module rather than a package.** IN-12 names no
   file; `integrations/` is flat apart from the Google and Notion packages, and this client has
   one endpoint.

## D-87 — Agent requests log a status, the gate refuses to invent a token, and `read` is checked centrally · PROPOSED (2026-12-13)

BE-21's sketch leaves three loose ends that the model and the existing routes decide for us.

1. **`agent_request_log.status` is filled in after the fact.** AGT-10 counts rows in the window
   and AGT-7 wants AUTO/HELD badges, but the log is written when the token authenticates and the
   outcome is only known after the handler runs. The row therefore starts at `status = 0`
   ("accepted, in flight"); `gate` sets 202 when it holds an action, `approve` sets 200 when it
   replays one, and the activity feed renders `held = status == 202` and reports `0` as 200. The
   alternative — a middleware that rewrites every response — would have to know which requests
   were agent requests before the actor is resolved.
2. **An agent actor with no token row passes the gate untouched.** `agent_proposal.token_id` is
   NOT NULL, so holding an action is impossible without a token; such an `ActorContext` can only
   be constructed inside the process (the existing attribution test does exactly that), and
   whoever built it has already decided the action may proceed. A *token* actor always carries
   `token_id`, so the HTTP path is unaffected.
3. **`read` is enforced in one place for every safe method.** Marking each A:read route with its
   own dependency invites a new route shipping without it; `get_actor` refuses a bearer token that
   lacks `read` on GET/HEAD, and the user-only routes then answer their own 403.
4. **`DomainError` grew optional response headers.** AGT-10 requires `Retry-After` on a 429 and the
   envelope handler had no way to emit one; the field is empty by default, so every existing error
   response is byte-identical.
5. **`plan.apply` proposals are replayable, but a held plan apply stores only the run id and the
   accepted keys.** Re-applying is `apply(actor, …, confirm=True)` with the agent's own actor, which
   is the same call the UI makes. A replay that fails rolls the transaction back, so the proposal
   stays `pending` (the 422 names the exception type) and the owner can reject it or fix the cause
   and approve again — marking it approved before the action succeeded would lose the retry.
## D-88 — A freed interval is reported in the settings timezone, not the session zone · PROPOSED (2026-12-13)

`_skip_message` printed the block it frees in the zone the value arrived in: `Placement.start_at`
is ``timestamptz``, Postgres returns it in the session zone (UTC), and `_freed` passed it straight
into `FreedIntervalOut`. The owner therefore read **"Frees 13:00–13:45 today"** for a block they
had at 18:30, and a block late enough in the evening could carry yesterday's or tomorrow's day
label. Nothing was broken in the database; the presentation lost the offset.

1. **`_freed` converts once, at the boundary.** Both values are moved into
   `settings.general.timezone` before they reach the DTO, which is the same rule BE-15's placement
   reads already follow. The message code keeps formatting whatever zone it is handed
   (`first.start.astimezone(tz)` is now a no-op) and the UI receives `+05:30` offsets instead of
   UTC ones, so the API stops shipping a value every client has to repair.
2. **The test builds the block in the owner's zone and asserts the offset.** The previous version
   put the placement at 18:30 UTC and asserted the message said 18:30 — it pinned the bug as if it
   were the contract. The assertion now checks `+05:30`, the local date and the local clock, which
   fails if any of the three regresses.
3. **No API shape changes.** `FreedIntervalOut.start`/`end` were always timestamps with an offset;
   only the offset is now the owner's instead of the database session's.

## D-89 — The capture parser reports what it cannot decide, and keeps the words it did not eat · PROPOSED (2026-12-13)

BE-22's parser is the first half of the capture promise: the same line must always parse the same
way, and the review table must show the owner what the parser *could not* work out. Three readings
of the sketch needed pinning down.

1. **A number with an unrecognised unit costs the estimate, not the title.** `3 pomodoros of
   study` yields no `est_min`, an `unknown_unit` issue and the note `parsed "3 pomodoros" as
   unknown unit`; `1h 45` is *not* that case — an hour word followed by a bare count reads as
   minutes, because that is how people write it. Words that follow a count without ever meaning a
   duration (`tomorrow`, weekdays, `next`, articles) are deliberately not reported, or every second
   line would carry a note.
2. **Estimates are rounded onto the slot grid before they are stored.** The parser is where a
   human's "7m" becomes something the planner can place; `NOT_ON_GRID` at commit time would turn a
   rounding question into a rejected row.
3. **Dependencies only point backwards, and only inside the paste.** `after <title>` resolves
   against rows *above* it, by case-insensitive title prefix; a forward reference stays unlinked
   rather than creating a dependency on a row the owner has not confirmed. Linking to an existing
   task by prefix needs a session, so that belongs to the bulk service, not this module.
4. **Column splitting is positional by *shape*, not by index.** `title | 2h | High | due Mon`
   splits on `|`, then each remaining cell is read by the same extractors as prose, so a missing
   column shifts nothing. A `|` in a title is therefore not supported — the review table edits the
   row, and the alternative (guessing which cell is a title) is the kind of guess this parser exists
   to avoid.
5. **A real em dash survives; the scraps of a cut fragment do not.** `W2D1 — Auth bypass` keeps its
   dash, while `practice — 30m — high` tidies to `practice`: runs of dashes left behind by a removed
   fragment collapse, and the result is trimmed at the edges.

## D-90 — A bulk commit *is* the single-capture path, and a rejected row leaves the batch open · PROPOSED (2026-12-13)

The review table's commit has two jobs that pull against each other: create many tasks quickly,
and never let one bad row cost the owner the twenty good ones. Two rules keep both true.

1. **Each row is created by `tasks_service.create` under a savepoint.** No second write path, so a
   bulk row obeys precedence, gates, grid and vocabulary exactly as a single capture does (AGT-1);
   `begin_nested` means a row that raises after writing cannot leave half a task behind for the
   next row to trip over. A row that fails is reported as `rejected` with the error code; the rows
   before and after it still land (AGT-5).
2. **A batch with no created rows stays `draft`.** Marking it committed would hide the reason the
   owner needs to fix a row and retry; the response still reports every rejection.
3. **The LLM fills fields, never the calendar.** A subject the model supplies might carry a
   `default_calendar`, but resolving that here would give the model a second way to choose a
   calendar; the parser's subject default is the only inferred calendar (SET-3), and the review row
   shows `no_calendar` for the owner to set in one click.
4. **`source` is `nl` or `bulk` on this path.** The table's third value, `agent`, belongs to the
   agent bulk path in the last slice; accepting it now would store batches the agent contract did
   not create.

## D-91 — One bulk endpoint, two modes; held bulk rows wait in the same review table · PROPOSED (2026-12-13)

`POST /tasks/bulk` carries the owner's parse (D-90) and the agent's commit, because the plan names
one path and the difference is only which side answers first.

1. **`mode` discriminates the body and the status.** `parse` answers 201 with the draft batch;
   `commit` answers 200 with per-row results, or **202** with a held proposal. The route is
   documented as a union, and returning an explicit `JSONResponse` keeps the right status on each
   branch instead of forcing one code for both.
2. **`batch_max` comes from the token, not from the request.** A token with no row (`actor`
   constructed in-process) falls back to `settings.agent.default_batch_max`; the limit is checked
   before anything is stored, so a too-large batch leaves no orphan batch or proposal
   (422 `BATCH_TOO_LARGE` with `{batch_max, rows}`).
3. **The held path stores the batch as well as the proposal.** CAP-4 asks for parity: the owner
   should approve bulk rows in the same table a paste produces, so the rows live in
   `import_batch(source='agent', status='draft')` and the proposal carries only its id. Approving
   replays `capture_bulk.commit` with the agent's own actor, which is why the result reports
   `created`/`rejected` counts rather than a second creation path (AGT-1).
4. **The auto-approved path stores no batch.** AGT-11 makes review optional, not mandatory: once
   the token may write, an extra draft row set would be a second thing to keep clean, and the
   per-row results already say what landed.
5. **Auto-approval is stamped on the records.** The bulk path replaces the actor with
   `auto_approved=True` only when `tasks.create` is in the token's `auto_approve`, so the AUTO
   marker (AGT-7) is data on each task rather than a property inferred later.
6. **Row numbers must be unique.** They are the review table's identity and the dependency
   vocabulary; a duplicate is 422 `DUPLICATE_ROW` before any task is written.

## D-92 — Discovery runs inside `POST /calendars/discover`, and calendars stay owner-only · PROPOSED (2026-12-13)

The endpoint catalogue has listed `POST /api/v1/calendars/discover` since the plan was written, but
IN-03 shipped only the GET, the PATCH and the `discover_calendars` job the OAuth callback queues —
so the documented route answered 405. With `FAKE_GOOGLE=1` no callback can run at all, which left a
fresh install with **no calendars**: every task stayed `TASK_BLOCKED_NO_CALENDAR` and the planner
produced nothing.

1. **The route runs the pass in the request, synchronously.** The owner clicking "refresh" wants
   the list when the request returns, not a queue entry; `discover()` is one provider call plus a
   handful of upserts, and the callback's job path stays as it is for the connect flow.
2. **Discovery still guesses nothing** (SET-2): a new calendar arrives with `read_meetings` and
   `writable` false, and the routing flags stay the owner's to set.
3. **Calendars stay owner-only, and the catalogue's `A:read` note is the stale side.** IN-03's
   router refuses agents on both the GET and this POST (`FORBIDDEN_SCOPE`), and its test pins that;
   exposing the list to agent tokens is a permission decision, not a bug fix, so it is recorded here
   for the owner rather than changed in this PR.
  
## D-93 — The worker runs `replan`, and nothing enqueues a kind without a handler · PROPOSED (2026-12-13)

`enqueue_replan` is called after every mutating action (28 call sites) and by the calendar sync,
but `worker/__main__.HANDLERS` only registered `discover_calendars` and `sync_calendar`. Every
re-plan therefore failed with `UnknownJobKind` after three attempts: D-29's instant re-plan never
ran, and only the hourly `hourly_plan` pass kept the schedule roughly current. A live end-to-end
showed the failing row in the job table.

1. **`replan` has a handler that calls `planning.run` with the merged payload.** The trigger and
   the `released` intervals travel from `enqueue_replan` through the queue, so the planner gets the
   same hints the action meant it to have; `planning.run` already applies what is safe
   (`auto_apply`), which is what makes an edit reach Google in seconds.
2. **Two enqueues were removed rather than given fake handlers.** `planning.run` enqueued the
   `push` job for plan approval and `apply` enqueued `push` on failure and `notion_mirror` after a
   successful apply. Neither kind has a handler because the notification dispatcher (WK-04/IN-10)
   and the Notion mirror (IN-08) do not exist yet; a queue entry that can only fail trains everyone
   to ignore the job table. The owning packages add their enqueue back when their handler lands,
   which is the same rule `worker/schedules.py` already states for timed jobs.
3. **A test now refuses the class.** `test_every_enqueued_job_kind_has_a_handler` scans `src/` for
   `enqueue(session, "<kind>"` literals and asserts each kind is in `HANDLERS`, and that the scan
   found at least `replan` (so the guard cannot pass by scanning nothing).

## D-94 — The dev owner address is sign-in-able, and a missing session secret is named · PROPOSED (2026-12-13)

D-44's fallback address was `owner@localhost`, which `MagicLinkIn` rejects: its validator wants a
dot in the domain (`email must be a single valid address`). A fresh install — no `.env`, so no
`OWNER_EMAIL` — therefore could not sign in at all, and the first request instead died as an
anonymous `500 INTERNAL_ERROR` because `sessions.SessionTokenError` (raised when
`APP_SESSION_SECRET` is empty) had no mapping in the auth router.

1. **`DEV_OWNER_EMAIL` is now `owner@tartib.local`.** It passes the schema, it is obviously a
   development address, and `scheduler-cli seed` prints it so the owner knows where the link goes.
   D-44's rule (blank `OWNER_EMAIL` seeds a placeholder and names it) is unchanged; only the value
   is.
2. **A missing `APP_SESSION_SECRET` answers `500 AUTH_NOT_CONFIGURED` with the reason.** The
   deps layer already mapped `SessionTokenError`; the magic-link route now does too, so the failure
   names the missing variable instead of surfacing as an internal error.
3. **`.env.example` explains the secret.** The file shipped with an empty `APP_SESSION_SECRET` and
   no hint; the comment now says what an empty value costs and gives the `openssl rand -hex 32`
   one-liner. Generating the file automatically belongs to the dev-stack tooling, not to this fix.

## D-95 — An overlap is refused before Google is touched, not discovered at COMMIT · PROPOSED (2026-12-13)

`placement_no_overlap` is declared `DEFERRABLE INITIALLY DEFERRED` (0001), so a change set that
claims an occupied interval is only rejected when the request's transaction commits — inside the
middleware, after `apply` had already written to Google and after its own `IntegrityError` handler
had been passed. A live end-to-end reproduced it: `POST /plan/apply` answered **500** with
`psycopg.errors.ExclusionViolation … conflicting key value violates exclusion constraint
"placement_no_overlap"` for a 30-minute interval that an active placement already held.

1. **`apply` pre-checks the change set before the provider call** (`_assert_no_overlap`): every
   non-delete target is compared with the active placements of its calendar inside the covered
   window, and with the other targets in the same set. A collision raises the documented
   `409 APPLY_CONFLICT`; nothing is written to Google and nothing is left half-applied.
2. **Placements the same change set removes are not conflicts.** Moving a block from one task to
   another is a delete plus a create on the same interval; the deferred constraint sees the removal
   by commit time, so the check ignores rows the set deletes. A *re-applied* create — an already
   applied run sent again — is a conflict, which is the case the 500 came from.
3. **The flush backstop got a savepoint.** If a constraint still fires while projecting, the
   existing handler's calendar rollback now runs on a usable session instead of an aborted
   transaction.

## D-96 — The Figma design sheet is the canonical design and token source · PROPOSED (2026-12-14)

Three sources disagreed on the web's visual contract: plan `07-web-foundation.md` §1 (Inter,
canvas `#0b0d12`, accent `#8b5cf6` violet, radii 6/10/14), the HTML mockups under `mockups/`
(Inter, `#10141d`, gold/teal accents), and the Figma file **Tartib** (key
`VDFIHVMkkpmBmqIW6Se1uf`), whose "Design System Sheet" frame specifies Plus Jakarta Sans,
canvas `#0d1017`, an indigo `#7c8aff` primary, squircle radii and a 10-level type scale. WEB-01
is the first web package and every later package inherits its tokens, so the choice could not be
deferred.

1. **The Figma sheet wins — for both design and tokens.** §1 of `07-web-foundation.md` was
   rewritten from the sheet: 20 base tokens per theme with the sheet's own names (`canvas`,
   `surface-1..3`, `ink`, `muted`, `hairline`, `primary`, `on-primary`, `accent-soft`, `violet`,
   `teal`, `amber`, `slateblock`, `error`/`warning`/`success` with their `on-*` pairs), the
   10-level type scale, radii 8/13/18/22/9999, spacing 4–32, the two shadows and the three motion
   curves. Block-kind tokens (`--task`, `--habit`, `--prayer`, `--meeting`, …) are kept but now
   resolve to sheet hues via `var()`, with backgrounds as `color-mix()` tints rather than new
   hexes. `mockups/*.html` were retired with the rest of that folder (D-97).
2. **Fonts are Plus Jakarta Sans + JetBrains Mono**, loaded through `next/font/google`. This
   supersedes the "Inter" in the WEB-01 issue and in plan §1; JetBrains Mono (tabular numerals)
   is unchanged in both.
3. **Shell geometry follows the sheet:** rail 220 px (was 208), context panel 340 px (was 320),
   mobile title `headline-lg` 22/28 (was 28 px), PWA `theme_color` `#0d1017` (was `#0b0d12`).
4. **Five derived tokens are recorded, not invented silently.** The sheet defines no value for
   `--line-strong` and `--text-faint` (both derived with `color-mix` from `hairline`/`ink` and
   `muted`/`canvas`), and no distinct hue for `--pinned` (amber), `--info` (primary) or `--auto`
   (teal). They ship as derived aliases until the sheet grows real tokens.
5. **Shadow alphas are chosen, because the sheet states offsets only.** `shadow-card` and
   `shadow-soft` use `0 4px 18px -4px` and `0 8px 30px -8px` at black 28 % / 35 %; the sheet
   names no colour and the specimen frames carry no effects.
6. **The sheet is a specification, not a library.** It holds 0 variables, 0 text/paint/effect
   styles, 0 components and 0 instances — every layer is a plain frame, text or vector — so
   WEB-02 components are hand-built from drawings. Nothing is importable through Code Connect,
   and Figma is not a second source of truth for code: `web/src/design/tokens.css` is.

## D-97 — The HTML mockups are retired; Figma and these plans are the only design sources · PROPOSED (2026-12-14)

With D-96 the Figma sheet became canonical, which left `mockups/` as a third, already-diverged
source (Inter and a different palette in the same HTML that the plan no longer used). The folder
was deleted — 31 files, 6.3 MB, the 16 screens plus the wireframe and the topology diagram.

1. **Spec content that lived only in the mockups was salvaged first.** The interaction budget
   (13 numbered rules, "every action you do more than once a week and what it costs") is now
   `07-web-foundation.md` §0.1, and the ⌘K command list from the same page is in WEB-06. Nothing
   else in the folder was unique: the plans already restate every screen's layout and behaviour.
2. **Old citations still resolve.** ~30 lines across `03-engine.md`, `04-backend-api.md`,
   `05-integrations.md` and `08-web-screens.md` say "mockup web/0X". They are not rewritten; a
   mapping table in `07-web-foundation.md` §0.2 maps every retired mockup to its Figma frame, and
   the file headers point at it. Rewriting the citations would have meant guessing which frame a
   sentence meant.
3. **The mapping exposes six screens that were never designed in Figma:** agent access (WEB-25),
   bulk-import review (WEB-16), the prayer conflict/skip states (WEB-19), delete-partial (WEB-18),
   the `StreakDots` states, and the command palette (WEB-06). They must be designed in Figma
   before they are built; the plans describe behaviour only.
4. **`mockups/diagrams/topology.png` went with the folder.** No document referenced it — the
   architecture file carries its own diagram — and git history keeps it recoverable.
5. **Figma is not a second source of truth for anything written in these files.** Where the two
   disagree on behaviour, layout rules or copy, the plans win; the design wins on colour, type,
   spacing and shape.

## D-98 — The design preview lives at `/design-preview`, with `/__design` as a dev-only alias · PROPOSED (2026-12-14)

WEB-01's "Done when" names a dev-only route at `/__design`. The App Router treats any folder
prefixed with an underscore as **private** — "opting the folder and all its subfolders out of
routing" (`next/dist/docs/.../02-project-structure.md`) — so `app/__design/page.tsx` renders
nothing and the acceptance check would silently 404.

1. **The route is `app/design-preview/page.tsx`**, and a rewrite in `next.config.ts` maps
   `/__design` to it **in development only** (`isDev`), so the URL the plan names keeps working
   while a production build has neither the alias nor the page.
2. **The page 404s in a production build** (`notFound()` when `NODE_ENV === "production"`), which
   is the "dev-only" half of the requirement the path cannot express.
3. **Both themes render at once**, each panel carrying its own `data-theme`, because the token
   sets are declared as attribute selectors rather than only on `:root`. That is what makes the
   "in both themes" check one page instead of a toggle.
## D-99 — M7 screens are re-aligned to the frames: squircle path fixed, shell given a third column · PROPOSED (2026-12-15)

The M7 screens rendered every datum the frames show but did not read as the design. Reading the
file through the Desktop Bridge (`VDFIHVMkkpmBmqIW6Se1uf`, 19 screen frames) gave the following,
all of which are now code:

1. **The squircle path was walking two corners backwards.** The frames do specify continuous
   corners (`cornerSmoothing` 0 on every node, but a 22px radius reads fuller than a circular
   arc), so the superellipse clip is right; the bug was the arc order. The bottom-left and
   top-left arc sweeps ran against the path direction, replacing each corner with a diagonal
   chord — a self-intersecting loop that still fills, so it survived as "corners look wrong"
   rather than missing geometry. `squirclePath` is now exported and `surface.test.ts` asserts
   that no long segment is diagonal, that every arc closes on the edge, and that the corner sits
   within 0.25r of the corner point (a circular arc stays 0.293r away).
2. **Panels are two nested squircles, so padding belongs inside the clip.** `SurfacePanel`'s
   `className` now lands on the inner surface and `outerClassName` on the wrapper (width, grid
   placement, `max-height`). Padding on the wrapper put content outside the clipped shape.
3. **`drop-shadow()` takes no spread.** The old filter string `drop-shadow(0 4px 18px -4px …)` is
   invalid CSS and was silently dropped, which is why panels looked flat next to the frames. The
   panels' shadows are measured: 18px tiles `0 4 18 @0.22`, 22px panels `0 8 30 @0.28`.
4. **The shell is three columns, not two.** Every frame runs rail · main column (header over its
   own scroll area) · full-height context panel that starts level with the header. The desktop
   shell now renders the aside, and screens portal their context content into it through
   `shell/ShellSlots.tsx` (`ShellAside`, `ShellHeaderSubtitle`), so the second line of the header
   — the date, what is left, how many habits need you — is the screen's data inside the header
   panel instead of a stray paragraph above the stat tiles.
5. **Rail 220, context panel 340.** The Today frame is drawn at 240/320; all six other screen
   frames are 220/340 and plan 07 §3.2 has said 220 since WEB-03, so Today's rail width is that
   frame's drift. The rail also loses the `PLAN`/`ANCHOR` headings the frames do not have, gains
   the theme toggle the frame draws, and routes `/log` as "Engine log".
6. **The rail's priority block and the context card use label-small caps, not headlines**, and
   stat values are 22/33 JetBrains Mono Bold as drawn — one step above `--text-mono-lg` (18/22),
   which stays the value for inline numerals. If the sheet is meant to carry that size, it is a
   missing level in `tokens.ts`, not a token this pass invents.
7. **Scrollbars are styled to disappear.** The frames draw none; a bright OS scrollbar down the
   day column reads as chrome the design does not have.
