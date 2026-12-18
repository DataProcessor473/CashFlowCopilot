"""Phase 1 smoke test: /api/health returns 200 and the expected shape."""
from __future__ import annotations


def test_health_returns_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    # ollama / ocr are allowed to be unavailable — don't assert their value.
    assert data["ollama"] in {"ok", "unavailable", "error"}
    assert data["ocr"] in {"ok", "unavailable"}
