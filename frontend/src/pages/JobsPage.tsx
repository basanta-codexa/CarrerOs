import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { JobListResponse } from '../api/types'
import { SegmentBadge, WorkModeBadge } from '../components/badges'
import {
  companyInitials,
  employmentTypeLabel,
  formatDateTime,
  formatRelativeDate,
  locationLabel,
} from '../lib/format'

const PAGE_SIZE = 50

const SEGMENT_TABS = [
  { value: '', label: 'All segments' },
  { value: 'startup', label: 'Startup' },
  { value: 'mnc', label: 'MNC' },
  { value: 'service_based', label: 'Service-based' },
] as const

const FRESH_OPTIONS = [
  { value: 'all', label: 'Any time' },
  { value: '90', label: 'Last 90 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '7', label: 'Last 7 days' },
] as const

const DEFAULT_FRESH_DAYS = 30
const SEARCH_DEBOUNCE_MS = 250

function parseFreshDays(param: string | null): number | undefined {
  if (param === 'all') return undefined
  const parsed = Number(param)
  return [7, 30, 90].includes(parsed) ? parsed : DEFAULT_FRESH_DAYS
}

export default function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const segment = searchParams.get('segment') ?? ''
  const query = searchParams.get('q') ?? ''
  const freshDays = parseFreshDays(searchParams.get('fresh'))
  const page = Math.max(1, Number(searchParams.get('page') ?? '1') || 1)

  // The search box keeps a local draft tied to the URL query it started from,
  // so outside URL changes (back navigation, "Clear filters") show up without
  // syncing state inside an effect.
  const [draft, setDraft] = useState<{ base: string; value: string } | null>(
    null,
  )
  const queryInput = draft && draft.base === query ? draft.value : query
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (queryInput === query) return
    const timer = setTimeout(() => {
      const next = new URLSearchParams(searchParams)
      const trimmed = queryInput.trim()
      if (trimmed) next.set('q', trimmed)
      else next.delete('q')
      next.delete('page')
      setSearchParams(next, { replace: true })
    }, SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [queryInput, query, searchParams, setSearchParams])

  const requestKey = [segment, query, freshDays ?? 'all', page, reloadKey].join('|')
  const [loadState, setLoadState] = useState<{
    key: string
    data: JobListResponse | null
    error: string | null
  }>({ key: '', data: null, error: null })

  useEffect(() => {
    let cancelled = false
    api
      .listJobs({
        segment: segment || undefined,
        q: query || undefined,
        freshDays,
        page,
        pageSize: PAGE_SIZE,
      })
      .then((data) => {
        if (cancelled) return
        setLoadState({ key: requestKey, data, error: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadState({
          key: requestKey,
          data: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Failed to load jobs. Please try again.',
        })
      })
    return () => {
      cancelled = true
    }
    // requestKey changes whenever any request parameter changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey])

  const data = loadState.key === requestKey ? loadState.data : null
  const error = loadState.key === requestKey ? loadState.error : null
  const loading = data === null && error === null

  const totalPages = data?.pages ?? 0

  // If a filter shrinks the result set while an older page is selected, move
  // to the last valid page instead of showing an empty page.
  useEffect(() => {
    if (!data || data.pages === 0 || page <= data.pages) return
    const next = new URLSearchParams(searchParams)
    next.set('page', String(data.pages))
    setSearchParams(next, { replace: true })
  }, [data, page, searchParams, setSearchParams])

  function updateParams(patch: Record<string, string | null>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(patch)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setSearchParams(next, { replace: true })
  }

  function clearFilters() {
    setDraft(null)
    setSearchParams({ fresh: 'all' }, { replace: true })
  }

  const jobs = data?.items ?? []
  const total = data?.total ?? 0

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Jobs</h1>
          <p className="page-subtitle">
            Roles discovered across startup, MNC, and service-based company boards.
          </p>
        </div>
      </div>

      <div className="toolbar">
        <div className="segmented" role="group" aria-label="Company segment">
          {SEGMENT_TABS.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className="segmented-btn"
              aria-pressed={segment === tab.value}
              onClick={() => updateParams({ segment: tab.value || null, page: null })}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <input
          className="input search-input"
          type="search"
          placeholder="Search title, company, location…"
          value={queryInput}
          aria-label="Search jobs"
          onChange={(event) =>
            setDraft({ base: query, value: event.target.value })
          }
        />
        <select
          className="select"
          aria-label="Freshness"
          value={freshDays === undefined ? 'all' : String(freshDays)}
          onChange={(event) =>
            updateParams({ fresh: event.target.value, page: null })
          }
        >
          {FRESH_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <span className="spacer" />
        {!loading && !error && (
          <span className="text-secondary text-sm" role="status">
            {total} {total === 1 ? 'role' : 'roles'}
          </span>
        )}
      </div>

      {error && (
        <div className="alert alert--error" role="alert">
          <span style={{ flex: 1 }}>{error}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {loading && (
        <div className="table-wrap" aria-busy="true" aria-label="Loading jobs">
          {Array.from({ length: 8 }, (_, index) => (
            <div key={index} className="skeleton-row" />
          ))}
        </div>
      )}

      {!loading && !error && data && jobs.length === 0 && (
        <div className="card empty-state">
          {data.all_jobs_total === 0 ? (
            <>
              <h2>No jobs discovered yet</h2>
              <p>
                Run a search to discover roles: use the{' '}
                <span className="mono">careeros smart-search</span> CLI or{' '}
                <span className="mono">POST /api/v1/jobs/smart-search</span>.
              </p>
            </>
          ) : (
            <>
              <h2>No jobs match your filters</h2>
              <p>Try a different search term, segment, or freshness window.</p>
              <p style={{ marginTop: 16 }}>
                <button type="button" className="btn" onClick={clearFilters}>
                  Clear filters
                </button>
              </p>
            </>
          )}
        </div>
      )}

      {!loading && !error && jobs.length > 0 && (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Role</th>
                  <th scope="col">Segment</th>
                  <th scope="col">Location</th>
                  <th scope="col">Work mode</th>
                  <th scope="col">Posted</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td>
                      <div className="company-cell">
                        <span className="company-mark" aria-hidden="true">
                          {companyInitials(job.company)}
                        </span>
                        <span className="title-cell">
                          <Link className="row-link" to={`/jobs/${job.id}`}>
                            {job.title}
                          </Link>
                          <span className="title-sub">
                            {job.company} · {employmentTypeLabel(job.employment_type)}
                          </span>
                        </span>
                      </div>
                    </td>
                    <td>
                      <SegmentBadge segment={job.segment} />
                    </td>
                    <td className="text-secondary">{locationLabel(job)}</td>
                    <td>
                      <WorkModeBadge mode={job.location.work_mode} />
                    </td>
                    <td
                      className="text-secondary nowrap"
                      title={
                        job.published_at
                          ? formatDateTime(job.published_at)
                          : `First seen ${formatDateTime(job.first_seen_at)}`
                      }
                    >
                      {job.published_at
                        ? formatRelativeDate(job.published_at)
                        : `Found ${formatRelativeDate(job.first_seen_at)}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPages > 1 && (
            <div className="pagination">
              <button
                type="button"
                className="btn"
                disabled={page <= 1}
                onClick={() => updateParams({ page: String(page - 1) })}
              >
                Previous
              </button>
              <span className="page-info">
                Page {Math.min(page, totalPages)} of {totalPages}
              </span>
              <button
                type="button"
                className="btn"
                disabled={page >= totalPages}
                onClick={() => updateParams({ page: String(page + 1) })}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}

    </div>
  )
}
