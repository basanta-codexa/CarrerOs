import type {
  ApplicationStatus,
  EligibilityStatus,
  Segment,
  VerificationStatus,
  WorkMode,
} from '../api/types'
import {
  applicationStatusLabel,
  segmentLabel,
  verificationStatusLabel,
  workModeLabel,
} from '../lib/format'

export function SegmentBadge({ segment }: { segment: Segment | null }) {
  if (!segment) return <span className="text-tertiary">—</span>
  const modifier =
    segment === 'startup'
      ? ' badge--accent'
      : segment === 'mnc'
        ? ' badge--info'
        : ''
  return <span className={`badge${modifier}`}>{segmentLabel(segment)}</span>
}

export function WorkModeBadge({ mode }: { mode: WorkMode }) {
  if (mode === 'unknown') return <span className="text-tertiary">—</span>
  const modifier =
    mode === 'remote'
      ? ' badge--success'
      : mode === 'hybrid'
        ? ' badge--warning'
        : ''
  return <span className={`badge${modifier}`}>{workModeLabel(mode)}</span>
}

const ELIGIBILITY_UI: Record<string, { label: string; badgeClass: string }> = {
  eligible: { label: 'Eligible', badgeClass: ' badge--success' },
  needs_review: { label: 'Needs review', badgeClass: ' badge--warning' },
  ineligible: { label: 'Not eligible', badgeClass: ' badge--danger' },
}

export function EligibilityBadge({
  status,
}: {
  status: EligibilityStatus | string
}) {
  const ui = ELIGIBILITY_UI[status] ?? {
    label: status.replace(/_/g, ' '),
    badgeClass: '',
  }
  return <span className={`badge${ui.badgeClass}`}>{ui.label}</span>
}

const APPLICATION_STATUS_CLASSES: Record<ApplicationStatus, string> = {
  ready_for_review: ' badge--warning',
  approved: ' badge--success',
  rejected: ' badge--danger',
  submitted: ' badge--info',
  withdrawn: '',
}

export function ApplicationStatusBadge({
  status,
}: {
  status: ApplicationStatus
}) {
  return (
    <span className={`badge${APPLICATION_STATUS_CLASSES[status]}`}>
      {applicationStatusLabel(status)}
    </span>
  )
}

const VERIFICATION_UI: Record<VerificationStatus, string> = {
  extracted_unreviewed: ' badge--warning',
  candidate_confirmed: ' badge--success',
  candidate_corrected: ' badge--info',
  source_verified: ' badge--success',
  rejected: ' badge--danger',
}

export function VerificationBadge({
  status,
}: {
  status: VerificationStatus
}) {
  return (
    <span className={`badge${VERIFICATION_UI[status]}`}>
      {verificationStatusLabel(status)}
    </span>
  )
}
