import io

from docx import Document
from fastapi.testclient import TestClient

from app.config import Settings
from app.database.repositories.jobs import JobRepository
from app.database.repositories.resumes import ResumeRepository
from app.database.repositories.search_runs import SearchRunRepository
from app.database.session import session_scope
from app.domain.jobs import JobListing
from app.main import create_app


def _resume_docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Basanta Example", level=1)
    document.add_paragraph("basanta@example.com")
    document.add_heading("Skills", level=1)
    document.add_paragraph("Python, PyTorch")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _make_app(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
        )
    )
    with session_scope(app.state.session_factory) as session:
        JobRepository(session).add(
            JobListing(
                source="fixture",
                external_id="1",
                company="Example Co",
                title="ML Engineer",
                description="Requirements: Python, PyTorch.",
                canonical_url="https://example.com/jobs/1",
            )
        )
    return app


def _upload(client: TestClient) -> None:
    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.docx", _resume_docx_bytes())},
    )
    assert response.status_code == 201


def _resume_keys(app) -> list[str]:
    with session_scope(app.state.session_factory) as session:
        return [record.file_key for record in ResumeRepository(session).list()]


def test_delete_resume_removes_file_and_row_but_keeps_profile(tmp_path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)
    _upload(client)
    [key] = _resume_keys(app)
    path = app.state.storage.root / key
    assert path.is_file()

    response = client.delete("/api/v1/resumes/1")

    assert response.status_code == 204
    assert not path.exists()
    assert client.get("/api/v1/resumes").json() == []
    assert client.get("/api/v1/profile").status_code == 200
    assert client.delete("/api/v1/resumes/1").status_code == 404


def test_delete_application_removes_generated_resume_record(tmp_path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)
    _upload(client)
    client.post("/api/v1/profile/confirm")
    prepared = client.post("/api/v1/applications", json={"job_id": 1})
    assert prepared.status_code == 200
    application_id = prepared.json()["id"]

    response = client.delete(f"/api/v1/applications/{application_id}")

    assert response.status_code == 204
    assert client.get(f"/api/v1/applications/{application_id}").status_code == 404
    assert client.get("/api/v1/applications").json() == []
    assert client.delete(f"/api/v1/applications/{application_id}").status_code == 404


def test_delete_profile_removes_versions_and_applications_keeps_files(tmp_path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)
    _upload(client)
    client.post("/api/v1/profile/confirm")
    application_id = client.post("/api/v1/applications", json={"job_id": 1}).json()[
        "id"
    ]
    [key] = _resume_keys(app)
    path = app.state.storage.root / key

    response = client.delete("/api/v1/profile")

    assert response.status_code == 200
    assert response.json() == {
        "resumes_deleted": 0,
        "resume_files_deleted": 0,
        "profile_versions_deleted": 2,
        "applications_deleted": 1,
        "search_runs_deleted": 0,
    }
    assert client.get("/api/v1/profile").status_code == 404
    assert client.get("/api/v1/applications").json() == []
    assert client.get(f"/api/v1/applications/{application_id}").status_code == 404
    assert len(client.get("/api/v1/resumes").json()) == 1
    assert path.is_file()


def test_delete_all_data_removes_files_profiles_applications_and_runs(tmp_path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)
    _upload(client)
    client.post("/api/v1/profile/confirm")
    client.post("/api/v1/applications", json={"job_id": 1})
    with session_scope(app.state.session_factory) as session:
        SearchRunRepository(session).add({"titles": ["ML Engineer"]})
    keys = _resume_keys(app)
    paths = [app.state.storage.root / key for key in keys]
    assert all(path.is_file() for path in paths)

    response = client.delete("/api/v1/data")

    assert response.status_code == 200
    assert response.json() == {
        "resumes_deleted": 1,
        "resume_files_deleted": 1,
        "profile_versions_deleted": 2,
        "applications_deleted": 1,
        "search_runs_deleted": 1,
    }
    assert all(not path.exists() for path in paths)
    assert client.get("/api/v1/resumes").json() == []
    assert client.get("/api/v1/profile").status_code == 404
    assert client.get("/api/v1/applications").json() == []
    assert client.get("/api/v1/data").json() == {
        "resumes": 0,
        "profile_versions": 0,
        "applications": 0,
        "search_runs": 0,
    }
    with session_scope(app.state.session_factory) as session:
        assert SearchRunRepository(session).count() == 0
    jobs = client.get("/api/v1/jobs").json()
    assert jobs["total"] == 1


def test_delete_all_data_when_empty_reports_zeroes(tmp_path) -> None:
    client = TestClient(_make_app(tmp_path))

    response = client.delete("/api/v1/data")

    assert response.status_code == 200
    assert response.json() == {
        "resumes_deleted": 0,
        "resume_files_deleted": 0,
        "profile_versions_deleted": 0,
        "applications_deleted": 0,
        "search_runs_deleted": 0,
    }


def test_data_summary_reports_stored_counts(tmp_path) -> None:
    app = _make_app(tmp_path)
    client = TestClient(app)
    _upload(client)
    client.post("/api/v1/profile/confirm")
    client.post("/api/v1/applications", json={"job_id": 1})
    with session_scope(app.state.session_factory) as session:
        SearchRunRepository(session).add({"titles": ["ML Engineer"]})

    assert client.get("/api/v1/data").json() == {
        "resumes": 1,
        "profile_versions": 2,
        "applications": 1,
        "search_runs": 1,
    }
