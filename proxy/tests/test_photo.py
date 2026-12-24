"""The signed-in person's picture, fetched from Microsoft Graph with their own token."""

import logging

import httpx
import pytest

from app import photo

NAME = "ada.lovelace@example.com"


@pytest.fixture
def graph(monkeypatch):
    """Stands in for Microsoft Graph: set `reply`, then inspect `requests`."""

    class Graph:
        reply = staticmethod(
            lambda request: httpx.Response(200, content=b"jpg", headers={"Content-Type": "image/jpeg"})
        )

        def handle(self, request):
            self.requests.append(request)
            return self.reply(request)

    fake = Graph()
    fake.requests = []
    monkeypatch.setattr(photo, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)))
    return fake


@pytest.fixture
def token_headers(admin_headers):
    return {**admin_headers, "X-MS-TOKEN-AAD-ACCESS-TOKEN": "tok"}


@pytest.mark.parametrize("name,expected", [
    ("ada.lovelace@example.com", "AL"), ("ada@example.com", "A"),
    ("Ada Lovelace", "AL"), ("ada.b.lovelace@example.com", "AL"), ("@", "?"),
])
def test_initials(name, expected):
    assert photo.initials(name) == expected


def test_version_ignores_case_and_differs_between_people():
    assert photo.version("Ada@Example.com") == photo.version("ada@example.com")
    assert photo.version("ada@example.com") != photo.version("bob@example.com")
    assert len(photo.version(NAME)) == 12


def test_initials_svg_is_escaped(monkeypatch):
    monkeypatch.setattr(photo, "initials", lambda principal: "<&")
    assert ">&lt;&amp;<" in photo.initials_svg(NAME)


def test_client_times_out_after_five_seconds():
    assert photo._client().timeout == httpx.Timeout(5.0)


@pytest.mark.parametrize("content_type", ["image/jpeg", "image/png", "image/gif", "image/webp"])
def test_photo_served(client, graph, token_headers, content_type):
    graph.reply = lambda request: httpx.Response(200, content=b"jpg", headers={"Content-Type": content_type})
    r = client.get("/admin/photo", headers=token_headers)
    assert r.content == b"jpg" and r.headers["content-type"] == content_type
    assert r.headers["cache-control"] == "private, max-age=86400"
    assert r.headers["x-content-type-options"] == "nosniff"
    [graph_request] = graph.requests
    assert str(graph_request.url) == "https://graph.microsoft.com/v1.0/me/photos/96x96/$value"
    assert graph_request.headers["authorization"] == "Bearer tok"


def _assert_initials(r):
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert ">AL<" in r.text and r.headers["cache-control"] == "private, max-age=300"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_no_token_gives_initials_without_calling_graph(client, graph, admin_headers):
    _assert_initials(client.get("/admin/photo", headers=admin_headers))
    assert graph.requests == []


def _timeout(request):
    raise httpx.ConnectTimeout("timed out", request=request)


def _image(content_type, content=b"x", status=200):
    return lambda request: httpx.Response(status, content=content, headers={"Content-Type": content_type})


@pytest.mark.parametrize("reply", [
    _image("application/json", status=401),
    _image("application/json", status=404),
    _image("image/jpeg", status=500),
    _timeout,
    _image("text/html"),
    _image("image/svg+xml"),
    _image("image/jpeg", content=b""),
], ids=["401", "404", "500", "timeout", "html", "svg", "empty"])
def test_falls_back_to_initials(client, graph, token_headers, reply):
    graph.reply = reply
    _assert_initials(client.get("/admin/photo", headers=token_headers))
    assert len(graph.requests) == 1


def test_photo_requires_login(client, graph):
    r = client.get("/admin/photo")
    assert r.status_code == 302 and r.headers["x-content-type-options"] == "nosniff"
    assert graph.requests == []


def test_photo_refuses_other_accounts(client, graph, token_headers, monkeypatch):
    monkeypatch.setenv("GHU_ADMINS", "someone@example.com")
    r = client.get("/admin/photo", headers=token_headers)
    assert r.status_code == 403 and r.headers["x-content-type-options"] == "nosniff"
    assert graph.requests == []


@pytest.mark.parametrize("status", [401, 403, 500])
def test_graph_refusal_logs_the_status_only(client, graph, admin_headers, caplog, status):
    graph.reply = lambda request: httpx.Response(status, content=b"body-secret")
    client.get("/admin/photo", headers={**admin_headers, "X-MS-TOKEN-AAD-ACCESS-TOKEN": "tok-secret"})
    [record] = [r for r in caplog.records if r.getMessage().startswith("ghu photo")]
    assert record.levelno == logging.WARNING and record.getMessage() == f"ghu photo: Graph returned {status}"
    assert "tok-secret" not in caplog.text and "body-secret" not in caplog.text


@pytest.mark.parametrize("status", [200, 404])
def test_a_photo_or_no_photo_logs_nothing(client, graph, token_headers, caplog, status):
    graph.reply = _image("image/jpeg", status=status)
    client.get("/admin/photo", headers=token_headers)
    assert "ghu photo" not in caplog.text


def test_token_is_not_logged(client, graph, admin_headers, caplog):
    def fail(request):
        # An error message that happens to carry the token must not reach the log either.
        raise httpx.ConnectError(f"failed: {request.headers['authorization']}", request=request)

    graph.reply = fail
    caplog.set_level(logging.DEBUG)
    r = client.get("/admin/photo", headers={**admin_headers, "X-MS-TOKEN-AAD-ACCESS-TOKEN": "tok-secret"})
    assert "ghu photo: ConnectError" in caplog.text
    assert "tok-secret" not in caplog.text and "tok-secret" not in r.text


def test_header_uses_versioned_photo(client, admin_headers):
    r = client.get("/admin", headers={**admin_headers, "X-MS-TOKEN-AAD-ACCESS-TOKEN": "tok-secret"})
    assert (
        "<summary aria-label='Account menu'><img class='avatar' "
        f"src='/admin/photo?v={photo.version(NAME)}' alt='' width='36' height='36'></summary>"
    ) in r.text
    assert "tok-secret" not in r.text
