"""The dashboard's paged list of recent requests."""

import pytest

from app import admin, queries


@pytest.mark.parametrize("raw,total,expected", [
    (None, 45, (1, 3)), ("2", 45, (2, 3)), ("3", 60, (3, 3)),
    ("99", 45, (3, 3)), ("0", 45, (1, 3)), ("-4", 45, (1, 3)),
    ("abc", 45, (1, 3)), ("9" * 5000, 45, (1, 3)), ("1", 0, (1, 1)),
])
def test_page_number(raw, total, expected):
    assert admin._page_number(raw, total) == expected


def test_recent_kql_selects_the_page_in_a_stable_order():
    kql = admin._recent_kql(3)
    assert "order by TimeGenerated desc, SiteDomain asc, Repo asc, Action asc, Tag asc, Status asc" in kql
    assert "row_number()" in kql
    assert "between (41 .. 60)" in kql


ROW = {
    "TimeGenerated": "2026-12-24T09:00:00Z", "SiteDomain": "site.example.com",
    "Repo": "owner/repo", "Action": "download", "Tag": "v1.0.0", "Status": 200,
}


@pytest.fixture
def seen_queries(monkeypatch):
    """Stand in for Log Analytics with 45 requests, recording each query."""
    seen = []

    async def fake_run(kql):
        seen.append(kql)
        if "| count" in kql:
            return [{"Count": 45}]
        if "row_number()" in kql:
            return [ROW]
        return []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    return seen


def test_middle_page_links_both_ways(client, admin_headers, seen_queries):
    html = client.get("/admin?page=2", headers=admin_headers).text
    assert "Page 2 of 3" in html
    assert "href='/admin?page=1'" in html and "href='/admin?page=3'" in html
    assert "Recent requests" in html and "site.example.com" in html
    assert any("between (21 .. 40)" in q for q in seen_queries)


def test_first_page_has_no_previous(client, admin_headers, seen_queries):
    html = client.get("/admin", headers=admin_headers).text
    assert "Page 1 of 3" in html and ">Previous</a>" not in html and ">Next</a>" in html


def test_last_page_has_no_next(client, admin_headers, seen_queries):
    html = client.get("/admin?page=3", headers=admin_headers).text
    assert ">Previous</a>" in html and ">Next</a>" not in html


def test_raw_page_never_reaches_kql(client, admin_headers, seen_queries):
    response = client.get("/admin?page=1%7Cdrop", headers=admin_headers)
    assert response.status_code == 200
    assert any("between (1 .. 20)" in q for q in seen_queries)
    assert all("drop" not in q for q in seen_queries)


@pytest.mark.parametrize("failing", ["everything", "| count", "row_number()"])
def test_failed_query_shows_message(client, admin_headers, monkeypatch, failing):
    async def fake_run(kql):
        if failing == "everything" or failing in kql:
            return None
        return [{"Count": 45}] if "| count" in kql else []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200 and "Could not query Log Analytics" in response.text


def test_empty_count_result_shows_the_query_error(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200
    assert "Could not query Log Analytics" in response.text and "Recent requests" not in response.text


def test_no_requests_yet_shows_an_empty_dashboard(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return [{"Count": 0}] if "| count" in kql else []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200
    assert "No data." in response.text and "Page 1 of" not in response.text


def test_no_rows_despite_requests_shows_the_query_error(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return [{"Count": 45}] if "| count" in kql else []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200
    assert "Could not query Log Analytics" in response.text
    assert "Recent requests" not in response.text and "No data." not in response.text
