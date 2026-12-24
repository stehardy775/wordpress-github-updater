"""Shared fixtures: an HTTPS test client and a signed-in admin."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Keep the developer's own settings out of the tests."""
    for name in ("GHU_ADMINS", "LOGS_WORKSPACE_ID", "GHU_STORAGE_ACCOUNT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def client():
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def admin_headers():
    """The header Easy Auth adds for a signed-in user."""
    return {"X-MS-CLIENT-PRINCIPAL-NAME": "ada.lovelace@example.com"}
