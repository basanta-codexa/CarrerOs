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

export interface StoredJobSummary {
  id: number
  segment: Segment | null
  source: string
  external_id: string | null
  company: string
  title: string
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

export interface StoredJob extends StoredJobSummary {
  description: string
}

export interface JobListResponse {
  items: StoredJobSummary[]
  total: number
  page: number
  page_size: number
  pages: number
  all_jobs_total: number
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
  eligibility_override_acknowledged: boolean
  eligibility_override_reason: string | null
  eligibility_override_at: string | null
}

export type VerificationStatus =
  | 'extracted_unreviewed'
  | 'candidate_confirmed'
  | 'candidate_corrected'
  | 'source_verified'
  | 'rejected'

export interface Skill {
  canonical_name: string
  category: string | null
  proficiency: string | null
  verification_status: VerificationStatus
}

export interface Project {
  name: string
  description: string
  contribution: string | null
  technologies: string[]
  results: string | null
  repository_url: string | null
  start_date: string | null
  end_date: string | null
  verification_status: VerificationStatus
}

export interface Education {
  institution: string
  degree: string
  field_of_study: string | null
  graduation_status: string | null
  grade: string | null
  start_date: string | null
  end_date: string | null
  verification_status: VerificationStatus
}

export interface Experience {
  organization: string
  role: string
  employment_type: string | null
  description: string
  start_date: string | null
  end_date: string | null
  verification_status: VerificationStatus
}

export interface EvidenceRecord {
  claim: string
  claim_type: string
  source_type: string
  source_id: string | null
  verification_status: VerificationStatus
  confidence: number
}

export interface CandidateProfile {
  full_name: string
  email: string | null
  phone: string | null
  location: string | null
  summary: string | null
  experience_level: string | null
  professional_links: string[]
  skills: Skill[]
  projects: Project[]
  education: Education[]
  experiences: Experience[]
  evidence_records: EvidenceRecord[]
  field_verification: Record<string, VerificationStatus>
  profile_version: number
}

export interface ResumeSummary {
  id: number
  file_type: string
  file_hash: string
  is_original: boolean
  created_at: string
}

export interface ResumeUploadResponse {
  resume_id: number
  profile_version: number
  profile: CandidateProfile
}

export interface SmartSearchRequest {
  titles?: string[] | null
  locations?: string[]
  remote_only?: boolean
  limit?: number
  segments?: string[] | null
  seed_sources?: boolean
}

export interface SeedOutcome {
  name: string
  source_type: string
  status: string
  sample_title: string | null
  error: string | null
}

export interface SmartSourceStats {
  source_name: string
  segment: string | null
  fetched: number
  new: number
  existing: number
  closed: number
  duplicates_within_run: number
  error: string | null
}

export interface SmartSearchResponse {
  profile_version: number | null
  query_source: string
  query_model: string | null
  query_note: string | null
  titles: string[]
  segments: string[]
  seed_registered: number
  seed_existing: number
  seed_unverified: number
  unverified_sources: SeedOutcome[]
  fetched: number
  new: number
  existing: number
  closed: number
  errors: number
  per_source: SmartSourceStats[]
}

export type SearchRunStatusValue = 'queued' | 'running' | 'succeeded' | 'failed'

export interface SearchRunStatus {
  id: number
  status: SearchRunStatusValue
  attempts: number
  request: SmartSearchRequest
  result: SmartSearchResponse | null
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface JobSourceOut {
  id: number
  name: string
  source_type: string
  company_name: string | null
  segment: Segment | null
  enabled: boolean
  terms_note: string | null
  last_successful_sync_at: string | null
  last_error: string | null
  last_discovered_count: number | null
}

export interface SeedResponse {
  segment: string
  registered: number
  existing: number
  unverified: number
  outcomes: SeedOutcome[]
}

export interface DataSummary {
  resumes: number
  profile_versions: number
  applications: number
  search_runs: number
}

export interface DeletionSummary {
  resumes_deleted: number
  resume_files_deleted: number
  profile_versions_deleted: number
  applications_deleted: number
  search_runs_deleted: number
}
