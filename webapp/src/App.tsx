import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { BookingDetailScreen } from './screens/BookingDetailScreen'
import { BookingFormScreen } from './screens/BookingFormScreen'
import { CalendarScreen } from './screens/CalendarScreen'
import { MyBookingsScreen } from './screens/MyBookingsScreen'
import { VenueDetailScreen } from './screens/VenueDetailScreen'
import { VenuesScreen } from './screens/VenuesScreen'
import { t } from './i18n'
import { haptic } from './telegram'

/** The tab bar is only for the two top-level screens. */
const TAB_ROUTES = ['/', '/bookings']

export default function App() {
  const { pathname } = useLocation()
  const showTabs = TAB_ROUTES.includes(pathname)

  return (
    <div className="mx-auto min-h-full max-w-lg">
      <main className={showTabs ? 'pb-20' : ''}>
        <Routes>
          <Route path="/" element={<VenuesScreen />} />
          <Route path="/venues/:venueId" element={<VenueDetailScreen />} />
          <Route path="/venues/:venueId/calendar" element={<CalendarScreen />} />
          <Route path="/venues/:venueId/book" element={<BookingFormScreen />} />
          <Route path="/bookings" element={<MyBookingsScreen />} />
          <Route path="/bookings/:bookingId" element={<BookingDetailScreen />} />
          <Route path="*" element={<VenuesScreen />} />
        </Routes>
      </main>

      {showTabs && (
        <nav className="fixed inset-x-0 bottom-0 safe-bottom mx-auto flex max-w-lg border-t border-tg-separator bg-tg-bg pt-2">
          <Tab to="/" icon="🏛️" label={t('venues')} />
          <Tab to="/bookings" icon="📅" label={t('myBookings')} />
        </nav>
      )}
    </div>
  )
}

function Tab({ to, icon, label }: { to: string; icon: string; label: string }) {
  return (
    <NavLink
      to={to}
      onClick={() => haptic.tap()}
      className={({ isActive }) =>
        `flex flex-1 flex-col items-center gap-0.5 py-1 text-xs ${
          isActive ? 'text-tg-link' : 'text-tg-hint'
        }`
      }
    >
      <span className="text-xl" aria-hidden>
        {icon}
      </span>
      {label}
    </NavLink>
  )
}
