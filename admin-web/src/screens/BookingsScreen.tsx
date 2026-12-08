import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { BookingFilters } from '../api'
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  PageTitle,
  Spinner,
  StatusBadge,
  STATUS_LABELS,
  formatDate,
  inputClass,
} from '../ui'

const ALL_STATUSES = Object.keys(STATUS_LABELS)

export function BookingsScreen() {
  const [filters, setFilters] = useState<BookingFilters>({ page: 1, page_size: 25 })
  const [search, setSearch] = useState('')

  const venues = useQuery({ queryKey: ['venues'], queryFn: api.venues })
  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['bookings', filters],
    queryFn: () => api.bookings(filters),
    // Keeps the table on screen while a new page loads instead of flashing.
    placeholderData: keepPreviousData,
  })

  const patch = (next: Partial<BookingFilters>) =>
    setFilters((f) => ({ ...f, ...next, page: next.page ?? 1 }))

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  return (
    <div>
      <PageTitle>Buyurtmalar</PageTitle>

      <Card className="mb-4 p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              patch({ q: search.trim() || undefined })
            }}
          >
            <input
              className={inputClass}
              placeholder="Ism yoki telefon"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>

          <select
            className={inputClass}
            value={filters.status?.[0] ?? ''}
            onChange={(e) => patch({ status: e.target.value ? [e.target.value] : undefined })}
          >
            <option value="">Barcha holatlar</option>
            {ALL_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </select>

          <select
            className={inputClass}
            value={filters.venue_id ?? ''}
            onChange={(e) => patch({ venue_id: e.target.value ? Number(e.target.value) : undefined })}
          >
            <option value="">Barcha to'yxonalar</option>
            {venues.data?.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>

          <div className="flex gap-2">
            <input
              type="date"
              className={inputClass}
              value={filters.from ?? ''}
              onChange={(e) => patch({ from: e.target.value || undefined })}
            />
            <input
              type="date"
              className={inputClass}
              value={filters.to ?? ''}
              onChange={(e) => patch({ to: e.target.value || undefined })}
            />
          </div>
        </div>
      </Card>

      {isLoading ? (
        <Spinner />
      ) : error ? (
        <ErrorState message={(error as Error).message} onRetry={refetch} />
      ) : !data?.items.length ? (
        <EmptyState title="Buyurtma topilmadi" hint="Filtrlarni o'zgartirib ko'ring" />
      ) : (
        <Card className={isFetching ? 'opacity-60 transition' : 'transition'}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-slate-200 text-left text-slate-500 dark:border-slate-800">
                <tr>
                  <Th>Sana</Th>
                  <Th>Mijoz</Th>
                  <Th>To'yxona</Th>
                  <Th>Tadbir</Th>
                  <Th>Holat</Th>
                  <Th />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.items.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <Td>{formatDate(b.date)}</Td>
                    <Td>
                      <div className="font-medium">{b.client_name}</div>
                      <div className="text-xs text-slate-500">{b.client_phone}</div>
                    </Td>
                    <Td>{b.venue_name}</Td>
                    <Td>
                      {b.event_type_name}
                      {b.guest_count ? ` · ${b.guest_count}` : ''}
                    </Td>
                    <Td>
                      <StatusBadge status={b.status} label={b.status_label} />
                    </Td>
                    <Td>
                      <Link
                        to={`/bookings/${b.id}`}
                        className="font-medium text-slate-700 underline-offset-2 hover:underline dark:text-slate-300"
                      >
                        Ochish
                      </Link>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-sm dark:border-slate-800">
            <span className="text-slate-500">
              Jami: {data.total} · {data.page}/{totalPages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={data.page <= 1}
                onClick={() => patch({ page: data.page - 1 })}
              >
                Oldingi
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={data.page >= totalPages}
                onClick={() => patch({ page: data.page + 1 })}
              >
                Keyingi
              </Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}

const Th = ({ children }: { children?: React.ReactNode }) => (
  <th className="px-4 py-3 font-medium">{children}</th>
)
const Td = ({ children }: { children?: React.ReactNode }) => (
  <td className="px-4 py-3 align-top">{children}</td>
)
