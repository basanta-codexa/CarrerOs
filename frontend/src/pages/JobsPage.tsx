import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { StoredJob } from '../api/types'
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

function postedTime(job: StoredJob): number {
  const time = Date.parse(job.published_at ?? job.first_seen_at)
  return Number.isNaN(time) ? 0 : time
}

function matchesQuery(job: StoredJob, query: string): boolean {
  const haystack = [
    job.title,
    job.company,
    job.source,
    job.location.city ?? '',
    job.location.country ?? '',
    employmentTypeLabel(job.employment_type),
  ]
    .join(' ')
    .toLowerCase()
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((token) => haystack.includes(token))
}

export default function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const segment = searchParams.get('segment') ?? ''
  const query = searchParams.get('q') ?? ''
  const freshParam = searchParams.get('fresh')
  const freshDays =
    freshParam === 'all'
      ? null
      : [7, 30, 90].includes(Number(freshParam))
        ? Number(freshParam)
        : DEFAULT_FRESH_DAYS
  const page = Math.max(1, Number(searchParams.get('page') ?? '1') || 1)

  const [reloadKey, setReloadKey] = useState(0)
  const [now] = useState(() => Date.now())
  const [loadState, setLoadState] = useState<{
    segment: string
    reloadKey: number
    jobs: StoredJob[] | null
    error: string | null
  }>({ segment, reloadKey: 0, jobs: null, error: null })

  useEffect(() => {
    let cancelled = false
    api
      .listJobs(segment || undefined)
      .then((data) => {
        if (cancelled) return
        setLoadState({ segment, reloadKey, jobs: data, error: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadState({
          segment,
          reloadKey,
          jobs: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Failed to load jobs. Please try again.',
        })
      })
    return () => {
      cancelled = true
    }
  }, [segment, reloadKey])

  const jobs =
    loadState.segment === segment && loadState.reloadKey === reloadKey
      ? loadState.jobs
      : null
  const error =
    loadState.segment === segment && loadState.reloadKey === reloadKey
      ? loadState.error
      : null
  const loading = jobs === null && error === null

  const filtered = useMemo(() => {
    if (!jobs) return []
    let visible = query.trim()
      ? jobs.filter((job) => matchesQuery(job, query))
      : jobs
    if (freshDays !== null) {
      const cutoff = now - freshDays * 86_400_000
      visible = visible.filter((job) => postedTime(job) >= cutoff)
    }
    return [...visible].sort((a, b) => postedTime(b) - postedTime(a))
  }, [jobs, query, freshDays, now])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const pageJobs = filtered.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  )

  function updateParams(patch: Record<string, string | null>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(patch)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setSearchParams(next, { replace: true })
  }

  function clearFilters() {
    setSearchParams({ fresh: 'all' }, { replace: true })
  }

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
          value={query}
          aria-label="Search jobs"
          onChange={(event) =>
            updateParams({ q: event.target.value || null, page: null })
          }
        />
        <select
          className="select"
          aria-label="Freshness"
          value={freshDays === null ? 'all' : String(freshDays)}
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
          <span className="text-secondary text-sm">
            {filtered.length} {filtered.length === 1 ? 'role' : 'roles'}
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

      {!loading && !error && jobs && filtered.length === 0 && (
        <div className="card empty-state">
          {jobs.length === 0 ? (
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
              <p>Try a different search term or segment.</p>
              <p style={{ marginTop: 16 }}>
                <button type="button" className="btn" onClick={clearFilters}>
                  Clear filters
                </button>
              </p>
            </>
          )}
        </div>
      )}

      {!loading && !error && pageJobs.length > 0 && (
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
                {pageJobs.map((job) => (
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
                disabled={currentPage <= 1}
                onClick={() =>
                  updateParams({ page: String(currentPage - 1) })
                }
              >
                Previous
              </button>
              <span className="page-info">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                className="btn"
                disabled={currentPage >= totalPages}
                onClick={() =>
                  updateParams({ page: String(currentPage + 1) })
                }
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
