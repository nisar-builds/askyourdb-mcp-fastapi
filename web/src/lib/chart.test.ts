import { describe, expect, it } from 'vitest'
import type { Cell } from '../api/types'
import { formatTick, formatValue, toChartModel } from './chart'

const COLUMNS = ['city', 'total_revenue']
const ROWS: Cell[][] = [
  ['Karachi', 300],
  ['Lahore', 100],
  ['Dubai', 100],
]

describe('toChartModel', () => {
  it('maps the x and y columns to labelled points', () => {
    const model = toChartModel({ type: 'bar', x: 'city', y: 'total_revenue' }, COLUMNS, ROWS)

    expect(model).toEqual({
      kind: 'bar',
      title: 'total revenue by city',
      points: [
        { label: 'Karachi', value: 300 },
        { label: 'Lahore', value: 100 },
        { label: 'Dubai', value: 100 },
      ],
    })
  })

  it('turns a pie into shares of the total', () => {
    const model = toChartModel({ type: 'pie', x: 'city', y: 'total_revenue' }, COLUMNS, ROWS)

    expect(model?.kind).toBe('share')
    expect(model?.points.map((p) => p.value)).toEqual([0.6, 0.2, 0.2])
  })

  it('draws nothing for a table, a missing column or a single point', () => {
    expect(toChartModel({ type: 'table', x: null, y: null }, COLUMNS, ROWS)).toBeNull()
    expect(toChartModel({ type: 'bar', x: 'city', y: 'orders' }, COLUMNS, ROWS)).toBeNull()
    expect(toChartModel({ type: 'line', x: 'city', y: 'total_revenue' }, COLUMNS, ROWS.slice(0, 1))).toBeNull()
  })

  it('skips rows without a number and labels empty categories', () => {
    const rows: Cell[][] = [
      [null, 5],
      ['Lahore', null],
      ['Quetta', 7],
    ]
    const model = toChartModel({ type: 'bar', x: 'city', y: 'total_revenue' }, COLUMNS, rows)

    expect(model?.points).toEqual([
      { label: '—', value: 5 },
      { label: 'Quetta', value: 7 },
    ])
  })

  it('does not draw shares of negative values', () => {
    const rows: Cell[][] = [
      ['a', 5],
      ['b', -2],
    ]
    expect(toChartModel({ type: 'pie', x: 'city', y: 'total_revenue' }, COLUMNS, rows)).toBeNull()
  })
})

describe('formatting', () => {
  it('uses full numbers under 10,000 and compact ones above', () => {
    expect(formatTick(2500, 8000)).toBe('2,500')
    expect(formatTick(25000, 180000)).toBe('25K')
    expect(formatTick(1500000, 2000000)).toBe('1.5M')
  })

  it('shows shares as percentages', () => {
    expect(formatValue(0.256, 'share')).toBe('25.6%')
    expect(formatValue(1234.567, 'bar')).toBe('1,234.57')
  })
})
