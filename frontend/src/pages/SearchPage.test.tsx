import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '../api/client'
import type {
  SearchRunStatus,
  SmartSearchResponse,
  SmartSearchRequest,
} from '../api/types'
import SearchPage from './SearchPage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      startSmartSearch: vi.fn(),
      getSmartSearchRun: vi.fn(),
      listSmartSearchRuns: vi.fn(),
      listSources: vi.fn(),
      seedSources: vi.fn(),
    },
  }
})

const startSmartSearchMock = vi.mocked(api.startSmartSearch)
const getSmartSearchRunMock = vi.mocked(api.getSmartSearchRun)
const listSmartSearchRunsMock = vi.mocked(api.listSmartSearchRuns)
const listSourcesMock = vi.mocked(api.listSources)

const RESULT: SmartSearchResponse = {
  profile_version: 1,
  query_source: 'fallback',
  query_model: null,
  query_note: 'Set GROQ_API_KEY for smarter titles.',
  titles: ['AI Engineer'],
  segments: ['startup'],
  seed_registered: 0,
  seed_existing: 0,
  seed_unverified: 0,
  unverified_sources: [],
  fetched: 10,
  new: 3,
  existing: 7,
  closed: 1,
  errors: 0,
  per_source: [
    {
      source_name: 'ashby:acme',
      segment: 'startup',
      fetched: 10,
      new: 3,
      existing: 7,
      closed: 1,
      duplicates_within_run: 0,
      error: null,
    },
  ],
}

function makeRun(overrides: Partial<SearchRunStatus> = {}): SearchRunStatus {
  return {
    id: 4,
    status: 'running',
    attempts: 1,
    request: { segments: ['startup'] },
    result: null,
    error: null,
    created_at: new Date().toISOString(),
    started_at: new Date().toISOString(),
    finished_at: null,
    ...overrides,
  }
}

function renderPage(initialEntry = '/') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <SearchPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  startSmartSearchMock.mockReset()
  getSmartSearchRunMock.mockReset()
  listSmartSearchRunsMock.mockReset()
  listSourcesMock.mockReset()
  listSourcesMock.mockResolvedValue([])
  listSmartSearchRunsMock.mockResolvedValue([])
})

describe('SearchPage', () => {
  it('starts a background run, polls it, and renders the result', async () => {
    const user = userEvent.setup()
    startSmartSearchMock.mockResolvedValue(makeRun({ id: 4, status: 'running' }))
    getSmartSearchRunMock
      .mockResolvedValueOnce(makeRun({ id: 4, status: 'running' }))
      .mockResolvedValue(
        makeRun({ id: 4, status: 'succeeded', result: RESULT }),
      )

    renderPage()

    await user.click(screen.getByRole('button', { name: 'Run smart search' }))

    const payload: SmartSearchRequest = {
      titles: undefined,
      remote_only: false,
      limit: 50,
      segments: ['startup', 'mnc', 'service_based'],
      seed_sources: true,
    }
    expect(startSmartSearchMock).toHaveBeenCalledWith(payload)
    expect(
      await screen.findByText(/Run #4 is .* in the background/),
    ).toBeInTheDocument()
    expect(getSmartSearchRunMock).toHaveBeenCalledWith(4)

    expect(
      await screen.findByRole(
        'link',
        { name: 'View discovered jobs' },
        { timeout: 4000 },
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('Titles searched')).toBeInTheDocument()
    expect(getSmartSearchRunMock.mock.calls.length).toBeGreaterThanOrEqual(2)
  })

  it('resumes a run from the run query parameter', async () => {
    getSmartSearchRunMock.mockResolvedValue(
      makeRun({ id: 7, status: 'succeeded', result: RESULT }),
    )

    renderPage('/?run=7')

    expect(
      await screen.findByRole('link', { name: 'View discovered jobs' }),
    ).toBeInTheDocument()
    expect(getSmartSearchRunMock).toHaveBeenCalledWith(7)
    expect(startSmartSearchMock).not.toHaveBeenCalled()
  })

  it('shows the error recorded on a failed run', async () => {
    getSmartSearchRunMock.mockResolvedValue(
      makeRun({
        id: 8,
        status: 'failed',
        error: 'Groq query planning failed (HTTP 429)',
      }),
    )

    renderPage('/?run=8')

    expect(
      await screen.findByText(/Run #8 failed: Groq query planning failed/),
    ).toBeInTheDocument()
  })

  it('shows an error when the run cannot be started', async () => {
    const user = userEvent.setup()
    startSmartSearchMock.mockRejectedValue(
      new ApiError(0, 'Could not reach the CareerOS API.'),
    )

    renderPage()
    await user.click(screen.getByRole('button', { name: 'Run smart search' }))

    expect(
      await screen.findByText('Could not reach the CareerOS API.'),
    ).toBeInTheDocument()
    expect(getSmartSearchRunMock).not.toHaveBeenCalled()
  })

  it('lists recent runs and opens one when clicked', async () => {
    const user = userEvent.setup()
    const completed = makeRun({
      id: 3,
      status: 'succeeded',
      result: RESULT,
      finished_at: new Date().toISOString(),
    })
    listSmartSearchRunsMock.mockResolvedValue([
      completed,
      makeRun({ id: 2, status: 'failed', error: 'boom' }),
    ])
    getSmartSearchRunMock.mockResolvedValue(completed)

    renderPage()

    const recentButton = await screen.findByRole('button', {
      name: /#3 · Completed/,
    })
    await user.click(recentButton)

    expect(getSmartSearchRunMock).toHaveBeenCalledWith(3)
    expect(
      await screen.findByRole('link', { name: 'View discovered jobs' }),
    ).toBeInTheDocument()
  })
})
