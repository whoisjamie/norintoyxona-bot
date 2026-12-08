import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, api } from '../api'
import { Card, ErrorState, Row, Section, Spinner } from '../components/ui'
import { useBackButton, useMainButton } from '../hooks'
import { formatDate, formatMoney, t } from '../i18n'
import { alert, haptic } from '../telegram'

const GUEST_PRESETS = [100, 150, 250, 350, 450]

/** Mirrors the bot's validation so both surfaces accept exactly the same input. */
function validate(name: string, phone: string, guests: string) {
  const errors: Record<string, string> = {}
  if (name.trim().length < 3) errors.name = t('nameTooShort')
  if (phone.replace(/\D/g, '').length < 9) errors.phone = t('phoneInvalid')
  const parsed = Number(guests)
  if (!guests || !Number.isFinite(parsed) || parsed <= 0) {
    errors.guests = t('guestCountInvalid')
  }
  return errors
}

export function BookingFormScreen() {
  const { venueId } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const id = Number(venueId)
  const date = params.get('date') ?? ''

  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [guests, setGuests] = useState('')
  const [eventTypeId, setEventTypeId] = useState<number | null>(null)
  const [touched, setTouched] = useState(false)

  useBackButton(() => navigate(`/venues/${id}/calendar`))

  const { data: me } = useQuery({ queryKey: ['me'], queryFn: api.me })
  const { data: venue } = useQuery({
    queryKey: ['venue', id],
    queryFn: () => api.venue(id),
    enabled: Number.isFinite(id),
  })
  const {
    data: eventTypes,
    isLoading: loadingTypes,
    error: typesError,
    refetch,
  } = useQuery({ queryKey: ['eventTypes'], queryFn: api.eventTypes })

  // Prefill from the saved profile, exactly like the bot's "use saved info".
  useEffect(() => {
    if (me?.full_name && !name) setName(me.full_name)
    if (me?.phone_number && !phone) setPhone(me.phone_number)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me])

  useEffect(() => {
    if (eventTypes?.length && eventTypeId === null) setEventTypeId(eventTypes[0].id)
  }, [eventTypes, eventTypeId])

  const errors = validate(name, phone, guests)
  const isValid = Object.keys(errors).length === 0 && eventTypeId !== null

  const mutation = useMutation({
    mutationFn: () =>
      api.createBooking({
        venue_id: id,
        event_type_id: eventTypeId!,
        date,
        client_name: name.trim(),
        client_phone: phone.trim(),
        guest_count: Number(guests),
      }),
    onSuccess: (booking) => {
      haptic.success()
      queryClient.invalidateQueries({ queryKey: ['bookings'] })
      queryClient.invalidateQueries({ queryKey: ['availability', id] })
      navigate(`/bookings/${booking.id}?created=1`, { replace: true })
    },
    onError: (err) => {
      haptic.error()
      if (err instanceof ApiError && err.isDateTaken) {
        // Someone took it while the form was open — refresh and send them back.
        queryClient.invalidateQueries({ queryKey: ['availability', id] })
        alert(t('dateTaken'))
        navigate(`/venues/${id}/calendar`, { replace: true })
        return
      }
      alert(err instanceof Error ? err.message : t('somethingWentWrong'))
    },
  })

  const submit = () => {
    setTouched(true)
    if (!isValid || mutation.isPending) return
    mutation.mutate()
  }

  useMainButton({
    text: t('confirm'),
    enabled: isValid,
    loading: mutation.isPending,
    onClick: submit,
  })

  if (loadingTypes) return <Spinner label={t('loading')} />
  if (typesError) {
    return <ErrorState message={(typesError as Error).message} onRetry={refetch} />
  }

  const showError = (key: string) => touched && errors[key]

  return (
    <div className="px-3 pb-28">
      <h1 className="px-1 py-4 text-2xl font-semibold">{t('summary')}</h1>

      <Section>
        <Card>
          <Row label={t('venue')} value={venue?.name ?? '—'} />
          <Row label={t('date')} value={date ? formatDate(date) : '—'} />
        </Card>
      </Section>

      <Section title={t('chooseEventType')}>
        <div className="flex flex-wrap gap-2 px-1">
          {eventTypes?.map((type) => (
            <button
              key={type.id}
              type="button"
              onClick={() => setEventTypeId(type.id)}
              className={`rounded-full px-4 py-2 text-sm transition ${
                eventTypeId === type.id
                  ? 'bg-tg-button text-tg-button-text'
                  : 'bg-tg-secondary-bg text-tg-text'
              }`}
            >
              {type.name}
            </button>
          ))}
        </div>
      </Section>

      <Section>
        <div className="flex flex-col gap-3 px-1">
          <Field
            label={t('fullName')}
            value={name}
            onChange={setName}
            placeholder={t('fullNamePlaceholder')}
            error={showError('name')}
          />
          <Field
            label={t('phone')}
            value={phone}
            onChange={setPhone}
            placeholder="+998 90 123 45 67"
            type="tel"
            error={showError('phone')}
          />
          <div>
            <Field
              label={t('guestCount')}
              value={guests}
              onChange={(v) => setGuests(v.replace(/\D/g, ''))}
              placeholder={t('guestCountPlaceholder')}
              type="number"
              error={showError('guests')}
            />
            <div className="mt-2 flex flex-wrap gap-2">
              {GUEST_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setGuests(String(preset))}
                  className="rounded-full bg-tg-secondary-bg px-3 py-1.5 text-sm"
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>
        </div>
      </Section>

      <PriceEstimate venueId={id} date={date} guests={Number(guests) || null} />

      <p className="px-2 py-3 text-sm leading-relaxed text-tg-hint">
        {t('holdWarning')}
      </p>

      <div className="fixed inset-x-0 bottom-0 safe-bottom bg-tg-bg px-4 pt-3">
        <button
          type="button"
          onClick={submit}
          disabled={mutation.isPending}
          className="w-full rounded-xl bg-tg-button px-5 py-3 font-medium text-tg-button-text disabled:opacity-50"
        >
          {mutation.isPending ? t('loading') : t('confirm')}
        </button>
      </div>
    </div>
  )
}

