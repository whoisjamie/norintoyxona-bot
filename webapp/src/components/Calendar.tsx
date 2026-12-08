/**
 * Month grid showing which dates are free, taken or past.
 *
 * Matches the bot's calendar semantics exactly so a client sees the same
 * answer in both places: Monday-first weeks, and today counts as past because
 * `create_soft_hold` only accepts strictly future dates.
 */

import { useMemo } from 'react'
import { monthName, t, weekdays } from '../i18n'
import { haptic } from '../telegram'
import type { Availability } from '../types'

interface CalendarProps {
  year: number
  month: number // 0-indexed
  availability?: Availability
  selected?: string | null
  onSelect: (isoDate: string) => void
  /** Tapping a taken date offers the waitlist instead of doing nothing. */
  onSelectBooked?: (isoDate: string) => void
  /** Dates this client is already waiting on, so the calendar can mark them. */
  waitlistedDates?: Set<string>
  onPrevMonth: () => void
  onNextMonth: () => void
  canGoBack: boolean
  loading?: boolean
}

const toIso = (year: number, month: number, day: number): string =>
  `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`

/** Monday-first offset for the 1st of the month. */
function leadingBlanks(year: number, month: number): number {
  const jsDay = new Date(year, month, 1).getDay() // 0=Sun
  return (jsDay + 6) % 7
}

export function Calendar({
  year,
  month,
  availability,
  selected,
  onSelect,
  onSelectBooked,
  waitlistedDates,
  onPrevMonth,
  onNextMonth,
  canGoBack,
  loading,
}: CalendarProps) {
  const daysInMonth = useMemo(
    () => new Date(year, month + 1, 0).getDate(),
    [year, month],
  )
  const blanks = useMemo(() => leadingBlanks(year, month), [year, month])

  const cells = []
  for (let i = 0; i < blanks; i += 1) cells.push(<div key={`blank-${i}`} />)

  for (let day = 1; day <= daysInMonth; day += 1) {
    const iso = toIso(year, month, day)
    const dayStatus = availability?.days[iso]?.status
    const isPast = dayStatus === 'past'
    const isBooked = dayStatus === 'booked'
    const isSelected = selected === iso
    const isWaiting = waitlistedDates?.has(iso) ?? false
    // A taken date stays tappable when there is a waitlist to offer — a dead
    // button gives the user nothing, and this is where the demand signal is.
    const disabled = isPast || (isBooked && !onSelectBooked)

    let tone = 'bg-green-500/15 text-green-700 dark:text-green-400'
    if (isPast) tone = 'text-tg-hint/50'
    else if (isBooked) tone = 'bg-tg-destructive/15 text-tg-destructive'
    if (isSelected) tone = 'bg-tg-button text-tg-button-text font-semibold'

    const label =
      `${day} ${monthName(month)}` +
      (isBooked ? `, ${t('booked')}` : '') +
      (isWaiting ? `, ${t('onWaitlist')}` : '')

    cells.push(
      <button
        key={iso}
        type="button"
        disabled={disabled}
        aria-label={label}
        aria-pressed={isSelected}
        onClick={() => {
          haptic.tap()
          if (isBooked) onSelectBooked?.(iso)
          else onSelect(iso)
        }}
        className={`relative aspect-square rounded-xl text-[15px] transition active:scale-95 disabled:active:scale-100 ${tone}`}
      >
        {day}
        {isWaiting && (
          <span
            className="absolute right-1 top-0.5 text-[9px] leading-none"
            aria-hidden
          >
            🔔
          </span>
        )}
      </button>,
    )
  }

  return (
    <div className="rounded-2xl bg-tg-section-bg p-3">
      <div className="mb-2 flex items-center justify-between">
        <button
          type="button"
          onClick={onPrevMonth}
          disabled={!canGoBack}
          aria-label="Previous month"
          className="rounded-lg px-3 py-2 text-lg disabled:opacity-30"
        >
          ‹
        </button>
        <div className="text-[15px] font-medium">
          {monthName(month)} {year}
        </div>
        <button
          type="button"
          onClick={onNextMonth}
          aria-label="Next month"
          className="rounded-lg px-3 py-2 text-lg"
        >
          ›
        </button>
      </div>

      <div className="mb-1 grid grid-cols-7 gap-1">
        {weekdays().map((wd) => (
          <div key={wd} className="py-1 text-center text-xs text-tg-hint">
            {wd}
          </div>
        ))}
      </div>

      <div
        className={`grid grid-cols-7 gap-1 transition-opacity ${loading ? 'opacity-40' : ''}`}
      >
        {cells}
      </div>

      <div className="mt-3 flex justify-center gap-4 text-xs text-tg-hint">
        <Legend className="bg-green-500/40" label={t('free')} />
        <Legend className="bg-tg-destructive/40" label={t('booked')} />
        <Legend className="bg-tg-hint/25" label={t('past')} />
      </div>
    </div>
  )
}

function Legend({ className, label }: { className: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={`h-2.5 w-2.5 rounded-full ${className}`} aria-hidden />
      {label}
    </span>
  )
}
