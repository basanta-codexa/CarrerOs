import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { Application, DataSummary, ResumeSummary } from '../api/types'
import DataPage from './DataPage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getDataSummary: vi.fn(),
      listResumes: vi.fn(),
      listApplications: vi.fn(),
      deleteResume: vi.fn(),
      deleteApplication: vi.fn(),
      deleteProfile: vi.fn(),
      deleteAllData: vi.fn(),
    },
  }
})

const getDataSummaryMock = vi.mocked(api.getDataSummary)
const listResumesMock = vi.mocked(api.listResumes)
const listApplicationsMock = vi.mocked(api.listApplications)
const deleteResumeMock = vi.mocked(api.deleteResume)
const deleteApplicationMock = vi.mocked(api.deleteApplication)
const deleteProfileMock = vi.mocked(api.deleteProfile)
const deleteAllDataMock = vi.mocked(api.deleteAllData)

function makeSummary(overrides: Partial<DataSummary> = {}): DataSummary {
  return {
    resumes: 1,
    profile_versions: 2,
    applications: 1,
    search_runs: 3,
    ...overrides,
  }
}

function makeResume(overrides: Partial<ResumeSummary> = {}): ResumeSummary {
  return {
    id: 1,
    file_type: 'pdf',
    file_hash: 'abcdef0123456789',
    is_original: true,
    created_at: '2026-12-27T00:00:00Z',
    ...overrides,
  }
}

function makeApplication(overrides: Partial<Application> = {}): Application {
  return {
    id: 4,
    job_id: 10,
    profile_version: 2,
    company: 'Example Co',
    title: 'ML Engineer',
    canonical_url: 'https://example.com/jobs/10',
    status: 'ready_for_review',
    overall_score: 82,
    eligibility_status: 'eligible',
    scoring_version: 'matching-v2',
    required_coverage: 100,
    bullets: [],
    matched_requirements: [],
    pending_confirmation: [],
    gaps: [],
    warnings: [],
    factuality_ok: true,
    resume_markdown: '# Resume',
    resume_sha256: 'abc',
    created_at: '2026-12-27T00:00:00Z',
    updated_at: '2026-12-27T00:00:00Z',
    approved_at: null,
    approved_resume_sha256: null,
    approval_note: null,
    rejected_at: null,
    rejection_reason: null,
    submitted_at: null,
    eligibility_override_acknowledged: false,
    eligibility_override_reason: null,
    eligibility_override_at: null,
    ...overrides,
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <DataPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  getDataSummaryMock.mockResolvedValue(makeSummary())
  listResumesMock.mockResolvedValue([makeResume()])
  listApplicationsMock.mockResolvedValue([makeApplication()])
})

describe('DataPage', () => {
  it('shows stored data counts, retention text, resumes and applications', async () => {
    renderPage()

    expect(await screen.findByText('2')).toBeInTheDocument()
    expect(screen.getByText('Profile versions')).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument()
    expect(screen.getByText(/kept until you delete it/)).toBeInTheDocument()
    expect(screen.getByText('PDF')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'ML Engineer' })).toBeInTheDocument()
  })

  it('asks for confirmation before deleting an uploaded resume', async () => {
    const user = userEvent.setup()
    deleteResumeMock.mockResolvedValue(undefined)
    getDataSummaryMock
      .mockResolvedValueOnce(makeSummary())
      .mockResolvedValue(makeSummary({ resumes: 0 }))
    listResumesMock
      .mockResolvedValueOnce([makeResume()])
      .mockResolvedValue([])
    renderPage()
    await screen.findByText('PDF')

    await user.click(screen.getByRole('button', { name: 'Delete resume 1' }))
    expect(deleteResumeMock).not.toHaveBeenCalled()

    await user.click(
      screen.getByRole('button', { name: 'Confirm delete resume 1' }),
    )

    await waitFor(() => expect(deleteResumeMock).toHaveBeenCalledWith(1))
    expect(
      await screen.findByText(/Resume 1 deleted, including its stored file/),
    ).toBeInTheDocument()
    await screen.findByText('No uploaded resumes.')
  })

  it('deletes a prepared application after confirmation', async () => {
    const user = userEvent.setup()
    deleteApplicationMock.mockResolvedValue(undefined)
    renderPage()
    await screen.findByText('ML Engineer')

    await user.click(screen.getByRole('button', { name: 'Delete application 4' }))
    await user.click(
      screen.getByRole('button', { name: 'Confirm delete application 4' }),
    )

    await waitFor(() => expect(deleteApplicationMock).toHaveBeenCalledWith(4))
    expect(
      await screen.findByText(/Application 4 deleted with its generated resume/),
    ).toBeInTheDocument()
  })

  it('deletes profile versions and applications with explicit confirmation', async () => {
    const user = userEvent.setup()
    deleteProfileMock.mockResolvedValue({
      resumes_deleted: 0,
      resume_files_deleted: 0,
      profile_versions_deleted: 2,
      applications_deleted: 1,
      search_runs_deleted: 0,
    })
    renderPage()
    await screen.findByText('Profile versions')

    await user.click(
      screen.getByRole('button', { name: 'Delete profile and applications' }),
    )
    expect(deleteProfileMock).not.toHaveBeenCalled()
    expect(
      screen.getByText(/Delete 2 profile versions and 1 application/),
    ).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: 'Confirm delete profile' }),
    )

    await waitFor(() => expect(deleteProfileMock).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(/Deleted 2 profile versions and 1 application/),
    ).toBeInTheDocument()
  })

  it('requires typing DELETE before deleting all candidate data', async () => {
    const user = userEvent.setup()
    deleteAllDataMock.mockResolvedValue({
      resumes_deleted: 1,
      resume_files_deleted: 1,
      profile_versions_deleted: 2,
      applications_deleted: 1,
      search_runs_deleted: 3,
    })
    renderPage()
    await screen.findByText('Profile versions')

    await user.click(
      screen.getByRole('button', { name: 'Delete all candidate data' }),
    )
    const button = screen.getByRole('button', { name: 'Delete all candidate data' })
    expect(button).toBeDisabled()

    await user.type(screen.getByLabelText(/Type DELETE/), 'delete')
    expect(button).toBeDisabled()

    await user.clear(screen.getByLabelText(/Type DELETE/))
    await user.type(screen.getByLabelText(/Type DELETE/), 'DELETE')
    expect(button).toBeEnabled()

    await user.click(button)

    await waitFor(() => expect(deleteAllDataMock).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(
        /Deleted 1 resume \(1 file\), 2 profile versions, 1 application, and 3 search runs/,
      ),
    ).toBeInTheDocument()
  })
})
