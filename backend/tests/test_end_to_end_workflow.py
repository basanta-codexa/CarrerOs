"""End-to-end candidate workflow over the HTTP API.

The journey uses a synthetic candidate resume (uploaded as a real DOCX) and a
controlled sweeping job fixture. It covers ingestion, individual claim and
field review, discovery, matching, tailoring, factuality validation, approval,
and the failure paths called out in issue 11: rejected claims, unverified
fields, stale jobs, and changed resume content after approval.
"""

import io

from docx import Document
from fastapi.testclient import TestClient

from app.api.routes import jobs as jobs_routes
from app.config import Settings
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.session import session_scope
from app.domain.jobs import (
    JobListing,
    JobLocation,
    Seniority,
    WorkMode,
)
from app.integrations.job_sources.fixture import FixtureJobSource
from app.main import create_app


class SweepingFixtureSource(FixtureJobSource):
    """Fixture source that can enumerate its open board for stale-job sweeps."""

    def __init__(self, listings, open_external_ids, *, name="synthetic-board"):
        super().__init__(listings, name=name)
        self._open_external_ids = set(open_external_ids)

    def open_external_ids(self) -> set[str] | None:
        return set(self._open_external_ids)


def _synthetic_resume_docx() -> bytes:
    document = Document()
    document.add_heading("Asha Synthetic", level=1)
    document.add_paragraph("asha.synthetic@example.com | Pune, India")
    document.add_paragraph("Entry-level machine learning engineer")
    document.add_heading("Summary", level=1)
    document.add_paragraph(
        "Entry-level machine learning engineer with hands-on Python and "
        "PyTorch experience."
    )
    document.add_heading("Skills", level=1)
    document.add_paragraph("Python, PyTorch, SQL, Docker, TensorFlow")
    document.add_heading("Projects", level=1)
    document.add_paragraph("Synthetic Vision Classifier")
    document.add_paragraph("Python, PyTorch, SQL")
    document.add_paragraph(
        "Built an image classifier with PyTorch, Python, and SQL on a labelled dataset."
    )
    document.add_heading("Experience", level=1)
    document.add_paragraph(
        "Machine Learning Intern - Synthetic Labs (Jun 2025 - Aug 2025)"
    )
    document.add_paragraph(
        "Built evaluation scripts with Python for internal model checks."
    )
    document.add_heading("Education", level=1)
    document.add_paragraph(
        "B.Tech in Computer Science, Synthetic University (2022 - 2026)"
    )
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _listing(
    external_id: str,
    company: str,
    title: str,
    description: str,
    *,
    seniority: Seniority = Seniority.UNKNOWN,
) -> JobListing:
    return JobListing(
        source="synthetic-board",
        external_id=external_id,
        company=company,
        title=title,
        description=description,
        canonical_url=f"https://jobs.synthetic.example/{external_id}",
        location=JobLocation(city="Pune", country="India", work_mode=WorkMode.HYBRID),
        seniority=seniority,
    )


