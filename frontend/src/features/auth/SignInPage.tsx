import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { useSession } from '@/app/auth'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { tokenStore } from '@/api/token'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Controls'
import { Notice } from '@/components/ui/Page'
import { safeNext } from '@/lib/urlState'
import { AuthLayout } from './AuthLayout'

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
          <Link to={`/register${params.size ? `?${params}` : ''}`} className="link">
            Create an account
          </Link>
        </>
      }
    >
      {tokenStore.endedBecause() === 'expired' && (
        <div className="mb-5">
          <Notice tone="flag">Your session ended. Sign in to go back to where you were.</Notice>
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
        {problem && (
          <p role="alert" className="border-l-2 border-loss pl-3 text-sm">
            {problem.message}
          </p>
        )}
        <Button type="submit" variant="primary" className="w-full" busy={login.isPending}>
          Sign in
        </Button>
      </form>
    </AuthLayout>
  )
}
