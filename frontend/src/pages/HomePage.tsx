import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type { CandidateProfile } from '../api/types'

interface OverviewData {
  profile: CandidateProfile | 'none' | 'error'
  jobsCount: number | null
  pendingCount: number | null
  sourcesTotal: number | null
  sourcesEnabled: number | null
}

function unreviewedCount(profile: CandidateProfile): number {
  let count = 0
  const sections = [
    profile.skills,
    profile.projects,
    profile.education,
    profile.experiences,
    profile.evidence_records,
  ]
  for (const section of sections) {
    for (const item of section) {
      if (item.verification_status === 'extracted_unreviewed') count += 1
    }
  }
  return count
}

function StepCard({
  step,
  title,
  description,
  to,
  done,
  children,
}: {
  step: number
  title: string
  description: string
  to: string
  done: boolean
  children: React.ReactNode
}) {
  return (
    <Link className="card step-card" to={to}>
      <span className={`step-num${done ? ' step-num--done' : ''}`}>{step}</span>
      <span className="step-body">
        <span className="step-title">{title}</span>
        <span className="step-desc">{description}</span>
      </span>
      <span className="step-status">{children}</span>
    </Link>
  )
}

export default function HomePage() {
  const [data, setData] = useState<OverviewData | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.allSettled([
      api.getProfile(),
      api.listJobs({ pageSize: 1 }),
      api.listApplications('ready_for_review'),
      api.listSources(),
    ]).then(([profileRes, jobsRes, appsRes, sourcesRes]) => {
      if (cancelled) return
      setData({
        profile:
          profileRes.status === 'fulfilled'
            ? profileRes.value
            : profileRes.reason instanceof ApiError &&
                profileRes.reason.status === 404
              ? 'none'
              : 'error',
        jobsCount: jobsRes.status === 'fulfilled' ? jobsRes.value.total : null,
        pendingCount:
          appsRes.status === 'fulfilled' ? appsRes.value.length : null,
        sourcesTotal:
          sourcesRes.status === 'fulfilled' ? sourcesRes.value.length : null,
        sourcesEnabled:
          sourcesRes.status === 'fulfilled'
            ? sourcesRes.value.filter((source) => source.enabled).length
            : null,
      })
    })
    return () => {
      cancelled = true
    }
  }, [])

  const profile = data?.profile
  const unreviewed =
    profile && profile !== 'none' && profile !== 'error'
      ? unreviewedCount(profile)
      : 0
  const readyProfile =
    profile && profile !== 'none' && profile !== 'error' ? profile : null
  const profileConfirmed =
    profile !== undefined &&
    profile !== 'none' &&
    profile !== 'error' &&
    unreviewed === 0

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">
            Your job search, in order. Pick up where you left off.
          </p>
        </div>
      </div>

      <div className="stack-sections">
        {data === null ? (
          <section className="card card-pad" aria-busy="true">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </section>
        ) : (
          <>
            <StepCard
              step={1}
              title="Set up your profile"
              description={
                profile === 'none'
                  ? 'Upload your resume and confirm the extracted claims.'
                  : profile === 'error'
                    ? 'Your profile could not be loaded right now.'
                    : unreviewed > 0
                      ? `Review and confirm ${unreviewed} unreviewed ${unreviewed === 1 ? 'claim' : 'claims'}.`
                      : readyProfile
                        ? `Profile v${readyProfile.profile_version} is confirmed and ready to use.`
                        : 'Upload your resume and confirm the extracted claims.'
              }
              to="/profile"
              done={profileConfirmed}
            >
              {profile === 'none' ? (
                <span className="badge badge--warning">Not set up</span>
              ) : profile === 'error' ? (
                <span className="text-tertiary">Unavailable</span>
              ) : unreviewed > 0 ? (
                <span className="badge badge--warning">Needs confirmation</span>
              ) : (
                <span className="badge badge--success">Confirmed</span>
              )}
            </StepCard>

            <StepCard
              step={2}
              title="Find jobs"
              description="Run a search to discover roles across startup, MNC, and service-based boards."
              to="/search"
              done={data.sourcesTotal !== null && data.sourcesTotal > 0}
            >
              {data.sourcesTotal === null ? (
                <span className="text-tertiary">—</span>
              ) : data.sourcesTotal === 0 ? (
                <span className="badge badge--warning">No sources yet</span>
              ) : (
                <span className="badge badge--info">
                  {data.sourcesEnabled} sources enabled
                </span>
              )}
            </StepCard>

            <StepCard
              step={3}
              title="Review jobs"
              description="Browse discovered roles and check how well each one matches your profile."
              to="/jobs"
              done={data.jobsCount !== null && data.jobsCount > 0}
            >
              {data.jobsCount === null ? (
                <span className="text-tertiary">—</span>
              ) : data.jobsCount === 0 ? (
                <span className="badge badge--warning">No jobs yet</span>
              ) : (
                <span className="badge">
                  {data.jobsCount} {data.jobsCount === 1 ? 'job' : 'jobs'}
                </span>
              )}
            </StepCard>

            <StepCard
              step={4}
              title="Prepare and approve"
              description="Prepare a tailored application from a job, review it, and approve it yourself. Nothing is submitted automatically."
              to="/applications"
              done={data.pendingCount === 0}
            >
              {data.pendingCount === null ? (
                <span className="text-tertiary">—</span>
              ) : data.pendingCount > 0 ? (
                <span className="badge badge--warning">
                  {data.pendingCount} ready for review
                </span>
              ) : (
                <span className="badge badge--success">All caught up</span>
              )}
            </StepCard>
          </>
        )}

        <section className="card card-pad" aria-label="How CareerOS works">
          <h2 className="panel-title">How CareerOS works</h2>
          <ul className="plain-list">
            <li>
              Matching is evidence-based: scores cite your confirmed skills,
              projects, and experience — gaps are shown, never hidden.
            </li>
            <li>
              Tailored resumes only use claims you have confirmed. Anything
              unreviewed is listed for your decision instead.
            </li>
            <li>
              You approve every application yourself. CareerOS never submits
              anything on your behalf.
            </li>
          </ul>
        </section>
      </div>
    </div>
  )
}
