import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Button, Card, ErrorState, Row, Section, Spinner, StatusBadge } from '../components/ui'
import { useBackButton } from '../hooks'
import { formatDate, formatMoney, t } from '../i18n'
import { alert, confirm, haptic } from '../telegram'
import type { BookingDetail } from '../types'

export function BookingDetailScreen() {
  const { bookingId } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const id = Number(bookingId)
  const justCreated = params.get('created') === '1'

  useBackButton(() => navigate('/bookings', { replace: true }))

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['booking', id],
    queryFn: () => api.booking(id),
    enabled: Number.isFinite(id),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['booking', id] })
    queryClient.invalidateQueries({ queryKey: ['bookings'] })
  }

  if (isLoading) return <Spinner label={t('loading')} />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />
  if (!data) return null

  return (
    <div className="px-3 pb-10">
      {justCreated && (
        <div className="mt-4 rounded-2xl bg-green-500/15 px-4 py-3 text-[15px] text-green-700 dark:text-green-400">
          ✅ {t('bookingCreated')}
        </div>
      )}

      <div className="px-1 py-4">
        <StatusBadge status={data.status} label={data.status_label} />
        <h1 className="mt-2 text-2xl font-semibold leading-tight">{data.venue_name}</h1>
        <p className="mt-0.5 text-tg-hint">{formatDate(data.date)}</p>
      </div>

      <Deadline booking={data} />

      <Section>
        <Card>
          {data.event_type_name && <Row label={t('eventType')} value={data.event_type_name} />}
          {data.guest_count && (
            <Row label={t('guestCount')} value={`${data.guest_count} ${t('people')}`} />
          )}
          {data.rescheduled_from_date && (
            <Row
              label={t('date')}
              value={`${formatDate(data.rescheduled_from_date)} → ${formatDate(data.date)}`}
            />
          )}
        </Card>
      </Section>

      {data.status === 'DEPOSIT_PENDING' && data.venue && <DepositInfo booking={data} />}

      {data.deposit_rejection_reason && (
        <Section>
          <div className="rounded-2xl bg-tg-destructive/10 px-4 py-3 text-sm text-tg-destructive">
            {data.deposit_rejection_reason}
          </div>
        </Section>
      )}

      {/*
        The service permits a deposit from HELD too, but the client has no card
        number until the admin requests one — offering upload before then just
        confuses. Gate on both: the API's permission and the right moment.
      */}
      {data.can_submit_deposit && data.status === 'DEPOSIT_PENDING' && (
        <DepositActions booking={data} onDone={invalidate} />
      )}

      {data.messages.length > 0 && (
        <Section title={t('messages')}>
          <Card>
            {data.messages.map((message) => (
              <div
                key={message.id}
                className="border-b border-tg-separator px-4 py-3 last:border-b-0"
              >
                <p className="text-[15px] leading-relaxed">{message.text}</p>
                {message.created_at && (
                  <p className="mt-1 text-xs text-tg-hint">
                    {new Date(message.created_at).toLocaleString()}
                  </p>
                )}
              </div>
            ))}
          </Card>
        </Section>
      )}

      {data.can_request_cancellation && (
        <CancellationAction booking={data} onDone={invalidate} />
      )}
    </div>
  )
}

/** Live countdown to the deposit deadline. */
function Deadline({ booking }: { booking: BookingDetail }) {
  const target = booking.deposit_deadline_at ?? booking.hold_expires_at
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!target) return
    const timer = setInterval(() => setNow(Date.now()), 60_000)
    return () => clearInterval(timer)
  }, [target])

  if (!target) return null

  const remaining = new Date(target).getTime() - now
  if (remaining <= 0) {
    return (
      <div className="mb-4 rounded-2xl bg-tg-destructive/10 px-4 py-3 text-sm text-tg-destructive">
        ⏳ {t('expired')}
      </div>
    )
  }

  const hours = Math.floor(remaining / 3_600_000)
  const minutes = Math.floor((remaining % 3_600_000) / 60_000)
  const urgent = hours < 3

  return (
    <div
      className={`mb-4 rounded-2xl px-4 py-3 text-sm ${
        urgent
          ? 'bg-tg-destructive/10 text-tg-destructive'
          : 'bg-amber-500/15 text-amber-700 dark:text-amber-400'
      }`}
    >
      ⏳ {t('expiresIn')}: {hours} {t('hours')} {minutes} {t('minutes')}
    </div>
  )
}

