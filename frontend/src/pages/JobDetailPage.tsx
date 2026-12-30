import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { MatchResult, StoredJob, TailorResponse } from '../api/types'
import { EligibilityBadge, SegmentBadge, WorkModeBadge } from '../components/badges'
import {
  employmentTypeLabel,
  formatDateTime,
  locationLabel,
  seniorityLabel,
} from '../lib/format'

const COMPONENT_LABELS: Record<string, string> = {
  required_skill_coverage: 'Required skills',
  project_evidence: 'Project evidence',
  seniority_fit: 'Seniority fit',
  preferred_skill_coverage: 'Preferred skills',
  location_fit: 'Location fit',
}

function componentLabel(key: string): string {
  const known = COMPONENT_LABELS[key]
  if (known) return known
  const words = key.replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

function scoreBand(score: number): 'good' | 'ok' | 'low' {
  if (score >= 70) return 'good'
  if (score >= 45) return 'ok'
  return 'low'
}

function MatchPanel({ job }: { job: StoredJob }) {
  const [runKey, setRunKey] = useState(0)
  const [state, setState] = useState<{
    jobId: number
    runKey: number
    result: MatchResult | null
    error: string | null
  }>({ jobId: job.id, runKey: 0, result: null, error: null })

  useEffect(() => {
    let cancelled = false
    api
      .matchJob(job.id)
      .then((result) => {
        if (cancelled) return
        setState({ jobId: job.id, runKey, result, error: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setState({
          jobId: job.id,
          runKey,
          result: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Matching failed. Please try again.',
        })
      })
    return () => {
      cancelled = true
    }
  }, [job.id, runKey])

  const current =
    state.jobId === job.id && state.runKey === runKey ? state : null
  const result = current?.result ?? null
  const error = current?.error ?? null
  const loading = result === null && error === null
  const band = result ? scoreBand(result.overall_score) : 'ok'

  return (
    <section className="card card-pad" aria-label="Match result">
      <div className="panel-header">
        <h2 className="panel-title">Match</h2>
        <button
          type="button"
          className="btn btn--sm"
          disabled={loading}
          onClick={() => setRunKey((key) => key + 1)}
        >
          {loading ? 'Matching…' : 'Re-run match'}
        </button>
      </div>

      {loading && (
        <div aria-busy="true" aria-label="Matching in progress">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {error && (
        <div className="alert alert--error" role="alert">
          {error}
        </div>
      )}

      {result && (
        <>
          <div className="match-score-row">
            <span className={`match-score-value score-band--${band}`}>
              {result.overall_score}
            </span>
            <span className="score-unit">/ 100</span>
            <EligibilityBadge status={result.eligibility.status} />
          </div>

          {result.eligibility.issues.length > 0 && (
            <ul className="issue-list">
              {result.eligibility.issues.map((issue, index) => (
                <li
                  key={`${issue.code}-${index}`}
                  className={issue.blocking ? 'issue--blocking' : undefined}
                >
                  <span style={{ flex: 1 }}>{issue.message}</span>
                  {issue.blocking && (
                    <span className="badge badge--danger">Blocking</span>
                  )}
                </li>
              ))}
            </ul>
          )}

          {Object.keys(result.component_scores).length > 0 && (
            <div className="component-rows">
              {Object.entries(result.component_scores).map(([key, value]) => (
                <div key={key} className="component-row">
                  <span className="component-label">{componentLabel(key)}</span>
                  <span className="score-bar" aria-hidden="true">
                    <span
                      className={`score-fill score-fill--${scoreBand(value)}`}
                      style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
                    />
                  </span>
                  <span className="component-value">{Math.round(value)}</span>
                </div>
              ))}
            </div>
          )}

          {result.strong_matches.length > 0 && (
            <>
              <h3 className="match-section-title">Strong matches</h3>
              <ul className="evidence-list">
                {result.strong_matches.map((match) => (
                  <li key={match.requirement}>
                    <span className="font-medium">{match.requirement}</span>
                    {match.evidence.length > 0 && (
                      <span className="chips-row">
                        {match.evidence.slice(0, 3).map((item) => (
                          <span key={item} className="badge">
                            {item}
                          </span>
                        ))}
                        {match.evidence.length > 3 && (
                          <span className="text-tertiary text-xs">
                            +{match.evidence.length - 3} more
                          </span>
                        )}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}

          {result.missing_requirements.length > 0 && (
            <>
              <h3 className="match-section-title">Gaps</h3>
              <ul className="plain-list">
                {result.missing_requirements.map((name) => (
                  <li key={name}>{name}</li>
                ))}
              </ul>
            </>
          )}

          {result.uncertain_requirements.length > 0 && (
            <>
              <h3 className="match-section-title">Unconfirmed evidence</h3>
              <ul className="plain-list">
                {result.uncertain_requirements.map((name) => (
                  <li key={name}>
                    {name}{' '}
                    <span className="text-tertiary">
                      (extracted, not yet confirmed)
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}

          <details>
            <summary>How this score was calculated</summary>
            <div className="explanation-box">{result.explanation}</div>
          </details>
          <p className="text-tertiary text-xs" style={{ marginTop: 10 }}>
            Scoring version {result.scoring_version}
          </p>
        </>
      )}
    </section>
  )
}

type TailorState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'loaded'; data: TailorResponse }
  | { status: 'error'; message: string }

function NameList({ title, names }: { title: string; names: string[] }) {
  if (names.length === 0) return null
  return (
    <>
      <h3 className="match-section-title">{title}</h3>
      <ul className="plain-list">
        {names.map((name) => (
          <li key={name}>{name}</li>
        ))}
      </ul>
    </>
  )
}

function TailorPanel({ job }: { job: StoredJob }) {
  const [state, setState] = useState<TailorState>({ status: 'idle' })
  const [copied, setCopied] = useState(false)

  async function run() {
    setState({ status: 'loading' })
    setCopied(false)
    try {
      const data = await api.tailorJob(job.id)
      setState({ status: 'loaded', data })
    } catch (err) {
      setState({
        status: 'error',
        message:
          err instanceof ApiError ? err.message : 'Tailoring failed. Please try again.',
      })
    }
  }

  async function copyMarkdown(markdown: string) {
    try {
      await navigator.clipboard.writeText(markdown)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  const loaded = state.status === 'loaded' ? state.data : null
  const tailoring = loaded?.tailoring
  const hasRequirements =
    tailoring !== undefined &&
    tailoring.matched_requirements.length +
      tailoring.pending_confirmation.length +
      tailoring.gaps.length >
      0

  return (
    <section className="card card-pad" aria-label="Tailored resume draft">
      <div className="panel-header">
        <h2 className="panel-title">Tailored resume draft</h2>
        <button
          type="button"
          className="btn btn--sm"
          disabled={state.status === 'loading'}
          onClick={run}
        >
          {state.status === 'loading'
            ? 'Generating…'
            : loaded
              ? 'Regenerate draft'
              : 'Generate draft'}
        </button>
      </div>

      {state.status === 'idle' && (
        <p className="text-secondary" style={{ margin: 0 }}>
          Builds a reviewable resume draft from your confirmed profile evidence
          only. Unreviewed claims are listed for your confirmation instead of
          being used, and nothing is submitted automatically.
        </p>
      )}

      {state.status === 'error' && (
        <div className="alert alert--error" role="alert">
          {state.message}
        </div>
      )}

      {tailoring && loaded && (
        <>
          <div className="chips-row" style={{ marginBottom: 4 }}>
            {tailoring.factuality.ok ? (
              <span className="badge badge--success">Factuality check passed</span>
            ) : (
              <span className="badge badge--danger">Factuality issues found</span>
            )}
            {hasRequirements && (
              <span className="badge">
                Required coverage{' '}
                {Math.round(tailoring.required_coverage * 100)}%
              </span>
            )}
          </div>

          {tailoring.warnings.length > 0 && (
            <div className="stack-col" style={{ marginTop: 12 }}>
              {tailoring.warnings.map((warning) => (
                <div key={warning} className="alert alert--warning">
                  {warning}
                </div>
              ))}
            </div>
          )}

          {tailoring.skills_line.length > 0 && (
            <>
              <h3 className="match-section-title">Skills line</h3>
              <div className="chips-row">
                {tailoring.skills_line.map((skill) => (
                  <span key={skill} className="badge badge--accent">
                    {skill}
                  </span>
                ))}
              </div>
            </>
          )}

          <NameList title="Matched requirements" names={tailoring.matched_requirements} />
          <NameList
            title="Needs your confirmation"
            names={tailoring.pending_confirmation}
          />
          <NameList title="Gaps" names={tailoring.gaps} />

          {tailoring.bullets.length > 0 && (
            <>
              <h3 className="match-section-title">Selected evidence</h3>
              <ul className="plain-list">
                {tailoring.bullets.map((bullet, index) => (
                  <li key={`${bullet.source_label}-${index}`}>
                    {bullet.text}{' '}
                    <span className="text-tertiary">— {bullet.source_label}</span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {!tailoring.factuality.ok && tailoring.factuality.issues.length > 0 && (
            <>
              <h3 className="match-section-title">Factuality issues</h3>
              <ul className="plain-list">
                {tailoring.factuality.issues.map((issue, index) => (
                  <li key={`${issue.code}-${index}`}>{issue.message}</li>
                ))}
              </ul>
            </>
          )}

          <div className="panel-header" style={{ marginTop: 18, marginBottom: 0 }}>
            <h3 className="match-section-title" style={{ margin: 0 }}>
              Resume draft (Markdown)
            </h3>
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => copyMarkdown(loaded.resume.markdown)}
            >
              {copied ? 'Copied' : 'Copy Markdown'}
            </button>
          </div>
          <pre className="resume-preview">{loaded.resume.markdown}</pre>
          <p className="text-tertiary text-xs" style={{ marginTop: 8 }}>
            Draft for your review only — generated from confirmed evidence, never
            submitted automatically.
          </p>
        </>
      )}
    </section>
  )
}

export default function JobDetailPage() {
  const navigate = useNavigate()
  const { jobId: jobIdParam } = useParams()
  const jobId = Number(jobIdParam)
  const validId = Number.isInteger(jobId) && jobId > 0

  const [reloadKey, setReloadKey] = useState(0)
  const [loadState, setLoadState] = useState<{
    jobId: number
    reloadKey: number
    job: StoredJob | null
    error: string | null
    notFound: boolean
  }>({ jobId, reloadKey: 0, job: null, error: null, notFound: false })

  useEffect(() => {
    if (!validId) return
    let cancelled = false
    api
      .getJob(jobId)
      .then((job) => {
        if (cancelled) return
        setLoadState({ jobId, reloadKey, job, error: null, notFound: false })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        const notFound = err instanceof ApiError && err.status === 404
        setLoadState({
          jobId,
          reloadKey,
          job: null,
          error: notFound
            ? null
            : err instanceof ApiError
              ? err.message
              : 'Failed to load this job.',
          notFound,
        })
      })
    return () => {
      cancelled = true
    }
  }, [jobId, validId, reloadKey])

  const [expanded, setExpanded] = useState(false)
  const paragraphs = useMemo(() => {
    const current =
      loadState.jobId === jobId && loadState.reloadKey === reloadKey
        ? loadState.job
        : null
    if (!current) return []
    return current.description
      .split(/\n{2,}/)
      .map((part) => part.trim())
      .filter(Boolean)
  }, [loadState, jobId, reloadKey])

  const current =
    loadState.jobId === jobId && loadState.reloadKey === reloadKey
      ? loadState
      : null
  const job = current?.job ?? null
  const jobError = current?.error ?? null
  const notFound = !validId || (current?.notFound ?? false)
  const loading = validId && job === null && jobError === null && !notFound

  const [prepareBusy, setPrepareBusy] = useState(false)
  const [prepareError, setPrepareError] = useState<string | null>(null)

  async function prepareApplication() {
    if (!job) return
    setPrepareBusy(true)
    setPrepareError(null)
    try {
      const application = await api.prepareApplication(job.id)
      navigate(`/applications/${application.id}`)
    } catch (err) {
      setPrepareError(
        err instanceof ApiError
          ? err.message
          : 'Could not prepare this application.',
      )
      setPrepareBusy(false)
    }
  }

  if (notFound) {
    return (
      <div className="page">
        <Link className="back-link" to="/jobs">
          Back to jobs
        </Link>
        <div className="card empty-state">
          <h2>Job not found</h2>
          <p>This listing does not exist or is no longer available.</p>
        </div>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="page" aria-busy="true">
        <Link className="back-link" to="/jobs">
          Back to jobs
        </Link>
        <div className="card card-pad">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      </div>
    )
  }

  if (jobError || !job) {
    return (
      <div className="page">
        <Link className="back-link" to="/jobs">
          Back to jobs
        </Link>
        <div className="alert alert--error" role="alert">
          <span style={{ flex: 1 }}>{jobError ?? 'Failed to load this job.'}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Retry
          </button>
        </div>
      </div>
    )
  }

  const visibleParagraphs = expanded ? paragraphs : paragraphs.slice(0, 6)

  return (
    <div className="page">
      <Link className="back-link" to="/jobs">
        Back to jobs
      </Link>

      <h1 className="detail-title">{job.title}</h1>
      <p className="detail-sub">
        {job.company} · {locationLabel(job)}
      </p>
      <div className="badges-row">
        <SegmentBadge segment={job.segment} />
        <WorkModeBadge mode={job.location.work_mode} />
        <span className="badge">{employmentTypeLabel(job.employment_type)}</span>
        {job.seniority !== 'unknown' && (
          <span className="badge">{seniorityLabel(job.seniority)}</span>
        )}
        {job.status === 'confirmed_closed' && (
          <span className="badge badge--danger">Closed</span>
        )}
        {job.status === 'possibly_closed' && (
          <span className="badge badge--warning">Possibly closed</span>
        )}
        <span className="spacer" />
        <button
          type="button"
          className="btn"
          disabled={prepareBusy}
          onClick={prepareApplication}
        >
          {prepareBusy ? 'Preparing…' : 'Prepare application'}
        </button>
        <a
          className="btn btn--primary"
          href={job.canonical_url}
          target="_blank"
          rel="noreferrer"
        >
          View original posting
        </a>
      </div>
      {prepareError && (
        <div className="alert alert--error" role="alert" style={{ marginBottom: 20 }}>
          {prepareError}
        </div>
      )}

      <div className="detail-grid">
        <div className="detail-main">
          <section className="card card-pad" aria-label="Job description">
            <h2 className="panel-title">About the role</h2>
            {paragraphs.length === 0 ? (
              <p className="text-tertiary" style={{ margin: 0 }}>
                No description is available for this listing.
              </p>
            ) : (
              <>
                <div className="description-text">
                  {visibleParagraphs.map((paragraph, index) => (
                    <p key={index}>{paragraph}</p>
                  ))}
                </div>
                {paragraphs.length > 6 && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    style={{ marginTop: 12 }}
                    onClick={() => setExpanded((value) => !value)}
                  >
                    {expanded ? 'Show less' : 'Show full description'}
                  </button>
                )}
              </>
            )}
          </section>

          <TailorPanel job={job} />
        </div>

        <aside className="detail-aside">
          <MatchPanel job={job} />
          <section className="card card-pad" aria-label="Listing details">
            <h2 className="panel-title">Listing</h2>
            <dl className="fact-list">
              <div className="fact-row">
                <dt>Source</dt>
                <dd className="mono">{job.source}</dd>
              </div>
              <div className="fact-row">
                <dt>Published</dt>
                <dd>{formatDateTime(job.published_at)}</dd>
              </div>
              <div className="fact-row">
                <dt>First seen</dt>
                <dd>{formatDateTime(job.first_seen_at)}</dd>
              </div>
              <div className="fact-row">
                <dt>Last seen</dt>
                <dd>{formatDateTime(job.last_seen_at)}</dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  )
}
