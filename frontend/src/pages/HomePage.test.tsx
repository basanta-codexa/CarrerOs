import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { CandidateProfile } from '../api/types'
import HomePage from './HomePage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getProfile: vi.fn(),
      listJobs: vi.fn(),
      listApplications: vi.fn(),
      listSources: vi.fn(),
    },
  }
})

const getProfileMock = vi.mocked(api.getProfile)
const listJobsMock = vi.mocked(api.listJobs)
const listApplicationsMock = vi.mocked(api.listApplications)
const listSourcesMock = vi.mocked(api.listSources)

function makeProfile(
  overrides: Partial<CandidateProfile> = {},
): CandidateProfile {
  return {
    full_name: 'Demo Candidate',
    email: null,
    phone: null,
    location: null,
    summary: null,
    experience_level: null,
    professional_links: [],
    skills: [],
    projects: [],
    education: [],
    experiences: [],
    evidence_records: [],
    field_verification: {},
    profile_version: 3,
    ...overrides,
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <HomePage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  getProfileMock.mockReset()
  listJobsMock.mockReset()
  listApplicationsMock.mockReset()
  listSourcesMock.mockReset()
  listJobsMock.mockResolvedValue({
    items: [],
    total: 0,
    page: 1,
    page_size: 1,
    pages: 0,
    all_jobs_total: 0,
  })
  listApplicationsMock.mockResolvedValue([])
  listSourcesMock.mockResolvedValue([])
})

describe('HomePage', () => {
  it('guides a brand-new user through step 1', async () => {
    const { ApiError } = await import('../api/client')
    getProfileMock.mockRejectedValue(new ApiError(404, 'no candidate profile yet'))

    renderPage()

    expect(await screen.findByText('Not set up')).toBeInTheDocument()
    expect(screen.getByText('No sources yet')).toBeInTheDocument()
    expect(screen.getByText('No jobs yet')).toBeInTheDocument()
    expect(screen.getByText('All caught up')).toBeInTheDocument()
  })

  it('flags unconfirmed claims on the profile step', async () => {
    getProfileMock.mockResolvedValue(
      makeProfile({
        skills: [
          {
            canonical_name: 'Python',
            category: null,
            proficiency: null,
            verification_status: 'extracted_unreviewed',
          },
        ],
      }),
    )

    renderPage()

    expect(await screen.findByText('Needs confirmation')).toBeInTheDocument()
    expect(screen.getByText(/1 unreviewed claim/)).toBeInTheDocument()
  })

  it('summarizes progress for a set-up user', async () => {
    getProfileMock.mockResolvedValue(makeProfile())
    listJobsMock.mockResolvedValue({
      items: [],
      total: 2,
      page: 1,
      page_size: 1,
      pages: 2,
      all_jobs_total: 2,
    })
    listApplicationsMock.mockResolvedValue([
      { id: 9 },
    ] as unknown as Awaited<ReturnType<typeof api.listApplications>>)
    listSourcesMock.mockResolvedValue([
      { id: 1, enabled: true },
      { id: 2, enabled: true },
      { id: 3, enabled: false },
    ] as unknown as Awaited<ReturnType<typeof api.listSources>>)

    renderPage()

    expect(await screen.findByText('Confirmed')).toBeInTheDocument()
    expect(screen.getByText('2 sources enabled')).toBeInTheDocument()
    expect(screen.getByText('2 jobs')).toBeInTheDocument()
    expect(screen.getByText('1 ready for review')).toBeInTheDocument()
  })
})
