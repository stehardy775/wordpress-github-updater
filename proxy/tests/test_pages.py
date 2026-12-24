"""The look of the admin pages: formatting, tables and the page shells."""

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import blocklist, pages, queries

NAME = "ada.lovelace@example.com"

ROW = {
    "TimeGenerated": datetime(2026, 12, 24, 9, 39, tzinfo=timezone.utc), "SiteDomain": "site.example.com",
    "Repo": "owner/repo", "Action": "release", "Tag": None, "Status": 403,
}


@pytest.mark.parametrize("value,expected", [
    (datetime(2026, 12, 24, 9, 39, 5, tzinfo=timezone.utc), "24 Dec 2026, 09:39"),
    (datetime(2026, 12, 24, 9, 39, 5), "24 Dec 2026, 09:39"),
    ("2026-12-24T09:39:05Z", "24 Dec 2026, 09:39"),
    ("2026-12-24T09:39:05.1234567Z", "24 Dec 2026, 09:39"),
    (datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc), "2 Jul 2026, 00:30"),
    (None, "–"), ("", "–"), ("not a <time>", "not a &lt;time&gt;"),
])
def test_format_time(value, expected):
    assert pages.format_time(value) == expected


@pytest.mark.parametrize("action,label", [
    ("release", "Update check"), ("contents", "File lookup"),
    ("download", "Download"), ("<x>", "&lt;x&gt;"), (None, "–"),
])
def test_request_label(action, label):
    assert pages.request_label(action) == label


@pytest.mark.parametrize("status,badge", [
    (200, "<span class='status ok'>200</span>"),
    (399, "<span class='status ok'>399</span>"),
    (400, "<span class='status bad'>400</span>"),
    (403, "<span class='status bad'>403</span>"),
    (None, "–"),
    ("<x>", "&lt;x&gt;"),
])
def test_status_badge(status, badge):
    assert pages.status_badge(status) == badge


@pytest.mark.parametrize("value,expected", [
    (None, "–"), ("", "–"), (0, "0"), ("a'<b>", "a&#x27;&lt;b&gt;"),
])
def test_text(value, expected):
    assert pages.text(value) == expected


def test_table_marks_numeric_columns():
    html = pages.table(["Name", "Count"], [["a", "1"]], numeric={1})
    assert "<th>Name</th><th class='number'>Count</th>" in html
    assert "<td>a</td><td class='number'>1</td>" in html


def test_empty_table_says_so():
    assert "<td colspan='2' class='muted'>No data.</td>" in pages.table(["Name", "Count"], [])


@pytest.fixture
def stub_rows(monkeypatch):
    """Stand in for Log Analytics. Change `row` before requesting the page."""
    row = dict(ROW)

    async def fake_run(kql):
        if "| count" in kql:
            return [{"Count": 1}]
        if "row_number()" in kql:
            return [row]
        if "by Repo" in kql:
            return [{"Repo": row["Repo"], "Requests": 142, "Sites": 18}]
        return [{"SiteDomain": row["SiteDomain"], "Requests": 64}]

    monkeypatch.setenv("LOGS_WORKSPACE_ID", "workspace")
    monkeypatch.setattr(queries, "run", fake_run)
    return row


def test_dashboard_uses_clear_headings(client, admin_headers, stub_rows):
    html = client.get("/admin", headers=admin_headers).text
    for heading in ("Time", "Site", "Repository", "Request", "Version", "Status"):
        assert f">{heading}</th>" in html
    assert "TimeGenerated" not in html and "SiteDomain" not in html
    for title in ("Top repositories", "Top sites", "Recent requests"):
        assert f"<h2>{title}</h2><span class='muted small'>Last 7 days</span>" in html


def test_dashboard_shows_readable_values(client, admin_headers, stub_rows):
    html = client.get("/admin", headers=admin_headers).text
    assert (
        "<tr><td>24 Dec 2026, 09:39</td><td>site.example.com</td><td>owner/repo</td>"
        "<td>Update check</td><td>–</td><td><span class='status bad'>403</span></td></tr>"
    ) in html
    assert "<td class='number'>142</td><td class='number'>18</td>" in html


