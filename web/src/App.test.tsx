import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import App from './App'
import type { HistoryItem } from './api/types'
import { fakeApi, gate } from './test/fakeApi'
import { BLOCKED_RESULT, makeResult } from './test/fixtures'

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

function item(id: number, question: string, extra: Partial<HistoryItem> = {}): HistoryItem {
  return {
    id,
    created_at: new Date().toISOString(),
    question,
    provider: 'anthropic',
    model: 'claude-haiku-5-5',
    mode: 'normal',
    status: 'ok',
    row_count: 3,
    cost_usd: 0.0003,
    duration_ms: 4000,
    ...extra,
  }
}

async function askQuestion(text: string) {
  await userEvent.type(screen.getByRole('textbox', { name: 'Your question' }), text)
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

describe('App', () => {
  it('shows a loading card, then the answer, and adds it to the history', async () => {
    const answer = gate()
    let saved: HistoryItem[] = []
    fakeApi({
      'GET /history': () => saved,
      'POST /ask': async () => {
        await answer.promise
        saved = [item(7, 'Top 5 cities by revenue last quarter')]
        return makeResult({ id: 7 })
      },
    })
    renderApp()
    expect(await screen.findByText('Questions you ask show up here.')).toBeInTheDocument()

    await askQuestion('Top 5 cities by revenue last quarter')
    expect(await screen.findByText(/running queries/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Asking…' })).toBeDisabled()

    answer.open()

    expect(await screen.findByText(/Karachi leads/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
    const sidebar = screen.getByRole('navigation', { name: 'Past questions' })
    const entry = await within(sidebar).findByRole('button', { name: /Top 5 cities/ })
    expect(entry).toHaveAttribute('aria-current', 'true')
  })

  it('opens a past question from the sidebar', async () => {
    fakeApi({
      'GET /history': () => [item(3, 'Delete all orders', { status: 'blocked' }), item(2, 'Monthly revenue')],
      'GET /history/3': () => ({ ...BLOCKED_RESULT, id: 3, created_at: new Date().toISOString() }),
    })
    renderApp()

    const sidebar = await screen.findByRole('navigation', { name: 'Past questions' })
    const past = await within(sidebar).findByRole('button', { name: /Delete all orders/ })
    expect(past).toHaveTextContent('blocked')
    await userEvent.click(past)

    expect(await screen.findByText('Blocked by the safety rules')).toBeInTheDocument()
    expect(screen.getByText(/this is a DELETE statement/)).toBeInTheDocument()
  })

  it('shows what to fix when the provider is not set up', async () => {
    fakeApi({
      'GET /history': () => [],
      'POST /ask': () => ({
        status: 503,
        body: { detail: { code: 'not_configured', message: 'Set OPENAI_API_KEY in .env to use OpenAI.' } },
      }),
    })
    renderApp()

    await askQuestion('Top products')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Provider not set up')
    expect(alert).toHaveTextContent('Set OPENAI_API_KEY in .env')
  })

  it('still shows an answer that could not be saved', async () => {
    fakeApi({
      'GET /history': () => [],
      'POST /ask': () => makeResult({ id: null }),
    })
    renderApp()

    await askQuestion('Top 5 cities by revenue last quarter')

    expect(await screen.findByText(/Karachi leads/)).toBeInTheDocument()
  })

  it('says so when the history cannot be loaded', async () => {
    fakeApi({ 'GET /history': () => ({ status: 500, body: { detail: 'boom' } }) })
    renderApp()

    expect(await screen.findByText(/Couldn't load the history/)).toBeInTheDocument()
  })
})
