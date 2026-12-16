/*
  # Enforce capacity invariants and case-insensitive email uniqueness at the database layer

  Fixes three bugs from the initial Bolt-generated schema:
  1. Capacity enforcement was previously client-side only (trusting stale UI state),
     allowing concurrent or stale-tab submissions to overbook an event.
  2. Reducing an event's capacity below its current number of "yes" RSVPs was permitted,
     producing impossible states (e.g. 5 / 2 going).
  3. UNIQUE(event_id, attendee_email) was case-sensitive, allowing "Alice@x.com" and
     "alice@x.com" to register twice for the same event.
*/

-- Normalize existing emails to lowercase before creating the case-insensitive index
UPDATE rsvps
SET attendee_email = lower(trim(attendee_email))
WHERE attendee_email <> lower(trim(attendee_email));

CREATE UNIQUE INDEX IF NOT EXISTS rsvps_event_email_lower_uidx
  ON rsvps (event_id, lower(attendee_email));

-- Atomically lock the parent event row and enforce capacity on RSVP insert/update
CREATE OR REPLACE FUNCTION enforce_rsvp_capacity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  event_capacity integer;
  current_yes_count integer;
BEGIN
  NEW.attendee_email := lower(trim(NEW.attendee_email));
  NEW.attendee_name := trim(NEW.attendee_name);

  IF NEW.status = 'yes' THEN
    -- Lock the parent event row so concurrent RSVPs serialize safely
    SELECT capacity INTO event_capacity
    FROM events
    WHERE id = NEW.event_id
    FOR UPDATE;

    IF event_capacity IS NULL THEN
      RAISE EXCEPTION 'This event no longer exists. It may have been deleted.';
    END IF;

    SELECT count(*) INTO current_yes_count
    FROM rsvps
    WHERE event_id = NEW.event_id
      AND status = 'yes'
      AND (TG_OP = 'INSERT' OR id <> NEW.id);

    IF current_yes_count >= event_capacity THEN
      RAISE EXCEPTION 'Event full. All spots have been taken.'
        USING ERRCODE = 'check_violation';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_enforce_rsvp_capacity ON rsvps;
CREATE TRIGGER trg_enforce_rsvp_capacity
  BEFORE INSERT OR UPDATE ON rsvps
  FOR EACH ROW
  EXECUTE FUNCTION enforce_rsvp_capacity();

-- Prevent lowering an event's capacity below its current number of "yes" RSVPs
CREATE OR REPLACE FUNCTION prevent_capacity_below_yes_count()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  current_yes_count integer;
BEGIN
  SELECT count(*) INTO current_yes_count
  FROM rsvps
  WHERE event_id = NEW.id
    AND status = 'yes';

  IF NEW.capacity < current_yes_count THEN
    RAISE EXCEPTION 'Capacity cannot be less than the current number of "yes" RSVPs (%).', current_yes_count
      USING ERRCODE = 'check_violation';
  END IF;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_capacity_below_yes_count ON events;
CREATE TRIGGER trg_prevent_capacity_below_yes_count
  BEFORE UPDATE OF capacity ON events
  FOR EACH ROW
  EXECUTE FUNCTION prevent_capacity_below_yes_count();
