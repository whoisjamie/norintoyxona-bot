import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api, mediaUrl } from '../api'
import type { BookingDetail } from '../api'
import {
  Button,
  Card,
  ErrorState,
  Field,
  PageTitle,
  Spinner,
  StatusBadge,
  formatDate,
  formatDateTime,
  formatMoney,
  inputClass,
} from '../ui'

export function BookingDetailScreen() {
  const { bookingId } = useParams()
  const id = Number(bookingId)
  const queryClient = useQueryClient()
  const [banner, setBanner] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null)

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['booking', id],
    queryFn: () => api.booking(id),
    enabled: Number.isFinite(id),
  })

  /** Every action shares this: run, refresh, and report the outcome honestly. */
  const act = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSuccess: () => {
      setBanner({ tone: 'ok', text: 'Bajarildi.' })
      queryClient.invalidateQueries({ queryKey: ['booking', id] })
      queryClient.invalidateQueries({ queryKey: ['bookings'] })
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (err) =>
      setBanner({ tone: 'bad', text: err instanceof Error ? err.message : 'Xatolik.' }),
  })

  if (isLoading) return <Spinner label="Yuklanmoqda..." />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />
  if (!data) return null

  const run = (fn: () => Promise<unknown>) => act.mutate(fn)

  return (
    <div>
      <PageTitle
        action={
          <Link to="/bookings" className="text-sm text-slate-500 hover:underline">
            ← Buyurtmalar
          </Link>
        }
      >
        #{data.id} · {data.client_name}
      </PageTitle>

      {banner && (
        <div
          className={`mb-4 rounded-lg px-4 py-3 text-sm ${
            banner.tone === 'ok'
              ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300'
              : 'bg-rose-50 text-rose-800 dark:bg-rose-950/40 dark:text-rose-300'
          }`}
        >
          {banner.text}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card className="p-4">
            <div className="mb-4 flex items-center justify-between gap-3">
              <StatusBadge status={data.status} label={data.status_label} />
              <span className="text-sm text-slate-500">{formatDate(data.date)}</span>
            </div>
            <dl className="grid gap-3 sm:grid-cols-2">
              <Detail label="To'yxona" value={data.venue_name} />
              <Detail label="Tadbir" value={data.event_type_name} />
              <Detail label="Telefon" value={data.client_phone} />
              <Detail label="Mehmonlar" value={data.guest_count?.toString()} />
              <Detail label="Yaratilgan" value={formatDateTime(data.created_at)} />
              <Detail label="Hold tugashi" value={formatDateTime(data.hold_expires_at)} />
              {data.rescheduled_from_date && (
                <Detail
                  label="Ko'chirilgan"
                  value={`${formatDate(data.rescheduled_from_date)} → ${formatDate(data.date)}`}
                />
              )}
              {data.cancellation_request_reason && (
                <Detail label="Bekor qilish sababi" value={data.cancellation_request_reason} />
              )}
            </dl>
          </Card>

          <DepositCard booking={data} />
          <Actions booking={data} run={run} busy={act.isPending} />
          <Notes booking={data} run={run} busy={act.isPending} />
        </div>

        <div className="space-y-6">
          <WaitlistPanel booking={data} />
          <Timeline booking={data} />
          <AuditLog booking={data} />
        </div>
      </div>
    </div>
  )
}

function Detail({ label, value }: { label: string; value?: string | null }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm">{value || '—'}</dd>
    </div>
  )
}

function DepositCard({ booking }: { booking: BookingDetail }) {
  if (booking.deposit_status === 'NOT_REQUESTED' && !booking.deposit_proof_url) return null

  return (
    <Card className="p-4">
      <h2 className="mb-3 font-medium">Depozit</h2>
      <dl className="grid gap-3 sm:grid-cols-2">
        <Detail label="Holat" value={booking.deposit_status} />
        <Detail label="Usul" value={booking.deposit_method} />
        <Detail label="So'ralgan" value={formatMoney(booking.deposit_amount)} />
        <Detail label="To'langan" value={formatMoney(booking.deposit_paid_amount)} />
        <Detail label="Muddat" value={formatDateTime(booking.deposit_deadline_at)} />
        {booking.deposit_rejection_reason && (
          <Detail label="Rad sababi" value={booking.deposit_rejection_reason} />
        )}
      </dl>

      {booking.deposit_proof_url && (
        <a
          href={mediaUrl(booking.deposit_proof_url)}
          target="_blank"
          rel="noreferrer"
          className="mt-4 block"
        >
          <img
            src={mediaUrl(booking.deposit_proof_url)}
            alt="Depozit cheki"
            className="max-h-72 rounded-lg border border-slate-200 object-contain dark:border-slate-800"
          />
        </a>
      )}
    </Card>
  )
}

