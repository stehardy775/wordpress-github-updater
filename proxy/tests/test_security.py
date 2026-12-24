"""The redirect to sign-in for visitors Easy Auth hasn't identified."""

import pytest

LOGIN = "/.auth/login/aad?post_login_redirect_uri="


@pytest.mark.parametrize("url,target", [
    ("/admin", "/admin"),
    ("/admin/settings", "/admin/settings"),
    ("/admin?page=3", "/admin%3Fpage%3D3"),
    # An & must stay inside the return address, not become a parameter of the login URL.
    ("/admin?page=3&post_login_redirect_uri=x", "/admin%3Fpage%3D3%26post_login_redirect_uri%3Dx"),
])
def test_login_returns_to_the_requested_page(client, url, target):
    response = client.get(url)
    assert response.status_code == 302
    assert response.headers["location"] == LOGIN + target
