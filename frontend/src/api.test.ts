import { afterEach, expect, it, vi } from 'vitest'
import { api } from './api'

afterEach(() => vi.unstubAllGlobals())

function answer(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })))
}

it('names the invalid fields', async () => {
  answer(422, { detail: [{ loc: ['body', 'data', 'items', 0, 'amount'] }, { loc: ['body', 'data', 'total'] }] })
  await expect(api.put('/documents/1', {})).rejects.toMatchObject({ message: 'invalid', fields: ['items.0.amount', 'total'] })
})

it('passes the error code of the server on', async () => {
  answer(409, { detail: 'conflict' })
  await expect(api.get('/documents')).rejects.toMatchObject({ message: 'conflict', status: 409 })
})
