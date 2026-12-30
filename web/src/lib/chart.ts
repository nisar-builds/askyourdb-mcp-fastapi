import type { Cell, Chart } from '../api/types'

export interface ChartPoint {
  label: string
  value: number
}

export interface ChartModel {
  /** Pie answers are drawn as bars of each part's share: easier to compare than slices. */
  kind: 'bar' | 'line' | 'share'
  title: string
  points: ChartPoint[]
}

const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })
const full = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 })

function humanize(column: string): string {
  return column.replace(/_/g, ' ')
}

/** Turn the API's columns, rows and chart choice into points, or null when there's nothing to draw. */
export function toChartModel(chart: Chart, columns: string[], rows: Cell[][]): ChartModel | null {
  if (chart.type === 'table' || chart.x === null || chart.y === null) return null
  const xi = columns.indexOf(chart.x)
  const yi = columns.indexOf(chart.y)
  if (xi < 0 || yi < 0) return null

  const points: ChartPoint[] = []
  for (const row of rows) {
    const value = row[yi]
    if (typeof value !== 'number') continue
    points.push({ label: row[xi] === null ? '—' : String(row[xi]), value })
  }
  if (points.length < 2) return null

  const y = humanize(chart.y)
  const x = humanize(chart.x)
  if (chart.type === 'pie') {
    const total = points.reduce((sum, p) => sum + p.value, 0)
    if (total <= 0 || points.some((p) => p.value < 0)) return null
    return {
      kind: 'share',
      title: `Share of ${y} by ${x}`,
      points: points.map((p) => ({ label: p.label, value: p.value / total })),
    }
  }
  return { kind: chart.type, title: `${y} by ${x}`, points }
}

/** Axis ticks: in full under 10,000, compact (12K, 1.5M) from there on. */
export function formatTick(value: number, max: number): string {
  return Math.abs(max) >= 10_000 ? compact.format(value) : full.format(value)
}

export function formatValue(value: number, kind: ChartModel['kind']): string {
  return kind === 'share' ? percent.format(value) : full.format(value)
}
