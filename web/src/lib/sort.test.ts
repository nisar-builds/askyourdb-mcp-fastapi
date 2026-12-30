import { describe, expect, it } from 'vitest'
import type { Cell } from '../api/types'
import { nextSort, sortRows } from './sort'

const ROWS: Cell[][] = [
  ['Lahore', 120.5],
  ['karachi', 980],
  ['Islamabad', null],
  ['Dubai', 15],
]

describe('sortRows', () => {
  it('keeps the original order without a sort', () => {
    expect(sortRows(ROWS, null)).toBe(ROWS)
  })

  it('sorts numbers by value, not as text', () => {
    const sorted = sortRows(ROWS, { column: 1, direction: 'asc' })
    expect(sorted.map((r) => r[1])).toEqual([15, 120.5, 980, null])
  })

  it('puts empty cells last in both directions', () => {
    const sorted = sortRows(ROWS, { column: 1, direction: 'desc' })
    expect(sorted.map((r) => r[1])).toEqual([980, 120.5, 15, null])
  })

  it('sorts text ignoring case', () => {
    const sorted = sortRows(ROWS, { column: 0, direction: 'asc' })
    expect(sorted.map((r) => r[0])).toEqual(['Dubai', 'Islamabad', 'karachi', 'Lahore'])
  })

  it('sorts numbered labels naturally', () => {
    const rows: Cell[][] = [['Week 10'], ['Week 2'], ['Week 1']]
    expect(sortRows(rows, { column: 0, direction: 'asc' }).flat()).toEqual(['Week 1', 'Week 2', 'Week 10'])
  })

  it('does not change the rows it was given', () => {
    const copy = ROWS.map((r) => [...r])
    sortRows(ROWS, { column: 1, direction: 'asc' })
    expect(ROWS).toEqual(copy)
  })
})

describe('nextSort', () => {
  it('cycles ascending, descending, then off', () => {
    const first = nextSort(null, 2)
    expect(first).toEqual({ column: 2, direction: 'asc' })
    const second = nextSort(first, 2)
    expect(second).toEqual({ column: 2, direction: 'desc' })
    expect(nextSort(second, 2)).toBeNull()
  })

  it('starts ascending on a different column', () => {
    expect(nextSort({ column: 0, direction: 'desc' }, 1)).toEqual({ column: 1, direction: 'asc' })
  })
})
