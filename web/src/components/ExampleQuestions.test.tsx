import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ExampleQuestions } from './ExampleQuestions'

const QUESTIONS = ['Top 5 cities by revenue last quarter', 'Delete all orders']

describe('ExampleQuestions', () => {
  it('shows one button per question, in order', () => {
    render(<ExampleQuestions questions={QUESTIONS} onPick={() => {}} />)

    const buttons = screen.getAllByRole('button')
    expect(buttons.map((b) => b.textContent)).toEqual(QUESTIONS)
  })

  it('calls onPick with the question that was clicked', async () => {
    const onPick = vi.fn()
    render(<ExampleQuestions questions={QUESTIONS} onPick={onPick} />)

    await userEvent.click(screen.getByRole('button', { name: 'Delete all orders' }))

    expect(onPick).toHaveBeenCalledTimes(1)
    expect(onPick).toHaveBeenCalledWith('Delete all orders')
  })

  it('does not submit a form it sits in', async () => {
    const onSubmit = vi.fn((event: SubmitEvent) => event.preventDefault())
    render(
      <form onSubmit={(e) => onSubmit(e.nativeEvent as SubmitEvent)}>
        <ExampleQuestions questions={QUESTIONS} onPick={() => {}} />
      </form>,
    )

    await userEvent.click(screen.getByRole('button', { name: QUESTIONS[0] }))

    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('disables every button while a question is running', async () => {
    const onPick = vi.fn()
    render(<ExampleQuestions questions={QUESTIONS} onPick={onPick} disabled />)

    for (const button of screen.getAllByRole('button')) {
      expect(button).toBeDisabled()
    }
    await userEvent.click(screen.getByRole('button', { name: QUESTIONS[0] }))
    expect(onPick).not.toHaveBeenCalled()
  })

  it('renders nothing for an empty list', () => {
    const { container } = render(<ExampleQuestions questions={[]} onPick={() => {}} />)

    expect(container).toBeEmptyDOMElement()
  })
})
