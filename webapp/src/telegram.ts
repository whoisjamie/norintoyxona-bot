/**
 * Thin typed wrapper over `window.Telegram.WebApp`.
 *
 * Deliberately not an SDK dependency: the global is provided by the
 * telegram-web-app.js script Telegram requires anyway, and wrapping it
 * directly keeps behaviour predictable and the bundle small.
 *
 * Every call degrades gracefully when the app is opened in a plain browser,
 * so `npm run dev` works outside Telegram.
 */

export interface TelegramUser {
  id: number
  first_name?: string
  last_name?: string
  username?: string
  language_code?: string
}

interface MainButton {
  setText(text: string): MainButton
  show(): MainButton
  hide(): MainButton
  enable(): MainButton
  disable(): MainButton
  showProgress(leaveActive?: boolean): MainButton
  hideProgress(): MainButton
  onClick(cb: () => void): MainButton
  offClick(cb: () => void): MainButton
  setParams(p: { color?: string; text_color?: string; is_active?: boolean }): MainButton
}

interface BackButton {
  show(): BackButton
  hide(): BackButton
  onClick(cb: () => void): BackButton
  offClick(cb: () => void): BackButton
}

interface HapticFeedback {
  impactOccurred(style: 'light' | 'medium' | 'heavy'): void
  notificationOccurred(type: 'error' | 'success' | 'warning'): void
  selectionChanged(): void
}

interface WebApp {
  initData: string
  initDataUnsafe: { user?: TelegramUser }
  colorScheme: 'light' | 'dark'
  themeParams: Record<string, string>
  MainButton: MainButton
  BackButton: BackButton
  HapticFeedback: HapticFeedback
  ready(): void
  expand(): void
  close(): void
  showConfirm(message: string, cb: (confirmed: boolean) => void): void
  showAlert(message: string, cb?: () => void): void
  openLink(url: string): void
  requestContact?(cb: (shared: boolean) => void): void
}

declare global {
  interface Window {
    Telegram?: { WebApp: WebApp }
  }
}

export const webApp = (): WebApp | undefined => window.Telegram?.WebApp

export const isInsideTelegram = (): boolean => Boolean(getInitData())

/**
 * The signed payload the API authenticates every request with.
 *
 * In dev only, `VITE_DEV_INIT_DATA` can supply a locally signed initData string
 * so the app can be exercised in a normal browser. `import.meta.env.DEV` is
 * statically false in production builds, so this branch is stripped from the
 * bundle and can never be used to bypass auth in a deployed app.
 */
export const getInitData = (): string => {
  const real = webApp()?.initData
  if (real) return real
  if (import.meta.env.DEV) return import.meta.env.VITE_DEV_INIT_DATA ?? ''
  return ''
}

export const getTelegramUser = (): TelegramUser | undefined =>
  webApp()?.initDataUnsafe?.user

export function initTelegram(): void {
  const tg = webApp()
  if (!tg) return
  tg.ready()
  tg.expand()
}

export const haptic = {
  tap: () => webApp()?.HapticFeedback?.selectionChanged(),
  success: () => webApp()?.HapticFeedback?.notificationOccurred('success'),
  error: () => webApp()?.HapticFeedback?.notificationOccurred('error'),
  warning: () => webApp()?.HapticFeedback?.notificationOccurred('warning'),
}

/** Promise wrapper over Telegram's callback-style confirm. */
export function confirm(message: string): Promise<boolean> {
  const tg = webApp()
  if (!tg?.showConfirm) return Promise.resolve(window.confirm(message))
  return new Promise((resolve) => tg.showConfirm(message, resolve))
}

export function alert(message: string): void {
  const tg = webApp()
  if (!tg?.showAlert) {
    window.alert(message)
    return
  }
  tg.showAlert(message)
}

export function openLink(url: string): void {
  const tg = webApp()
  if (tg?.openLink) tg.openLink(url)
  else window.open(url, '_blank', 'noopener')
}
