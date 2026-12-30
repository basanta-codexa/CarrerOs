import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { Application } from '../api/types'
import {
  ApplicationStatusBadge,
  EligibilityBadge,
} from '../components/badges'
import { formatRelativeDate } from '../lib/format'

const STATUS_TABS = [
  { value: '', label: 'All' },
  { value: 'ready_for_review', label: 'Ready for review' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
] as const

function scoreBand(score: number): 'good' | 'ok' | 'low' {
  if (score >= 70) return 'good'
  if (score >= 45) return 'ok'
  return 'low'
}

export default function ApplicationsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const status = searchParams.get('status') ?? ''

  const [reloadKey, setReloadKey] = useState(0)
  const [loadState, setLoadState] = useState<{
    status: string
    reloadKey: number
    applications: Application[] | null
    error: string | null
  }>({ status, reloadKey: 0, applications: null, error: null })

  useEffect(() => {
    let cancelled = false
    api
      .listApplications(status || undefined)
      .then((applications) => {
        if (cancelled) return
        setLoadState({ status, reloadKey, applications, error: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadState({
          status,
          reloadKey,
          applications: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Failed to load applications. Please try again.',
        })
      })
    return () => {
      cancelled = true
    }
  }, [status, reloadKey])

  const current =
    loadState.status === status && loadState.reloadKey === reloadKey
      ? loadState
      : null
  const applications = current?.applications ?? null
  const error = current?.error ?? null
  const loading = applications === null && error === null

  function selectStatus(value: string) {
    const next = new URLSearchParams(searchParams)
    if (value) next.set('status', value)
    else next.delete('status')
    setSearchParams(next, { replace: true })
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Applications</h1>
          <p className="page-subtitle">
            Prepared applications waiting for your review. Nothing is submitted
            without your explicit approval.
          </p>
        </div>
      </div>

      <div className="toolbar">
        <div className="segmented" role="group" aria-label="Application status">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className="segmented-btn"
              aria-pressed={status === tab.value}
              onClick={() => selectStatus(tab.value)}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <span className="spacer" />
        {!loading && applications && (
          <span className="text-secondary text-sm">
            {applications.length}{' '}
            {applications.length === 1 ? 'application' : 'applications'}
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
        <div className="table-wrap" aria-busy="true" aria-label="Loading applications">
          {Array.from({ length: 5 }, (_, index) => (
            <div key={index} className="skeleton-row" />
          ))}
        </div>
      )}

      {!loading && !error && applications && applications.length === 0 && (
        <div className="card empty-state">
          {status ? (
            <>
              <h2>No applications with this status</h2>
              <p>Try a different status filter.</p>
              <p style={{ marginTop: 16 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => selectStatus('')}
                >
                  Show all applications
                </button>
              </p>
            </>
          ) : (
            <>
              <h2>No applications yet</h2>
              <p>
                Prepare an application from any job detail page. CareerOS builds
                the tailored resume for your review — approval is always yours.
              </p>
              <p style={{ marginTop: 16 }}>
                <Link className="btn btn--primary" to="/jobs">
                  Browse jobs
                </Link>
              </p>
            </>
          )}
        </div>
      )}

      {!loading && !error && applications && applications.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Application</th>
                <th scope="col">Status</th>
                <th scope="col">Score</th>
                <th scope="col">Eligibility</th>
                <th scope="col">Coverage</th>
                <th scope="col">Prepared</th>
              </tr>
            </thead>
            <tbody>
              {applications.map((application) => (
                <tr key={application.id}>
                  <td>
                    <span className="title-cell">
                      <Link
                        className="row-link"
                        to={`/applications/${application.id}`}
                      >
                        {application.title}
                      </Link>
                      <span className="title-sub">
                        {application.company} ·{' '}
                        <Link to={`/jobs/${application.job_id}`}>View job</Link>
                      </span>
                    </span>
                  </td>
                  <td>
                    <ApplicationStatusBadge status={application.status} />
                  </td>
                  <td>
                    <span className={`score score-band--${scoreBand(application.overall_score)}`}>
                      {application.overall_score}
                      <span className="score-unit">/100</span>
                    </span>
                  </td>
                  <td>
                    <EligibilityBadge status={application.eligibility_status} />
                  </td>
                  <td className="text-secondary nowrap">
                    {Math.round(application.required_coverage * 100)}%
                  </td>
                  <td className="text-secondary nowrap">
                    {formatRelativeDate(application.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