function Actions({
  booking,
  run,
  busy,
}: {
  booking: BookingDetail
  run: (fn: () => Promise<unknown>) => void
  busy: boolean
}) {
  const [reason, setReason] = useState('')
  const [newDate, setNewDate] = useState('')
  const id = booking.id
  const s = booking.status

  // Which actions are legal follows BookingService's own transition rules.
  const canConfirm = s === 'HELD' || s === 'DEPOSIT_SUBMITTED'
  const canDecline = !['BOOKED', 'CANCELLATION_REQUESTED', 'CANCELLED', 'EXPIRED', 'DECLINED'].includes(s)
  const canReviewDeposit = s === 'DEPOSIT_SUBMITTED'
  const canMarkInPerson = ['HELD', 'DEPOSIT_PENDING', 'DEPOSIT_SUBMITTED'].includes(s)
  const canCancel = !['DECLINED', 'CANCELLED', 'EXPIRED'].includes(s)
  const canReschedule = !['DECLINED', 'CANCELLED', 'EXPIRED'].includes(s)
  const isCancellationRequest = s === 'CANCELLATION_REQUESTED'

  return (
    <Card className="p-4">
      <h2 className="mb-3 font-medium">Amallar</h2>

      <Field label="Sabab / izoh (ba'zi amallar uchun majburiy)">
        <input
          className={inputClass}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Masalan: mijoz rejasini o'zgartirdi"
        />
      </Field>

      <div className="mt-3 flex flex-wrap gap-2">
        {isCancellationRequest && (
          <>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() => run(() => api.approveCancellation(id, reason || null))}
            >
              Bekor qilishni tasdiqlash
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => run(() => api.rejectCancellation(id, reason || null))}
            >
              Saqlab qolish
            </Button>
          </>
        )}

        {canConfirm && (
          <Button variant="success" disabled={busy} onClick={() => run(() => api.confirm(id))}>
            Tasdiqlash (depozit so'rash)
          </Button>
        )}
        {canReviewDeposit && (
          <>
            <Button
              variant="success"
              disabled={busy}
              onClick={() => run(() => api.approveDeposit(id))}
            >
              Depozitni qabul qilish
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => run(() => api.rejectDeposit(id, reason || null))}
            >
              Depozitni rad etish
            </Button>
          </>
        )}
        {canMarkInPerson && (
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() => run(() => api.markInPerson(id))}
          >
            Naqd qabul qilindi
          </Button>
        )}
        {canDecline && (
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() => run(() => api.decline(id, reason || null))}
          >
            Rad etish
          </Button>
        )}
        {canCancel && !isCancellationRequest && (
          <Button
            variant="danger"
            // The API requires a reason, so do not let the click fail server-side.
            disabled={busy || !reason.trim()}
            onClick={() => run(() => api.cancel(id, reason))}
          >
            Bekor qilish
          </Button>
        )}
      </div>

      {canReschedule && (
        <div className="mt-4 flex flex-wrap items-end gap-2 border-t border-slate-200 pt-4 dark:border-slate-800">
          <div className="w-44">
            <Field label="Yangi sana">
              <input
                type="date"
                className={inputClass}
                value={newDate}
                onChange={(e) => setNewDate(e.target.value)}
              />
            </Field>
          </div>
          <Button
            variant="secondary"
            disabled={busy || !newDate}
            onClick={() => run(() => api.reschedule(id, newDate, reason || null))}
          >
            Sanani ko'chirish
          </Button>
        </div>
      )}
    </Card>
  )
}

