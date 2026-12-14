import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def test_cloudflare_access_enforced_when_configured(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", "https://example-team.cloudflareaccess.com")
    monkeypatch.setenv("CF_ACCESS_AUD", "test-aud-12345")
    get_settings.cache_clear()

    # Mock verification to avoid external network calls in unit tests
    import app.security as security_mod

    def fake_verify(token: str, settings):
        if token == "valid-token":
            return {"email": "member@example.invalid"}
        raise ValueError("bad token")

    monkeypatch.setattr(security_mod, "verify_cf_access_token", fake_verify)

    with TestClient(create_app()) as client:
        # Health stays reachable for Docker HEALTHCHECK
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["cf_access_enabled"] is True

        # Missing header -> 401
        assert client.get("/api/v1/people").status_code == 401

        # Invalid token -> 401
        assert (
            client.get("/api/v1/people", headers={"Cf-Access-Jwt-Assertion": "nope"}).status_code
            == 401
        )

        # Valid token -> 200
        ok = client.get("/api/v1/people", headers={"Cf-Access-Jwt-Assertion": "valid-token"})
        assert ok.status_code == 200
        assert ok.headers["cloudflare-cdn-cache-control"] == "no-store"
