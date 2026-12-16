import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

export type RsvpStatus = 'yes' | 'no';

export interface StoredEvent {
  id: string;
  title: string;
  description: string | null;
  starts_at: string;
  location: string;
  capacity: number;
  created_at: string;
  updated_at: string;
}

export interface StoredRsvp {
  id: string;
  event_id: string;
  attendee_name: string;
  attendee_email: string;
  status: RsvpStatus;
  created_at: string;
  updated_at: string;
}

export interface EventWithCounts extends StoredEvent {
  yes_count: number;
  no_count: number;
}

export interface EventInput {
  title: string;
  description: string | null;
  starts_at: string;
  location: string;
  capacity: number;
}

interface StoreData {
  events: StoredEvent[];
  rsvps: StoredRsvp[];
}

export class StoreError extends Error {
  statusCode: number;

  constructor(message: string, statusCode = 400) {
    super(message);
    this.name = 'StoreError';
    this.statusCode = statusCode;
  }
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validateEventInput(input: EventInput): EventInput {
  const title = typeof input.title === 'string' ? input.title.trim() : '';
  const location = typeof input.location === 'string' ? input.location.trim() : '';
  const description =
    typeof input.description === 'string' && input.description.trim()
      ? input.description.trim()
      : null;
  const startsAtRaw = typeof input.starts_at === 'string' ? input.starts_at.trim() : '';
  const parsedDate = new Date(startsAtRaw);
  const capacity = Number(input.capacity);

  if (!title) throw new StoreError('Title is required.', 400);
  if (!startsAtRaw || Number.isNaN(parsedDate.getTime())) {
    throw new StoreError('A valid date and time are required.', 400);
  }
  if (!location) throw new StoreError('Location is required.', 400);
  if (!Number.isInteger(capacity) || capacity < 1) {
    throw new StoreError('Capacity must be a whole number of at least 1.', 400);
  }

  return {
    title,
    description,
    starts_at: parsedDate.toISOString(),
    location,
    capacity,
  };
}

/**
 * File-backed persistent JSON store with serialized writes.
 * Enables running EventRSVP locally with zero external services while enforcing
 * capacity and validation invariants atomically on the server side.
 */
export class LocalRsvpStore {
  private readonly filePath: string;
  private writeQueue: Promise<void> = Promise.resolve();

  constructor(filePath: string) {
    this.filePath = filePath;
  }

  private async readData(): Promise<StoreData> {
    try {
      const raw = await fs.readFile(this.filePath, 'utf8');
      const parsed = JSON.parse(raw) as Partial<StoreData>;
      return {
        events: Array.isArray(parsed.events) ? parsed.events : [],
        rsvps: Array.isArray(parsed.rsvps) ? parsed.rsvps : [],
      };
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code === 'ENOENT') {
        return { events: [], rsvps: [] };
      }
      throw err;
    }
  }

  private async writeData(data: StoreData): Promise<void> {
    const dir = path.dirname(this.filePath);
    await fs.mkdir(dir, { recursive: true });
    const tmpPath = `${this.filePath}.${crypto.randomUUID()}.tmp`;
    await fs.writeFile(tmpPath, JSON.stringify(data, null, 2), 'utf8');
    await fs.rename(tmpPath, this.filePath);
  }

  /** Serializes all read-modify-write operations so concurrent RSVPs cannot race past capacity. */
  private runExclusive<T>(fn: () => Promise<T>): Promise<T> {
    const next = this.writeQueue.then(fn, fn);
    this.writeQueue = next.then(
      () => undefined,
      () => undefined
    );
    return next;
  }

