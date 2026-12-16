import { isSupabaseConfigured, supabase } from './supabase';
import type { EventRow, EventWithCounts, RsvpRow, RsvpStatus } from './types';

export type StorageBackend = 'supabase' | 'local-file';

export function getStorageBackend(): StorageBackend {
  return isSupabaseConfigured ? 'supabase' : 'local-file';
}

function friendlyError(error: { message: string; code?: string } | null, fallback: string): string {
  if (!error) return fallback;
  if (error.code === '23505' || /duplicate key/i.test(error.message)) {
    return 'This email has already RSVPed to this event. You can update your response below.';
  }
  if (/event full/i.test(error.message)) {
    return 'Event full. All spots have been taken.';
  }
  return error.message || fallback;
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  const data = (await res.json().catch(() => ({}))) as T & { error?: string };
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status}).`);
  }
  return data;
}

export interface EventInput {
  title: string;
  description: string | null;
  starts_at: string;
  location: string;
  capacity: number;
}

export interface EventDetailData {
  event: EventWithCounts;
  rsvps: RsvpRow[];
}

export async function listEvents(): Promise<EventWithCounts[]> {
  if (!supabase) {
    const data = await apiRequest<{ events: EventWithCounts[] }>('/api/events');
    return data.events;
  }

  const { data: events, error } = await supabase
    .from('events')
    .select('*')
    .order('starts_at', { ascending: true });

  if (error) throw new Error(friendlyError(error, 'Could not load events. Please try again.'));

  const { data: rsvps, error: rsvpError } = await supabase
    .from('rsvps')
    .select('event_id, status');

  if (rsvpError) throw new Error(friendlyError(rsvpError, 'Could not load RSVP counts.'));

  const counts = new Map<string, { yes: number; no: number }>();
  for (const r of (rsvps ?? []) as { event_id: string; status: string }[]) {
    const entry = counts.get(r.event_id) ?? { yes: 0, no: 0 };
    if (r.status === 'yes') entry.yes += 1;
    else entry.no += 1;
    counts.set(r.event_id, entry);
  }

  return ((events ?? []) as EventRow[]).map((e) => ({
    ...e,
    yes_count: counts.get(e.id)?.yes ?? 0,
    no_count: counts.get(e.id)?.no ?? 0,
  }));
}

export async function getEventDetail(id: string): Promise<EventDetailData> {
  if (!supabase) {
    return apiRequest<EventDetailData>(`/api/events/${encodeURIComponent(id)}`);
  }

  const [{ data: event, error }, { data: rsvps, error: rsvpError }] = await Promise.all([
    supabase.from('events').select('*').eq('id', id).maybeSingle(),
    supabase
      .from('rsvps')
      .select('*')
      .eq('event_id', id)
      .order('created_at', { ascending: true }),
  ]);

  if (error) throw new Error(friendlyError(error, 'Could not load this event.'));
  if (!event) throw new Error('This event no longer exists. It may have been deleted.');
  if (rsvpError) throw new Error(friendlyError(rsvpError, 'Could not load RSVPs.'));

  const rows = (rsvps ?? []) as RsvpRow[];
  const yesCount = rows.filter((r) => r.status === 'yes').length;
  const noCount = rows.filter((r) => r.status === 'no').length;

  return {
    event: {
      ...(event as EventRow),
      yes_count: yesCount,
      no_count: noCount,
    },
    rsvps: rows,
  };
}

export async function createEvent(input: EventInput): Promise<EventRow> {
  if (!supabase) {
    const data = await apiRequest<{ event: EventRow }>('/api/events', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    return data.event;
  }

  const { data, error } = await supabase.from('events').insert(input).select().single();
  if (error) throw new Error(friendlyError(error, 'Could not create the event.'));
  return data as EventRow;
}

export async function updateEvent(id: string, input: EventInput): Promise<EventRow> {
  if (!supabase) {
    const data = await apiRequest<{ event: EventRow }>(`/api/events/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
    return data.event;
  }

  // Verify live "yes" count before lowering capacity (also enforced by Postgres trigger).
  const { count: currentYesCount, error: countError } = await supabase
    .from('rsvps')
    .select('*', { count: 'exact', head: true })
    .eq('event_id', id)
    .eq('status', 'yes');

  if (countError) throw new Error(friendlyError(countError, 'Could not verify event RSVPs.'));
  if ((currentYesCount ?? 0) > input.capacity) {
    throw new Error(
      `Capacity cannot be less than the current number of "yes" RSVPs (${currentYesCount}).`
    );
  }

  const { data, error } = await supabase
    .from('events')
    .update({ ...input, updated_at: new Date().toISOString() })
    .eq('id', id)
    .select()
    .maybeSingle();
  if (error) throw new Error(friendlyError(error, 'Could not save the event.'));
  if (!data) throw new Error('This event no longer exists. It may have been deleted.');
  return data as EventRow;
}

