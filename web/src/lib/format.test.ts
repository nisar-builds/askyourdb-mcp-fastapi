import { describe, expect, it } from 'vitest'
import { formatCell, formatDuration, pluralize } from './format'

describe('formatCell', () => {
  it.each([
    [null, '—'],
    [true, 'true'],
    [12345, '12,345'],
    [1234.5, '1,234.50'],
    ['Karachi', 'Karachi'],
  ])('formats %s as %s', (value, expected) => {
    expect(formatCell(value)).toBe(expected)
  })
})

describe('formatDuration', () => {
  it('uses ms under a second and seconds above', () => {
    expect(formatDuration(850)).toBe('850 ms')
    expect(formatDuration(4321)).toBe('4.3 s')
  })
})

describe('pluralize', () => {
  it('picks the right form', () => {
    expect(pluralize(1, 'row')).toBe('1 row')
    expect(pluralize(2000, 'row')).toBe('2,000 rows')
  })
})
