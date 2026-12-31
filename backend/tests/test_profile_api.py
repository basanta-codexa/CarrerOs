import io

from docx import Document
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path) -> TestClient:
    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
        )
    )
    return TestClient(app)


def _resume_docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Basanta Example", level=1)
    document.add_paragraph("basanta@example.com")
    document.add_heading("Skills", level=1)
    document.add_paragraph("Python, PyTorch")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _seed(client: TestClient) -> None:
    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.docx", _resume_docx_bytes())},
    )
    assert response.status_code == 201


def test_get_profile_404_before_upload(tmp_path) -> None:
    client = _make_client(tmp_path)

    assert client.get("/api/v1/profile").status_code == 404


def test_confirm_profile_404_before_upload(tmp_path) -> None:
    client = _make_client(tmp_path)

    assert client.post("/api/v1/profile/confirm").status_code == 404


def test_get_profile_returns_draft(tmp_path) -> None:
    client = _make_client(tmp_path)
    _seed(client)

    response = client.get("/api/v1/profile")

    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "Basanta Example"
    assert body["profile_version"] == 1
    assert body["skills"][0]["verification_status"] == "extracted_unreviewed"


def test_confirm_profile_saves_confirmed_version(tmp_path) -> None:
    client = _make_client(tmp_path)
    _seed(client)

    response = client.post("/api/v1/profile/confirm")

    assert response.status_code == 200
    body = response.json()
    assert body["profile_version"] == 2
    assert {skill["verification_status"] for skill in body["skills"]} == {
        "candidate_confirmed"
    }

    reloaded = client.get("/api/v1/profile").json()
    assert reloaded["profile_version"] == 2
    assert reloaded["skills"][0]["verification_status"] == "candidate_confirmed"
    assert reloaded["field_verification"]["full_name"] == "candidate_confirmed"


def test_review_single_claim_and_preserve_original_version(tmp_path) -> None:
    client = _make_client(tmp_path)
    _seed(client)

    response = client.patch(
        "/api/v1/profile/claims/skills/0",
        json={"action": "reject"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["profile_version"] == 2
    assert body["skills"][0]["verification_status"] == "rejected"
    assert body["skills"][1]["verification_status"] == "extracted_unreviewed"
    assert body["field_verification"] == {}

    history = client.get("/api/v1/profile").json()
    assert history["profile_version"] == 2


def test_review_claim_correct_and_validate(tmp_path) -> None:
    client = _make_client(tmp_path)
    _seed(client)

    corrected = client.patch(
        "/api/v1/profile/claims/skills/0",
        json={"action": "correct", "updates": {"canonical_name": "Python 3"}},
    )
    assert corrected.status_code == 200
    assert corrected.json()["skills"][0]["canonical_name"] == "Python 3"
    assert corrected.json()["skills"][0]["verification_status"] == "candidate_corrected"
    assert (
        client.patch(
            "/api/v1/profile/claims/skills/99", json={"action": "confirm"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/api/v1/profile/claims/skills/0",
            json={"action": "correct", "updates": {"canonical_name": ""}},
        ).status_code
        == 422
    )


def test_review_profile_field_actions(tmp_path) -> None:
    client = _make_client(tmp_path)
    _seed(client)

    confirmed = client.patch(
        "/api/v1/profile/fields/full_name", json={"action": "confirm"}
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["field_verification"]["full_name"] == "candidate_confirmed"

    corrected = client.patch(
        "/api/v1/profile/fields/summary",
        json={"action": "correct", "value": "Data engineer."},
    )
    assert corrected.status_code == 200
    assert corrected.json()["summary"] == "Data engineer."
    assert corrected.json()["field_verification"]["summary"] == "candidate_corrected"
    rejected = client.patch("/api/v1/profile/fields/email", json={"action": "reject"})
    assert rejected.json()["field_verification"]["email"] == "rejected"
    assert (
        client.patch(
            "/api/v1/profile/fields/unknown", json={"action": "confirm"}
        ).status_code
        == 422
    )
