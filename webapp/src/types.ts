export interface Venue {
  id: number
  name: string
  capacity: number | null
  description: string | null
  photos: string[]
  /** Null means "ask us" — never render 0. */
  price_per_guest: number | null
  min_total: number | null
}

export interface Quote {
  price_per_guest: number
  guest_count: number | null
  subtotal: number | null
  min_total: number | null
  total: number | null
  min_applied: boolean
  rule_name: string | null
}

export interface VenueDetail extends Venue {
  location_url: string | null
  channel_url: string | null
  latitude: number | null
  longitude: number | null
  deposit_card_number: string | null
  deposit_receiver_name: string | null
  recommended_deposit_amount: number | null
  deposit_deadline_hours: number | null
}

export interface EventType {
  id: number
  name: string
}

export interface Faq {
  id: number
  question: string
  answer: string
}

export interface Me {
  telegram_id: number
  full_name: string | null
  phone_number: string | null
  language: string | null
}

export type DayStatus = 'past' | 'booked'

export interface Availability {
  venue_id: number
  start: string
  end: string
  /** Only unavailable days appear; anything absent is free. */
  days: Record<string, { status: DayStatus }>
}

export interface BookingSummary {
  id: number
  date: string
  status: string
  status_label: string
  venue_id: number
  venue_name: string | null
  event_type_name: string | null
  guest_count: number | null
  deposit_status: string | null
}

export interface BookingMessage {
  id: number
  text: string
  created_at: string | null
}

export interface TimelineEntry {
  action: string
  to_status: string | null
  note: string | null
  created_at: string | null
}

export interface BookingDetail extends BookingSummary {
  client_name: string | null
  client_phone: string | null
  hold_expires_at: string | null
  deposit_deadline_at: string | null
  deposit_amount: number | null
  deposit_paid_amount: number | null
  deposit_method: string | null
  deposit_rejection_reason: string | null
  decline_reason: string | null
  cancel_reason: string | null
  rescheduled_from_date: string | null
  quoted_price_per_guest: number | null
  quoted_total: number | null
  can_submit_deposit: boolean
  can_request_cancellation: boolean
  venue: VenueDetail | null
  messages: BookingMessage[]
  timeline: TimelineEntry[]
}

export interface CreateBookingPayload {
  venue_id: number
  event_type_id: number
  date: string
  client_name: string
  client_phone: string
  guest_count: number | null
}

export interface WaitlistEntry {
  id: number
  venue_id: number
  venue_name: string | null
  date: string
  status: string
  guest_count: number | null
  created_at: string | null
  notified_at: string | null
}

export interface WaitlistJoinPayload {
  venue_id: number
  date: string
  guest_count?: number | null
}
