import { tokenStore } from './token'

/**
 * The address of the server that answers. A web page and its API share one address, so there it is empty.
 * The Android app brings its own pages and has to be told where the computer is.
 */
const KEY = 'sentinel.server'
const DEFAULT_PORT = '5173'
const listeners = new Set<() => void>()

export const serverStore = {
  get: (): string => localStorage.getItem(KEY) ?? '',
  set(address: string) {
    // A session belongs to the server that opened it. No other one may receive its token.
    if (address !== serverStore.get()) tokenStore.clear('signed_out')
    localStorage.setItem(KEY, address)
    listeners.forEach((notify) => notify())
  },
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
}

/** The address as people read it. */
export const hostOf = (address: string) => address.replace(/^https?:\/\//, '')

/** Completes a path of the API, such as the link of a video. */
export const onServer = (path: string) => `${serverStore.get()}${path}`

/** Addresses that only exist inside a home network, where a computer cannot have a certificate. */
function isHome(host: string) {
  // Digits only: a name such as 10.example.com is somewhere else.
  const ipv4 = /^\d+\.\d+\.\d+\.\d+$/.test(host)
  return (
    (ipv4 && /^(127|10|192\.168|169\.254|172\.(1[6-9]|2\d|3[01]))\./.test(host)) ||
    /^\[(f[cd]|fe80:|::1\])/.test(host) ||
    host.endsWith('.local') ||
    !/[.:]/.test(host)
  )
}

/** Reads what people type or paste. Passwords only travel without encryption inside a home network. */
export function readAddress(text: string): { address: string } | { problem: string } {
  const typed = text.trim()
  const named = /^https?:\/\//i.test(typed)
  let url: URL
  try {
    url = new URL(named ? typed : `http://${typed}`)
  } catch {
    return { problem: 'Enter an address such as 192.168.1.20:5173.' }
  }
  const home = isHome(url.hostname)
  if (!named && home && !url.port) url.port = DEFAULT_PORT
  if (!named && !home) url.protocol = 'https:'
  if (url.protocol === 'http:' && !home) return { problem: 'Outside your home network the address has to start with https://.' }
  return { address: url.origin }
}

export type Answer = 'ok' | 'silent' | 'stranger'

/** Asks whether Sentinel AI answers at an address. */
export async function knock(address: string): Promise<Answer> {
  try {
    const response = await fetch(`${address}/api/v1/health`, { signal: AbortSignal.timeout(6000), cache: 'no-store' })
    const body: unknown = await response.json().catch(() => null)
    if (response.ok && (body as { status?: unknown } | null)?.status === 'ok') return 'ok'
    // The web server runs, but the API behind it does not.
    return response.status >= 500 ? 'silent' : 'stranger'
  } catch {
    return 'silent'
  }
}
