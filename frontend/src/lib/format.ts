import type {
  ApplicationStatus,
  EmploymentType,
  Segment,
  Seniority,
  StoredJobSummary,
  VerificationStatus,
  WorkMode,
} from '../api/types'

export const SEGMENT_LABELS: Record<Segment, string> = {
  startup: 'Startup',
  mnc: 'MNC',
  service_based: 'Service-based',
}

export const WORK_MODE_LABELS: Record<WorkMode, string> = {
  remote: 'Remote',
  hybrid: 'Hybrid',
  onsite: 'On-site',
  unknown: 'Unknown',
}

export const EMPLOYMENT_TYPE_LABELS: Record<EmploymentType, string> = {
  full_time: 'Full-time',
  part_time: 'Part-time',
  contract: 'Contract',
  internship: 'Internship',
  temporary: 'Temporary',
  other: 'Other',
  unknown: 'Unknown',
}

export function segmentLabel(segment: Segment | null): string {
  return segment ? SEGMENT_LABELS[segment] : '—'
}

export function workModeLabel(mode: WorkMode): string {
  return WORK_MODE_LABELS[mode]
}

export const SENIORITY_LABELS: Record<Seniority, string> = {
  entry_level: 'Entry level',
  junior: 'Junior',
  mid: 'Mid-level',
  senior: 'Senior',
  lead: 'Lead',
  unknown: 'Unknown',
}

export function seniorityLabel(level: Seniority): string {
  return SENIORITY_LABELS[level]
}

export function employmentTypeLabel(type: EmploymentType): string {
  return EMPLOYMENT_TYPE_LABELS[type]
}

export const APPLICATION_STATUS_LABELS: Record<ApplicationStatus, string> = {
  ready_for_review: 'Ready for review',
  approved: 'Approved',
  rejected: 'Rejected',
  submitted: 'Submitted',
  withdrawn: 'Withdrawn',
}

export function applicationStatusLabel(status: ApplicationStatus): string {
  return APPLICATION_STATUS_LABELS[status]
}

export function locationLabel(job: StoredJobSummary): string {
  const { city, country } = job.location
  if (city && country) return `${city}, ${country}`
  if (city) return city
  if (country) return country
  return workModeLabel(job.location.work_mode)
}

export function companyInitials(company: string): string {
  const words = company.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return '?'
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase()
  return (words[0][0] + words[1][0]).toUpperCase()
}

export function formatRelativeDate(iso: string | null): string {
  if (!iso) return '—'
  const time = Date.parse(iso)
  if (Number.isNaN(time)) return '—'
  const seconds = Math.max(0, Math.floor((Date.now() - time) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  const months = Math.floor(days / 30)
  if (months < 12) return `${months}mo ago`
  const years = Math.floor(days / 365)
  return `${years}y ago`
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export function formatDateRange(
  start: string | null,
  end: string | null,
): string | null {
  const fmt = (iso: string) =>
    new Date(iso).toLocaleDateString(undefined, {
      month: 'short',
      year: 'numeric',
    })
  if (start && end) return `${fmt(start)} – ${fmt(end)}`
  if (start) return `From ${fmt(start)}`
  if (end) return `Until ${fmt(end)}`
  return null
}

const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  extracted_unreviewed: 'Unreviewed',
  candidate_confirmed: 'Confirmed',
  candidate_corrected: 'Corrected',
  source_verified: 'Source-verified',
  rejected: 'Rejected',
}

export function verificationStatusLabel(status: VerificationStatus): string {
  return VERIFICATION_LABELS[status]
}
