#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(git rev-parse --show-toplevel)}"
cd "${ROOT_DIR}"

BUDGET_PATH="${DELIVERY_HARDENING_BUDGET_JSON:-config/frontend/release_performance_budgets_v1.json}"
OUTPUT_ROOT="${DELIVERY_HARDENING_ARTIFACTS_DIR:-artifacts/frontend-delivery-hardening}"
SESSION_ID="${DELIVERY_HARDENING_MEASUREMENT_SESSION_ID:-${GITHUB_RUN_ID:+${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT:-1}}}"
SESSION_ID="${SESSION_ID:-local:$(date +%s):$$}"
SESSION_KEY="$(printf '%s' "${SESSION_ID}" | tr -c 'A-Za-z0-9._-' '_')"
ATTEMPT_ROOT="${OUTPUT_ROOT}/attempts/${SESSION_KEY}"
MAX_ATTEMPTS="$(python3 - "${BUDGET_PATH}" <<'PY'
import json
import sys

value = json.load(open(sys.argv[1], encoding="utf-8")).get("maximum_attempts", 2)
if value != 2:
    raise SystemExit("performance maximum_attempts must remain exactly 2")
print(value)
PY
)"

mkdir -p "${ATTEMPT_ROOT}"

run_attempt() {
  local number="$1"
  local directory="${ATTEMPT_ROOT}/attempt-${number}"
  local report="${directory}/performance.json"
  local execution="${directory}/attempt-execution.json"
  mkdir -p "${directory}"
  set +e
  make --no-print-directory \
    verify.frontend.delivery_hardening.release.performance_probe \
    DELIVERY_HARDENING_ARTIFACTS_DIR="${directory}" \
    DELIVERY_HARDENING_PERF_ATTEMPT="${number}" \
    DELIVERY_HARDENING_MEASUREMENT_SESSION_ID="${SESSION_ID}" \
    DELIVERY_HARDENING_BUDGET_JSON="${BUDGET_PATH}"
  local status=$?
  if [ -f "${report}" ]; then
    node scripts/verify/frontend_performance_decision.mjs stamp-execution \
      --report "${report}" \
      --execution "${execution}" \
      --command-status "${status}"
    local stamp_status=$?
    if [ "${stamp_status}" -ne 0 ]; then
      return "${stamp_status}"
    fi
  fi
  return "${status}"
}

reports=("${ATTEMPT_ROOT}/attempt-1/performance.json")
retry_attempted=0
set +e
run_attempt 1
first_status=$?
set -e

retry_status=1
if [ "${first_status}" -ne 0 ] && [ -f "${ATTEMPT_ROOT}/attempt-1/performance.json" ]; then
  set +e
  node scripts/verify/frontend_performance_decision.mjs should-retry \
    "${ATTEMPT_ROOT}/attempt-1/performance.json"
  retry_status=$?
  set -e
fi

if [ "${retry_status}" -eq 0 ]; then
  retry_attempted=1
  set +e
  run_attempt 2
  second_status=$?
  set -e
  if [ -f "${ATTEMPT_ROOT}/attempt-2/performance.json" ]; then
    reports+=("${ATTEMPT_ROOT}/attempt-2/performance.json")
  fi
elif [ "${first_status}" -ne 0 ]; then
  echo "[frontend_performance_gate] attempt 1 is a definitive failure; no retry" >&2
fi

if [ ! -f "${ATTEMPT_ROOT}/attempt-1/performance.json" ]; then
  echo "[frontend_performance_gate] attempt 1 performance evidence is missing" >&2
  exit 2
fi
if [ "${retry_attempted}" -eq 1 ] && [ ! -f "${ATTEMPT_ROOT}/attempt-2/performance.json" ]; then
  echo "[frontend_performance_gate] retry execution did not produce performance evidence" >&2
  exit 2
fi

control_args=()
if [ -n "${DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON:-}" ]; then
  if [ -z "${DELIVERY_HARDENING_CONTROL_SHA:-}" ]; then
    echo "[frontend_performance_gate] control SHA is required with control evidence" >&2
    exit 2
  fi
  control_args=(
    --control "${DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON}"
    --control-sha "${DELIVERY_HARDENING_CONTROL_SHA}"
  )
fi

node scripts/verify/frontend_performance_decision.mjs aggregate \
  --budget "${BUDGET_PATH}" \
  --output "${OUTPUT_ROOT}/performance.json" \
  "${control_args[@]}" \
  "${reports[@]}"
status=$?
if [ "${status}" -eq 0 ]; then
  cp "${OUTPUT_ROOT}/performance.json" "${OUTPUT_ROOT}/performance-probe.json"
fi
exit "${status}"
