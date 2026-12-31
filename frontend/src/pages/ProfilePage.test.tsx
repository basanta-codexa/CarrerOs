import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '../api/client'
import type { CandidateProfile, Skill } from '../api/types'
import ProfilePage from './ProfilePage'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getProfile: vi.fn(),
      reviewClaim: vi.fn(),
      reviewField: vi.fn(),
      listResumes: vi.fn(),
      uploadResume: vi.fn(),
    },
  }
})

const getProfileMock = vi.mocked(api.getProfile)
const reviewClaimMock = vi.mocked(api.reviewClaim)
const reviewFieldMock = vi.mocked(api.reviewField)
const listResumesMock = vi.mocked(api.listResumes)
const uploadResumeMock = vi.mocked(api.uploadResume)

function makeSkill(
  name: string,
  status: Skill['verification_status'] = 'extracted_unreviewed',
): Skill {
  return {
    canonical_name: name,
    category: 'Languages',
    proficiency: null,
    verification_status: status,
  }
}

function makeProfile(
  overrides: Partial<CandidateProfile> = {},
): CandidateProfile {
  return {
    full_name: 'Demo Candidate',
    email: 'demo@example.com',
    phone: null,
    location: 'India',
    summary: 'Entry-level AI engineer.',
    experience_level: 'fresher',
    professional_links: [],
    skills: [
      makeSkill('Python'),
      makeSkill('SQL', 'candidate_confirmed'),
    ],
    projects: [],
    education: [],
    experiences: [],
    evidence_records: [],
    field_verification: {},
    profile_version: 1,
    ...overrides,
  }
}

beforeEach(() => {
  getProfileMock.mockReset()
  reviewClaimMock.mockReset()
  reviewFieldMock.mockReset()
  listResumesMock.mockReset()
  uploadResumeMock.mockReset()
  listResumesMock.mockResolvedValue([])
})

describe('ProfilePage', () => {
  it('shows the no-profile state when none exists yet', async () => {
    getProfileMock.mockRejectedValue(
      new ApiError(404, 'no candidate profile yet'),
    )

    render(<ProfilePage />)

    expect(await screen.findByText(/No profile yet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Browse files' })).toBeInTheDocument()
  })

  it('confirms or rejects individual claims', async () => {
    const user = userEvent.setup()
    getProfileMock.mockResolvedValue(makeProfile())
    reviewClaimMock.mockResolvedValue(
      makeProfile({
        profile_version: 2,
        field_verification: {
          full_name: 'candidate_confirmed',
          email: 'candidate_confirmed',
          location: 'candidate_confirmed',
          summary: 'candidate_confirmed',
          experience_level: 'candidate_confirmed',
        },
        skills: [
          makeSkill('Python', 'candidate_confirmed'),
          makeSkill('SQL', 'candidate_confirmed'),
        ],
      }),
    )

    render(<ProfilePage />)

    expect(
      await screen.findByText(/claims are still unreviewed/),
    ).toBeInTheDocument()

    const skillSection = screen.getByRole('region', { name: 'Skills' })
    const confirmButtons = Array.from(
      skillSection.querySelectorAll('button'),
    ).filter((button) => button.textContent === 'Confirm')
    await user.click(confirmButtons[0])

    await waitFor(() =>
      expect(reviewClaimMock).toHaveBeenCalledWith('skills', 0, {
        action: 'confirm',
      }),
    )
    expect(
      await screen.findByText(/Profile v2 saved: claim confirmed/),
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.queryByText(/still unreviewed/)).not.toBeInTheDocument(),
    )
    expect(screen.getByText('Python')).toBeInTheDocument()
    expect(screen.getByText('SQL')).toBeInTheDocument()
  })

  it('reviews a scalar profile field individually', async () => {
    const user = userEvent.setup()
    getProfileMock.mockResolvedValue(makeProfile())
    reviewFieldMock.mockResolvedValue(
      makeProfile({
        profile_version: 2,
        field_verification: { full_name: 'candidate_confirmed' },
      }),
    )

    render(<ProfilePage />)
    await screen.findByText('Profile summary')

    const summarySection = screen.getByRole('region', {
      name: 'Profile summary',
    })
    const rejectButtons = Array.from(
      summarySection.querySelectorAll('button'),
    ).filter((button) => button.textContent === 'Reject')
    await user.click(rejectButtons[0])

    await waitFor(() =>
      expect(reviewFieldMock).toHaveBeenCalledWith('full_name', {
        action: 'reject',
      }),
    )
  })

  it('uploads a resume and shows the extracted draft', async () => {
    const user = userEvent.setup()
    getProfileMock.mockRejectedValue(
      new ApiError(404, 'no candidate profile yet'),
    )
    uploadResumeMock.mockResolvedValue({
      resume_id: 9,
      profile_version: 2,
      profile: makeProfile({
        profile_version: 2,
        skills: [makeSkill('PyTorch')],
      }),
    })

    render(<ProfilePage />)
    expect(await screen.findByText(/No profile yet/)).toBeInTheDocument()

    const file = new File(['%PDF-1.4 fake content'], 'resume.pdf', {
      type: 'application/pdf',
    })
    const input = screen.getByLabelText(/choose resume file/i)
    fireEvent.change(input, { target: { files: [file] } })

    expect(await screen.findByText('resume.pdf')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    await waitFor(() => expect(uploadResumeMock).toHaveBeenCalledWith(file))
    expect(
      await screen.findByText(/Draft profile v2 created/),
    ).toBeInTheDocument()
    expect(await screen.findByText('PyTorch')).toBeInTheDocument()
  })

  it('rejects unsupported file types before uploading', async () => {
    getProfileMock.mockRejectedValue(
      new ApiError(404, 'no candidate profile yet'),
    )

    render(<ProfilePage />)
    await screen.findByText(/No profile yet/)

    const file = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    fireEvent.change(screen.getByLabelText(/choose resume file/i), {
      target: { files: [file] },
    })

    expect(
      await screen.findByText(/Only PDF or DOCX resumes are supported/),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Upload resume' }),
    ).toBeDisabled()
    expect(uploadResumeMock).not.toHaveBeenCalled()
  })

  it('lists previously uploaded resumes', async () => {
    getProfileMock.mockRejectedValue(
      new ApiError(404, 'no candidate profile yet'),
    )
    listResumesMock.mockResolvedValue([
      {
        id: 1,
        file_type: 'pdf',
        file_hash: 'abcdef0123456789',
        is_original: true,
        created_at: '2026-12-27T00:00:00Z',
      },
    ])

    render(<ProfilePage />)

    expect(await screen.findByText('Uploaded resumes')).toBeInTheDocument()
    expect(screen.getByText('Original')).toBeInTheDocument()
    expect(screen.getByText(/abcdef012345/)).toBeInTheDocument()
  })
})