function Notes({
  booking,
  run,
  busy,
}: {
  booking: BookingDetail
  run: (fn: () => Promise<unknown>) => void
  busy: boolean
}) {
  const [text, setText] = useState('')

  return (
    <Card className="p-4">
      <h2 className="mb-3 font-medium">Izohlar</h2>

      <textarea
        className={`${inputClass} resize-none`}
        rows={3}
        value={text}
        onChange={(e) => setText(e.target.value.slice(0, 1500))}
        placeholder="Izoh matni"
      />
      <div className="mt-2 flex flex-wrap gap-2">
        <Button
          variant="secondary"
          size="sm"
          disabled={busy || text.trim().length < 2}
          onClick={() => {
            run(() => api.addNote(booking.id, text.trim()))
            setText('')
          }}
        >
          Ichki izoh
        </Button>
        <Button
          size="sm"
          disabled={busy || text.trim().length < 2}
          onClick={() => {
            run(() => api.sendClientMessage(booking.id, text.trim()))
            setText('')
          }}
        >
          Mijozga yuborish
        </Button>
      </div>

      <ul className="mt-4 space-y-2">
        {booking.notes.map((note) => (
          <li
            key={note.id}
            className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800"
          >
            <div className="mb-1 flex items-center gap-2 text-xs text-slate-500">
              <span
                className={
                  note.visible_to_client
                    ? 'rounded bg-sky-100 px-1.5 py-0.5 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300'
                    : 'rounded bg-slate-100 px-1.5 py-0.5 dark:bg-slate-800'
                }
              >
                {note.visible_to_client ? 'Mijozga ko‘rinadi' : 'Ichki'}
              </span>
              {formatDateTime(note.created_at)}
            </div>
            {note.text}
          </li>
        ))}
        {!booking.notes.length && <li className="text-sm text-slate-500">Izohlar yo'q.</li>}
      </ul>
    </Card>
  )
}

function Timeline({ booking }: { booking: BookingDetail }) {
  return (
    <Card className="p-4">
      <h2 className="mb-3 font-medium">Tarix</h2>
      <ol className="space-y-3">
        {booking.history.map((h) => (
          <li key={h.id} className="border-l-2 border-slate-200 pl-3 dark:border-slate-800">
            <p className="text-sm font-medium">{h.action}</p>
            <p className="text-xs text-slate-500">
              {h.from_status ? `${h.from_status} → ` : ''}
              {h.to_status} · {h.actor_type}
            </p>
            {h.note && <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">{h.note}</p>}
            <p className="text-xs text-slate-400">{formatDateTime(h.created_at)}</p>
          </li>
        ))}
        {!booking.history.length && <li className="text-sm text-slate-500">Tarix yo'q.</li>}
      </ol>
    </Card>
  )
}

function AuditLog({ booking }: { booking: BookingDetail }) {
  if (!booking.audit_log.length) return null
  return (
    <Card className="p-4">
      <h2 className="mb-3 font-medium">Admin amallari</h2>
      <ol className="space-y-2">
        {booking.audit_log.map((entry) => (
          <li key={entry.id} className="text-xs">
            <span className="font-medium">{entry.action}</span>
            <span className="text-slate-500"> · admin {entry.admin_telegram_id}</span>
            <div className="text-slate-400">{formatDateTime(entry.created_at)}</div>
          </li>
        ))}
      </ol>
    </Card>
  )
}

/** Clients waiting on this date — the follow-up list if this booking falls through. */
function WaitlistPanel({ booking }: { booking: BookingDetail }) {
  if (!booking.waitlist.length) return null

  return (
    <Card className="border-amber-300 p-4 dark:border-amber-700">
      <h2 className="mb-1 font-medium">🔔 Navbatda: {booking.waitlist.length}</h2>
      <p className="mb-3 text-xs text-slate-500">
        Bu buyurtma bekor bo'lsa, ushbu mijozlarga avtomatik xabar boradi.
      </p>
      <ol className="space-y-2">
        {booking.waitlist.map((watcher, index) => (
          <li key={watcher.id} className="text-sm">
            <span className="text-slate-400">{index + 1}.</span>{' '}
            <span className="font-medium">{watcher.client_name || '—'}</span>
            {watcher.client_phone && (
              <a
                href={`tel:${watcher.client_phone}`}
                className="ml-2 text-slate-600 underline-offset-2 hover:underline dark:text-slate-400"
              >
                {watcher.client_phone}
              </a>
            )}
            <div className="text-xs text-slate-400">
              {formatDateTime(watcher.created_at)}
              {watcher.notified_at ? ' · xabar berilgan' : ''}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  )
}
