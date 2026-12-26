import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { useSession } from '@/app/auth'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { hostOf, serverStore } from '@/api/server'
import { tokenStore } from '@/api/token'
import { TextField } from '@/components/ui/Controls'
import { Notice, Problem } from '@/components/ui/Page'
import { isInstalled, isNativeApp, phoneSystem } from '@/lib/device'
import { safeNext } from '@/lib/urlState'
import { AuthLayout } from './AuthLayout'
import { KickButton } from './KickButton'

export default function SignInPage() {
  const { token, signIn } = useSession()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: api.login,
    onSuccess: (result) => {
      signIn(result)
      void navigate(next, { replace: true })
    },
  })
  if (token && !login.isPending) return <Navigate to={next} replace />

  const problem = login.error && toApiError(login.error)
  function submit(event: FormEvent) {
    event.preventDefault()
    login.mutate({ email: email.trim(), password })
  }
  return (
    <AuthLayout
      title="Sign in"
      intro={
        <>
          New here?{' '}
          <Link to={`/register${params.size ? `?${params}` : ''}`} className="link-draw">
            Create an account
          </Link>
        </>
      }
    >
      {tokenStore.endedBecause() === 'expired' && (
        <div className="mb-5">
          <Notice tone="warn">Your session ended. Sign in to go back to where you were.</Notice>
        </div>
      )}
      <form onSubmit={submit} className="space-y-4">
        <TextField label="Email" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <p className="text-sm">
          <Link to="/forgot-password" state={{ email: email.trim() }} className="link-draw">
            Forgot your password?
          </Link>
        </p>
        {problem && <Problem>{problem.message}</Problem>}
        <KickButton busy={login.isPending}>Sign in</KickButton>
      </form>
      <PhoneHint />
    </AuthLayout>
  )
}

/** The app says which computer it talks to. A phone that is still in its browser is shown the way to the app. */
function PhoneHint() {
  if (isNativeApp())
    return (
      <p className="mt-6 text-sm text-ink-2">
        Connected to {hostOf(serverStore.get())}.{' '}
        <Link to="/connect" className="link-draw">
          Change
        </Link>
      </p>
    )
  if (!phoneSystem() || isInstalled()) return null
  return (
    <p className="mt-6 text-sm">
      <Link to="/phone" className="link-draw">
        Get the app on this phone
      </Link>
    </p>
  )
}
