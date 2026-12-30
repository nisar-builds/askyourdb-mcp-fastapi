import { describe, expect, it, vi } from 'vitest'
import { ApiError, ask, errorFromBody } from './client'

function stubFetch(status: number, body: string) {
  const fetchMock = vi.fn(async () => new Response(body, { status, headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('errorFromBody', () => {
  it('reads our own {code, message} errors', () => {
    const error = errorFromBody(503, { detail: { code: 'not_configured', message: 'Set OPENAI_API_KEY.' } })
    expect(error).toMatchObject({ status: 503, code: 'not_configured', message: 'Set OPENAI_API_KEY.' })
  })

  it('turns a FastAPI 422 into one readable line', () => {
    const body = { detail: [{ loc: ['body', 'question'], msg: 'Value error, question is empty', type: 'value_error' }] }
    expect(errorFromBody(422, body)).toMatchObject({
      code: 'invalid_request',
      message: 'question: Value error, question is empty',
    })
  })

  it('accepts a plain string detail', () => {
    expect(errorFromBody(404, { detail: 'Not Found' }).message).toBe('Not Found')
  })

  it('falls back to the status code', () => {
    expect(errorFromBody(500, undefined).message).toBe('The server returned 500.')
  })
})

describe('ask', () => {
  it('posts the question as JSON', async () => {
    const fetchMock = stubFetch(200, JSON.stringify({ id: 1, answer: 'Karachi' }))

    const result = await ask({ question: 'Top city?', provider: 'openai', mode: 'hard' })

    expect(result).toMatchObject({ id: 1, answer: 'Karachi' })
    const [path, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(path).toBe('/ask')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ question: 'Top city?', provider: 'openai', mode: 'hard' })
  })

  it('throws an ApiError with the server message', async () => {
    stubFetch(429, JSON.stringify({ detail: { code: 'rate_limited', message: 'Slow down.' } }))

    await expect(ask({ question: 'x' })).rejects.toMatchObject({ status: 429, code: 'rate_limited' })
  })

  it('reports a server that is down', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))

    const error = await ask({ question: 'x' }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'network' })
  })

  it('rejects a success that is not JSON', async () => {
    stubFetch(200, '<html>proxy page</html>')

    await expect(ask({ question: 'x' })).rejects.toMatchObject({ code: 'bad_response' })
  })
})
