import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def dist_dir(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><title>CareerOS</title><div id='root'></div>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('careeros')", encoding="utf-8")
    return dist


def _client(tmp_path, dist) -> TestClient:
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        storage_path=str(tmp_path / "files"),
        frontend_dist_path=str(dist),
    )
    return TestClient(create_app(settings))


def test_serves_built_frontend_at_root(tmp_path, dist_dir) -> None:
    client = _client(tmp_path, dist_dir)

    root = client.get("/")
    assert root.status_code == 200
    assert "CareerOS" in root.text

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "careeros" in asset.text


def test_spa_fallback_serves_index_for_client_routes(tmp_path, dist_dir) -> None:
    client = _client(tmp_path, dist_dir)

    response = client.get("/jobs/123")

    assert response.status_code == 200
    assert "CareerOS" in response.text


def test_api_routes_take_precedence_over_frontend(tmp_path, dist_dir) -> None:
    client = _client(tmp_path, dist_dir)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    jobs = client.get("/api/v1/jobs")
    assert jobs.status_code == 200
    assert jobs.json()["items"] == []


def test_api_error_details_preserved_with_frontend_mounted(tmp_path, dist_dir) -> None:
    client = _client(tmp_path, dist_dir)

    missing_job = client.get("/api/v1/jobs/999999")
    assert missing_job.status_code == 404
    assert missing_job.json() == {"detail": "job not found"}

    unknown_api = client.get("/api/v1/does-not-exist")
    assert unknown_api.status_code == 404
    assert "detail" in unknown_api.json()


def test_missing_frontend_dist_disables_serving(tmp_path) -> None:
    client = _client(tmp_path, tmp_path / "does-not-exist")

    response = client.get("/")

    assert response.status_code == 404
    assert client.get("/health").status_code == 200
