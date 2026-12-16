# Project memory

## Product intent & audience

- Event RSVP app: organizers manage events (CRUD); visitors RSVP yes/no with name + email per event.
- Capacity enforcement: block new "yes" RSVPs when full ("Event full" shown); "no" RSVPs still allowed.
- Live yes-count vs. capacity displayed on list and detail pages; duplicate emails update existing RSVP rather than double-book.
- Audience: general web visitors; single-tenant, no auth — anyone can create/edit/delete events and RSVP.

## Brand personality & voice

- Friendly, plain-language error and confirmation messages ("friendly error messages" requested).
- Clean and simple tone; functional, not playful.

## Visual design & UX direction

- Clean, simple UI with three core surfaces: events list, event detail + RSVP form, create/edit event form.
- "Going vs. capacity" progress bar on list cards and event detail; "Event full" badge on full events.
- Delete actions require user confirmation.
- RSVP form uses name/email inputs with inline validation (required fields, email format).
- Stack per template: Vite + React, JSX, Tailwind CSS, lucide-react icons, `@/` path alias.

## Decisions, constraints & rationale

- Persistent storage via the environment-provided Supabase database (tables for events and rsvps); README documents local setup (env vars for Supabase URL/anon key, `npm install`, `npm run dev`).
- Capacity enforced at submit time on the client/data layer — not transactional, so a near-simultaneous pair of submissions could over-fill by one (accepted caveat).
- Email uniqueness per event: resubmitting with the same email updates the prior RSVP.
- No additional UI/icon packages installed beyond template defaults.

## Open questions & assumptions

- No authentication/authorization — assume a trusted, open environment; may need admin controls later.
- Race-condition on capacity edge is unaddressed; could move enforcement to a database constraint/trigger if it matters.
- No notion of "upcoming vs. past" filtering beyond list ordering — may need date-based sorting/filtering.
