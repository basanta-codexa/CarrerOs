import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { api, ApiError } from '../api/client'
import type {
  CandidateProfile,
  ResumeSummary,
  VerificationStatus,
} from '../api/types'
import { VerificationBadge } from '../components/badges'
import { formatDateRange, formatDateTime } from '../lib/format'

const MAX_FILE_BYTES = 5 * 1024 * 1024

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function shortHash(hash: string): string {
  return hash.length > 12 ? `${hash.slice(0, 12)}…` : hash
}

type ClaimCollection =
  | 'skills'
  | 'projects'
  | 'education'
  | 'experiences'
  | 'evidence_records'

interface EditField {
  key: string
  label: string
  multiline?: boolean
  list?: boolean
  optional?: boolean
}

const CLAIM_EDIT_FIELDS: Record<ClaimCollection, EditField[]> = {
  skills: [
    { key: 'canonical_name', label: 'Skill' },
    { key: 'category', label: 'Category', optional: true },
  ],
  projects: [
    { key: 'name', label: 'Name' },
    { key: 'description', label: 'Description', multiline: true },
    { key: 'contribution', label: 'Contribution', multiline: true, optional: true },
    { key: 'results', label: 'Results', multiline: true, optional: true },
    { key: 'technologies', label: 'Technologies (comma separated)', list: true },
    {
      key: 'repository_url',
      label: 'Repository URL',
      optional: true,
    },
  ],
  education: [
    { key: 'degree', label: 'Degree' },
    { key: 'institution', label: 'Institution' },
    { key: 'field_of_study', label: 'Field of study', optional: true },
    { key: 'grade', label: 'Grade', optional: true },
  ],
  experiences: [
    { key: 'role', label: 'Role' },
    { key: 'organization', label: 'Organization' },
    { key: 'employment_type', label: 'Employment type', optional: true },
    { key: 'description', label: 'Description', multiline: true },
  ],
  evidence_records: [
    { key: 'claim', label: 'Claim' },
    { key: 'claim_type', label: 'Claim type' },
  ],
}

