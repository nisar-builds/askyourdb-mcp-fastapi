import { ApiError } from '../api/client'

const TITLES: Record<string, string> = {
  not_configured: 'Provider not set up',
  rate_limited: 'Rate limit reached',
  unavailable: 'Provider unavailable',
  network: 'Server not reachable',
  invalid_request: 'Check your question',
}

export function ErrorNotice({ error }: { error: Error }) {
  const code = error instanceof ApiError ? error.code : 'error'
  const title = TITLES[code] ?? 'Something went wrong'

  return (
    <div role="alert" className="rounded-xl border border-red-300 bg-red-50 px-5 py-4 text-red-900">
      <p className="font-medium">{title}</p>
      <p className="mt-1 text-sm">{error.message}</p>
    </div>
  )
}
