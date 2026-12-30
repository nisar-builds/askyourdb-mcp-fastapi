import { useHistory } from '../api/hooks'
import type { AskStatus } from '../api/types'
import { formatWhen } from '../lib/format'

const STATUS_LABELS: Partial<Record<AskStatus, { text: string; className: string }>> = {
  blocked: { text: 'blocked', className: 'bg-amber-100 text-amber-800' },
  refused: { text: 'declined', className: 'bg-slate-200 text-slate-700' },
  no_answer: { text: 'no answer', className: 'bg-slate-200 text-slate-700' },
  error: { text: 'error', className: 'bg-red-100 text-red-800' },
}

const PROVIDER_NAMES: Record<string, string> = { anthropic: 'Claude', openai: 'OpenAI' }

export interface HistorySidebarProps {
  selectedId: number | null
  onSelect: (id: number) => void
}

export function HistorySidebar({ selectedId, onSelect }: HistorySidebarProps) {
  const history = useHistory()

  return (
    <nav aria-label="Past questions" className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <h2 className="border-b border-slate-100 px-4 py-3 text-sm font-semibold text-slate-700">History</h2>

      {history.isPending && (
        <div aria-hidden="true" className="space-y-3 p-4">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-8 animate-pulse rounded bg-slate-100" />
          ))}
        </div>
      )}

      {history.isError && (
        <p role="alert" className="p-4 text-sm text-red-800">
          Couldn't load the history. {history.error.message}
        </p>
      )}

      {history.isSuccess && history.data.length === 0 && (
        <p className="p-4 text-sm text-slate-500">Questions you ask show up here.</p>
      )}

      {history.isSuccess && history.data.length > 0 && (
        <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto">
          {history.data.map((item) => {
            const status = STATUS_LABELS[item.status]
            const selected = item.id === selectedId
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onSelect(item.id)}
                  aria-current={selected ? 'true' : undefined}
                  className={`w-full px-4 py-2.5 text-left hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none focus-visible:ring-inset ${selected ? 'bg-teal-50' : ''}`}
                >
                  <span className="line-clamp-2 text-sm text-slate-800">{item.question}</span>
                  <span className="mt-1 flex items-center gap-2 text-xs text-slate-500">
                    {status && <span className={`rounded px-1.5 py-px ${status.className}`}>{status.text}</span>}
                    <span>{PROVIDER_NAMES[item.provider] ?? item.provider}</span>
                    <span aria-hidden="true">·</span>
                    <time dateTime={item.created_at}>{formatWhen(item.created_at)}</time>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </nav>
  )
}
