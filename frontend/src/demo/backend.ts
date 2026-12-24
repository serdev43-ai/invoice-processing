import type { Change, Check, DocumentList, HeaderField, InvoiceData, Item, Metrics, Rating, Status, User } from '../types'
import { dedupeKey, REQUIRED, runChecks } from './checks'
import { create, event, read, RECORDED, write, type Stored } from './store'

/** The server of the demo: the rules of backend/app in the browser. The files were read in advance by the real pipeline. */
const USER: User = { email: 'accountant@example.test', demo_mode: true, review_threshold: 0.9, google_sheets: false }
const HEADER: HeaderField[] = ['supplier_name', 'supplier_tax_id', 'number', 'issue_date', 'currency', 'subtotal', 'vat_amount', 'total']
const ITEM = ['description', 'quantity', 'unit_price', 'amount'] as const
const STATUSES: Status[] = ['queued', 'needs_review', 'ready', 'approved', 'rejected']
const PAGE = 25
const QUEUE_DELAY = 1200

export interface Answer {
  status: number
  data: unknown
}
type Body = { version?: number; data?: InvoiceData; accept_warnings?: boolean; name?: string }

class Rejected extends Error {
  readonly status: number
  readonly detail: unknown
  constructor(status: number, detail: unknown) {
    super(String(detail))
    this.status = status
    this.detail = detail
  }
}

const equal = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)

function duplicates(documents: Stored[], document: Stored): Check[] {
  const key = document.data && dedupeKey(document.data)
  const twin = key && documents.find((other) => other.id !== document.id && other.status !== 'rejected' && other.data && dedupeKey(other.data) === key)
  return twin ? [{ code: 'duplicate', ok: false, fields: ['number'], values: { document: String(twin.id) } }] : []
}

function refreshStatus(document: Stored) {
  const failed = document.checks?.some((check) => !check.ok)
  const unsure = Object.values(document.fields ?? {}).some((field) => field.confidence < USER.review_threshold)
  document.status = failed || unsure ? 'needs_review' : 'ready'
}

/** The worker: finishes everything whose time has come. */
function work(documents: Stored[], now: number): boolean {
  const due = documents.filter((document) => document.status === 'queued' && (document.ready_at ?? 0) <= now)
  for (const document of due) {
    const found = structuredClone(RECORDED.find((item) => item.file_name === document.file_name)!)
    Object.assign(document, found, { extracted: structuredClone(found.data), version: document.version + 1 })
    document.checks = [...found.checks, ...duplicates(documents, document)]
    refreshStatus(document)
    document.flagged = document.status === 'needs_review'
    document.events.push(event('processed', document.ready_at! + found.processing_ms))
  }
  return due.length > 0
}

/** The limits of backend/app/extraction/schema.py. */
function validate(data: InvoiceData) {
  const wrong: (string | number)[][] = []
  const number = (value: string | null, ...path: (string | number)[]) => {
    if (value !== null && !/^-?\d{1,12}(\.\d{1,4})?$/.test(value)) wrong.push(path)
  }
  for (const name of ['subtotal', 'vat_amount', 'total'] as const) number(data[name], name)
  if (data.currency !== null && !/^[A-Z]{3}$/.test(data.currency)) wrong.push(['currency'])
  if (data.issue_date !== null && Number.isNaN(Date.parse(data.issue_date))) wrong.push(['issue_date'])
  data.items.forEach((item, index) => {
    if (!item.description || item.description.length > 300) wrong.push(['items', index, 'description'])
    for (const name of ['quantity', 'unit_price', 'amount'] as const) number(item[name], 'items', index, name)
  })
  if (wrong.length) throw new Rejected(422, wrong.map((path) => ({ loc: ['body', 'data', ...path] })))
}

const padded = (value: string | null) => {
  if (value === null) return null
  const [whole, part = ''] = value.split('.')
  return `${whole}.${part.padEnd(2, '0')}`
}
const normal = (data: InvoiceData): InvoiceData => ({
  ...data, subtotal: padded(data.subtotal), vat_amount: padded(data.vat_amount), total: padded(data.total),
  items: data.items.map((item): Item => ({ ...item, unit_price: padded(item.unit_price), amount: padded(item.amount) })),
})

