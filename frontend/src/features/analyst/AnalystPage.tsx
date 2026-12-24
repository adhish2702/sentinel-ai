import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '@/api/endpoints'
import { toApiError } from '@/api/error'
import { q } from '@/api/queries'
import { Button, ButtonLink, Spinner } from '@/components/ui/Button'
import { ConfirmDialog } from '@/components/ui/Dialog'
import { Tag } from '@/components/ui/Marks'
import { Page } from '@/components/ui/Page'
import { ErrorNote, SkeletonRows } from '@/components/ui/States'
import { CitedText } from '@/features/reports/ReportPanel'
import { cx } from '@/lib/cx'
import { fmtInt, fmtStamp } from '@/lib/format'
import type { ChatMessage, ChatSession } from '@/types/api'

const MAX_LENGTH = 2000
const STARTERS = [
  'Who won the Premier League in 2015/16?',
  'Compare Lionel Messi and Neymar',
  'Which team conceded the fewest goals in Serie A 2015/16?',
  'Predict Arsenal against Chelsea',
  'Find players similar to N\'Golo Kanté',
  'How accurate is the match prediction model?',
]

export default function AnalystPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const status = useQuery(q.analystStatus())
  const sessions = useQuery(q.chatSessions())
  const chat = useQuery({ ...q.chat(id ?? ''), enabled: !!id })
  const [draft, setDraft] = useState('')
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

  return (
    <Page title="AI analyst" heading={false}>
      <div className="grid gap-x-10 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <aside aria-label="Conversations" className="mb-6 lg:sticky lg:top-6 lg:mb-0 lg:max-h-[calc(100dvh-3rem)] lg:self-start lg:overflow-y-auto">
          <ButtonLink to="/analyst" className="w-full">
            New conversation
          </ButtonLink>
          {sessions.isError && <ErrorNote error={sessions.error} what="your conversations" onRetry={() => void sessions.refetch()} />}
          <ul className="mt-3 max-h-40 overflow-y-auto lg:max-h-none">
            {sessions.data?.map((session) => (
              <li key={session.id} className={cx('group flex items-center border-l-2', session.id === id ? 'border-flag bg-raise' : 'border-line')}>
                <Link
                  to={`/analyst/${session.id}`}
                  aria-current={session.id === id ? 'page' : undefined}
                  className={cx('min-w-0 flex-1 truncate py-2 pl-3 text-sm', session.id === id ? 'text-ink' : 'text-ink-2 hover:text-ink')}
                  title={`${session.title}, ${fmtStamp(session.created_at)}`}
                >
                  {session.title}
                </Link>
                <button
                  type="button"
                  aria-label={`Delete ${session.title}`}
                  onClick={() => setRemoving(session)}
                  className="p-2 text-ink-3 hover:text-ink focus-visible:opacity-100 lg:opacity-0 lg:group-hover:opacity-100"
                >
                  <svg viewBox="0 0 16 16" className="size-3.5" aria-hidden="true">
                    <path d="m4 4 8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.6" />
                  </svg>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <div className="flex min-h-[calc(100dvh-11rem)] min-w-0 flex-col">
          <header className="mb-6">
            <h1>AI analyst</h1>
            <p className="mt-1.5 max-w-[78ch] text-sm text-ink-2">
              Ask about results, teams, players and models. Every figure comes from the database and carries its source.
            </p>
            {status.data && (
              <p className="mt-2 flex max-w-[78ch] flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
                {status.data.is_fallback ? <Tag tone="flag">Without a language model</Tag> : <Tag>{status.data.model ?? status.data.provider}</Tag>}
                <span>
                  {status.data.is_fallback
                    ? 'Answers follow fixed patterns: exact figures, plain wording. '
                    : ''}
                  {fmtInt(status.data.indexed_documents)} documents indexed.
                </span>
              </p>
            )}
          </header>

          <div className="flex-1 space-y-8" aria-live="polite">
            {!id && !pending && <Starters onPick={send} />}
            {id && chat.isPending && !pending && <SkeletonRows rows={6} />}
            {id && chat.isError && <ErrorNote error={chat.error} what="this conversation" onRetry={() => void chat.refetch()} />}
            {id && chat.data && messages.length === 0 && !pending && <Starters onPick={send} />}
            {messages.map((message) => (message.role === 'user' ? <Question key={message.id} text={message.content} /> : <Answer key={message.id} message={message} />))}
            {pending && (
              <>
                <Question text={pending} />
                <p role="status" className="flex items-center gap-2 text-sm text-ink-2">
                  <Spinner /> Looking it up
                </p>
              </>
            )}
            {ask.isError && (
              <p role="alert" className="border-l-2 border-loss pl-3 text-sm">
                {toApiError(ask.error).message} Your question is back in the box below.
              </p>
            )}
            {!pending && last?.role === 'assistant' && last.suggestions.length > 0 && (
              <div>
                <p className="mb-2 text-xs text-ink-3">You could ask next</p>
                <Suggestions items={last.suggestions} onPick={send} />
              </div>
            )}
          </div>

          <form
            className="sticky bottom-0 mt-8 bg-night pt-3 pb-4"
            onSubmit={(event) => {
              event.preventDefault()
              send(draft)
            }}
          >
            <div className="flex items-end gap-2">
              <textarea
                className="field h-auto min-h-11 flex-1 resize-none py-2.5"
                rows={Math.min(6, Math.max(1, draft.split('\n').length))}
                maxLength={MAX_LENGTH}
                aria-label="Your question"
                placeholder="Ask about a team, a player or a match"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault()
                    send(draft)
                  }
                }}
              />
              <Button type="submit" variant="primary" className="h-11 sm:h-11" busy={ask.isPending} disabled={!draft.trim()}>
                Ask
              </Button>
            </div>
          </form>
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

function Starters({ onPick }: { onPick: (text: string) => void }) {
  return (
    <div>
      <p className="mb-3 text-sm text-ink-2">Some questions to start with:</p>
      <Suggestions items={STARTERS} onPick={onPick} />
    </div>
  )
}

function Suggestions({ items, onPick }: { items: string[]; onPick: (text: string) => void }) {
  return (
    <ul className="flex flex-wrap gap-2">
      {items.map((item) => (
        <li key={item}>
          <button
            type="button"
            onClick={() => onPick(item)}
            className="rounded-md border border-line px-3 py-2 text-left text-sm text-ink-2 hover:border-ink-3 hover:text-ink"
          >
            {item}
          </button>
        </li>
      ))}
    </ul>
  )
}

function Question({ text }: { text: string }) {
  return (
    <div className="max-w-[72ch] border-l-2 border-flag pl-4">
      <span className="sr-only">You asked: </span>
      <p className="text-lg font-semibold whitespace-pre-wrap">{text}</p>
    </div>
  )
}

function Answer({ message }: { message: ChatMessage }) {
  return (
    <article aria-label="Answer" className="pl-4.5">
      <CitedText content={message.content} sources={message.sources} />
    </article>
  )
}
