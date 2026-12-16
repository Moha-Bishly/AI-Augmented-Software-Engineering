import { CalendarDays, MapPin, Users, Plus, ArrowRight } from 'lucide-react';
import { formatDateTime } from '@/components/EventForm';
import type { EventWithCounts } from '@/lib/types';

interface EventListProps {
  events: EventWithCounts[];
  loading: boolean;
  error?: string;
  onOpen: (id: string) => void;
  onCreate: () => void;
}

export function EventList({ events, loading, error, onOpen, onCreate }: EventListProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Upcoming events</h1>
          <p className="mt-1 text-sm text-slate-500">
            {loading ? 'Loading events…' : `${events.length} event${events.length === 1 ? '' : 's'} scheduled`}
          </p>
        </div>
        <button
          onClick={onCreate}
          className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800"
        >
          <Plus className="h-4 w-4" /> Create event
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      {!loading && !error && events.length === 0 && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <CalendarDays className="mx-auto h-10 w-10 text-slate-300" />
          <h2 className="mt-4 text-lg font-semibold text-slate-900">No events yet</h2>
          <p className="mt-1 text-sm text-slate-500">Create your first event to start collecting RSVPs.</p>
          <button
            onClick={onCreate}
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800"
          >
            <Plus className="h-4 w-4" /> Create event
          </button>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        {events.map((event) => {
          const isFull = event.yes_count >= event.capacity;
          const pct = Math.min(100, (event.yes_count / event.capacity) * 100);
          return (
            <button
              key={event.id}
              onClick={() => onOpen(event.id)}
              className="group rounded-2xl border border-slate-200 bg-white p-5 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-teal-300 hover:shadow-md"
            >
              <h2 className="text-lg font-semibold text-slate-900 group-hover:text-teal-800">{event.title}</h2>
              {event.description && (
                <p className="mt-1.5 line-clamp-2 text-sm leading-relaxed text-slate-600">{event.description}</p>
              )}
              <div className="mt-4 space-y-1.5 text-sm text-slate-600">
                <p className="inline-flex items-center gap-2">
                  <CalendarDays className="h-4 w-4 text-teal-700" /> {formatDateTime(event.starts_at)}
                </p>
                <p className="inline-flex items-center gap-2">
                  <MapPin className="h-4 w-4 text-teal-700" /> {event.location}
                </p>
              </div>
              <div className="mt-4">
                <div className="flex items-center justify-between text-xs font-medium">
                  <span className="inline-flex items-center gap-1.5 text-slate-600">
                    <Users className="h-3.5 w-3.5 text-teal-700" /> {event.yes_count} / {event.capacity} going
                  </span>
                  {isFull && (
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-amber-800">Event full</span>
                  )}
                </div>
                <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${isFull ? 'bg-amber-500' : 'bg-teal-600'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
              <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-teal-700">
                View event <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
