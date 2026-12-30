import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ResultChart } from './ResultChart'

const COLUMNS = ['city', 'revenue']
const ROWS = [
  ['Karachi', 300],
  ['Lahore', 100],
]

describe('ResultChart', () => {
  it('titles the chart after its columns', () => {
    render(<ResultChart chart={{ type: 'bar', x: 'city', y: 'revenue' }} columns={COLUMNS} rows={ROWS} />)

    expect(screen.getByRole('figure', { name: 'revenue by city' })).toBeInTheDocument()
  })

  it('calls a pie a share of the total', () => {
    render(<ResultChart chart={{ type: 'pie', x: 'city', y: 'revenue' }} columns={COLUMNS} rows={ROWS} />)

    expect(screen.getByRole('figure', { name: 'Share of revenue by city' })).toBeInTheDocument()
  })

  it('draws nothing when the answer is a table', () => {
    const { container } = render(
      <ResultChart chart={{ type: 'table', x: null, y: null }} columns={COLUMNS} rows={ROWS} />,
    )

    expect(container).toBeEmptyDOMElement()
  })
})
