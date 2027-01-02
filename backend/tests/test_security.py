from fastapi.testclient import TestClient

from app.api.security import is_loopback
from app.config import Settings
from app.main import create_app


def _app(tmp_path, **overrides):
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        storage_path=str(tmp_path / "files"),
        **overrides,
    )
    return create_app(settings)


def test_loopback_detection() -> None:
    assert is_loopback("127.0.0.1")
    assert is_loopback("127.0.0.2")
    assert is_loopback("::1")
    assert is_loopback("localhost")
    assert not is_loopback("192.168.1.20")
    assert not is_loopback("203.0.113.5")
    assert not is_loopback(None)


def test_localhost_clients_work_without_token(tmp_path) -> None:
    client = TestClient(_app(tmp_path))

    response = client.get("/api/v1/profile")

    assert response.status_code == 404


def test_remote_clients_are_blocked_without_token(tmp_path) -> None:
    client = TestClient(_app(tmp_path), client=("203.0.113.5", 50000))

    response = client.get("/api/v1/profile")
    health = client.get("/health")

    assert response.status_code == 403
    assert "CAREEROS_API_TOKEN" in response.json()["detail"]
    assert health.status_code == 200


def test_configured_token_requires_matching_bearer(tmp_path) -> None:
    client = TestClient(
        _app(tmp_path, api_token="secret-token"),
        client=("203.0.113.5", 50000),
    )

    missing = client.get("/api/v1/profile")
    wrong = client.get("/api/v1/profile", headers={"Authorization": "Bearer nope"})
    correct = client.get(
        "/api/v1/profile", headers={"Authorization": "Bearer secret-token"}
    )
    api_key = client.get("/api/v1/profile", headers={"X-API-Key": "secret-token"})
    health = client.get("/health")

    assert missing.status_code == 401
    assert missing.headers.get("www-authenticate") == "Bearer"
    assert wrong.status_code == 401
    assert correct.status_code == 404
    assert api_key.status_code == 404
    assert health.status_code == 200


def test_environment_token_configures_remote_access(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CAREEROS_API_TOKEN", "env-secret")
    client = TestClient(
        _app(tmp_path),
        client=("203.0.113.5", 50000),
    )

    missing = client.get("/api/v1/profile")
    correct = client.get(
        "/api/v1/profile",
        headers={"Authorization": "Bearer env-secret"},
    )

    assert missing.status_code == 401
    assert correct.status_code == 404


def test_rate_limit_returns_429(tmp_path) -> None:
    client = TestClient(_app(tmp_path, rate_limit_per_minute=2))

    assert client.get("/api/v1/profile").status_code == 404
    assert client.get("/api/v1/profile").status_code == 404
    blocked = client.get("/api/v1/profile")

    assert blocked.status_code == 429
    assert "rate limit" in blocked.json()["detail"]
    assert client.get("/health").status_code == 200
