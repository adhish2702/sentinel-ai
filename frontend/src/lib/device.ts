declare global {
  interface Window {
    /** Put there by the Android app before the page loads. */
    Capacitor?: { isNativePlatform?: () => boolean }
  }
  interface Navigator {
    /** Safari only: true when the page was opened from the home screen. */
    standalone?: boolean
  }
}

export const isNativeApp = () => window.Capacitor?.isNativePlatform?.() === true

/** The Android app, or the web app opened from a home screen: one person's own device, without browser controls. */
export const isInstalled = () => isNativeApp() || navigator.standalone === true || window.matchMedia?.('(display-mode: standalone)').matches === true

export function phoneSystem(): 'android' | 'ios' | null {
  if (/android/i.test(navigator.userAgent)) return 'android'
  // An iPad calls itself a Mac, but no Mac has a touch screen.
  if (/iphone|ipad|ipod/i.test(navigator.userAgent) || (/macintosh/i.test(navigator.userAgent) && navigator.maxTouchPoints > 1)) return 'ios'
  return null
}
