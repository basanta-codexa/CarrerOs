"""Candidate-controlled deletion of personal data.

The rules are documented in ``docs/data-retention.md``. Deletion covers both
database rows and the files they point at. Jobs and job-source configuration
are public board data and are left alone.
"""

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.repositories.applications import ApplicationRepository
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.resumes import ResumeRepository
from app.database.repositories.search_runs import SearchRunRepository
from app.services.file_storage import LocalFileStorage


class DataSummary(BaseModel):
    resumes: int
    profile_versions: int
    applications: int
    search_runs: int


class DeletionSummary(BaseModel):
    resumes_deleted: int = 0
    resume_files_deleted: int = 0
    profile_versions_deleted: int = 0
    applications_deleted: int = 0
    search_runs_deleted: int = 0


class DataDeletionService:
    def __init__(self, session: Session, storage: LocalFileStorage) -> None:
        self._resumes = ResumeRepository(session)
        self._profiles = CandidateProfileRepository(session)
        self._applications = ApplicationRepository(session)
        self._search_runs = SearchRunRepository(session)
        self._storage = storage

    def summary(self) -> DataSummary:
        return DataSummary(
            resumes=self._resumes.count(),
            profile_versions=self._profiles.count(),
            applications=self._applications.count(),
            search_runs=self._search_runs.count(),
        )

    def delete_resume(self, resume_id: int) -> bool:
        record = self._resumes.delete(resume_id)
        if record is None:
            return False
        self._storage.delete(record.file_key)
        return True

    def delete_profile(self) -> DeletionSummary:
        """Delete extracted profile versions and the applications built from them."""
        profile_versions = self._profiles.delete_all()
        applications = self._applications.delete_all()
        return DeletionSummary(
            profile_versions_deleted=profile_versions,
            applications_deleted=applications,
        )

    def delete_all(self) -> DeletionSummary:
        """Delete all candidate personal data: files, profiles, applications, runs."""
        resume_keys = self._resumes.delete_all()
        profile_versions = self._profiles.delete_all()
        applications = self._applications.delete_all()
        search_runs = self._search_runs.delete_all()
        files_deleted = sum(1 for key in resume_keys if self._storage.delete(key))
        return DeletionSummary(
            resumes_deleted=len(resume_keys),
            resume_files_deleted=files_deleted,
            profile_versions_deleted=profile_versions,
            applications_deleted=applications,
            search_runs_deleted=search_runs,
        )
