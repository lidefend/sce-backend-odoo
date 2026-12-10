#!/usr/bin/env bash
set -euo pipefail

contains_word() {
  local words=" ${1:-} "
  local needle="$2"
  [[ "$words" == *" $needle "* ]]
}

if [[ "${GIT_SAFE_PUSH_FAKE_GIT:-0}" == "1" && "$(basename "$0")" == "git" ]]; then
  printf '%s\n' "$*" >>"${FAKE_GIT_LOG:?}"
  case "${1:-}" in
    rev-parse)
      if [[ "${2:-}" == "HEAD" ]]; then
        if [[ "${FAKE_PREFLIGHT_HEAD_DRIFT:-0}" == "1" ]] &&
          grep -q '^make --no-print-directory ci.generated_evidence.preflight$' "${FAKE_GIT_LOG:?}"; then
          printf '%s\n' 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'
        else
          printf '%s\n' "${FAKE_HEAD_SHA:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}"
        fi
      elif [[ "${2:-}" == "--verify" ]]; then
        printf '%s\n' "${FAKE_BASE_SHA:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}"
      else
        printf '%s\n' "${FAKE_BRANCH:-fix/test-branch}"
      fi
      ;;
    check-ref-format)
      [[ "${FAKE_INVALID_BRANCH:-0}" != "1" ]]
      ;;
    status)
      if [[ "${FAKE_DIRTY:-0}" == "1" ]] || {
        [[ "${FAKE_PREFLIGHT_DIRTY:-0}" == "1" ]] &&
          grep -q '^make --no-print-directory ci.generated_evidence.preflight$' "${FAKE_GIT_LOG:?}";
      }; then
        printf '%s\n' '?? generated-file'
      fi
      ;;
    remote)
      remote="${3:-}"
      if contains_word "${FAKE_MISSING_REMOTES:-}" "$remote"; then
        exit 2
      fi
      printf 'fake://%s\n' "$remote"
      ;;
    ls-remote)
      if [[ "${2:-}" == "--exit-code" ]]; then
        remote="${4:-}"
        if contains_word "${FAKE_INACCESSIBLE_REMOTES:-}" "$remote"; then
          exit 128
        fi
        contains_word "${FAKE_EXISTING_REMOTES:-origin}" "$remote"
      else
        remote="${2:-}"
        if contains_word "${FAKE_INACCESSIBLE_REMOTES:-}" "$remote"; then
          exit 128
        fi
        if [[ "${3:-}" == refs/heads/* ]]; then
          printf '%s\t%s\n' "${FAKE_HEAD_SHA:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}" "${3}"
        fi
      fi
      ;;
    merge-base)
      if [[ "${2:-}" == "--is-ancestor" ]]; then
        [[ "${FAKE_BASE_ANCESTOR:-1}" == "1" ]]
      else
        printf '%s\n' "${FAKE_BASE_SHA:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}"
      fi
      ;;
    merge-tree)
      [[ "${FAKE_MERGE_CONFLICT:-0}" != "1" ]]
      ;;
    push)
      if [[ "${2:-}" == "-u" ]]; then
        remote="${3:-}"
      else
        remote="${2:-}"
      fi
      ! contains_word "${FAKE_PUSH_FAIL_REMOTES:-}" "$remote"
      ;;
    *)
      printf 'unexpected fake git invocation: %s\n' "$*" >&2
      exit 99
      ;;
  esac
  exit $?
fi

if [[ "${GIT_SAFE_PUSH_FAKE_MAKE:-0}" == "1" && "$(basename "$0")" == "make" ]]; then
  printf 'make %s\n' "$*" >>"${FAKE_GIT_LOG:?}"
  if [[ "$*" == *"ci.generated_evidence.preflight"* ]]; then
    [[ "${FAKE_GENERATED_REPORTS_STALE:-0}" != "1" ]] &&
      [[ "${FAKE_COMPONENT_DRIVER_STALE:-0}" != "1" ]]
  fi
  exit $?
fi

if [[ "${1:-}" == "--self-test" ]]; then
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  grep -Eq '^ci\.local\.quick\.run:.*ci\.generated_evidence\.preflight' "$repo_root/make/ci.mk" || {
    echo 'FAIL: ci.local.quick.run must include the generated-evidence preflight' >&2
    exit 1
  }
  grep -Eq '^ci\.local\.quick\.run:.*verify\.overview\.rich\.text\.patch\.capability' "$repo_root/make/ci.mk" || {
    echo 'FAIL: ci.local.quick.run must depend on the registered overview rich-text capability target' >&2
    exit 1
  }
  if grep -Eq '^ci\.local\.quick\.run:.*verify\.overview\.rich_text\.patch\.capability' "$repo_root/make/ci.mk"; then
    echo 'FAIL: ci.local.quick.run must not use the unregistered overview rich-text target spelling' >&2
    exit 1
  fi
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "$tmp_dir"' EXIT
  mkdir -p "$tmp_dir/bin"
  ln -s "$self" "$tmp_dir/bin/git"
  ln -s "$self" "$tmp_dir/bin/make"
  log_file="$tmp_dir/git.log"
  output=''
  status=0

  run_push() {
    : >"$log_file"
    set +e
    output="$(
      PATH="$tmp_dir/bin:$PATH" \
        GIT_SAFE_PUSH_FAKE_GIT=1 \
        GIT_SAFE_PUSH_FAKE_MAKE=1 \
        FAKE_GIT_LOG="$log_file" \
        FAKE_BRANCH="${FAKE_BRANCH:-fix/test-branch}" \
        FAKE_MISSING_REMOTES="${FAKE_MISSING_REMOTES:-}" \
        FAKE_INACCESSIBLE_REMOTES="${FAKE_INACCESSIBLE_REMOTES:-}" \
        FAKE_EXISTING_REMOTES="${FAKE_EXISTING_REMOTES:-origin}" \
        FAKE_PUSH_FAIL_REMOTES="${FAKE_PUSH_FAIL_REMOTES:-}" \
        FAKE_DIRTY="${FAKE_DIRTY:-0}" \
        FAKE_PREFLIGHT_DIRTY="${FAKE_PREFLIGHT_DIRTY:-0}" \
        FAKE_PREFLIGHT_HEAD_DRIFT="${FAKE_PREFLIGHT_HEAD_DRIFT:-0}" \
        FAKE_COMPONENT_DRIVER_STALE="${FAKE_COMPONENT_DRIVER_STALE:-0}" \
        FAKE_INVALID_BRANCH="${FAKE_INVALID_BRANCH:-0}" \
        FAKE_GENERATED_REPORTS_STALE="${FAKE_GENERATED_REPORTS_STALE:-0}" \
        FAKE_BASE_ANCESTOR="${FAKE_BASE_ANCESTOR:-1}" \
        FAKE_MERGE_CONFLICT="${FAKE_MERGE_CONFLICT:-0}" \
        FAKE_BASE_SHA="${FAKE_BASE_SHA:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}" \
        GIT_SAFE_PUSH_BASE_REF="${GIT_SAFE_PUSH_BASE_REF:-origin/main}" \
        GIT_SAFE_PUSH_ALLOW_CONFLICT="${GIT_SAFE_PUSH_ALLOW_CONFLICT:-}" \
        bash "$self" 2>&1
    )"
    status=$?
    set -e
  }

  fail() {
    printf 'FAIL: %s\noutput:\n%s\nlog:\n' "$1" "$output" >&2
    sed -n '1,120p' "$log_file" >&2
    exit 1
  }
  assert_nonzero() { [[ "$status" -ne 0 ]] || fail "$1: expected nonzero status"; }
  assert_zero() { [[ "$status" -eq 0 ]] || fail "$1: expected status 0, got $status"; }
  assert_output() { [[ "$output" == *"$2"* ]] || fail "$1: missing output '$2'"; }
  assert_no_output() { [[ "$output" != *"$2"* ]] || fail "$1: unexpected output '$2'"; }
  assert_push_count() {
    count="$(awk '$1 == "push" { count++ } END { print count + 0 }' "$log_file")"
    [[ "$count" -eq "$2" ]] || fail "$1: expected $2 push calls, got $count"
  }
  assert_remote_access_count() {
    count="$(awk '$1 == "remote" || $1 == "ls-remote" { count++ } END { print count + 0 }' "$log_file")"
    [[ "$count" -eq "$2" ]] || fail "$1: expected $2 remote access calls, got $count"
  }

  FAKE_MISSING_REMOTES=origin run_push
  assert_nonzero 'missing origin'; assert_output 'missing origin' "required remote 'origin' not configured"; assert_push_count 'missing origin' 0
  FAKE_INACCESSIBLE_REMOTES=origin run_push
  assert_nonzero 'origin inaccessible'; assert_output 'origin inaccessible' "remote 'origin' is not accessible"; assert_push_count 'origin inaccessible' 0

  FAKE_GENERATED_REPORTS_STALE=1 run_push
  assert_nonzero 'stale generated reports'
  assert_output 'stale generated reports' "generated reports are stale"
  assert_push_count 'stale generated reports' 0
  assert_remote_access_count 'stale generated reports' 0
  grep -q '^make --no-print-directory ci.generated_evidence.preflight$' "$log_file" || fail 'stale generated reports: preflight missing'
  ! grep -q '^make --no-print-directory refresh\.' "$log_file" || fail 'stale generated reports: push must not refresh tracked evidence'

  FAKE_COMPONENT_DRIVER_STALE=1 run_push
  assert_nonzero 'stale component-driver inventory'
  assert_output 'stale component-driver inventory' 'generated reports are stale'
  assert_push_count 'stale component-driver inventory' 0
  assert_remote_access_count 'stale component-driver inventory' 0
  ! grep -q '^make --no-print-directory refresh\.' "$log_file" || fail 'stale component-driver inventory: push must not refresh tracked evidence'

  FAKE_PREFLIGHT_DIRTY=1 run_push
  assert_nonzero 'preflight dirties worktree'
  assert_output 'preflight dirties worktree' 'preflight changed the worktree'
  assert_push_count 'preflight dirties worktree' 0
  assert_remote_access_count 'preflight dirties worktree' 0

  FAKE_PREFLIGHT_HEAD_DRIFT=1 run_push
  assert_nonzero 'preflight changes HEAD'
  assert_output 'preflight changes HEAD' 'local HEAD changed during push preflight'
  assert_push_count 'preflight changes HEAD' 0
  assert_remote_access_count 'preflight changes HEAD' 0

  FAKE_EXISTING_REMOTES=origin run_push
  assert_zero 'existing branches'; assert_push_count 'existing branches' 1
  grep -q '^push origin fix/test-branch$' "$log_file" || fail 'existing branches: GitHub update push missing'
  grep -q '^make --no-print-directory ci.generated_evidence.preflight$' "$log_file" || fail 'existing branches: generated-evidence preflight missing'
  ! grep -q '^make --no-print-directory refresh\.' "$log_file" || fail 'existing branches: push must remain verify-only'

  FAKE_EXISTING_REMOTES=none run_push
  assert_zero 'new branches'; assert_push_count 'new branches' 1
  grep -q '^push -u origin fix/test-branch$' "$log_file" || fail 'new branches: GitHub tracking push missing'

  FAKE_PUSH_FAIL_REMOTES=origin run_push
  assert_nonzero 'GitHub write failure'
  assert_output 'GitHub write failure' 'sync_failed: successful_remotes=none failed_remote=origin'
  assert_output 'GitHub write failure' 'recovery_command: make pr.push'
  assert_push_count 'GitHub write failure' 1

  for protected_branch in main master prod prod/production; do
    FAKE_BRANCH="$protected_branch" run_push
    assert_nonzero "protected branch $protected_branch"
    assert_output "protected branch $protected_branch" 'push forbidden on main/master/prod branches'
    assert_push_count "protected branch $protected_branch" 0
  done

  for allowed_branch in feature/test fix/test refactor/test audit/test release/test codex/test; do
    FAKE_BRANCH="$allowed_branch" FAKE_EXISTING_REMOTES=origin run_push
    assert_zero "allowed branch $allowed_branch"
    assert_push_count "allowed branch $allowed_branch" 1
  done

  FAKE_DIRTY=1 run_push
  assert_nonzero 'dirty worktree'; assert_output 'dirty worktree' 'working tree dirty'; assert_push_count 'dirty worktree' 0
  grep -q '^status --porcelain --untracked-files=all$' "$log_file" || fail 'dirty worktree: explicit untracked-file scan missing'
  FAKE_INVALID_BRANCH=1 run_push
  assert_nonzero 'invalid branch name'; assert_output 'invalid branch name' 'invalid local branch name'; assert_push_count 'invalid branch name' 0

  FAKE_BASE_ANCESTOR=0 FAKE_MERGE_CONFLICT=0 run_push
  assert_zero 'diverged but clean base'
  assert_push_count 'diverged but clean base' 1
  assert_no_output 'diverged but clean base' 'conflict_guard'

  FAKE_BASE_ANCESTOR=0 FAKE_MERGE_CONFLICT=1 run_push
  assert_nonzero 'conflicting base'
  assert_output 'conflicting base' 'conflict_guard'
  assert_output 'conflicting base' 'zero checks'
  assert_output 'conflicting base' 'recovery_command: git merge origin/main'
  assert_push_count 'conflicting base' 0
  assert_remote_access_count 'conflicting base' 0

  FAKE_BASE_ANCESTOR=0 FAKE_MERGE_CONFLICT=1 GIT_SAFE_PUSH_ALLOW_CONFLICT=manual run_push
  assert_zero 'conflict override'
  assert_output 'conflict override' 'conflict_guard_override reason=manual'
  assert_push_count 'conflict override' 1

  printf 'PASS: git_safe_push isolated scenarios=18 (no real remotes)\n'
  exit 0
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"
CANONICAL_ALLOWED_WRITE_BRANCH_REGEX='^(feature|fix|refactor|audit|release|codex)/.+'

branch="$(git rev-parse --abbrev-ref HEAD)"
if [[ "$branch" == "HEAD" ]]; then
  echo "❌ detached HEAD; checkout a branch before pushing" >&2
  exit 2
fi
if [[ "$branch" == "main" || "$branch" == "master" || "$branch" == "prod" || "$branch" == prod/* ]]; then
  echo "❌ push forbidden on main/master/prod branches (current=${branch})" >&2
  exit 2
fi
if ! git check-ref-format --branch "$branch" >/dev/null 2>&1; then
  echo "❌ invalid local branch name (current=${branch})" >&2
  exit 2
fi
if ! [[ "$branch" =~ $CANONICAL_ALLOWED_WRITE_BRANCH_REGEX ]]; then
  echo "❌ push only allowed on feature/*, fix/*, refactor/*, audit/*, release/*, codex/* (current=${branch})" >&2
  exit 2
fi

if [[ -n "$(git status --porcelain --untracked-files=all)" ]]; then
  echo "❌ working tree dirty; commit or stash before push" >&2
  exit 2
fi
expected_head="$(git rev-parse HEAD)"

echo "[pr.push] verifying tracked generated reports before remote access"
if ! make --no-print-directory ci.generated_evidence.preflight; then
  echo "❌ generated reports are stale; run 'make ci.delivery.freeze.prepare', review, commit, and run Quick once before pushing" >&2
  exit 2
fi
if [[ -n "$(git status --porcelain --untracked-files=all)" ]]; then
  echo "❌ generated-evidence preflight changed the worktree; push verification must be read-only" >&2
  exit 2
fi
if [[ "$(git rev-parse HEAD)" != "$expected_head" ]]; then
  echo "❌ local HEAD changed during push preflight" >&2
  exit 2
fi

# A branch that cannot merge into its base produces a CONFLICTING pull request.
# GitHub cannot build the pull_request merge ref for it, so every gate workflow
# dispatches nothing at all and the PR check list stays empty ("no checks
# reported") instead of failing. That reads as "CI not scheduled yet" and costs
# a whole cycle, so fail closed at the earliest common entry.
push_base_ref="${GIT_SAFE_PUSH_BASE_REF:-origin/main}"
if push_base_sha="$(git rev-parse --verify --quiet "${push_base_ref}^{commit}" 2>/dev/null)" &&
  [[ -n "$push_base_sha" ]] &&
  ! git merge-base --is-ancestor "$push_base_sha" "$expected_head" 2>/dev/null &&
  git merge-base "$push_base_sha" "$expected_head" >/dev/null 2>&1 &&
  ! git merge-tree --write-tree "$push_base_sha" "$expected_head" >/dev/null 2>&1; then
  if [[ -z "${GIT_SAFE_PUSH_ALLOW_CONFLICT:-}" ]]; then
    echo "❌ conflict_guard: ${branch} does not merge cleanly with ${push_base_ref} (base=${push_base_sha:0:8})" >&2
    echo "❌ conflict_guard: the pull_request merge ref cannot be built, so the required gates dispatch zero checks and the PR reads as 'no checks reported'" >&2
    echo "recovery_command: git merge ${push_base_ref}" >&2
    echo "recovery_command: make workspace.branch.sync-main (governed entry for a branch whose dependency PR already merged)" >&2
    echo "override: GIT_SAFE_PUSH_ALLOW_CONFLICT=<reason> (a PR from this branch then receives no checks)" >&2
    exit 7
  fi
  echo "[pr.push] conflict_guard_override reason=${GIT_SAFE_PUSH_ALLOW_CONFLICT} base=${push_base_sha:0:8}" >&2
fi

remote="${GITHUB_AUTH_REMOTE:-origin}"
if ! git remote get-url "$remote" >/dev/null 2>&1; then
  echo "❌ required remote '${remote}' not configured" >&2
  exit 2
fi
remote_url="$(git remote get-url "$remote")"
if [[ "${GIT_SAFE_PUSH_FAKE_GIT:-0}" != "1" && "$remote_url" != "https://github.com/lidefend/sce-backend-odoo.git" ]]; then
  echo "❌ authoritative remote is not the approved GitHub repository" >&2
  exit 2
fi
echo "[pr.push] preflight authoritative_remote=${remote}"
if ! git ls-remote "$remote" >/dev/null 2>&1; then
  echo "❌ preflight_failed: remote '${remote}' is not accessible; no push attempted" >&2
  exit 3
fi
if git ls-remote --exit-code --heads "$remote" "refs/heads/${branch}" >/dev/null 2>&1; then
  branch_exists=1
else
  branch_exists=0
fi
echo "[pr.push] preflight complete; authoritative_remote=${remote} branch=${branch} worktree=clean"
if [[ "${branch_exists}" == "1" ]]; then
  push_args=("$remote" "$branch")
else
  push_args=(-u "$remote" "$branch")
fi
if ! SCE_GOVERNED_PUSH=1 git push "${push_args[@]}"; then
  echo "❌ sync_failed: successful_remotes=none failed_remote=${remote}" >&2
  echo "recovery_command: make pr.push" >&2
  exit 5
fi
local_sha="$(git rev-parse HEAD)"
remote_sha="$(git ls-remote "$remote" "refs/heads/${branch}" | awk 'NR == 1 {print $1}')"
[[ "$local_sha" == "$remote_sha" ]] || { echo "❌ post_push_sha_mismatch" >&2; exit 6; }
echo "[pr.push] sync complete; authoritative_remote=${remote} branch=${branch} sha=${local_sha}"
