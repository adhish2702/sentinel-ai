import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { hostOf, serverStore } from '@/api/server'
import { useSession } from '@/app/auth'
import { Icon } from '@/app/icons'
import { readPreferences, useReference, type Density, type Preferences } from '@/app/preferences'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Checkbox, Segmented, Select, TextField } from '@/components/ui/Controls'
import { DataTable, type Column } from '@/components/ui/DataTable'
import { Tag } from '@/components/ui/Marks'
import { Page, Problem, Section } from '@/components/ui/Page'
import { Monogram } from '@/components/ui/Stat'
import { QueryView } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { isNativeApp } from '@/lib/device'
import { fmtDate, fmtInt, fmtNum, sentence } from '@/lib/format'
import { newPasswordProblems, PASSWORD_HINT } from '@/lib/password'
import type { SystemStatus, User } from '@/types/api'

export default function SettingsPage() {
  const { user, isAdmin } = useSession()
  return (
    <Page title="Settings" intro="Your account, how the app looks and what is running behind it.">
      {user && (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 sm:max-xl:*:last:col-span-2">
            <Profile user={user} />
            <Display user={user} />
            <Password email={user.email} />
          </div>
          <Phone />
          <System />
          {isAdmin && <Users me={user.id} />}
        </div>
      )}
    </Page>
  )
}

function useSaveProfile(done: string) {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: api.updateMe,
    onSuccess: (user) => {
      client.setQueryData(q.me().queryKey, user)
      toast(done)
    },
  })
}

const Failed = ({ error }: { error: unknown }) => (error ? <Problem>{toApiError(error).message}</Problem> : null)

function Profile({ user }: { user: User }) {
  const [name, setName] = useState(user.display_name)
  const save = useSaveProfile('Your name is saved.')
  const clean = name.trim()
  function submit(event: FormEvent) {
    event.preventDefault()
    if (clean) save.mutate({ display_name: clean })
  }
  return (
    <Section title="Profile">
      <div className="mb-5 flex items-center gap-3.5">
        <Monogram name={user.display_name} className="size-12 text-base" />
        <div className="min-w-0">
          <p className="truncate font-semibold">{user.display_name}</p>
          <p className="truncate text-sm text-ink-2">
            {user.email}, {user.role === 'admin' ? 'administrator' : 'analyst'}
          </p>
        </div>
      </div>
      <form onSubmit={submit} className="max-w-sm space-y-4">
        <TextField label="Display name" value={name} onChange={(event) => setName(event.target.value)} maxLength={80} autoComplete="name" required />
        <Failed error={save.error} />
        <Button type="submit" busy={save.isPending} disabled={!clean || clean === user.display_name}>
          Save name
        </Button>
      </form>
    </Section>
  )
}

/** Each change is saved at once: these are switches, not a form. */
function Display({ user }: { user: User }) {
  const { filters } = useReference()
  const current = readPreferences(user.preferences)
  const save = useSaveProfile('Saved.')
  const set = (change: Partial<Preferences>) => save.mutate({ preferences: { ...user.preferences, ...change } })
  return (
    <Section title="Display">
      <div className="max-w-sm space-y-5">
        <Select
          label="League to open on"
          value={current.default_competition_id ?? ''}
          disabled={save.isPending}
          onChange={(value) => set({ default_competition_id: value ? Number(value) : null })}
          options={[{ value: '', label: 'First in the list' }, ...(filters?.competitions ?? []).map((item) => ({ value: String(item.id), label: item.name }))]}
        />
        <div>
          <p className="mb-1 text-xs font-medium text-ink-2">Table rows</p>
          <Segmented<Density>
            label="Table rows"
            value={current.table_density}
            onChange={(value) => set({ table_density: value })}
            options={[
              { value: 'comfortable', label: 'Comfortable' },
              { value: 'compact', label: 'Compact' },
            ]}
          />
        </div>
        <Checkbox label="Turn off animations" checked={current.reduced_motion} disabled={save.isPending} onChange={(value) => set({ reduced_motion: value })} />
        <Failed error={save.error} />
      </div>
    </Section>
  )
}

function Password({ email }: { email: string }) {
  const { replaceToken } = useSession()
  const toast = useToast()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [problems, setProblems] = useState<ReturnType<typeof newPasswordProblems>>({})
  const change = useMutation({
    mutationFn: api.changePassword,
    onSuccess: (token) => {
      replaceToken(token)
      setCurrent('')
      setNext('')
      setAgain('')
      toast('Your password is changed. Other devices are signed out.')
    },
  })
  function submit(event: FormEvent) {
    event.preventDefault()
    const found = newPasswordProblems(next, again, current)
    setProblems(found)
    if (!found.next && !found.again) change.mutate({ current_password: current, new_password: next })
  }
  return (
    <Section title="Password" note="Changing it signs out every other device.">
      <form onSubmit={submit} className="max-w-sm space-y-4" noValidate>
        <input type="text" name="username" autoComplete="username" value={email} readOnly hidden />
        <TextField label="Current password" type="password" autoComplete="current-password" value={current} onChange={(event) => setCurrent(event.target.value)} />
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          error={problems.next}
          value={next}
          onChange={(event) => setNext(event.target.value)}
        />
        <TextField label="New password again" type="password" autoComplete="new-password" error={problems.again} value={again} onChange={(event) => setAgain(event.target.value)} />
        <Failed error={change.error} />
        <Button type="submit" busy={change.isPending} disabled={!current || !next || !again}>
          Change password
        </Button>
      </form>
    </Section>
  )
}

