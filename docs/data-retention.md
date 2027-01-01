# Data retention and deletion

CareerOS stores candidate data locally (SQLite or PostgreSQL plus the local
`storage/` directory). This document is the retention policy and explains what
each deletion action removes. The product is single-user and self-hosted, so
the default retention period is **until the candidate deletes the data**; there
is no background expiry or archive copy.

## What is stored

| Data | Where | Contains |
| --- | --- | --- |
| Uploaded resume files | `storage/` via `LocalFileStorage`, metadata row in `resumes` | Original PDF/DOCX bytes, SHA-256 hash, file type, upload time |
| Extracted profile versions | `candidate_profiles.profile_json` | Immutable snapshots of parsed and reviewed candidate claims, including original extracted values and review decisions |
| Prepared applications | `applications` rows | Generated resume markdown, selected bullets, evidence summary, score, eligibility status, approval/rejection history and any eligibility override reason |
| Smart-search runs | `search_runs` rows | Search request and result snapshot used for background search progress/history |
| Job listings and sources | `jobs`, `job_sources` | Public posting data and board configuration; not candidate personal data |

## Retention rules

1. **Candidate personal data has no automatic expiry.** Uploaded files, profile
   versions, prepared applications, and search runs are kept until the
   candidate deletes them through the API/Data page or deletes the database and
   storage directory directly.
2. **Profile versions are append-only while in use.** Each review action saves
   a new immutable profile version so original extracted values and review
   decisions remain inspectable. Deleting the profile removes all versions.
3. **Generated resumes live with their application record.** There is no
   separate generated-document file. Deleting an application removes its
   generated resume markdown and evidence snapshot; deleting the profile also
   removes all applications because they embed profile-derived content.
4. **Uploaded files and extracted data can be managed separately.** Deleting an
   uploaded resume file does not delete profile versions extracted from it, and
   deleting the profile does not delete uploaded original files. The Data page
   and API return counts so the candidate can see what remains. Use "delete all
   candidate data" to remove both together.
5. **Deletion is immediate and local.** There is no soft-delete or recovery
   bin. Jobs and board configurations are public data and are not removed by
   candidate-data deletion.
6. **Deletion covers files and database references.** Deleting uploaded files
   removes the file from local storage and its `resumes` row. If a file is
   already missing on disk, the operation still removes the database row and
   reports zero files removed.

## User-facing actions

API endpoints (all under `/api/v1`):

| Action | Endpoint | Removes |
| --- | --- | --- |
| View what is stored | `GET /data` | Counts of resumes, profile versions, applications, search runs |
| Delete one uploaded resume | `DELETE /resumes/{resume_id}` | That resume row and its stored file; `404` if missing |
| Delete one application | `DELETE /applications/{application_id}` | That application row and its generated resume/evidence snapshot; `404` if missing |
| Delete profile and prepared applications | `DELETE /profile` | All profile versions and all application records; returns deletion counts |
| Delete all candidate data | `DELETE /data` | All resume rows and files, all profile versions, all applications, all search runs; returns deletion counts |

The frontend **Data** page (`/data`) exposes the same actions: a summary, a
list of uploaded resumes and prepared applications with delete buttons, a
confirmed action to delete the profile and its applications, and a typed
confirmation before deleting all candidate data.

## Operational notes

- Run deletions with the server running or stopped; if a deletion request
  fails before commit, database changes roll back. A storage file removed
  immediately before a later commit failure would already be gone, which is
  why the service deletes database rows and flushes before unlinking files.
- Backups or copies made outside CareerOS (for example database dumps or
  filesystem snapshots) are outside this policy and must be removed by whoever
  manages those systems.
- Approval records inside an application are deleted with that application.
  If the candidate needs a separate record of an external submission, they
  should export it before deletion; CareerOS does not submit on its own and
  keeps no submission log beyond the application record.
