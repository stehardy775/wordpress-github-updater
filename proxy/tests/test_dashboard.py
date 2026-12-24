"""The dashboard's paged list of recent requests."""

from pathlib import Path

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
    assert "Showing 21–40 of 45" in html
    assert "href='/admin?page=1'" in html and "href='/admin?page=3'" in html
    assert "Recent requests" in html and "site.example.com" in html
    assert any("between (21 .. 40)" in q for q in seen_queries)


def test_first_page_has_no_previous(client, admin_headers, seen_queries):
    html = client.get("/admin", headers=admin_headers).text
    assert "Showing 1–20 of 45" in html and ">Previous</a>" not in html and ">Next</a>" in html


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
    assert "No data." in response.text and "Showing" not in response.text


def test_no_rows_despite_requests_shows_the_query_error(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return [{"Count": 45}] if "| count" in kql else []

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200
    assert "Could not query Log Analytics" in response.text
    assert "Recent requests" not in response.text and "No data." not in response.text


@pytest.mark.parametrize("page,pages,expected", [
    (1, 1, [1]), (1, 3, [1, 2, 3]), (1, 14, [1, 2, None, 14]),
    (3, 14, [1, 2, 3, 4, None, 14]), (4, 14, [1, 2, 3, 4, 5, None, 14]),
    (5, 14, [1, None, 4, 5, 6, None, 14]), (14, 14, [1, None, 13, 14]),
])
def test_page_numbers(page, pages, expected):
    assert admin._page_numbers(page, pages) == expected


def test_pager(client, admin_headers, seen_queries):
    html = client.get("/admin?page=2", headers=admin_headers).text
    assert "Showing 21–40 of 45" in html and "Page 2 of" not in html
    assert "<span class='current' aria-current='page' tabindex='-1'>2</span>" in html
    for n in (1, 3):
        assert f"href='/admin?page={n}'" in html


def test_ends_are_not_links(client, admin_headers, seen_queries):
    first = client.get("/admin", headers=admin_headers).text
    last = client.get("/admin?page=3", headers=admin_headers).text
    assert "<span class='disabled'>Previous</span>" in first
    assert "<span class='disabled'>Next</span>" in last and "Showing 41–45 of 45" in last


def test_gaps_in_the_pager(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return [{"Count": 268}] if "| count" in kql else [ROW]

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    html = client.get("/admin/requests?page=7", headers=admin_headers).text
    assert html.count("<span class='gap'>…</span>") == 2


def test_one_page_has_a_total_but_no_pager(client, admin_headers, monkeypatch):
    async def fake_run(kql):
        return [{"Count": 1}] if "| count" in kql else [ROW]

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    html = client.get("/admin/requests", headers=admin_headers).text
    assert "Showing 1–1 of 1" in html and "class='pager'" not in html


def test_fragment_is_only_the_card(client, admin_headers, seen_queries):
    r = client.get("/admin/requests?page=2", headers=admin_headers)
    assert r.status_code == 200 and r.text.startswith("<section class='card' id='requests'>")
    assert r.text.endswith("</section>") and "<html" not in r.text and "<script" not in r.text
    assert r.headers["cache-control"] == "no-store"
    assert any("between (21 .. 40)" in q for q in seen_queries)
    assert not any("summarize" in q for q in seen_queries)


def test_fragment_needs_login(client, seen_queries):
    r = client.get("/admin/requests?page=2")
    assert r.status_code == 302 and seen_queries == []


def test_fragment_refuses_other_accounts(client, admin_headers, seen_queries, monkeypatch):
    monkeypatch.setenv("GHU_ADMINS", "someone@example.com")
    assert client.get("/admin/requests", headers=admin_headers).status_code == 403
    assert seen_queries == []


@pytest.mark.parametrize("failing", ["| count", "row_number()"])
def test_fragment_reports_failure(client, admin_headers, monkeypatch, failing):
    async def fake_run(kql):
        if failing in kql:
            return None
        return [{"Count": 45}] if "| count" in kql else [ROW]

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    r = client.get("/admin/requests", headers=admin_headers)
    assert r.status_code == 502 and r.headers["cache-control"] == "no-store"


def test_fragment_when_unconfigured(client, admin_headers):
    r = client.get("/admin/requests", headers=admin_headers)
    assert r.status_code == 502 and r.headers["cache-control"] == "no-store"


def test_only_the_dashboard_has_the_script(client, admin_headers, seen_queries):
    dashboard = client.get("/admin", headers=admin_headers).text
    assert dashboard.count("<script>") == 1 and dashboard.count("</script>") == 1
    assert "<section class='card' id='requests'>" in dashboard
    assert "<script" not in client.get("/admin/settings", headers=admin_headers).text


def test_the_script_cannot_end_its_own_element():
    source = (Path(admin.__file__).parent / "assets" / "admin.js").read_text(encoding="utf-8").lower()
    assert "</script" not in source and "<!--" not in source
