export type Status = 'queued' | 'needs_review' | 'ready' | 'approved' | 'rejected'

export interface User {
  email: string
  demo_mode: boolean
  review_threshold: number
  google_sheets: boolean
}

export interface Item {
  description: string
  quantity: string | null
  unit_price: string | null
  amount: string | null
}

export interface InvoiceData {
  document_type: 'invoice' | 'act'
  supplier_name: string | null
  supplier_tax_id: string | null
  number: string | null
  issue_date: string | null
  currency: string | null
  subtotal: string | null
  vat_amount: string | null
  total: string | null
  items: Item[]
}

export type HeaderField = Exclude<keyof InvoiceData, 'items' | 'document_type'>

export interface Rating {
  confidence: number
  page?: number
  /** Left, top, right and bottom edges, from 0 to 1. */
  box?: [number, number, number, number]
  edited?: boolean
}

export interface Check {
  code: 'missing' | 'date' | 'row' | 'no_items' | 'rows_sum' | 'total' | 'vat' | 'duplicate'
  ok: boolean
  fields: string[]
  values: Record<string, string>
}

export interface DocumentRow {
  id: number
  file_name: string
  source: 'upload' | 'email' | 'sample'
  sender: string | null
  status: Status
  data: InvoiceData | null
  received_at: string
}

export interface Change {
  field: string
  row?: number
  from: string | number | null
  to: string | number | null
}

export interface DocumentEvent {
  kind: string
  actor: string | null
  details: { changes?: Change[] } | null
  created_at: string
}

export interface DocumentDetails extends DocumentRow {
  version: number
  fields: Record<string, Rating> | null
  checks: Check[] | null
  error: string | null
  pages: number
  used_ocr: boolean
  extractor: string | null
  attempts: number
  processing_ms: number | null
  exported_at: string | null
  events: DocumentEvent[]
}

export interface DocumentList {
  documents: DocumentRow[]
  counts: Record<Status, number>
  page_size: number
}

export interface Metrics {
  by_status: Record<Status, number>
  processed: number
  without_review: number
  median_ms: { pdf: number | null; photo: number | null }
  approved: number
  unchanged: Record<string, number>
}
