# Pre-commit hook: pull released versions only

## Why

The hook downloads `GitHubUpdater.php` and `release.yml` from `main` and replaces the project's copy whenever the bytes differ. Anything merged to main reaches every project on its next commit, released or not (2.3.7's fix arrived before 2.3.7 was cut). Only released code should reach projects.

## Goals

- Projects only ever receive files from a published release.
- `GitHubUpdater.php` is replaced only when the release's `@version` is newer than the project's copy. A project is never downgraded.
- A commit is never blocked because GitHub can't be reached.

## Non-goals

- No change to how releases are cut, or to `GitHubUpdater.php` itself.
- No pinning to a chosen version (projects always track the latest release).

## Approaches

- **A. Latest release, newer version only (picked).** Releases are the gate by construction, and the version check stops downgrades.
- B. Main, compare versions. Relies on nobody bumping the version outside a release PR, and `release.yml`'s version line (stale at 2.3.4) would need maintaining.
- C. Latest release, replace when different. Simplest, but downgrades a project holding a newer copy.

## Design

1. **Find the latest release.** Follow the redirect of `https://github.com/stehardy775/wordpress-github-updater/releases/latest` (`curl -fsSLI -o /dev/null -w '%{url_effective}'`) and take the tag from the final URL (`…/releases/tag/v2.3.7`). No API call, so no rate limit or token. The tag must look like `v<digits>.…`; anything else counts as a failure.
2. **Download from that tag**: `https://raw.githubusercontent.com/stehardy775/wordpress-github-updater/<tag>/<file>`.
3. **`GitHubUpdater.php`**: read `@version` from the downloaded and the local copy. Replace when the local file is missing, has no readable version, or the release's version is newer (numeric, segment by segment). Otherwise report "already up to date (project X, release Y)".
4. **`release.yml`**: from the same tag, replaced when its contents differ, but only when the project's updater is not newer than the release (so a project testing a newer updater keeps a matching `release.yml`).
5. **Failure** (no network, bad redirect, a download fails): print a warning, change nothing and let the commit continue. The block sets a flag, not `exit`, because it may be appended to another hook.
6. **`INSTALL_HOOK=1`** fetches the hook and `.githubupdater.conf` from the same release tag.
7. Staging, path-limited-commit skipping and the install/merge logic are unchanged.

## Testing

A shell test script with a stub `curl` on `PATH` serving fixture files, run by `composer test` alongside PHPUnit (and so in the GitHub test workflow). It covers: newer release → updated and staged; same version with different contents → left alone; project newer → left alone, `release.yml` untouched; missing local file → installed; GitHub unreachable → warning, nothing changed, exit 0.

## Docs

README hook section, `CLAUDE.md`, and a changelog entry under `[Unreleased]` → Changed.

## Left to the builder

Exact messages and the version-compare helper (pure bash/awk, as macOS and Linux `sort -V` differ).
