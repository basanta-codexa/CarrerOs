import type {
  Application,
  CandidateProfile,
  DataSummary,
  DeletionSummary,
  JobListResponse,
  JobSourceOut,
  MatchResult,
  ResumeSummary,
  ResumeUploadResponse,
  SearchRunStatus,
  SeedResponse,
  SmartSearchRequest,
  StoredJob,
  TailorResponse,
} from './types'

export interface JobListParams {
  segment?: string
  q?: string
  freshDays?: number
  page?: number
  pageSize?: number
  includeClosed?: boolean
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? ''
const API_TOKEN: string = import.meta.env.VITE_API_TOKEN ?? ''

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    const headers: Record<string, string> =
      init?.body instanceof FormData
        ? { ...(init.headers as Record<string, string> | undefined) }
        : {
            'Content-Type': 'application/json',
            ...(init?.headers as Record<string, string> | undefined),
          }
    if (API_TOKEN && !headers.Authorization) {
      headers.Authorization = `Bearer ${API_TOKEN}`
    }
    response = await fetch(`${BASE_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(
      0,
      'Could not reach the CareerOS API. Start the backend on port 8000 and try again.',
    )
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body: unknown = await response.json()
      if (
        typeof body === 'object' &&
        body !== null &&
        'detail' in body &&
        typeof body.detail === 'string'
      ) {
        detail = body.detail
      }
    } catch {
      // Non-JSON error body; keep the status-based message.
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export const api = {
  listJobs(params: JobListParams = {}): Promise<JobListResponse> {
    const query = new URLSearchParams()
    if (params.segment) query.set('segment', params.segment)
    if (params.q) query.set('q', params.q)
    if (params.freshDays !== undefined) {
      query.set('fresh_days', String(params.freshDays))
    }
    if (params.page !== undefined) query.set('page', String(params.page))
    if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
    if (params.includeClosed) query.set('include_closed', 'true')
    const suffix = query.toString()
    return request<JobListResponse>(
      `/api/v1/jobs${suffix ? `?${suffix}` : ''}`,
    )
  },
  getJob(id: number): Promise<StoredJob> {
    return request<StoredJob>(`/api/v1/jobs/${id}`)
  },
  matchJob(id: number): Promise<MatchResult> {
    return request<MatchResult>(`/api/v1/jobs/${id}/match`, { method: 'POST' })
  },
  tailorJob(id: number): Promise<TailorResponse> {
    return request<TailorResponse>(`/api/v1/jobs/${id}/tailor`, { method: 'POST' })
  },
  listApplications(status?: string): Promise<Application[]> {
    const query = status ? `?status=${encodeURIComponent(status)}` : ''
    return request<Application[]>(`/api/v1/applications${query}`)
  },
  getApplication(id: number): Promise<Application> {
    return request<Application>(`/api/v1/applications/${id}`)
  },
  prepareApplication(jobId: number): Promise<Application> {
    return request<Application>('/api/v1/applications', {
      method: 'POST',
      body: JSON.stringify({ job_id: jobId }),
    })
  },
  approveApplication(
    id: number,
    note?: string,
    eligibilityOverride?: { acknowledged: boolean; reason: string },
  ): Promise<Application> {
    const body: {
      note?: string
      eligibility_override_acknowledged?: boolean
      eligibility_override_reason?: string
    } = {}
    if (note) body.note = note
    if (eligibilityOverride?.acknowledged) {
      body.eligibility_override_acknowledged = true
      body.eligibility_override_reason = eligibilityOverride.reason
    }
    return request<Application>(`/api/v1/applications/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },
  rejectApplication(id: number, reason?: string): Promise<Application> {
    return request<Application>(`/api/v1/applications/${id}/reject`, {
      method: 'POST',
      body: JSON.stringify(reason ? { reason } : {}),
    })
  },
  editApplicationResume(id: number, markdown: string): Promise<Application> {
    return request<Application>(`/api/v1/applications/${id}/resume`, {
      method: 'PATCH',
      body: JSON.stringify({ markdown }),
    })
  },
  deleteApplication(id: number): Promise<void> {
    return request<void>(`/api/v1/applications/${id}`, { method: 'DELETE' })
  },
  getProfile(): Promise<CandidateProfile> {
    return request<CandidateProfile>('/api/v1/profile')
  },
  deleteProfile(): Promise<DeletionSummary> {
    return request<DeletionSummary>('/api/v1/profile', { method: 'DELETE' })
  },
  confirmProfile(): Promise<CandidateProfile> {
    return request<CandidateProfile>('/api/v1/profile/confirm', {
      method: 'POST',
      body: JSON.stringify({}),
    })
  },
  reviewClaim(
    collection: string,
    index: number,
    payload: {
      action: 'confirm' | 'reject' | 'correct'
      updates?: Record<string, unknown>
    },
  ): Promise<CandidateProfile> {
    return request<CandidateProfile>(
      `/api/v1/profile/claims/${collection}/${index}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    )
  },
  reviewField(
    field: string,
    payload: { action: 'confirm' | 'reject' | 'correct'; value?: unknown },
  ): Promise<CandidateProfile> {
    return request<CandidateProfile>(`/api/v1/profile/fields/${field}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },
  listResumes(): Promise<ResumeSummary[]> {
    return request<ResumeSummary[]>('/api/v1/resumes')
  },
  uploadResume(file: File): Promise<ResumeUploadResponse> {
    const form = new FormData()
    form.append('file', file)
    return request<ResumeUploadResponse>('/api/v1/resumes/upload', {
      method: 'POST',
      body: form,
    })
  },
  deleteResume(id: number): Promise<void> {
    return request<void>(`/api/v1/resumes/${id}`, { method: 'DELETE' })
  },
  getDataSummary(): Promise<DataSummary> {
    return request<DataSummary>('/api/v1/data')
  },
  deleteAllData(): Promise<DeletionSummary> {
    return request<DeletionSummary>('/api/v1/data', { method: 'DELETE' })
  },
  startSmartSearch(payload: SmartSearchRequest): Promise<SearchRunStatus> {
    return request<SearchRunStatus>('/api/v1/jobs/smart-search', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  getSmartSearchRun(id: number): Promise<SearchRunStatus> {
    return request<SearchRunStatus>(`/api/v1/jobs/smart-search/runs/${id}`)
  },
  listSmartSearchRuns(limit = 5): Promise<SearchRunStatus[]> {
    return request<SearchRunStatus[]>(
      `/api/v1/jobs/smart-search/runs?limit=${limit}`,
    )
  },
  listSources(): Promise<JobSourceOut[]> {
    return request<JobSourceOut[]>('/api/v1/job-sources')
  },
  seedSources(segment: string): Promise<SeedResponse> {
    return request<SeedResponse>('/api/v1/job-sources/seed', {
      method: 'POST',
      body: JSON.stringify({ segment }),
    })
  },
}
