import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type {
  Application,
  DataSummary,
  DeletionSummary,
  ResumeSummary,
} from '../api/types'
import { ApplicationStatusBadge } from '../components/badges'
import { formatDateTime } from '../lib/format'

interface LoadedData {
  reloadKey: number
  summary: DataSummary
  resumes: ResumeSummary[]
  applications: Application[]
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback
}

function profileSummaryText(result: DeletionSummary): string {
  return (
    `Deleted ${result.profile_versions_deleted} profile ` +
    `${result.profile_versions_deleted === 1 ? 'version' : 'versions'} and ` +
    `${result.applications_deleted} ` +
    `${result.applications_deleted === 1 ? 'application' : 'applications'}. ` +
    'Uploaded resume files were kept.'
  )
}

function allDataSummaryText(result: DeletionSummary): string {
  return (
    `Deleted ${result.resumes_deleted} ` +
    `${result.resumes_deleted === 1 ? 'resume' : 'resumes'} ` +
    `(${result.resume_files_deleted} ` +
    `${result.resume_files_deleted === 1 ? 'file' : 'files'}), ` +
    `${result.profile_versions_deleted} profile ` +
    `${result.profile_versions_deleted === 1 ? 'version' : 'versions'}, ` +
    `${result.applications_deleted} ` +
    `${result.applications_deleted === 1 ? 'application' : 'applications'}, ` +
    `and ${result.search_runs_deleted} search ` +
    `${result.search_runs_deleted === 1 ? 'run' : 'runs'}.`
  )
}

