# Pre-commit hook: released versions only – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The `pre-commit` hook pulls `GitHubUpdater.php` and `release.yml` from the latest published release (not `main`), replaces `GitHubUpdater.php` only when the release's `@version` is newer, and never blocks a commit when GitHub is unreachable.

**Architecture:** The hook resolves the latest tag by following the `releases/latest` redirect, then downloads from `raw.githubusercontent.com/<repo>/<tag>/`. Version comparison is a pure-bash/awk helper. A shell test runner with a stub `curl` on `PATH` exercises the hook in throwaway git repos; `composer test` runs it after PHPUnit.

**Tech Stack:** Bash (must run on macOS bash 3.2 and Linux bash 5), curl, awk, git. Tests: plain bash.

**Spec:** `docs/superpowers/specs/2026-12-11-pre-commit-released-versions-design.md`

## Global Constraints

- Repo: `stehardy775/wordpress-github-updater`. Latest-release URL: `https://github.com/stehardy775/wordpress-github-updater/releases/latest`. Raw base: `https://raw.githubusercontent.com/stehardy775/wordpress-github-updater/<tag>`.
- Tag must match `^v[0-9]+(\.[0-9]+)*$`; anything else is a failure.
- Bash 3.2 compatible: no associative arrays, no `${var,,}`, no `sort -V`, no `mapfile`.
- Everything stays inside `# BEGIN wordpress-github-updater` … `# END wordpress-github-updater`. No `exit` inside the block. New functions are prefixed `ghu_`.
- On any lookup/download failure: print a line starting `wordpress-github-updater: warning:`, change nothing, continue (exit status 0).
- UK English, en dashes, in messages and docs.
- Existing behaviour kept: staging inside a commit, path-limited-commit skip, `INSTALL_HOOK=1` merge logic, `.githubupdater.conf` destinations.

## Review Focus

1. Local `GitHubUpdater.php` whose `@version` has a pre-release suffix or extra segments (`2.3.7.1`, `2.4`) – compare numerically segment by segment, missing segments count as 0; non-numeric suffix is ignored (`2.4.0-beta` → `2.4.0`).
2. Release redirect lands somewhere unexpected (no releases yet → `…/releases`) – treated as failure, nothing changed.
3. A download for one file fails after the other succeeded – no partial replacement of the failed file; the other file's result stands.
4. Hook run by hand (no `GIT_INDEX_FILE`) – files updated but not staged, as today.
5. `UPDATER_DEST` / `RELEASE_DEST` overridden in `.githubupdater.conf` – version read from and written to the configured paths.

Tests for 1, 2, 4 and 5 are in Task 1; 3 is covered by the offline-for-one-file test.

---

### Task 1: Hook pulls released versions, with shell tests

**Files:**
- Modify: `pre-commit` (whole updater block)
- Create: `tests/pre-commit/run.sh`, `tests/pre-commit/bin/curl`
- Modify: `composer.json` (`scripts.test`)

**Interfaces:**
- Produces (in `pre-commit`):
  - `ghu_latest_tag` – echoes the tag (e.g. `v2.3.7`), returns 1 on failure.
  - `ghu_file_version <path>` – echoes the version from the first `@version X` line, or nothing.
  - `ghu_version_gt <a> <b>` – returns 0 when `a` > `b`.
- Stub `curl` contract (tests only): env `FAKE_GH_ROOT` is a directory with a `latest` file holding the tag (or a full URL to return verbatim) and `<tag>/<filename>` fixtures. `FAKE_GH_OFFLINE=1` → exit 6 for every call. `FAKE_GH_MISSING=<filename>` → exit 22 for that file. Supports exactly the two forms the hook uses: `-fsSLI -o /dev/null -w '%{url_effective}' <latest-url>` and `-fsSL <raw-url> -o <file>`.

