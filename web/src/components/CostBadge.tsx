import type { TokenUsage } from '../api/types'

export interface CostBadgeProps {
  /** What the question cost in US dollars, or null when the price isn't known. */
  costUsd: number | null
  /** Tokens used: shown when the mouse is over the badge. */
  usage: TokenUsage
}

export function CostBadge({ costUsd, usage }: CostBadgeProps) {
  const tokens = `${usage.input_tokens} in · ${usage.cache_read_tokens} cached · ${usage.output_tokens} out`

  if (costUsd === null) {
    return (
      <span title={tokens} className="shrink-0 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-500">
        cost unknown
      </span>
    )
  }
  return (
    <span
      title={tokens}
      className="shrink-0 rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-medium text-teal-800 tabular-nums ring-1 ring-teal-700/15"
    >
      {'$' + costUsd.toFixed(4)}
    </span>
  )
}
