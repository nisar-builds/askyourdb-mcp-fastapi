import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { BLOCKED_RESULT, makeResult } from '../test/fixtures'
import { AnswerCard } from './AnswerCard'

describe('AnswerCard', () => {
  it('shows the answer, the SQL toggle and the rows', () => {
    render(<AnswerCard result={makeResult()} />)

    expect(screen.getByRole('heading', { name: 'Top 5 cities by revenue last quarter' })).toBeInTheDocument()
    expect(screen.getByText(/Karachi leads/)).toBeInTheDocument()
    expect(screen.getByText(/Claude · claude-haiku-5-5/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show SQL' })).toBeInTheDocument()
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(screen.getByText('3 rows')).toBeInTheDocument()
  })

  it('shows the safety reason and the blocked SQL for a blocked question', () => {
    render(<AnswerCard result={BLOCKED_RESULT} />)

    const notice = screen.getByRole('status')
    expect(notice).toHaveTextContent('Blocked by the safety rules')
    expect(notice).toHaveTextContent('Only SELECT queries are allowed; this is a DELETE statement.')
    expect(screen.getByText('DELETE FROM orders')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('notes truncated results and masked columns', () => {
    render(<AnswerCard result={makeResult({ truncated: true, row_count: 200, masked_columns: ['email'] })} />)

    expect(screen.getByText(/200 rows · cut off at the row limit/)).toHaveTextContent('email masked for privacy')
  })

  it('explains a refusal', () => {
    render(<AnswerCard result={makeResult({ status: 'refused', answer: 'The model declined.', sql: null, columns: [], rows: [] })} />)

    expect(screen.getByRole('status')).toHaveTextContent('The model declined this question')
  })

  it('marks hard mode', () => {
    render(<AnswerCard result={makeResult({ mode: 'hard', provider: 'openai', model: 'gpt-6.2-sol' })} />)

    expect(screen.getByText(/OpenAI · gpt-6.2-sol · hard mode/)).toBeInTheDocument()
  })
})
