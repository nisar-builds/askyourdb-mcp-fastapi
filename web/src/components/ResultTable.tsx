import { useMemo, useState } from 'react'
import type { Cell } from '../api/types'
import { formatCell } from '../lib/format'
import { nextSort, sortRows, type SortState } from '../lib/sort'

export interface ResultTableProps {
  columns: string[]
  rows: Cell[][]
  maskedColumns?: string[]
}

const ARIA_SORT = { asc: 'ascending', desc: 'descending' } as const

export function ResultTable({ columns, rows, maskedColumns = [] }: ResultTableProps) {
  const [sort, setSort] = useState<SortState | null>(null)
  const sorted = useMemo(() => sortRows(rows, sort), [rows, sort])

  // A column is right-aligned when every value in it is a number.
  const numeric = useMemo(
    () => columns.map((_, i) => rows.length > 0 && rows.every((r) => r[i] === null || typeof r[i] === 'number')),
    [columns, rows],
  )

  if (columns.length === 0) return null

  return (
    <div className="max-h-[28rem] overflow-auto rounded-lg border border-slate-200">
      <table className="w-full border-collapse text-sm">
        <thead className="sticky top-0 bg-slate-100">
          <tr>
            {columns.map((name, i) => {
              const active = sort?.column === i ? sort : null
              return (
                <th
                  key={`${i}:${name}`}
                  scope="col"
                  aria-sort={active ? ARIA_SORT[active.direction] : 'none'}
                  className={`border-b border-slate-200 p-0 font-medium text-slate-700 ${numeric[i] ? 'text-right' : 'text-left'}`}
                >
                  <button
                    type="button"
                    onClick={() => setSort(nextSort(sort, i))}
                    className={`flex w-full items-center gap-1 px-3 py-2 hover:bg-slate-200 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none ${numeric[i] ? 'justify-end' : ''}`}
                  >
                    {name}
                    {maskedColumns.includes(name) && <span className="text-xs font-normal text-amber-700">(masked)</span>}
                    <span aria-hidden="true" className="w-3 text-slate-500">
                      {active?.direction === 'asc' ? '▲' : active?.direction === 'desc' ? '▼' : ''}
                    </span>
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, r) => (
            <tr key={r} className="odd:bg-white even:bg-slate-50">
              {row.map((value, i) => (
                <td
                  key={i}
                  className={`border-b border-slate-100 px-3 py-1.5 whitespace-nowrap ${numeric[i] ? 'text-right tabular-nums' : ''} ${value === null ? 'text-slate-400' : 'text-slate-800'}`}
                >
                  {formatCell(value)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
