import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { SqlBlock } from './SqlBlock'

const SQL = 'SELECT city FROM customers LIMIT 5'

describe('SqlBlock', () => {
  it('starts closed and opens on click', async () => {
    render(<SqlBlock sql={SQL} />)
    const toggle = screen.getByRole('button', { name: 'Show SQL' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(SQL)).not.toBeInTheDocument()

    await userEvent.click(toggle)

    expect(screen.getByRole('button', { name: 'Hide SQL' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(SQL)).toBeInTheDocument()
  })

  it('copies the SQL even while closed', async () => {
    const user = userEvent.setup()
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
    render(<SqlBlock sql={SQL} />)

    await user.click(screen.getByRole('button', { name: 'Copy SQL' }))

    expect(writeText).toHaveBeenCalledWith(SQL)
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
  })

  it('says so when the copy fails', async () => {
    const user = userEvent.setup()
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'))
    render(<SqlBlock sql={SQL} />)

    await user.click(screen.getByRole('button', { name: 'Copy SQL' }))

    expect(await screen.findByRole('button', { name: 'Copy failed' })).toBeInTheDocument()
  })
})