export async function deleteEvent(id: string): Promise<void> {
  if (!supabase) {
    await apiRequest<{ ok: boolean }>(`/api/events/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    return;
  }

  const { error } = await supabase.from('events').delete().eq('id', id);
  if (error) throw new Error(friendlyError(error, 'Could not delete the event.'));
}

export async function submitRsvp(params: {
  eventId: string;
  attendeeName: string;
  attendeeEmail: string;
  status: RsvpStatus;
}): Promise<RsvpRow> {
  const normalizedEmail = params.attendeeEmail.trim().toLowerCase();
  const normalizedName = params.attendeeName.trim();

  if (!supabase) {
    const data = await apiRequest<{ rsvp: RsvpRow }>(
      `/api/events/${encodeURIComponent(params.eventId)}/rsvps`,
      {
        method: 'POST',
        body: JSON.stringify({
          attendeeName: normalizedName,
          attendeeEmail: normalizedEmail,
          status: params.status,
        }),
      }
    );
    return data.rsvp;
  }

  // Fetch authoritative capacity and live yes-count directly from Postgres
  // instead of trusting stale UI state (DB trigger also enforces atomically).
  const [{ data: eventRow, error: eventError }, { data: rsvps, error: rsvpsError }] =
    await Promise.all([
      supabase.from('events').select('capacity').eq('id', params.eventId).maybeSingle(),
      supabase
        .from('rsvps')
        .select('id, attendee_email, status')
        .eq('event_id', params.eventId),
    ]);

  if (eventError) throw new Error(friendlyError(eventError, 'Could not verify event capacity.'));
  if (!eventRow) throw new Error('This event no longer exists. It may have been deleted.');
  if (rsvpsError) throw new Error(friendlyError(rsvpsError, 'Could not check your RSVP.'));

  const rows = (rsvps ?? []) as { id: string; attendee_email: string; status: RsvpStatus }[];
  const existing = rows.find((r) => r.attendee_email.toLowerCase() === normalizedEmail);
  const liveYesCountExcludingSelf = rows.filter(
    (r) => r.status === 'yes' && (!existing || r.id !== existing.id)
  ).length;

  if (params.status === 'yes' && liveYesCountExcludingSelf >= (eventRow as { capacity: number }).capacity) {
    throw new Error('Event full. All spots have been taken.');
  }

  if (existing) {
    const { data, error } = await supabase
      .from('rsvps')
      .update({
        attendee_name: normalizedName,
        attendee_email: normalizedEmail,
        status: params.status,
        updated_at: new Date().toISOString(),
      })
      .eq('id', existing.id)
      .select()
      .maybeSingle();
    if (error) throw new Error(friendlyError(error, 'Could not update your RSVP.'));
    return data as RsvpRow;
  }

  const { data, error } = await supabase
    .from('rsvps')
    .insert({
      event_id: params.eventId,
      attendee_name: normalizedName,
      attendee_email: normalizedEmail,
      status: params.status,
    })
    .select()
    .maybeSingle();
  if (error) throw new Error(friendlyError(error, 'Could not submit your RSVP.'));
  return data as RsvpRow;
}
