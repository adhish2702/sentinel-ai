import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { Icon, type IconName } from '@/app/icons'
import { SearchDialog } from '@/app/Search'
import { Button, ButtonLink } from '@/components/ui/Button'
import { ConfirmDialog } from '@/components/ui/Dialog'
import { Tag } from '@/components/ui/Marks'
import { Page, Problem } from '@/components/ui/Page'
import { Popover } from '@/components/ui/Popover'
import { ErrorNote, Skeleton } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { CitedText } from '@/features/reports/ReportPanel'
import { cx } from '@/lib/cx'
import { fmtInt, fmtStamp } from '@/lib/format'
import type { ChatMessage, ChatSession } from '@/types/api'

const MAX_LENGTH = 2000
const STARTERS: { icon: IconName; text: string }[] = [
  { icon: 'matches', text: 'Who won the Premier League in 2015/16?' },
  { icon: 'compare', text: 'Compare Lionel Messi and Neymar' },
  { icon: 'target', text: 'Which team conceded the fewest goals in Serie A 2015/16?' },
  { icon: 'predict', text: 'Predict Arsenal against Chelsea' },
  { icon: 'scouting', text: "Find players similar to N'Golo Kanté" },
  { icon: 'models', text: 'How accurate is the match prediction model?' },
]

