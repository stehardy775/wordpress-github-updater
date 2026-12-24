"""
The signed-in person's picture for the admin header. It is read from Microsoft
Graph with their own access token (supplied by Easy Auth), with their initials
as the fallback. The token is never logged or sent to the browser.
"""

from __future__ import annotations

import hashlib
import logging
import re
from html import escape

import httpx

PHOTO_URL = "https://graph.microsoft.com/v1.0/me/photos/96x96/$value"
# SVG is deliberately absent: it can carry script.
IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def initials(principal: str) -> str:
    """First and last initials from a name or email address, or "?" if there are none."""
    words = re.split(r"[\s._-]+", principal.split("@")[0])
    letters = [match.group() for word in words if (match := re.search(r"[^\W_]", word))]
    if not letters:
        return "?"
    return "".join(letters[:1] + letters[1:][-1:]).upper()


def initials_svg(principal: str) -> str:
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 96 96'>"
        "<rect width='96' height='96' fill='#2b6cb0'/>"
        "<text x='48' y='48' dy='.35em' text-anchor='middle' fill='#fff' "
        f"font-family='system-ui,sans-serif' font-size='38' font-weight='600'>{escape(initials(principal))}</text>"
        "</svg>"
    )


def version(principal: str) -> str:
    """Goes in the image URL, so that people sharing a browser don't see each other's cached picture."""
    return hashlib.sha256(principal.lower().encode()).hexdigest()[:12]


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=5.0)


async def fetch(token: str) -> tuple[bytes, str] | None:
    """Returns (body, content type), or None when there is no usable photo."""
    try:
        async with _client() as client:
            response = await client.get(PHOTO_URL, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        # The class name only: the message could quote the request.
        logging.warning("ghu photo: %s", type(exc).__name__)
        return None

    # 404 just means they have no photo. Anything else (an expired token, say) is worth knowing.
    if response.status_code not in (200, 404):
        logging.warning("ghu photo: Graph returned %s", response.status_code)

    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if response.status_code != 200 or content_type not in IMAGE_TYPES or not response.content:
        return None
    return response.content, content_type
