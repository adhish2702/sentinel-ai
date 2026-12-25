import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ToastProvider } from '@/components/ui/Toast'
import { Notifications } from './Notifications'

const job = (id: string, kind: string, title: string, status = 'succeeded') => ({
  id, kind, title, status, stage: null, progress: status === 'succeeded' ? 100 : 40, error: null,
  created_at: '2026-01-01T10:00:00Z', started_at: '2026-01-01T10:00:00Z', finished_at: status === 'running' ? null : '2026-01-01T10:05:00Z',
})

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('counts finished work, links to where it can be read and remembers that it was seen', async () => {
  vi.stubGlobal('fetch', () =>
    Promise.resolve(Response.json([job('v1', 'video', 'Cup final'), job('t1', 'training', 'Match model'), job('d1', 'drift', 'Drift report', 'running')])),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ToastProvider>
          <Notifications />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const button = await screen.findByRole('button', { name: 'Notifications, 2 new' })
  vi.useFakeTimers()
  fireEvent.click(button)
  const links = within(screen.getByRole('list')).getAllByRole('link')
  expect(links.map((link) => link.getAttribute('href'))).toEqual(['/video/v1', '/models?view=training', '/monitoring'])
  expect(links[2]).toHaveTextContent('Running')
  act(() => void vi.advanceTimersByTime(3000))
  expect(screen.getByRole('button', { name: 'Notifications' })).toBeInTheDocument()
  expect(localStorage.getItem('sentinel.seen')).toBe('2026-01-01T10:05:00Z')
})
