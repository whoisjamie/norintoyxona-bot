/**
 * The single place that talks to the API.
 *
 * Every request carries the Telegram-signed initData; the server derives the
 * user from it, so nothing here ever sends a telegram id.
 */

import { getInitData } from './telegram'
import type {
  Availability,
  BookingDetail,
  BookingSummary,
  CreateBookingPayload,
  EventType,
  Faq,
  Me,
  Quote,
  Venue,
  VenueDetail,
  WaitlistEntry,
  WaitlistJoinPayload,
} from './types'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

/** Error codes the API returns in its `code` field. */
export type ApiErrorCode =
  | 'date_taken'
  | 'invalid_transition'
  | 'validation_error'
  | 'internal_error'
  | 'unauthorized'
  | 'network'
  | 'unknown'

export class ApiError extends Error {
  readonly status: number
  readonly code: ApiErrorCode

  constructor(message: string, status: number, code: ApiErrorCode) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }

  /** True when the date was taken while the user was filling the form. */
  get isDateTaken(): boolean {
    return this.code === 'date_taken'
  }
}

function codeFor(status: number, body: { code?: string } | null): ApiErrorCode {
  if (body?.code) return body.code as ApiErrorCode
  if (status === 401 || status === 403) return 'unauthorized'
  if (status === 409) return 'date_taken'
  if (status === 422) return 'validation_error'
  return 'unknown'
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `tma ${getInitData()}`)
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError('Internetga ulanishda muammo bo\'ldi.', 0, 'network')
  }

  if (response.status === 204) return undefined as T

  const text = await response.text()
  let body: any = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }

  if (!response.ok) {
    const detail =
      typeof body?.detail === 'string'
        ? body.detail
        : Array.isArray(body?.detail)
          ? // FastAPI request-validation errors come back as a list
            (body.detail[0]?.msg ?? 'Ma\'lumotlar noto\'g\'ri.')
          : 'Kutilmagan xatolik yuz berdi.'
    throw new ApiError(detail, response.status, codeFor(response.status, body))
  }

  return body as T
}

/** Absolute URL for an image path the API returned. */
export const mediaUrl = (path: string): string =>
  path.startsWith('http') ? path : `${BASE_URL}${path}`

export const api = {
  me: () => request<Me>('/api/v1/me'),

  venues: () => request<Venue[]>('/api/v1/venues'),

  venue: (id: number) => request<VenueDetail>(`/api/v1/venues/${id}`),

  availability: (venueId: number, from: string, to: string) =>
    request<Availability>(
      `/api/v1/venues/${venueId}/availability?from=${from}&to=${to}`,
    ),

  quote: (venueId: number, date?: string, guestCount?: number) => {
    const params = new URLSearchParams()
    if (date) params.set('date', date)
    if (guestCount) params.set('guest_count', String(guestCount))
    const qs = params.toString()
    return request<Quote>(`/api/v1/venues/${venueId}/quote${qs ? '?' + qs : ''}`)
  },

  eventTypes: () => request<EventType[]>('/api/v1/event-types'),

  faq: () => request<Faq[]>('/api/v1/faq'),

  bookings: () => request<BookingSummary[]>('/api/v1/bookings'),

  booking: (id: number) => request<BookingDetail>(`/api/v1/bookings/${id}`),

  createBooking: (payload: CreateBookingPayload) =>
    request<BookingSummary>('/api/v1/bookings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  submitDepositProof: (bookingId: number, file: File, paidAmount: number) => {
    const form = new FormData()
    form.append('file', file)
    form.append('paid_amount', String(paidAmount))
    return request<BookingSummary>(
      `/api/v1/bookings/${bookingId}/deposit/proof`,
      { method: 'POST', body: form },
    )
  },

  declareInPersonDeposit: (bookingId: number) =>
    request<BookingSummary>(
      `/api/v1/bookings/${bookingId}/deposit/in-person`,
      { method: 'POST' },
    ),

  waitlist: () => request<WaitlistEntry[]>('/api/v1/waitlist'),

  joinWaitlist: (payload: WaitlistJoinPayload) =>
    request<WaitlistEntry>('/api/v1/waitlist', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  leaveWaitlist: (entryId: number) =>
    request<void>(`/api/v1/waitlist/${entryId}`, { method: 'DELETE' }),

  requestCancellation: (bookingId: number, reason: string | null) =>
    request<BookingSummary>(
      `/api/v1/bookings/${bookingId}/cancellation-request`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    ),
}
