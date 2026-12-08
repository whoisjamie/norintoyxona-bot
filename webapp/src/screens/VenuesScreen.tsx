import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { PhotoGallery } from '../components/PhotoGallery'
import { Card, ErrorState, Spinner } from '../components/ui'
import { formatMoney, t } from '../i18n'
import type { Venue } from '../types'

export function VenuesScreen() {
  const navigate = useNavigate()
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['venues'],
    queryFn: api.venues,
  })

  if (isLoading) return <Spinner label={t('loading')} />
  if (error) return <ErrorState message={(error as Error).message} onRetry={refetch} />

  return (
    <div className="px-3 pb-6">
      <h1 className="px-1 py-4 text-2xl font-semibold">{t('chooseVenue')}</h1>
      <div className="flex flex-col gap-3">
        {data?.map((venue) => (
          <VenueCard
            key={venue.id}
            venue={venue}
            onClick={() => navigate(`/venues/${venue.id}`)}
          />
        ))}
      </div>
    </div>
  )
}

function VenueCard({ venue, onClick }: { venue: Venue; onClick: () => void }) {
  return (
    <Card onClick={onClick}>
      <PhotoGallery photos={venue.photos} alt={venue.name} />
      <div className="p-4">
        <h2 className="text-lg font-medium">{venue.name}</h2>
        {venue.capacity && (
          <p className="mt-0.5 text-sm text-tg-hint">
            {t('capacity')}: {venue.capacity} {t('people')}
          </p>
        )}
        {venue.description && (
          <p className="mt-2 line-clamp-2 text-sm text-tg-hint">{venue.description}</p>
        )}
        <p className="mt-2 text-sm font-medium">
          {venue.price_per_guest
            ? `${t('priceFrom')} ${formatMoney(venue.price_per_guest)} / ${t('perGuest')}`
            : t('priceOnRequest')}
        </p>
      </div>
    </Card>
  )
}
