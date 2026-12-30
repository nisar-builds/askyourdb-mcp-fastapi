import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Line,
  LineChart,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from 'recharts'
import { useId } from 'react'
import type { Cell, Chart } from '../api/types'
import { formatTick, formatValue, toChartModel, type ChartModel } from '../lib/chart'

// One series, so one color: teal-600 passes the contrast and chroma checks on white.
const SERIES = '#0d9488'
const GRID = '#e2e8f0'
const AXIS_TEXT = '#64748b'
const SURFACE = '#ffffff'

const BAR_SIZE = 20
const ROW_HEIGHT = 32
// Past this many bars, the values are left to the tooltip and the table.
const MAX_BAR_LABELS = 15
const MAX_LINE_DOTS = 24

export interface ResultChartProps {
  chart: Chart
  columns: string[]
  rows: Cell[][]
}

function ChartTooltip({ active, payload, label, kind }: TooltipContentProps & { kind: ChartModel['kind'] }) {
  const value = payload?.[0]?.value
  if (!active || typeof value !== 'number') return null
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm shadow-md">
      <p className="font-semibold text-slate-900 tabular-nums">{formatValue(value, kind)}</p>
      <p className="text-slate-500">{String(label)}</p>
    </div>
  )
}

export function ResultChart({ chart, columns, rows }: ResultChartProps) {
  const captionId = useId()
  const model = toChartModel(chart, columns, rows)
  if (model === null) return null

  const { kind, points, title } = model
  const max = Math.max(...points.map((p) => Math.abs(p.value)))
  const tick = { fill: AXIS_TEXT, fontSize: 12 }
  const tooltip = (props: TooltipContentProps) => <ChartTooltip {...props} kind={kind} />

  return (
    <figure aria-labelledby={captionId} className="rounded-lg border border-slate-200 bg-white p-3">
      <figcaption id={captionId} className="mb-2 text-sm font-medium text-slate-700 first-letter:uppercase">{title}</figcaption>

      {kind === 'line' ? (
        <LineChart
          responsive
          data={points}
          margin={{ top: 8, right: 16, bottom: 0, left: 0 }}
          style={{ width: '100%', height: 280 }}
          accessibilityLayer
        >
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={tick} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={16} />
          <YAxis
            tick={tick}
            tickLine={false}
            axisLine={false}
            width={56}
            tickFormatter={(v: number) => formatTick(v, max)}
          />
          <Tooltip content={tooltip} cursor={{ stroke: AXIS_TEXT, strokeWidth: 1 }} />
          <Line
            dataKey="value"
            type="monotone"
            stroke={SERIES}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            dot={points.length <= MAX_LINE_DOTS ? { r: 4, fill: SERIES, stroke: SURFACE, strokeWidth: 2 } : false}
            activeDot={{ r: 5, fill: SERIES, stroke: SURFACE, strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </LineChart>
      ) : (
        // Horizontal bars: category names like cities and products stay readable.
        <BarChart
          responsive
          data={points}
          layout="vertical"
          margin={{ top: 0, right: 56, bottom: 0, left: 0 }}
          style={{ width: '100%', height: points.length * ROW_HEIGHT + 32 }}
          accessibilityLayer
        >
          <CartesianGrid stroke={GRID} horizontal={false} />
          <XAxis
            type="number"
            tick={tick}
            tickLine={false}
            axisLine={false}
            tickFormatter={(v: number) => (kind === 'share' ? formatValue(v, kind) : formatTick(v, max))}
          />
          <YAxis
            type="category"
            dataKey="label"
            tick={tick}
            tickLine={false}
            axisLine={{ stroke: GRID }}
            width={140}
            interval={0}
            tickFormatter={(v: string) => (v.length > 20 ? `${v.slice(0, 19)}…` : v)}
          />
          <Tooltip content={tooltip} cursor={{ fill: '#f1f5f9' }} />
          <Bar dataKey="value" fill={SERIES} barSize={BAR_SIZE} radius={[0, 4, 4, 0]} isAnimationActive={false}>
            {points.length <= MAX_BAR_LABELS && (
              <LabelList
                dataKey="value"
                position="right"
                fill="#334155"
                fontSize={12}
                formatter={(v) => (typeof v === 'number' ? formatValue(v, kind) : '')}
              />
            )}
          </Bar>
        </BarChart>
      )}
    </figure>
  )
}
