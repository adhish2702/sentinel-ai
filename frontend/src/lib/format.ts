export const DASH = '–'

const int = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 })
const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const dayShort = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const stamp = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

type Maybe = number | null | undefined
const missing = (value: Maybe): value is null | undefined => value === null || value === undefined || Number.isNaN(value)

export const fmtInt = (value: Maybe) => (missing(value) ? DASH : int.format(value))
export const fmtNum = (value: Maybe, digits = 2) => (missing(value) ? DASH : value.toFixed(digits).replace('-', '−'))
export const fmtSigned = (value: Maybe, digits = 2) =>
  missing(value) ? DASH : `${value > 0 ? '+' : ''}${fmtNum(value, digits)}`
/** For values the API already expresses as 0-100. */
export const fmtPct = (value: Maybe, digits = 1) => (missing(value) ? DASH : `${value.toFixed(digits)}%`)
/** For values the API expresses as 0-1. */
export const fmtShare = (value: Maybe, digits = 0) => (missing(value) ? DASH : `${(value * 100).toFixed(digits)}%`)

export const fmtDate = (iso: string | null | undefined) => (iso ? day.format(new Date(iso)) : DASH)
export const fmtDateShort = (iso: string) => dayShort.format(new Date(iso))
export const fmtStamp = (iso: string | null | undefined) => (iso ? stamp.format(new Date(iso)) : DASH)

/** "2015/2016" reads as "2015/16". */
export const fmtSeason = (season: string) => season.replace(/^(\d{4})\/\d{2}(\d{2})$/, '$1/$2')

export function fmtDuration(seconds: Maybe): string {
  if (missing(seconds)) return DASH
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes} min ${Math.round(seconds % 60)} s`
}

export const fmtClock = (seconds: number) => {
  const whole = Math.max(0, Math.floor(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

export function fmtBytes(bytes: Maybe): string {
  if (missing(bytes)) return DASH
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(unit === 0 || value >= 100 ? 0 : 1)} ${units[unit]}`
}

export function fmtMetric(value: Maybe, unit: string): string {
  if (missing(value)) return DASH
  if (unit === 'percent') return fmtPct(value)
  if (unit === 'total') return Number.isInteger(value) ? fmtInt(value) : fmtNum(value)
  return fmtNum(value)
}
export const unitLabel = (unit: string) =>
  ({ per90: 'per 90', percent: '%', total: 'total' })[unit] ?? unit

export const sentence = (key: string) => {
  const text = key.replaceAll('_', ' ').trim()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const plural = (count: number, one: string, many = `${one}s`) => `${fmtInt(count)} ${count === 1 ? one : many}`

const relative = new Intl.RelativeTimeFormat('en-GB', { numeric: 'auto' })
/** "3 hours ago", up to a week. Older moments read better as a date. */
export function fmtAgo(iso: string, now = Date.now()): string {
  const minutes = Math.round((Date.parse(iso) - now) / 60_000)
  if (Number.isNaN(minutes)) return DASH
  if (minutes > -1) return 'just now'
  if (minutes > -60) return relative.format(minutes, 'minute')
  if (minutes > -60 * 24) return relative.format(Math.round(minutes / 60), 'hour')
  if (minutes > -60 * 24 * 7) return relative.format(Math.round(minutes / 1440), 'day')
  return fmtDate(iso)
}
