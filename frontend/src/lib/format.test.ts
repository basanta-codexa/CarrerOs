import { describe, expect, it } from 'vitest'

import type { StoredJob } from '../api/types'
import {
  applicationStatusLabel,
  companyInitials,
  employmentTypeLabel,
  formatDateRange,
  formatRelativeDate,
  locationLabel,
  segmentLabel,
  seniorityLabel,
  verificationStatusLabel,
  workModeLabel,
} from './format'

function makeJob(overrides: Partial<StoredJob> = {}): StoredJob {
  return {
    id: 1,
    segment: 'startup',
    source: 'ashby:acme',
    external_id: '1',
    company: 'Acme',
    title: 'AI Engineer',
    description: '',
    canonical_url: 'https://example.com/jobs/1',
    location: {
      country: 'India',
      city: 'Bengaluru',
      work_mode: 'remote',
      eligible_countries: [],
      work_authorization_required: null,
      sponsorship_available: null,
      timezone_restrictions: [],
    },
    employment_type: 'full_time',
    seniority: 'unknown',
    published_at: null,
    expires_at: null,
    first_seen_at: '2026-12-01T00:00:00Z',
    last_seen_at: '2026-12-01T00:00:00Z',
    status: 'active',
    ...overrides,
  }
}

describe('labels', () => {
  it('maps enums to human labels', () => {
    expect(segmentLabel('startup')).toBe('Startup')
    expect(segmentLabel('mnc')).toBe('MNC')
    expect(segmentLabel('service_based')).toBe('Service-based')
    expect(segmentLabel(null)).toBe('—')
    expect(workModeLabel('remote')).toBe('Remote')
    expect(workModeLabel('onsite')).toBe('On-site')
    expect(employmentTypeLabel('full_time')).toBe('Full-time')
    expect(employmentTypeLabel('internship')).toBe('Internship')
    expect(seniorityLabel('entry_level')).toBe('Entry level')
    expect(seniorityLabel('lead')).toBe('Lead')
    expect(applicationStatusLabel('ready_for_review')).toBe('Ready for review')
    expect(applicationStatusLabel('approved')).toBe('Approved')
    expect(verificationStatusLabel('extracted_unreviewed')).toBe('Unreviewed')
    expect(verificationStatusLabel('candidate_confirmed')).toBe('Confirmed')
    expect(verificationStatusLabel('rejected')).toBe('Rejected')
  })
})

describe('locationLabel', () => {
  it('prefers city and country', () => {
    expect(locationLabel(makeJob())).toBe('Bengaluru, India')
  })

  it('falls back to whatever is known', () => {
    const cityOnly = makeJob({
      location: {
        country: null,
        city: 'Remote City',
        work_mode: 'unknown',
        eligible_countries: [],
        work_authorization_required: null,
        sponsorship_available: null,
        timezone_restrictions: [],
      },
    })
    expect(locationLabel(cityOnly)).toBe('Remote City')

    const modeOnly = makeJob({
      location: {
        country: null,
        city: null,
        work_mode: 'hybrid',
        eligible_countries: [],
        work_authorization_required: null,
        sponsorship_available: null,
        timezone_restrictions: [],
      },
    })
    expect(locationLabel(modeOnly)).toBe('Hybrid')
  })
})

describe('companyInitials', () => {
  it('takes first letters of the first two words', () => {
    expect(companyInitials('Supabase')).toBe('SU')
    expect(companyInitials('Acme Corp')).toBe('AC')
    expect(companyInitials('  Spaced   Out  ')).toBe('SO')
    expect(companyInitials('')).toBe('?')
  })
})

describe('formatRelativeDate', () => {
  it('renders coarse relative buckets', () => {
    const now = Date.now()
    const minutesAgo = new Date(now - 5 * 60_000).toISOString()
    const hoursAgo = new Date(now - 3 * 3_600_000).toISOString()
    const daysAgo = new Date(now - 2 * 86_400_000).toISOString()
    expect(formatRelativeDate(minutesAgo)).toBe('5m ago')
    expect(formatRelativeDate(hoursAgo)).toBe('3h ago')
    expect(formatRelativeDate(daysAgo)).toBe('2d ago')
  })

  it('handles missing and invalid input', () => {
    expect(formatRelativeDate(null)).toBe('—')
    expect(formatRelativeDate('not-a-date')).toBe('—')
  })
})

describe('formatDateRange', () => {
  it('formats both ends, single ends, and neither', () => {
    expect(formatDateRange('2025-08-01T00:00:00Z', '2025-11-30T00:00:00Z')).toBe(
      'Aug 2025 – Nov 2025',
    )
    expect(formatDateRange('2025-08-01T00:00:00Z', null)).toBe('From Aug 2025')
    expect(formatDateRange(null, '2025-11-30T00:00:00Z')).toBe('Until Nov 2025')
    expect(formatDateRange(null, null)).toBeNull()
  })
})