def test_logged_values_are_escaped(client, admin_headers, stub_rows):
    for name in ("SiteDomain", "Repo", "Action", "Tag", "Status", "TimeGenerated"):
        stub_rows[name] = "<script>x</script>"
    response = client.get("/admin", headers=admin_headers)
    assert response.status_code == 200 and "<script>x" not in response.text


def test_header_and_page_share_the_container(client, admin_headers, stub_rows):
    response = client.get("/admin", headers=admin_headers)
    html = response.text
    assert "<header><div class='wrap'>" in html and "<main class='wrap'>" in html
    assert "<a href='/admin' aria-current='page'>Dashboard</a>" in html
    assert "<a href='/admin/settings'>Settings</a>" in html
    assert "max-width: 1440px" in html
    assert html.count("<h1") == 1 and "<h1 class='visually-hidden'>Dashboard</h1>" in html
    assert response.headers["cache-control"] == "no-store"


@pytest.fixture
def rules(monkeypatch):
    """Stand in for the blocklist. Append to the list before requesting the page."""
    stored = []

    async def fake_get_rules(force=False):
        return stored

    monkeypatch.setenv("GHU_STORAGE_ACCOUNT", "account")
    monkeypatch.setattr(blocklist, "get_rules", fake_get_rules)
    return stored


def test_settings_marks_its_own_link(client, admin_headers, rules):
    html = client.get("/admin/settings", headers=admin_headers).text
    assert "<a href='/admin/settings' aria-current='page'>Settings</a>" in html
    assert "<a href='/admin'>Dashboard</a>" in html
    assert "No block rules." in html


def test_settings_escapes_rules(client, admin_headers, rules):
    rules.append({"domain": "<d>", "repo": "a'b", "note": "", "created_by": "<who>"})
    html = client.get("/admin/settings", headers=admin_headers).text
    assert "<td>&lt;d&gt;</td><td>a&#x27;b</td><td>–</td>" in html
    assert "<span class='muted'>&lt;who&gt;</span>" in html
    assert "<input type='hidden' name='repo' value='a&#x27;b'>" in html
    assert "<button class='danger' type='submit'>Remove</button>" in html
    assert "<th class='number'></th>" in html and "<td class='number'><form method='post'" in html


def _contrast(first: str, second: str) -> float:
    """The WCAG contrast ratio of two #rgb or #rrggbb colours."""

    def luminance(colour: str) -> float:
        digits = colour.lstrip("#")
        if len(digits) == 3:
            digits = "".join(d * 2 for d in digits)
        channels = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_field_borders_stand_out_in_both_schemes():
    css = (Path(pages.__file__).parent / "assets" / "admin.css").read_text(encoding="utf-8")
    fields = re.findall(r"--field: (#[0-9a-f]+);", css)
    surfaces = re.findall(r"--surface: (#[0-9a-f]+);", css)
    assert len(fields) == len(surfaces) == 2
    for field, surface in zip(fields, surfaces):
        assert _contrast(field, surface) >= 3
    assert "border: 1px solid var(--field);" in re.search(r"\ninput \{[^}]*\}", css).group()


def test_signed_out_page(client):
    response = client.get("/admin/signed-out")
    html = response.text
    assert "<main class='centre'>" in html
    assert "<h1>You're signed out</h1>" in html
    assert "You're still signed in to Microsoft, so signing back in may not ask for your password." in html
    assert "<a class='button' href='/admin'>Sign in again</a>" in html
    assert "<nav" not in html and response.headers["cache-control"] == "no-store"


def test_forbidden_page(client, admin_headers, monkeypatch):
    monkeypatch.setenv("GHU_ADMINS", "someone@example.com")
    response = client.get("/admin", headers=admin_headers)
    html = response.text
    assert response.status_code == 403 and response.headers["cache-control"] == "no-store"
    assert "<main class='centre'>" in html and "<h1>You don't have access</h1>" in html
    assert "Your account is not permitted." in html and "This signs you out of Microsoft." in html
    assert (
        "<a class='button' href='/.auth/logout?post_logout_redirect_uri=/admin'>Use a different account</a>"
    ) in html
    assert "<nav" not in html and NAME not in html
