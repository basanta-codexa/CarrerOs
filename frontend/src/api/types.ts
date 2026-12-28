/**
 * Types mirroring the FastAPI response models exactly (snake_case as
 * serialized by Pydantic). Keep in sync with backend/app/domain/jobs.py,
 * backend/app/api/routes/jobs.py and backend/app/domain/matching.py.
 */

export type WorkMode = 'onsite' | 'hybrid' | 'remote' | 'unknown'

export type EmploymentType =
  | 'full_time'
  | 'part_time'
  | 'contract'
  | 'internship'
  | 'temporary'
  | 'other'
  | 'unknown'

export type Seniority =
  | 'entry_level'
  | 'junior'
  | 'mid'
  | 'senior'
  | 'lead'
  | 'unknown'

export type JobStatus = 'active' | 'possibly_closed' | 'confirmed_closed' | 'unknown'

export type Segment = 'startup' | 'mnc' | 'service_based'

export interface JobLocation {
  country: string | null
  city: string | null
  work_mode: WorkMode
  eligible_countries: string[]
  work_authorization_required: boolean | null
  sponsorship_available: boolean | null
  timezone_restrictions: string[]
}

export interface StoredJob {
  id: number
  segment: Segment | null
  source: string
  external_id: string | null
  company: string
  title: string
  description: string
  canonical_url: string
  location: JobLocation
  employment_type: EmploymentType
  seniority: Seniority
  published_at: string | null
  expires_at: string | null
  first_seen_at: string
  last_seen_at: string
  status: JobStatus
}

export type EligibilityStatus = 'eligible' | 'ineligible' | 'needs_review'

export interface EligibilityIssue {
  code: string
  message: string
  blocking: boolean
}

export interface EligibilityResult {
  status: EligibilityStatus
  issues: EligibilityIssue[]
}

export interface MatchedRequirement {
  requirement: string
  evidence: string[]
}

export interface MatchResult {
  canonical_url: string
  company: string
  title: string
  overall_score: number
  eligibility: EligibilityResult
  component_scores: Record<string, number>
  strong_matches: MatchedRequirement[]
  missing_requirements: string[]
  uncertain_requirements: string[]
  explanation: string
  scoring_version: string
}

export interface FactualityIssue {
  code: string
  text: string
  message: string
}

export interface FactualityReport {
  ok: boolean
  checked: number
  issues: FactualityIssue[]
}

export interface ApprovedBullet {
  text: string
  kind: string
  source_label: string
  requirement: string | null
  skills: string[]
}

export interface TailoringResult {
  canonical_url: string
  company: string
  title: string
  skills_line: string[]
  bullets: ApprovedBullet[]
  matched_requirements: string[]
  pending_confirmation: string[]
  gaps: string[]
  warnings: string[]
  required_coverage: number
  factuality: FactualityReport
}

export interface RenderedResume {
  company: string
  title: string
  job_url: string
  markdown: string
}

export interface TailorResponse {
  tailoring: TailoringResult
  resume: RenderedResume
}

export type ApplicationStatus =
  | 'ready_for_review'
  | 'approved'
  | 'rejected'
  | 'submitted'
  | 'withdrawn'

export interface Application {
  id: number
  job_id: number
  profile_version: number
  company: string
  title: string
  canonical_url: string
  status: ApplicationStatus
  overall_score: number
  eligibility_status: string
  scoring_version: string
  required_coverage: number
  bullets: ApprovedBullet[]
  matched_requirements: string[]
  pending_confirmation: string[]
  gaps: string[]
  warnings: string[]
  factuality_ok: boolean
  resume_markdown: string
  resume_sha256: string
  created_at: string
  updated_at: string
  approved_at: string | null
  approved_resume_sha256: string | null
  approval_note: string | null
  rejected_at: string | null
  rejection_reason: string | null
  submitted_at: string | null
}
