from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from secondlook.api.app import create_app


@pytest.fixture
def spa_client(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside dist", encoding="utf-8")
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setenv("ATHENA_SERVE_WEB_DIST", str(dist))
    monkeypatch.setenv("ATHENA_API_KEY", "test-spa-key")
    monkeypatch.delenv("ATHENA_API_AUTH_DISABLED", raising=False)
    return TestClient(create_app())


def test_api_routes_not_shadowed(spa_client):
    r = spa_client.get("/api/auth/me")
    assert r.status_code in (401, 403, 200)


def test_spa_index_and_client_route(spa_client):
    assert spa_client.get("/").text == "<html>spa</html>"
    assert spa_client.get("/w/patients").text == "<html>spa</html>"


def test_static_asset_served(spa_client):
    r = spa_client.get("/assets/app.js")
    assert r.status_code == 200
    assert "console.log" in r.text
    assert "max-age=31536000" in r.headers.get("cache-control", "")


@pytest.mark.parametrize(
    "path", ["/..%2fsecret.txt", "/%2e%2e/secret.txt", "/w/..%2f..%2fsecret.txt"]
)
def test_paths_outside_dist_are_never_served(spa_client, path):
    r = spa_client.get(path)
    assert "outside dist" not in r.text
