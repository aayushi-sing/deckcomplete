import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def client_for_env(monkeypatch, origins=None):
    if origins is None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("CORS_ORIGINS", origins)
    namespace = runpy.run_path(str(Path(__file__).parents[1] / "app" / "main.py"))
    return TestClient(namespace["app"])


def test_default_origin_receives_cors_header(monkeypatch):
    client = client_for_env(monkeypatch)
    response = client.post("/match", json={"text": ""}, headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_other_origin_does_not_receive_cors_header(monkeypatch):
    client = client_for_env(monkeypatch)
    response = client.post("/match", json={"text": ""}, headers={"Origin": "https://other.example"})
    assert "access-control-allow-origin" not in response.headers


def test_json_post_preflight_is_allowed(monkeypatch):
    client = client_for_env(monkeypatch)
    response = client.options("/match", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in response.headers


def test_env_origins_are_trimmed_and_replace_default(monkeypatch):
    client = client_for_env(monkeypatch, " https://one.example, https://two.example ")
    for origin in ["https://one.example", "https://two.example"]:
        response = client.get("/health", headers={"Origin": origin})
        assert response.headers["access-control-allow-origin"] == origin
    response = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert "access-control-allow-origin" not in response.headers


def test_disallowed_preflight_has_no_allow_origin(monkeypatch):
    client = client_for_env(monkeypatch)
    response = client.options("/match", headers={
        "Origin": "https://other.example",
        "Access-Control-Request-Method": "POST",
    })
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_wildcard_configuration_is_rejected(monkeypatch):
    with pytest.raises(ValueError, match="wildcard"):
        client_for_env(monkeypatch, "*")


def test_trailing_slash_origin_matches_browser_origin(monkeypatch):
    client = client_for_env(monkeypatch, " https://frontend.example.com/ ")
    response = client.post(
        "/match", json={"text": ""},
        headers={"Origin": "https://frontend.example.com"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://frontend.example.com"
    other = client.post(
        "/match", json={"text": ""},
        headers={"Origin": "https://other.example.com"},
    )
    assert "access-control-allow-origin" not in other.headers


def test_trailing_slash_origin_allows_json_preflight(monkeypatch):
    client = client_for_env(monkeypatch, "https://frontend.example.com/")
    response = client.options("/match", headers={
        "Origin": "https://frontend.example.com",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://frontend.example.com"
