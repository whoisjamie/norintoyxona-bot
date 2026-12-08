import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
// HashRouter needs no server-side rewrite rules, so the app works on any
// static host without configuration. Mini Apps have no use for pretty URLs.
import { HashRouter } from 'react-router-dom'
import App from './App'
import { ApiError } from './api'
import { initTelegram, isInsideTelegram } from './telegram'
import { t } from './i18n'
import './index.css'

initTelegram()

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (failureCount, error) => {
        // Retrying an auth failure or a conflict just wastes time.
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          return false
        }
        return failureCount < 2
      },
      refetchOnWindowFocus: false,
      staleTime: 60_000,
    },
  },
})

function Root() {
  if (!isInsideTelegram() && import.meta.env.PROD) {
    return (
      <div className="flex min-h-screen items-center justify-center px-8 text-center">
        <div>
          <div className="mb-3 text-5xl">📱</div>
          <p className="text-tg-hint">{t('openInTelegram')}</p>
        </div>
      </div>
    )
  }

  return (
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        <App />
      </HashRouter>
    </QueryClientProvider>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