  async listEvents(): Promise<EventWithCounts[]> {
    const data = await this.readData();
    const counts = new Map<string, { yes: number; no: number }>();
    for (const r of data.rsvps) {
      const entry = counts.get(r.event_id) ?? { yes: 0, no: 0 };
      if (r.status === 'yes') entry.yes += 1;
      else entry.no += 1;
      counts.set(r.event_id, entry);
    }

    return [...data.events]
      .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime())
      .map((event) => ({
        ...event,
        yes_count: counts.get(event.id)?.yes ?? 0,
        no_count: counts.get(event.id)?.no ?? 0,
      }));
  }

  async getEventWithRsvps(id: string): Promise<{ event: EventWithCounts; rsvps: StoredRsvp[] }> {
    const data = await this.readData();
    const event = data.events.find((e) => e.id === id);
    if (!event) {
      throw new StoreError('This event no longer exists. It may have been deleted.', 404);
    }

    const rsvps = data.rsvps
      .filter((r) => r.event_id === id)
      .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime());

    const yes_count = rsvps.filter((r) => r.status === 'yes').length;
    const no_count = rsvps.filter((r) => r.status === 'no').length;

    return {
      event: { ...event, yes_count, no_count },
      rsvps,
    };
  }

  async createEvent(rawInput: EventInput): Promise<StoredEvent> {
    const input = validateEventInput(rawInput);
    return this.runExclusive(async () => {
      const data = await this.readData();
      const now = new Date().toISOString();
      const event: StoredEvent = {
        id: crypto.randomUUID(),
        ...input,
        created_at: now,
        updated_at: now,
      };
      data.events.push(event);
      await this.writeData(data);
      return event;
    });
  }

  async updateEvent(id: string, rawInput: EventInput): Promise<StoredEvent> {
    const input = validateEventInput(rawInput);
    return this.runExclusive(async () => {
      const data = await this.readData();
      const index = data.events.findIndex((e) => e.id === id);
      if (index === -1) {
        throw new StoreError('This event no longer exists. It may have been deleted.', 404);
      }

      const currentYesCount = data.rsvps.filter(
        (r) => r.event_id === id && r.status === 'yes'
      ).length;
      if (input.capacity < currentYesCount) {
        throw new StoreError(
          `Capacity cannot be less than the current number of "yes" RSVPs (${currentYesCount}).`,
          400
        );
      }

      const updated: StoredEvent = {
        ...data.events[index],
        ...input,
        updated_at: new Date().toISOString(),
      };
      data.events[index] = updated;
      await this.writeData(data);
      return updated;
    });
  }

  async deleteEvent(id: string): Promise<void> {
    return this.runExclusive(async () => {
      const data = await this.readData();
      const exists = data.events.some((e) => e.id === id);
      if (!exists) {
        throw new StoreError('This event no longer exists. It may have been deleted.', 404);
      }
      data.events = data.events.filter((e) => e.id !== id);
      data.rsvps = data.rsvps.filter((r) => r.event_id !== id);
      await this.writeData(data);
    });
  }

  async submitRsvp(params: {
    eventId: string;
    attendeeName: string;
    attendeeEmail: string;
    status: RsvpStatus;
  }): Promise<StoredRsvp> {
    const attendeeName = typeof params.attendeeName === 'string' ? params.attendeeName.trim() : '';
    const attendeeEmail =
      typeof params.attendeeEmail === 'string' ? params.attendeeEmail.trim().toLowerCase() : '';
    const status = params.status;

    if (!attendeeName) throw new StoreError('Your name is required.', 400);
    if (!attendeeEmail || !EMAIL_RE.test(attendeeEmail)) {
      throw new StoreError('Please enter a valid email address.', 400);
    }
    if (status !== 'yes' && status !== 'no') {
      throw new StoreError('RSVP status must be "yes" or "no".', 400);
    }

    return this.runExclusive(async () => {
      const data = await this.readData();
      const event = data.events.find((e) => e.id === params.eventId);
      if (!event) {
        throw new StoreError('This event no longer exists. It may have been deleted.', 404);
      }

      const existingIndex = data.rsvps.findIndex(
        (r) => r.event_id === params.eventId && r.attendee_email.toLowerCase() === attendeeEmail
      );
      const existing = existingIndex >= 0 ? data.rsvps[existingIndex] : undefined;

      const currentYesCountExcludingSelf = data.rsvps.filter(
        (r) =>
          r.event_id === params.eventId &&
          r.status === 'yes' &&
          (!existing || r.id !== existing.id)
      ).length;

      if (status === 'yes' && currentYesCountExcludingSelf >= event.capacity) {
        throw new StoreError('Event full. All spots have been taken.', 409);
      }

      const now = new Date().toISOString();
      if (existing) {
        const updated: StoredRsvp = {
          ...existing,
          attendee_name: attendeeName,
          attendee_email: attendeeEmail,
          status,
          updated_at: now,
        };
        data.rsvps[existingIndex] = updated;
        await this.writeData(data);
        return updated;
      }

      const created: StoredRsvp = {
        id: crypto.randomUUID(),
        event_id: params.eventId,
        attendee_name: attendeeName,
        attendee_email: attendeeEmail,
        status,
        created_at: now,
        updated_at: now,
      };
      data.rsvps.push(created);
      await this.writeData(data);
      return created;
    });
  }
}
