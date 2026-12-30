export function LoadingCard({
  question,
  message = 'Looking at the schema and running queries. This can take a few seconds.',
}: {
  question?: string
  message?: string
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      {question && <p className="text-lg font-semibold text-slate-900">{question}</p>}
      <div className="mt-3 flex items-center gap-3 text-sm text-slate-600">
        <span
          aria-hidden="true"
          className="size-4 animate-spin rounded-full border-2 border-teal-700 border-t-transparent"
        />
        {message}
      </div>
      <div aria-hidden="true" className="mt-4 space-y-2">
        <div className="h-3 w-3/4 animate-pulse rounded bg-slate-100" />
        <div className="h-3 w-1/2 animate-pulse rounded bg-slate-100" />
        <div className="h-24 animate-pulse rounded bg-slate-100" />
      </div>
    </div>
  )
}
