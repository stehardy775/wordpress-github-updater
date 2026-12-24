"""
Admin UI (humans), mounted under /admin and protected by App Service Easy Auth
(Entra). See security.require_admin for the auth model.

  GET  /admin                   dashboard — recent requests + summaries from Log Analytics
  GET  /admin/settings          blocklist management
  POST /admin/settings/add      add a block rule
  POST /admin/settings/remove   remove a block rule
  GET  /admin/photo             the signed-in person's picture, or their initials
  POST /admin/signout           sign out of this app only (no login needed)
  GET  /admin/signed-out        confirmation page (no login needed)
"""

from __future__ import annotations

import asyncio
import re
from html import escape

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import blocklist, photo, queries
from .security import require_admin

router = APIRouter()

PAGE_SIZE = 20


# ---------------------------------------------------------------------------
# Auth + CSRF helpers
# ---------------------------------------------------------------------------

def _guard(request: Request):
    """Returns (principal, None) or (None, Response) to short-circuit."""
    name, redirect = require_admin(request)
    if redirect is not None:
        return None, redirect
    if name is None:
        # Signing out of this app alone would sign the same account straight back in.
        body = (
            "<p>Your account is not permitted.</p>"
            "<p><a href='/.auth/logout?post_logout_redirect_uri=/admin'>Use a different account</a></p>"
            "<p class='muted'>This signs you out of Microsoft.</p>"
        )
        return None, _html("Forbidden", body, None, status_code=403)
    return name, None


def _same_origin(request: Request) -> bool:
    host = request.headers.get("host", "")
    origin = request.headers.get("origin")
    if origin:
        return origin.split("://", 1)[-1] == host
    referer = request.headers.get("referer", "")
    return bool(host) and host in referer


# ---------------------------------------------------------------------------
# Paging
# ---------------------------------------------------------------------------

