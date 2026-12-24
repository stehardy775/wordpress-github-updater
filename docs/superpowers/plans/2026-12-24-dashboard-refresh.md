# Dashboard Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the proxy's admin pages and page recent requests without reloading, with numbered page buttons.

**Architecture:** Rendering moves out of `admin.py` into `pages.py`, with the CSS and JavaScript in real files that are read at import and inlined, so no static route is needed. Paging swaps a server-rendered fragment over working links.

**Tech Stack:** Python 3.14, FastAPI, plain CSS and JavaScript, pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-dashboard-refresh-design.md`

## Global Constraints

- UK English; en dashes, never em dashes, in new text.
- Escape every dynamic value in HTML.
- `/` and `/healthz` responses and both `main_*.yml` workflows are unchanged.
- No DOWO branding, no web fonts, no third-party JavaScript or CSS.
- Existing behaviour stays: `no-store`, the admin guard, same-origin checks, app-only sign-out, the picture menu.
- Commits: plain English, no `Co-Authored-By` or "Generated with" lines. No version bump.

## Review Focus

- The session expires, then a page button is clicked: the person reaches sign-in, not a broken table (Task 2).
- Two buttons are clicked quickly: the last one wins (Task 2).
- Back and Forward after paging show the matching page (Task 2).
- `TimeGenerated` arrives as a `datetime` or as text, or is missing: the row still renders (Task 1).
- Summer dates show in BST (Task 1).

---

### Task 1: New look, clearer tables and the centred pages

**Files:**
- Create: `proxy/app/pages.py`, `proxy/app/assets/admin.css`, `proxy/tests/test_pages.py`
- Modify: `proxy/app/admin.py`, `proxy/requirements.txt` (`tzdata==2026.*`), existing tests

**Interfaces:**
- Produces in `pages.py`: `html_page(title: str, body: str, principal: str | None, active: str = "") -> HTMLResponse` (`active` is `"dashboard"` or `"settings"`, giving that link `aria-current='page'`); `centred_page(title: str, heading: str, body: str, status_code: int = 200) -> HTMLResponse`; `card(title: str, inner: str, note: str = "") -> str`; `table(headings: list[str], rows: list[list[str]], numeric: set[int] = frozenset()) -> str`, which takes **already escaped** cell HTML; `menu(principal: str) -> str`; `format_time(value) -> str`; `request_label(action) -> str`; `status_badge(status) -> str`; `text(value) -> str` (escaped, or `–` when empty).
- `admin.py` keeps routes, guards, KQL and paging; the old `_table`, `_card`, `_menu`, `_html`, `_page` go.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("value,expected", [
    (datetime(2026, 12, 24, 9, 39, 5, tzinfo=timezone.utc), "24 Dec 2026, 09:39"),
    ("2026-12-24T09:39:05Z", "24 Dec 2026, 09:39"),
    (datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc), "2 Jul 2026, 00:30"),
    (None, "–"), ("not a <time>", "not a &lt;time&gt;"),
])
def test_format_time(value, expected): assert pages.format_time(value) == expected

@pytest.mark.parametrize("action,label", [
    ("release", "Update check"), ("contents", "File lookup"),
    ("download", "Download"), ("<x>", "&lt;x&gt;"), (None, "–")])
def test_request_label(action, label): assert pages.request_label(action) == label

def test_status_badge():
    assert pages.status_badge(200) == "<span class='status ok'>200</span>"
    assert pages.status_badge(403) == "<span class='status bad'>403</span>"
    assert pages.status_badge(None) == "–"

def test_dashboard_uses_clear_headings(...):    # GET /admin with stub rows
    for heading in ("Time", "Site", "Repository", "Request", "Version", "Status"):
        assert f">{heading}</th>" in html
    assert "TimeGenerated" not in html and "SiteDomain" not in html

def test_logged_values_are_escaped(...):        # stub row Repo="<script>x</script>"
    assert "<script>x" not in html

def test_header_and_page_share_the_container(...):  # GET /admin
    assert "<header><div class='wrap'>" in html and "<main class='wrap'>" in html
    assert "<a href='/admin' aria-current='page'>Dashboard</a>" in html

def test_signed_out_page(...):
    assert "<h1>You're signed out</h1>" in html
    assert "You're still signed in to Microsoft, so signing back in may not ask for your password." in html
    assert "<a class='button' href='/admin'>Sign in again</a>" in html
```