function describe(before: InvoiceData, after: InvoiceData): Change[] {
  const changes: Change[] = (['document_type', ...HEADER] as const)
    .filter((name) => before[name] !== after[name])
    .map((name) => ({ field: name, from: before[name], to: after[name] }))
  if (before.items.length !== after.items.length) return [...changes, { field: 'items', from: before.items.length, to: after.items.length }]
  after.items.forEach((item, index) => {
    const old = before.items[index]!
    for (const name of ITEM) if (old[name] !== item[name]) changes.push({ field: name, row: index + 1, from: old[name], to: item[name] })
  })
  return changes
}

/** Corrected values are trusted, but the sums are checked again. */
function correct(documents: Stored[], document: Stored, input: InvoiceData, now: number) {
  validate(input)
  const before = document.data!
  const after = normal(input)
  const changes = describe(before, after)
  if (!changes.length) return
  const edited: Rating = { confidence: 1, edited: true }
  const known = document.fields ?? {}
  const fields: Record<string, Rating & { read?: number }> = {}
  for (const name of HEADER) {
    if (before[name] !== after[name]) fields[name] = edited
    else if (known[name]) fields[name] = known[name]
  }
  // Rows can be added or removed, so a rating follows its row and not its number.
  after.items.forEach((item, index) => (fields[`items.${index}`] = known[`items.${before.items.findIndex((old) => equal(old, item))}`] ?? edited))

  document.data = after
  document.checks = [...runChecks(after, now), ...duplicates(documents, document)]
  const failed = new Set(document.checks.filter((check) => !check.ok).flatMap((check) => check.fields))
  for (const [name, rating] of Object.entries(fields)) {
    if (rating.read !== undefined && !failed.has(name)) fields[name] = { ...rating, confidence: rating.read }
  }
  document.fields = fields
  document.version += 1
  refreshStatus(document)
  document.events.push(event('corrected', now, USER.email, { changes }))
}

function change(documents: Stored[], document: Stored, action: string, body: Body, now: number) {
  if (document.version !== body.version) throw new Rejected(409, 'conflict')
  const open = document.status === 'needs_review' || document.status === 'ready'
  if (action === 'process') {
    if (document.status === 'queued' || document.status === 'approved') throw new Rejected(409, 'closed')
    Object.assign(document, { status: 'queued', ready_at: now + QUEUE_DELAY, version: document.version + 1 })
    document.events.push(event('requeued', now, USER.email))
    return
  }
  if (!open) throw new Rejected(409, 'closed')
  if (action === 'save' || action === 'approve') correct(documents, document, body.data!, now)
  if (action === 'save') return
  if (action === 'approve') {
    if (REQUIRED.some((name) => document.data![name] === null)) throw new Rejected(422, 'missing_fields')
    if (document.checks!.some((check) => !check.ok) && !body.accept_warnings) throw new Rejected(409, 'checks_failed')
  }
  document.status = action === 'approve' ? 'approved' : 'rejected'
  document.version += 1
  document.events.push(event(document.status, now, USER.email))
}

function list(documents: Stored[], query: URLSearchParams): DocumentList {
  const text = (query.get('q') ?? '').trim().toLowerCase()
  const found = documents.filter((item) => !text || [item.file_name, item.data?.supplier_name, item.data?.number].some((value) => value?.toLowerCase().includes(text)))
  const status = query.get('status')
  const start = (Math.max(1, Number(query.get('page')) || 1) - 1) * PAGE
  return {
    documents: found.filter((item) => !status || item.status === status).sort((a, b) => b.id - a.id).slice(start, start + PAGE),
    counts: Object.fromEntries(STATUSES.map((name) => [name, found.filter((item) => item.status === name).length])) as Record<Status, number>,
    page_size: PAGE,
  }
}

function median(values: number[]): number | null {
  const sorted = values.sort((a, b) => a - b)
  const middle = sorted.length >> 1
  return sorted.length ? Math.round(sorted.length % 2 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2) : null
}

