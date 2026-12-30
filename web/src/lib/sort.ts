import type { Cell } from '../api/types'

export type SortDirection = 'asc' | 'desc'

export interface SortState {
  column: number
  direction: SortDirection
}

const text = new Intl.Collator('en', { numeric: true, sensitivity: 'base' })

/** Compare two cells: numbers by value, text in natural order. */
export function compareCells(a: Cell, b: Cell): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  if (typeof a === 'boolean' && typeof b === 'boolean') return Number(a) - Number(b)
  return text.compare(String(a), String(b))
}

/** A sorted copy of rows. Empty cells always go last, whichever the direction. */
export function sortRows(rows: Cell[][], sort: SortState | null): Cell[][] {
  if (sort === null) return rows
  const { column, direction } = sort
  const sign = direction === 'asc' ? 1 : -1
  return [...rows].sort((left, right) => {
    const a = left[column] ?? null
    const b = right[column] ?? null
    if (a === null || b === null) {
      return a === b ? 0 : a === null ? 1 : -1
    }
    return sign * compareCells(a, b)
  })
}

/** Clicking a header cycles: ascending, descending, back to the original order. */
export function nextSort(current: SortState | null, column: number): SortState | null {
  if (current === null || current.column !== column) return { column, direction: 'asc' }
  if (current.direction === 'asc') return { column, direction: 'desc' }
  return null
}