- [ ] **Step 1: Write the stub `curl` and the failing tests** in `tests/pre-commit/run.sh`. Each test makes a temp git repo, puts `tests/pre-commit/bin` first on `PATH`, sets `GIT_INDEX_FILE="$repo/.git/index"` (unless noted), runs `bash <repo-root>/pre-commit` from the temp repo, and asserts. Fixture `GitHubUpdater.php` files are `<?php` + ` * @version X` + a marker line. Tests:
  - `newer_release_updates_and_stages`: local 2.3.6, release v2.3.7 → local file equals release file; `git diff --cached --name-only` lists `includes/GitHubUpdater.php` and `.github/workflows/release.yml`.
  - `same_version_different_contents_left_alone`: local 2.3.7 with marker `local-edit`, release v2.3.7 → local file unchanged.
  - `project_newer_than_release_left_alone`: local 2.4.0, release v2.3.7, local `release.yml` differs → both files unchanged.
  - `missing_local_file_installed`: no local files → both installed.
  - `unreachable_github_warns_and_continues`: `FAKE_GH_OFFLINE=1` → exit 0, output contains `wordpress-github-updater: warning:`, files unchanged.
  - `no_release_redirect_is_failure`: `latest` = `https://github.com/stehardy775/wordpress-github-updater/releases` → warning, unchanged.
  - `one_download_fails`: `FAKE_GH_MISSING=release.yml`, local 2.3.6 → `GitHubUpdater.php` updated, `release.yml` unchanged, warning printed, exit 0.
  - `version_segments_compared_numerically`: unit checks via sourcing only the helpers is not possible (block runs on source), so cover via runs: local `2.3.10` vs release `v2.3.9` → unchanged; local `2.4.0-beta` vs `v2.4.0` → unchanged; local `2.3` vs `v2.3.1` → updated.
  - `run_by_hand_updates_without_staging`: no `GIT_INDEX_FILE`, local 2.3.6 → updated, nothing staged.
  - `configured_destinations_respected`: `.githubupdater.conf` with `UPDATER_DEST=lib/GitHubUpdater.php` → version read from and written to `lib/GitHubUpdater.php`.
  The runner prints `ok`/`FAIL` per test and exits non-zero if any fail.

- [ ] **Step 2: Run** `bash tests/pre-commit/run.sh` – expected: most tests FAIL (hook still reads `main` and byte-compares).

- [ ] **Step 3: Rewrite the updater block in `pre-commit`.** Resolve the tag once; on failure warn and skip all downloads. `BASE_URL` becomes the raw tag URL (also used by `INSTALL_HOOK=1` for the hook and `.githubupdater.conf`; if the tag lookup failed, the installer warns and skips). Download each file to a temp file first; a failed download warns and leaves the destination untouched. `GitHubUpdater.php` replaced when local missing, local version empty, or `ghu_version_gt release local`. `release.yml` replaced when contents differ and the local updater is not newer than the release (`! ghu_version_gt local release`, evaluated against the local version as it was before this run). Keep the existing staging messages. Update the header comment to say files come from the latest release.

- [ ] **Step 4: Run** `bash tests/pre-commit/run.sh` – expected: all `ok`, exit 0. Also `bash -n pre-commit` and, if installed, `shellcheck pre-commit`.

- [ ] **Step 5: Wire into Composer.** `scripts.test` becomes `["phpunit", "bash tests/pre-commit/run.sh"]`; update its description. Run `composer test` – expected: PHPUnit OK and all shell tests `ok`.

- [ ] **Step 6: Commit** – "Pull updater files from the latest release, and only when its version is newer".

### Task 2: Documentation

**Files:**
- Modify: `README.md` (hook sections around lines 20–90), `CLAUDE.md`, `CHANGELOG.md`

- [ ] **Step 1: README.** Say the hook (and the one-liner) fetch from the latest published release, update `GitHubUpdater.php` only when its version is newer, never downgrade, keep `release.yml` in step with it, and warn without blocking the commit when GitHub can't be reached. Note that changes merged to main reach projects only once released. One-liner install commands still use the `main` URL for the script itself – keep them, and say the script then pulls the released files.
- [ ] **Step 2: CLAUDE.md.** One line under Release Workflow Policy: projects receive `GitHubUpdater.php`/`release.yml` only from published releases via the hook, so a fix reaches them only after a release. Mention `composer test` also runs `tests/pre-commit/run.sh`.
- [ ] **Step 3: CHANGELOG.** Use `dowo:changelog`. Under `[Unreleased]` → Changed: the hook now pulls from the latest release and only updates to a newer version; changes on main no longer reach projects before release; commits are no longer blocked when GitHub is unreachable.
- [ ] **Step 4: Run** `composer test` – all pass.
- [ ] **Step 5: Commit** – "Document that the pre-commit hook only pulls released versions".