function Field({
  label,
  value,
  onChange,
  placeholder,
  type = 'text',
  error,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  type?: string
  error?: string | false
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm text-tg-hint">{label}</span>
      <input
        type={type}
        inputMode={type === 'number' ? 'numeric' : undefined}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className={`w-full rounded-xl bg-tg-secondary-bg px-4 py-3 text-[15px] outline-none ring-1 ring-transparent focus:ring-tg-button ${
          error ? 'ring-tg-destructive' : ''
        }`}
      />
      {error && <span className="mt-1 block text-xs text-tg-destructive">{error}</span>}
    </label>
  )
}

/**
 * Live price estimate, refreshed as the guest count changes.
 *
 * Renders nothing when the venue has no price — an absent estimate is better
 * than a misleading one, and the venue card already says "ask us".
 */
function PriceEstimate({
  venueId,
  date,
  guests,
}: {
  venueId: number
  date: string
  guests: number | null
}) {
  const { data: quote } = useQuery({
    queryKey: ['quote', venueId, date, guests],
    queryFn: () => api.quote(venueId, date, guests ?? undefined),
    // A venue without a price returns 404; that is an answer, not a failure.
    retry: false,
    enabled: Boolean(date),
  })

  if (!quote) return null

  return (
    <Section>
      <Card>
        <Row
          label={`${t('price')} / ${t('perGuest')}`}
          value={formatMoney(quote.price_per_guest)}
        />
        {quote.rule_name && <Row label={t('tariff')} value={quote.rule_name} />}
        {quote.total != null && (
          <Row
            label={t('estimatedTotal')}
            value={<span className="font-semibold">{formatMoney(quote.total)}</span>}
          />
        )}
      </Card>
      {quote.min_applied && (
        <p className="mt-2 px-2 text-xs text-tg-hint">ℹ️ {t('minTotalApplied')}</p>
      )}
      <p className="mt-1 px-2 text-xs text-tg-hint">{t('priceEstimateNote')}</p>
    </Section>
  )
}
