import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AskForm } from './AskForm'

// ExampleQuestions has its own tests; here a stand-in picks the first question.
vi.mock('./ExampleQuestions', () => ({
  ExampleQuestions: ({ questions, onPick }: { questions: string[]; onPick: (q: string) => void }) => (
    <button type="button" onClick={() => onPick(questions[0])}>
      example
    </button>
  ),
}))

function setup(props: Partial<Parameters<typeof AskForm>[0]> = {}) {
  const onAsk = vi.fn()
  render(<AskForm onAsk={onAsk} isPending={false} examples={['Top 5 cities by revenue']} {...props} />)
  return { onAsk, box: screen.getByRole('textbox', { name: 'Your question' }) }
}

describe('AskForm', () => {
  it('asks Claude in normal mode by default', async () => {
    const { onAsk, box } = setup()

    await userEvent.type(box, '  Top products?  ')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))

    expect(onAsk).toHaveBeenCalledWith({ question: 'Top products?', provider: 'anthropic', mode: 'normal' })
  })

  it('sends the chosen provider and hard mode', async () => {
    const { onAsk, box } = setup()

    await userEvent.click(screen.getByRole('radio', { name: 'OpenAI' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Hard question/ }))
    await userEvent.type(box, 'Revenue by month')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))

    expect(onAsk).toHaveBeenCalledWith({ question: 'Revenue by month', provider: 'openai', mode: 'hard' })
  })

  it('asks on Enter and adds a line on Shift+Enter', async () => {
    const { onAsk, box } = setup()

    await userEvent.type(box, 'line one{Shift>}{Enter}{/Shift}line two')
    expect(onAsk).not.toHaveBeenCalled()
    expect(box).toHaveValue('line one\nline two')

    await userEvent.type(box, '{Enter}')
    expect(onAsk).toHaveBeenCalledWith(expect.objectContaining({ question: 'line one\nline two' }))
  })

  it('does not send a blank question', async () => {
    const { onAsk, box } = setup()

    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
    await userEvent.type(box, '   {Enter}')

    expect(onAsk).not.toHaveBeenCalled()
  })

  it('blocks a second question while one is running', async () => {
    const { onAsk, box } = setup({ isPending: true })

    await userEvent.type(box, 'Another one{Enter}')

    expect(screen.getByRole('button', { name: 'Asking…' })).toBeDisabled()
    expect(onAsk).not.toHaveBeenCalled()
  })

  it('fills in and asks an example question', async () => {
    const { onAsk, box } = setup()

    await userEvent.click(screen.getByRole('button', { name: 'example' }))

    expect(box).toHaveValue('Top 5 cities by revenue')
    expect(onAsk).toHaveBeenCalledWith({ question: 'Top 5 cities by revenue', provider: 'anthropic', mode: 'normal' })
  })
})
