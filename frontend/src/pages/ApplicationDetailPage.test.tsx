import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { Application } from '../api/types'
import ApplicationDetailPage from './ApplicationDetailPage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getApplication: vi.fn(),
      approveApplication: vi.fn(),
      rejectApplication: vi.fn(),
      editApplicationResume: vi.fn(),
    },
  }
})

const getApplicationMock = vi.mocked(api.getApplication)
const approveMock = vi.mocked(api.approveApplication)
const rejectMock = vi.mocked(api.rejectApplication)
const editResumeMock = vi.mocked(api.editApplicationResume)

function makeApplication(
  overrides: Partial<Application> = {},
): Application {
  return {
    id: 5,
    job_id: 89,
    profile_version: 4,
    company: 'Supabase',
    title: 'AI Platform Engineer',
    canonical_url: 'https://example.com/jobs/89',
    status: 'ready_for_review',
    overall_score: 41.3,
    eligibility_status: 'eligible',
    scoring_version: 'matching-v2',
    required_coverage: 0.333,
    bullets: [
      {
        text: 'Built a RAG assistant with Python.',
        kind: 'project',
        source_label: 'Resume Q&A assistant',
        requirement: 'python',
        skills: ['python'],
      },
    ],
    matched_requirements: ['python'],
    pending_confirmation: [],
    gaps: ['aws'],
    warnings: [],
    factuality_ok: true,
    resume_markdown: '# Demo Candidate\n\n## Skills\nPython',
    resume_sha256: 'abc123hash',
    created_at: '2026-12-28T00:00:00Z',
    updated_at: '2026-12-28T00:00:00Z',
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

function renderPage(id = 5) {
  return render(
    <MemoryRouter initialEntries={[`/applications/${id}`]}>
      <Routes>
        <Route
          path="/applications/:applicationId"
          element={<ApplicationDetailPage />}
        />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  getApplicationMock.mockReset()
  approveMock.mockReset()
  rejectMock.mockReset()
  editResumeMock.mockReset()
})

describe('ApplicationDetailPage', () => {
  it('renders the prepared resume and decision actions', async () => {
    getApplicationMock.mockResolvedValue(makeApplication())

    renderPage()

    expect(
      await screen.findByText('Built a RAG assistant with Python.'),
    ).toBeInTheDocument()
    expect(screen.getByText(/SHA-256/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeEnabled()
  })

  it('approves with a note after inline confirmation', async () => {
    const user = userEvent.setup()
    getApplicationMock.mockResolvedValue(makeApplication())
    approveMock.mockResolvedValue(
      makeApplication({
        status: 'approved',
        approved_at: '2026-12-28T01:00:00Z',
        approved_resume_sha256: 'abc123hash',
        approval_note: 'Looks good',
      }),
    )

    renderPage()
    await user.click(
      await screen.findByRole('button', { name: 'Approve' }),
    )

    const noteField = await screen.findByLabelText(/approval note/i)
    await user.type(noteField, 'Looks good')
    await user.click(screen.getByRole('button', { name: 'Confirm approval' }))

    await waitFor(() =>
      expect(approveMock).toHaveBeenCalledWith(5, 'Looks good'),
    )
    expect(
      await screen.findByText(/Approved resume verified/),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  })

  it('rejects with a reason after inline confirmation', async () => {
    const user = userEvent.setup()
    getApplicationMock.mockResolvedValue(makeApplication())
    rejectMock.mockResolvedValue(
      makeApplication({
        status: 'rejected',
        rejected_at: '2026-12-28T01:00:00Z',
        rejection_reason: 'Not a fit',
      }),
    )

    renderPage()
    await user.click(await screen.findByRole('button', { name: 'Reject' }))

    const reasonField = await screen.findByLabelText(/rejection reason/i)
    await user.type(reasonField, 'Not a fit')
    await user.click(screen.getByRole('button', { name: 'Confirm rejection' }))

    await waitFor(() => expect(rejectMock).toHaveBeenCalledWith(5, 'Not a fit'))
    expect(await screen.findByText(/Not a fit/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject' })).toBeNull()
  })

  it('blocks approval when factuality failed', async () => {
    getApplicationMock.mockResolvedValue(
      makeApplication({ factuality_ok: false }),
    )

    renderPage()

    const approve = await screen.findByRole('button', { name: 'Approve' })
    expect(approve).toBeDisabled()
    expect(screen.getByText(/cannot be approved/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeEnabled()
  })

  it('requires an explicit override acknowledgement and reason for ineligible roles', async () => {
    const user = userEvent.setup()
    getApplicationMock.mockResolvedValue(
      makeApplication({ eligibility_status: 'ineligible' }),
    )
    approveMock.mockResolvedValue(
      makeApplication({
        status: 'approved',
        approved_at: '2026-12-28T01:00:00Z',
        approved_resume_sha256: 'abc123hash',
        eligibility_override_acknowledged: true,
        eligibility_override_reason: 'Equivalent experience',
        eligibility_override_at: '2026-12-28T01:00:00Z',
      }),
    )

    renderPage()

    const approve = await screen.findByRole('button', { name: 'Approve' })
    expect(approve).toBeDisabled()
    expect(screen.getByText(/Normal approval is blocked/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeEnabled()

    await user.click(screen.getByLabelText(/I understand this role/))
    expect(approve).toBeDisabled()

    await user.type(
      screen.getByLabelText('Override reason'),
      'Equivalent experience',
    )
    expect(approve).toBeEnabled()

    await user.click(approve)
    await user.click(screen.getByRole('button', { name: 'Confirm approval' }))

    await waitFor(() =>
      expect(approveMock).toHaveBeenCalledWith(5, undefined, {
        acknowledged: true,
        reason: 'Equivalent experience',
      }),
    )
    expect(
      await screen.findByText(/Eligibility override recorded/),
    ).toBeInTheDocument()
    expect(screen.getByText(/Reason: Equivalent experience/)).toBeInTheDocument()
  })

  it('shows the hash-verified state for an approved application', async () => {
    getApplicationMock.mockResolvedValue(
      makeApplication({
        status: 'approved',
        approved_at: '2026-12-28T01:00:00Z',
        approved_resume_sha256: 'abc123hash',
      }),
    )

    renderPage()

    expect(
      await screen.findByText(/Approved resume verified/),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Reject' })).toBeNull()
  })

  it('edits an approved resume and requires re-approval', async () => {
    const user = userEvent.setup()
    getApplicationMock.mockResolvedValue(
      makeApplication({
        status: 'approved',
        approved_at: '2026-12-28T01:00:00Z',
        approved_resume_sha256: 'abc123hash',
        approval_note: 'Looks good',
      }),
    )
    const editedMarkdown = '# Demo Candidate\n\nUpdated resume'
    editResumeMock.mockResolvedValue(
      makeApplication({
        status: 'ready_for_review',
        resume_markdown: editedMarkdown,
        resume_sha256: 'newhash',
      }),
    )

    renderPage()
    await screen.findByText(/Approved resume verified/)
    await user.click(screen.getByRole('button', { name: 'Edit resume' }))

    fireEvent.change(screen.getByLabelText('Resume markdown'), {
      target: { value: editedMarkdown },
    })
    await user.click(screen.getByRole('button', { name: 'Save resume' }))

    await waitFor(() =>
      expect(editResumeMock).toHaveBeenCalledWith(5, editedMarkdown),
    )
    expect(
      await screen.findByText(/previous approval was cleared/),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled()
    expect(screen.queryByText(/Approved resume verified/)).toBeNull()
  })
})
