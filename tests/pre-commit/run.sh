#!/usr/bin/env bash
# Tests for the updater block in ../../pre-commit. Uses a stub curl, so there
# is no network access, and a throwaway git repo per test, so the real index is
# never touched. Run: bash tests/pre-commit/run.sh
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK="$(cd "$HERE/../.." && pwd)/pre-commit"
STUB_BIN="$HERE/bin"

PASS=0
FAILED=0
FAILURES=""
TMP_DIRS=()

cleanup() {
  local d
  for d in "${TMP_DIRS[@]+"${TMP_DIRS[@]}"}"; do rm -rf "$d"; done
}
trap cleanup EXIT

# Fixture updater: <?php, a version docblock line and a marker line.
updater_file() { # <version> <marker>
  printf '<?php\n * @version %s\n// %s\n' "$1" "$2"
}

# Sets REPO, FAKE and OUT for a fresh test.
setup() {
  local base
  base="$(mktemp -d)"
  TMP_DIRS+=("$base")
  REPO="$base/repo"
  FAKE="$base/fake"
  mkdir -p "$REPO" "$FAKE"
  git -C "$REPO" init -q
  git -C "$REPO" config user.email test@example.com
  git -C "$REPO" config user.name Test
  OUT="$base/out.txt"
  EXIT_CODE=0
}

# Fake a release: <tag> <version> (release.yml says "release-<tag>").
release() {
  mkdir -p "$FAKE/$1"
  updater_file "$2" "release" > "$FAKE/$1/GitHubUpdater.php"
  printf 'name: release-%s\n' "$1" > "$FAKE/$1/release.yml"
  printf '%s' "$1" > "$FAKE/latest"
}

# Run the hook in $REPO. Extra env assignments may be passed as arguments.
run_hook() {
  EXIT_CODE=0
  (
    cd "$REPO" || exit 99
    env PATH="$STUB_BIN:$PATH" FAKE_GH_ROOT="$FAKE" "$@" bash "$HOOK"
  ) > "$OUT" 2>&1 || EXIT_CODE=$?
}

run_in_commit() { # runs as a hook would, with GIT_INDEX_FILE set
  run_hook GIT_INDEX_FILE="$REPO/.git/index" "$@"
}

fail() { echo "    $1"; TEST_OK=0; }

assert_same() { # <file-a> <file-b> <message>
  cmp -s "$1" "$2" || fail "$3"
}

assert_exit_zero() {
  [[ "$EXIT_CODE" == "0" ]] || fail "expected exit 0, got $EXIT_CODE"
}

assert_output_has() {
  grep -qF -- "$1" "$OUT" || fail "output missing: $1 (got: $(tr '\n' '|' < "$OUT"))"
}

assert_staged_has() {
  git -C "$REPO" diff --cached --name-only | grep -qxF "$1" || fail "not staged: $1"
}

assert_nothing_staged() {
  [[ -z "$(git -C "$REPO" diff --cached --name-only)" ]] || fail "unexpected staged files"
}

version_of() { # <file>
  sed -n 's/^ \* @version \(.*\)$/\1/p' "$1" | head -1
}

# Seed local files. Version/marker for the updater; text for release.yml.
seed_updater() { # <version> <marker> [dest]
  local dest="${3:-includes/GitHubUpdater.php}"
  mkdir -p "$REPO/$(dirname "$dest")"
  updater_file "$1" "$2" > "$REPO/$dest"
}
seed_release_yml() { # <text>
  mkdir -p "$REPO/.github/workflows"
  printf '%s\n' "$1" > "$REPO/.github/workflows/release.yml"
}

# Snapshot a file to compare later.
snap() { cp "$REPO/$1" "$REPO/../snap-$(basename "$1")"; }
snap_path() { echo "$REPO/../snap-$(basename "$1")"; }

# --- Tests -------------------------------------------------------------------

test_newer_release_updates_and_stages() {
  seed_updater 2.3.6 local
  seed_release_yml "name: old"
  release v2.3.7 2.3.7
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "updater not replaced"
  assert_same "$REPO/.github/workflows/release.yml" "$FAKE/v2.3.7/release.yml" "release.yml not replaced"
  assert_staged_has includes/GitHubUpdater.php
  assert_staged_has .github/workflows/release.yml
}

test_same_version_different_contents_left_alone() {
  seed_updater 2.3.7 local-edit
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "same-version updater was overwritten"
}

