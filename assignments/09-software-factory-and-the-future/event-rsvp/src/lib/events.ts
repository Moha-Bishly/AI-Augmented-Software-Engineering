import { supabase } from './supabase';
import type { EventRow, EventWithCounts, RsvpRow, RsvpStatus } from './types';

function friendlyError(error: { message: string; code?: string } | null, fallback: string): string {
  if (!error) return fallback;
  if (error.code === '23505' || /duplicate key/i.test(error.message)) {
    return 'This email has already RSVPed to this event. You can update your response below.';
  }
  return error.message || fallback;
}

export async function listEvents(): Promise<EventWithCounts[]> {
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

export async function getEvent(id: string): Promise<EventWithCounts> {
  const { data: event, error } = await supabase
    .from('events')
    .select('*')
    .eq('id', id)
    .maybeSingle();

  if (error) throw new Error(friendlyError(error, 'Could not load this event.'));
  if (!event) throw new Error('This event no longer exists. It may have been deleted.');

  const { count, error: countError } = await supabase
    .from('rsvps')
    .select('*', { count: 'exact', head: true })
    .eq('event_id', id)
    .eq('status', 'yes');

  if (countError) throw new Error(friendlyError(countError, 'Could not load RSVP counts.'));

  const { data: rsvps, error: rsvpError } = await supabase
    .from('rsvps')
    .select('*')
    .eq('event_id', id)
    .order('created_at', { ascending: true });

  if (rsvpError) throw new Error(friendlyError(rsvpError, 'Could not load RSVPs.'));

  const rows = (rsvps ?? []) as RsvpRow[];
  const noCount = rows.filter((r) => r.status === 'no').length;
  return {
    ...(event as EventRow),
    yes_count: count ?? rows.filter((r) => r.status === 'yes').length,
    no_count: noCount,
  };
}

export async function listRsvps(eventId: string): Promise<RsvpRow[]> {
  const { data, error } = await supabase
    .from('rsvps')
    .select('*')
    .eq('event_id', eventId)
    .order('created_at', { ascending: true });

  if (error) throw new Error(friendlyError(error, 'Could not load RSVPs.'));
  return (data ?? []) as RsvpRow[];
}

export interface EventInput {
  title: string;
  description: string | null;
  starts_at: string;
  location: string;
  capacity: number;
}

export async function createEvent(input: EventInput): Promise<EventRow> {
  const { data, error } = await supabase.from('events').insert(input).select().single();
  if (error) throw new Error(friendlyError(error, 'Could not create the event.'));
  return data as EventRow;
}

export async function updateEvent(id: string, input: EventInput): Promise<EventRow> {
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
  const { error } = await supabase.from('events').delete().eq('id', id);
  if (error) throw new Error(friendlyError(error, 'Could not delete the event.'));
}

export async function submitRsvp(params: {
  eventId: string;
  attendeeName: string;
  attendeeEmail: string;
  status: RsvpStatus;
  capacity: number;
  yesCount: number;
}): Promise<RsvpRow> {
  const { eventId, attendeeName, attendeeEmail, status, capacity, yesCount } = params;

  // Server can race, but the count check gives a friendly block before the write.
  const { data: existing, error: existingError } = await supabase
    .from('rsvps')
    .select('id, status')
    .eq('event_id', eventId)
    .eq('attendee_email', attendeeEmail)
    .maybeSingle();

  if (existingError) throw new Error(friendlyError(existingError, 'Could not check your RSVP.'));

  if (existing) {
    const same = (existing as { id: string; status: RsvpStatus }).id;
    if (status === 'yes' && (existing as { status: RsvpStatus }).status !== 'yes' && yesCount >= capacity) {
      throw new Error('Event full. All spots have been taken.');
    }
    const { data, error } = await supabase
      .from('rsvps')
      .update({
        attendee_name: attendeeName,
        status,
        updated_at: new Date().toISOString(),
      })
      .eq('id', same)
      .select()
      .maybeSingle();
    if (error) throw new Error(friendlyError(error, 'Could not update your RSVP.'));
    return data as RsvpRow;
  }

  if (status === 'yes' && yesCount >= capacity) {
    throw new Error('Event full. All spots have been taken.');
  }

  const { data, error } = await supabase
    .from('rsvps')
    .insert({
      event_id: eventId,
      attendee_name: attendeeName,
      attendee_email: attendeeEmail,
      status,
    })
    .select()
    .maybeSingle();
  if (error) throw new Error(friendlyError(error, 'Could not submit your RSVP.'));
  return data as RsvpRow;
}
