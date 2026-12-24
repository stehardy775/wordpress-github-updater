"""The header menu, and signing out of this app without signing out of Microsoft."""


def test_signout_expires_every_session_cookie(client):
    r = client.post("/admin/signout", headers={
        "Origin": "https://testserver",
        "Cookie": "AppServiceAuthSession=a; AppServiceAuthSession1=b; other=c"})
    assert r.status_code == 303 and r.headers["location"] == "/admin/signed-out"
    cookies = r.headers.get_list("set-cookie")
    assert sorted(c.split("=")[0] for c in cookies) == ["AppServiceAuthSession", "AppServiceAuthSession1"]
    for cookie in cookies:
        assert "Max-Age=0" in cookie and "Path=/" in cookie
        assert "Secure" in cookie and "HttpOnly" in cookie


def test_signout_expires_the_session_cookie_even_if_none_was_sent(client):
    r = client.post("/admin/signout", headers={"Origin": "https://testserver"})
    assert [c.split("=")[0] for c in r.headers.get_list("set-cookie")] == ["AppServiceAuthSession"]


def test_signout_rejects_other_origins(client):
    r = client.post("/admin/signout", headers={"Origin": "https://evil.example"})
    assert r.status_code == 400 and "set-cookie" not in r.headers


def test_signed_out_page_needs_no_login(client):
    r = client.get("/admin/signed-out")
    assert r.status_code == 200
    assert "<section class='card'><h2 class='title'>You're signed out</h2>" in r.text
    assert "You've signed out of GitHubUpdater. You're still signed in to Microsoft." in r.text
    assert "href='/admin'" in r.text and "Sign in again" in r.text
    assert "<details" not in r.text and "/admin/settings" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_header_menu(client, admin_headers):
    r = client.get("/admin", headers=admin_headers)
    assert "<details class='menu'><summary aria-label='Account menu'>" in r.text
    assert "ada.lovelace@example.com" in r.text
    assert "<form method='post' action='/admin/signout'>" in r.text
    assert "/.auth/logout" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_settings_page_is_not_cached(client, admin_headers):
    r = client.get("/admin/settings", headers=admin_headers)
    assert r.headers["cache-control"] == "no-store"


def test_principal_is_escaped(client):
    r = client.get("/admin", headers={"X-MS-CLIENT-PRINCIPAL-NAME": "<b>x</b>"})
    assert r.status_code == 200
    assert "<b>x</b>" not in r.text and "&lt;b&gt;x&lt;/b&gt;" in r.text


def test_forbidden_page_offers_another_account(client, admin_headers, monkeypatch):
    monkeypatch.setenv("GHU_ADMINS", "someone@example.com")
    r = client.get("/admin", headers=admin_headers)
    assert r.status_code == 403
    assert "Your account is not permitted." in r.text
    assert "href='/.auth/logout?post_logout_redirect_uri=/admin'" in r.text
    assert "Use a different account" in r.text and "This signs you out of Microsoft." in r.text
    assert "<details" not in r.text and "/admin/settings" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_signout_ignores_cookie_names_easy_auth_would_never_send(client):
    r = client.post("/admin/signout", headers={
        "Origin": "https://testserver",
        "Cookie": "AppServiceAuthSession(1)=x; AppServiceAuthSession two=y"})
    assert r.status_code == 303
    assert [c.split("=")[0] for c in r.headers.get_list("set-cookie")] == ["AppServiceAuthSession"]
