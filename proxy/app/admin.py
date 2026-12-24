"""
Admin UI (humans), mounted under /admin and protected by App Service Easy Auth
(Entra). See security.require_admin for the auth model.

  GET  /admin                   dashboard — recent requests + summaries from Log Analytics
  GET  /admin/requests          the recent requests card alone, for paging in place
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

from . import blocklist, pages, photo, queries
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
            "<p class='muted'>Your account is not permitted.</p>"
            "<a class='button' href='/.auth/logout?post_logout_redirect_uri=/admin'>Use a different account</a>"
            "<p class='muted small after'>This signs you out of Microsoft.</p>"
        )
        return None, pages.centred_page("Forbidden", "You don't have access", body, status_code=403)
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


def _page_numbers(page: int, pages: int) -> list[int | None]:
    """The pages to offer: the first, the last and those next to this one. None stands for a
    gap of two or more pages; a single missing page is just listed."""
    wanted = sorted(n for n in {1, page - 1, page, page + 1, pages} if 1 <= n <= pages)
    numbers: list[int | None] = []
    previous = 0
    for n in wanted:
        if n - previous == 2:
            numbers.append(n - 1)
        elif n - previous > 2:
            numbers.append(None)
        numbers.append(n)
        previous = n
    return numbers


async def _recent_card(raw_page: str | None) -> str | None:
    """The card of recent requests, or None when Log Analytics couldn't be queried."""
    # The total comes first, so that the requested page can be clamped to it.
    count = await queries.run("GhuRequests_CL | count")
    # A successful count always has a row, so an empty list means the query failed too.
    if not count:
        return None
    total = count[0]["Count"]
    page, page_count = _page_number(raw_page, total)
    rows = await queries.run(_recent_kql(page))
    # The page is clamped to the total, so no rows despite requests means something is wrong.
    if rows is None or (total and not rows):
        return None
    return _recent_requests(rows, page, page_count, total)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/admin", response_class=HTMLResponse)
async def dashboard(request: Request) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop

    def page_of(body: str) -> HTMLResponse:
        return pages.html_page("Dashboard", body, principal, active="dashboard")

    if not queries.is_configured():
        return page_of("<p class='muted'>Log Analytics is not configured (set <code>LOGS_WORKSPACE_ID</code>).</p>")

    recent, by_repo, by_domain = await asyncio.gather(
        _recent_card(request.query_params.get("page")),
        queries.run(
            "GhuRequests_CL | summarize Requests=count(), Sites=dcount(SiteDomain) by Repo "
            "| order by Requests desc | take 20"
        ),
        queries.run(
            "GhuRequests_CL | summarize Requests=count() by SiteDomain "
            "| order by Requests desc | take 20"
        ),
    )

    if recent is None:
        return page_of("<p class='muted'>Could not query Log Analytics (check the managed identity's role and that data has been ingested).</p>")

    return page_of(
        "<div class='grid'>"
        + _top_repositories(by_repo)
        + _top_sites(by_domain)
        + "</div>"
        + recent
        + pages.script()
    )


@router.get("/admin/requests", response_class=HTMLResponse)
async def recent_requests(request: Request) -> Response:
    """The recent requests card on its own, without running the summary queries."""
    _, stop = _guard(request)
    if stop is not None:
        return stop

    recent = await _recent_card(request.query_params.get("page")) if queries.is_configured() else None
    # Any failure status sends the script to the full page, which explains what is wrong.
    status = 502 if recent is None else 200
    return HTMLResponse(recent or "", status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/admin/settings", response_class=HTMLResponse)
async def settings(request: Request) -> Response:
    principal, stop = _guard(request)
    if stop is not None:
        return stop

    def page_of(body: str) -> HTMLResponse:
        return pages.html_page("Settings", body, principal, active="settings")

    if not blocklist.is_configured():
        return page_of("<p class='muted'>Blocklist storage is not configured (set <code>GHU_STORAGE_ACCOUNT</code>).</p>")

    rules = await blocklist.get_rules(force=True)
    return page_of(_add_rule_card() + _rules_card(rules))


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
        "<p class='muted'>You're still signed in to Microsoft, so signing back in may not ask for your password.</p>"
        "<a class='button' href='/admin'>Sign in again</a>"
    )
    return pages.centred_page("Signed out", "You're signed out", body)


