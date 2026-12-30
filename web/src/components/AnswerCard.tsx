import { lazy, Suspense, type ReactNode } from 'react'
import type { AskResponse } from '../api/types'
import { formatDuration, pluralize } from '../lib/format'
import { CostBadge } from './CostBadge'
import { ResultTable } from './ResultTable'
import { SqlBlock } from './SqlBlock'

// Recharts is most of the bundle, so it loads with the first chart.
const ResultChart = lazy(() => import('./ResultChart').then((m) => ({ default: m.ResultChart })))

const PROVIDER_NAMES: Record<string, string> = { anthropic: 'Claude', openai: 'OpenAI' }

function Notice({ tone, title, children }: { tone: 'amber' | 'slate' | 'red'; title: string; children: ReactNode }) {
  const styles = {
    amber: 'border-amber-300 bg-amber-50 text-amber-900',
    slate: 'border-slate-300 bg-slate-50 text-slate-800',
    red: 'border-red-300 bg-red-50 text-red-900',
  }[tone]
  return (
    <div role="status" className={`rounded-lg border px-4 py-3 ${styles}`}>
      <p className="font-medium">{title}</p>
      <div className="mt-1 text-sm">{children}</div>
    </div>
  )
}

export function AnswerCard({ result }: { result: AskResponse }) {
  const provider = PROVIDER_NAMES[result.provider] ?? result.provider
  const blockedSql = result.blocked?.sql

  return (
    <article className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">{result.question}</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            {provider} · {result.model}
            {result.mode === 'hard' && ' · hard mode'} · {formatDuration(result.duration_ms)}
          </p>
        </div>
        <CostBadge costUsd={result.cost_usd} usage={result.usage} />
      </header>

      {result.status === 'blocked' && result.blocked && (
        <Notice tone="amber" title="Blocked by the safety rules">
          <p>{result.blocked.message}</p>
          <p className="mt-1 font-mono text-xs opacity-75">{result.blocked.code}</p>
        </Notice>
      )}
      {result.status === 'refused' && (
        <Notice tone="slate" title="The model declined this question">
          <p>{result.answer}</p>
        </Notice>
      )}
      {result.status === 'no_answer' && (
        <Notice tone="slate" title="No answer">
          <p>{result.answer}</p>
        </Notice>
      )}
      {result.status === 'error' && (
        <Notice tone="red" title="Something went wrong">
          <p>{result.error?.message ?? result.answer}</p>
        </Notice>
      )}

      {(result.status === 'ok' || result.status === 'blocked') && result.answer && (
        <p className="leading-relaxed whitespace-pre-line text-slate-800">{result.answer}</p>
      )}

      {result.sql && <SqlBlock sql={result.sql} />}
      {!result.sql && blockedSql && <SqlBlock sql={blockedSql} title="blocked SQL" defaultOpen />}

      {result.columns.length > 0 && (
        <section aria-label="Result rows" className="space-y-3">
          {result.chart.type !== 'table' && (
            <Suspense fallback={<div className="h-48 animate-pulse rounded-lg bg-slate-100" aria-hidden="true" />}>
              <ResultChart chart={result.chart} columns={result.columns} rows={result.rows} />
            </Suspense>
          )}
          <ResultTable columns={result.columns} rows={result.rows} maskedColumns={result.masked_columns} />
          <p className="text-xs text-slate-500">
            {pluralize(result.row_count, 'row')}
            {result.truncated && ' · cut off at the row limit, so there may be more'}
            {result.masked_columns.length > 0 && ` · ${result.masked_columns.join(', ')} masked for privacy`}
          </p>
        </section>
      )}
    </article>
  )
}