function DepositInfo({ booking }: { booking: BookingDetail }) {
  const venue = booking.venue!
  const amount = booking.deposit_amount ?? venue.recommended_deposit_amount

  return (
    <Section title={t('deposit')}>
      <Card>
        {amount && <Row label={t('depositAmount')} value={formatMoney(amount)} />}
        {venue.deposit_card_number && (
          <Row
            label={t('depositCard')}
            value={venue.deposit_card_number}
            action={<CopyButton text={venue.deposit_card_number} />}
          />
        )}
        {venue.deposit_receiver_name && (
          <Row label={t('depositReceiver')} value={venue.deposit_receiver_name} />
        )}
      </Card>
    </Section>
  )
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text.replace(/\s/g, ''))
      haptic.success()
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      alert(text)
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      className="shrink-0 rounded-lg bg-tg-secondary-bg px-2 py-1 text-xs text-tg-link"
    >
      {copied ? t('copied') : t('copy')}
    </button>
  )
}

function DepositActions({
  booking,
  onDone,
}: {
  booking: BookingDetail
  onDone: () => void
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [paidAmount, setPaidAmount] = useState('')

  const upload = useMutation({
    mutationFn: () => api.submitDepositProof(booking.id, file!, Number(paidAmount)),
    onSuccess: () => {
      haptic.success()
      setFile(null)
      setPaidAmount('')
      onDone()
    },
    onError: (err) => {
      haptic.error()
      alert(err instanceof Error ? err.message : t('somethingWentWrong'))
    },
  })

  const inPerson = useMutation({
    mutationFn: () => api.declareInPersonDeposit(booking.id),
    onSuccess: () => {
      haptic.success()
      onDone()
    },
    onError: (err) => {
      haptic.error()
      alert(err instanceof Error ? err.message : t('somethingWentWrong'))
    },
  })

  const canSend = file !== null && Number(paidAmount) > 0 && !upload.isPending

  return (
    <Section>
      <div className="flex flex-col gap-3 px-1">
        <input
          ref={fileRef}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          hidden
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />

        <label className="block">
          <span className="mb-1 block text-sm text-tg-hint">{t('paidAmount')}</span>
          <input
            type="number"
            inputMode="numeric"
            value={paidAmount}
            onChange={(e) => setPaidAmount(e.target.value.replace(/\D/g, ''))}
            placeholder="1000000"
            className="w-full rounded-xl bg-tg-secondary-bg px-4 py-3 text-[15px] outline-none"
          />
        </label>

        <Button variant="secondary" full onClick={() => fileRef.current?.click()}>
          📷 {file ? file.name : t('chooseFile')}
        </Button>

        <Button full disabled={!canSend} onClick={() => upload.mutate()}>
          {upload.isPending ? t('loading') : t('sendReceipt')}
        </Button>

        <Button
          variant="secondary"
          full
          disabled={inPerson.isPending}
          onClick={async () => {
            if (await confirm(t('payInPerson') + '?')) inPerson.mutate()
          }}
        >
          🤝 {t('payInPerson')}
        </Button>
      </div>
    </Section>
  )
}

function CancellationAction({
  booking,
  onDone,
}: {
  booking: BookingDetail
  onDone: () => void
}) {
  const [reason, setReason] = useState('')
  const [open, setOpen] = useState(false)

  const mutation = useMutation({
    mutationFn: () => api.requestCancellation(booking.id, reason.trim() || null),
    onSuccess: () => {
      haptic.success()
      setOpen(false)
      onDone()
    },
    onError: (err) => {
      haptic.error()
      alert(err instanceof Error ? err.message : t('somethingWentWrong'))
    },
  })

  if (!open) {
    return (
      <Section>
        <div className="px-1">
          <Button variant="destructive" full onClick={() => setOpen(true)}>
            {t('requestCancellation')}
          </Button>
        </div>
      </Section>
    )
  }

  return (
    <Section>
      <div className="flex flex-col gap-3 px-1">
        <textarea
          value={reason}
          onChange={(e) => setReason(e.target.value.slice(0, 500))}
          placeholder={t('cancellationReason')}
          rows={3}
          className="w-full resize-none rounded-xl bg-tg-secondary-bg px-4 py-3 text-[15px] outline-none"
        />
        <div className="flex gap-2">
          <Button variant="secondary" full onClick={() => setOpen(false)}>
            {t('back')}
          </Button>
          <Button
            variant="destructive"
            full
            disabled={mutation.isPending}
            onClick={async () => {
              if (await confirm(t('confirmCancellation'))) mutation.mutate()
            }}
          >
            {mutation.isPending ? t('loading') : t('confirm')}
          </Button>
        </div>
      </div>
    </Section>
  )
}
