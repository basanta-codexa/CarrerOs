from fastapi.testclient import TestClient

from app.config import Settings
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.jobs import JobRepository
from app.database.session import session_scope
from app.domain.candidate import (
    CandidateProfile,
    Project,
    Skill,
    VerificationStatus,
)
from app.domain.jobs import JobListing, SearchQuery, Seniority
from app.integrations.job_sources.fixture import FixtureJobSource
from app.main import create_app
from app.services.discovery import DiscoveryService

CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED


def _app(tmp_path, *, with_profile: bool = True):
    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
        )
    )
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        DiscoveryService(session).discover(
            [
                FixtureJobSource(
                    [
                        JobListing(
                            source="fixture",
                            external_id="1",
                            company="Example Co",
                            title="AI Engineer",
                            description=(
                                "Requirements: Python, PyTorch. Preferred: Docker."
                            ),
                            canonical_url="https://example.com/jobs/1",
                        )
                    ]
                )
            ],
            SearchQuery(titles=[""]),
        )
        if with_profile:
            CandidateProfileRepository(session).save(
                CandidateProfile(
                    full_name="Basanta Example",
                    field_verification={"full_name": CONFIRMED},
                    skills=[
                        Skill(canonical_name="Python", verification_status=CONFIRMED)
                    ],
                    projects=[
                        Project(
                            name="Image classifier",
                            description="Built a CNN with 92% accuracy.",
                            technologies=["Python", "PyTorch"],
                            verification_status=CONFIRMED,
                        )
                    ],
                )
            )
    return app


def _ineligible_app(tmp_path):
    app = _app(tmp_path)
    with session_scope(app.state.session_factory) as session:
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Basanta Example",
                experience_level="entry",
                field_verification={
                    "full_name": CONFIRMED,
                    "experience_level": CONFIRMED,
                },
                skills=[Skill(canonical_name="Python", verification_status=CONFIRMED)],
                projects=[
                    Project(
                        name="Image classifier",
                        description="Built a CNN with 92% accuracy.",
                        technologies=["Python", "PyTorch"],
                        verification_status=CONFIRMED,
                    )
                ],
            )
        )
        JobRepository(session).add(
            JobListing(
                source="fixture",
                external_id="2",
                company="Senior Co",
                title="Senior AI Engineer",
                description="Requirements: Python, PyTorch.",
                canonical_url="https://example.com/jobs/2",
                seniority=Seniority.SENIOR,
            )
        )
    return app


def test_prepare_application_returns_reviewable_record(tmp_path) -> None:
    client = TestClient(_app(tmp_path))

    response = client.post("/api/v1/applications", json={"job_id": 1})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready_for_review"
    assert body["company"] == "Example Co"
    assert body["title"] == "AI Engineer"
    assert body["factuality_ok"] is True
    assert body["bullets"]
    assert body["approved_at"] is None
    assert body["resume_sha256"]
    assert "# Basanta Example" in body["resume_markdown"]
    assert "- Built a CNN with 92% accuracy." in body["resume_markdown"]


def test_prepare_is_idempotent_for_same_content(tmp_path) -> None:
    client = TestClient(_app(tmp_path))

    first = client.post("/api/v1/applications", json={"job_id": 1}).json()
    second = client.post("/api/v1/applications", json={"job_id": 1}).json()

    assert first["id"] == second["id"]
    assert len(client.get("/api/v1/applications").json()) == 1


def test_profile_update_produces_new_application_version(tmp_path) -> None:
    app = _app(tmp_path)
    client = TestClient(app)
    first = client.post("/api/v1/applications", json={"job_id": 1}).json()

    with session_scope(app.state.session_factory) as session:
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Basanta Example",
                field_verification={"full_name": CONFIRMED},
                skills=[Skill(canonical_name="Python", verification_status=CONFIRMED)],
                projects=[
                    Project(
                        name="Image classifier",
                        description="Built a CNN with 94% accuracy.",
                        technologies=["Python", "PyTorch"],
                        verification_status=CONFIRMED,
                    )
                ],
            )
        )
    second = client.post("/api/v1/applications", json={"job_id": 1}).json()

    assert second["id"] != first["id"]
    assert second["profile_version"] == first["profile_version"] + 1
    assert "94%" in second["resume_markdown"]


def test_approve_records_approval_and_blocks_second_decision(tmp_path) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()

    approved = client.post(
        f"/api/v1/applications/{prepared['id']}/approve",
        json={"note": "Reviewed, accurate"},
    )

    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["approved_at"] is not None
    assert body["approved_resume_sha256"] == body["resume_sha256"]
    assert body["approval_note"] == "Reviewed, accurate"
    assert (
        client.post(f"/api/v1/applications/{prepared['id']}/approve").status_code == 409
    )


