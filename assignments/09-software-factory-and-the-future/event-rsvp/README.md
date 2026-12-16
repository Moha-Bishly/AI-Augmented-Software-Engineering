# EventRSVP

A small Event RSVP app built with React, Vite, Tailwind CSS, and Supabase (Postgres) for persistent storage.

## Features

- Full CRUD for events: title, description, date/time, location, capacity.
- Event detail page with an RSVP form (attendee name, email, and a Yes/No response).
- Capacity enforcement: once the number of "yes" RSVPs reaches capacity, new "yes" responses are blocked with an "Event full" notice (attending "No" is still possible).
- Live count of "yes" RSVPs vs. capacity on every event card and the event page, with a progress bar.
- Duplicate protection: the same email cannot RSVP twice to the same event — submitting again updates the existing response.
- Client-side validation with friendly error messages.

## Running locally

1. Install dependencies:

   ```bash
   npm install
   ```

2. Provide Supabase credentials in a `.env` file at the project root:

   ```
   VITE_SUPABASE_URL=<your project url>
   VITE_SUPABASE_ANON_KEY=<your anon key>
   ```

3. Start the dev server:

   ```bash
   npm run dev
   ```

4. Open the printed local URL in your browser.

## Other commands

- `npm run build` — production build
- `npm run preview` — preview the production build
- `npm run typecheck` — TypeScript type check

## Database

Two tables, managed through Supabase migrations with row level security enabled:

- `events` — title, description, starts_at, location, capacity
- `rsvps` — event_id (foreign key), attendee_name, attendee_email, status (`yes` / `no`), with a unique constraint on (event_id, attendee_email)
