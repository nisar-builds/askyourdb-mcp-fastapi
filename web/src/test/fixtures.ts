import type { AskResponse } from '../api/types'

export function makeResult(overrides: Partial<AskResponse> = {}): AskResponse {
  return {
    id: 7,
    question: 'Top 5 cities by revenue last quarter',
    provider: 'anthropic',
    model: 'claude-haiku-5-5',
    mode: 'normal',
    status: 'ok',
    answer: 'Karachi leads with $182,400, followed by Lahore.',
    sql: 'SELECT customers.city, SUM(orders.total_amount) AS revenue FROM orders JOIN customers ON ... LIMIT 5',
    columns: ['city', 'revenue'],
    rows: [
      ['Karachi', 182400.5],
      ['Lahore', 151200],
      ['Islamabad', 90310.25],
    ],
    row_count: 3,
    truncated: false,
    masked_columns: [],
    chart: { type: 'bar', x: 'city', y: 'revenue' },
    usage: { input_tokens: 1200, cache_write_tokens: 0, cache_read_tokens: 3400, output_tokens: 310 },
    cost_usd: 0.000312,
    duration_ms: 4200,
    tool_calls: [],
    blocked: null,
    error: null,
    ...overrides,
  }
}

export const BLOCKED_RESULT = makeResult({
  question: 'Delete all orders',
  status: 'blocked',
  answer: "I can't change data: this database is read-only.",
  sql: null,
  columns: [],
  rows: [],
  row_count: 0,
  chart: { type: 'table', x: null, y: null },
  blocked: {
    code: 'not_a_select',
    message: 'Only SELECT queries are allowed; this is a DELETE statement.',
    sql: 'DELETE FROM orders',
  },
})
