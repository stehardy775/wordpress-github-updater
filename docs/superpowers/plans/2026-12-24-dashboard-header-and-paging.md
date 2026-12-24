# Dashboard Header, App-only Sign-out and Paged Requests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the proxy's admin pages a picture menu with an app-only sign-out, and page recent requests 20 at a time.

**Architecture:** Server-rendered HTML in `proxy/app/admin.py`, no JavaScript. A new `proxy/app/photo.py` owns the Graph call and the initials fallback. Paging is done in KQL with `row_number()`.

**Tech Stack:** Python 3.14, FastAPI, httpx, pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-dashboard-header-and-paging-design.md`

## Global Constraints

- UK English; en dashes, never em dashes, in new text.
- Escape every dynamic value in HTML and SVG.
- Never log the access token or place it in HTML.
- `proxy/requirements.txt` and both `main_*.yml` deploy workflows are unchanged.
- The proxy's `/` and `/healthz` responses are unchanged.
- Commits: plain English, no `Co-Authored-By` or "Generated with" lines. No version bump.
- Run Python commands from `proxy/` using `.venv/bin/python`.

## Review Focus

- `?page=` is junk, zero, negative or past the end: show the nearest valid page, never an error (Task 1).
- Several requests share a timestamp: no row is repeated or skipped between pages (Task 1, tie-break ordering).
- A signed-in person who is not in `GHU_ADMINS` needs another account: app-only sign-out would sign the same account straight back in, so the Forbidden page keeps the full Microsoft sign-out (Task 2).
- Browser Back after signing out: admin pages must not reappear from cache (Task 2, `no-store`).
- Graph is slow, down, or returns something that is not an image: initials show and the page is unaffected (Task 3).

---

### Task 1: Paged recent requests, with the proxy's first tests

**Files:**
- Create: `proxy/requirements-dev.txt`, `proxy/pytest.ini`, `proxy/tests/conftest.py`, `proxy/tests/test_dashboard.py`
- Modify: `proxy/app/admin.py` (dashboard route), `.github/workflows/tests.yml`

**Interfaces:**
- Produces: fixtures `client` (`TestClient(app, base_url="https://testserver", follow_redirects=False)`, no identity) and `admin_headers` (`{"X-MS-CLIENT-PRINCIPAL-NAME": "ada.lovelace@example.com"}`). An autouse fixture deletes `GHU_ADMINS`, `LOGS_WORKSPACE_ID` and `GHU_STORAGE_ACCOUNT` from the environment.
- Produces in `admin.py`: `PAGE_SIZE = 20`; `_page_number(raw: str | None, total: int) -> tuple[int, int]` returning `(page, pages)`; `_recent_kql(page: int) -> str`; `_pager(page: int, pages: int) -> str`.

- [ ] **Step 1: Set up pytest.** `requirements-dev.txt` holds `-r requirements.txt` and `pytest==9.*`. `pytest.ini` sets `pythonpath = .` and `testpaths = tests`. Run `.venv/bin/python -m pip install -r requirements-dev.txt`.

- [ ] **Step 2: Write the failing tests**

```python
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

# The next tests set LOGS_WORKSPACE_ID and replace queries.run with an async fake:
# "| count" -> [{"Count": 45}]; "row_number()" -> one row; anything else -> [].
def test_middle_page_links_both_ways(...):      # GET /admin?page=2
    assert "Page 2 of 3" in html
    assert "href='/admin?page=1'" in html and "href='/admin?page=3'" in html

def test_first_page_has_no_previous(...):       # GET /admin
    assert "Page 1 of 3" in html and "Previous" not in html and "Next" in html

def test_last_page_has_no_next(...):            # GET /admin?page=3
    assert "Previous" in html and "Next" not in html

def test_raw_page_never_reaches_kql(...):       # GET /admin?page=1|drop
    assert response.status_code == 200
    assert all("drop" not in q for q in seen_queries)

def test_failed_query_shows_message(...):       # fake returns None for everything
    assert response.status_code == 200 and "Could not query Log Analytics" in html
