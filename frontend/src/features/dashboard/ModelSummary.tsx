import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { q } from '@/api/queries'
import { Tag } from '@/components/ui/Marks'
import { Section } from '@/components/ui/Page'
import { QueryView, SkeletonRows } from '@/components/ui/States'
import { cx } from '@/lib/cx'
import { fmtInt, fmtNum, fmtShare } from '@/lib/format'

/** Five models and the plain guess they have to beat, on matches none of them saw. */
export function ModelSummary() {
  const comparison = useQuery(q.modelComparison())
  return (
    <Section
      title="Model performance"
      note={comparison.data && `Share of ${fmtInt(comparison.data.test_rows)} unseen matches called correctly.`}
      actions={
        <Link to="/models" className="text-sm link">
          Model Intelligence
        </Link>
      }
    >
      <QueryView query={comparison} what="the model results" skeleton={<SkeletonRows rows={6} />}>
        {(data) => {
          const guess = data.baselines.find((baseline) => baseline.accuracy !== null)
          const active = data.models.find((model) => model.is_active)
          const rows = [
            ...data.models.map((model) => ({ key: model.algorithm, label: model.label.replace(/ \(.*\)$/, ''), value: model.accuracy, active: model.is_active })),
            ...(guess ? [{ key: 'guess', label: 'Always guess home', value: guess.accuracy ?? 0, active: false }] : []),
          ]
          return (
            <>
              <ul className="space-y-3">
                {rows.map((row) => (
                  <li key={row.key} className="text-sm">
                    <span className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2">
                        {row.label} {row.active && <Tag tone="good">In use</Tag>}
                      </span>
                      <span className="tnum font-semibold">{fmtShare(row.value, 1)}</span>
                    </span>
                    <span aria-hidden="true" className="mt-1.5 block h-2 rounded-full bg-raise">
                      <span
                        className={cx('block h-full origin-left animate-grow rounded-full', row.active ? 'bg-accent' : row.key === 'guess' ? 'bg-draw' : 'bg-cyan/75')}
                        style={{ width: `${row.value * 100}%` }}
                      />
                    </span>
                  </li>
                ))}
              </ul>
              {active && (
                <p className="mt-4 border-t border-line pt-3 text-sm text-ink-2">
                  Football is hard to predict: draws are rarely the likeliest result. Log loss of the model in use{' '}
                  <span className="tnum text-ink">{fmtNum(active.log_loss, 3)}</span>, lower is better.
                </p>
              )}
            </>
          )
        }}
      </QueryView>
    </Section>
  )
}
