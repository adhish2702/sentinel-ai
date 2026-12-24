import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { useSession } from '@/app/auth'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Controls'
import { safeNext } from '@/lib/urlState'
import { AuthLayout } from './AuthLayout'

export default function RegisterPage() {
  const { token, signIn } = useSession()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const navigate = useNavigate()
  const [form, setForm] = useState({ display_name: '', email: '', password: '' })
  const register = useMutation({
    mutationFn: api.register,
    onSuccess: (result) => {
      signIn(result)
      void navigate(next, { replace: true })
    },
  })
  if (token && !register.isPending) return <Navigate to={next} replace />

  const problem = register.error ? toApiError(register.error) : null
  const change = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm((current) => ({ ...current, [key]: event.target.value }))
  function submit(event: FormEvent) {
    event.preventDefault()
    register.mutate({ ...form, display_name: form.display_name.trim(), email: form.email.trim() })
  }
  return (
    <AuthLayout
      title="Create an account"
      intro={
        <>
          New accounts are analysts. Already have one?{' '}
          <Link to={`/sign-in${params.size ? `?${params}` : ''}`} className="link">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <TextField
          label="Name"
          autoComplete="name"
          required
          minLength={2}
          maxLength={120}
          value={form.display_name}
          onChange={change('display_name')}
          error={problem?.fields.display_name}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={form.email}
          onChange={change('email')}
          error={problem?.fields.email}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          minLength={10}
          maxLength={128}
          hint="At least 10 characters."
          value={form.password}
          onChange={change('password')}
          error={problem?.fields.password}
        />
        {problem && Object.keys(problem.fields).length === 0 && (
          <p role="alert" className="border-l-2 border-loss pl-3 text-sm">
            {problem.message}
          </p>
        )}
        <Button type="submit" variant="primary" className="w-full" busy={register.isPending}>
          Create account
        </Button>
      </form>
    </AuthLayout>
  )
}
