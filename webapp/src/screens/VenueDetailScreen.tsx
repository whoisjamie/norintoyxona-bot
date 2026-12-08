import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { PhotoGallery } from '../components/PhotoGallery'
import { Button, Card, ErrorState, Row, Section, Spinner } from '../components/ui'
import { useBackButton, useMainButton } from '../hooks'
import { formatMoney, t } from '../i18n'
import { openLink } from '../telegram'

export function VenueDetailScreen() {
  const { venueId } = useParams()
  const navigate = useNavigate()
  const id = Number(venueId)

  useBackButton(() => navigate('/'))

  const { data: venue, isLoading, error, refetch } = useQuery({
    queryKey: ['venue', id],
    queryFn: () => api.venue(id),
    enabled: Number.isFinite(id),
  })

  useMainButton({
    text: t('book'),
    visible: Boolean(venue),
    onClick: () => navigate(`/venues/${id}/calendar`),
  })

  if (isLoading) return <Spinner label={t('loading')} />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />
  if (!venue) return null

  return (
    <div className="pb-28">
      <PhotoGallery photos={venue.photos} alt={venue.name} />

      <div className="px-4 py-4">
        <h1 className="text-2xl font-semibold">{venue.name}</h1>
        {venue.description && (
          <p className="mt-2 text-[15px] leading-relaxed text-tg-hint">
            {venue.description}
          </p>
        )}
      </div>

      <div className="px-3">
        <Section>
          <Card>
            {venue.capacity && (
              <Row label={t('capacity')} value={`${venue.capacity} ${t('people')}`} />
            )}
            {venue.recommended_deposit_amount && (
              <Row
                label={t('deposit')}
                value={formatMoney(venue.recommended_deposit_amount)}
              />
            )}
          </Card>
        </Section>

        {(venue.location_url || venue.channel_url) && (
          <div className="flex flex-col gap-2">
            {venue.location_url && (
              <Button variant="secondary" full onClick={() => openLink(venue.location_url!)}>
                📍 Xaritada ko'rish
              </Button>
            )}
            {venue.channel_url && (
              <Button variant="secondary" full onClick={() => openLink(venue.channel_url!)}>
                📢 Telegram kanal
              </Button>
            )}
          </div>
        )}
      </div>

      {/* Fallback for plain browsers, where Telegram's MainButton is absent. */}
      <div className="fixed inset-x-0 bottom-0 safe-bottom bg-tg-bg px-4 pt-3 sm:hidden">
        <Button full onClick={() => navigate(`/venues/${id}/calendar`)}>
          {t('book')}
        </Button>
      </div>
    </div>
  )
}
