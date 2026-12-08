/**
 * Admin API client.
 *
 * Auth is a JWT obtained from the Telegram Login Widget. The token is a
 * convenience only: the server re-reads the `admins` table on every request,
 * so removing an admin takes effect immediately rather than at token expiry.
 */

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const TOKEN_KEY = 'ntx_admin_token'

export const getToken = (): string | null => localStorage.getItem(TOKEN_KEY)
export const setToken = (token: string): void => localStorage.setItem(TOKEN_KEY, token)
export const clearToken = (): void => localStorage.removeItem(TOKEN_KEY)

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(message: string, status: number, code: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError('Serverga ulanib bo‘lmadi.', 0, 'network')
  }

  // An expired or revoked session should drop straight back to the login page.
  if (response.status === 401) {
    clearToken()
    window.dispatchEvent(new Event('ntx-auth-expired'))
  }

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
          ? (body.detail[0]?.msg ?? 'Ma‘lumotlar noto‘g‘ri.')
          : 'Kutilmagan xatolik.'
    throw new ApiError(detail, response.status, body?.code ?? 'unknown')
  }
  return body as T
}

export const mediaUrl = (path: string): string =>
  path.startsWith('http') ? path : `${BASE_URL}${path}`

const post = <T,>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })

export interface AdminSession {
  access_token: string
  expires_in: number
  telegram_id: number
  role: string
}

export interface AdminMe {
  telegram_id: number
  role: string
  is_owner: boolean
}

export interface BookingRow {
  id: number
  date: string
  status: string
  status_label: string
  venue_id: number
  venue_name: string | null
  event_type_name: string | null
  guest_count: number | null
  deposit_status: string | null
  client_name: string | null
  client_phone: string | null
  created_at: string | null
  hold_expires_at: string | null
  deposit_deadline_at: string | null
}

export interface BookingPage {
  items: BookingRow[]
  total: number
  page: number
  page_size: number
}

export interface AdminNote {
  id: number
  text: string
  visible_to_client: boolean
  author_admin_telegram_id: number | null
  created_at: string | null
  edited_at: string | null
}

export interface HistoryEntry {
  id: number
  action: string
  from_status: string | null
  to_status: string | null
  actor_type: string | null
  actor_telegram_id: number | null
  note: string | null
  visible_to_client: boolean
  created_at: string | null
}

export interface AuditEntry {
  id: number
  admin_telegram_id: number
  action: string
  old_values: string | null
  new_values: string | null
  note: string | null
  created_at: string | null
}

export interface PriceRule {
  id: number
  name: string
  weekdays: string | null
  date_from: string | null
  date_to: string | null
  price_per_guest: number
  min_total: number | null
  priority: number
  is_active: boolean
}

export interface Venue {
  id: number
  name: string
  capacity: number | null
  description: string | null
  photos: string[]
  price_per_guest: number | null
  min_total: number | null
  deposit_card_number: string | null
  deposit_receiver_name: string | null
  recommended_deposit_amount: number | null
  deposit_deadline_hours: number | null
}

export interface WaitlistWatcher {
  id: number
  client_telegram_id: number
  client_name: string | null
  client_phone: string | null
  guest_count: number | null
  status: string
  created_at: string | null
  notified_at: string | null
}

export interface BookingDetail extends BookingRow {
  deposit_amount: number | null
  deposit_paid_amount: number | null
  deposit_method: string | null
  deposit_proof_url: string | null
  deposit_rejection_reason: string | null
  decline_reason: string | null
  cancel_reason: string | null
  cancellation_request_reason: string | null
  reschedule_reason: string | null
  rescheduled_from_date: string | null
  quoted_price_per_guest: number | null
  quoted_total: number | null
  venue: Venue | null
  notes: AdminNote[]
  history: HistoryEntry[]
  audit_log: AuditEntry[]
  waitlist: WaitlistWatcher[]
}

export interface CalendarDay {
  date: string
  booking_id: number
  waiting_count: number
  status: string
  status_label: string
  client_name: string | null
  event_type_name: string | null
}

export interface Stats {
  by_status: Record<string, number>
  upcoming_30_days: number
  needs_action: number
  top_venue: string | null
  top_event_type: string | null
}

export interface BookingFilters {
  status?: string[]
  venue_id?: number
  from?: string
  to?: string
  q?: string
  page?: number
  page_size?: number
}

function toQuery(filters: BookingFilters): string {
  const params = new URLSearchParams()
  filters.status?.forEach((s) => params.append('status', s))
  if (filters.venue_id) params.set('venue_id', String(filters.venue_id))
  if (filters.from) params.set('from', filters.from)
  if (filters.to) params.set('to', filters.to)
  if (filters.q) params.set('q', filters.q)
  params.set('page', String(filters.page ?? 1))
  params.set('page_size', String(filters.page_size ?? 25))
  return params.toString()
}

export const api = {
  login: (payload: Record<string, unknown>) =>
    post<AdminSession>('/api/v1/admin/auth/telegram', payload),

  me: () => request<AdminMe>('/api/v1/admin/me'),

  bookings: (filters: BookingFilters) =>
    request<BookingPage>(`/api/v1/admin/bookings?${toQuery(filters)}`),

  booking: (id: number) => request<BookingDetail>(`/api/v1/admin/bookings/${id}`),

  calendar: (year: number, month: number, venueId?: number) =>
    request<{ days: CalendarDay[] }>(
      `/api/v1/admin/calendar?year=${year}&month=${month}` +
        (venueId ? `&venue_id=${venueId}` : ''),
    ),

  stats: () => request<Stats>('/api/v1/admin/stats'),

  venues: () => request<Venue[]>('/api/v1/admin/venues'),

  updateVenue: (id: number, patch: Partial<Venue>) =>
    request<Venue>(`/api/v1/admin/venues/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),

  priceRules: (venueId: number) =>
    request<PriceRule[]>(`/api/v1/admin/venues/${venueId}/price-rules`),

  createPriceRule: (venueId: number, payload: Partial<PriceRule>) =>
    post<PriceRule>(`/api/v1/admin/venues/${venueId}/price-rules`, payload),

  deletePriceRule: (venueId: number, ruleId: number) =>
    request<void>(`/api/v1/admin/venues/${venueId}/price-rules/${ruleId}`, {
      method: 'DELETE',
    }),

  exportCsvUrl: () => `${BASE_URL}/api/v1/admin/export.csv`,

  confirm: (id: number) => post<BookingRow>(`/api/v1/admin/bookings/${id}/confirm`),
  decline: (id: number, reason: string | null) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/decline`, { reason }),
  approveDeposit: (id: number) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/deposit/approve`),
  rejectDeposit: (id: number, reason: string | null) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/deposit/reject`, { reason }),
  markInPerson: (id: number) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/deposit/in-person`),
  cancel: (id: number, reason: string) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/cancel`, { reason }),
  reschedule: (id: number, date: string, reason: string | null) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/reschedule`, { date, reason }),
  approveCancellation: (id: number, reason: string | null) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/cancellation/approve`, { reason }),
  rejectCancellation: (id: number, reason: string | null) =>
    post<BookingRow>(`/api/v1/admin/bookings/${id}/cancellation/reject`, { reason }),
  addNote: (id: number, text: string) =>
    post<BookingDetail>(`/api/v1/admin/bookings/${id}/notes`, { text }),
  sendClientMessage: (id: number, text: string) =>
    post<BookingDetail>(`/api/v1/admin/bookings/${id}/client-message`, { text }),
}
