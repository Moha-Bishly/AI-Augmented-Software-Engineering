import type { IncomingMessage, ServerResponse } from 'node:http';
import path from 'node:path';
import type { Plugin } from 'vite';
import { LocalRsvpStore, StoreError } from './localStore';
import type { EventInput, RsvpStatus } from './localStore';

async function readJsonBody<T>(req: IncomingMessage): Promise<T> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  if (!raw) return {} as T;
  try {
    return JSON.parse(raw) as T;
  } catch {
    throw new StoreError('Request body must be valid JSON.', 400);
  }
}

function sendJson(res: ServerResponse, statusCode: number, payload: unknown): void {
  res.statusCode = statusCode;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.end(JSON.stringify(payload));
}

function createApiMiddleware(store: LocalRsvpStore) {
  return async (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    const urlStr = req.url ?? '';
    if (!urlStr.startsWith('/api/events')) {
      next();
      return;
    }

    const pathname = urlStr.split('?')[0];
    const method = (req.method ?? 'GET').toUpperCase();

    try {
      // GET /api/events  |  POST /api/events
      if (pathname === '/api/events') {
        if (method === 'GET') {
          const events = await store.listEvents();
          sendJson(res, 200, { events });
          return;
        }
        if (method === 'POST') {
          const body = await readJsonBody<EventInput>(req);
          const event = await store.createEvent(body);
          sendJson(res, 201, { event });
          return;
        }
      }

      // /api/events/:id/rsvps
      const rsvpMatch = pathname.match(/^\/api\/events\/([^/]+)\/rsvps$/);
      if (rsvpMatch) {
        const eventId = decodeURIComponent(rsvpMatch[1]);
        if (method === 'POST') {
          const body = await readJsonBody<{
            attendeeName: string;
            attendeeEmail: string;
            status: RsvpStatus;
          }>(req);
          const rsvp = await store.submitRsvp({
            eventId,
            attendeeName: body.attendeeName,
            attendeeEmail: body.attendeeEmail,
            status: body.status,
          });
          sendJson(res, 200, { rsvp });
          return;
        }
      }

      // /api/events/:id
      const eventMatch = pathname.match(/^\/api\/events\/([^/]+)$/);
      if (eventMatch) {
        const eventId = decodeURIComponent(eventMatch[1]);
        if (method === 'GET') {
          const detail = await store.getEventWithRsvps(eventId);
          sendJson(res, 200, detail);
          return;
        }
        if (method === 'PUT' || method === 'PATCH') {
          const body = await readJsonBody<EventInput>(req);
          const event = await store.updateEvent(eventId, body);
          sendJson(res, 200, { event });
          return;
        }
        if (method === 'DELETE') {
          await store.deleteEvent(eventId);
          sendJson(res, 200, { ok: true });
          return;
        }
      }

      sendJson(res, 404, { error: 'API route not found.' });
    } catch (err) {
      if (err instanceof StoreError) {
        sendJson(res, err.statusCode, { error: err.message });
        return;
      }
      const message = err instanceof Error ? err.message : 'Internal server error.';
      sendJson(res, 500, { error: message });
    }
  };
}

export function localRsvpApiPlugin(dataFilePath?: string): Plugin {
  const resolvedPath =
    dataFilePath ??
    process.env.RSVP_DATA_FILE ??
    path.resolve(process.cwd(), 'data', 'rsvp-store.json');
  const store = new LocalRsvpStore(resolvedPath);
  const middleware = createApiMiddleware(store);

  return {
    name: 'event-rsvp-local-api',
    configureServer(server) {
      server.middlewares.use(middleware);
    },
    configurePreviewServer(server) {
      server.middlewares.use(middleware);
    },
  };
}
