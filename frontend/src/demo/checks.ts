import type { Check, HeaderField, InvoiceData } from '../types'

/** The same rules as backend/app/checks.py. Amounts are whole numbers of 1/10000, so 0.1 + 0.2 is exactly 0.3. */
export const REQUIRED: HeaderField[] = ['supplier_name', 'number', 'issue_date', 'currency', 'total']
const UNIT = 10_000n
const TOLERANCE = 200n
const DAY = 86_400_000

export function units(value: string): bigint {
  const [, sign, whole, part = ''] = /^(-?)(\d+)(?:\.(\d{1,4}))?$/.exec(value)!
  const result = BigInt(whole!) * UNIT + BigInt(part.padEnd(4, '0'))
  return sign ? -result : result
}

/** At least two decimal places, like the server prints them. */
export function text(value: bigint): string {
  const digits = String(value < 0n ? -value : value).padStart(5, '0')
  return `${value < 0n ? '-' : ''}${digits.slice(0, -4)}.${digits.slice(-4).replace(/0{1,2}$/, '')}`
}

const near = (a: bigint, b: bigint) => (a > b ? a - b : b - a) <= TOLERANCE

/** Quantity × price, rounded to cents: a half goes to the even neighbour, as in Python. */
function multiply(quantity: bigint, price: bigint): bigint {
  const product = quantity * price
  const size = product < 0n ? -product : product
  const cent = 1_000_000n
  const rest = size % cent
  let cents = size / cent
  if (rest * 2n > cent || (rest * 2n === cent && cents % 2n === 1n)) cents += 1n
  return (product < 0n ? -cents : cents) * 100n
}

const check = (code: Check['code'], ok: boolean, fields: string[], values: Record<string, string> = {}): Check => ({ code, ok, fields, values })

export function runChecks(data: InvoiceData, today = Date.now()): Check[] {
  const checks = REQUIRED.filter((name) => data[name] === null).map((name) => check('missing', false, [name]))
  if (data.issue_date) {
    const date = Date.parse(data.issue_date)
    checks.push(check('date', date >= today - (5 * 365 + 1) * DAY && date <= today + 31 * DAY, ['issue_date']))
  }

  data.items.forEach((item, index) => {
    const name = `items.${index}`
    if (item.amount === null) checks.push(check('missing', false, [name]))
    else if (item.quantity !== null && item.unit_price !== null) {
      const expected = multiply(units(item.quantity), units(item.unit_price))
      checks.push(check('row', near(expected, units(item.amount)), [name], { row: String(index + 1), expected: text(expected), printed: item.amount }))
    }
  })

  const [subtotal, vat, total] = [data.subtotal, data.vat_amount, data.total].map((value) => (value === null ? null : units(value))) as (bigint | null)[]
  if (!data.items.length) checks.push(check('no_items', false, ['items']))
  else if (data.items.every((item) => item.amount !== null) && total != null) {
    const rows = data.items.reduce((sum, item) => sum + units(item.amount!), 0n)
    // Prices in the table may already contain VAT, then the rows add up to the total.
    const targets = [subtotal, total].filter((value) => value != null) as bigint[]
    checks.push(check('rows_sum', targets.some((value) => near(rows, value)), [subtotal == null ? 'total' : 'subtotal'], { expected: text(rows), printed: text(targets[0]!) }))
  }

  if (total != null && subtotal != null) {
    const expected = subtotal + (vat ?? 0n)
    checks.push(check('total', near(expected, total), ['subtotal', 'vat_amount', 'total'], { expected: text(expected), printed: text(total) }))
  } else if (total != null && vat != null) checks.push(check('vat', vat >= 0n && vat < total, ['vat_amount']))
  return checks
}

const LOOKALIKES = Object.fromEntries([...'авеіјкмнорстухь'].map((letter, i) => [letter, 'abeijkmhopctyxb'[i]!]))
const squash = (value: string) => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '').replace(/./gu, (letter) => LOOKALIKES[letter] ?? letter)

/** Two documents with the same key are the same invoice. */
export function dedupeKey(data: InvoiceData): string | null {
  const supplier = data.supplier_tax_id || data.supplier_name
  return supplier && data.number && data.issue_date ? `${squash(supplier)}:${squash(data.number)}:${data.issue_date.slice(0, 4)}` : null
}
