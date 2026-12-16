import { useCallback, useEffect, useState } from 'react';
import { CalendarDays, Plus } from 'lucide-react';
import { EventList } from '@/components/EventList';
import { EventDetail } from '@/components/EventDetail';
import { EventForm } from '@/components/EventForm';
import { createEvent, getStorageBackend, listEvents } from '@/lib/events';
import type { EventWithCounts } from '@/lib/types';

type View = { name: 'list' } | { name: 'create' } | { name: 'detail'; eventId: string };

export default function App() {
  const [view, setView] = useState<View>({ name: 'list' });
  const [events, setEvents] = useState<EventWithCounts[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>();

  const load = useCallback(async () => {
    try {
      const data = await listEvents();
      setEvents(data);
      setError(undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load events.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const isCreate = view.name === 'create';
  const isDetail = view.name === 'detail';
  const storageLabel =
    getStorageBackend() === 'supabase' ? 'Supabase Postgres' : 'Local persistent JSON store';

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-4 sm:px-6">
          <button
            onClick={() => setView({ name: 'list' })}
            className="inline-flex items-center gap-2.5 transition hover:opacity-80"
          >
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-teal-700 text-white">
              <CalendarDays className="h-5 w-5" />
            </span>
            <span className="text-lg font-bold tracking-tight">EventRSVP</span>
          </button>
          {isDetail && (
            <button
              onClick={() => setView({ name: 'create' })}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
            >
              <Plus className="h-4 w-4" /> New event
            </button>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
        {view.name === 'list' && (
          <EventList
            events={events}
            loading={loading}
            error={error}
            onOpen={(eventId) => setView({ name: 'detail', eventId })}
            onCreate={() => setView({ name: 'create' })}
          />
        )}

        {isCreate && (
          <div className="mx-auto max-w-2xl space-y-6">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Create a new event</h1>
              <p className="mt-1 text-sm text-slate-500">Fields marked * are required.</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
              <EventForm
                submitLabel="Create event"
                onCancel={() => setView({ name: 'list' })}
                onSubmit={async (values) => {
                  const created = await createEvent(values);
                  await load();
                  setView({ name: 'detail', eventId: created.id });
                }}
              />
            </div>
          </div>
        )}

        {isDetail && (
          <EventDetail
            key={view.eventId}
            eventId={view.eventId}
            onBack={() => setView({ name: 'list' })}
            onChanged={load}
          />
        )}
      </main>

      <footer className="border-t border-slate-200 py-6 text-center text-xs text-slate-400">
        EventRSVP — collect responses for your next gathering · Storage: {storageLabel}
      </footer>
    </div>
  );
}
