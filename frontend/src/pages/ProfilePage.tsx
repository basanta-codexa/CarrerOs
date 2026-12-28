import { useEffect, useMemo, useRef, useState } from 'react'

import { api, ApiError } from '../api/client'
import type {
  CandidateProfile,
  ResumeSummary,
  VerificationStatus,
} from '../api/types'
import { VerificationBadge } from '../components/badges'
import { formatDateRange, formatDateTime } from '../lib/format'

const MAX_FILE_BYTES = 5 * 1024 * 1024

const SKILL_BADGE_CLASS: Record<VerificationStatus, string> = {
  extracted_unreviewed: ' badge--warning',
  candidate_confirmed: ' badge--success',
  candidate_corrected: ' badge--info',
  source_verified: ' badge--success',
  rejected: ' badge--danger',
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function shortHash(hash: string): string {
  return hash.length > 12 ? `${hash.slice(0, 12)}…` : hash
}

export default function ProfilePage() {
  const [reloadKey, setReloadKey] = useState(0)
  const [loadState, setLoadState] = useState<{
    reloadKey: number
    profile: CandidateProfile | null
    error: string | null
    notFound: boolean
  }>({ reloadKey: 0, profile: null, error: null, notFound: false })
  const [resumes, setResumes] = useState<ResumeSummary[]>([])

  useEffect(() => {
    let cancelled = false
    api
      .getProfile()
      .then((profile) => {
        if (cancelled) return
        setLoadState({ reloadKey, profile, error: null, notFound: false })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        const notFound = err instanceof ApiError && err.status === 404
        setLoadState({
          reloadKey,
          profile: null,
          error: notFound
            ? null
            : err instanceof ApiError
              ? err.message
              : 'Failed to load your profile.',
          notFound,
        })
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  useEffect(() => {
    let cancelled = false
    api
      .listResumes()
      .then((list) => {
        if (!cancelled) setResumes(list)
      })
      .catch(() => {
        if (!cancelled) setResumes([])
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const current = loadState.reloadKey === reloadKey ? loadState : null
  const profile = current?.profile ?? null
  const loadError = current?.error ?? null
  const notFound = current?.notFound ?? false
  const loadingProfile = profile === null && loadError === null && !notFound

  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [uploadBusy, setUploadBusy] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [confirmBusy, setConfirmBusy] = useState(false)
  const [confirmError, setConfirmError] = useState<string | null>(null)

  const counts = useMemo(() => {
    const statuses: VerificationStatus[] = []
    if (profile) {
      for (const skill of profile.skills) statuses.push(skill.verification_status)
      for (const project of profile.projects)
        statuses.push(project.verification_status)
      for (const education of profile.education)
        statuses.push(education.verification_status)
      for (const experience of profile.experiences)
        statuses.push(experience.verification_status)
      for (const record of profile.evidence_records)
        statuses.push(record.verification_status)
    }
    return {
      confirmed: statuses.filter(
        (s) =>
          s === 'candidate_confirmed' ||
          s === 'candidate_corrected' ||
          s === 'source_verified',
      ).length,
      unreviewed: statuses.filter((s) => s === 'extracted_unreviewed').length,
      rejected: statuses.filter((s) => s === 'rejected').length,
    }
  }, [profile])

  const skillGroups = useMemo(() => {
    const groups = new Map<string, CandidateProfile['skills']>()
    if (!profile) return []
    for (const skill of profile.skills) {
      const key = skill.category ?? 'Other'
      const existing = groups.get(key)
      if (existing) existing.push(skill)
      else groups.set(key, [skill])
    }
    return [...groups.entries()]
  }, [profile])

  function pickFile(file: File | null) {
    setUploadError(null)
    setNotice(null)
    if (!file) return
    const name = file.name.toLowerCase()
    if (!name.endsWith('.pdf') && !name.endsWith('.docx')) {
      setUploadError('Only PDF or DOCX resumes are supported.')
      return
    }
    if (file.size > MAX_FILE_BYTES) {
      setUploadError('This file is larger than the 5 MB limit.')
      return
    }
    setSelectedFile(file)
  }

  function clearSelectedFile() {
    setSelectedFile(null)
    setUploadError(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  async function upload() {
    if (!selectedFile || uploadBusy) return
    setUploadBusy(true)
    setUploadError(null)
    setNotice(null)
    try {
      const result = await api.uploadResume(selectedFile)
      setLoadState({
        reloadKey,
        profile: result.profile,
        error: null,
        notFound: false,
      })
      setSelectedFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
      setNotice(
        `Draft profile v${result.profile_version} created from your resume. ` +
          'Review the extraction below, then confirm the claims you recognize.',
      )
      try {
        setResumes(await api.listResumes())
      } catch {
        setResumes([])
      }
    } catch (err) {
      setUploadError(
        err instanceof ApiError ? err.message : 'Upload failed. Please try again.',
      )
    } finally {
      setUploadBusy(false)
    }
  }

  async function confirmProfile() {
    if (confirmBusy) return
    setConfirmBusy(true)
    setConfirmError(null)
    setNotice(null)
    try {
      const confirmed = await api.confirmProfile()
      setLoadState({
        reloadKey,
        profile: confirmed,
        error: null,
        notFound: false,
      })
      setNotice(
        `Profile v${confirmed.profile_version} confirmed. Matching, tailoring, ` +
          'and smart search will now use these claims.',
      )
    } catch (err) {
      setConfirmError(
        err instanceof ApiError
          ? err.message
          : 'Confirmation failed. Please try again.',
      )
    } finally {
      setConfirmBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Profile</h1>
          <p className="page-subtitle">
            Your resume becomes a draft profile. Nothing extracted is trusted
            until you review and confirm it.
          </p>
        </div>
      </div>

      {notice && (
        <div className="alert alert--success" style={{ marginBottom: 20 }}>
          {notice}
        </div>
      )}

      <div className="stack-sections">
        <section className="card card-pad" aria-label="Upload resume">
          <h2 className="panel-title">Resume</h2>
          <div
            className={`dropzone${dragActive ? ' dropzone--active' : ''}`}
            onDragOver={(event) => {
              event.preventDefault()
              setDragActive(true)
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(event) => {
              event.preventDefault()
              setDragActive(false)
              pickFile(event.dataTransfer.files?.[0] ?? null)
            }}
          >
            <p style={{ margin: '0 0 4px', fontWeight: 550 }}>
              Drag and drop your resume here
            </p>
            <p
              className="text-tertiary text-sm"
              style={{ margin: '0 auto 14px', maxWidth: 420 }}
            >
              PDF or DOCX, up to 5 MB. Parsing creates an unreviewed draft —
              nothing is used for matching until you confirm it.
            </p>
            <button
              type="button"
              className="btn"
              onClick={() => fileInputRef.current?.click()}
            >
              Browse files
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx"
              hidden
              aria-label="Choose resume file"
              onChange={(event) =>
                pickFile(event.target.files?.[0] ?? null)
              }
            />
          </div>

          {selectedFile && (
            <div className="file-row">
              <span>
                <span className="font-medium">{selectedFile.name}</span>{' '}
                <span className="text-tertiary">· {formatBytes(selectedFile.size)}</span>
              </span>
              <button
                type="button"
                className="btn btn--sm"
                onClick={clearSelectedFile}
              >
                Remove
              </button>
            </div>
          )}

          <div style={{ marginTop: 14, display: 'flex', gap: 8 }}>
            <button
              type="button"
              className="btn btn--primary"
              disabled={!selectedFile || uploadBusy}
              onClick={upload}
            >
              {uploadBusy ? 'Uploading and parsing…' : 'Upload resume'}
            </button>
          </div>

          {uploadError && (
            <div
              className="alert alert--error"
              role="alert"
              style={{ marginTop: 14 }}
            >
              {uploadError}
            </div>
          )}
        </section>

        {loadingProfile && (
          <section className="card card-pad" aria-busy="true">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </section>
        )}

        {loadError && (
          <div className="alert alert--error" role="alert">
            <span style={{ flex: 1 }}>{loadError}</span>
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => setReloadKey((key) => key + 1)}
            >
              Retry
            </button>
          </div>
        )}

        {notFound && !profile && (
          <div className="alert">
            No profile yet. Upload a resume above to create your first draft
            profile for review.
          </div>
        )}

        {profile && (
          <>
            <section className="card card-pad" aria-label="Profile summary">
              <div className="panel-header">
                <h2 className="panel-title">Profile summary</h2>
                <span className="badge">Version {profile.profile_version}</span>
              </div>
              <dl className="fact-list">
                <div className="fact-row">
                  <dt>Name</dt>
                  <dd>{profile.full_name}</dd>
                </div>
                {profile.email && (
                  <div className="fact-row">
                    <dt>Email</dt>
                    <dd>{profile.email}</dd>
                  </div>
                )}
                {profile.phone && (
                  <div className="fact-row">
                    <dt>Phone</dt>
                    <dd>{profile.phone}</dd>
                  </div>
                )}
                {profile.location && (
                  <div className="fact-row">
                    <dt>Location</dt>
                    <dd>{profile.location}</dd>
                  </div>
                )}
                {profile.experience_level && (
                  <div className="fact-row">
                    <dt>Experience level</dt>
                    <dd>{profile.experience_level}</dd>
                  </div>
                )}
                {profile.professional_links.length > 0 && (
                  <div className="fact-row">
                    <dt>Links</dt>
                    <dd>
                      {profile.professional_links.map((url) => (
                        <a
                          key={url}
                          href={url}
                          target="_blank"
                          rel="noreferrer"
                          className="mono"
                          style={{ display: 'block', fontSize: '0.75rem' }}
                        >
                          {url}
                        </a>
                      ))}
                    </dd>
                  </div>
                )}
              </dl>
              {profile.summary && (
                <p className="entry-body">{profile.summary}</p>
              )}
              <div className="chips-row" style={{ marginTop: 12 }}>
                {counts.confirmed > 0 && (
                  <span className="badge badge--success">
                    {counts.confirmed} confirmed
                  </span>
                )}
                {counts.unreviewed > 0 && (
                  <span className="badge badge--warning">
                    {counts.unreviewed} unreviewed
                  </span>
                )}
                {counts.rejected > 0 && (
                  <span className="badge badge--danger">
                    {counts.rejected} rejected
                  </span>
                )}
                {profile.evidence_records.length > 0 && (
                  <span className="badge">
                    {profile.evidence_records.length} evidence records
                  </span>
                )}
              </div>
            </section>

            {counts.unreviewed > 0 && (
              <>
                <div className="alert alert--warning" role="alert">
                  <span style={{ flex: 1 }}>
                    {counts.unreviewed}{' '}
                    {counts.unreviewed === 1 ? 'claim is' : 'claims are'} still
                    unreviewed. Review the extraction below, then confirm to
                    use them in matching and tailoring. Confirming marks every
                    unreviewed claim as confirmed; rejected claims stay
                    rejected.
                  </span>
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={confirmBusy}
                    onClick={confirmProfile}
                  >
                    {confirmBusy ? 'Confirming…' : 'Confirm profile'}
                  </button>
                </div>
                {confirmError && (
                  <div className="alert alert--error" role="alert">
                    {confirmError}
                  </div>
                )}
              </>
            )}

            {profile.skills.length > 0 && (
              <section className="card card-pad" aria-label="Skills">
                <h2 className="panel-title">Skills</h2>
                {skillGroups.map(([group, skills]) => (
                  <div key={group}>
                    <h3 className="group-label">{group}</h3>
                    <div className="chips-row">
                      {skills.map((skill) => (
                        <span
                          key={`${skill.canonical_name}-${skill.verification_status}`}
                          className={`badge${SKILL_BADGE_CLASS[skill.verification_status]}${
                            skill.verification_status === 'rejected'
                              ? ' chip-rejected'
                              : ''
                          }`}
                          title={skill.verification_status}
                        >
                          {skill.canonical_name}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </section>
            )}

            {profile.experiences.length > 0 && (
              <section className="card card-pad" aria-label="Experience">
                <h2 className="panel-title">Experience</h2>
                <div className="entry-list">
                  {profile.experiences.map((experience, index) => {
                    const range = formatDateRange(
                      experience.start_date,
                      experience.end_date,
                    )
                    const meta = [
                      range,
                      experience.employment_type
                        ? experience.employment_type.replace(/_/g, ' ')
                        : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')
                    return (
                      <div key={`${experience.organization}-${index}`} className="entry">
                        <div className="entry-head">
                          <span className="entry-title">{experience.role}</span>
                          <span className="text-secondary">
                            @ {experience.organization}
                          </span>
                          <span className="ml-auto">
                            <VerificationBadge
                              status={experience.verification_status}
                            />
                          </span>
                        </div>
                        {meta && <div className="entry-meta">{meta}</div>}
                        {experience.description && (
                          <div className="entry-body">{experience.description}</div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}

            {profile.projects.length > 0 && (
              <section className="card card-pad" aria-label="Projects">
                <h2 className="panel-title">Projects</h2>
                <div className="entry-list">
                  {profile.projects.map((project, index) => {
                    const range = formatDateRange(
                      project.start_date,
                      project.end_date,
                    )
                    return (
                      <div key={`${project.name}-${index}`} className="entry">
                        <div className="entry-head">
                          <span className="entry-title">{project.name}</span>
                          <span className="ml-auto">
                            <VerificationBadge
                              status={project.verification_status}
                            />
                          </span>
                        </div>
                        {(range || project.repository_url) && (
                          <div className="entry-meta">
                            {range}
                            {range && project.repository_url ? ' · ' : ''}
                            {project.repository_url && (
                              <a
                                href={project.repository_url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                Repository
                              </a>
                            )}
                          </div>
                        )}
                        {project.technologies.length > 0 && (
                          <div className="chips-row" style={{ marginTop: 6 }}>
                            {project.technologies.map((tech) => (
                              <span key={tech} className="badge">
                                {tech}
                              </span>
                            ))}
                          </div>
                        )}
                        {project.description && (
                          <div className="entry-body">{project.description}</div>
                        )}
                        {project.contribution && (
                          <div className="entry-body">
                            <span className="font-medium">Contribution:</span>{' '}
                            {project.contribution}
                          </div>
                        )}
                        {project.results && (
                          <div className="entry-body">
                            <span className="font-medium">Results:</span>{' '}
                            {project.results}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}

            {profile.education.length > 0 && (
              <section className="card card-pad" aria-label="Education">
                <h2 className="panel-title">Education</h2>
                <div className="entry-list">
                  {profile.education.map((education, index) => {
                    const range = formatDateRange(
                      education.start_date,
                      education.end_date,
                    )
                    const detail = [
                      education.field_of_study,
                      education.grade,
                      education.graduation_status,
                      range,
                    ]
                      .filter(Boolean)
                      .join(' · ')
                    return (
                      <div key={`${education.institution}-${index}`} className="entry">
                        <div className="entry-head">
                          <span className="entry-title">{education.degree}</span>
                          <span className="ml-auto">
                            <VerificationBadge
                              status={education.verification_status}
                            />
                          </span>
                        </div>
                        <div className="entry-meta">{education.institution}</div>
                        {detail && <div className="entry-meta">{detail}</div>}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}

            {profile.evidence_records.length > 0 && (
              <section className="card card-pad" aria-label="Evidence records">
                <h2 className="panel-title">Evidence records</h2>
                <div className="entry-list">
                  {profile.evidence_records.map((record, index) => (
                    <div key={`${record.claim}-${index}`} className="entry">
                      <div className="entry-head">
                        <span className="font-medium">{record.claim}</span>
                        <span className="ml-auto">
                          <VerificationBadge
                            status={record.verification_status}
                          />
                        </span>
                      </div>
                      <div className="entry-meta">
                        {record.claim_type} · {record.source_type}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}

        {resumes.length > 0 && (
          <section className="card card-pad" aria-label="Uploaded resumes">
            <h2 className="panel-title">Uploaded resumes</h2>
            <div className="entry-list">
              {resumes.map((resume) => (
                <div key={resume.id} className="entry">
                  <div className="entry-head">
                    <span className="badge">
                      {resume.file_type.toUpperCase()}
                    </span>
                    {resume.is_original && (
                      <span className="badge badge--accent">Original</span>
                    )}
                    <span className="mono text-xs">{shortHash(resume.file_hash)}</span>
                    <span className="ml-auto text-tertiary text-sm">
                      {formatDateTime(resume.created_at)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  )
}