export default function AnalystPage() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const status = useQuery(q.analystStatus())
  const sessions = useQuery(q.chatSessions())
  const chat = useQuery({ ...q.chat(id ?? ''), enabled: !!id })
  // Match and player pages open the analyst with a question already typed.
  const [draft, setDraft] = useState(() => params.get('ask')?.slice(0, MAX_LENGTH) ?? '')
  const [removing, setRemoving] = useState<ChatSession | null>(null)
  const end = useRef<HTMLDivElement>(null)

  const ask = useMutation({
    mutationFn: async (content: string) => {
      const session = id ?? (await api.createChat()).id
      // The question belongs to the new conversation even when answering fails, so go there first.
      if (!id) void navigate(`/analyst/${session}`, { replace: true })
      await api.sendMessage(session, content)
      return session
    },
    onSuccess: async (session) => {
      // A first load that is still under way may miss the answer, and invalidating does not restart it.
      await client.cancelQueries({ queryKey: q.chat(session).queryKey })
      await Promise.all([
        client.invalidateQueries({ queryKey: q.chat(session).queryKey }),
        client.invalidateQueries({ queryKey: q.chatSessions().queryKey }),
      ])
    },
    onError: (_, content) => setDraft((current) => current || content),
  })
  const remove = useMutation({
    mutationFn: (session: ChatSession) => api.deleteChat(session.id),
    onSuccess: async (_, session) => {
      setRemoving(null)
      if (session.id === id) void navigate('/analyst', { replace: true })
      await client.invalidateQueries({ queryKey: q.chatSessions().queryKey })
    },
  })

  const messages = (id && chat.data?.messages) || []
  const pending = ask.isPending ? ask.variables : null
  const count = messages.length + (pending ? 1 : 0)
  useEffect(() => {
    if (count > 0) end.current?.scrollIntoView({ block: 'end' })
  }, [count])

  function send(text: string) {
    const content = text.trim()
    if (!content || ask.isPending) return
    setDraft('')
    ask.mutate(content)
  }
  const last = messages.at(-1)
  const fresh = !pending && (!id || (!!chat.data && messages.length === 0))
  const conversations = <Conversations sessions={sessions.data} current={id} onRemove={setRemoving} />

  return (
    <Page title="AI Football Analyst" heading={false}>
      <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside
          aria-label="Conversations"
          className="hidden panel p-3 lg:sticky lg:top-20 lg:block lg:max-h-[calc(100dvh-7rem)] lg:self-start lg:overflow-y-auto"
        >
          <ButtonLink to="/analyst" className="w-full">
            <Icon name="plus" className="size-4" />
            New conversation
          </ButtonLink>
          {sessions.isError && <ErrorNote error={sessions.error} what="your conversations" onRetry={() => void sessions.refetch()} />}
          {conversations}
        </aside>

        <div className="flex min-h-[calc(100dvh-10rem)] min-w-0 flex-col panel">
          <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-3.5 sm:px-6">
            <h1 className="text-xl sm:text-2xl">AI Football Analyst</h1>
            {status.data && (
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
                {status.data.is_fallback ? (
                  <Tag tone="warn" title="Answers follow fixed patterns: exact figures, plain wording.">
                    Without a language model
                  </Tag>
                ) : (
                  <Tag>{status.data.model ?? status.data.provider}</Tag>
                )}
                <span className="hidden xl:inline">{fmtInt(status.data.indexed_documents)} documents indexed</span>
              </span>
            )}
            <div className="ml-auto flex items-center gap-1 lg:hidden">
              <ButtonLink to="/analyst" variant="quiet" size="sm">
                New
              </ButtonLink>
              <Popover
                label="Conversations"
                trigger="History"
                triggerClassName="h-8 rounded-md px-3 text-sm font-semibold text-ink-2 transition-colors hover:bg-raise hover:text-ink"
                className="max-h-80 w-72 overflow-y-auto p-2"
              >
                {conversations}
              </Popover>
            </div>
          </header>

          <div className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-4 py-6 sm:px-6" aria-live="polite">
            {fresh && <Welcome fallback={status.data?.is_fallback} onPick={send} />}
            {id && chat.isPending && !pending && <ChatSkeleton />}
            {id && chat.isError && <ErrorNote error={chat.error} what="this conversation" onRetry={() => void chat.refetch()} />}
            {messages.map((message) =>
              message.role === 'user' ? <Question key={message.id} text={message.content} /> : <Answer key={message.id} message={message} />,
            )}
            {pending && (
              <>
                <Question text={pending} />
                <Thinking />
              </>
            )}
            {ask.isError && <Problem>{toApiError(ask.error).message} Your question is back in the box below.</Problem>}
            {!pending && last?.role === 'assistant' && last.suggestions.length > 0 && (
              <div className="sm:pl-12">
                <p className="mb-2 text-xs text-ink-3">You could ask next</p>
                <ul className="flex flex-wrap gap-2">
                  {last.suggestions.map((item) => (
                    <li key={item}>
                      <button
                        type="button"
                        onClick={() => send(item)}
                        className="rounded-full border border-edge px-3.5 py-1.5 text-left text-sm text-ink-2 transition-colors hover:border-accent/60 hover:text-ink"
                      >
                        {item}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <Composer draft={draft} busy={ask.isPending} onDraft={setDraft} onSend={() => send(draft)} />
          {/* Below the sticky form, so that scrolling here brings the last answer fully into view. */}
          <div ref={end} />
        </div>
      </div>

      {removing && (
        <ConfirmDialog
          title="Delete this conversation?"
          action="Delete"
          busy={remove.isPending}
          error={remove.isError ? toApiError(remove.error).message : undefined}
          onConfirm={() => remove.mutate(removing)}
          onClose={() => setRemoving(null)}
        >
          “{removing.title}” and its answers will be gone for good.
        </ConfirmDialog>
      )}
    </Page>
  )
}

function Conversations({ sessions, current, onRemove }: { sessions?: ChatSession[]; current?: string; onRemove: (session: ChatSession) => void }) {
  if (!sessions) return null
  if (sessions.length === 0) return <p className="px-2 py-3 text-sm text-ink-3">Your conversations will be listed here.</p>
  return (
    <ul className="space-y-0.5 lg:mt-3">
      {sessions.map((session) => (
        <li
          key={session.id}
          className={cx(
            'group flex items-center rounded-md transition-colors',
            session.id === current ? 'bg-accent-dim text-ink' : 'text-ink-2 hover:bg-raise hover:text-ink',
          )}
        >
          <Link
            to={`/analyst/${session.id}`}
            aria-current={session.id === current ? 'page' : undefined}
            className="min-w-0 flex-1 truncate py-2 pl-3 text-sm"
            title={`${session.title}, ${fmtStamp(session.created_at)}`}
          >
            {session.title}
          </Link>
          <button
            type="button"
            aria-label={`Delete ${session.title}`}
            onClick={() => onRemove(session)}
            className="p-2 text-ink-3 transition-[color,opacity] hover:text-ink focus-visible:opacity-100 lg:opacity-0 lg:group-hover:opacity-100"
          >
            <Icon name="trash" className="size-3.5" />
          </button>
        </li>
      ))}
    </ul>
  )
}

function Composer({ draft, busy, onDraft, onSend }: { draft: string; busy: boolean; onDraft: (text: string) => void; onSend: () => void }) {
  const [searching, setSearching] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  return (
    <form
      className="sticky bottom-0 z-10 rounded-b-lg bg-sheet px-3 pt-2 pb-3 sm:px-6 sm:pb-5"
      onSubmit={(event) => {
        event.preventDefault()
        onSend()
      }}
    >
      <div className="mx-auto flex max-w-3xl items-end gap-1.5 rounded-lg border border-edge bg-deck p-1.5 transition-colors focus-within:border-accent">
        <button
          type="button"
          onClick={() => setSearching(true)}
          aria-label="Add a player or team"
          title="Add a player or team"
          className="grid size-10 shrink-0 place-items-center rounded-md text-ink-2 transition-colors hover:bg-raise hover:text-ink"
        >
          <Icon name="user" className="size-4.5" />
        </button>
        <textarea
          ref={box}
          className="max-h-44 min-h-10 min-w-0 flex-1 resize-none bg-transparent px-1 py-2 text-base outline-none placeholder:text-ink-3 focus-visible:outline-none"
          rows={Math.min(6, Math.max(1, draft.split('\n').length))}
          maxLength={MAX_LENGTH}
          aria-label="Your question"
          placeholder="Ask a question"
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              onSend()
            }
          }}
        />
        <Button type="submit" variant="primary" className="size-10 shrink-0 px-0! sm:h-10" busy={busy} disabled={!draft.trim()} aria-label="Send" title="Send">
          {!busy && <Icon name="send" className="size-4.5" />}
        </Button>
      </div>
      <p className="mx-auto mt-2 max-w-3xl px-1 text-xs text-ink-3">
        Figures come from the database and carry their source. Predictions are probabilities, not promises.
      </p>
      {searching && (
        <SearchDialog
          onClose={() => setSearching(false)}
          onPick={(name) => {
            onDraft(`${draft.trimEnd()}${draft.trim() ? ' ' : ''}${name} `)
            // The dialog gives the focus back to its button first.
            setTimeout(() => box.current?.focus())
          }}
        />
      )}
    </form>
  )
}

function Welcome({ fallback, onPick }: { fallback?: boolean; onPick: (text: string) => void }) {
  return (
    <div className="py-4 sm:py-10">
      <span className="grid size-13 place-items-center rounded-full border border-edge bg-raise text-accent">
        <Icon name="analyst" className="size-6" />
      </span>
      <h2 className="mt-5 text-2xl sm:text-3xl">What do you want to know?</h2>
      <p className="mt-2 max-w-[60ch] text-ink-2">
        Ask about results, teams, players and models. Every figure comes from the database and carries its source.
        {fallback && ' No language model is connected, so answers follow fixed patterns: exact figures, plain wording.'}
      </p>
      <ul className="mt-7 grid gap-2.5 sm:grid-cols-2">
        {STARTERS.map(({ icon, text }) => (
          <li key={text}>
            <button
              type="button"
              onClick={() => onPick(text)}
              className="group flex size-full items-center gap-3 rounded-md border border-line bg-deck/60 px-3.5 py-3 text-left text-sm transition-colors hover:border-rim hover:bg-raise"
            >
              <Icon name={icon} className="size-4.5 shrink-0 text-ink-3 transition-colors group-hover:text-accent" />
              {text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Question({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[88%] rounded-lg rounded-br-sm border border-accent/25 bg-accent-dim px-4 py-2.5 sm:max-w-[75%]">
        <span className="sr-only">You asked: </span>
        <p className="break-words whitespace-pre-wrap">{text}</p>
      </div>
    </div>
  )
}

function Avatar() {
  return (
    <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-full border border-edge bg-raise text-accent max-sm:hidden">
      <Icon name="analyst" className="size-4.5" />
    </span>
  )
}

function Thinking() {
  return (
    <div role="status" className="flex items-start gap-3">
      <Avatar />
      <p className="flex items-center gap-3 rounded-lg rounded-tl-sm border border-line bg-raise/50 px-4 py-3 text-sm text-ink-2">
        <span aria-hidden="true" className="flex gap-1">
          {[0, 150, 300].map((delay) => (
            <span key={delay} className="size-1.5 animate-pulse rounded-full bg-accent" style={{ animationDelay: `${delay}ms` }} />
          ))}
        </span>
        Looking it up
      </p>
    </div>
  )
}

function Answer({ message }: { message: ChatMessage }) {
  const toast = useToast()
  return (
    <div className="flex items-start gap-3">
      <Avatar />
      <article aria-label="Answer" className="min-w-0 flex-1 overflow-x-auto rounded-lg rounded-tl-sm border border-line bg-raise/50 px-4 py-3.5 sm:px-5">
        <CitedText
          content={message.content}
          sources={message.sources}
          footer={
            <p className="mt-3 flex items-center justify-between gap-4 text-xs text-ink-3">
              {fmtStamp(message.created_at)}
              <button
                type="button"
                className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 transition-colors hover:bg-raise hover:text-ink"
                onClick={() => {
                  navigator.clipboard.writeText(message.content).then(
                    () => toast('Answer copied'),
                    () => toast('The browser did not allow copying', 'bad'),
                  )
                }}
              >
                <Icon name="report" className="size-3.5" />
                Copy
              </button>
            </p>
          }
        />
      </article>
    </div>
  )
}

function ChatSkeleton() {
  return (
    <div role="status" className="space-y-6">
      <span className="sr-only">Loading</span>
      <Skeleton className="ml-auto h-11 w-72 max-w-[75%] rounded-lg" />
      <Skeleton className="h-40 w-full rounded-lg" />
    </div>
  )
}