test_project_newer_than_release_left_alone() {
  seed_updater 2.4.0 local
  seed_release_yml "name: local-workflow"
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  snap .github/workflows/release.yml
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "newer updater was overwritten"
  assert_same "$REPO/.github/workflows/release.yml" "$(snap_path release.yml)" "release.yml was overwritten"
  assert_nothing_staged
}

test_missing_local_file_installed() {
  release v2.3.7 2.3.7
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "updater not installed"
  assert_same "$REPO/.github/workflows/release.yml" "$FAKE/v2.3.7/release.yml" "release.yml not installed"
}

test_unreachable_github_warns_and_continues() {
  seed_updater 2.3.6 local
  seed_release_yml "name: old"
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  snap .github/workflows/release.yml
  run_in_commit FAKE_GH_OFFLINE=1
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "updater changed while offline"
  assert_same "$REPO/.github/workflows/release.yml" "$(snap_path release.yml)" "release.yml changed while offline"
}

test_no_release_redirect_is_failure() {
  seed_updater 2.3.6 local
  release v2.3.7 2.3.7
  printf '%s' "https://github.com/stehardy775/wordpress-github-updater/releases" > "$FAKE/latest"
  snap includes/GitHubUpdater.php
  run_in_commit
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "updater changed without a release"
}

test_one_download_fails() {
  seed_updater 2.3.6 local
  seed_release_yml "name: old"
  release v2.3.7 2.3.7
  snap .github/workflows/release.yml
  run_in_commit FAKE_GH_MISSING=release.yml
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "updater not updated"
  assert_same "$REPO/.github/workflows/release.yml" "$(snap_path release.yml)" "release.yml changed despite failed download"
  assert_output_has "wordpress-github-updater: warning:"
}

test_updater_download_fails_leaves_both_files_alone() {
  seed_updater 2.3.6 local
  seed_release_yml "name: old"
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  snap .github/workflows/release.yml
  run_in_commit FAKE_GH_MISSING=GitHubUpdater.php
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  assert_output_has "skipped: GitHubUpdater.php could not be downloaded"
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "updater changed despite failed download"
  assert_same "$REPO/.github/workflows/release.yml" "$(snap_path release.yml)" "release.yml changed although the updater was not judged"
  assert_nothing_staged
}

test_local_updater_without_version_is_replaced() {
  mkdir -p "$REPO/includes"
  printf '<?php\n// no version here\n' > "$REPO/includes/GitHubUpdater.php"
  release v2.3.7 2.3.7
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "unversioned updater not replaced"
  assert_staged_has includes/GitHubUpdater.php
}

test_path_limited_commit_skips_update() {
  seed_updater 2.3.6 local
  seed_release_yml "name: old"
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  snap .github/workflows/release.yml
  run_hook GIT_INDEX_FILE="$REPO/.git/next-index-123.lock"
  assert_exit_zero
  assert_output_has "wordpress-github-updater: path-limited commit; skipping update until the next full commit."
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "updater changed in path-limited commit"
  assert_same "$REPO/.github/workflows/release.yml" "$(snap_path release.yml)" "release.yml changed in path-limited commit"
  assert_nothing_staged
}

test_version_segments_compared_numerically() {
  # 2.3.10 local vs v2.3.9 release: local is newer.
  seed_updater 2.3.10 local
  release v2.3.9 2.3.9
  snap includes/GitHubUpdater.php
  run_in_commit
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "2.3.10 treated as older than 2.3.9"

  # 2.4.0-beta local vs v2.4.0 release: treated as equal, left alone.
  seed_updater 2.4.0-beta local
  release v2.4.0 2.4.0
  snap includes/GitHubUpdater.php
  run_in_commit
  assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "2.4.0-beta replaced by 2.4.0"

  # 2.3 local vs v2.3.1 release: release is newer.
  seed_updater 2.3 local
  release v2.3.1 2.3.1
  run_in_commit
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.1/GitHubUpdater.php" "2.3 not updated to 2.3.1"
}

test_run_by_hand_updates_without_staging() {
  seed_updater 2.3.6 local
  release v2.3.7 2.3.7
  run_hook
  assert_exit_zero
  assert_same "$REPO/includes/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "updater not updated"
  assert_nothing_staged
}

