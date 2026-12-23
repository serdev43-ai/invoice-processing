import { describe, expect, it } from 'vitest'
import { money, normalizeAmount, seconds } from './format'

describe('normalizeAmount', () => {
  it.each([
    ['1 234,50', '1234.50'],
    ['1,234.50', '1234.50'],
    ['1.234,50', '1234.50'],
    ['12', '12'],
    ['', null],
    ['abc', 'abc'],
  ])('%s', (typed, sent) => expect(normalizeAmount(typed)).toBe(sent))
})

it('shows nothing for a missing amount', () => {
  expect(money(null, 'UAH')).toBe('')
  expect(money('1234.5', 'UAH')).toContain('UAH')
})

it('never shows zero seconds', () => {
  expect(seconds(2)).toMatch(/^0[.,]01$/)
  expect(seconds(48)).toMatch(/^0[.,]05$/)
  expect(seconds(1940)).toMatch(/^1[.,]9$/)
})
