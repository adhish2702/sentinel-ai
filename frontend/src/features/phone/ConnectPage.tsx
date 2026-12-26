import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { hostOf, knock, readAddress, serverStore } from '@/api/server'
import { TextField } from '@/components/ui/Controls'
import { Problem } from '@/components/ui/Page'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { KickButton } from '@/features/auth/KickButton'
import { Reasons } from './Reasons'

/** Only in the Android app. A link can fill in the address, but nothing is sent there before "Connect". */
export default function ConnectPage() {
  const [params] = useSearchParams()
  const suggested = params.get('server')
  // Another link can arrive while the page is open: it starts a fresh form.
  return <ConnectForm key={suggested} start={suggested ?? serverStore.get()} />
}

function ConnectForm({ start }: { start: string }) {
  const [text, setText] = useState(start.replace(/^http:\/\//, ''))
  const [problem, setProblem] = useState('')
  const navigate = useNavigate()
  const client = useQueryClient()
  const connect = useMutation({
    mutationFn: async (address: string) => ({ address, answer: await knock(address) }),
    onSuccess: ({ address, answer }) => {
      if (answer !== 'ok') return
      if (address !== serverStore.get()) client.clear()
      serverStore.set(address)
      void navigate('/', { replace: true })
    },
  })
  function submit(event: FormEvent) {
    event.preventDefault()
    connect.reset()
    const read = readAddress(text)
    setProblem('problem' in read ? read.problem : '')
    if ('address' in read) connect.mutate(read.address)
  }
  const failed = connect.data && connect.data.answer !== 'ok' ? connect.data : undefined
  return (
    <AuthLayout title="Connect to your computer" intro="Sentinel AI runs on your computer. This phone shows it while both are in the same Wi-Fi.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <TextField
          label="Address"
          inputMode="url"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          autoComplete="off"
          placeholder="192.168.1.20:5173"
          hint="On the computer: Settings, then Phone app."
          error={problem}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        {failed && (
          <Problem>
            {failed.answer === 'silent'
              ? `Nothing answers at ${hostOf(failed.address)}. Check these points, then try again.`
              : `Something answers at ${hostOf(failed.address)}, but it is not Sentinel AI.`}
          </Problem>
        )}
        {failed?.answer === 'silent' && <Reasons />}
        <KickButton busy={connect.isPending}>Connect</KickButton>
        {serverStore.get() && (
          <p className="text-sm">
            <Link to="/" replace className="link-draw">
              Keep {hostOf(serverStore.get())}
            </Link>
          </p>
        )}
      </form>
    </AuthLayout>
  )
}
