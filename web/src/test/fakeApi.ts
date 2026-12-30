import { vi } from 'vitest'

type Handler = (init?: RequestInit) => unknown | Promise<unknown>

export interface Reply {
  status?: number
  body: unknown
}

/**
 * Stub fetch with one handler per "METHOD /path". A handler returns the JSON body,
 * or { status, body } for an error. Unmatched calls fail the test loudly.
 */
export function fakeApi(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const key = `${init?.method ?? 'GET'} ${url.pathname}`
    const handler = routes[key]
    if (!handler) throw new Error(`No fake route for ${key}`)
    const result = await handler(init)
    const reply: Reply =
      result !== null && typeof result === 'object' && 'body' in result && 'status' in result
        ? (result as Reply)
        : { status: 200, body: result }
    return new Response(JSON.stringify(reply.body), { status: reply.status ?? 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** A promise you resolve from the test, to hold a request open. */
export function gate() {
  let open: () => void = () => {}
  const promise = new Promise<void>((resolve) => (open = resolve))
  return { promise, open }
}
