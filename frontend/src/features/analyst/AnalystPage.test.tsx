import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import AnalystPage from './AnalystPage'
import { askLink } from './ask'

const session = { id: 's1', title: 'Who won?', created_at: '2026-01-01T00:00:00Z' }
const message = (id: number, role: 'user' | 'assistant', content: string) => ({
  id, role, content, sources: [], provider: null, is_fallback: true, suggestions: [], created_at: '2026-01-01T00:00:00Z',
})
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
})
afterEach(() => vi.unstubAllGlobals())

test('the answer appears when the first load of a new conversation overlaps the question', async () => {
  let answered = () => {}
  const loaded = new Promise<void>((resolve) => (answered = resolve))
  let loads = 0
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET')
    if (url.endsWith('/analyst/status')) return Promise.resolve(json({ provider: 'grounded_fallback', model: null, is_fallback: true, indexed_documents: 1 }))
    if (url.endsWith('/messages')) return loaded.then(() => json(message(2, 'assistant', 'Leicester City won.')))
    if (url.endsWith('/sessions/s1')) {
      loads += 1
      if (loads > 1) return Promise.resolve(json({ ...session, messages: [message(1, 'user', 'Who won?'), message(2, 'assistant', 'Leicester City won.')] }))
      answered()
      // the server read this list before the answer was stored, and the reply arrives after it
      return new Promise<Response>((resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        setTimeout(() => resolve(json({ ...session, messages: [] })), 150)
      })
    }
    if (url.endsWith('/analyst/sessions')) return Promise.resolve(method === 'POST' ? json(session, 201) : json([]))
    throw new Error(`Unexpected request ${method} ${url}`)
  }))
  const routes = [{ path: '/analyst', element: <AnalystPage /> }, { path: '/analyst/:id', element: <AnalystPage /> }]
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/analyst'] })} />
    </QueryClientProvider>,
  )
  fireEvent.change(await screen.findByLabelText('Your question'), { target: { value: 'Who won?' } })
  fireEvent.click(screen.getByRole('button', { name: /ask|send/i }))
  expect(await screen.findByRole('article', { name: 'Answer' }, { timeout: 2000 })).toHaveTextContent('Leicester City won.')
})

test('a question from another page is typed in but not sent', async () => {
  const sent: string[] = []
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input instanceof Request ? input.url : input)
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET')
    if (method !== 'GET') sent.push(url)
    return Promise.resolve(json(url.endsWith('/analyst/status') ? { provider: 'grounded_fallback', model: null, is_fallback: true, indexed_documents: 1 } : []))
  })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={createMemoryRouter([{ path: '/analyst', element: <AnalystPage /> }], { initialEntries: [askLink('How good was Messi?')] })} />
    </QueryClientProvider>,
  )
  expect(await screen.findByLabelText('Your question')).toHaveValue('How good was Messi?')
  expect(sent).toEqual([])
})
