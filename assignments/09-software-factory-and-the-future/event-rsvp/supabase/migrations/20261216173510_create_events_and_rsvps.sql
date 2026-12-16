/*
  # Create events and rsvps tables (single-tenant, no auth)

  1. New Tables
    - `events`
      - `id` (uuid, primary key, auto-generated)
      - `title` (text, not null) — event name
      - `description` (text) — optional event details
      - `starts_at` (timestamptz, not null) — event date and time
      - `location` (text, not null) — where the event happens
      - `capacity` (integer, not null) — maximum number of "yes" RSVPs allowed
      - `created_at` / `updated_at` (timestamptz) — audit timestamps
    - `rsvps`
      - `id` (uuid, primary key, auto-generated)
      - `event_id` (uuid, not null, foreign key to `events`, cascades on delete)
      - `attendee_name` (text, not null)
      - `attendee_email` (text, not null)
      - `status` (text, not null, check `yes` or `no`)
      - `created_at` / `updated_at` (timestamptz) — audit timestamps
      - unique constraint on (`event_id`, `attendee_email`) so the same email cannot RSVP twice to the same event
  2. Indexes
    - `rsvps_event_id_idx` on `rsvps(event_id)` for fast per-event RSVP lookups.
  3. Security
    - Enable RLS on both tables.
    - This is a no-auth, intentionally shared app: policies allow `anon` + `authenticated` full CRUD (`USING (true)` / `WITH CHECK (true)`).
    - Grant SELECT/INSERT/UPDATE/DELETE to `anon` + `authenticated` so the Data API can reach the tables.
  4. Notes
    - No sign-in screen in this app, so the anon role performs all access.
    - Capacity enforcement for new "yes" RSVPs happens in the application layer (count check before insert), and a unique constraint prevents duplicate RSVPs per email.
*/

CREATE TABLE IF NOT EXISTS events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  title text NOT NULL,
  description text,
  starts_at timestamptz NOT NULL,
  location text NOT NULL,
  capacity integer NOT NULL CHECK (capacity > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rsvps (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_id uuid NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  attendee_name text NOT NULL,
  attendee_email text NOT NULL,
  status text NOT NULL CHECK (status IN ('yes', 'no')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (event_id, attendee_email)
);

CREATE INDEX IF NOT EXISTS rsvps_event_id_idx ON rsvps(event_id);

ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE rsvps ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON events TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON rsvps TO anon, authenticated;

DROP POLICY IF EXISTS "events_select" ON events;
CREATE POLICY "events_select" ON events
  FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "events_insert" ON events;
CREATE POLICY "events_insert" ON events
  FOR INSERT
  TO anon, authenticated
  WITH CHECK (true);

DROP POLICY IF EXISTS "events_update" ON events;
CREATE POLICY "events_update" ON events
  FOR UPDATE
  TO anon, authenticated
  USING (true)
  WITH CHECK (true);

DROP POLICY IF EXISTS "events_delete" ON events;
CREATE POLICY "events_delete" ON events
  FOR DELETE
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "rsvps_select" ON rsvps;
CREATE POLICY "rsvps_select" ON rsvps
  FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "rsvps_insert" ON rsvps;
CREATE POLICY "rsvps_insert" ON rsvps
  FOR INSERT
  TO anon, authenticated
  WITH CHECK (true);

DROP POLICY IF EXISTS "rsvps_update" ON rsvps;
CREATE POLICY "rsvps_update" ON rsvps
  FOR UPDATE
  TO anon, authenticated
  USING (true)
  WITH CHECK (true);

DROP POLICY IF EXISTS "rsvps_delete" ON rsvps;
CREATE POLICY "rsvps_delete" ON rsvps
  FOR DELETE
  TO anon, authenticated
  USING (true);
