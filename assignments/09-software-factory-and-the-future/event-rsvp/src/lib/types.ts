export type RsvpStatus = 'yes' | 'no';

export interface EventRow {
  id: string;
  title: string;
  description: string | null;
  starts_at: string;
  location: string;
  capacity: number;
  created_at: string;
  updated_at: string;
}

export interface RsvpRow {
  id: string;
  event_id: string;
  attendee_name: string;
  attendee_email: string;
  status: RsvpStatus;
  created_at: string;
  updated_at: string;
}

export interface EventWithCounts extends EventRow {
  yes_count: number;
  no_count: number;
}