def _review_claim(client: TestClient, collection: str, index: int, action: str) -> dict:
    response = client.patch(
        f"/api/v1/profile/claims/{collection}/{index}",
        json={"action": action},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _review_field(client: TestClient, field: str, action: str) -> dict:
    response = client.patch(
        f"/api/v1/profile/fields/{field}",
        json={"action": action},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _make_app(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
        )
    )
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(name="synthetic-board", source_type="fixture")
    return app


def test_candidate_journey_from_upload_to_approved_application(tmp_path, monkeypatch):
    app = _make_app(tmp_path)
    client = TestClient(app)

    # 1. Ingestion: uploading a synthetic DOCX creates an unreviewed draft.
    upload = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "asha-synthetic-resume.docx",
                _synthetic_resume_docx(),
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document",
            )
        },
    )
    assert upload.status_code == 201, upload.text
    original = upload.json()["profile"]
    assert original["profile_version"] == 1
    assert original["full_name"] == "Asha Synthetic"
    assert original["email"] == "asha.synthetic@example.com"
    assert original["location"] == "Pune, India"
    assert original["experience_level"] == "entry-level"
    assert original["field_verification"] == {}
    assert all(
        skill["verification_status"] == "extracted_unreviewed"
        for skill in original["skills"]
    )
    assert all(
        item["verification_status"] == "extracted_unreviewed"
        for item in (
            original["projects"] + original["experiences"] + original["education"]
        )
    )

    # 2. Individual claim and field review. Leave Docker and location
    # unreviewed and reject the unsupported TensorFlow claim.
    skills = [skill["canonical_name"] for skill in original["skills"]]
    python_index = skills.index("Python")
    pytorch_index = skills.index("PyTorch")
    sql_index = skills.index("SQL")
    docker_index = skills.index("Docker")
    tensorflow_index = skills.index("TensorFlow")

    _review_claim(client, "skills", python_index, "confirm")
    _review_claim(client, "skills", pytorch_index, "confirm")
    _review_claim(client, "skills", sql_index, "confirm")
    rejected = _review_claim(client, "skills", tensorflow_index, "reject")
    assert rejected["skills"][tensorflow_index]["verification_status"] == "rejected"
    assert rejected["skills"][docker_index]["verification_status"] == (
        "extracted_unreviewed"
    )
    _review_claim(client, "projects", 0, "confirm")
    _review_claim(client, "experiences", 0, "confirm")
    _review_claim(client, "education", 0, "confirm")

    _review_field(client, "full_name", "confirm")
    _review_field(client, "email", "confirm")
    _review_field(client, "summary", "confirm")
    latest = _review_field(client, "experience_level", "confirm")

    assert latest["field_verification"]["full_name"] == "candidate_confirmed"
    assert latest["field_verification"]["email"] == "candidate_confirmed"
    assert latest["field_verification"]["summary"] == "candidate_confirmed"
    assert latest["field_verification"]["experience_level"] == ("candidate_confirmed")
    assert "location" not in latest["field_verification"]

    # The original extracted values and every review decision remain in history.
    with session_scope(app.state.session_factory) as session:
        repo = CandidateProfileRepository(session)
        versions = repo.versions()
        stored_original = repo.get_version(1)
        assert stored_original is not None
        assert versions == list(range(1, latest["profile_version"] + 1))
        assert len(versions) == 12  # upload + 7 claim reviews + 4 field reviews
        assert stored_original.location == "Pune, India"
        assert stored_original.field_verification == {}
        original_tensorflow = next(
            skill
            for skill in stored_original.skills
            if skill.canonical_name == "TensorFlow"
        )
        assert original_tensorflow.verification_status == "extracted_unreviewed"

    # 3. Discovery from the controlled board.
    board = [
        _listing(
            "100",
            "Synthetic Labs",
            "Entry Level Machine Learning Engineer",
            "Requirements: Python, PyTorch, SQL, Docker, TensorFlow.",
        ),
        _listing(
            "200",
            "Enterprise Corp",
            "Senior Machine Learning Engineer",
            "Requirements: Python, PyTorch.",
            seniority=Seniority.SENIOR,
        ),
        _listing(
            "300",
            "Stale Startup",
            "Junior Machine Learning Engineer",
            "Requirements: Python.",
            seniority=Seniority.JUNIOR,
        ),
    ]
    active = {
        "source": SweepingFixtureSource(
            board, {"100", "200", "300"}, name="synthetic-board"
        )
    }
    monkeypatch.setattr(jobs_routes, "build_source", lambda record: active["source"])

    discovered = client.post(
        "/api/v1/jobs/discover", json={"titles": ["machine learning engineer"]}
    )
    assert discovered.status_code == 200, discovered.text
    assert discovered.json()["new"] == 3
    assert discovered.json()["errors"] == 0
    assert discovered.json()["per_source"][0]["source_name"] == "synthetic-board"

    listed = client.get("/api/v1/jobs", params={"page_size": 50}).json()
    assert listed["total"] == 3
    job_ids = {item["external_id"]: item["id"] for item in listed["items"]}
    strong_job_id = job_ids["100"]
    senior_job_id = job_ids["200"]
    stale_job_id = job_ids["300"]

    # 4. Matching: confirmed skills are strong, unreviewed Docker is uncertain
    # and rejected TensorFlow is treated as missing.
    match_response = client.post(f"/api/v1/jobs/{strong_job_id}/match")
    assert match_response.status_code == 200, match_response.text
    match = match_response.json()
    assert match["scoring_version"] == "matching-v2"
    assert match["eligibility"]["status"] == "eligible"
    assert match["eligibility"]["issues"] == []
    assert match["overall_score"] >= 70
    assert match["explanation"].startswith("Recommendation: Strong match")
    strong_names = {item["requirement"] for item in match["strong_matches"]}
    assert {"python", "pytorch", "sql"} <= strong_names
    assert "tensorflow" not in strong_names
    assert "docker" in match["uncertain_requirements"]
    assert "tensorflow" in match["missing_requirements"]

    # 5. Tailoring and factuality: only confirmed evidence is copied into the
    # resume; the unreviewed location, unreviewed Docker claim and rejected
    # TensorFlow claim stay out of it.
    tailored_response = client.post(f"/api/v1/jobs/{strong_job_id}/tailor")
    assert tailored_response.status_code == 200, tailored_response.text
    tailored = tailored_response.json()
    tailoring = tailored["tailoring"]
    assert tailoring["matched_requirements"] == ["python", "pytorch", "sql"]
    assert tailoring["pending_confirmation"] == ["docker"]
    assert tailoring["gaps"] == ["tensorflow"]
    assert tailoring["factuality"]["ok"] is True
    assert tailoring["factuality"]["issues"] == []
    assert any("unreviewed" in warning for warning in tailoring["warnings"])
    assert any("no supporting evidence" in warning for warning in tailoring["warnings"])

    markdown = tailored["resume"]["markdown"]
    lowered_markdown = markdown.lower()
    assert markdown.startswith("# Asha Synthetic")
    assert "asha.synthetic@example.com" in markdown
    assert "pune" not in lowered_markdown
    assert "## Summary" in markdown
    assert "Entry-level machine learning engineer with hands-on Python" in markdown
    assert "## Skills\npython, pytorch, sql" in markdown
    assert "docker" not in lowered_markdown
    assert "tensorflow" not in lowered_markdown
    assert (
        "- Built an image classifier with PyTorch, Python, and SQL on a "
        "labelled dataset." in markdown
    )
    assert (
        "- Built evaluation scripts with Python for internal model checks." in markdown
    )
    assert "Synthetic University" in markdown

    # 6. Preparing an application copies the same reviewed content and keeps
    # pending items and gaps visible for the human decision.
    prepared_response = client.post(
        "/api/v1/applications", json={"job_id": strong_job_id}
    )
    assert prepared_response.status_code == 200, prepared_response.text
    application = prepared_response.json()
    assert application["status"] == "ready_for_review"
    assert application["factuality_ok"] is True
    assert application["pending_confirmation"] == ["docker"]
    assert application["gaps"] == ["tensorflow"]
    assert application["matched_requirements"] == ["python", "pytorch", "sql"]
    assert application["resume_markdown"] == markdown
    assert application["resume_sha256"]
    assert application["approved_at"] is None

    # 7. Human approval, then a changed resume invalidates the approval.
    approved_response = client.post(
        f"/api/v1/applications/{application['id']}/approve",
        json={"note": "Reviewed, accurate"},
    )
    assert approved_response.status_code == 200, approved_response.text
    approved = approved_response.json()
    assert approved["status"] == "approved"
    assert approved["approved_at"] is not None
    assert approved["approved_resume_sha256"] == approved["resume_sha256"]

    edited_markdown = approved["resume_markdown"] + "\nManual wording change.\n"
    edited_response = client.patch(
        f"/api/v1/applications/{application['id']}/resume",
        json={"markdown": edited_markdown},
    )
    assert edited_response.status_code == 200, edited_response.text
    edited = edited_response.json()
    assert edited["status"] == "ready_for_review"
    assert edited["resume_sha256"] != approved["resume_sha256"]
    assert edited["approved_at"] is None
    assert edited["approved_resume_sha256"] is None
    assert edited["approval_note"] is None

    reapproved_response = client.post(
        f"/api/v1/applications/{application['id']}/approve",
        json={"note": "Re-read the edited version"},
    )
    assert reapproved_response.status_code == 200, reapproved_response.text
    reapproved = reapproved_response.json()
    assert reapproved["status"] == "approved"
    assert reapproved["approved_resume_sha256"] == edited["resume_sha256"]

    # 8. Failure case: senior role is ineligible for an entry-level profile and
    # cannot be approved without an explicit, justified override.
    senior_match = client.post(f"/api/v1/jobs/{senior_job_id}/match").json()
    assert senior_match["eligibility"]["status"] == "ineligible"
    assert senior_match["eligibility"]["issues"][0]["code"] == "seniority_mismatch"
    assert senior_match["overall_score"] <= 40.0
    assert senior_match["explanation"].startswith("Recommendation: Not eligible")

    senior_app_response = client.post(
        "/api/v1/applications", json={"job_id": senior_job_id}
    )
    assert senior_app_response.status_code == 200, senior_app_response.text
    senior_app = senior_app_response.json()
    assert senior_app["eligibility_status"] == "ineligible"
    assert senior_app["status"] == "ready_for_review"
    approve_url = f"/api/v1/applications/{senior_app['id']}/approve"

    blocked = client.post(approve_url)
    assert blocked.status_code == 409
    assert "override" in blocked.json()["detail"]

    override_reason = "Strong project evidence and open to stretch roles"
    override = client.post(
        approve_url,
        json={
            "note": "Applying after reviewing the role",
            "eligibility_override_acknowledged": True,
            "eligibility_override_reason": override_reason,
        },
    )
    assert override.status_code == 200, override.text
    override_body = override.json()
    assert override_body["status"] == "approved"
    assert override_body["eligibility_override_acknowledged"] is True
    assert override_body["eligibility_override_reason"] == override_reason
    assert override_body["eligibility_override_at"] is not None

    # 9. Failure case: a stale job disappears from the board sweep. It is
    # hidden from the default list and flagged for review instead of being
    # presented as active.
    active["source"] = SweepingFixtureSource(
        board[:2], {"100", "200"}, name="synthetic-board"
    )
    swept = client.post(
        "/api/v1/jobs/discover", json={"titles": ["machine learning engineer"]}
    )
    assert swept.status_code == 200, swept.text
    sweep_body = swept.json()
    assert sweep_body["new"] == 0
    assert sweep_body["existing"] == 2
    assert sweep_body["closed"] == 1

    visible_ids = {
        item["id"]
        for item in client.get("/api/v1/jobs", params={"page_size": 50}).json()["items"]
    }
    assert stale_job_id not in visible_ids
    all_jobs = client.get(
        "/api/v1/jobs", params={"page_size": 50, "include_closed": True}
    ).json()
    stale_summary = next(
        item for item in all_jobs["items"] if item["id"] == stale_job_id
    )
    assert stale_summary["status"] == "possibly_closed"

    stale_match_response = client.post(f"/api/v1/jobs/{stale_job_id}/match")
    assert stale_match_response.status_code == 200, stale_match_response.text
    stale_match = stale_match_response.json()
    assert stale_match["eligibility"]["status"] == "needs_review"
    assert [issue["code"] for issue in stale_match["eligibility"]["issues"]] == [
        "listing_possibly_closed"
    ]
    assert stale_match["eligibility"]["issues"][0]["blocking"] is False

    stale_app_response = client.post(
        "/api/v1/applications", json={"job_id": stale_job_id}
    )
    assert stale_app_response.status_code == 200, stale_app_response.text
    stale_app = stale_app_response.json()
    assert stale_app["eligibility_status"] == "needs_review"
    stale_rejected_response = client.post(
        f"/api/v1/applications/{stale_app['id']}/reject",
        json={"reason": "Listing appears closed on the board"},
    )
    assert stale_rejected_response.status_code == 200
    assert stale_rejected_response.json()["status"] == "rejected"
    assert (
        client.post(f"/api/v1/applications/{stale_app['id']}/approve").status_code
        == 409
    )