export default function DataPage() {
  const [reloadKey, setReloadKey] = useState(0)
  const [loaded, setLoaded] = useState<LoadedData | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  const [confirmProfile, setConfirmProfile] = useState(false)
  const [confirmAll, setConfirmAll] = useState(false)
  const [confirmText, setConfirmText] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all([api.getDataSummary(), api.listResumes(), api.listApplications()])
      .then(([summary, resumes, applications]) => {
        if (cancelled) return
        setLoaded({ reloadKey, summary, resumes, applications })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadError(
          errorMessage(err, 'Could not load your stored data. Please retry.'),
        )
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const current = loaded?.reloadKey === reloadKey ? loaded : null
  const summary = current?.summary ?? null
  const resumes = current?.resumes ?? []
  const applications = current?.applications ?? []
  const loading = summary === null && loadError === null

  function refresh(message: string) {
    setNotice(message)
    setLoadError(null)
    setActionError(null)
    setPendingDelete(null)
    setConfirmProfile(false)
    setConfirmAll(false)
    setConfirmText('')
    setReloadKey((key) => key + 1)
  }

  async function deleteResume(id: number) {
    if (busy) return
    setBusy(`resume-${id}`)
    setActionError(null)
    setNotice(null)
    try {
      await api.deleteResume(id)
      refresh(`Resume ${id} deleted, including its stored file and record.`)
    } catch (err) {
      setActionError(errorMessage(err, 'Could not delete the resume.'))
    } finally {
      setBusy(null)
    }
  }

  async function deleteApplication(id: number) {
    if (busy) return
    setBusy(`application-${id}`)
    setActionError(null)
    setNotice(null)
    try {
      await api.deleteApplication(id)
      refresh(`Application ${id} deleted with its generated resume.`)
    } catch (err) {
      setActionError(errorMessage(err, 'Could not delete the application.'))
    } finally {
      setBusy(null)
    }
  }

  async function deleteProfile() {
    if (busy) return
    setBusy('profile')
    setActionError(null)
    setNotice(null)
    try {
      const result = await api.deleteProfile()
      refresh(profileSummaryText(result))
    } catch (err) {
      setActionError(
        errorMessage(err, 'Could not delete the profile and applications.'),
      )
    } finally {
      setBusy(null)
    }
  }

  async function deleteAll() {
    if (busy || confirmText.trim() !== 'DELETE') return
    setBusy('all')
    setActionError(null)
    setNotice(null)
    try {
      const result = await api.deleteAllData()
      refresh(allDataSummaryText(result))
    } catch (err) {
      setActionError(errorMessage(err, 'Could not delete all candidate data.'))
    } finally {
      setBusy(null)
    }
  }

  const profileEmpty =
    summary !== null &&
    summary.profile_versions === 0 &&
    summary.applications === 0

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Data</h1>
          <p className="page-subtitle">
            What CareerOS stores about you, and how to delete it.
          </p>
        </div>
      </div>

      {notice && (
        <div className="alert alert--success" role="status" style={{ marginBottom: 16 }}>
          {notice}
        </div>
      )}
      {actionError && (
        <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
          {actionError}
        </div>
      )}

      {loading && (
        <div className="card empty-state">
          <p>Loading stored data…</p>
        </div>
      )}

      {loadError && (
        <div className="alert alert--error" role="alert">
          {loadError}
        </div>
      )}

      {summary && (
        <div className="stack-sections">
          <section aria-label="Stored data summary">
            <div className="stat-grid">
              <div className="stat-tile">
                <div className="stat-value">{summary.resumes}</div>
                <div className="stat-label">Uploaded resumes</div>
              </div>
              <div className="stat-tile">
                <div className="stat-value">{summary.profile_versions}</div>
                <div className="stat-label">Profile versions</div>
              </div>
              <div className="stat-tile">
                <div className="stat-value">{summary.applications}</div>
                <div className="stat-label">Prepared applications</div>
              </div>
              <div className="stat-tile">
                <div className="stat-value">{summary.search_runs}</div>
                <div className="stat-label">Search runs</div>
              </div>
            </div>
          </section>

          <section className="card card-pad" aria-label="Retention policy">
            <h2 className="panel-title">Retention</h2>
            <p className="text-sm text-secondary" style={{ margin: 0 }}>
              Candidate data is kept until you delete it; nothing expires
              automatically. Uploaded resume files, extracted profile versions,
              prepared applications, and search runs are the candidate data
              stored locally. Job listings and job-board configuration are
              public data and are not removed here. Deleting an uploaded resume
              removes the file and its record but keeps the profile extracted
              from it; deleting the profile also removes every prepared
              application built from it.
            </p>
          </section>

          <section className="card card-pad" aria-label="Uploaded resumes">
            <h2 className="panel-title">Uploaded resumes</h2>
            {resumes.length === 0 ? (
              <p className="text-sm text-secondary" style={{ margin: 0 }}>
                No uploaded resumes.
              </p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Hash</th>
                      <th>Uploaded</th>
                      <th aria-label="Actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {resumes.map((resume) => {
                      const key = `resume-${resume.id}`
                      const pending = pendingDelete === key
                      return (
                        <tr key={resume.id}>
                          <td>
                            <div className="title-cell">
                              <span className="font-medium">
                                {resume.file_type.toUpperCase()}
                              </span>
                              {resume.is_original && (
                                <span className="badge">Original</span>
                              )}
                            </div>
                          </td>
                          <td className="mono text-xs">
                            {resume.file_hash.slice(0, 12)}
                          </td>
                          <td className="nowrap text-secondary">
                            {formatDateTime(resume.created_at)}
                          </td>
                          <td className="nowrap">
                            {pending ? (
                              <div className="chips-row">
                                <button
                                  type="button"
                                  className="btn btn--sm"
                                  disabled={busy !== null}
                                  aria-label={`Confirm delete resume ${resume.id}`}
                                  onClick={() => deleteResume(resume.id)}
                                >
                                  {busy === key ? 'Deleting…' : 'Confirm delete'}
                                </button>
                                <button
                                  type="button"
                                  className="btn btn--sm"
                                  disabled={busy !== null}
                                  onClick={() => setPendingDelete(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                className="btn btn--sm"
                                disabled={busy !== null}
                                aria-label={`Delete resume ${resume.id}`}
                                onClick={() => setPendingDelete(key)}
                              >
                                Delete
                              </button>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card card-pad" aria-label="Prepared applications">
            <h2 className="panel-title">Prepared applications</h2>
            {applications.length === 0 ? (
              <p className="text-sm text-secondary" style={{ margin: 0 }}>
                No prepared applications.
              </p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Updated</th>
                      <th aria-label="Actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {applications.map((application) => {
                      const key = `application-${application.id}`
                      const pending = pendingDelete === key
                      return (
                        <tr key={application.id}>
                          <td>
                            <Link
                              className="row-link"
                              to={`/applications/${application.id}`}
                            >
                              {application.title}
                            </Link>
                            <div className="title-sub">
                              {application.company}
                            </div>
                          </td>
                          <td>
                            <ApplicationStatusBadge
                              status={application.status}
                            />
                          </td>
                          <td className="nowrap text-secondary">
                            {formatDateTime(application.updated_at)}
                          </td>
                          <td className="nowrap">
                            {pending ? (
                              <div className="chips-row">
                                <button
                                  type="button"
                                  className="btn btn--sm"
                                  disabled={busy !== null}
                                  aria-label={`Confirm delete application ${application.id}`}
                                  onClick={() =>
                                    deleteApplication(application.id)
                                  }
                                >
                                  {busy === key ? 'Deleting…' : 'Confirm delete'}
                                </button>
                                <button
                                  type="button"
                                  className="btn btn--sm"
                                  disabled={busy !== null}
                                  onClick={() => setPendingDelete(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                className="btn btn--sm"
                                disabled={busy !== null}
                                aria-label={`Delete application ${application.id}`}
                                onClick={() => setPendingDelete(key)}
                              >
                                Delete
                              </button>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card card-pad" aria-label="Delete profile data">
            <h2 className="panel-title">Profile and applications</h2>
            <p className="text-sm text-secondary" style={{ marginTop: 0 }}>
              Delete every extracted profile version and every prepared
              application (including generated resumes, approvals, and review
              history). Uploaded resume files are kept so you can extract the
              profile again.
            </p>
            {confirmProfile ? (
              <div className="confirm-panel">
                <p className="text-sm" style={{ marginTop: 0 }}>
                  Delete {summary.profile_versions} profile{' '}
                  {summary.profile_versions === 1 ? 'version' : 'versions'} and{' '}
                  {summary.applications}{' '}
                  {summary.applications === 1 ? 'application' : 'applications'}?
                  This cannot be undone.
                </p>
                <div className="confirm-actions">
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={busy !== null}
                    onClick={deleteProfile}
                  >
                    {busy === 'profile' ? 'Deleting…' : 'Confirm delete profile'}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={busy !== null}
                    onClick={() => setConfirmProfile(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                className="btn"
                disabled={busy !== null || profileEmpty}
                onClick={() => {
                  setConfirmProfile(true)
                  setConfirmAll(false)
                }}
              >
                Delete profile and applications
              </button>
            )}
          </section>

          <section className="card card-pad" aria-label="Delete all candidate data">
            <h2 className="panel-title">All candidate data</h2>
            <p className="text-sm text-secondary" style={{ marginTop: 0 }}>
              Delete everything CareerOS stores about you: uploaded resume files
              and their records, all profile versions, all prepared
              applications, and all search runs. Job listings and job-board
              configuration stay. This cannot be undone.
            </p>
            {confirmAll ? (
              <div className="confirm-panel">
                <label htmlFor="confirm-delete-all">
                  Type DELETE to confirm deleting all candidate data
                </label>
                <input
                  id="confirm-delete-all"
                  className="input"
                  value={confirmText}
                  onChange={(event) => setConfirmText(event.target.value)}
                  autoComplete="off"
                />
                <div className="confirm-actions">
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={busy !== null || confirmText.trim() !== 'DELETE'}
                    onClick={deleteAll}
                  >
                    {busy === 'all' ? 'Deleting…' : 'Delete all candidate data'}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={busy !== null}
                    onClick={() => {
                      setConfirmAll(false)
                      setConfirmText('')
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                className="btn"
                disabled={busy !== null}
                onClick={() => {
                  setConfirmAll(true)
                  setConfirmProfile(false)
                }}
              >
                Delete all candidate data
              </button>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