The Forbidden page uses `centred_page` with heading "You don't have access", the text "Your account is not permitted." and "This signs you out of Microsoft.", and the button "Use a different account" with its existing link. It stays 403.

- [ ] **Step 2: Run pytest.** Expected: the new tests fail.
- [ ] **Step 3: Implement.** Take colours, spacing and structure from the approved mock-up. Titles are "Top repositories", "Top sites" and "Recent requests", each with the note "Last 7 days". Settings gets the same cards, form fields and buttons. Styles cover visible keyboard focus and `prefers-reduced-motion`. Update existing tests only where the approved wording or markup changed.
- [ ] **Step 4: Run pytest.** Expected: all pass, no warnings.
- [ ] **Step 5: Commit** as "Refresh the look of the admin pages and make the tables easier to read".

### Task 2: Page buttons and paging without a reload

**Files:**
- Create: `proxy/app/assets/admin.js`
- Modify: `proxy/app/admin.py`, `proxy/app/pages.py`, `proxy/app/assets/admin.css`, `proxy/tests/test_dashboard.py`, `proxy/README.md`, `CHANGELOG.md`

**Interfaces:**
- Consumes: Task 1's `pages.py`.
- Produces in `admin.py`: `_page_numbers(page: int, pages: int) -> list[int | None]` (`None` is a gap); `async _recent_card(raw_page: str | None) -> str | None` (`None` when a query fails), used by both routes; `GET /admin/requests`.
- The card is `<section class='card' id='requests'>`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("page,pages,expected", [
    (1, 1, [1]), (1, 3, [1, 2, 3]), (1, 14, [1, 2, None, 14]),
    (3, 14, [1, 2, 3, 4, None, 14]), (4, 14, [1, 2, 3, 4, 5, None, 14]),
    (5, 14, [1, None, 4, 5, 6, None, 14]), (14, 14, [1, None, 13, 14]),
])
def test_page_numbers(page, pages, expected):
    assert admin._page_numbers(page, pages) == expected

def test_pager(...):                         # GET /admin?page=2, 45 requests
    assert "Showing 21–40 of 45" in html
    assert "<span class='current' aria-current='page' tabindex='-1'>2</span>" in html
    for n in (1, 3): assert f"href='/admin?page={n}'" in html

def test_ends_are_not_links(...):            # page 1, then page 3
    assert "<span class='disabled'>Previous</span>" in first
    assert "<span class='disabled'>Next</span>" in last and "Showing 41–45 of 45" in last

def test_fragment_is_only_the_card(...):     # GET /admin/requests?page=2
    assert r.status_code == 200 and r.text.startswith("<section class='card' id='requests'>")
    assert "<html" not in r.text and r.headers["cache-control"] == "no-store"
    assert not any("summarize" in q for q in seen_queries)

def test_fragment_needs_login(client): ...   # 302
def test_fragment_reports_failure(...): ...  # a query fails -> 502
def test_fragment_when_unconfigured(...): ...  # 502
```

- [ ] **Step 2: Run pytest.** Expected: the new tests fail.
- [ ] **Step 3: Implement the routes and pager.** The pager is hidden for one page; "Showing …" is shown whenever there are rows.
- [ ] **Step 4: Write `admin.js`,** inlined on the dashboard only. Delegate clicks on `#requests .pager a`; ignore modified and non-primary clicks. Fetch `/admin/requests` plus the link's query string with `redirect: "manual"` and an `AbortController`; mark the card `aria-busy='true'` (dimmed in CSS). When `response.ok`, replace the card, `history.pushState` the link's address, and focus the current page number without scrolling. Otherwise, and on any error except an abort by a newer click, `location.assign` the link's address. On `popstate`, load the address's page the same way without pushing.
- [ ] **Step 5: Run pytest.** Expected: all pass, no warnings.
- [ ] **Step 6: Update docs.** README: file table, Admin UI and Endpoints. `CHANGELOG.md` through `dowo:changelog`, under `[Unreleased]`, covering both tasks and merging with the entry already there about paging.
- [ ] **Step 7: Run `composer test` and pytest.** Expected: both pass.
- [ ] **Step 8: Commit** as "Page recent requests without reloading and add page buttons".

### Controller checks before the pull request

- [ ] In a real browser with sample data: click through pages, Back and Forward, two quick clicks, an expired session, and a failed query.
- [ ] Look at the dashboard, Settings, signed-out and not-permitted pages in light and dark, at desktop and phone widths.
