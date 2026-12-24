# Dashboard header, app-only sign-out and paged requests – design

Status: approved 2026-12-24. Size: small change.

## Intent

Show who is signed in (with their picture) in the proxy's admin header, stop
"Sign out" ending the whole Microsoft session, and let admins look back past the
latest 50 requests. Requests are already all stored in Log Analytics; 50 was
only a display limit.

## Design

**Header (every admin page).** A `<details>` dropdown on the right: the summary
is the picture, the panel holds the account name and "Sign out". No JavaScript.

**Picture.** `GET /admin/photo`, behind the usual admin guard, fetches
`https://graph.microsoft.com/v1.0/me/photos/96x96/$value` on the server, using
the `X-MS-TOKEN-AAD-ACCESS-TOKEN` header Easy Auth supplies. The token never
reaches the HTML or the logs.
- Found: `Cache-Control: private, max-age=86400`.
- No token, no photo, expired token, timeout or error: an SVG of the person's
  initials, cached for 5 minutes so a real photo appears soon after it can.
- The image URL carries a short hash of the account name, so two people sharing
  a browser never see each other's cached picture.

**Sign out.** `POST /admin/signout` (same-origin check) expires the
`AppServiceAuthSession` cookie and any request cookie whose name starts with it,
then redirects to `GET /admin/signed-out`. That page is outside the admin guard,
otherwise it would bounce straight back through login. It has a "Sign in again"
link to `/admin`.

**Recent requests.** 20 per page via `/admin?page=N`, last 7 days, newest first,
with Previous/Next and "Page 2 of 14". KQL has no offset, so rows are numbered
with `row_number()` and filtered. `page` is parsed as an integer and clamped to
the valid range; raw input never reaches KQL. The dashboard's queries run
concurrently. New requests arriving can shift rows between pages; accepted.

**Tests.** pytest in `proxy/tests/`, dependencies in `proxy/requirements-dev.txt`
(production installs only `requirements.txt`), run by a new job in `tests.yml`.

**Docs.** `proxy/README.md`, `CLAUDE.md` and `CHANGELOG.md` (`[Unreleased]`).

## Approaches

- Picture: the user's own token (**picked**: can only read what they can) or an
  application permission for the managed identity (no Easy Auth change, but
  directory-wide read).
- Sign-out: expire the app's cookie (**picked**) or `/.auth/logout`, which
  Microsoft documents as also signing out at the identity provider, with no
  option to skip that.
- Paging: numbered pages (**picked**) or time cursors (no shifting rows, but no
  page count).

## Constraints and known limits

- The proxy's machine-facing HTTP contract does not change.
- Azure change on both apps, applied by hand: token store on, a client secret on
  the provider, delegated `User.Read`, and login parameters
  `response_type=code id_token` and
  `scope=openid offline_access profile email https://graph.microsoft.com/User.Read`.
  Until then initials show.
- App-only sign-out is not documented by Microsoft, nor is the cookie's name on
  the pages checked. It must be verified on a live app after deployment.
- Expiring the cookie does not revoke the session on the server, and signing
  back in may not ask for a password.

## Not included

Changing log retention, the 7-day window, the summary tables or the deploy
workflows.