function metrics(documents: Stored[]): Metrics {
  const processed = documents.filter((item) => item.processing_ms !== null)
  const approved = processed.filter((item) => item.status === 'approved' && item.extracted)
  return {
    by_status: list(documents, new URLSearchParams()).counts,
    processed: processed.length,
    without_review: processed.filter((item) => !item.flagged).length,
    median_ms: {
      pdf: median(processed.filter((item) => !item.used_ocr).map((item) => item.processing_ms!)),
      photo: median(processed.filter((item) => item.used_ocr).map((item) => item.processing_ms!)),
    },
    approved: approved.length,
    unchanged: Object.fromEntries([...HEADER, 'items' as const].map((name) => [name, approved.filter((item) => equal(item.extracted![name], item.data![name])).length])),
  }
}

const COLUMNS = {
  invoices: ['id', 'type', 'supplier', 'tax_id', 'number', 'date', 'currency', 'subtotal', 'vat', 'total', 'approved_by'],
  items: ['invoice_id', 'supplier', 'number', 'position', 'description', 'quantity', 'unit_price', 'amount'],
}

/** Approved documents as CSV. Excel runs cells that start with these characters as formulas, so they are quoted. */
export function exportCsv(kind: keyof typeof COLUMNS): string {
  const safe = (value: string | null) => (/^[=+\-@\t\r]/.test(value ?? '') ? `'${value}` : (value ?? ''))
  const rows = read().filter((item) => item.status === 'approved').flatMap(({ id, data }) => {
    const { supplier_name, number, items, ...rest } = data!
    if (kind === 'items') {
      return items.map((item, index) => [String(id), safe(supplier_name), safe(number), String(index + 1), safe(item.description), item.quantity ?? '', item.unit_price ?? '', item.amount ?? ''])
    }
    return [[String(id), rest.document_type, safe(supplier_name), safe(rest.supplier_tax_id), safe(number), rest.issue_date ?? '', rest.currency ?? '', rest.subtotal ?? '', rest.vat_amount ?? '', rest.total ?? '', USER.email]]
  })
  const cell = (value: string) => (/[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value)
  // The mark at the start makes Excel read Cyrillic correctly.
  return `\ufeff${[COLUMNS[kind], ...rows].map((row) => `${row.map(cell).join(',')}\r\n`).join('')}`
}

export function handle(method: string, address: string, body: Body = {}, now = Date.now()): Answer {
  const { pathname: path, searchParams: query } = new URL(address, 'http://demo')
  const documents = read(now)
  if (work(documents, now)) write(documents)
  try {
    if (path === '/me' || path === '/login') return { status: 200, data: USER }
    if (path === '/logout') return { status: 200, data: { ok: true } }
    if (path === '/metrics') return { status: 200, data: metrics(documents) }
    if (path === '/samples' && method === 'GET') return { status: 200, data: RECORDED.map((item) => item.file_name) }
    if (path === '/samples') {
      const known = documents.find((item) => item.file_name === body.name)
      if (known) return { status: 201, data: { id: known.id, created: false } }
      if (!RECORDED.some((item) => item.file_name === body.name)) throw new Rejected(404, 'not_found')
      const added = create(Math.max(0, ...documents.map((item) => item.id)) + 1, body.name!, now)
      added.ready_at = now + QUEUE_DELAY
      documents.push(added)
      write(documents)
      return { status: 201, data: { id: added.id, created: true } }
    }
    if (path === '/documents') {
      if (method === 'POST') throw new Rejected(422, 'demo_upload')
      return { status: 200, data: list(documents, query) }
    }
    const [, id, action] = /^\/documents\/(\d+)(?:\/(approve|reject|process))?$/.exec(path) ?? []
    const document = documents.find((item) => item.id === Number(id))
    if (!document) throw new Rejected(404, 'not_found')
    if (method !== 'GET') {
      change(documents, document, action ?? 'save', body, now)
      write(documents)
    }
    return { status: 200, data: structuredClone(document) }
  } catch (error) {
    if (error instanceof Rejected) return { status: error.status, data: { detail: error.detail } }
    throw error
  }
}
