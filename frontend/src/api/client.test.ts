import { afterEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from './client'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.resetModules()
})

describe('api client', () => {
  it('builds the query string for listJobs', async () => {
    const payload = {
      items: [],
      total: 0,
      page: 2,
      page_size: 50,
      pages: 0,
      all_jobs_total: 0,
    }
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload))
    vi.stubGlobal('fetch', fetchMock)

    const jobs = await api.listJobs({
      segment: 'startup',
      q: 'ai engineer',
      freshDays: 30,
      page: 2,
      pageSize: 50,
      includeClosed: true,
    })

    expect(jobs).toEqual(payload)
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/jobs?segment=startup&q=ai+engineer&fresh_days=30&page=2&page_size=50&include_closed=true',
      expect.objectContaining({
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
        }),
      }),
    )
  })

  it('omits unset listJobs parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        items: [],
        total: 0,
        page: 1,
        page_size: 50,
        pages: 0,
        all_jobs_total: 0,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await api.listJobs()

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/jobs',
      expect.anything(),
    )
  })

  it('parses success payloads for matchJob', async () => {
    const payload = { overall_score: 72.5, eligibility: { status: 'eligible' } }
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse(payload)),
    )

    const result = await api.matchJob(7)

    expect(result).toEqual(payload)
  })

  it('throws ApiError with the server detail on HTTP errors', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ detail: 'job not found' }, 404)),
    )

    await expect(api.getJob(999)).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'job not found',
    })
  })

  it('throws a friendly ApiError when the network fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockRejectedValue(new TypeError('fetch failed')),
    )

    await expect(api.listJobs()).rejects.toBeInstanceOf(ApiError)
    await expect(api.listJobs()).rejects.toMatchObject({
      status: 0,
      message: expect.stringContaining('Could not reach'),
    })
  })

  it('uploads resumes as multipart form data', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ resume_id: 1, profile_version: 1, profile: {} }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await api.uploadResume(new File(['%PDF-1.4'], 'resume.pdf', { type: 'application/pdf' }))

    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(init.method).toBe('POST')
    expect(init.body).toBeInstanceOf(FormData)
    const headers = init.headers as Record<string, string> | undefined
    expect(headers?.['Content-Type']).toBeUndefined()
  })

  it('sends the configured API token as a bearer header', async () => {
    vi.resetModules()
    vi.stubEnv('VITE_API_TOKEN', 'test-token')
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        items: [],
        total: 0,
        page: 1,
        page_size: 50,
        pages: 0,
        all_jobs_total: 0,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { api: clientWithToken } = await import('./client')

    await clientWithToken.listJobs()

    const headers = fetchMock.mock.calls[0][1].headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer test-token')
  })

  it('starts a smart search run and reads its status', async () => {
    const run = { id: 9, status: 'queued' }
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(run, 202))
      .mockResolvedValueOnce(jsonResponse({ ...run, status: 'succeeded' }))
      .mockResolvedValueOnce(jsonResponse([run]))
    vi.stubGlobal('fetch', fetchMock)

    const started = await api.startSmartSearch({ titles: ['AI Engineer'] })
    const status = await api.getSmartSearchRun(9)
    const recent = await api.listSmartSearchRuns(3)

    expect(started.status).toBe('queued')
    expect(status.status).toBe('succeeded')
    expect(recent).toEqual([run])
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      '/api/v1/jobs/smart-search',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ titles: ['AI Engineer'] }),
      }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      '/api/v1/jobs/smart-search/runs/9',
      expect.anything(),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      '/api/v1/jobs/smart-search/runs?limit=3',
      expect.anything(),
    )
  })
})
