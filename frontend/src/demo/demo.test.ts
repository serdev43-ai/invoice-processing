import { beforeEach, expect, test } from 'vitest'
import type { DocumentDetails, DocumentList, Metrics } from '../types'
import { exportCsv, handle } from './backend'
import { dedupeKey, runChecks, text, units } from './checks'
import { RECORDED, reset } from './store'

const NOW = Date.parse('2026-12-24T10:00:00Z')
beforeEach(reset)

const get = <T>(path: string, now = NOW) => handle('GET', path, {}, now).data as T
const documents = (query = '') => get<DocumentList>(`/documents?${query}`)
const open = (file: string) => get<DocumentDetails>(`/documents/${documents(`q=${file}`).documents[0]!.id}`)
const send = (item: DocumentDetails, action: string, body = {}) =>
  handle(action ? 'POST' : 'PUT', `/documents/${item.id}${action && `/${action}`}`, { version: item.version, data: item.data!, ...body }, NOW)

// The expected values were written by backend/app/checks.py.
test.each(RECORDED.map((item) => [item.file_name, item] as const))('checks %s like the server', (_, item) => {
  expect(runChecks(item.data, NOW)).toEqual(item.checks)
})

test('counts money without floating point', () => {
  expect(text(units('0.1') + units('0.2'))).toBe('0.30')
  expect([text(units('-1234.5')), text(units('7')), text(units('1.2345'))]).toEqual(['-1234.50', '7.00', '1.2345'])
  expect(dedupeKey(RECORDED[0]!.data)).toBe('40123456:cф1024:2026')
})

test('the first documents are processed and a sample goes through the queue', () => {
  expect(documents().documents).toHaveLength(12)
  const { data } = handle('POST', '/samples', { name: '04-pl-druk.pdf' }, NOW)
  expect(data).toEqual({ id: 13, created: true })
  expect(handle('POST', '/samples', { name: '04-pl-druk.pdf' }, NOW).data).toEqual({ id: 13, created: false })
  expect(get<DocumentDetails>('/documents/13').status).toBe('queued')
  expect(get<DocumentDetails>('/documents/13', NOW + 5000)).toMatchObject({ status: 'ready', version: 2 })
})

test('a wrong sum has to be confirmed or corrected', () => {
  const item = open('05-uk')
  expect(item.status).toBe('needs_review')
  expect(send(item, 'approve')).toEqual({ status: 409, data: { detail: 'checks_failed' } })

  const { values } = item.checks!.find((check) => !check.ok)!
  const fixed = send(item, '', { data: { ...item.data!, subtotal: values.expected } }).data as DocumentDetails
  expect(fixed.events.at(-1)!.details!.changes).toEqual([{ field: 'subtotal', from: values.printed, to: values.expected }])
  expect(fixed.fields!.subtotal).toEqual({ confidence: 1, edited: true })
  expect(send(item, 'approve')).toEqual({ status: 409, data: { detail: 'conflict' } })
})

test('an approved document is closed, exported and counted', () => {
  const item = open('01-uk')
  expect(send(item, 'approve').data).toMatchObject({ status: 'approved' })
  expect(send(open('01-uk'), 'reject')).toEqual({ status: 409, data: { detail: 'closed' } })
  expect(exportCsv('invoices').split('\r\n')[1]).toContain('ТОВ «Паперовий Світ»')
  expect(exportCsv('items').trim().split('\r\n')).toHaveLength(1 + item.data!.items.length)
  expect(get<Metrics>('/metrics')).toMatchObject({ approved: 1, processed: 12, unchanged: { total: 1 } })
})

test('a rejected document can be processed again, a copy is noticed', () => {
  const item = open('01-uk')
  send(item, 'reject')
  expect(send(open('01-uk'), 'process').data).toMatchObject({ status: 'queued' })

  const other = open('02-en')
  const { supplier_tax_id, number, issue_date } = open('03-de').data!
  const copy = send(other, '', { data: { ...other.data!, supplier_tax_id, number, issue_date } }).data as DocumentDetails
  expect(copy.checks!.at(-1)).toMatchObject({ code: 'duplicate', ok: false })
})

test('wrong input is refused with the names of fields', () => {
  const item = open('01-uk')
  const answer = send(item, '', { data: { ...item.data!, total: 'abc', currency: 'грн' } })
  expect(answer).toEqual({ status: 422, data: { detail: [{ loc: ['body', 'data', 'total'] }, { loc: ['body', 'data', 'currency'] }] } })
  expect(handle('POST', '/documents', {}, NOW)).toEqual({ status: 422, data: { detail: 'demo_upload' } })
})
