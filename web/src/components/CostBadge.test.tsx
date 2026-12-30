import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { TokenUsage } from '../api/types'
import { CostBadge } from './CostBadge'

const USAGE: TokenUsage = { input_tokens: 1200, cache_write_tokens: 0, cache_read_tokens: 3400, output_tokens: 310 }

describe('CostBadge', () => {
  it('shows the cost in dollars with 4 decimals', () => {
    render(<CostBadge costUsd={0.000312} usage={USAGE} />)

    expect(screen.getByText('$0.0003')).toBeInTheDocument()
  })

  it('rounds to the nearest 4th decimal', () => {
    render(<CostBadge costUsd={0.01236} usage={USAGE} />)

    expect(screen.getByText('$0.0124')).toBeInTheDocument()
  })

  it('says "cost unknown" when there is no price', () => {
    render(<CostBadge costUsd={null} usage={USAGE} />)

    expect(screen.getByText('cost unknown')).toBeInTheDocument()
  })

  it('lists the tokens in a tooltip', () => {
    render(<CostBadge costUsd={0.000312} usage={USAGE} />)

    expect(screen.getByText('$0.0003')).toHaveAttribute('title', '1200 in · 3400 cached · 310 out')
  })
})
