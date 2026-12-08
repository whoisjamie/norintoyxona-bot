import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
// HashRouter needs no host-side rewrite rules, so this deploys to any static host.
import { HashRouter } from 'react-router-dom'
import App from './App'
import { ApiError } from './api'
import { AuthProvider, RequireAuth } from './auth'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (failureCount, error) => {
        // Auth failures and conflicts will not resolve by retrying.
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          return false
        }
        return failureCount < 2
      },
      refetchOnWindowFocus: true,
      staleTime: 30_000,
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <HashRouter>
          <RequireAuth>
            <App />
          </RequireAuth>
        </HashRouter>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
)
