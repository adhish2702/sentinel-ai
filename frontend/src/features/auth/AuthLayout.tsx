import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Attribution } from '@/app/Shell'
import { Wordmark } from '@/app/icons'

/** The form sits beside the attacking half of a pitch, drawn with the same lines as the analysis views. */
export function AuthLayout({ title, intro, children }: { title: string; intro: ReactNode; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} | Sentinel AI`
  }, [title])
  return (
    <div className="flex min-h-dvh flex-col">
      <div className="grid flex-1 lg:grid-cols-[minmax(24rem,2fr)_3fr]">
        <main className="flex flex-col px-5 pt-[calc(1.5rem+var(--inset-top))] pb-6 sm:px-10">
          <Link to="/" aria-label="Sentinel AI, home" className="self-start">
            <Wordmark />
          </Link>
          <div className="my-auto w-full max-w-sm py-10">
            <h1>{title}</h1>
            <div className="mt-2 mb-7 text-sm text-ink-2">{intro}</div>
            {children}
          </div>
        </main>
        <div className="relative hidden overflow-hidden bg-pitch lg:block">
          <svg aria-hidden="true" viewBox="58 0 62 80" preserveAspectRatio="xMaxYMid slice" className="absolute inset-0 size-full">
            <g fill="none" stroke="var(--color-chalk)" strokeWidth="0.28">
              <path d="M60 -20v120M120 18h-18v44h18M120 30h-6v20h6" />
              <circle cx="60" cy="40" r="10" />
              <path d="M102 32a10 10 0 0 0 0 16" />
            </g>
            <path d="M60 30a10 10 0 0 1 0 20z" fill="var(--color-accent)" />
            <circle cx="108" cy="40" r="0.45" fill="var(--color-chalk)" />
          </svg>
          {/* Below the penalty area, where the drawing leaves room at every width. */}
          <p className="absolute right-10 bottom-9 left-14 max-w-[24em] display text-2xl leading-tight text-balance xl:text-3xl">
            Predict matches, scout players and see what the footage shows.
          </p>
        </div>
      </div>
      <Attribution />
    </div>
  )
}