const PROFILE_FIELD_LABELS: Record<string, string> = {
  full_name: 'Name',
  email: 'Email',
  phone: 'Phone',
  location: 'Location',
  experience_level: 'Experience level',
  summary: 'Summary',
  professional_links: 'Links',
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

  const [reviewBusy, setReviewBusy] = useState<string | null>(null)
  const [reviewError, setReviewError] = useState<string | null>(null)
  const [editingClaim, setEditingClaim] = useState<{
    collection: ClaimCollection
    index: number
  } | null>(null)
  const [claimDraft, setClaimDraft] = useState<Record<string, string>>({})
  const [editingField, setEditingField] = useState<string | null>(null)
  const [fieldDraft, setFieldDraft] = useState('')

  const counts = useMemo(() => {
    const statuses: VerificationStatus[] = []
    if (profile) {
      for (const field of [
        'full_name',
        'email',
        'phone',
        'location',
        'experience_level',
        'summary',
      ] as const) {
        if (profile[field] && profile[field] !== '') {
          statuses.push(
            profile.field_verification?.[field] ?? 'extracted_unreviewed',
          )
        }
      }
      if (profile.professional_links.length > 0) {
        statuses.push(
          profile.field_verification?.professional_links ??
            'extracted_unreviewed',
        )
      }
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
    const groups = new Map<
      string,
      { skill: CandidateProfile['skills'][number]; index: number }[]
    >()
    if (!profile) return []
    profile.skills.forEach((skill, index) => {
      const key = skill.category ?? 'Other'
      const existing = groups.get(key)
      if (existing) existing.push({ skill, index })
      else groups.set(key, [{ skill, index }])
    })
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

  function applyReviewedProfile(updated: CandidateProfile, message: string) {
    setLoadState({
      reloadKey,
      profile: updated,
      error: null,
      notFound: false,
    })
    setNotice(message)
    setReviewError(null)
    setEditingClaim(null)
    setEditingField(null)
  }

  async function reviewClaim(
    collection: ClaimCollection,
    index: number,
    action: 'confirm' | 'reject' | 'correct',
    updates?: Record<string, unknown>,
  ) {
    const busyKey = `${collection}-${index}`
    if (reviewBusy) return
    setReviewBusy(busyKey)
    setReviewError(null)
    setNotice(null)
    try {
      const updated = await api.reviewClaim(collection, index, {
        action,
        ...(updates ? { updates } : {}),
      })
      const verb =
        action === 'confirm'
          ? 'confirmed'
          : action === 'reject'
            ? 'rejected'
            : 'corrected'
      applyReviewedProfile(
        updated,
        `Profile v${updated.profile_version} saved: claim ${verb}.`,
      )
    } catch (err) {
      setReviewError(
        err instanceof ApiError ? err.message : 'Review action failed.',
      )
    } finally {
      setReviewBusy(null)
    }
  }

  async function reviewProfileField(
    field: string,
    action: 'confirm' | 'reject' | 'correct',
    value?: unknown,
  ) {
    if (reviewBusy) return
    setReviewBusy(`field-${field}`)
    setReviewError(null)
    setNotice(null)
    try {
      const updated = await api.reviewField(field, {
        action,
        ...(action === 'correct' ? { value } : {}),
      })
      applyReviewedProfile(
        updated,
        `Profile v${updated.profile_version} saved: ${PROFILE_FIELD_LABELS[field] ?? field} ${action}ed.`,
      )
    } catch (err) {
      setReviewError(
        err instanceof ApiError ? err.message : 'Review action failed.',
      )
    } finally {
      setReviewBusy(null)
    }
  }

  function startEditingClaim(
    collection: ClaimCollection,
    index: number,
    item: object,
  ) {
    const record = item as Record<string, unknown>
    const draft: Record<string, string> = {}
    for (const field of CLAIM_EDIT_FIELDS[collection]) {
      const value = record[field.key]
      if (Array.isArray(value)) {
        draft[field.key] = value.join(', ')
      } else {
        draft[field.key] = value == null ? '' : String(value)
      }
    }
    setClaimDraft(draft)
    setEditingClaim({ collection, index })
    setReviewError(null)
  }

  async function saveClaimEdit() {
    if (!editingClaim) return
    const { collection, index } = editingClaim
    const updates: Record<string, unknown> = {}
    for (const field of CLAIM_EDIT_FIELDS[collection]) {
      const raw = claimDraft[field.key] ?? ''
      if (field.list) {
        updates[field.key] = raw
          .split(',')
          .map((part) => part.trim())
          .filter(Boolean)
      } else if (field.optional) {
        updates[field.key] = raw.trim() ? raw.trim() : null
      } else {
        updates[field.key] = field.multiline ? raw.trim() : raw.trim()
      }
    }
    await reviewClaim(collection, index, 'correct', updates)
  }

  function startEditingField(field: string, value: string | null) {
    setFieldDraft(value ?? '')
    setEditingField(field)
    setReviewError(null)
  }

  async function saveFieldEdit(field: string) {
    const raw = fieldDraft.trim()
    const value =
      field === 'professional_links'
        ? raw
            .split(',')
            .map((part) => part.trim())
            .filter(Boolean)
        : raw
          ? raw
          : null
    await reviewProfileField(field, 'correct', value)
  }

  function renderClaimActions(
    collection: ClaimCollection,
    index: number,
    status: VerificationStatus,
    item: object,
  ) {
    const key = `${collection}-${index}`
    if (editingClaim?.collection === collection && editingClaim.index === index) {
      return (
        <div className="claim-editor">
          {CLAIM_EDIT_FIELDS[collection].map((field) => (
            <label key={field.key} className="claim-editor-field">
              <span className="text-xs text-tertiary">{field.label}</span>
              {field.multiline ? (
                <textarea
                  rows={2}
                  value={claimDraft[field.key] ?? ''}
                  onChange={(event) =>
                    setClaimDraft({
                      ...claimDraft,
                      [field.key]: event.target.value,
                    })
                  }
                />
              ) : (
                <input
                  value={claimDraft[field.key] ?? ''}
                  onChange={(event) =>
                    setClaimDraft({
                      ...claimDraft,
                      [field.key]: event.target.value,
                    })
                  }
                />
              )}
            </label>
          ))}
          <div className="chips-row">
            <button
              type="button"
              className="btn btn--sm btn--primary"
              disabled={reviewBusy !== null}
              onClick={saveClaimEdit}
            >
              {reviewBusy === key ? 'Saving…' : 'Save correction'}
            </button>
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => setEditingClaim(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )
    }
    return (
      <div className="chips-row claim-actions">
        <VerificationBadge status={status} />
        <button
          type="button"
          className="btn btn--sm"
          disabled={reviewBusy !== null}
          onClick={() => reviewClaim(collection, index, 'confirm')}
        >
          Confirm
        </button>
        <button
          type="button"
          className="btn btn--sm"
          disabled={reviewBusy !== null}
          onClick={() => reviewClaim(collection, index, 'reject')}
        >
          Reject
        </button>
        <button
          type="button"
          className="btn btn--sm"
          disabled={reviewBusy !== null}
          onClick={() => startEditingClaim(collection, index, item)}
        >
          Edit
        </button>
      </div>
    )
  }

  function renderFieldReview(
    field: string,
    label: string,
    content: ReactNode,
    editable = true,
  ) {
    if (!profile) return null
    const status = profile.field_verification?.[field] ?? 'extracted_unreviewed'
    const busy = reviewBusy === `field-${field}`
    const editing = editingField === field
    return (
      <div className="fact-row" key={field}>
        <dt>{label}</dt>
        <dd>
          {editing ? (
            <div className="claim-editor">
              {field === 'summary' || field === 'professional_links' ? (
                <textarea
                  rows={2}
                  aria-label={`${label} correction`}
                  value={fieldDraft}
                  onChange={(event) => setFieldDraft(event.target.value)}
                />
              ) : (
                <input
                  aria-label={`${label} correction`}
                  value={fieldDraft}
                  onChange={(event) => setFieldDraft(event.target.value)}
                />
              )}
              <div className="chips-row">
                <button
                  type="button"
                  className="btn btn--sm btn--primary"
                  disabled={reviewBusy !== null}
                  onClick={() => saveFieldEdit(field)}
                >
                  {busy ? 'Saving…' : 'Save correction'}
                </button>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={() => setEditingField(null)}
                >
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            content
          )}
          <div className="chips-row claim-actions" style={{ marginTop: 4 }}>
            <VerificationBadge status={status} />
            <button
              type="button"
              className="btn btn--sm"
              disabled={reviewBusy !== null}
              onClick={() => reviewProfileField(field, 'confirm')}
            >
              Confirm
            </button>
            <button
              type="button"
              className="btn btn--sm"
              disabled={reviewBusy !== null}
              onClick={() => reviewProfileField(field, 'reject')}
            >
              Reject
            </button>
            {editable && (
              <button
                type="button"
                className="btn btn--sm"
                disabled={reviewBusy !== null}
                onClick={() =>
                  startEditingField(
                    field,
                    field === 'professional_links'
                      ? profile.professional_links.join(', ')
                      : String(
                          (profile as unknown as Record<string, unknown>)[
                            field
                          ] ?? '',
                        ),
                  )
                }
              >
                Edit
              </button>
            )}
          </div>
        </dd>
      </div>
    )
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
                {renderFieldReview('full_name', 'Name', profile.full_name)}
                {profile.email &&
                  renderFieldReview('email', 'Email', profile.email)}
                {profile.phone &&
                  renderFieldReview('phone', 'Phone', profile.phone)}
                {profile.location &&
                  renderFieldReview('location', 'Location', profile.location)}
                {profile.experience_level &&
                  renderFieldReview(
                    'experience_level',
                    'Experience level',
                    profile.experience_level,
                  )}
                {profile.professional_links.length > 0 &&
                  renderFieldReview(
                    'professional_links',
                    'Links',
                    profile.professional_links.map((url) => (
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
                    )),
                  )}
                {profile.summary &&
                  renderFieldReview('summary', 'Summary', profile.summary)}
              </dl>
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
              <div className="alert alert--warning" role="alert">
                <span style={{ flex: 1 }}>
                  {counts.unreviewed}{' '}
                  {counts.unreviewed === 1 ? 'claim is' : 'claims are'} still
                  unreviewed. Review each item below and confirm, edit, or
                  reject it. Only confirmed or corrected claims are used in
                  resumes; unreviewed and rejected claims are left out.
                </span>
              </div>
            )}
            {reviewError && (
              <div className="alert alert--error" role="alert">
                {reviewError}
              </div>
            )}

            {profile.skills.length > 0 && (
              <section className="card card-pad" aria-label="Skills">
                <h2 className="panel-title">Skills</h2>
                {skillGroups.map(([group, skills]) => (
                  <div key={group}>
                    <h3 className="group-label">{group}</h3>
                    <div className="entry-list">
                      {skills.map(({ skill, index }) => (
                        <div key={`${skill.canonical_name}-${index}`} className="entry">
                          <div className="entry-head">
                            <span
                              className={`font-medium${
                                skill.verification_status === 'rejected'
                                  ? ' chip-rejected'
                                  : ''
                              }`}
                            >
                              {skill.canonical_name}
                            </span>
                          </div>
                          {renderClaimActions(
                            'skills',
                            index,
                            skill.verification_status,
                            skill,
                          )}
                        </div>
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
                        </div>
                        {renderClaimActions(
                          'experiences',
                          index,
                          experience.verification_status,
                          experience,
                        )}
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
                        </div>
                        {renderClaimActions(
                          'projects',
                          index,
                          project.verification_status,
                          project,
                        )}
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
                        </div>
                        {renderClaimActions(
                          'education',
                          index,
                          education.verification_status,
                          education,
                        )}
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
                      </div>
                      {renderClaimActions(
                        'evidence_records',
                        index,
                        record.verification_status,
                        record,
                      )}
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