def test_ineligible_application_blocks_normal_approval_and_records_override(
    tmp_path,
) -> None:
    client = TestClient(_ineligible_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 2}).json()
    assert prepared["eligibility_status"] == "ineligible"
    url = f"/api/v1/applications/{prepared['id']}/approve"

    blocked = client.post(url)
    assert blocked.status_code == 409
    assert "acknowledge" in blocked.json()["detail"]

    no_reason = client.post(url, json={"eligibility_override_acknowledged": True})
    assert no_reason.status_code == 409
    assert "reason" in no_reason.json()["detail"]

    blank_reason = client.post(
        url,
        json={
            "eligibility_override_acknowledged": True,
            "eligibility_override_reason": "   ",
        },
    )
    assert blank_reason.status_code == 409

    approved = client.post(
        url,
        json={
            "note": "Proceeding after manual check",
            "eligibility_override_acknowledged": True,
            "eligibility_override_reason": "Equivalent industry experience",
        },
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["eligibility_override_acknowledged"] is True
    assert body["eligibility_override_reason"] == "Equivalent industry experience"
    assert body["eligibility_override_at"] is not None

    edited_markdown = body["resume_markdown"] + "\nManual edit.\n"
    edited = client.patch(
        f"/api/v1/applications/{prepared['id']}/resume",
        json={"markdown": edited_markdown},
    ).json()
    assert edited["status"] == "ready_for_review"
    assert edited["eligibility_override_acknowledged"] is False
    assert edited["eligibility_override_reason"] is None
    assert edited["eligibility_override_at"] is None

    reapproval_without_override = client.post(url, json={"note": "Re-approved"})
    assert reapproval_without_override.status_code == 409


def test_eligibility_override_is_rejected_for_eligible_application(tmp_path) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()

    response = client.post(
        f"/api/v1/applications/{prepared['id']}/approve",
        json={
            "eligibility_override_acknowledged": True,
            "eligibility_override_reason": "Not needed",
        },
    )

    assert response.status_code == 409
    assert "only valid for ineligible" in response.json()["detail"]


def test_reject_records_reason_and_is_terminal(tmp_path) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()

    rejected = client.post(
        f"/api/v1/applications/{prepared['id']}/reject",
        json={"reason": "Not a fit"},
    )

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection_reason"] == "Not a fit"
    assert (
        client.post(f"/api/v1/applications/{prepared['id']}/approve").status_code == 409
    )


def test_edit_after_approval_invalidates_approval_and_allows_reapproval(
    tmp_path,
) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()
    approved = client.post(
        f"/api/v1/applications/{prepared['id']}/approve",
        json={"note": "Reviewed, accurate"},
    ).json()

    new_markdown = approved["resume_markdown"] + "\nEdited line.\n"
    response = client.patch(
        f"/api/v1/applications/{prepared['id']}/resume",
        json={"markdown": new_markdown},
    )

    assert response.status_code == 200
    edited = response.json()
    assert edited["status"] == "ready_for_review"
    assert edited["resume_markdown"] == new_markdown
    assert edited["resume_sha256"] != approved["resume_sha256"]
    assert len(edited["resume_sha256"]) == 64
    assert edited["approved_at"] is None
    assert edited["approved_resume_sha256"] is None
    assert edited["approval_note"] is None

    reapproved = client.post(
        f"/api/v1/applications/{prepared['id']}/approve",
        json={"note": "Re-read the edited version"},
    )
    assert reapproved.status_code == 200
    body = reapproved.json()
    assert body["status"] == "approved"
    assert body["approved_resume_sha256"] == edited["resume_sha256"]
    assert body["approval_note"] == "Re-read the edited version"

    same = client.patch(
        f"/api/v1/applications/{prepared['id']}/resume",
        json={"markdown": new_markdown},
    ).json()
    assert same["status"] == "approved"
    assert same["resume_sha256"] == body["resume_sha256"]


def test_edit_resume_validation_and_terminal_states(tmp_path) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()
    url = f"/api/v1/applications/{prepared['id']}/resume"

    assert client.patch(url, json={"markdown": "   "}).status_code == 422
    assert (
        client.patch(
            "/api/v1/applications/999/resume", json={"markdown": "x"}
        ).status_code
        == 404
    )

    client.post(f"/api/v1/applications/{prepared['id']}/reject", json={"reason": "No"})
    conflict = client.patch(url, json={"markdown": "# Changed"})
    assert conflict.status_code == 409
    assert "cannot edit" in conflict.json()["detail"]


def test_list_filters_by_status(tmp_path) -> None:
    client = TestClient(_app(tmp_path))
    prepared = client.post("/api/v1/applications", json={"job_id": 1}).json()

    ready = client.get("/api/v1/applications", params={"status": "ready_for_review"})
    approved = client.get("/api/v1/applications", params={"status": "approved"})

    assert [row["id"] for row in ready.json()] == [prepared["id"]]
    assert approved.json() == []


def test_missing_records_return_404(tmp_path) -> None:
    no_profile = TestClient(_app(tmp_path, with_profile=False))
    assert (
        no_profile.post("/api/v1/applications", json={"job_id": 1}).status_code == 404
    )

    client = TestClient(_app(tmp_path))
    assert client.post("/api/v1/applications", json={"job_id": 999}).status_code == 404
    assert client.get("/api/v1/applications/999").status_code == 404
    assert client.post("/api/v1/applications/999/approve").status_code == 404
    assert client.post("/api/v1/applications/999/reject").status_code == 404
    assert (
        client.patch(
            "/api/v1/applications/999/resume", json={"markdown": "# x"}
        ).status_code
        == 404
    )
