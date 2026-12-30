import { useId, useState } from 'react'
import { CopyButton } from './CopyButton'

export interface SqlBlockProps {
  sql: string
  /** Heading for the block, e.g. "SQL" or "Blocked SQL". */
  title?: string
  defaultOpen?: boolean
}

export function SqlBlock({ sql, title = 'SQL', defaultOpen = false }: SqlBlockProps) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50">
      <div className="flex items-center justify-between gap-2 px-3 py-1.5">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
          className="flex items-center gap-1 rounded text-sm font-medium text-slate-700 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none"
        >
          <span className={`inline-block transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden="true">
            ▸
          </span>
          {open ? `Hide ${title}` : `Show ${title}`}
        </button>
        <CopyButton text={sql} label="Copy SQL" />
      </div>
      {open && (
        <pre
          id={id}
          className="overflow-x-auto border-t border-slate-200 px-3 py-2 font-mono text-sm leading-relaxed text-slate-800"
        >
          <code>{sql}</code>
        </pre>
      )}
    </div>
  )
}
