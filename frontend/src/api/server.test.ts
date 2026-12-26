import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { buildUrl } from './client'
import { knock, onServer, readAddress, serverStore } from './server'
import { tokenStore } from './token'

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  delete window.Capacitor
})

test.each([
  ['192.168.1.20', 'http://192.168.1.20:5173'],
  [' 172.16.4.2:5173 ', 'http://172.16.4.2:5173'],
  ['http://10.0.0.5:8080/phone', 'http://10.0.0.5:8080'],
  ['my-pc.local', 'http://my-pc.local:5173'],
  ['sentinel.example.com', 'https://sentinel.example.com'],
  ['https://sentinel.example.com/dashboard', 'https://sentinel.example.com'],
])('%s is read as %s', (typed, address) => expect(readAddress(typed)).toEqual({ address }))

test.each(['', 'not an address', 'http://', 'http://sentinel.example.com', 'http://192.168.evil.com', 'http://10.evil.com', 'http://172.32.0.1', 'http://8.8.8.8'])(
  '"%s" is refused',
  (typed) => expect(readAddress(typed)).toHaveProperty('problem'),
)

test('a web page asks its own server, the app asks the one it is connected to', () => {
  expect(buildUrl('/auth/me')).toBe('/api/v1/auth/me')
  serverStore.set('http://192.168.1.20:5173')
  expect(buildUrl('/matches', { page: 2 })).toBe('http://192.168.1.20:5173/api/v1/matches?page=2')
  expect(onServer('/api/v1/media/x')).toBe('http://192.168.1.20:5173/api/v1/media/x')
})

test('another server never receives the session of the first one', () => {
  serverStore.set('http://192.168.1.20:5173')
  tokenStore.set('secret')
  serverStore.set('http://192.168.1.20:5173')
  expect(tokenStore.get()).toBe('secret')
  serverStore.set('http://192.168.1.99:5173')
  expect(tokenStore.get()).toBeNull()
})

test('the session outlives the window only in an installed app', () => {
  tokenStore.set('secret')
  expect(localStorage.getItem('sentinel.token')).toBeNull()
  window.Capacitor = { isNativePlatform: () => true }
  tokenStore.set('secret')
  expect(localStorage.getItem('sentinel.token')).toBe('secret')
})

test('only an answer from Sentinel AI counts', async () => {
  const answer = (response: Promise<Response>) => vi.stubGlobal('fetch', () => response)
  answer(Promise.resolve(Response.json({ status: 'ok' })))
  expect(await knock('http://192.168.1.20:5173')).toBe('ok')
  answer(Promise.resolve(new Response('<h1>My router</h1>')))
  expect(await knock('http://192.168.1.20:5173')).toBe('stranger')
  answer(Promise.resolve(new Response('', { status: 502 })))
  expect(await knock('http://192.168.1.20:5173')).toBe('silent')
  answer(Promise.reject(new TypeError('Failed to fetch')))
  expect(await knock('http://192.168.1.20:5173')).toBe('silent')
})
