import type { AskRequest, AskResponse, HistoryEntry, HistoryItem } from './types'

/** A failed API call, with the backend's error code and message when it sent one. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

// FastAPI puts errors in `detail`: an object {code, message} for our own
// errors, or a list of field issues for a 422.
export function errorFromBody(status: number, body: unknown): ApiError {
  const detail = isRecord(body) ? body.detail : undefined
  if (isRecord(detail) && typeof detail.message === 'string') {
    const code = typeof detail.code === 'string' ? detail.code : 'error'
    return new ApiError(status, code, detail.message)
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const issue = detail[0] as ValidationIssue
    const field = issue.loc?.filter((part) => part !== 'body').join('.')
    const message = field ? `${field}: ${issue.msg ?? 'invalid'}` : (issue.msg ?? 'Invalid request.')
    return new ApiError(status, 'invalid_request', message)
  }
  if (typeof detail === 'string') {
    return new ApiError(status, 'error', detail)
  }
  return new ApiError(status, 'error', `The server returned ${status}.`)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...init,
      headers: { Accept: 'application/json', ...init?.headers },
    })
  } catch {
    throw new ApiError(0, 'network', "Can't reach the server. Is `uv run askyourdb` running?")
  }

  const text = await response.text()
  let body: unknown = undefined
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = undefined
    }
  }
  if (!response.ok) {
    throw errorFromBody(response.status, body)
  }
  if (body === undefined) {
    throw new ApiError(response.status, 'bad_response', 'The server sent a response that is not JSON.')
  }
  return body as T
}

export function ask(body: AskRequest): Promise<AskResponse> {
  return request<AskResponse>('/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function fetchHistory(limit = 50): Promise<HistoryItem[]> {
  return request<HistoryItem[]>(`/history?limit=${limit}`)
}

export function fetchHistoryEntry(id: number): Promise<HistoryEntry> {
  return request<HistoryEntry>(`/history/${id}`)
}
