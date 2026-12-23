import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { api } from '../api'
import { locale } from '../i18n'
import type { DocumentDetails } from '../types'
import ReviewView from './ReviewView.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

function details(changes: Partial<DocumentDetails> = {}): DocumentDetails {
  return {
    id: 1, file_name: 'a.pdf', source: 'upload', sender: null, status: 'needs_review', received_at: '2026-01-01T10:00:00Z',
    data: {
      total: '11.00', number: '7', document_type: 'invoice', supplier_name: 'Oak', supplier_tax_id: null, issue_date: '2026-01-01', currency: 'GBP',
      subtotal: null, vat_amount: null, items: [{ description: 'Card', quantity: '1', unit_price: '10.00', amount: '10.00' }],
    },
    version: 3, fields: { supplier_name: { confidence: 0.5, page: 1, box: [0, 0, 1, 1] } }, error: null, pages: 1, used_ocr: true,
    checks: [{ code: 'rows_sum', ok: false, fields: ['total'], values: { expected: '10.00', printed: '11.00' } }],
    extractor: 'mock', attempts: 1, processing_ms: 100, exported_at: null, events: [], ...changes,
  }
}

async function open(document: DocumentDetails) {
  vi.spyOn(api, 'get').mockResolvedValue(document)
  const view = mount(ReviewView, { props: { id: 1 }, global: { stubs: { RouterLink: true } } })
  await flushPromises()
  return view
}

beforeEach(() => {
  vi.restoreAllMocks()
  locale.value = 'en'
})

it('explains what is wrong and why a value is doubtful', async () => {
  const view = await open(details())
  expect(view.get('.actions .primary').text()).toBe('Approve anyway')
  expect(view.text()).toContain('The rows add up to 10.00, but 11.00 is printed')
  expect(view.get('#hint-supplier_name').text()).toBe('Hard to read: 50% confidence')
})

it('saves a correction first and approves only when the new values pass the checks', async () => {
  const view = await open(details())
  const corrected = details({ version: 4, status: 'ready', checks: [], data: { ...details().data!, total: '10.00' } })
  const put = vi.spyOn(api, 'put').mockResolvedValue(corrected)
  const post = vi.spyOn(api, 'post').mockResolvedValue(details({ status: 'approved' }))

  await view.get('[data-field="total"]').setValue('10,00')
  await view.get('form').trigger('submit')
  await flushPromises()
  expect(put.mock.calls[0]![1]).toMatchObject({ version: 3, data: { total: '10.00' } })
  expect(post.mock.calls[0]).toMatchObject(['/documents/1/approve', { version: 4, accept_warnings: false }])
})

it('does not approve a correction that still fails', async () => {
  const view = await open(details())
  vi.spyOn(api, 'put').mockResolvedValue(details({ version: 4, data: { ...details().data!, total: '12.00' } }))
  const post = vi.spyOn(api, 'post')
  await view.get('[data-field="total"]').setValue('12')
  await view.get('form').trigger('submit')
  await flushPromises()
  expect(post).not.toHaveBeenCalled()
  expect(view.get('.actions .primary').text()).toBe('Approve anyway')
})
