import { NavLink, Route, Routes } from 'react-router-dom'
import { SignOutButton, useAuth } from './auth'
import { BookingDetailScreen } from './screens/BookingDetailScreen'
import { BookingsScreen } from './screens/BookingsScreen'
import { CalendarScreen } from './screens/CalendarScreen'
import { DashboardScreen } from './screens/DashboardScreen'
import { VenuesScreen } from './screens/VenuesScreen'

const NAV = [
  { to: '/', label: 'Panel', end: true },
  { to: '/bookings', label: 'Buyurtmalar' },
  { to: '/calendar', label: 'Kalendar' },
  { to: '/venues', label: "To'yxonalar" },
]

export default function App() {
  const { me } = useAuth()

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur dark:border-slate-800 dark:bg-slate-900/90">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <span className="font-semibold">🏛️ Norin To'yxona</span>

          <nav className="flex gap-1">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 text-sm transition ${
                    isActive
                      ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                      : 'text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800'
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-3 text-sm text-slate-500">
            <span>
              {me?.telegram_id}
              {me?.is_owner ? ' · owner' : me ? ` · ${me.role}` : ''}
            </span>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        <Routes>
          <Route path="/" element={<DashboardScreen />} />
          <Route path="/bookings" element={<BookingsScreen />} />
          <Route path="/bookings/:bookingId" element={<BookingDetailScreen />} />
          <Route path="/calendar" element={<CalendarScreen />} />
          <Route path="/venues" element={<VenuesScreen />} />
          <Route path="*" element={<DashboardScreen />} />
        </Routes>
      </main>
    </div>
  )
}
