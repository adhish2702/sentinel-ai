/**
 * The access token lives in sessionStorage.
 *
 * Trade-off: memory alone would sign people out on every reload, and localStorage would leave a
 * bearer token on shared analysis machines after the browser closes. sessionStorage survives a
 * reload, ends with the tab and is never sent automatically, so there is no CSRF surface. It is
 * still readable by script, which is why the app renders no raw HTML and loads no third-party code.
 * The token never appears in a URL: media uses separate short-lived signed links.
 */
const KEY = 'sentinel.token'
const listeners = new Set<() => void>()

let ended: 'expired' | 'signed_out' | null = null

export const tokenStore = {
  get: (): string | null => sessionStorage.getItem(KEY),
  set(token: string) {
    ended = null
    sessionStorage.setItem(KEY, token)
    listeners.forEach((notify) => notify())
  },
  clear(reason: 'expired' | 'signed_out') {
    if (!sessionStorage.getItem(KEY)) return
    ended = reason
    sessionStorage.removeItem(KEY)
    listeners.forEach((notify) => notify())
  },
  /** Why the last session ended, so the sign-in page can say so. */
  endedBecause: () => ended,
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
}