```

- [ ] **Step 3: Run `.venv/bin/python -m pytest`.** Expected: FAIL, `_page_number` not defined.

- [ ] **Step 4: Implement.** Run `GhuRequests_CL | count` and the two summary queries together with `asyncio.gather`, then the page query (it needs the total to clamp). Either the count or the page query returning `None` shows the existing error message. The card title is `Recent requests (7d)`, matching its neighbours. `_pager` returns `""` when there is one page.

- [ ] **Step 5: Run `.venv/bin/python -m pytest`.** Expected: all pass.

- [ ] **Step 6: Add a `pytest` job** to `tests.yml`, named `pytest (Python 3.14)`: checkout, `actions/setup-python@v6` with `3.14`, `pip install -r requirements-dev.txt`, `python -m pytest`, with `working-directory: proxy`. Update the file's header comment.

- [ ] **Step 7: Commit** as "Page the dashboard's recent requests 20 at a time and add proxy tests".

### Task 2: Header menu and app-only sign-out

**Files:**
- Modify: `proxy/app/admin.py`
- Test: `proxy/tests/test_signout.py`

**Interfaces:**
- Consumes: `client`, `admin_headers`.
- Produces: `_html(title: str, body: str, principal: str | None, status_code: int = 200) -> HTMLResponse`, which wraps `_page`, sets `Cache-Control: no-store`, and is used by every admin HTML page. `_menu(principal: str) -> str` returns the `<details class='menu'>` block; Task 3 puts the picture in its `<summary>`.

- [ ] **Step 1: Write the failing tests**

```python
def test_signout_expires_every_session_cookie(client):
    r = client.post("/admin/signout", headers={
        "Origin": "https://testserver",
        "Cookie": "AppServiceAuthSession=a; AppServiceAuthSession1=b; other=c"})
    assert r.status_code == 303 and r.headers["location"] == "/admin/signed-out"
    cookies = r.headers.get_list("set-cookie")
    assert {c.split("=")[0] for c in cookies} == {"AppServiceAuthSession", "AppServiceAuthSession1"}
    assert all("Max-Age=0" in c and "Path=/" in c for c in cookies)

def test_signout_rejects_other_origins(client):     # Origin: https://evil.example
    assert r.status_code == 400 and "set-cookie" not in r.headers

def test_signed_out_page_needs_no_login(client):    # GET /admin/signed-out, no identity
    assert r.status_code == 200
    assert "You're signed out" in r.text and "href='/admin'" in r.text and "Sign in again" in r.text
    assert "<details" not in r.text and "/admin/settings" not in r.text

def test_header_menu(client, admin_headers):        # GET /admin
    assert "<details class='menu'>" in r.text and "ada.lovelace@example.com" in r.text
    assert "action='/admin/signout'" in r.text and "/.auth/logout" not in r.text
    assert r.headers["cache-control"] == "no-store"

def test_principal_is_escaped(client):              # principal "<b>x</b>"
    assert "<b>x</b>" not in r.text

def test_forbidden_page_offers_another_account(client, admin_headers, monkeypatch):
    # GHU_ADMINS=someone@example.com, GET /admin
    assert r.status_code == 403
    assert "href='/.auth/logout?post_logout_redirect_uri=/admin'" in r.text
