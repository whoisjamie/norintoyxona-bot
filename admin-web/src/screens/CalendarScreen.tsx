import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import {
  Button,
  Card,
  ErrorState,
  PageTitle,
  Spinner,
  inputClass,
  monthName,
  statusTone,
  WEEKDAYS_UZ,
} from '../ui'

/** Monday-first offset for the 1st, matching the bot's calendar. */
const leadingBlanks = (year: number, month: number) =>
  (new Date(year, month, 1).getDay() + 6) % 7

export function CalendarScreen() {
  const navigate = useNavigate()
  const today = new Date()
  const [cursor, setCursor] = useState({ year: today.getFullYear(), month: today.getMonth() })
  const [venueId, setVenueId] = useState<number | undefined>()

  const venues = useQuery({ queryKey: ['venues'], queryFn: api.venues })
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['calendar', cursor.year, cursor.month, venueId],
    queryFn: () => api.calendar(cursor.year, cursor.month + 1, venueId),
  })

  const step = (delta: number) => {
    const next = new Date(cursor.year, cursor.month + delta, 1)
    setCursor({ year: next.getFullYear(), month: next.getMonth() })
  }

  const byDate = new Map<string, typeof data extends undefined ? never : any[]>()
  data?.days.forEach((day) => {
    const list = byDate.get(day.date) ?? []
    list.push(day)
    byDate.set(day.date, list)
  })

  const daysInMonth = new Date(cursor.year, cursor.month + 1, 0).getDate()
  const blanks = leadingBlanks(cursor.year, cursor.month)

  return (
    <div>
      <PageTitle
        action={
          <select
            className={`${inputClass} w-auto`}
            value={venueId ?? ''}
            onChange={(e) => setVenueId(e.target.value ? Number(e.target.value) : undefined)}
          >
            <option value="">Barcha to'yxonalar</option>
            {venues.data?.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        }
      >
        Kalendar
      </PageTitle>

      <Card className="p-4">
        <div className="mb-4 flex items-center justify-between">
          <Button variant="secondary" size="sm" onClick={() => step(-1)}>
            ‹
          </Button>
          <h2 className="text-lg font-medium">
            {monthName(cursor.month)} {cursor.year}
          </h2>
          <Button variant="secondary" size="sm" onClick={() => step(1)}>
            ›
          </Button>
        </div>

        {isLoading ? (
          <Spinner />
        ) : error ? (
          <ErrorState message={(error as Error).message} onRetry={refetch} />
        ) : (
          <>
            <div className="grid grid-cols-7 gap-1 text-center text-xs text-slate-500">
              {WEEKDAYS_UZ.map((w) => (
                <div key={w} className="py-1">
                  {w}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1">
              {Array.from({ length: blanks }, (_, i) => <div key={`b${i}`} />)}
              {Array.from({ length: daysInMonth }, (_, i) => {
                const day = i + 1
                const iso = `${cursor.year}-${String(cursor.month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
                const entries = byDate.get(iso) ?? []
                return (
                  <div
                    key={iso}
                    className="min-h-24 rounded-lg border border-slate-200 p-1.5 dark:border-slate-800"
                  >
                    <div className="mb-1 text-xs text-slate-500">{day}</div>
                    <div className="space-y-1">
                      {entries.map((e: any) => (
                        <button
                          key={e.booking_id}
                          type="button"
                          onClick={() => navigate(`/bookings/${e.booking_id}`)}
                          title={
                            `${e.client_name ?? ''} · ${e.status_label}` +
                            (e.waiting_count ? ` · ${e.waiting_count} navbatda` : '')
                          }
                          className={`block w-full truncate rounded px-1.5 py-1 text-left text-xs ${statusTone(e.status)}`}
                        >
                          {e.client_name ?? e.status_label}
                          {/* Demand signal: how many others want this date. */}
                          {e.waiting_count > 0 && (
                            <span className="ml-1 font-medium">🔔{e.waiting_count}</span>
                          )}
                        </button>
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
          </>
        )}
      </Card>
    </div>
  )
}
