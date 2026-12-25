import { useQuery } from '@tanstack/react-query'
import { useSession } from '@/app/auth'
import { q } from '@/api/queries'
import { ButtonLink } from '@/components/ui/Button'
import { Dial, StatCard } from '@/components/ui/Stat'
import { Skeleton } from '@/components/ui/States'
import { DASH, fmtInt, fmtShare } from '@/lib/format'

const today = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

function greeting(hour: number) {
  if (hour < 5) return 'Good evening'
  if (hour < 12) return 'Good morning'
  return hour < 18 ? 'Good afternoon' : 'Good evening'
}

export function Welcome() {
  const { user } = useSession()
  const now = new Date()
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
      <div>
        <h1>
          {greeting(now.getHours())}
          {user && `, ${user.display_name.split(' ')[0]}`}
        </h1>
        <p className="mt-1.5 text-sm text-ink-2">{today.format(now)}</p>
      </div>
      <div className="flex flex-wrap gap-2.5">
        <ButtonLink to="/analyst">Ask the analyst</ButtonLink>
        <ButtonLink to="/predict" variant="primary">
          Predict a match
        </ButtonLink>
      </div>
    </header>
  )
}

/** Four numbers that say what the platform holds. Each comes from the database or the model registry. */
export function Headline() {
  const totals = useQuery(q.summary({}))
  const usage = useQuery(q.monitoring())
  const models = useQuery(q.modelComparison())
  const active = models.data?.models.find((model) => model.is_active)
  const guess = models.data?.baselines.find((baseline) => baseline.accuracy !== null)
  const show = (query: { isPending: boolean }, value: string | undefined) =>
    query.isPending ? <Skeleton className="my-1 h-8 w-24" /> : (value ?? DASH)

  return (
    <section aria-label="At a glance" className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
      <StatCard
        icon="matches"
        label="Matches analysed"
        to="/matches"
        value={show(totals, totals.data && fmtInt(totals.data.matches))}
        note={totals.data && `${fmtInt(totals.data.event_matches)} with shots and passes`}
      />
      <StatCard
        icon="players"
        label="Players tracked"
        to="/players"
        value={show(totals, totals.data && fmtInt(totals.data.players))}
        note="Four leagues, 2015/16"
      />
      <StatCard
        icon="predict"
        label="Predictions generated"
        to="/predict"
        value={show(usage, usage.data && fmtInt(usage.data.predictions_served))}
        note={usage.isError ? 'Not available right now' : 'Served by this installation'}
      />
      <StatCard
        icon="target"
        label="Model accuracy"
        to="/models"
        value={show(models, active && fmtShare(active.accuracy, 1))}
        note={
          active && models.data
            ? guess?.accuracy
              ? `${fmtShare(guess.accuracy, 0)} by always guessing home`
              : `${fmtInt(models.data.test_rows)} unseen matches`
            : models.isError && 'No model has been trained yet'
        }
      >
        {active && <Dial value={active.accuracy} label={`Accuracy ${fmtShare(active.accuracy, 1)}`} text="" className="-my-2 size-12 max-sm:hidden" />}
      </StatCard>
    </section>
  )
}
