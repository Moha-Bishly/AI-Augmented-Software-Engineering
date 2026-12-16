# Week 9 Writeup — The Software Factory: Generate & Critique

## 1. Prompts & Iterations

- **Platform used:** [bolt.new](https://bolt.new/) (`https://bolt.new/~/sb1-v7vgtb6f`)
- **Total iterations:** **1** (`Version 1` — generated cleanly with 0 follow-up prompts; Bolt self-resolved minor internal TypeScript/import mismatches during Version 1 before finishing with a working Vite preview).
- **Generated stack:** React 18, TypeScript, Vite 7, Tailwind CSS, `lucide-react`, and Supabase (`@supabase/supabase-js`) with an initial Postgres migration.

### Final Prompt Sent to Bolt.new

```text
Build a small **Event RSVP** web app.

**Entities**
- `Event`: title, description, date/time, location, capacity (integer).
- `RSVP`: attendee name, email, status (`yes` / `no`), linked to an event.

**Features**
- Create, view, edit, and delete events (CRUD).
- On an event page, a visitor can RSVP `yes` or `no` with their name and email.
- Enforce capacity: block new `yes` RSVPs once the event is full; show "Event full".
- Show a live count of `yes` RSVPs vs. capacity on each event.
- Basic validation (required fields, valid email) and friendly error messages.

**Tech**
- Any modern full-stack default the generator prefers.
- Persistent storage (a database or file store).
- A clean, simple UI that surfaces: list of events, event detail + RSVP form, and a "create event" form.

**Deliverable**
- A running app with clear instructions to run it locally.
```

---

## 2. Critical Evaluation: Issues Found & Fixes

After exporting the generated code into `event-rsvp/` and running it locally (`npm install`, `npm run lint`, `npm run typecheck`, `npm run build`, and live execution), I found **four real issues** and fixed all of them **by hand** (with automated tests added in `tests/localStore.test.mjs`).

### Issue 1 — Unrunnable Locally Out-of-the-Box (Hard Crash Without Bolt's Cloud Supabase)
- **What Bolt got wrong:** In `src/lib/supabase.ts`, Bolt threw an uncaught error at module import time whenever `VITE_SUPABASE_URL` or `VITE_SUPABASE_ANON_KEY` was missing, and exported an empty `.env` file (because Bolt only injects managed database credentials inside its own cloud preview). Anyone cloning the repo and following the README's `npm install && npm run dev` immediately hit a blank white screen unless they provisioned an external Supabase project and manually applied SQL migrations.
- **How I fixed it (by hand):**
  - Made `src/lib/supabase.ts` export an optional client (`isSupabaseConfigured`) instead of crashing at import time.
  - Built a zero-dependency persistent JSON file-store API (`server/localStore.ts` and Vite middleware `server/apiPlugin.ts`, wired into `vite.config.ts`) that saves atomically to `data/rsvp-store.json` (git-ignored) and runs automatically during `npm run dev` and `npm run preview`.
  - Updated `src/lib/events.ts` to transparently use Supabase Postgres when credentials are configured or fall back to the local `/api/events` file store out of the box, and added `.env.example` plus a storage indicator in the footer.

### Issue 2 — Stale-Client Capacity Bypass & Race Condition (Overbooking Bug)
- **What Bolt got wrong:** In `src/lib/events.ts`, `submitRsvp()` trusted `capacity` and `yesCount` passed in from **stale React component state** without re-querying live counts, and `supabase/migrations/20261216173510_create_events_and_rsvps.sql` had **no database-level capacity enforcement** (Bolt even noted this caveat in its SQL comments). If two visitors loaded an event at `4 / 5` spots and both clicked "Yes", both passed `4 >= 5` (`false`) and overbooked the event to `6 / 5`. Additionally, Postgres `UNIQUE (event_id, attendee_email)` was case-sensitive (`Alice@example.com` vs. `alice@example.com`).
- **How I fixed it (by hand):**
  - Removed client-supplied `capacity` and `yesCount` from `submitRsvp()` so capacity is always verified against live authoritative state.
  - Serialized all read-modify-write operations in `server/localStore.ts` via an exclusive write queue, enforcing live capacity and case-insensitive email uniqueness server-side (returning HTTP `409 Conflict` with `"Event full. All spots have been taken."`).
  - Added a second Supabase migration (`supabase/migrations/20261216180000_enforce_capacity_and_validation.sql`) with a case-insensitive unique index on `(event_id, lower(attendee_email))` and a `BEFORE INSERT OR UPDATE ON rsvps` trigger that locks the parent `events` row (`FOR UPDATE`) and rejects over-capacity `"yes"` writes atomically.
  - Added a concurrency test in `tests/localStore.test.mjs` firing 8 simultaneous `"yes"` RSVPs against a 2-spot event and verifying exactly 2 succeed and 6 fail with `"Event full"`.

### Issue 3 — Editing Capacity Below Existing "Yes" RSVP Count (Broken Data Invariant)
- **What Bolt got wrong:** `EventForm.tsx` only validated `capacity >= 1`, and neither `updateEvent()` nor the SQL schema checked existing `"yes"` RSVPs when editing an event. An organizer could edit an event with 5 confirmed `"yes"` attendees down to `capacity: 2`, leaving the app in an impossible `5 / 2 going` state.
- **How I fixed it (by hand):**
  - Added a `minCapacity` prop to `EventForm.tsx` (set to `Math.max(1, event.yes_count)` in `EventDetail.tsx`) with clear inline validation and helper text.
  - Enforced the same invariant server-side in `server/localStore.ts`, in `updateEvent()` (Supabase path), and via a `BEFORE UPDATE OF capacity ON events` Postgres trigger in the new migration.

### Issue 4 — Public Attendee Email Exposure, Failing Baseline Lint & Redundant Queries
- **What Bolt got wrong:**
  1. **Privacy gap:** `EventDetail.tsx` rendered every attendee's full raw email address publicly on an unauthenticated page, making it trivial to scrape attendee emails.
  2. **Broken lint out of the box:** `npm run lint` failed on the raw export with 1 ESLint error (`'EventFormValues' is defined but never used` in `EventDetail.tsx`) and 2 `react-refresh/only-export-components` warnings in `EventForm.tsx`.
  3. **Redundant queries:** Loading `EventDetail` queried the `rsvps` table 3 separate times per render (`getEvent` executed both a `count` query and a full `select('*')`, and `EventDetail` called `listRsvps` again).
- **How I fixed it (by hand):**
  - Moved shared utilities (`formatDateTime`, `toDateTimeLocalValue`, `EMAIL_RE`) into `src/lib/format.ts` and added `maskEmail()` so public attendee rows show `ja***@example.com` instead of raw emails.
  - Removed the unused import in `EventDetail.tsx` and consolidated event + RSVP loading into `getEventDetail()`.
  - Verified `npm run typecheck`, `npm run lint`, `npm test` (5/5 passing), `npm run build`, and an end-to-end HTTP smoke test against the live Vite dev server all pass with zero warnings or errors.

---

## 3. What I Learned

Generating the app on Bolt.new compressed hours of UI scaffolding, Tailwind styling, and CRUD boilerplate into a single two-minute iteration, whereas building by hand would have forced me to spend most of that time on plumbing before even reaching business logic. However, generation flipped my role from author to auditor: Bolt produced polished happy-path code that quietly failed outside its hosted sandbox, trusted stale client state for capacity enforcement, and leaked raw attendee emails. If this app had to improve itself autonomously with minimal human input, the first thing to break would be subtle data-integrity invariants and security boundaries—such as race conditions, destructive schema migrations, or overly permissive RLS/PII exposure—because an autonomous agent optimizes for passing visual smoke tests rather than adversarial edge cases. To make self-improvement safe, I would gate every autonomous change behind a deterministic CI harness that runs strict static analysis, database-level invariant and concurrency tests (like the simultaneous RSVP overbooking test), and an automated schema/security diff check requiring human approval before touching persistence constraints or public data fields.