test_configured_destinations_respected() {
  printf 'UPDATER_DEST=lib/GitHubUpdater.php\n' > "$REPO/.githubupdater.conf"
  seed_updater 2.3.6 local lib/GitHubUpdater.php
  release v2.3.7 2.3.7
  run_in_commit
  assert_exit_zero
  assert_same "$REPO/lib/GitHubUpdater.php" "$FAKE/v2.3.7/GitHubUpdater.php" "configured destination not updated"
  [[ ! -e "$REPO/includes/GitHubUpdater.php" ]] || fail "default destination created despite config"
  [[ "$(version_of "$REPO/lib/GitHubUpdater.php")" == "2.3.7" ]] || fail "wrong version at configured destination"
}

test_unexpected_tag_names_are_failures() {
  seed_updater 2.3.6 local
  release v2.3.7 2.3.7
  snap includes/GitHubUpdater.php
  local bad
  for bad in nightly v2.3.7-rc1 'v2.3.7?x=1'; do
    # Fixtures exist for the odd tag, so only the tag check can stop an update.
    if [[ "${bad%%\?*}" != "v2.3.7" ]]; then
      mkdir -p "$FAKE/${bad%%\?*}" && cp "$FAKE/v2.3.7/"* "$FAKE/${bad%%\?*}/"
    fi
    printf '%s' "https://github.com/stehardy775/wordpress-github-updater/releases/tag/${bad}" > "$FAKE/latest"
    run_in_commit
    assert_exit_zero
    assert_output_has "wordpress-github-updater: warning:"
    assert_same "$REPO/includes/GitHubUpdater.php" "$(snap_path includes/GitHubUpdater.php)" "updater changed for tag $bad"
  done
  assert_nothing_staged
}

# Hook-install tests use the temp repo's own hooks path, never the real repo's.
release_with_hook() { # <tag> <version>
  release "$1" "$2"
  printf '#!/usr/bin/env bash\n# BEGIN wordpress-github-updater\n# fixture-hook\n# END wordpress-github-updater\n' > "$FAKE/$1/pre-commit"
  printf 'UPDATER_DEST=fixture/GitHubUpdater.php\n' > "$FAKE/$1/.githubupdater.conf"
}

test_install_hook_without_release_warns_and_skips() {
  printf '%s' "https://github.com/stehardy775/wordpress-github-updater/releases" > "$FAKE/latest"
  run_hook INSTALL_HOOK=1
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  [[ ! -e "$REPO/.git/hooks/pre-commit" ]] || fail "hook installed without a release"
  [[ ! -e "$REPO/.githubupdater.conf" ]] || fail "config created without a release"
}

test_install_hook_download_failure_leaves_hook_alone() {
  release_with_hook v2.3.7 2.3.7
  mkdir -p "$REPO/.git/hooks"
  printf '#!/usr/bin/env bash\necho existing\n' > "$REPO/.git/hooks/pre-commit"
  cp "$REPO/.git/hooks/pre-commit" "$REPO/../snap-hook"
  run_hook INSTALL_HOOK=1 FAKE_GH_MISSING=pre-commit
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  assert_same "$REPO/.git/hooks/pre-commit" "$REPO/../snap-hook" "existing hook changed after failed download"
}

test_install_hook_config_download_failure_warns() {
  release_with_hook v2.3.7 2.3.7
  run_hook INSTALL_HOOK=1 FAKE_GH_MISSING=.githubupdater.conf
  assert_exit_zero
  assert_output_has "wordpress-github-updater: warning:"
  [[ ! -e "$REPO/.githubupdater.conf" ]] || fail "config created despite failed download"
}

test_install_hook_happy_path() {
  release_with_hook v2.3.7 2.3.7
  run_hook INSTALL_HOOK=1
  assert_exit_zero
  assert_same "$REPO/.git/hooks/pre-commit" "$FAKE/v2.3.7/pre-commit" "hook not installed from the tag"
  [[ -x "$REPO/.git/hooks/pre-commit" ]] || fail "hook not executable"
  assert_same "$REPO/.githubupdater.conf" "$FAKE/v2.3.7/.githubupdater.conf" "config not seeded from the tag"
}

# --- Runner ------------------------------------------------------------------

for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup
  TEST_OK=1
  "$t"
  if [[ "$TEST_OK" == "1" ]]; then
    echo "ok   $t"
    PASS=$((PASS + 1))
  else
    echo "FAIL $t"
    FAILED=$((FAILED + 1))
    FAILURES="$FAILURES $t"
  fi
done

echo
echo "$PASS passed, $FAILED failed"
[[ "$FAILED" == "0" ]]
