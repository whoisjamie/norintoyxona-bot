/**
 * Telegram Login Widget sign-in.
 *
 * There are no passwords or separate accounts: Telegram signs a payload, the
 * server verifies it against the bot token and looks the user up in the
 * existing `admins` table. Setup requires BotFather `/setdomain` to include
 * this site's origin, or Telegram refuses to render the widget.
 */

import { createContext, useContext, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError, api, clearToken, getToken, setToken } from './api'
import type { AdminMe } from './api'
import { Button, Card, Spinner } from './ui'

interface AuthValue {
  me: AdminMe | null
  loading: boolean
  error: string | null
  signOut: () => void
  onLogin: (payload: Record<string, unknown>) => Promise<void>
}

const AuthContext = createContext<AuthValue>({
  me: null,
  loading: true,
  error: null,
  signOut: () => {},
  onLogin: async () => {},
})

export const useAuth = () => useContext(AuthContext)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<AdminMe | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    if (!getToken()) {
      setMe(null)
      setLoading(false)
      return
    }
    try {
      setMe(await api.me())
    } catch {
      clearToken()
      setMe(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // The api client fires this when any request comes back 401.
    const onExpired = () => setMe(null)
    window.addEventListener('ntx-auth-expired', onExpired)
    return () => window.removeEventListener('ntx-auth-expired', onExpired)
  }, [])

  const onLogin = async (payload: Record<string, unknown>) => {
    setError(null)
    try {
      const session = await api.login(payload)
      setToken(session.access_token)
      setMe(await api.me())
    } catch (err) {
      const message =
        err instanceof ApiError && err.status === 403
          ? 'Bu Telegram hisobi administrator sifatida ro‘yxatdan o‘tmagan.'
          : err instanceof Error
            ? err.message
            : 'Kirishda xatolik.'
      setError(message)
      clearToken()
    }
  }

  const signOut = () => {
    clearToken()
    setMe(null)
  }

  return (
    <AuthContext.Provider value={{ me, loading, error, signOut, onLogin }}>
      {children}
    </AuthContext.Provider>
  )
}

export function LoginScreen() {
  const { onLogin, error } = useAuth()
  const holder = useRef<HTMLDivElement>(null)
  const botUsername = import.meta.env.VITE_BOT_USERNAME

  useEffect(() => {
    if (!holder.current || !botUsername) return

    // Telegram calls this global when the user completes the login flow.
    ;(window as any).onTelegramAuth = (user: Record<string, unknown>) => {
      void onLogin(user)
    }

    const script = document.createElement('script')
    script.src = 'https://telegram.org/js/telegram-widget.js?22'
    script.async = true
    script.setAttribute('data-telegram-login', botUsername)
    script.setAttribute('data-size', 'large')
    script.setAttribute('data-radius', '8')
    script.setAttribute('data-onauth', 'onTelegramAuth(user)')
    script.setAttribute('data-request-access', 'write')
    holder.current.appendChild(script)

    return () => {
      if (holder.current) holder.current.innerHTML = ''
    }
  }, [botUsername, onLogin])

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 dark:bg-slate-950">
      <Card className="w-full max-w-sm p-8 text-center">
        <div className="mb-2 text-4xl">🏛️</div>
        <h1 className="text-xl font-semibold">Norin To'yxona</h1>
        <p className="mt-1 text-sm text-slate-500">Admin paneli</p>

        <div className="mt-6 flex justify-center" ref={holder} />

        {!botUsername && (
          <p className="mt-4 rounded-lg bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
            VITE_BOT_USERNAME sozlanmagan — Telegram tugmasi ko'rinmaydi.
          </p>
        )}

        {error && (
          <p className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-800 dark:bg-rose-950/40 dark:text-rose-300">
            {error}
          </p>
        )}

        <p className="mt-6 text-xs text-slate-400">
          Faqat administratorlar uchun. Telegram orqali kiring.
        </p>
      </Card>
    </div>
  )
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth()

  if (loading) return <Spinner label="Yuklanmoqda..." />
  if (!me) return <LoginScreen />
  return <>{children}</>
}

export function SignOutButton() {
  const { signOut } = useAuth()
  return (
    <Button variant="secondary" size="sm" onClick={signOut}>
      Chiqish
    </Button>
  )
}
