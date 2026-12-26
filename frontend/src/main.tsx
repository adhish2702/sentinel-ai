import './index.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { toApiError } from '@/api/error'
import { createRouter } from '@/app/router'
import { ToastProvider } from '@/components/ui/Toast'
import { isInstalled } from '@/lib/device'

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      // A phone keeps the app in the background for hours, and there is no reload button.
      refetchOnWindowFocus: isInstalled(),
      // Only a lost connection or a server fault can heal by itself; 4xx and 503 answers will not.
      retry: (count, error) => count < 2 && ['network', 'server'].includes(toApiError(error).kind),
    },
  },
})
const router = createRouter()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
)
