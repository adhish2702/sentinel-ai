import { App } from '@capacitor/app'
import { readAddress, serverStore } from '@/api/server'

/** The part of the interface that lies on top, if any: the back button closes it before it leaves a page. */
function closeTopLayer() {
  const dialog = [...document.querySelectorAll('dialog[open]')].at(-1)
  if (dialog) {
    dialog.dispatchEvent(new Event('cancel', { cancelable: true }))
    return true
  }
  if (!document.querySelector('header [aria-expanded="true"][aria-controls]')) return false
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
  return true
}

/** `sentinelai://connect?server=...`, the button on the page that offers the app. */
export function serverInLink(link: string): string | null {
  try {
    const url = new URL(link)
    const asked = url.protocol === 'sentinelai:' && url.hostname === 'connect' ? url.searchParams.get('server') : null
    const read = asked ? readAddress(asked) : null
    return read && 'address' in read && read.address !== serverStore.get() ? read.address : null
  } catch {
    return null
  }
}

/** Connects the back button of the phone and links to the app. Returns the function that ends it. */
export function listenToPhone(onServerLink: (address: string) => void) {
  const follow = (link?: string) => {
    const address = link && serverInLink(link)
    if (address) onServerLink(address)
  }
  const handles = [
    App.addListener('backButton', ({ canGoBack }) => {
      if (closeTopLayer()) return
      if (canGoBack) window.history.back()
      else void App.minimizeApp()
    }),
    App.addListener('appUrlOpen', ({ url }) => follow(url)),
  ]
  void App.getLaunchUrl().then((start) => follow(start?.url))
  return () => handles.forEach((handle) => void handle.then((active) => active.remove()))
}
