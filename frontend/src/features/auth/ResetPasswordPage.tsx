import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { useSession } from '@/app/auth'
import { TextField } from '@/components/ui/Controls'
import { Problem } from '@/components/ui/Page'
import { useToast } from '@/components/ui/Toast'
import { newPasswordProblems, PASSWORD_HINT } from '@/lib/password'
import { AuthLayout } from './AuthLayout'
import { KickButton } from './KickButton'

const askAgain = (
  <Link to="/forgot-password" className="link-draw">
    Get a new link
  </Link>
)

export default function ResetPasswordPage() {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get('token')
  const { signIn } = useSession()
  const navigate = useNavigate()
  const toast = useToast()
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [problems, setProblems] = useState<ReturnType<typeof newPasswordProblems>>({})
  const reset = useMutation({
    mutationFn: api.resetPassword,
    onSuccess: (result) => {
      signIn(result)
      // `replace` also takes the used link out of the history.
      void navigate('/dashboard', { replace: true })
      toast('Your password is changed. Other devices are signed out.')
    },
  })

  if (!token)
    return (
      <AuthLayout title="Choose a new password" intro="This page opens from the link in a reset message.">
        <Problem>The link is incomplete. {askAgain}</Problem>
      </AuthLayout>
    )

  function submit(event: FormEvent) {
    event.preventDefault()
    const found = newPasswordProblems(next, again)
    setProblems(found)
    if (token && !found.next && !found.again) reset.mutate({ token, new_password: next })
  }
  const problem = reset.error && toApiError(reset.error)
  return (
    <AuthLayout title="Choose a new password" intro="Afterwards you are signed in here and signed out everywhere else.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          maxLength={128}
          hint={PASSWORD_HINT}
          error={problems.next ?? problem?.fields.new_password}
          value={next}
          onChange={(event) => setNext(event.target.value)}
        />
        <TextField
          label="New password again"
          type="password"
          autoComplete="new-password"
          maxLength={128}
          error={problems.again}
          value={again}
          onChange={(event) => setAgain(event.target.value)}
        />
        {problem && !problem.fields.new_password && (
          <Problem>
            {problem.message} {problem.kind === 'invalid' && askAgain}
          </Problem>
        )}
        <KickButton busy={reset.isPending}>Change password</KickButton>
      </form>
    </AuthLayout>
  )
}