# ---------------------------------------------------------------------------
# Rendering (all dynamic values escaped)
# ---------------------------------------------------------------------------

_PERIOD = "Last 7 days"


def _top_repositories(rows: list[dict] | None) -> str:
    cells = [[pages.text(r.get(c)) for c in ("Repo", "Requests", "Sites")] for r in rows or []]
    return pages.card(
        "Top repositories", pages.table(["Repository", "Requests", "Sites"], cells, numeric={1, 2}), _PERIOD
    )


def _top_sites(rows: list[dict] | None) -> str:
    cells = [[pages.text(r.get(c)) for c in ("SiteDomain", "Requests")] for r in rows or []]
    return pages.card("Top sites", pages.table(["Site", "Requests"], cells, numeric={1}), _PERIOD)


def _recent_requests(rows: list[dict], page: int, page_count: int, total: int) -> str:
    cells = [
        [
            pages.format_time(r.get("TimeGenerated")),
            pages.text(r.get("SiteDomain")),
            pages.text(r.get("Repo")),
            pages.request_label(r.get("Action")),
            pages.text(r.get("Tag")),
            pages.status_badge(r.get("Status")),
        ]
        for r in rows
    ]
    table = pages.table(["Time", "Site", "Repository", "Request", "Version", "Status"], cells)
    foot = _foot(page, page_count, total) if rows else ""
    return pages.card("Recent requests", table + foot, _PERIOD, element_id="requests")


def _foot(page: int, page_count: int, total: int) -> str:
    first = (page - 1) * PAGE_SIZE + 1
    last = min(page * PAGE_SIZE, total)
    pager = _pager(page, page_count) if page_count > 1 else ""
    return f"<div class='foot'><span class='muted'>Showing {first}–{last} of {total}</span>{pager}</div>"


def _pager(page: int, page_count: int) -> str:
    def link(number: int, label: str) -> str:
        return f"<a href='/admin?page={number}'>{label}</a>"

    def step(number: int, label: str) -> str:
        return link(number, label) if 1 <= number <= page_count else f"<span class='disabled'>{label}</span>"

    def numbered(number: int | None) -> str:
        if number is None:
            return "<span class='gap'>…</span>"
        if number == page:
            # Focusable from the script only, so that focus has somewhere to go after a swap.
            return f"<span class='current' aria-current='page' tabindex='-1'>{number}</span>"
        return link(number, str(number))

    items = [step(page - 1, "Previous"), *map(numbered, _page_numbers(page, page_count)), step(page + 1, "Next")]
    return f"<nav class='pager' aria-label='Pages'>{''.join(items)}</nav>"


def _add_rule_card() -> str:
    return pages.card(
        "Add block rule",
        "<div class='content'><form method='post' action='/admin/settings/add' class='form'>"
        "<label>Domain <input name='domain' placeholder='* (all) or site.example.com'></label>"
        "<label>Repo <input name='repo' placeholder='* (all) or owner/repo'></label>"
        "<label>Note <input name='note' placeholder='optional'></label>"
        "<button type='submit'>Add block</button>"
        "</form>"
        "<p class='muted'>Leave a field as <code>*</code> (or blank) to match all. "
        "A request is blocked when both fields match.</p></div>",
    )


def _rules_card(rules: list[dict]) -> str:
    rows = [
        [
            pages.text(r["domain"]),
            pages.text(r["repo"]),
            pages.text(r.get("note")),
            f"<span class='muted'>{pages.text(r.get('created_by'))}</span>",
            "<form method='post' action='/admin/settings/remove'>"
            f"<input type='hidden' name='domain' value='{escape(r['domain'])}'>"
            f"<input type='hidden' name='repo' value='{escape(r['repo'])}'>"
            "<button class='danger' type='submit'>Remove</button></form>",
        ]
        for r in rules
    ]
    inner = (
        pages.table(["Domain", "Repo", "Note", "Added by", ""], rows, numeric={4})
        if rows
        else "<div class='content'><p class='muted'>No block rules.</p></div>"
    )
    return pages.card("Current blocks", inner)
