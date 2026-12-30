import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from './App'
import { BLOCKED_RESULT, makeResult } from './test/fixtures'

function renderApp() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

function respondWith(status: number, body: unknown) {
  let release: () => void = () => {}
  const gate = new Promise<void>((resolve) => (release = resolve))
  const fetchMock = vi.fn(async () => {
    await gate
    return new Response(JSON.stringify(body), { status })
  })
  vi.stubGlobal('fetch', fetchMock)
  return { fetchMock, release }
}

async function askQuestion(text: string) {
  await userEvent.type(screen.getByRole('textbox', { name: 'Your question' }), text)
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

describe('App', () => {
  it('shows a loading card, then the answer', async () => {
    const { release } = respondWith(200, makeResult())
    renderApp()

    await askQuestion('Top 5 cities by revenue last quarter')

    expect(await screen.findByText(/running queries/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Asking…' })).toBeDisabled()

    release()

    expect(await screen.findByText(/Karachi leads/)).toBeInTheDocument()
    expect(screen.queryByText(/running queries/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
  })

  it('shows the safety reason when a query is blocked', async () => {
    const { release } = respondWith(200, BLOCKED_RESULT)
    release()
    renderApp()

    await askQuestion('Delete all orders')

    expect(await screen.findByText('Blocked by the safety rules')).toBeInTheDocument()
    expect(screen.getByText(/Only SELECT queries are allowed/)).toBeInTheDocument()
  })

  it('shows what to fix when the provider is not set up', async () => {
    const { release } = respondWith(503, {
      detail: { code: 'not_configured', message: 'Set OPENAI_API_KEY in .env to use OpenAI.', provider: 'openai' },
    })
    release()
    renderApp()

    await askQuestion('Top products')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Provider not set up')
    expect(alert).toHaveTextContent('Set OPENAI_API_KEY in .env')
  })
})
