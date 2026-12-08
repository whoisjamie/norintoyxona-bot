/** Shared presentational pieces: loading, error, empty, and basic controls. */

import type { ReactNode } from 'react'
import { t } from '../i18n'

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16">
      <div
        className="h-8 w-8 animate-spin rounded-full border-2 border-tg-hint/30 border-t-tg-button"
        role="status"
        aria-label={label ?? t('loading')}
      />
      {label && <p className="text-sm text-tg-hint">{label}</p>}
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
      <div className="text-4xl" aria-hidden>
        ⚠️
      </div>
      <div>
        <p className="font-medium">{t('somethingWentWrong')}</p>
        <p className="mt-1 text-sm text-tg-hint">{message}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          {t('retry')}
        </Button>
      )}
    </div>
  )
}

export function EmptyState({
  icon = '📭',
  title,
  hint,
  action,
}: {
  icon?: string
  title: string
  hint?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <div className="text-4xl" aria-hidden>
        {icon}
      </div>
      <p className="font-medium">{title}</p>
      {hint && <p className="text-sm text-tg-hint">{hint}</p>}
      {action}
    </div>
  )
}

type ButtonProps = {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  variant?: 'primary' | 'secondary' | 'destructive'
  type?: 'button' | 'submit'
  full?: boolean
}

export function Button({
  children,
  onClick,
  disabled,
  variant = 'primary',
  type = 'button',
  full,
}: ButtonProps) {
  const base =
    'rounded-xl px-5 py-3 text-[15px] font-medium transition active:scale-[0.98] disabled:opacity-50 disabled:active:scale-100'
  const styles = {
    primary: 'bg-tg-button text-tg-button-text',
    secondary: 'bg-tg-secondary-bg text-tg-text',
    destructive: 'bg-tg-destructive/10 text-tg-destructive',
  }[variant]

  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`${base} ${styles} ${full ? 'w-full' : ''}`}
    >
      {children}
    </button>
  )
}

export function Card({
  children,
  onClick,
}: {
  children: ReactNode
  onClick?: () => void
}) {
  const interactive = onClick
    ? 'cursor-pointer active:scale-[0.99] transition'
    : ''
  return (
    <div
      onClick={onClick}
      className={`overflow-hidden rounded-2xl bg-tg-section-bg ${interactive}`}
    >
      {children}
    </div>
  )
}

export function Section({
  title,
  children,
}: {
  title?: string
  children: ReactNode
}) {
  return (
    <section className="mb-4">
      {title && (
        <h2 className="mb-2 px-4 text-[13px] font-medium uppercase tracking-wide text-tg-hint">
          {title}
        </h2>
      )}
      {children}
    </section>
  )
}

export function Row({
  label,
  value,
  action,
}: {
  label: string
  value: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-tg-separator px-4 py-3 last:border-b-0">
      <span className="shrink-0 text-sm text-tg-hint">{label}</span>
      <span className="flex min-w-0 items-center gap-2 text-right text-[15px]">
        <span className="truncate">{value}</span>
        {action}
      </span>
    </div>
  )
}

/** Colour-codes a booking status without needing to know every variant. */
export function StatusBadge({ status, label }: { status: string; label: string }) {
  const tone =
    status === 'BOOKED'
      ? 'bg-green-500/15 text-green-600 dark:text-green-400'
      : status === 'DECLINED' || status === 'CANCELLED' || status === 'EXPIRED'
        ? 'bg-tg-destructive/15 text-tg-destructive'
        : 'bg-amber-500/15 text-amber-600 dark:text-amber-400'

  return (
    <span
      className={`inline-block shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ${tone}`}
    >
      {label}
    </span>
  )
}
