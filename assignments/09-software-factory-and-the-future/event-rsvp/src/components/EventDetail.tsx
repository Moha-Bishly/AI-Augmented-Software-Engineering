import { useCallback, useEffect, useState } from 'react';
import { CalendarDays, MapPin, Users, Pencil, Trash2, ArrowLeft, Ticket } from 'lucide-react';
import { EventForm, FieldError } from '@/components/EventForm';
import { EMAIL_RE, formatDateTime, maskEmail, toDateTimeLocalValue } from '@/lib/format';
import { deleteEvent, getEventDetail, submitRsvp, updateEvent } from '@/lib/events';
import type { EventWithCounts, RsvpRow, RsvpStatus } from '@/lib/types';

interface EventDetailProps {
  eventId: string;
  onBack: () => void;
  onChanged: () => void;
}

export function EventDetail({ eventId, onBack, onChanged }: EventDetailProps) {
  const [event, setEvent] = useState<EventWithCounts | null>(null);
  const [rsvps, setRsvps] = useState<RsvpRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string>();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; email?: string }>({});
  const [formError, setFormError] = useState<string>();
  const [success, setSuccess] = useState<string>();
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    try {
      const detail = await getEventDetail(eventId);
      setEvent(detail.event);
      setRsvps(detail.rsvps);
      setPageError(undefined);
    } catch (err) {
      setPageError(err instanceof Error ? err.message : 'Something went wrong.');
    } finally {
      setLoading(false);
    }
  }, [eventId]);

  useEffect(() => {
    void load();
  }, [load]);

  const isFull = event ? event.yes_count >= event.capacity : false;

  async function handleRsvp(status: RsvpStatus) {
    const next: typeof fieldErrors = {};
    if (!name.trim()) next.name = 'Your name is required.';
    if (!email.trim()) next.email = 'Your email is required.';
    else if (!EMAIL_RE.test(email.trim())) next.email = 'Please enter a valid email address.';
    setFieldErrors(next);
    if (next.name || next.email) return;

    if (!event) return;
    setSubmitting(true);
    setFormError(undefined);
    setSuccess(undefined);
    try {
      await submitRsvp({
        eventId: event.id,
        attendeeName: name.trim(),
        attendeeEmail: email.trim().toLowerCase(),
        status,
      });
      const label = status === 'yes' ? 'You are going. See you there!' : 'Your RSVP has been recorded.';
      setSuccess(label);
      setName('');
      setEmail('');
      await load();
      onChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not submit your RSVP.');
      await load();
      onChanged();
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete() {
    try {
      await deleteEvent(eventId);
      onChanged();
      onBack();
    } catch (err) {
      setPageError(err instanceof Error ? err.message : 'Could not delete the event.');
    }
  }

  if (loading && !event) {
    return <div className="py-20 text-center text-sm text-slate-500">Loading event…</div>;
  }

  if (pageError && !event) {
    return (
      <div className="py-16 text-center">
        <p className="text-sm text-rose-600">{pageError}</p>
        <button onClick={onBack} className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-teal-700 hover:underline">
          <ArrowLeft className="h-4 w-4" /> Back to events
        </button>
      </div>
    );
  }

  if (!event) return null;

  const yesRows = rsvps.filter((r) => r.status === 'yes');
  const noRows = rsvps.filter((r) => r.status === 'no');

  return (
    <div className="space-y-6">
      <button onClick={onBack} className="inline-flex items-center gap-2 text-sm font-medium text-slate-600 transition hover:text-teal-700">
        <ArrowLeft className="h-4 w-4" /> All events
      </button>

      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        {editing ? (
          <>
            <h2 className="mb-4 text-xl font-semibold text-slate-900">Edit event</h2>
            <EventForm
              submitLabel="Save changes"
              minCapacity={Math.max(1, event.yes_count)}
              initialValues={{
                title: event.title,
                description: event.description ?? '',
                startsAt: toDateTimeLocalValue(event.starts_at),
                location: event.location,
                capacity: String(event.capacity),
              }}
              onCancel={() => setEditing(false)}
              onSubmit={async (values) => {
                await updateEvent(event.id, values);
                setEditing(false);
                await load();
                onChanged();
              }}
            />
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">{event.title}</h1>
                {event.description && (
                  <p className="mt-3 max-w-2xl leading-relaxed text-slate-600">{event.description}</p>
                )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setEditing(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  <Pencil className="h-4 w-4" /> Edit
                </button>
                {confirmDelete ? (
                  <span className="inline-flex items-center gap-2">
                    <button
                      onClick={handleDelete}
                      className="rounded-lg bg-rose-600 px-3 py-2 text-sm font-semibold text-white transition hover:bg-rose-700"
                    >
                      Confirm delete
                    </button>
                    <button
                      onClick={() => setConfirmDelete(false)}
                      className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </span>
                ) : (
                  <button
                    onClick={() => setConfirmDelete(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 px-3 py-2 text-sm font-medium text-rose-600 transition hover:bg-rose-50"
                  >
                    <Trash2 className="h-4 w-4" /> Delete
                  </button>
                )}
              </div>
            </div>

            <div className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-700">
              <span className="inline-flex items-center gap-2">
                <CalendarDays className="h-4 w-4 text-teal-700" /> {formatDateTime(event.starts_at)}
              </span>
              <span className="inline-flex items-center gap-2">
                <MapPin className="h-4 w-4 text-teal-700" /> {event.location}
              </span>
              <span className="inline-flex items-center gap-2">
                <Users className="h-4 w-4 text-teal-700" /> {event.yes_count} going of {event.capacity} spots
              </span>
            </div>
          </>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
              <Ticket className="h-5 w-5 text-teal-700" /> RSVP to this event
            </h2>

            {isFull && (
              <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm font-medium text-amber-800">
                Event full — all {event.capacity} spots have been taken. New "Yes" RSVPs are closed, but you can still RSVP "No" or update an existing "Yes" response.
              </div>
            )}

            <div className="mt-4 space-y-4">
              <div>
                <label htmlFor="rsvp-name" className="block text-sm font-medium text-slate-700 mb-1.5">Your name *</label>
                <input
                  id="rsvp-name"
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 placeholder-slate-400 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20"
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value);
                    setFieldErrors((p) => ({ ...p, name: undefined }));
                  }}
                  placeholder="Jane Doe"
                />
                <FieldError message={fieldErrors.name} />
              </div>
              <div>
                <label htmlFor="rsvp-email" className="block text-sm font-medium text-slate-700 mb-1.5">Your email *</label>
                <input
                  id="rsvp-email"
                  type="email"
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 placeholder-slate-400 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setFieldErrors((p) => ({ ...p, email: undefined }));
                  }}
                  placeholder="jane@example.com"
                />
                <FieldError message={fieldErrors.email} />
              </div>

              {formError && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{formError}</div>
              )}
              {success && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{success}</div>
              )}

              <div className="flex gap-3">
                <button
                  onClick={() => handleRsvp('yes')}
                  disabled={submitting}
                  className="flex-1 rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? 'Sending…' : 'Yes, I will attend'}
                </button>
                <button
                  onClick={() => handleRsvp('no')}
                  disabled={submitting}
                  className="flex-1 rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  No, I can't make it
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className="lg:col-span-3 space-y-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-lg font-semibold text-slate-900">
              {event.yes_count} of {event.capacity} spots filled
            </h2>
            <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full transition-all duration-500 ${isFull ? 'bg-amber-500' : 'bg-teal-600'}`}
                style={{ width: `${Math.min(100, (event.yes_count / event.capacity) * 100)}%` }}
              />
            </div>
            <p className="mt-2 text-sm text-slate-500">{event.no_count} responded "no"</p>

            <div className="mt-6 space-y-3">
              {yesRows.length === 0 && noRows.length === 0 ? (
                <p className="text-sm text-slate-500">No RSVPs yet. Be the first!</p>
              ) : (
                [...yesRows, ...noRows].map((r) => (
                  <div key={r.id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2.5">
                    <div>
                      <p className="text-sm font-medium text-slate-900">{r.attendee_name}</p>
                      <p className="text-xs text-slate-500">{maskEmail(r.attendee_email)}</p>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                        r.status === 'yes' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'
                      }`}
                    >
                      {r.status === 'yes' ? 'Going' : 'Not going'}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
