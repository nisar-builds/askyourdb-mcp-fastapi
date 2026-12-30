import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { Cell } from '../api/types'
import { ResultTable } from './ResultTable'

const COLUMNS = ['city', 'revenue']
const ROWS: Cell[][] = [
  ['Lahore', 151200],
  ['Karachi', 182400.5],
  ['Quetta', null],
]

function firstColumn() {
  return screen
    .getAllByRole('row')
    .slice(1)
    .map((row) => within(row).getAllByRole('cell')[0].textContent)
}

describe('ResultTable', () => {
  it('shows headers and formatted cells', () => {
    render(<ResultTable columns={COLUMNS} rows={ROWS} />)

    expect(screen.getByRole('columnheader', { name: /city/ })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '182,400.50' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '—' })).toBeInTheDocument()
  })

  it('sorts by a column: ascending, descending, then back', async () => {
    render(<ResultTable columns={COLUMNS} rows={ROWS} />)
    const header = screen.getByRole('button', { name: /revenue/ })

    await userEvent.click(header)
    expect(firstColumn()).toEqual(['Lahore', 'Karachi', 'Quetta'])
    expect(screen.getByRole('columnheader', { name: /revenue/ })).toHaveAttribute('aria-sort', 'ascending')

    await userEvent.click(header)
    expect(firstColumn()).toEqual(['Karachi', 'Lahore', 'Quetta'])
    expect(screen.getByRole('columnheader', { name: /revenue/ })).toHaveAttribute('aria-sort', 'descending')

    await userEvent.click(header)
    expect(firstColumn()).toEqual(['Lahore', 'Karachi', 'Quetta'])
    expect(screen.getByRole('columnheader', { name: /revenue/ })).toHaveAttribute('aria-sort', 'none')
  })

  it('marks masked columns', () => {
    render(<ResultTable columns={['email']} rows={[['***']]} maskedColumns={['email']} />)

    expect(screen.getByRole('columnheader', { name: /email/ })).toHaveTextContent('(masked)')
  })

  it('renders nothing without columns', () => {
    const { container } = render(<ResultTable columns={[]} rows={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
