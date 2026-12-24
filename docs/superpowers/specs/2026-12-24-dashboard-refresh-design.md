# Dashboard refresh – design

Status: approved 2026-12-24, from a clickable mock-up. Size: small change.

## Intent

Paging recent requests should not reload the page, people should be able to jump
to a page, and the admin pages should look more finished. This is not a DOWO
app, so it carries no DOWO branding.

## Design

**Paging.** Links stay real (`/admin?page=N`). A small inline script of our own
fetches `/admin/requests?page=N`, which returns only the Recent requests card,
and swaps it in. That route runs the count and page queries but not the summary
queries. The address, refresh, bookmarks and Back/Forward keep working. If the
fetch fails for any reason (script off, expired session, query error) the
browser follows the link and loads the full page. Modified clicks (new tab) are
left alone. A newer click cancels an older one.

**Page buttons.** Previous, first, current ±1, last, Next, with "…" for gaps of
two or more pages: `1 … 4 [5] 6 … 14`. "Showing 81–100 of 268" alongside.
Previous/Next are greyed out, not links, at the ends.

**Look.** Slate and teal, light and dark. The header background runs the full
width; its contents and the page share one 1440px container. Settings matches.
"You're signed out" and "not permitted" are centred cards with a clear button.

**Tables.** Headings: Time, Site, Repository, Request, Version, Status. `release`
shows as "Update check", `contents` as "File lookup", `download` as "Download";
anything else shows as logged. Times are UK time, `24 Dec 2026, 09:39`. Empty
values show "–". Statuses of 400 and above are red, others green.

## Approaches

- Swap a server-rendered fragment (**picked**): one place renders the table.
- A JSON endpoint with rendering in JavaScript: the table is written twice.
- A library such as htmx: a dependency for one interaction.

## Constraints

- The proxy's `/` and `/healthz` do not change. Escape every dynamic value.
- Admin pages and the fragment are `no-store` and behind the admin guard.
- UK time needs time zone data that a server may lack, so `tzdata` is added to
  `requirements.txt`.
- Merging deploys to both live apps.

## Not included

Filtering, sorting, auto-refresh, page size choice, changing what is logged.
