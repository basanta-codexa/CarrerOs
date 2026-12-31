import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '../api/client'
import type { JobListResponse, StoredJobSummary } from '../api/types'
import JobsPage from './JobsPage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: { ...actual.api, listJobs: vi.fn() },
  }
})

const listJobsMock = vi.mocked(api.listJobs)

function daysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString()
}

function makeJob(overrides: Partial<StoredJobSummary> = {}): StoredJobSummary {
  return {
    id: 1,
    segment: 'startup',
    source: 'ashby:acme',
    external_id: '1',
    company: 'Supabase',
    title: 'AI Platform Engineer',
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
    published_at: daysAgo(2),
    expires_at: null,
    first_seen_at: daysAgo(2),
    last_seen_at: daysAgo(2),
    status: 'active',
    ...overrides,
  }
}

function listResponse(
  items: StoredJobSummary[],
  overrides: Partial<JobListResponse> = {},
): JobListResponse {
  return {
    items,
    total: items.length,
    page: 1,
    page_size: 50,
    pages: items.length > 0 ? 1 : 0,
    all_jobs_total: items.length,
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
  it('renders jobs returned by the API with the default 30-day window', async () => {
    listJobsMock.mockResolvedValue(listResponse([STRIPE, SUPABASE]))

    renderPage()

    expect(await screen.findByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.getByText('AI Platform Engineer')).toBeInTheDocument()
    expect(screen.getByText('2 roles')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledWith({
      segment: undefined,
      q: undefined,
      freshDays: 30,
      page: 1,
      pageSize: 50,
    })
  })

  it('refetches server-side when a segment tab is clicked', async () => {
    const user = userEvent.setup()
    listJobsMock.mockImplementation(async (params) =>
      params?.segment === 'mnc'
        ? listResponse([STRIPE])
        : listResponse([SUPABASE]),
    )

    renderPage()
    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'MNC' }))

    await waitFor(() =>
      expect(listJobsMock).toHaveBeenCalledWith(
        expect.objectContaining({ segment: 'mnc' }),
      ),
    )
    expect(await screen.findByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.queryByText('AI Platform Engineer')).not.toBeInTheDocument()
  })

  it('honors the segment from the URL on load', async () => {
    listJobsMock.mockResolvedValue(listResponse([SUPABASE]))

    renderPage('/?segment=startup')

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledWith(
      expect.objectContaining({ segment: 'startup' }),
    )
    expect(screen.getByRole('button', { name: 'Startup' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('sends a debounced search query to the server', async () => {
    const user = userEvent.setup()
    listJobsMock.mockImplementation(async (params) =>
      params?.q === 'stripe' ? listResponse([STRIPE]) : listResponse([SUPABASE, STRIPE]),
    )

    renderPage()
    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()

    await user.type(screen.getByLabelText(/search jobs/i), 'stripe')

    await waitFor(() =>
      expect(listJobsMock).toHaveBeenCalledWith(
        expect.objectContaining({ q: 'stripe', page: 1 }),
      ),
    )
    expect(await screen.findByText('Machine Learning Engineer')).toBeInTheDocument()
    expect(screen.queryByText('AI Platform Engineer')).not.toBeInTheDocument()
    expect(screen.getByText('1 role')).toBeInTheDocument()
  })

  it('shows an empty state when no jobs exist at all', async () => {
    listJobsMock.mockResolvedValue(
      listResponse([], { all_jobs_total: 0 }),
    )

    renderPage()

    expect(await screen.findByText('No jobs discovered yet')).toBeInTheDocument()
  })

  it('distinguishes filtered-empty from no-jobs and clears filters', async () => {
    const user = userEvent.setup()
    listJobsMock.mockResolvedValue(
      listResponse([], { all_jobs_total: 12 }),
    )

    renderPage('/?segment=mnc')

    expect(await screen.findByText('No jobs match your filters')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))

    await waitFor(() =>
      expect(listJobsMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ segment: undefined, freshDays: undefined }),
      ),
    )
  })

  it('shows the error and retries successfully', async () => {
    const user = userEvent.setup()
    listJobsMock
      .mockRejectedValueOnce(new ApiError(0, 'Could not reach the CareerOS API.'))
      .mockResolvedValue(listResponse([SUPABASE]))

    renderPage()

    expect(
      await screen.findByText(/Could not reach the CareerOS API/),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledTimes(2)
  })

  it('requests an unbounded window when freshness is set to Any time', async () => {
    const user = userEvent.setup()
    listJobsMock.mockResolvedValue(listResponse([SUPABASE]))

    renderPage()
    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText(/freshness/i), 'all')

    await waitFor(() =>
      expect(listJobsMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ freshDays: undefined }),
      ),
    )
  })

  it('honors the fresh=7 URL filter', async () => {
    listJobsMock.mockResolvedValue(listResponse([SUPABASE]))

    renderPage('/?fresh=7')

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenCalledWith(
      expect.objectContaining({ freshDays: 7 }),
    )
  })

  it('paginates using server-provided page counts', async () => {
    const user = userEvent.setup()
    listJobsMock.mockImplementation(async (params) =>
      params?.page === 2
        ? listResponse([makeJob({ id: 3, title: 'Second Page Role' })], {
            page: 2,
            pages: 3,
            total: 120,
            all_jobs_total: 120,
          })
        : listResponse([SUPABASE], {
            page: 1,
            pages: 3,
            total: 120,
            all_jobs_total: 120,
          }),
    )

    renderPage()

    expect(await screen.findByText('AI Platform Engineer')).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Next' }))

    expect(await screen.findByText('Second Page Role')).toBeInTheDocument()
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument()
    expect(listJobsMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2 }),
    )
  })
})
