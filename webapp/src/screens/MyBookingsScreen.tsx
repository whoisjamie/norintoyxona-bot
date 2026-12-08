import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Button, Card, EmptyState, ErrorState, Spinner, StatusBadge } from '../components/ui'
import { formatDate, t } from '../i18n'
import { confirm, haptic } from '../telegram'
import type { WaitlistEntry } from '../types'

export function MyBookingsScreen() {
  const navigate = useNavigate()
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['bookings'],
    queryFn: api.bookings,
  })
  const { data: waitlist } = useQuery({
    queryKey: ['waitlist'],
    queryFn: api.waitlist,
  })

  if (isLoading) return <Spinner label={t('loading')} />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />

  if (!data?.length && !waitlist?.length) {
    return (
      <EmptyState
        icon="📅"
        title={t('noBookings')}
        hint={t('noBookingsHint')}
        action={
          <Button variant="secondary" onClick={() => navigate('/')}>
            {t('venues')}
          </Button>
        }
      />
    )
  }

  return (
    <div className="px-3 pb-6">
      <h1 className="px-1 py-4 text-2xl font-semibold">{t('myBookings')}</h1>
      <div className="flex flex-col gap-3">
        {(data ?? []).map((booking) => (
          <Card key={booking.id} onClick={() => navigate(`/bookings/${booking.id}`)}>
            <div className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate font-medium">{booking.venue_name}</p>
                  <p className="mt-0.5 text-sm text-tg-hint">
                    {formatDate(booking.date)}
                  </p>
                </div>
                <StatusBadge status={booking.status} label={booking.status_label} />
              </div>
              {booking.event_type_name && (
                <p className="mt-2 text-sm text-tg-hint">
                  {booking.event_type_name}
                  {booking.guest_count ? ` · ${booking.guest_count} ${t('people')}` : ''}
                </p>
              )}
            </div>
          </Card>
        ))}
      </div>

      {!!waitlist?.length && (
        <>
          <h2 className="px-1 pb-2 pt-6 text-lg font-semibold">🔔 {t('waitlist')}</h2>
          <p className="px-1 pb-3 text-sm text-tg-hint">{t('waitlistExplain')}</p>
          <div className="flex flex-col gap-3">
            {waitlist.map((entry) => (
              <WaitlistCard key={entry.id} entry={entry} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function WaitlistCard({ entry }: { entry: WaitlistEntry }) {
  const queryClient = useQueryClient()

  const leave = useMutation({
    mutationFn: () => api.leaveWaitlist(entry.id),
    onSuccess: () => {
      haptic.success()
      queryClient.invalidateQueries({ queryKey: ['waitlist'] })
    },
  })

  // NOTIFIED means the date opened up — the whole point of the feature.
  const freed = Boolean(entry.notified_at)

  return (
    <Card>
      <div className="p-4">
        {/* Badge above the name: the "freed" label is long enough to squeeze
            a venue name into an ellipsis when placed beside it. */}
        <span
          className={`inline-block whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ${
            freed
              ? 'bg-green-500/15 text-green-600 dark:text-green-400'
              : 'bg-tg-secondary-bg text-tg-hint'
          }`}
        >
          {freed ? t('waitlistFreedNow') : t('waitingForDate')}
        </span>
        <p className="mt-2 font-medium">{entry.venue_name}</p>
        <p className="mt-0.5 text-sm text-tg-hint">{formatDate(entry.date)}</p>
        <div className="mt-3">
          <Button
            variant="secondary"
            disabled={leave.isPending}
            onClick={async () => {
              if (await confirm(`${t('leaveWaitlist')}?`)) leave.mutate()
            }}
          >
            {t('leaveWaitlist')}
          </Button>
        </div>
      </div>
    </Card>
  )
}
