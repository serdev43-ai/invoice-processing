import { locale } from './i18n'

export function dateTime(date: string): string {
  return new Date(date).toLocaleString(locale.value, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function day(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString(locale.value, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** For reading only. Amounts are edited and sent as strings, so nothing is rounded on the way. */
export function money(value: string | null, currency: string | null): string {
  if (value === null) return ''
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  return `${Number(value).toLocaleString(locale.value, digits)} ${currency ?? ''}`.trim()
}

/** Accepts "1 234,50" and "1,234.50". Text that is not a number is returned as it is, so the server reports it. */
export function normalizeAmount(text: string): string | null {
  const compact = text.replace(/[\s'’]/g, '')
  if (!compact) return null
  const last = Math.max(compact.lastIndexOf(','), compact.lastIndexOf('.'))
  if (last === -1) return compact
  return `${compact.slice(0, last).replace(/[.,]/g, '')}.${compact.slice(last + 1)}`
}

export function seconds(ms: number): string {
  // A PDF takes about 0.05 s, which one decimal place would show as zero.
  const digits = ms < 100 ? 2 : 1
  return Math.max(ms / 1000, 0.01).toLocaleString(locale.value, { maximumFractionDigits: digits })
}
