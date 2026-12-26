import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { serverStore } from '@/api/server'
import { nativeRoutes, routes } from '@/app/router'
import { serverInLink } from './native'

type Listener = (event: Record<string, unknown>) => void
const phone = vi.hoisted(() => ({ listeners: {} as Record<string, Listener>, minimizeApp: vi.fn(), launchUrl: undefined as { url: string } | undefined }))
vi.mock('@capacitor/app', () => ({
  App: {
    addListener: (name: string, listener: Listener) => {
      phone.listeners[name] = listener
      return Promise.resolve({ remove: () => Promise.resolve() })
    },
    getLaunchUrl: () => Promise.resolve(phone.launchUrl),
    minimizeApp: phone.minimizeApp,
  },
}))

const HOME = 'http://192.168.1.20:5173'
let asked: string[]
/** `alive` is the address that answers. */
function server(alive: string | null, access: unknown = {}) {
  vi.stubGlobal('fetch', (url: string) => {
    asked.push(url)
    if (alive !== null && url.startsWith(`${alive}/api/v1/`)) return Promise.resolve(Response.json(url.endsWith('/health') ? { status: 'ok' } : access))
    return Promise.reject(new TypeError('Failed to fetch'))
  })
}
function open(tree: typeof routes, path = '/') {
  const router = createMemoryRouter(tree, { initialEntries: [path] })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => {
  asked = []
  localStorage.clear()
  sessionStorage.clear()
  phone.launchUrl = undefined
  phone.minimizeApp.mockClear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  delete window.Capacitor
})

test('a new app asks for the computer and then shows the sign-in form', async () => {
  server(HOME)
  open(nativeRoutes)
  fireEvent.change(await screen.findByLabelText('Address'), { target: { value: '192.168.1.20' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
  expect(await screen.findByLabelText('Password')).toBeInTheDocument()
  expect(serverStore.get()).toBe(HOME)
})

test('an address without an answer is not kept', async () => {
  server(null)
  open(nativeRoutes)
  fireEvent.change(await screen.findByLabelText('Address'), { target: { value: '192.168.1.99' } })
  fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Nothing answers at 192.168.1.99:5173')
  expect(serverStore.get()).toBe('')
})

test('a computer that is off can be tried again', async () => {
  serverStore.set(HOME)
  server(null)
  open(nativeRoutes)
  expect(await screen.findByRole('heading', { name: 'Your computer does not answer' })).toBeInTheDocument()
  server(HOME)
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByLabelText('Password')).toBeInTheDocument()
})

test('a link fills in the address but connects to nothing by itself', async () => {
  serverStore.set(HOME)
  server(HOME)
  open(nativeRoutes)
  await screen.findByLabelText('Password')
  asked = []
  act(() => phone.listeners.appUrlOpen!({ url: 'sentinelai://connect?server=http%3A%2F%2F192.168.1.66%3A5173' }))
  expect(await screen.findByLabelText('Address')).toHaveValue('192.168.1.66:5173')
  expect(asked).toEqual([])
  expect(serverStore.get()).toBe(HOME)
})

test('links that name no other home computer are ignored', () => {
  serverStore.set(HOME)
  expect(serverInLink(`sentinelai://connect?server=${encodeURIComponent(HOME)}`)).toBeNull()
  expect(serverInLink('sentinelai://connect?server=http%3A%2F%2Fevil.example')).toBeNull()
  expect(serverInLink('sentinelai://settings?server=192.168.1.5')).toBeNull()
  expect(serverInLink('nonsense')).toBeNull()
})

test('the back button closes a dialog first and leaves the app on the first page', async () => {
  serverStore.set(HOME)
  server(HOME)
  open(nativeRoutes)
  await screen.findByLabelText('Password')
  const dialog = document.body.appendChild(document.createElement('dialog'))
  dialog.setAttribute('open', '')
  const closed = vi.fn()
  dialog.addEventListener('cancel', closed)
  phone.listeners.backButton!({ canGoBack: false })
  expect(closed).toHaveBeenCalledOnce()
  expect(phone.minimizeApp).not.toHaveBeenCalled()
  dialog.remove()
  phone.listeners.backButton!({ canGoBack: false })
  expect(phone.minimizeApp).toHaveBeenCalledOnce()
})

test('the computer shows a code for phones, or how to let them in', async () => {
  server('', { address: HOME, android_app: null })
  open(routes, '/phone')
  expect(await screen.findByRole('img', { name: `QR code for ${HOME}/phone` })).toBeInTheDocument()
})

test('without phone access the page says how to start it', async () => {
  server('', { address: null, android_app: null })
  open(routes, '/phone')
  expect(await screen.findByText('python scripts/dev.py up --lan')).toBeInTheDocument()
})

test('an Android phone gets the download and a link that connects the app', async () => {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue('Mozilla/5.0 (Linux; Android 15; Pixel 9) Chrome/140')
  server('', { address: HOME, android_app: { size_bytes: 4_194_304, built_at: '2026-12-26T12:00:00Z' } })
  open(routes, '/phone')
  expect(await screen.findByRole('link', { name: 'Download the app' })).toHaveAttribute('href', '/api/v1/public/phone/android')
  expect(screen.getByRole('link', { name: 'Open the app' })).toHaveAttribute('href', `sentinelai://connect?server=${encodeURIComponent(window.location.origin)}`)
  await waitFor(() => expect(document.title).toContain('on your phone'))
})
