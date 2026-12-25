import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Controls'
import { Notice, Problem } from '@/components/ui/Page'
import { AuthLayout } from './AuthLayout'
import { KickButton } from './KickButton'

/** The answer replaces the form, and with it the button that had the focus. */
const focus = (node: HTMLElement | null) => node?.focus()

export default function ForgotPasswordPage() {
  // The address already typed on the sign-in form.
  const typed = (useLocation().state as { email?: string } | null)?.email ?? ''
  const [email, setEmail] = useState(typed)
  const ask = useMutation({ mutationFn: api.forgotPassword })

  function submit(event: FormEvent) {
    event.preventDefault()
    ask.mutate({ email: email.trim() })
  }
  const problem = ask.error && toApiError(ask.error)
  return (
    <AuthLayout
      title="Reset your password"
      intro={
        <>
          Get a link that lets you choose a new one.{' '}
          <Link to="/sign-in" className="link-draw">
            Back to sign in
          </Link>
        </>
      }
    >
      {ask.data ? (
        <div ref={focus} tabIndex={-1} role="group" aria-label="Request sent" className="space-y-4 outline-none">
          <Notice>
            {ask.data.sends_email ? (
              <>
                If <strong className="text-ink">{email.trim()}</strong> has an account, a link is on its way. It works once, for{' '}
                {ask.data.valid_minutes} minutes. Check the spam folder too.
              </>
            ) : (
              <>
                This server is not set up to send email. If <strong className="text-ink">{email.trim()}</strong> has an account, its link is now in
                the <code>outbox</code> folder of the runtime directory, on the computer that runs Sentinel AI. It works once, for{' '}
                {ask.data.valid_minutes} minutes.
              </>
            )}
          </Notice>
          <Button className="w-full sm:h-11" onClick={() => ask.reset()}>
            Use another email
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <TextField
            label="Email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            error={problem?.fields.email}
          />
          {problem && !problem.fields.email && <Problem>{problem.message}</Problem>}
          <KickButton busy={ask.isPending}>Send reset link</KickButton>
        </form>
      )}
    </AuthLayout>
  )
}
