// Shapes returned by the FastAPI backend (see src/askyourdb/llm/agent.py).

export type Provider = 'anthropic' | 'openai'
export type Mode = 'normal' | 'hard'
export type AskStatus = 'ok' | 'blocked' | 'no_answer' | 'refused' | 'error'
export type ChartType = 'bar' | 'line' | 'pie' | 'table'
export type Cell = string | number | boolean | null

export interface AskRequest {
  question: string
  provider?: Provider
  mode?: Mode
}

export interface TokenUsage {
  input_tokens: number
  cache_write_tokens: number
  cache_read_tokens: number
  output_tokens: number
}

export interface Chart {
  type: ChartType
  x: string | null
  y: string | null
}

export interface ToolCallRecord {
  name: string
  arguments: Record<string, unknown>
  status: 'ok' | 'blocked' | 'error' | 'skipped'
  code: string | null
  message: string | null
  sql: string | null
  row_count: number | null
  duration_ms: number
}

export interface Problem {
  code: string
  message: string
  sql?: string | null
}

export interface AskResponse {
  id: number | null
  question: string
  provider: string
  model: string
  mode: Mode
  status: AskStatus
  answer: string
  sql: string | null
  columns: string[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  masked_columns: string[]
  chart: Chart
  usage: TokenUsage
  cost_usd: number | null
  duration_ms: number
  tool_calls: ToolCallRecord[]
  blocked: Problem | null
  error: Problem | null
}

/** One row of GET /history: enough for the sidebar. */
export interface HistoryItem {
  id: number
  created_at: string
  question: string
  provider: string
  model: string
  mode: Mode
  status: AskStatus
  row_count: number
  cost_usd: number | null
  duration_ms: number
}

/** GET /history/{id}: the full saved answer. */
export interface HistoryEntry extends Omit<AskResponse, 'id'> {
  id: number
  created_at: string
}