def _page_number(raw: str | None, total: int) -> tuple[int, int]:
    """Returns (page, pages). Anything but a plain number means page 1, as does an absurdly
    long one; any other number that is too high means the last page."""
    pages = max(1, -(-total // PAGE_SIZE))
    # The length cap keeps int() away from absurdly long input.
    page = int(raw) if raw and len(raw) <= 9 and raw.isascii() and raw.isdigit() else 1
    return min(max(page, 1), pages), pages


def _recent_kql(page: int) -> str:
    """One page of requests, newest first. The extra sort columns keep ties in the same order."""
    first = (page - 1) * PAGE_SIZE + 1
    return (
        "GhuRequests_CL | project TimeGenerated, SiteDomain, Repo, Action, Tag, Status "
        "| order by TimeGenerated desc, SiteDomain asc, Repo asc, Action asc, Tag asc, Status asc "
        f"| extend Row=row_number() | where Row between ({first} .. {first + PAGE_SIZE - 1})"
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/admin", response_class=HTMLResponse)
async def dashboard(request: Request) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop

    if not queries.is_configured():
        body = "<p class='muted'>Log Analytics is not configured (set <code>LOGS_WORKSPACE_ID</code>).</p>"
        return _html("Dashboard", body, principal)

    count, by_repo, by_domain = await asyncio.gather(
        queries.run("GhuRequests_CL | count"),
        queries.run(
            "GhuRequests_CL | summarize Requests=count(), Sites=dcount(SiteDomain) by Repo "
            "| order by Requests desc | take 20"
        ),
        queries.run(
            "GhuRequests_CL | summarize Requests=count() by SiteDomain "
            "| order by Requests desc | take 20"
        ),
    )

    # The total comes first, so that the requested page can be clamped to it.
    recent = None
    # A successful count always has a row, so an empty list means the query failed too.
    if count:
        total = count[0]["Count"]
        page, pages = _page_number(request.query_params.get("page"), total)
        recent = await queries.run(_recent_kql(page))
        # The page is clamped to the total, so no rows despite requests means something is wrong.
        if total and not recent:
            recent = None

    if recent is None:
        body = "<p class='muted'>Could not query Log Analytics (check the managed identity's role and that data has been ingested).</p>"
        return _html("Dashboard", body, principal)

    body = (
        "<div class='grid'>"
        + _card("Top repositories (7d)", _table(by_repo, ["Repo", "Requests", "Sites"]))
        + _card("Top domains (7d)", _table(by_domain, ["SiteDomain", "Requests"]))
        + "</div>"
        + _card(
            "Recent requests (7d)",
            _table(recent, ["TimeGenerated", "SiteDomain", "Repo", "Action", "Tag", "Status"]) + _pager(page, pages),
        )
    )
    return _html("Dashboard", body, principal)


@router.get("/admin/settings", response_class=HTMLResponse)
async def settings(request: Request) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop

    if not blocklist.is_configured():
        body = "<p class='muted'>Blocklist storage is not configured (set <code>GHU_STORAGE_ACCOUNT</code>).</p>"
        return _html("Settings", body, principal)

    rules = await blocklist.get_rules(force=True)

    rows = ""
    for r in rules:
        rows += (
            "<tr>"
            f"<td>{escape(r['domain'])}</td>"
            f"<td>{escape(r['repo'])}</td>"
            f"<td>{escape(r.get('note', ''))}</td>"
            f"<td class='muted'>{escape(r.get('created_by', ''))}</td>"
            "<td><form method='post' action='/admin/settings/remove' class='inline'>"
            f"<input type='hidden' name='domain' value='{escape(r['domain'])}'>"
            f"<input type='hidden' name='repo' value='{escape(r['repo'])}'>"
            "<button class='danger' type='submit'>Remove</button></form></td>"
            "</tr>"
        )
    if not rows:
        rows = "<tr><td colspan='5' class='muted'>No block rules.</td></tr>"

    body = (
        _card(
            "Add block rule",
            "<form method='post' action='/admin/settings/add' class='form'>"
            "<label>Domain <input name='domain' placeholder='* (all) or site.example.com'></label>"
            "<label>Repo <input name='repo' placeholder='* (all) or owner/repo'></label>"
            "<label>Note <input name='note' placeholder='optional'></label>"
            "<button type='submit'>Add block</button>"
            "</form>"
            "<p class='muted'>Leave a field as <code>*</code> (or blank) to match all. "
            "A request is blocked when both fields match.</p>",
        )
        + _card(
            "Current blocks",
            "<table><thead><tr><th>Domain</th><th>Repo</th><th>Note</th><th>Added by</th><th></th></tr></thead>"
            f"<tbody>{rows}</tbody></table>",
        )
    )
    return _html("Settings", body, principal)


@router.post("/admin/settings/add")
async def settings_add(
    request: Request,
    domain: str = Form(""),
    repo: str = Form(""),
    note: str = Form(""),
) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop
    if not _same_origin(request):
        return HTMLResponse("Bad origin", status_code=400)

    domain = (domain or "").strip() or "*"
    repo = (repo or "").strip() or "*"
    await blocklist.add_rule(domain, repo, (note or "").strip(), principal or "")
    return RedirectResponse(url="/admin/settings", status_code=303)


@router.post("/admin/settings/remove")
async def settings_remove(
    request: Request,
    domain: str = Form(""),
    repo: str = Form(""),
) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop
    if not _same_origin(request):
        return HTMLResponse("Bad origin", status_code=400)

    await blocklist.remove_rule((domain or "").strip() or "*", (repo or "").strip() or "*")
    return RedirectResponse(url="/admin/settings", status_code=303)


@router.get("/admin/photo")
async def account_photo(request: Request) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        stop.headers["X-Content-Type-Options"] = "nosniff"
        return stop

    token = request.headers.get("x-ms-token-aad-access-token")
    found = await photo.fetch(token) if token else None
    if found:
        content, media_type, max_age = *found, 86400
    else:
        # Cached briefly, so that a real photo appears soon after it can.
        content, media_type, max_age = photo.initials_svg(principal), "image/svg+xml", 300
    return Response(
        content,
        media_type=media_type,
        headers={"Cache-Control": f"private, max-age={max_age}", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/admin/signout")
async def signout(request: Request) -> Response:
    """Ends this app's Easy Auth session, leaving the Microsoft one alone.

    Deliberately unguarded, so that an expired session can still be cleared.
    """
    if not _same_origin(request):
        return HTMLResponse("Bad origin", status_code=400)

    response = RedirectResponse(url="/admin/signed-out", status_code=303)
    # Easy Auth splits a large session across AppServiceAuthSession, AppServiceAuthSession1 and so on.
    session = "AppServiceAuthSession"
    # Other suffixes are ignored: a name that isn't a legal cookie name would make delete_cookie raise.
    chunks = (c for c in request.cookies if re.fullmatch(session + "[A-Za-z0-9]*", c))
    for name in {session, *chunks}:
        response.delete_cookie(name, path="/", secure=True, httponly=True)
    return response


@router.get("/admin/signed-out", response_class=HTMLResponse)
async def signed_out() -> Response:
    body = (
        "<section class='card'><h2 class='title'>You're signed out</h2>"
        "<p>You've signed out of GitHubUpdater. You're still signed in to Microsoft.</p>"
        "<p><a href='/admin'>Sign in again</a></p></section>"
    )
    return _html("Signed out", body, None)


# ---------------------------------------------------------------------------
# Rendering (all dynamic values escaped)
# ---------------------------------------------------------------------------

def _table(rows: list[dict] | None, columns: list[str]) -> str:
    head = "".join(f"<th>{escape(c)}</th>" for c in columns)
    if not rows:
        body = f"<tr><td colspan='{len(columns)}' class='muted'>No data.</td></tr>"
    else:
        body = ""
        for row in rows:
            cells = "".join(f"<td>{escape(str(row.get(c, '') if row.get(c) is not None else ''))}</td>" for c in columns)
            body += f"<tr>{cells}</tr>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _pager(page: int, pages: int) -> str:
    if pages <= 1:
        return ""
    previous = f"<a href='/admin?page={page - 1}'>Previous</a>" if page > 1 else ""
    following = f"<a href='/admin?page={page + 1}'>Next</a>" if page < pages else ""
    return f"<nav class='pager'>{previous}<span class='muted'>Page {page} of {pages}</span>{following}</nav>"


def _card(title: str, inner: str) -> str:
    return f"<section class='card'><h2>{escape(title)}</h2>{inner}</section>"


def _menu(principal: str) -> str:
    """The account dropdown. A native <details>, so it works from the keyboard without JavaScript."""
    name = escape(principal)
    picture = f"/admin/photo?v={photo.version(principal)}"
    return (
        "<details class='menu'><summary aria-label='Account menu'>"
        f"<img class='avatar' src='{picture}' alt='' width='32' height='32'></summary>"
        f"<div class='panel'><span class='muted'>{name}</span>"
        "<form method='post' action='/admin/signout'><button type='submit'>Sign out</button></form>"
        "</div></details>"
    )


def _html(title: str, body: str, principal: str | None, status_code: int = 200) -> HTMLResponse:
    """An admin page. Never cached, so it can't be shown again after signing out."""
    return HTMLResponse(
        _page(title, body, principal), status_code=status_code, headers={"Cache-Control": "no-store"}
    )


def _page(title: str, body: str, principal: str | None) -> str:
    """The page shell. The navigation and account menu appear only for a permitted user."""
    account = (
        "<nav><a href='/admin'>Dashboard</a><a href='/admin/settings'>Settings</a></nav>" + _menu(principal)
        if principal
        else ""
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{escape(title)} · GitHubUpdater proxy</title>"
        "<style>"
        ":root{color-scheme:light dark}"
        "body{font:14px/1.5 Avenir,system-ui,sans-serif;margin:0;background:#f6f7f9;color:#111}"
        "@media(prefers-color-scheme:dark){body{background:#15171a;color:#e7e9ec}.card{background:#1d2024!important;border-color:#2a2e34!important}th{background:#23272d!important}}"
        "header{display:flex;align-items:center;gap:16px;padding:12px 20px;border-bottom:1px solid #d9dde2;background:#fff}"
        "@media(prefers-color-scheme:dark){header{background:#1d2024;border-color:#2a2e34}}"
        "header nav a{margin-right:14px;text-decoration:none;color:inherit;font-weight:600}"
        ".menu{margin-left:auto;position:relative}"
        ".menu summary{display:flex;cursor:pointer;list-style:none;border-radius:50%}.menu summary::-webkit-details-marker{display:none}"
        ".avatar{border-radius:50%;object-fit:cover}"
        ".menu .panel{position:absolute;right:0;top:calc(100% + 8px);z-index:10;display:flex;flex-direction:column;gap:10px;"
        "padding:12px;white-space:nowrap;background:#fff;border:1px solid #d9dde2;border-radius:8px;box-shadow:0 6px 18px rgba(0,0,0,.15)}"
        "@media(prefers-color-scheme:dark){.menu .panel{background:#1d2024;border-color:#2a2e34}}"
        "main{max-width:1100px;margin:0 auto;padding:20px}"
        ".grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:760px){.grid{grid-template-columns:1fr}}"
        ".card{background:#fff;border:1px solid #e3e6ea;border-radius:10px;padding:16px;margin-bottom:16px;overflow-x:auto}"
        "h1{font-size:16px;margin:0}h2{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#667;margin:0 0 10px}"
        "h2.title{font-size:18px;text-transform:none;letter-spacing:normal;color:inherit}"
        "table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #eceef1;white-space:nowrap}"
        "th{background:#f2f4f7;font-size:12px;color:#556}"
        ".pager{display:flex;gap:12px;margin-top:10px}"
        ".muted{color:#889}.form{display:flex;flex-wrap:wrap;gap:12px;align-items:end}.form label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:#667}"
        "input{padding:6px 8px;border:1px solid #c8cdd4;border-radius:6px;background:transparent;color:inherit;min-width:200px}.form button{padding:7px 12px;border:0;border-radius:6px;background:#2b6cb0;color:#fff;font-weight:600;cursor:pointer}"
        "button{padding:7px 12px;border:0;border-radius:6px;background:#2b6cb0;color:#fff;font-weight:600;cursor:pointer}"
        "button.danger{background:#c53030}.inline{display:inline}"
        "</style></head><body>"
        "<header><h1>GitHubUpdater</h1>"
        f"{account}"
        "</header><main>"
        f"{body}"
        "</main></body></html>"
    )
