import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Card, ErrorState, PageTitle, Spinner, StatusBadge, STATUS_LABELS, formatDate } from '../ui'

/** Statuses that mean somebody is waiting on the venue to act. */
const ACTION_STATUSES = ['HELD', 'DEPOSIT_SUBMITTED', 'CANCELLATION_REQUESTED']

export function DashboardScreen() {
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats })
  const queue = useQuery({
    queryKey: ['bookings', 'queue'],
    queryFn: () => api.bookings({ status: ACTION_STATUSES, page_size: 10 }),
  })

  if (stats.isLoading) return <Spinner label="Yuklanmoqda..." />
  if (stats.error) {
    return <ErrorState message={(stats.error as Error).message} onRetry={stats.refetch} />
  }

  const data = stats.data!

  return (
    <div>
      <PageTitle>Boshqaruv paneli</PageTitle>

      <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="E'tibor talab qiladi" value={data.needs_action} highlight />
        <Stat label="30 kun ichida" value={data.upcoming_30_days} />
        <Stat label="Tasdiqlangan" value={data.by_status.BOOKED ?? 0} />
        <Stat label="Jami" value={Object.values(data.by_status).reduce((a, b) => a + b, 0)} />
      </div>

      <h2 className="mb-3 text-lg font-medium">Navbat</h2>
      {queue.isLoading ? (
        <Spinner />
      ) : queue.data?.items.length ? (
        <Card>
          <ul className="divide-y divide-slate-200 dark:divide-slate-800">
            {queue.data.items.map((b) => (
              <li key={b.id}>
                <Link
                  to={`/bookings/${b.id}`}
                  className="flex items-center justify-between gap-4 px-4 py-3 transition hover:bg-slate-50 dark:hover:bg-slate-800"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium">{b.client_name}</p>
                    <p className="text-sm text-slate-500">
                      {b.venue_name} · {formatDate(b.date)}
                    </p>
                  </div>
                  <StatusBadge status={b.status} label={b.status_label} />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      ) : (
        <Card className="p-8 text-center text-sm text-slate-500">
          Hozircha e'tibor talab qiladigan buyurtma yo'q.
        </Card>
      )}

      <h2 className="mb-3 mt-8 text-lg font-medium">Holatlar bo'yicha</h2>
      <Card className="p-4">
        <div className="flex flex-wrap gap-2">
          {Object.entries(data.by_status).map(([status, count]) => (
            <span key={status} className="flex items-center gap-1.5">
              <StatusBadge status={status} label={`${STATUS_LABELS[status] ?? status}: ${count}`} />
            </span>
          ))}
        </div>
      </Card>
    </div>
  )
}

function Stat({ label, value, highlight }: { label: string; value: number; highlight?: boolean }) {
  return (
    <Card className={`p-4 ${highlight && value > 0 ? 'border-amber-400 dark:border-amber-600' : ''}`}>
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-3xl font-semibold">{value}</p>
    </Card>
  )
}
