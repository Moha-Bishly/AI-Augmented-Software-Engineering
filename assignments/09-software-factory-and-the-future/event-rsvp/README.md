# EventRSVP

An Event RSVP web application initially generated with [bolt.new](https://bolt.new/) (React, TypeScript, Vite, Tailwind CSS, Supabase) and then audited and hardened for zero-config local persistence, atomic capacity enforcement, input validation, and attendee email privacy.

## Features

- **Event CRUD:** Create, view, edit, and delete events (`title`, `description`, `date/time`, `location`, `capacity`).
- **Visitor RSVPs:** Visitors can RSVP `yes` or `no` using their name and email; resubmitting with the same email (case-insensitive) updates their existing response instead of creating duplicates.
- **Capacity Enforcement:** Blocks new `yes` RSVPs once an event reaches capacity and displays **"Event full"** (while still allowing `no` responses or updates from existing `yes` attendees). Also prevents organizers from lowering capacity below the current number of `yes` RSVPs.
- **Live Attendance Counts:** Shows live `yes` vs. `capacity` counts, progress bars, and `no` counts on both the event list and event detail views.
- **Validation & Privacy:** Client-side and server-side validation with friendly error messages, plus masked attendee emails (`ja***@example.com`) on the public attendee list.
- **Dual Persistence Modes:** Works out of the box locally with a built-in persistent JSON file store (`data/rsvp-store.json`), or connects to Supabase Postgres when environment variables are set.

## Prerequisites

- **Node.js** `>= 20` (tested on Node `v24.22.0`; Node `>= 22.6` recommended for running the built-in `npm test` suite without extra test dependencies)
- **npm** `>= 10`
- *(Optional)* A **Supabase** project if you want Postgres cloud storage instead of the default local JSON file store.

## Install

```bash
cd assignments/09-software-factory-and-the-future/event-rsvp
npm install
```

*(On Windows PowerShell if script execution policy blocks `npm.ps1`, use `npm.cmd` instead of `npm`.)*

## Environment Variables

Copy `.env.example` to `.env` if you want to customize storage:

```bash
cp .env.example .env
```

| Variable | Required? | Default | Description |
| --- | --- | --- | --- |
| `VITE_SUPABASE_URL` | Optional | *(unset)* | Supabase project URL. Leave empty to use the built-in local JSON file store. |
| `VITE_SUPABASE_ANON_KEY` | Optional | *(unset)* | Supabase anon/public API key. Required only if `VITE_SUPABASE_URL` is set. |
| `RSVP_DATA_FILE` | Optional | `./data/rsvp-store.json` | Custom file path for the local persistent JSON store (used when Supabase vars are unset). |

### Storage Modes

1. **Local Persistent File Store (Default — zero setup):**
   Leave `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` unset. The Vite dev and preview servers expose a built-in `/api/events` backend (`server/apiPlugin.ts` + `server/localStore.ts`) that writes atomically to `data/rsvp-store.json` and serializes concurrent writes so capacity cannot be overbooked.
2. **Supabase Postgres (Optional cloud mode):**
   Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` in `.env`, then apply both SQL migrations in `supabase/migrations/`:
   - `20261216173510_create_events_and_rsvps.sql` — initial tables, indexes, and RLS policies.
   - `20261216180000_enforce_capacity_and_validation.sql` — case-insensitive unique email index and row-locking Postgres triggers enforcing RSVP capacity and minimum event capacity.

## Run Locally

Start the development server:

```bash
npm run dev
```

Open the local URL printed by Vite (by default `http://localhost:5173`). The footer displays which persistence backend is active (`Local persistent JSON store` or `Supabase Postgres`).

## Available Commands

| Command | Description |
| --- | --- |
| `npm run dev` | Start Vite dev server with built-in local persistence API |
| `npm run build` | Build production assets into `dist/` |
| `npm run preview` | Preview the production build locally (also serves `/api/events`) |
| `npm run typecheck` | Run TypeScript type checks (`tsc --noEmit`) |
| `npm run lint` | Run ESLint across the codebase |
| `npm test` | Run automated CRUD, capacity race-condition, validation, and privacy tests |

## Project Structure

```text
event-rsvp/
├── server/
│   ├── apiPlugin.ts          # Vite dev/preview middleware for /api/events
│   └── localStore.ts         # Atomic, write-serialized JSON persistence store
├── src/
│   ├── App.tsx               # Top-level routing between list, create, and detail views
│   ├── components/
│   │   ├── EventDetail.tsx   # Event details, edit/delete controls, RSVP form & list
│   │   ├── EventForm.tsx     # Create/edit form with validation & minCapacity guard
│   │   └── EventList.tsx     # Event grid with live progress bars and "Event full" badge
│   └── lib/
│       ├── events.ts         # Data access layer (local API or Supabase Postgres)
│       ├── format.ts         # Date formatting, email regex, and email masking helpers
│       ├── supabase.ts       # Optional Supabase client initialization
│       └── types.ts          # Shared TypeScript interfaces
├── supabase/migrations/      # Postgres schema & atomic capacity trigger migrations
├── tests/localStore.test.mjs # Automated unit & concurrency tests
├── .env.example              # Environment variable template
└── writeup.md                # Week 9 evaluation, fixes, and reflection
```
