"""
The HTML of the admin pages. Every dynamic value is escaped here or by the
caller. The stylesheet and script live in assets/ and are inlined, so no static
route is needed.
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.responses import HTMLResponse

from . import photo

_ASSETS = Path(__file__).parent / "assets"
_CSS = (_ASSETS / "admin.css").read_text(encoding="utf-8")
_JS = (_ASSETS / "admin.js").read_text(encoding="utf-8")
_UK = ZoneInfo("Europe/London")
# Spelt out, because strftime's month names follow the server's locale.
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_REQUESTS = {"release": "Update check", "contents": "File lookup", "download": "Download"}
_EMPTY = "–"


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def text(value) -> str:
    """The value escaped, or a dash when there is none."""
    return _EMPTY if value is None or value == "" else escape(str(value))


def format_time(value) -> str:
    """UK time, such as "24 Dec 2026, 09:39". Anything that isn't a time is shown as it is."""
    moment = value
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return text(value)
    if not isinstance(moment, datetime):
        return text(value)
    # Log Analytics works in UTC, so a time without a zone is taken to be UTC.
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(_UK)
    return f"{local.day} {_MONTHS[local.month - 1]} {local.year}, {local:%H:%M}"


def request_label(action) -> str:
    return _REQUESTS.get(action) or text(action)


def status_badge(status) -> str:
    """Red for 400 and above, otherwise green."""
    try:
        code = int(status)
    except (TypeError, ValueError):
        return text(status)
    return f"<span class='status {'bad' if code >= 400 else 'ok'}'>{code}</span>"


# ---------------------------------------------------------------------------
# Parts of a page
# ---------------------------------------------------------------------------

def card(title: str, inner: str, note: str = "", element_id: str = "") -> str:
    aside = f"<span class='muted small'>{escape(note)}</span>" if note else ""
    identity = f" id='{escape(element_id)}'" if element_id else ""
    return (
        f"<section class='card'{identity}><div class='head'><h2>{escape(title)}</h2>{aside}</div>"
        f"{inner}</section>"
    )


def table(headings: list[str], rows: list[list[str]], numeric: set[int] = frozenset()) -> str:
    """Cells are HTML, so they must already be escaped. `numeric` columns are right-aligned."""

    def cells(tag: str, values: list[str]) -> str:
        aligned = " class='number'"
        return "".join(
            f"<{tag}{aligned if i in numeric else ''}>{value}</{tag}>" for i, value in enumerate(values)
        )

    head = cells("th", [escape(heading) for heading in headings])
    body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
    if not rows:
        body = f"<tr><td colspan='{len(headings)}' class='muted'>No data.</td></tr>"
    return f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def menu(principal: str) -> str:
    """The account dropdown. A native <details>, so it works from the keyboard without JavaScript."""
    name = escape(principal)
    picture = f"/admin/photo?v={photo.version(principal)}"
    return (
        "<details class='menu'><summary aria-label='Account menu'>"
        f"<img class='avatar' src='{picture}' alt='' width='36' height='36'></summary>"
        f"<div class='panel'><span class='muted'>{name}</span>"
        "<form method='post' action='/admin/signout'><button type='submit'>Sign out</button></form>"
        "</div></details>"
    )


def script() -> str:
    """Pages the recent requests in place; only the dashboard needs it."""
    return f"<script>{_JS}</script>"


# ---------------------------------------------------------------------------
# Whole pages
# ---------------------------------------------------------------------------

def html_page(title: str, body: str, principal: str | None, active: str = "") -> HTMLResponse:
    """An admin page. The navigation and account menu appear only for a permitted user."""

    def link(key: str, href: str, label: str) -> str:
        current = " aria-current='page'" if key == active else ""
        return f"<a href='{href}'{current}>{label}</a>"

    account = ""
    if principal:
        account = (
            "<nav class='main'>"
            + link("dashboard", "/admin", "Dashboard")
            + link("settings", "/admin/settings", "Settings")
            + "</nav>"
            + menu(principal)
        )
    return _document(
        title,
        f"<header><div class='wrap'><span class='name'>GitHubUpdater</span>{account}</div></header>"
        f"<main class='wrap'><h1 class='visually-hidden'>{escape(title)}</h1>{body}</main>",
    )


def centred_page(title: str, heading: str, body: str, status_code: int = 200) -> HTMLResponse:
    """A single card in the middle of the screen, for people who aren't signed in or permitted."""
    return _document(
        title,
        "<main class='centre'><section class='out'><span class='name'>GitHubUpdater</span>"
        f"<h1>{escape(heading, quote=False)}</h1>{body}</section></main>",
        status_code,
    )


def _document(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    """Never cached, so a page can't be shown again after signing out."""
    return HTMLResponse(
        "<!doctype html><html lang='en-GB'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{escape(title)} · GitHubUpdater proxy</title><style>{_CSS}</style></head>"
        f"<body>{body}</body></html>",
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )
