import { describe, expect, it } from 'vitest'
import { formatCell, formatDuration, formatWhen, pluralize } from './format'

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

describe('formatWhen', () => {
  const now = new Date('2026-12-30T12:00:00Z')

  it.each([
    ['2026-12-30T11:59:50Z', 'just now'],
    ['2026-12-30T11:55:00Z', '5 minutes ago'],
    ['2026-12-30T09:00:00Z', '3 hours ago'],
    ['2026-12-29T10:00:00Z', 'yesterday'],
    ['2026-12-01T10:00:00Z', '1 Dec 2026'],
  ])('formats %s as %s', (iso, expected) => {
    expect(formatWhen(iso, now)).toBe(expected)
  })
})
