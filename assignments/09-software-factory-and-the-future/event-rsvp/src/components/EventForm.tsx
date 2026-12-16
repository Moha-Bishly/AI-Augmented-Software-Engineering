import { useState } from 'react';
import type { FormEvent } from 'react';
import type { EventInput } from '@/lib/events';

const inputClass =
  'w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 placeholder-slate-400 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20';

const labelClass = 'block text-sm font-medium text-slate-700 mb-1.5';

export function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return <p className="mt-1 text-xs text-rose-600">{message}</p>;
}

export interface EventFormValues {
  title: string;
  description: string;
  startsAt: string;
  location: string;
  capacity: string;
}

interface EventFormProps {
  initialValues?: Partial<EventFormValues>;
  minCapacity?: number;
  submitLabel: string;
  onSubmit: (values: EventInput) => Promise<void>;
  onCancel?: () => void;
}

export function EventForm({
  initialValues,
  minCapacity = 1,
  submitLabel,
  onSubmit,
  onCancel,
}: EventFormProps) {
  const [values, setValues] = useState<EventFormValues>({
    title: initialValues?.title ?? '',
    description: initialValues?.description ?? '',
    startsAt: initialValues?.startsAt ?? '',
    location: initialValues?.location ?? '',
    capacity: initialValues?.capacity ?? '',
  });
  const [errors, setErrors] = useState<Partial<Record<keyof EventFormValues, string>>>({});
  const [submitError, setSubmitError] = useState<string>();
  const [saving, setSaving] = useState(false);

  const effectiveMinCapacity = Math.max(1, minCapacity);

  const set = (key: keyof EventFormValues, v: string) => {
    setValues((prev) => ({ ...prev, [key]: v }));
    setErrors((prev) => ({ ...prev, [key]: undefined }));
  };

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const next: Partial<Record<keyof EventFormValues, string>> = {};
    if (!values.title.trim()) next.title = 'Title is required.';
    if (!values.startsAt) next.startsAt = 'Date and time are required.';
    else if (Number.isNaN(new Date(values.startsAt).getTime())) {
      next.startsAt = 'Please enter a valid date and time.';
    }
    if (!values.location.trim()) next.location = 'Location is required.';

    const capacityNum = Number(values.capacity);
    if (!values.capacity.trim()) {
      next.capacity = 'Capacity is required.';
    } else if (!Number.isInteger(capacityNum) || capacityNum < 1) {
      next.capacity = 'Capacity must be a whole number of at least 1.';
    } else if (capacityNum < effectiveMinCapacity) {
      next.capacity = `Capacity cannot be less than the current number of "yes" RSVPs (${effectiveMinCapacity}).`;
    }

    setErrors(next);
    if (Object.keys(next).some((k) => next[k as keyof typeof next])) return;

    setSaving(true);
    setSubmitError(undefined);
    try {
      await onSubmit({
        title: values.title.trim(),
        description: values.description.trim() || null,
        starts_at: new Date(values.startsAt).toISOString(),
        location: values.location.trim(),
        capacity: capacityNum,
      });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4" noValidate>
      <div>
        <label htmlFor="title" className={labelClass}>Title *</label>
        <input
          id="title"
          className={inputClass}
          value={values.title}
          onChange={(e) => set('title', e.target.value)}
          placeholder="Spring community meetup"
        />
        <FieldError message={errors.title} />
      </div>
      <div>
        <label htmlFor="description" className={labelClass}>Description</label>
        <textarea
          id="description"
          rows={3}
          className={inputClass}
          value={values.description}
          onChange={(e) => set('description', e.target.value)}
          placeholder="What should attendees expect?"
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="startsAt" className={labelClass}>Date &amp; time *</label>
          <input
            id="startsAt"
            type="datetime-local"
            className={inputClass}
            value={values.startsAt}
            onChange={(e) => set('startsAt', e.target.value)}
          />
          <FieldError message={errors.startsAt} />
        </div>
        <div>
          <label htmlFor="location" className={labelClass}>Location *</label>
          <input
            id="location"
            className={inputClass}
            value={values.location}
            onChange={(e) => set('location', e.target.value)}
            placeholder="Community hall, Main St"
          />
          <FieldError message={errors.location} />
        </div>
      </div>
      <div className="sm:w-1/2">
        <label htmlFor="capacity" className={labelClass}>Capacity *</label>
        <input
          id="capacity"
          type="number"
          min={effectiveMinCapacity}
          className={inputClass}
          value={values.capacity}
          onChange={(e) => set('capacity', e.target.value)}
          placeholder="50"
        />
        {effectiveMinCapacity > 1 && !errors.capacity && (
          <p className="mt-1 text-xs text-slate-500">
            Minimum {effectiveMinCapacity} (matches current "yes" RSVPs).
          </p>
        )}
        <FieldError message={errors.capacity} />
      </div>

      {submitError && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {submitError}
        </div>
      )}

      <div className="flex items-center gap-3 pt-2">
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? 'Saving…' : submitLabel}
        </button>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
          >
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
