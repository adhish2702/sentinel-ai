import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { API_BASE } from '@/api/client'
import { hostOf, onServer } from '@/api/server'
import { q } from '@/api/queries'
import { Icon } from '@/app/icons'
import { buttonClass } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Page'
import { QueryView } from '@/components/ui/States'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { phoneSystem } from '@/lib/device'
import { fmtDate, fmtNum } from '@/lib/format'
import type { PhoneAccess } from '@/types/api'
import { QrCode } from './QrCode'

/** One address for both sides: the computer shows the code, the phone that scans it gets its own steps. */
export default function PhonePage() {
  const access = useQuery(q.phoneAccess())
  const system = phoneSystem()
  return (
    <AuthLayout
      title="Sentinel AI on your phone"
      intro={system ? 'The phone shows what your computer works out, while both are in the same Wi-Fi.' : 'Your phone and this computer have to be in the same Wi-Fi.'}
    >
      <QueryView query={access} what="the address for phones">
        {(data) => (system === 'android' ? <Android app={data.android_app} /> : system === 'ios' ? <Iphone /> : <Computer data={data} />)}
      </QueryView>
    </AuthLayout>
  )
}

function Computer({ data }: { data: PhoneAccess }) {
  if (!data.address)
    return (
      <Notice tone="warn">
        <p>Only this computer can open Sentinel AI at the moment. Phones need it in a Wi-Fi and started with phone access:</p>
        <code className="mt-2 block rounded-sm bg-deck px-2 py-1.5 text-sm break-words">python scripts/dev.py up --lan</code>
      </Notice>
    )
  return (
    <div className="space-y-6">
      <div className="w-52">
        <QrCode text={`${data.address}/phone`} label={`QR code for ${data.address}/phone`} />
      </div>
      <p className="text-sm">
        Point the camera of your phone at the code, or type this address into its browser:
        <strong className="mt-1 block text-lg font-semibold break-all select-all">{hostOf(data.address)}/phone</strong>
      </p>
      <ul className="space-y-1.5 text-sm text-ink-2">
        <li>
          <span className="font-medium text-ink">Android:</span>{' '}
          {data.android_app ? 'the page offers the app as a download.' : 'the app has not been built yet. Run python scripts/build_app.py on this computer.'}
        </li>
        <li>
          <span className="font-medium text-ink">iPhone:</span> the page shows how to put it on the home screen.
        </li>
      </ul>
    </div>
  )
}

function Steps({ children }: { children: ReactNode }) {
  return <ol className="list-decimal space-y-3 pl-5 text-sm marker:font-semibold marker:text-accent">{children}</ol>
}

function Android({ app }: { app: PhoneAccess['android_app'] }) {
  if (!app) return <Notice tone="warn">The Android app has not been built yet. On the computer, run python scripts/build_app.py and open this page again.</Notice>
  const { origin } = window.location
  return (
    <Steps>
      <li>
        <a href={onServer(`${API_BASE}/public/phone/android`)} download="sentinel-ai.apk" className={buttonClass({ variant: 'primary', className: 'my-1 w-full' })}>
          Download the app
        </a>
        <span className="text-xs text-ink-2">
          {fmtNum(app.size_bytes / 1024 ** 2, 1)} MB, built on {fmtDate(app.built_at)}
        </span>
      </li>
      <li>Open the downloaded file. Android asks once whether your browser may install apps: allow it for this file.</li>
      <li>
        Come back here and connect the app to this computer.
        <a href={`sentinelai://connect?server=${encodeURIComponent(origin)}`} className={buttonClass({ className: 'mt-2 w-full' })}>
          Open the app
        </a>
      </li>
    </Steps>
  )
}

function Iphone() {
  return (
    <Steps>
      <li>
        Tap <Icon name="share" className="inline size-4.5 align-[-0.2em] text-cyan" /> <strong className="font-semibold">Share</strong>. In Safari it is at the edge of
        the screen or in the menu with the three dots.
      </li>
      <li>
        Choose <strong className="font-semibold">Add to Home Screen</strong>, then <strong className="font-semibold">Add</strong>. If it
        offers <strong className="font-semibold">Open as Web App</strong>, leave that on.
      </li>
      <li>Open Sentinel AI from the home screen and sign in there once. It fills the whole screen, without the bars of the browser.</li>
    </Steps>
  )
}
