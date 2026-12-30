import type { Cell } from '../api/types'

const integer = new Intl.NumberFormat('en-US')
const decimal = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function formatCell(value: Cell): string {
  if (value === null) return '—'
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (typeof value === 'number') {
    return Number.isInteger(value) ? integer.format(value) : decimal.format(value)
  }
  return value
}

export function formatDuration(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
}

export function pluralize(count: number, word: string, plural = `${word}s`): string {
  return `${integer.format(count)} ${count === 1 ? word : plural}`
}
