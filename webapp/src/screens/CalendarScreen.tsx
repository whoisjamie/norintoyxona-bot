import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { ApiError, api } from '../api'
import { Calendar } from '../components/Calendar'
import { Button, ErrorState, Spinner } from '../components/ui'
import { useBackButton, useMainButton } from '../hooks'
import { formatDate, t } from '../i18n'
import { alert, haptic } from '../telegram'

/** Fetch a wide window so month paging is instant and cached. */
const WINDOW_MONTHS = 12

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

export function CalendarScreen() {
  const { venueId } = useParams()
  const navigate = useNavigate()
  const id = Number(venueId)

  const today = new Date()
  const [cursor, setCursor] = useState({
    year: today.getFullYear(),
    month: today.getMonth(),
  })
  const [selected, setSelected] = useState<string | null>(null)
  //ISO date the user tapped that turned out to be taken — drives the sheet.
  const [waitlistTarget, setWaitlistTarget] = useState<string | null>(null)
  const queryClient = useQueryClient()

  useBackButton(() => navigate(`/venues/${id}`))

  const rangeStart = iso(new Date(today.getFullYear(), today.getMonth(), 1))
  const rangeEnd = iso(
    new Date(today.getFullYear(), today.getMonth() + WINDOW_MONTHS, 0),
  )

  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['availability', id, rangeStart, rangeEnd],
    queryFn: () => api.availability(id, rangeStart, rangeEnd),
    enabled: Number.isFinite(id),
    // A date can be taken by someone else at any moment.
    staleTime: 30_000,
  })

  const { data: waitlist } = useQuery({
    queryKey: ['waitlist'],
    queryFn: api.waitlist,
  })
  const waitlistedDates = new Set(
    (waitlist ?? []).filter((w) => w.venue_id === id).map((w) => w.date),
  )

  const joinWaitlist = useMutation({
    mutationFn: (date: string) => api.joinWaitlist({ venue_id: id, date }),
    onSuccess: () => {
      haptic.success()
      setWaitlistTarget(null)
      queryClient.invalidateQueries({ queryKey: ['waitlist'] })
      alert(t('joinedWaitlist'))
    },
    onError: (err) => {
      haptic.error()
      setWaitlistTarget(null)
      if (err instanceof ApiError && err.status === 409) {
        // It freed up between rendering and tapping — send them to book it.
        queryClient.invalidateQueries({ queryKey: ['availability', id] })
      }
      alert(err instanceof Error ? err.message : t('somethingWentWrong'))
    },
  })

  useMainButton({
    text: selected ? `${formatDate(selected)} — ${t('continue')}` : t('chooseDate'),
    enabled: Boolean(selected),
    onClick: () => {
      if (selected) navigate(`/venues/${id}/book?date=${selected}`)
    },
  })

  if (isLoading) return <Spinner label={t('loading')} />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />

  const atCurrentMonth =
    cursor.year === today.getFullYear() && cursor.month === today.getMonth()

  const step = (delta: number) => {
    const next = new Date(cursor.year, cursor.month + delta, 1)
    setCursor({ year: next.getFullYear(), month: next.getMonth() })
  }

  return (
    <div className="px-3 pb-28">
      <h1 className="px-1 py-4 text-2xl font-semibold">{t('chooseDate')}</h1>

      <Calendar
        year={cursor.year}
        month={cursor.month}
        availability={data}
        selected={selected}
        waitlistedDates={waitlistedDates}
        loading={isFetching}
        canGoBack={!atCurrentMonth}
        onPrevMonth={() => step(-1)}
        onNextMonth={() => step(1)}
        onSelect={setSelected}
        onSelectBooked={(iso) => {
          // Already waiting on it — nothing more to offer.
          if (waitlistedDates.has(iso)) {
            alert(t('onWaitlist'))
            return
          }
          setWaitlistTarget(iso)
        }}
      />

      {waitlistTarget && (
        <WaitlistSheet
          date={waitlistTarget}
          busy={joinWaitlist.isPending}
          onJoin={() => joinWaitlist.mutate(waitlistTarget)}
          onClose={() => setWaitlistTarget(null)}
        />
      )}

      {selected && (
        <div className="fixed inset-x-0 bottom-0 safe-bottom bg-tg-bg px-4 pt-3">
          <button
            type="button"
            onClick={() => navigate(`/venues/${id}/book?date=${selected}`)}
            className="w-full rounded-xl bg-tg-button px-5 py-3 font-medium text-tg-button-text"
          >
            {formatDate(selected)} — {t('continue')}
          </button>
        </div>
      )}
    </div>
  )
}

/** Bottom sheet offering the waitlist for a date that is already taken. */
function WaitlistSheet({
  date,
  busy,
  onJoin,
  onClose,
}: {
  date: string
  busy: boolean
  onJoin: () => void
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-20 flex items-end" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative w-full rounded-t-2xl bg-tg-section-bg p-5 safe-bottom">
        <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-tg-hint/30" />
        <h2 className="text-lg font-semibold">
          {t('dateTakenTitle')} — {formatDate(date)}
        </h2>
        <p className="mt-2 text-[15px] leading-relaxed text-tg-hint">
          {t('waitlistExplain')}
        </p>
        <div className="mt-5 flex flex-col gap-2">
          <Button full disabled={busy} onClick={onJoin}>
            🔔 {busy ? t('loading') : t('joinWaitlist')}
          </Button>
          <Button variant="secondary" full onClick={onClose}>
            {t('back')}
          </Button>
        </div>
      </div>
    </div>
  )
}
