#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${SC_PERFORMANCE_CONTROL_ROOT:-$(git rev-parse --show-toplevel)}"
HARNESS_PATH="scripts/common/frontend_release_ci_identity.sh"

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
  git -C "$ROOT_DIR" cat-file -e "${candidate}:${HARNESS_PATH}" || {
    echo "DENY: candidate performance harness is missing: $HARNESS_PATH" >&2
    return 2
  }
}

restore_candidate() {
  local candidate="${1:?candidate SHA required}" harness_blob actual_blob
  require_candidate_object "$candidate"
  git -C "$ROOT_DIR" restore --source="$candidate" --staged --worktree -- "$HARNESS_PATH"
  git -C "$ROOT_DIR" switch --detach "$candidate"
  [[ "$(git -C "$ROOT_DIR" rev-parse HEAD)" == "$candidate" ]] || {
    echo "DENY: performance candidate checkout was not restored" >&2
    return 2
  }
  harness_blob="$(git -C "$ROOT_DIR" rev-parse "${candidate}:${HARNESS_PATH}")"
  actual_blob="$(git -C "$ROOT_DIR" hash-object "${ROOT_DIR}/${HARNESS_PATH}")"
  [[ "$actual_blob" == "$harness_blob" ]] || {
    echo "DENY: restored performance harness differs from candidate" >&2
    return 2
  }
  echo "[frontend_performance_control_checkout] RESTORED candidate=$candidate"
}

prepare_base_with_candidate_harness() {
  local candidate="${1:?candidate SHA required}" control="${2:?control SHA required}"
  local harness_blob actual_blob temporary content_mode
  require_candidate_object "$candidate"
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

  harness_blob="$(git -C "$ROOT_DIR" rev-parse "${candidate}:${HARNESS_PATH}")"
  temporary="$(mktemp "${ROOT_DIR}/${HARNESS_PATH}.tmp.XXXXXX")"
  git -C "$ROOT_DIR" show "${candidate}:${HARNESS_PATH}" > "$temporary"
  actual_blob="$(git -C "$ROOT_DIR" hash-object "$temporary")"
  [[ "$actual_blob" == "$harness_blob" ]] || {
    rm -f "$temporary"
    echo "DENY: extracted candidate performance harness digest mismatch" >&2
    return 2
  }
  content_mode="$(stat -c '%a' "${ROOT_DIR}/${HARNESS_PATH}")"
  chmod "$content_mode" "$temporary"
  mv "$temporary" "${ROOT_DIR}/${HARNESS_PATH}"
  [[ "$(git -C "$ROOT_DIR" hash-object "${ROOT_DIR}/${HARNESS_PATH}")" == "$harness_blob" ]] || {
    echo "DENY: installed performance harness differs from candidate" >&2
    return 2
  }
  echo "[frontend_performance_control_checkout] PREPARED candidate=$candidate control=$control harness=$harness_blob"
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
