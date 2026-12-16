import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { LocalRsvpStore } from '../server/localStore.ts';
import { maskEmail } from '../src/lib/format.ts';

async function withTempStore(fn) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'event-rsvp-test-'));
  const filePath = path.join(dir, 'store.json');
  try {
    await fn(new LocalRsvpStore(filePath), filePath);
  } finally {
    await fs.rm(dir, { recursive: true, force: true });
  }
}

test('full event CRUD persists to disk across store instances', async () => {
  await withTempStore(async (store, filePath) => {
    const created = await store.createEvent({
      title: 'AI Meetup',
      description: 'Demo night',
      starts_at: '2026-12-20T18:00:00.000Z',
      location: 'Main Hall',
      capacity: 10,
    });

    // Fresh store instance simulates server restart
    const reloaded = new LocalRsvpStore(filePath);
    const list = await reloaded.listEvents();
    assert.equal(list.length, 1);
    assert.equal(list[0].id, created.id);
    assert.equal(list[0].yes_count, 0);

    const updated = await reloaded.updateEvent(created.id, {
      title: 'AI Meetup (Updated)',
      description: null,
      starts_at: '2026-12-21T18:00:00.000Z',
      location: 'Room B',
      capacity: 15,
    });
    assert.equal(updated.title, 'AI Meetup (Updated)');
    assert.equal(updated.capacity, 15);

    await reloaded.deleteEvent(created.id);
    assert.equal((await reloaded.listEvents()).length, 0);
  });
});

test('concurrent yes RSVPs cannot race past event capacity', async () => {
  await withTempStore(async (store) => {
    const event = await store.createEvent({
      title: 'Small Workshop',
      description: null,
      starts_at: '2026-12-22T15:00:00.000Z',
      location: 'Lab 2',
      capacity: 2,
    });

    const attempts = Array.from({ length: 8 }, (_, i) =>
      store.submitRsvp({
        eventId: event.id,
        attendeeName: `User ${i}`,
        attendeeEmail: `user${i}@example.com`,
        status: 'yes',
      })
    );

    const results = await Promise.allSettled(attempts);
    const succeeded = results.filter((r) => r.status === 'fulfilled');
    const rejected = results.filter((r) => r.status === 'rejected');

    assert.equal(succeeded.length, 2);
    assert.equal(rejected.length, 6);
    for (const r of rejected) {
      assert.match(r.reason.message, /Event full/i);
    }

    const detail = await store.getEventWithRsvps(event.id);
    assert.equal(detail.event.yes_count, 2);

    // "no" RSVPs are still allowed when the event is full
    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'Late Visitor',
      attendeeEmail: 'late@example.com',
      status: 'no',
    });
    const afterNo = await store.getEventWithRsvps(event.id);
    assert.equal(afterNo.event.no_count, 1);
  });
});

test('case-insensitive duplicate emails update existing RSVP and free spots', async () => {
  await withTempStore(async (store) => {
    const event = await store.createEvent({
      title: '1-Spot Demo',
      description: null,
      starts_at: '2026-12-23T12:00:00.000Z',
      location: 'Studio',
      capacity: 1,
    });

    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'Alice',
      attendeeEmail: 'Alice@Example.com',
      status: 'yes',
    });

    // Updating the same attendee's name while full still works (same person)
    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'Alice Smith',
      attendeeEmail: 'alice@example.com',
      status: 'yes',
    });

    // Someone else is blocked
    await assert.rejects(
      store.submitRsvp({
        eventId: event.id,
        attendeeName: 'Bob',
        attendeeEmail: 'bob@example.com',
        status: 'yes',
      }),
      /Event full/i
    );

    // Alice switches to "no", freeing the spot for Bob
    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'Alice Smith',
      attendeeEmail: 'ALICE@example.com',
      status: 'no',
    });

    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'Bob',
      attendeeEmail: 'bob@example.com',
      status: 'yes',
    });

    const detail = await store.getEventWithRsvps(event.id);
    assert.equal(detail.rsvps.length, 2);
    assert.equal(detail.event.yes_count, 1);
    assert.equal(detail.event.no_count, 1);
  });
});

test('cannot reduce event capacity below current yes RSVP count', async () => {
  await withTempStore(async (store) => {
    const event = await store.createEvent({
      title: 'Panel Talk',
      description: null,
      starts_at: '2026-12-24T17:00:00.000Z',
      location: 'Auditorium',
      capacity: 5,
    });

    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'A',
      attendeeEmail: 'a@example.com',
      status: 'yes',
    });
    await store.submitRsvp({
      eventId: event.id,
      attendeeName: 'B',
      attendeeEmail: 'b@example.com',
      status: 'yes',
    });

    await assert.rejects(
      store.updateEvent(event.id, {
        title: 'Panel Talk',
        description: null,
        starts_at: '2026-12-24T17:00:00.000Z',
        location: 'Auditorium',
        capacity: 1,
      }),
      /Capacity cannot be less than the current number of "yes" RSVPs \(2\)/i
    );

    // Reducing capacity down to exact current yes count (2) is allowed
    const updated = await store.updateEvent(event.id, {
      title: 'Panel Talk',
      description: null,
      starts_at: '2026-12-24T17:00:00.000Z',
      location: 'Auditorium',
      capacity: 2,
    });
    assert.equal(updated.capacity, 2);
  });
});

test('validates inputs and masks attendee emails for public display', async () => {
  await withTempStore(async (store) => {
    await assert.rejects(
      store.createEvent({
        title: '   ',
        description: null,
        starts_at: '2026-12-24T17:00:00.000Z',
        location: 'Hall',
        capacity: 5,
      }),
      /Title is required/i
    );

    const event = await store.createEvent({
      title: 'Valid Event',
      description: null,
      starts_at: '2026-12-24T17:00:00.000Z',
      location: 'Hall',
      capacity: 5,
    });

    await assert.rejects(
      store.submitRsvp({
        eventId: event.id,
        attendeeName: 'Test',
        attendeeEmail: 'not-an-email',
        status: 'yes',
      }),
      /valid email/i
    );
  });

  assert.equal(maskEmail('jane.doe@example.com'), 'ja***@example.com');
  assert.equal(maskEmail('a@b.co'), 'a***@b.co');
});
