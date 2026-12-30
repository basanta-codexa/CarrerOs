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
})

describe('api client', () => {
  it('builds the segment query for listJobs', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse([]))
    vi.stubGlobal('fetch', fetchMock)

    const jobs = await api.listJobs('startup')

    expect(jobs).toEqual([])
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/jobs?segment=startup',
      expect.objectContaining({
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
        }),
      }),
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
})