function Phone() {
  if (isNativeApp())
    return (
      <Section
        title="Connection"
        note={`This phone uses the computer at ${hostOf(serverStore.get())}.`}
        actions={<ButtonLink to="/connect">Change address</ButtonLink>}
      />
    )
  return (
    <Section
      title="Phone app"
      note="Open Sentinel AI on your phone, in the Wi-Fi of this computer."
      actions={
        <ButtonLink to="/phone">
          <Icon name="phone" /> Set up a phone
        </ButtonLink>
      }
    />
  )
}

const STATUS = { ok: { tone: 'good', label: 'Working' }, degraded: { tone: 'warn', label: 'Limited' }, down: { tone: 'bad', label: 'Down' } } as const

function System() {
  const status = useQuery({ ...q.systemStatus(), refetchInterval: 30_000 })
  return (
    <Section title="System" note={status.data && `Version ${status.data.version}, ${status.data.environment}`}>
      <QueryView query={status} what="the system status">
        {(data) => <SystemReport data={data} />}
      </QueryView>
    </Section>
  )
}

function SystemReport({ data }: { data: SystemStatus }) {
  const { hardware } = data
  const text = (key: string) => (typeof hardware[key] === 'string' || typeof hardware[key] === 'number' ? hardware[key] : null)
  return (
    <div className="grid gap-x-10 gap-y-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <ul className="text-sm">
        {data.components.map((component) => (
          <li key={component.name} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-b border-line py-2.5 last:border-0 sm:grid-cols-[7.5rem_minmax(0,1fr)_auto]">
            <span className="font-semibold">{component.name}</span>
            <span className="min-w-0 text-ink-2 max-sm:order-last max-sm:col-span-2">{component.detail}</span>
            <Tag tone={STATUS[component.status].tone}>{STATUS[component.status].label}</Tag>
          </li>
        ))}
      </ul>
      <dl className="grid grid-cols-[8rem_minmax(0,1fr)] content-start gap-y-2.5 text-sm lg:border-l lg:border-line lg:pl-10">
        {text('cpu') && <Row label="Processor">{text('cpu')}</Row>}
        {typeof hardware.ram_gb === 'number' && <Row label="Memory">{fmtNum(hardware.ram_gb, 0)} GB</Row>}
        <Row label="Graphics">{hardware.cuda ? text('gpu') : 'No GPU in use'}</Row>
        {typeof hardware.disk_free_gb === 'number' && <Row label="Free disk space">{fmtNum(hardware.disk_free_gb, 0)} GB</Row>}
        {Object.entries(data.counts)
          .filter(([key]) => ['matches', 'teams', 'players', 'shots'].includes(key))
          .map(([key, value]) => (
            <Row key={key} label={sentence(key)}>
              {fmtInt(value)}
            </Row>
          ))}
      </dl>
    </div>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-ink-2">{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

function Users({ me }: { me: number }) {
  const client = useQueryClient()
  const toast = useToast()
  const users = useQuery(q.users())
  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: number; role?: User['role']; is_active?: boolean }) => api.updateUser(id, body),
    onSuccess: async (user) => {
      await client.invalidateQueries({ queryKey: q.users().queryKey })
      toast(`${user.display_name} is updated.`)
    },
  })
  const columns: Column<User>[] = [
    {
      key: 'name',
      header: 'Name',
      sort: (row) => row.display_name,
      cell: (row) => (
        <>
          <span className="font-semibold">{row.display_name}</span> {row.id === me && <span className="text-ink-3">you</span>}
        </>
      ),
    },
    { key: 'email', header: 'Email', sort: (row) => row.email, cell: (row) => <span className="text-ink-2">{row.email}</span> },
    { key: 'since', header: 'Since', sort: (row) => row.created_at, cell: (row) => fmtDate(row.created_at) },
    {
      key: 'role',
      header: 'Role',
      cell: (row) => (
        <Select
          label={`Role of ${row.display_name}`}
          hideLabel
          className="w-36 py-1"
          value={row.role}
          disabled={row.id === me || update.isPending}
          onChange={(role) => update.mutate({ id: row.id, role: role as User['role'] })}
          options={[
            { value: 'analyst', label: 'Analyst' },
            { value: 'admin', label: 'Administrator' },
          ]}
        />
      ),
    },
    {
      key: 'active',
      header: 'Access',
      align: 'right',
      cell: (row) =>
        row.id === me ? (
          <span className="text-ink-3">Active</span>
        ) : (
          <Button size="sm" disabled={update.isPending} onClick={() => update.mutate({ id: row.id, is_active: !row.is_active })}>
            {row.is_active ? 'Block' : 'Allow'}
          </Button>
        ),
    },
  ]
  return (
    <Section title="People" note="Analysts can use every page. Administrators can also train models, add data and manage people.">
      <Failed error={update.error} />
      <QueryView query={users} what="the users">
        {(rows) => <DataTable caption="Users" columns={columns} rows={rows} rowKey={(row) => row.id} />}
      </QueryView>
    </Section>
  )
}
