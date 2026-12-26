import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router'
import { hostOf, knock, serverStore, type Answer } from '@/api/server'
import { Wordmark } from '@/app/icons'
import { Button, ButtonLink } from '@/components/ui/Button'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { listenToPhone } from './native'
import { Reasons } from './Reasons'

/** Around every page of the Android app: nothing works before the computer is known and answers. */
export default function ServerGate() {
  const server = useSyncExternalStore(serverStore.subscribe, serverStore.get)
  const [state, setState] = useState<Answer | 'asking'>('asking')
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const connecting = pathname === '/connect'

  useEffect(() => listenToPhone((address) => void navigate(`/connect?server=${encodeURIComponent(address)}`)), [navigate])

  const ask = useCallback(() => {
    setState('asking')
    void knock(server).then(setState)
  }, [server])
  useEffect(() => {
    if (!server) return
    let current = true
    void knock(server).then((answer) => current && setState(answer))
    return () => {
      current = false
    }
  }, [server])

  // Back from the settings of the phone, where the Wi-Fi may just have been switched on.
  const waiting = !!server && !connecting && (state === 'silent' || state === 'stranger')
  useEffect(() => {
    if (!waiting) return
    const again = () => document.visibilityState === 'visible' && ask()
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [waiting, ask])

  if (connecting) return <Outlet />
  if (!server) return <Navigate to="/connect" replace />
  if (state === 'ok') return <Outlet />
  if (state === 'asking')
    return (
      <div role="status" className="grid min-h-dvh place-items-center">
        <span className="animate-pulse">
          <Wordmark />
        </span>
        <span className="sr-only">Connecting to {hostOf(server)}</span>
      </div>
    )
  return (
    <AuthLayout title="Your computer does not answer" intro={`Sentinel AI was last at ${hostOf(server)}.`}>
      <Reasons />
      <div className="mt-6 flex gap-2">
        <Button variant="primary" onClick={ask}>
          Try again
        </Button>
        <ButtonLink to="/connect">Change address</ButtonLink>
      </div>
    </AuthLayout>
  )
}