```

- [ ] **Step 2: Run `.venv/bin/python -m pytest tests/test_signout.py`.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - `POST /admin/signout` checks `_same_origin` but not `_guard`, so an expired session can still sign out. It always expires `AppServiceAuthSession`, plus any request cookie starting with that name, with `path="/"`, `secure=True`, `httponly=True`.
  - `GET /admin/signed-out` is unguarded. Copy: "You're signed out" / "You've signed out of GitHubUpdater. You're still signed in to Microsoft." / "Sign in again".
  - `_page` shows the nav and menu only when `principal` is set.
  - Forbidden copy: "Your account is not permitted." with the link "Use a different account" and the note "This signs you out of Microsoft."
  - The menu is keyboard operable (native `<details>`), its `<summary>` has `aria-label='Account menu'`, and the panel is right-aligned, above page content and styled for light and dark.

- [ ] **Step 4: Run `.venv/bin/python -m pytest`.** Expected: all pass.

- [ ] **Step 5: Commit** as "Move sign out into a header menu and only sign out of this app".

### Task 3: Profile picture, docs and changelog

**Files:**
- Create: `proxy/app/photo.py`, `proxy/tests/test_photo.py`
- Modify: `proxy/app/admin.py`, `proxy/README.md`, `CLAUDE.md`, `CHANGELOG.md`

**Interfaces:**
- Consumes: `_menu(principal)`, `client`, `admin_headers`.
- Produces in `photo.py`: `initials(principal: str) -> str`; `initials_svg(principal: str) -> str`; `version(principal: str) -> str` (first 12 hex characters of the SHA-256 of the lower-cased name); `async fetch(token: str) -> tuple[bytes, str] | None` (body, content type); `_client() -> httpx.AsyncClient` (5 second timeout), which tests replace with one using `httpx.MockTransport`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("name,expected", [
    ("ada.lovelace@example.com", "AL"), ("ada@example.com", "A"),
    ("Ada Lovelace", "AL"), ("ada.b.lovelace@example.com", "AL"), ("@", "?"),
])
def test_initials(name, expected): assert photo.initials(name) == expected

# Requests below are GET /admin/photo with admin_headers; the token header is
# X-MS-TOKEN-AAD-ACCESS-TOKEN: tok
def test_photo_served(...):            # Graph: 200 image/jpeg b"jpg"
    assert r.content == b"jpg" and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "private, max-age=86400"
    assert str(graph_request.url) == "https://graph.microsoft.com/v1.0/me/photos/96x96/$value"
    assert graph_request.headers["authorization"] == "Bearer tok"

# parametrised: no token header; Graph 401; 404; 500; httpx.ConnectTimeout;
# 200 text/html; 200 image/svg+xml; 200 image/jpeg with an empty body
def test_falls_back_to_initials(...):
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert ">AL<" in r.text and r.headers["cache-control"] == "private, max-age=300"

def test_photo_requires_login(client):  # no identity
    assert r.status_code == 302

def test_token_is_not_logged(...):      # Graph raises; caplog at DEBUG
    assert "tok-secret" not in caplog.text

def test_header_uses_versioned_photo(client, admin_headers):  # GET /admin
    assert f"src='/admin/photo?v={photo.version('ada.lovelace@example.com')}'" in r.text
```

- [ ] **Step 2: Run `.venv/bin/python -m pytest tests/test_photo.py`.** Expected: FAIL.

- [ ] **Step 3: Implement.** Accept only `image/jpeg`, `image/png`, `image/gif` and `image/webp`. Every `/admin/photo` response also sends `X-Content-Type-Options: nosniff`. The header `<img>` is a 32px circle with `alt=''`, as the summary already has a label.

- [ ] **Step 4: Run `.venv/bin/python -m pytest`.** Expected: all pass.

- [ ] **Step 5: Update the docs.**
  - `proxy/README.md`: file table (`app/photo.py`), Admin UI, Endpoints, running the tests, and an optional "Show profile pictures" part of the Easy Auth step. That part covers: a client secret on the provider, token store on, delegated Microsoft Graph `User.Read`, and `loginParameters` set to `["response_type=code id_token", "scope=openid offline_access profile email https://graph.microsoft.com/User.Read"]` using the GET then PUT `az rest` commands on `config/authsettingsv2` from Microsoft's "access Microsoft Graph as the user" tutorial. Link the tutorial, and tell people to delete the downloaded `authsettings.json` and to sign out and in again afterwards.
  - `CLAUDE.md`: `tests.yml` now also runs the proxy's pytest suite; how to run it; `requirements-dev.txt` is not deployed to production.
  - `CHANGELOG.md`: use the `dowo:changelog` skill, under `[Unreleased]`.

- [ ] **Step 6: Run `composer test` and `.venv/bin/python -m pytest`.** Expected: both pass.

- [ ] **Step 7: Look at it.** Run the app locally with the identity header supplied, and check the closed and open menu in light and dark, at desktop and 400px widths.

- [ ] **Step 8: Commit** as "Show the signed-in person's picture in the dashboard header".

## After deployment (needs the live apps)

- [ ] Sign out of the dashboard: `/admin` asks for sign-in again (it may complete without a password) and Outlook or another Microsoft tab stays signed in. If it does not, check the session cookie's name in the browser.
- [ ] Apply the Azure picture settings to both apps, sign in again, and check the photo appears.
- [ ] Page through recent requests against real data.
