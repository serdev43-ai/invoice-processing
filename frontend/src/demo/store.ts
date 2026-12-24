import type { Check, DocumentDetails, DocumentEvent, InvoiceData, Rating } from '../types'
import recorded from './documents.json'

/** What the pipeline read from the files of eval/documents, see eval/record_demo.py. */
export interface Recorded {
  file_name: string
  data: InvoiceData
  fields: Record<string, Rating & { read?: number }>
  checks: Check[]
  pages: number
  used_ocr: boolean
  extractor: string
  attempts: number
  processing_ms: number
}
export const RECORDED = recorded as unknown as Recorded[]

export interface Stored extends DocumentDetails {
  extracted: InvoiceData | null
  /** Went to manual review after processing. */
  flagged: boolean
  /** The moment when the "worker" finishes. */
  ready_at?: number
}

const KEY = 'invoice-processing-demo'
const LIFETIME = 24 * 3600 * 1000
// The same documents as in backend/app/setup.py. The rest is left for the "Try it" list.
const FIRST = ['01', '02', '03', '05', '06', '07', '10', '12', '14', '16', '18', '20']
let memory: { at: number; documents: Stored[] } | undefined

export const event = (kind: string, at: number, actor: string | null = null, details: DocumentEvent['details'] = null): DocumentEvent =>
  ({ kind, actor, details, created_at: new Date(at).toISOString() })

export function create(id: number, file: string, at: number): Stored {
  return {
    id, file_name: file, source: 'sample', sender: null, status: 'queued', data: null, received_at: new Date(at).toISOString(), version: 1, fields: null,
    checks: null, error: null, pages: 0, used_ocr: false, extractor: null, attempts: 0, processing_ms: null, exported_at: null,
    events: [event('received', at)], extracted: null, flagged: false, ready_at: at,
  }
}

export function read(now = Date.now()): Stored[] {
  try {
    memory = JSON.parse(localStorage.getItem(KEY) ?? 'null') ?? undefined
  } catch {
    // Private mode or damaged data: the copy in memory is enough.
  }
  if (!memory || now - memory.at > LIFETIME) {
    const files = RECORDED.filter((item) => FIRST.includes(item.file_name.slice(0, 2)))
    write(files.map((item, index) => create(index + 1, item.file_name, now - (files.length - index) * 37 * 60_000)), now)
  }
  return memory!.documents
}

export function write(documents: Stored[], at = memory?.at ?? Date.now()): void {
  memory = { at, documents }
  try {
    localStorage.setItem(KEY, JSON.stringify(memory))
  } catch {
    // The same as above.
  }
}

export function reset(): void {
  memory = undefined
  try {
    localStorage.removeItem(KEY)
  } catch {
    // The same as above.
  }
}
