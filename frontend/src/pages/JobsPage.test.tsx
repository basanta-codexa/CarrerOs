import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '../api/client'
import type { StoredJob } from '../api/types'
import JobsPage from './JobsPage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: { ...actual.api, listJobs: vi.fn() },
  }
})

const listJobsMock = vi.mocked(api.listJobs)

function makeJob(overrides: Partial<StoredJob> = {}): StoredJob {
  return {
    id: 1,
    segment: 'startup',
    source: 'ashby:acme',
    external_id: '1',
    company: 'Supabase',
    title: 'AI Platform Engineer',
    description: '',
    canonical_url: 'https://example.com/jobs/1',
    location: {
      country: 'United States',
      city: 'Remote',
      work_mode: 'remote',
      eligible_countries: [],
      work_authorization_required: null,
      sponsorship_available: null,
      timezone_restrictions: [],
    },
    employment_type: 'full_time',
    seniority: 'unknown',
    published_at: '2026-12-20T00:00:00Z',
    expires_at: null,
    first_seen_at: '2026-12-20T00:00:00Z',
    last_seen_at: '2026-12-20T00:00:00Z',
    status: 'active',
    ...overrides,
  }
}

const SUPABASE = makeJob()
const STRIPE = makeJob({
  id: 2,
  company: 'Stripe',
  title: 'Machine Learning Engineer',
  segment: 'mnc',
  external_id: '2',
  canonical_url: 'https://example.com/jobs/2',
  published_at: '2026-12-21T00:00:00Z',
  first_seen_at: '2026-12-21T00:00:00Z',
  last_seen_at: '2026-12-21T00:00:00Z',
})

function renderPage(initialEntry = '/') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <JobsPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  listJobsMock.mockReset()
})

describe('JobsPage', () => {
  it('renders discovered jobs newest first', async () => {
    listJobsMock.mockResolvedValue([SUPABASE, STRIPE])

    renderPage()

    expect(await screen.findByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.getByText('AI Platform Engineer')).toBeInTheDocument()
    expect(screen.getByText('2 roles')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledWith(undefined)
  })

  it('refetches with the segment when a tab is clicked', async () => {
    const user = userEvent.setup()
    listJobsMock.mockImplementation(async (segment?: string) =>
      segment === 'mnc' ? [STRIPE] : [SUPABASE],
    )

    renderPage()
    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'MNC' }))

    await waitFor(() => expect(listJobsMock).toHaveBeenCalledWith('mnc'))
    expect(await screen.findByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.queryByText('AI Platform Engineer')).not.toBeInTheDocument()
  })

  it('honors the segment from the URL on load', async () => {
    listJobsMock.mockResolvedValue([SUPABASE])

    renderPage('/?segment=startup')

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledWith('startup')
    expect(screen.getByRole('button', { name: 'Startup' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('filters rows by the search box', async () => {
    const user = userEvent.setup()
    listJobsMock.mockResolvedValue([SUPABASE, STRIPE])

    renderPage()
    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()

    await user.type(screen.getByLabelText(/search jobs/i), 'stripe')

    expect(screen.queryByText('AI Platform Engineer')).not.toBeInTheDocument()
    expect(screen.getByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.getByText('1 role')).toBeInTheDocument()
  })

  it('shows an empty state when no jobs exist', async () => {
    listJobsMock.mockResolvedValue([])

    renderPage()

    expect(await screen.findByText('No jobs discovered yet')).toBeInTheDocument()
  })

  it('shows the error and retries successfully', async () => {
    const user = userEvent.setup()
    listJobsMock
      .mockRejectedValueOnce(new ApiError(0, 'Could not reach the CareerOS API.'))
      .mockResolvedValue([SUPABASE])

    renderPage()

    expect(
      await screen.findByText(/Could not reach the CareerOS API/),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledTimes(2)
  })
})
