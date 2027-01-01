import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { Application } from '../api/types'
import {
  ApplicationStatusBadge,
  EligibilityBadge,
} from '../components/badges'
import { formatDateTime } from '../lib/format'

type ActionState =
  | { kind: 'idle' }
  | { kind: 'confirm-approve' }
  | { kind: 'confirm-reject' }
  | { kind: 'working' }
  | { kind: 'error'; message: string }

function shortHash(hash: string): string {
  return hash.length > 20 ? `${hash.slice(0, 20)}…` : hash
}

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

export default function ApplicationDetailPage() {
  const { applicationId: applicationIdParam } = useParams()
  const applicationId = Number(applicationIdParam)
  const validId = Number.isInteger(applicationId) && applicationId > 0

  const [reloadKey, setReloadKey] = useState(0)
  const [loadState, setLoadState] = useState<{
    applicationId: number
    reloadKey: number
    application: Application | null
    error: string | null
    notFound: boolean
  }>({
    applicationId,
    reloadKey: 0,
    application: null,
    error: null,
    notFound: false,
  })

  useEffect(() => {
    if (!validId) return
    let cancelled = false
    api
      .getApplication(applicationId)
      .then((application) => {
        if (cancelled) return
        setLoadState({
          applicationId,
          reloadKey,
          application,
          error: null,
          notFound: false,
        })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        const notFound = err instanceof ApiError && err.status === 404
        setLoadState({
          applicationId,
          reloadKey,
          application: null,
          error: notFound
            ? null
            : err instanceof ApiError
              ? err.message
              : 'Failed to load this application.',
          notFound,
        })
      })
    return () => {
      cancelled = true
    }
  }, [applicationId, validId, reloadKey])

  const [action, setAction] = useState<ActionState>({ kind: 'idle' })
  const [note, setNote] = useState('')
  const [copied, setCopied] = useState(false)
  const [editingResume, setEditingResume] = useState(false)
  const [resumeDraft, setResumeDraft] = useState('')
  const [resumeSaving, setResumeSaving] = useState(false)
  const [resumeError, setResumeError] = useState<string | null>(null)
  const [resumeNotice, setResumeNotice] = useState<string | null>(null)
  const [overrideAcknowledged, setOverrideAcknowledged] = useState(false)
  const [overrideReason, setOverrideReason] = useState('')

  const current =
    loadState.applicationId === applicationId &&
    loadState.reloadKey === reloadKey
      ? loadState
      : null
  const application = current?.application ?? null
  const loadError = current?.error ?? null
  const notFound = !validId || (current?.notFound ?? false)
  const loading =
    validId && application === null && loadError === null && !notFound

  async function confirmAction() {
    if (!application) return
    const decision = action.kind
    if (decision !== 'confirm-approve' && decision !== 'confirm-reject') return
    setAction({ kind: 'working' })
    try {
      const eligibilityBlocked = application.eligibility_status === 'ineligible'
      const updated =
        decision === 'confirm-approve'
          ? eligibilityBlocked
            ? await api.approveApplication(
                application.id,
                note.trim() || undefined,
                {
                  acknowledged: overrideAcknowledged,
                  reason: overrideReason.trim(),
                },
              )
            : await api.approveApplication(
                application.id,
                note.trim() || undefined,
              )
          : await api.rejectApplication(application.id, note.trim() || undefined)
      setLoadState({
        applicationId,
        reloadKey,
        application: updated,
        error: null,
        notFound: false,
      })
      setAction({ kind: 'idle' })
      setNote('')
      setOverrideAcknowledged(false)
      setOverrideReason('')
    } catch (err) {
      setAction({
        kind: 'error',
        message:
          err instanceof ApiError ? err.message : 'This action failed. Please retry.',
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

  function startEditingResume() {
    if (!application) return
    setResumeDraft(application.resume_markdown)
    setResumeError(null)
    setResumeNotice(null)
    setAction({ kind: 'idle' })
    setEditingResume(true)
  }

  async function saveResume() {
    if (!application || resumeSaving) return
    if (!resumeDraft.trim()) {
      setResumeError('Resume markdown cannot be empty.')
      return
    }
    setResumeSaving(true)
    setResumeError(null)
    setResumeNotice(null)
    try {
      const wasApproved = application.status === 'approved'
      const updated = await api.editApplicationResume(
        application.id,
        resumeDraft,
      )
      setLoadState({
        applicationId,
        reloadKey,
        application: updated,
        error: null,
        notFound: false,
      })
      setEditingResume(false)
      setResumeNotice(
        wasApproved && updated.status === 'ready_for_review'
          ? 'Resume changed. Your previous approval was cleared — review the new content and approve it again.'
          : 'Resume saved with a new content hash. Review it before approving.',
      )
    } catch (err) {
      setResumeError(
        err instanceof ApiError
          ? err.message
          : 'Could not save the resume edit. Please try again.',
      )
    } finally {
      setResumeSaving(false)
    }
  }

  if (notFound) {
    return (
      <div className="page">
        <Link className="back-link" to="/applications">
          Back to applications
        </Link>
        <div className="card empty-state">
          <h2>Application not found</h2>
          <p>This application does not exist or is no longer available.</p>
        </div>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="page" aria-busy="true">
        <Link className="back-link" to="/applications">
          Back to applications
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

  if (loadError || !application) {
    return (
      <div className="page">
        <Link className="back-link" to="/applications">
          Back to applications
        </Link>
        <div className="alert alert--error" role="alert">
          <span style={{ flex: 1 }}>
            {loadError ?? 'Failed to load this application.'}
          </span>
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

  const readyForReview = application.status === 'ready_for_review'
  const hashMatches =
    application.approved_resume_sha256 !== null &&
    application.approved_resume_sha256 === application.resume_sha256
  const working = action.kind === 'working'
  const eligibilityBlocked = application.eligibility_status === 'ineligible'
  const overrideReady =
    !eligibilityBlocked ||
    (overrideAcknowledged && overrideReason.trim().length > 0)
  const canApprove = application.factuality_ok && overrideReady && !working

  return (
    <div className="page">
      <Link className="back-link" to="/applications">
        Back to applications
      </Link>

      <h1 className="detail-title">{application.title}</h1>
      <p className="detail-sub">
        {application.company} ·{' '}
        <Link to={`/jobs/${application.job_id}`}>View job</Link>
      </p>
      <div className="badges-row">
        <ApplicationStatusBadge status={application.status} />
        <EligibilityBadge status={application.eligibility_status} />
        <span className="badge">
          Score <span className="score">{application.overall_score}</span>
        </span>
        <span className="spacer" />
        <a
          className="btn"
          href={application.canonical_url}
          target="_blank"
          rel="noreferrer"
        >
          Original posting
        </a>
      </div>

      <div className="detail-grid">
        <div className="detail-main">
          <section className="card card-pad" aria-label="Prepared resume">
            <div className="panel-header">
              <h2 className="panel-title">Prepared resume</h2>
              <div className="chips-row">
                {!editingResume &&
                  (application.status === 'ready_for_review' ||
                    application.status === 'approved') && (
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={startEditingResume}
                    >
                      Edit resume
                    </button>
                  )}
                {!editingResume && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => copyMarkdown(application.resume_markdown)}
                  >
                    {copied ? 'Copied' : 'Copy Markdown'}
                  </button>
                )}
              </div>
            </div>
            {editingResume ? (
              <div className="stack-col">
                <label className="form-label" htmlFor="resume-markdown">
                  Resume markdown
                </label>
                <textarea
                  id="resume-markdown"
                  className="textarea-input"
                  rows={18}
                  value={resumeDraft}
                  onChange={(event) => setResumeDraft(event.target.value)}
                />
                {resumeError && (
                  <div className="alert alert--error" role="alert">
                    {resumeError}
                  </div>
                )}
                <div className="chips-row">
                  <button
                    type="button"
                    className="btn btn--primary btn--sm"
                    disabled={resumeSaving}
                    onClick={saveResume}
                  >
                    {resumeSaving ? 'Saving…' : 'Save resume'}
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={resumeSaving}
                    onClick={() => {
                      setEditingResume(false)
                      setResumeError(null)
                    }}
                  >
                    Cancel
                  </button>
                </div>
                <p className="text-tertiary text-xs" style={{ margin: 0 }}>
                  Saving recomputes the content hash. Editing an approved resume
                  clears its approval until you review and approve the new text.
                </p>
              </div>
            ) : (
              <>
                {resumeNotice && (
                  <div
                    className="alert alert--success"
                    role="status"
                    style={{ marginBottom: 12 }}
                  >
                    {resumeNotice}
                  </div>
                )}
                <pre className="resume-preview" style={{ marginTop: 0 }}>
                  {application.resume_markdown}
                </pre>
              </>
            )}
            {!editingResume && (
              <p className="text-tertiary text-xs" style={{ marginTop: 10 }}>
                SHA-256{' '}
                <span className="hash-value" title={application.resume_sha256}>
                  {shortHash(application.resume_sha256)}
                </span>
              </p>
            )}
          </section>

          <section className="card card-pad" aria-label="Evidence summary">
            <h2 className="panel-title">Evidence summary</h2>

            <div className="component-row" style={{ marginBottom: 6 }}>
              <span className="component-label">Required coverage</span>
              <span className="score-bar" aria-hidden="true">
                <span
                  className="score-fill"
                  style={{
                    width: `${Math.max(
                      0,
                      Math.min(100, application.required_coverage * 100),
                    )}%`,
                  }}
                />
              </span>
              <span className="component-value">
                {Math.round(application.required_coverage * 100)}%
              </span>
            </div>

            <div className="chips-row" style={{ marginTop: 10 }}>
              {application.factuality_ok ? (
                <span className="badge badge--success">
                  Factuality check passed
                </span>
              ) : (
                <span className="badge badge--danger">
                  Factuality check failed
                </span>
              )}
            </div>

            {application.warnings.length > 0 && (
              <div className="stack-col" style={{ marginTop: 14 }}>
                {application.warnings.map((warning) => (
                  <div key={warning} className="alert alert--warning">
                    {warning}
                  </div>
                ))}
              </div>
            )}

            <NameList
              title="Matched requirements"
              names={application.matched_requirements}
            />
            <NameList
              title="Needs your confirmation"
              names={application.pending_confirmation}
            />
            <NameList title="Gaps" names={application.gaps} />

            {application.bullets.length > 0 && (
              <>
                <h3 className="match-section-title">Selected evidence</h3>
                <ul className="plain-list">
                  {application.bullets.map((bullet, index) => (
                    <li key={`${bullet.source_label}-${index}`}>
                      {bullet.text}{' '}
                      <span className="text-tertiary">— {bullet.source_label}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        </div>

        <aside className="detail-aside">
          <section className="card card-pad" aria-label="Decision">
            <h2 className="panel-title">Decision</h2>

            {application.status === 'approved' && (
              <div className="stack-col">
                {hashMatches ? (
                  <div className="alert alert--success">
                    Approved resume verified — the content hash matches the
                    prepared resume exactly.
                  </div>
                ) : (
                  <div className="alert alert--warning">
                    The resume changed after approval. Re-approval is required
                    before any submission.
                  </div>
                )}
                {application.eligibility_override_acknowledged && (
                  <div className="alert alert--warning">
                    Eligibility override recorded
                    {application.eligibility_override_at &&
                      ` on ${formatDateTime(application.eligibility_override_at)}`}
                    {application.eligibility_override_reason && (
                      <>
                        <br />
                        Reason: {application.eligibility_override_reason}
                      </>
                    )}
                  </div>
                )}
                <p className="text-secondary text-sm" style={{ margin: 0 }}>
                  Approved {formatDateTime(application.approved_at)}
                  {application.approval_note && (
                    <>
                      <br />
                      “{application.approval_note}”
                    </>
                  )}
                </p>
                <p className="text-tertiary text-xs" style={{ margin: 0 }}>
                  Approval records your review of this exact resume. CareerOS
                  never submits automatically.
                </p>
              </div>
            )}

            {application.status === 'rejected' && (
              <div className="stack-col">
                <p className="text-secondary text-sm" style={{ margin: 0 }}>
                  Rejected {formatDateTime(application.rejected_at)}
                  {application.rejection_reason && (
                    <>
                      <br />
                      Reason: {application.rejection_reason}
                    </>
                  )}
                </p>
              </div>
            )}

            {application.status === 'submitted' && (
              <p className="text-secondary text-sm" style={{ margin: 0 }}>
                Submitted {formatDateTime(application.submitted_at)}. This state
                is recorded locally; CareerOS does not submit applications
                automatically.
              </p>
            )}

            {application.status === 'withdrawn' && (
              <p className="text-secondary text-sm" style={{ margin: 0 }}>
                This application was withdrawn after approval.
              </p>
            )}

            {readyForReview && (
              <>
                {!application.factuality_ok && (
                  <div className="alert alert--error" style={{ marginBottom: 12 }}>
                    This application cannot be approved: its factuality check
                    failed. Review the evidence summary before deciding.
                  </div>
                )}
                {eligibilityBlocked && (
                  <div className="stack-col" style={{ marginBottom: 12 }}>
                    <div className="alert alert--error">
                      Hard eligibility requirements failed for this listing.
                      Normal approval is blocked; approving anyway requires an
                      explicit override acknowledgement and a recorded reason.
                    </div>
                    <label
                      className="checkbox-row"
                      htmlFor="eligibility-override-ack"
                    >
                      <input
                        id="eligibility-override-ack"
                        type="checkbox"
                        checked={overrideAcknowledged}
                        onChange={(event) =>
                          setOverrideAcknowledged(event.target.checked)
                        }
                      />
                      <span>
                        I understand this role is marked not eligible and I
                        want to override the block.
                      </span>
                    </label>
                    <label
                      className="form-label"
                      htmlFor="eligibility-override-reason"
                    >
                      Override reason
                    </label>
                    <textarea
                      id="eligibility-override-reason"
                      className="textarea-input"
                      maxLength={2000}
                      rows={3}
                      value={overrideReason}
                      placeholder="Why are you applying despite the eligibility warning?"
                      onChange={(event) => setOverrideReason(event.target.value)}
                    />
                  </div>
                )}
                <div className="decision-actions">
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={!canApprove}
                    onClick={() => {
                      setAction({ kind: 'confirm-approve' })
                      setNote('')
                    }}
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={working}
                    onClick={() => {
                      setAction({ kind: 'confirm-reject' })
                      setNote('')
                    }}
                  >
                    Reject
                  </button>
                </div>

                {(action.kind === 'confirm-approve' ||
                  action.kind === 'confirm-reject') && (
                  <div className="confirm-panel">
                    <label htmlFor="decision-note">
                      {action.kind === 'confirm-approve'
                        ? 'Approval note (optional)'
                        : 'Rejection reason (optional)'}
                    </label>
                    <textarea
                      id="decision-note"
                      className="textarea-input"
                      maxLength={2000}
                      rows={3}
                      value={note}
                      placeholder={
                        action.kind === 'confirm-approve'
                          ? 'Why are you approving this resume?'
                          : 'Why are you rejecting this application?'
                      }
                      onChange={(event) => setNote(event.target.value)}
                    />
                    <div className="confirm-actions">
                      <button
                        type="button"
                        className={
                          action.kind === 'confirm-approve'
                            ? 'btn btn--primary btn--sm'
                            : 'btn btn--sm'
                        }
                        disabled={
                          action.kind === 'confirm-approve'
                            ? !canApprove
                            : working
                        }
                        onClick={confirmAction}
                      >
                        {action.kind === 'confirm-approve'
                          ? 'Confirm approval'
                          : 'Confirm rejection'}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => setAction({ kind: 'idle' })}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {working && (
                  <p className="text-secondary text-sm" style={{ marginTop: 12 }}>
                    Saving decision…
                  </p>
                )}

                {action.kind === 'error' && (
                  <div className="alert alert--error" role="alert" style={{ marginTop: 12 }}>
                    {action.message}
                  </div>
                )}

                <p className="text-tertiary text-xs" style={{ marginTop: 12 }}>
                  Approval binds to this exact resume (content hash). Any later
                  change requires re-approval.
                </p>
              </>
            )}
          </section>

          <section className="card card-pad" aria-label="Application details">
            <h2 className="panel-title">Details</h2>
            <dl className="fact-list">
              <div className="fact-row">
                <dt>Overall score</dt>
                <dd>{application.overall_score} / 100</dd>
              </div>
              <div className="fact-row">
                <dt>Eligibility</dt>
                <dd>
                  <EligibilityBadge status={application.eligibility_status} />
                </dd>
              </div>
              <div className="fact-row">
                <dt>Profile version</dt>
                <dd>v{application.profile_version}</dd>
              </div>
              <div className="fact-row">
                <dt>Scoring version</dt>
                <dd className="mono">{application.scoring_version}</dd>
              </div>
              <div className="fact-row">
                <dt>Prepared</dt>
                <dd>{formatDateTime(application.created_at)}</dd>
              </div>
              <div className="fact-row">
                <dt>Updated</dt>
                <dd>{formatDateTime(application.updated_at)}</dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  )
}
