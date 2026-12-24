# CLAUDE.md

Guidance for AI assistants working in this repository. GitHub Copilot is pointed here via `.github/instructions/claude.instructions.md`, so this file is the single source of assistant instructions – keep it current.

## Project Purpose

This repository provides:

- A reusable WordPress updater class (`GitHubUpdater.php`) plus reference documentation/templates (`README.md`, `release.yml`, `pre-commit`, `.githubupdater.conf`) for integrating GitHub Release-based updates into plugin/theme projects.
- A Python/FastAPI proxy (`proxy/`) that lets WordPress sites update from **private** GitHub repos without embedding the GitHub token in the distributed plugin/theme. See `proxy/README.md`.

## Key Conventions

- Keep `GitHubUpdater.php` framework-agnostic for WordPress 6.9+ and PHP 8.4+.
- Preserve backward-compatible constructor behaviour unless explicitly asked to break API.
- Use transient cache keys scoped by repository (`ghu_` + `md5(repo)`) to avoid collisions.
- Keep class conflict protection via `class_exists( 'GitHubUpdater' )`.
- Default to UK English in code comments and docs.

## Release Workflow Policy

- `release.yml` in the repository root is a reference template only.
- Do not store active GitHub Actions workflows for release publishing in this repository.
- For real plugin/theme projects, copy `release.yml` into `.github/workflows/release.yml` in the target project (the `pre-commit` hook does this automatically).
- A release bumps the version in two places, kept in step: the `@version` line in `GitHubUpdater.php` and the `# Version:` line in `release.yml`. The hook decides updates by `GitHubUpdater.php`'s version; `release.yml`'s line shows which release a project's copy came from.
- Projects receive `GitHubUpdater.php` and `release.yml` only from published releases (the hook reads the latest release, never `main`), so a fix reaches them only after a release.
- The workflows that *do* live in `.github/workflows/` are the proxy's (see below) and `tests.yml`, which runs `composer test` on PHP 8.4 and the proxy's pytest suite on Python 3.14 for every pull request to main and every push to main. Release PRs get this check too, so the release waits for passing tests.

## Expected Downstream Repository Shapes

- Plugin repo format: `{owner}/{repo-name}` with main file `<repo-name>.php`.
- Theme repo format: `{owner}/{repo-name}` with main stylesheet `style.css`.

## Updating Docs

When changing release behaviour, update all of the following together:

- `README.md`
- `release.yml`
- Any usage comments in `GitHubUpdater.php` that mention release/version flow

Treat `release.yml` as a maintained reference template. Keep action versions, packaging rules, and source-file detection logic up to date.

Keep documentation current whenever behaviour changes. Prefer `README.md` as the single source of truth for setup and usage, and avoid duplicating long-form setup docs inside `GitHubUpdater.php`.

Record user-facing changes in `CHANGELOG.md`.

Always keep these links and files accurate:

- `https://github.com/stehardy775/wordpress-github-updater/README.md`
- `https://github.com/stehardy775/wordpress-github-updater/LICENSE`
- Local files: `README.md`, `LICENSE`

Keep this copyright reference up to date wherever it appears:

- `Copyright (C) 2026 Ste Hardy (www.stehardy.co.uk)`

## Packaging Expectations

- Release zip root must match plugin/theme slug.
- Exclude development metadata from packaged zip: version control (`.git`, `.github`, `.gitignore`, `.gitattributes`, `.gitmodules`), AI assistant config (`.claude`/`CLAUDE.md`, `.codex`/`AGENTS.md`, `.cursor`/`.cursorrules`, `.aider*`, `.windsurf`, `.continue`, `.gemini`/`GEMINI.md`, `copilot-instructions.md`, `docs/superpowers`), OS/editor cruft (`.DS_Store`, `Thumbs.db`, `.vscode`, `.idea`, `.editorconfig`), build artefacts (`node_modules`), and this updater's own tooling (`.githubupdater.conf`, `pre-commit`).
- Workflow options (`SOURCE_FILE_OVERRIDE`, `SLUG_OVERRIDE`, `EXCLUDE_EXTRA`) are configured in `.githubupdater.conf` at the repo root, which the workflow sources in its "Load project config" step. `EXCLUDE_EXTRA` is a whitespace/newline-separated list of extra rsync exclude patterns. The same file also holds the pre-commit hook's copy destinations; keep both concerns documented when editing it.
- Do **not** exclude `vendor/` by default – many plugins ship Composer runtime deps there.
- Keep `LICENSE` included in release artefacts.

## Proxy (`proxy/`)

- FastAPI app served by gunicorn + uvicorn workers via `proxy/startup.sh`; Python 3.14. Health endpoint: `/healthz`.
- Its HTTP contract must stay compatible with `GitHubUpdater.php` – the WordPress side should need no changes when the proxy changes.
- Deployed to two Azure App Services (`dowo-wordpress-updates`, `lumeniq-wordpress-updates`) by `.github/workflows/main_*.yml`. Only the `proxy/` folder is deployed; Oryx installs `proxy/requirements.txt` on the platform. Deploys run on push to `proxy/**`, weekly (Monday 10:00 UTC, to pick up patched transitive dependencies), and on demand, followed by `.github/scripts/wait_for_deploy.sh`, which waits for `/healthz` to report the build ID that run wrote to `proxy/build-id.txt` (a plain healthy reply can come from the old version). Keep both deploy workflows in step; `main_lumeniq-wordpress-updates.yml` uses CRLF line endings – preserve them.
- `proxy-dependency-audit.yml` runs `pip-audit -r requirements.txt` against a fresh install (weekly and on proxy changes) and uploads SARIF via `.github/scripts/pip_audit_to_sarif.py`. Running `pip-audit` with no arguments locally audits the local `.venv` instead, which can be stale – refresh it with `pip install --upgrade --upgrade-strategy eager -r requirements.txt`.
- `requirements.txt` pins direct dependencies to minor ranges (`==X.Y.*`), except `tzdata` (`>=2026.1`, as its versions are numbered by year); transitive dependencies are unpinned.
- Proxy tests live in `proxy/tests/`. From `proxy/`, run `pip install -r requirements-dev.txt` once, then `python -m pytest`; `tests.yml` runs them too. `requirements-dev.txt` is not installed in production.

## Testing and Safety

- Run `composer install` once, then `composer test` to run the PHPUnit suite in `tests/`. WordPress functions are stubbed with Brain Monkey, so no WordPress install is needed. The Composer setup is dev-only; `GitHubUpdater.php` stays dependency-free.
- Prefer non-destructive changes and preserve existing public API.
- `composer test` runs PHPUnit and then `bash tests/pre-commit/run.sh` (the hook's tests).
- If changing update hooks or slug detection, explain impact in README.
