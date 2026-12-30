import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import {
  ApplicationStatusBadge,
  EligibilityBadge,
  SegmentBadge,
  VerificationBadge,
  WorkModeBadge,
} from './badges'

describe('badges', () => {
  it('renders segment labels and a dash for untagged', () => {
    render(<SegmentBadge segment="startup" />)
    expect(screen.getByText('Startup')).toBeInTheDocument()
  })

  it('renders a dash for a missing segment', () => {
    render(<SegmentBadge segment={null} />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('renders work mode labels and a dash when unknown', () => {
    const { rerender } = render(<WorkModeBadge mode="remote" />)
    expect(screen.getByText('Remote')).toBeInTheDocument()
    rerender(<WorkModeBadge mode="unknown" />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('maps eligibility statuses and prettifies unknown values', () => {
    const { rerender } = render(<EligibilityBadge status="eligible" />)
    expect(screen.getByText('Eligible')).toBeInTheDocument()
    rerender(<EligibilityBadge status="needs_review" />)
    expect(screen.getByText('Needs review')).toBeInTheDocument()
    rerender(<EligibilityBadge status="ineligible" />)
    expect(screen.getByText('Not eligible')).toBeInTheDocument()
    rerender(<EligibilityBadge status="some_custom_state" />)
    expect(screen.getByText('some custom state')).toBeInTheDocument()
  })

  it('maps application and verification statuses', () => {
    const { rerender } = render(
      <ApplicationStatusBadge status="ready_for_review" />,
    )
    expect(screen.getByText('Ready for review')).toBeInTheDocument()
    rerender(<ApplicationStatusBadge status="approved" />)
    expect(screen.getByText('Approved')).toBeInTheDocument()

    rerender(<VerificationBadge status="extracted_unreviewed" />)
    expect(screen.getByText('Unreviewed')).toBeInTheDocument()
    rerender(<VerificationBadge status="candidate_confirmed" />)
    expect(screen.getByText('Confirmed')).toBeInTheDocument()
  })
})
