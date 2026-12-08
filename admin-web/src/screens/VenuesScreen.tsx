import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { Venue } from '../api'
import { useAuth } from '../auth'
import { Button, Card, ErrorState, Field, PageTitle, Spinner, inputClass } from '../ui'

export function VenuesScreen() {
  const { me } = useAuth()
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['venues'],
    queryFn: api.venues,
  })

  if (isLoading) return <Spinner label="Yuklanmoqda..." />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />

  return (
    <div>
      <PageTitle
        action={
          me?.is_owner && (
            <a href={api.exportCsvUrl()} target="_blank" rel="noreferrer">
              <Button variant="secondary" size="sm">
                CSV yuklab olish
              </Button>
            </a>
          )
        }
      >
        To'yxonalar
      </PageTitle>

      {!me?.is_owner && (
        <p className="mb-4 rounded-lg bg-slate-100 px-4 py-3 text-sm text-slate-600 dark:bg-slate-800 dark:text-slate-400">
          Sozlamalarni faqat egasi (owner) o'zgartira oladi.
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map((venue) => (
          <VenueCard key={venue.id} venue={venue} editable={Boolean(me?.is_owner)} />
        ))}
      </div>
    </div>
  )
}

function VenueCard({ venue, editable }: { venue: Venue; editable: boolean }) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({
    deposit_card_number: venue.deposit_card_number ?? '',
    deposit_receiver_name: venue.deposit_receiver_name ?? '',
    recommended_deposit_amount: venue.recommended_deposit_amount ?? 0,
    deposit_deadline_hours: venue.deposit_deadline_hours ?? 24,
    price_per_guest: venue.price_per_guest ?? 0,
    min_total: venue.min_total ?? 0,
  })
  const [saved, setSaved] = useState(false)

  const save = useMutation({
    mutationFn: () => api.updateVenue(venue.id, form),
    onSuccess: () => {
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
      queryClient.invalidateQueries({ queryKey: ['venues'] })
    },
  })

  return (
    <Card className="p-4">
      <h2 className="mb-1 text-lg font-medium">{venue.name}</h2>
      <p className="mb-4 text-sm text-slate-500">
        Sig'imi: {venue.capacity ?? '—'} · Rasmlar: {venue.photos.length}
      </p>

      <div className="space-y-3">
        <Field label="Karta raqami">
          <input
            className={inputClass}
            disabled={!editable}
            value={form.deposit_card_number}
            onChange={(e) => setForm({ ...form, deposit_card_number: e.target.value })}
          />
        </Field>
        <Field label="Qabul qiluvchi">
          <input
            className={inputClass}
            disabled={!editable}
            value={form.deposit_receiver_name}
            onChange={(e) => setForm({ ...form, deposit_receiver_name: e.target.value })}
          />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Narx (1 kishi uchun)">
            <input
              type="number"
              className={inputClass}
              disabled={!editable}
              value={form.price_per_guest}
              onChange={(e) => setForm({ ...form, price_per_guest: Number(e.target.value) })}
            />
          </Field>
          <Field label="Eng kam summa (paket)">
            <input
              type="number"
              className={inputClass}
              disabled={!editable}
              value={form.min_total}
              onChange={(e) => setForm({ ...form, min_total: Number(e.target.value) })}
            />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Tavsiya etilgan depozit">
            <input
              type="number"
              className={inputClass}
              disabled={!editable}
              value={form.recommended_deposit_amount}
              onChange={(e) =>
                setForm({ ...form, recommended_deposit_amount: Number(e.target.value) })
              }
            />
          </Field>
          <Field label="Muddat (soat)">
            <input
              type="number"
              className={inputClass}
              disabled={!editable}
              value={form.deposit_deadline_hours}
              onChange={(e) =>
                setForm({ ...form, deposit_deadline_hours: Number(e.target.value) })
              }
            />
          </Field>
        </div>
      </div>

      {editable && (
        <div className="mt-4 flex items-center gap-3">
          <Button disabled={save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? 'Saqlanmoqda...' : 'Saqlash'}
          </Button>
          {saved && <span className="text-sm text-emerald-600">Saqlandi ✓</span>}
          {save.error && (
            <span className="text-sm text-rose-600">{(save.error as Error).message}</span>
          )}
        </div>
      )}

      <p className="mt-4 text-xs text-slate-400">
        Rasmlar Telegram file_id orqali saqlanadi, shuning uchun ular bot orqali yuklanadi.
      </p>
    </Card>
  )
}
