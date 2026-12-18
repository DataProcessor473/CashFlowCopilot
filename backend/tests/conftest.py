"""Shared pytest fixtures. Phase 1: only a TestClient for smoke tests."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client() -> TestClient:
    """A FastAPI TestClient bound to the app (no live server needed)."""
    return TestClient(app)
