#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${SC_PERFORMANCE_CONTROL_ROOT:-$(git rev-parse --show-toplevel)}"
HARNESS_MANIFEST="scripts/verify/frontend_performance_harness.paths"
declare -a harness_paths

require_sha() {
  local value="${1:?SHA required}"
  [[ "$value" =~ ^[0-9a-f]{40}$ ]] || {
    echo "DENY: invalid performance control SHA: $value" >&2
    return 2
  }
}

require_candidate_object() {
  local candidate="$1"
  require_sha "$candidate"
  git -C "$ROOT_DIR" cat-file -e "${candidate}^{commit}" || {
    echo "DENY: performance candidate commit is missing: $candidate" >&2
    return 2
  }
}

load_candidate_harness() {
  local candidate="$1" manifest entry
  require_candidate_object "$candidate"
  manifest="$(git -C "$ROOT_DIR" show "${candidate}:${HARNESS_MANIFEST}")"
  [[ -n "$manifest" ]]
  mapfile -t harness_paths <<< "$manifest"
  for entry in "${harness_paths[@]}"; do
    if [[ "$entry" != "scripts/common/frontend_release_ci_identity.sh" &&
      "$entry" != "config/frontend/release_performance_budgets_v1.json" &&
      ! "$entry" =~ ^scripts/verify/(lib/)?[a-z_]+\.(mjs|sh|paths)$ ]]; then
      echo "DENY: path is outside the frontend performance harness: $entry" >&2
      return 2
    fi
    git -C "$ROOT_DIR" cat-file -e "${candidate}:${entry}"
  done
}

verify_candidate_harness() {
  local candidate="$1" entry actual_blob expected_blob
  for entry in "${harness_paths[@]}"; do
    actual_blob="$(git -C "$ROOT_DIR" hash-object "${ROOT_DIR}/${entry}")"
    expected_blob="$(git -C "$ROOT_DIR" rev-parse "${candidate}:${entry}")"
    [[ "$actual_blob" == "$expected_blob" ]] || {
      echo "DENY: installed performance harness differs from candidate: $entry" >&2
      return 2
    }
  done
}

restore_candidate() {
  local candidate="${1:?candidate SHA required}" entry
  load_candidate_harness "$candidate"
  # The overlay was staged, so this also removes entries absent from the Base.
  for entry in "${harness_paths[@]}"; do
    if git -C "$ROOT_DIR" ls-files --error-unmatch -- "$entry" >/dev/null 2>&1; then
      git -C "$ROOT_DIR" restore --source=HEAD --staged --worktree -- "$entry"
    fi
  done
  git -C "$ROOT_DIR" switch --detach "$candidate"
  [[ "$(git -C "$ROOT_DIR" rev-parse HEAD)" == "$candidate" ]] || {
    echo "DENY: performance candidate checkout was not restored" >&2
    return 2
  }
  verify_candidate_harness "$candidate"
  echo "[frontend_performance_control_checkout] RESTORED candidate=$candidate"
}

prepare_base_with_candidate_harness() {
  local candidate="${1:?candidate SHA required}" control="${2:?control SHA required}"
  load_candidate_harness "$candidate"
  require_sha "$control"
  [[ "$control" != "$candidate" ]] || {
    echo "DENY: performance control must differ from candidate" >&2
    return 2
  }
  [[ "$(git -C "$ROOT_DIR" rev-parse HEAD)" == "$candidate" ]] || {
    echo "DENY: performance control must start from the candidate checkout" >&2
    return 2
  }
  git -C "$ROOT_DIR" cat-file -e "${control}^{commit}" || {
    echo "DENY: performance control commit is missing: $control" >&2
    return 2
  }
  git -C "$ROOT_DIR" merge-base --is-ancestor "$control" "$candidate" || {
    echo "DENY: performance control is not an ancestor of candidate" >&2
    return 2
  }
  git -C "$ROOT_DIR" switch --detach "$control"
  [[ "$(git -C "$ROOT_DIR" rev-parse HEAD)" == "$control" ]] || {
    echo "DENY: performance Base checkout failed" >&2
    return 2
  }

  git -C "$ROOT_DIR" restore --source="$candidate" --staged --worktree -- "${harness_paths[@]}"
  verify_candidate_harness "$candidate"
  echo "[frontend_performance_control_checkout] PREPARED candidate=$candidate control=$control"
}

command="${1:-}"
case "$command" in
  prepare)
    prepare_base_with_candidate_harness "${2:-}" "${3:-}"
    ;;
  restore)
    restore_candidate "${2:-}"
    ;;
  *)
    echo "usage: $0 prepare <candidate-sha> <control-sha> | restore <candidate-sha>" >&2
    exit 2
    ;;
esac
