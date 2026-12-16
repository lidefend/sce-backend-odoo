#!/usr/bin/env bash
set -euo pipefail
: "${SC_FRONTEND_RELEASE_CI_ENTRY:?DENY: use a governed frontend acceptance Make target}"

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
export ROOT_DIR
operation="${1:?acceptance operation required}"

# The isolated acceptance preview is an entry: its proxy stamps this exact
# namespace/secret pair.  Export it before any lifecycle operation so the
# process identity validator can prove the served frontend carries it.
source "$ROOT_DIR/config/acceptance/isolated_entry_identity.v1.env"
export SC_ENTRY_NAMESPACE SC_ENTRY_AUDIENCE SC_ENTRY_SHARED_SECRET SC_ENTRY_ROUTE_VERSION
export SC_FRONTEND_ACCEPTANCE_RUNTIME_ENTRY=operation_entry_v1

if [[ "${GITHUB_ACTIONS:-}" != "true" ]]; then
  # The managed carrier lifecycle entries are P4 environment entries: they
  # resolve the profile identity themselves so that discard does not depend on
  # the credential container it is about to remove and provision can rebuild
  # the carrier before that container exists again.
  case "$operation" in
    carrier-discard)
      SC_ACCEPTANCE_RUNTIME_PROFILE="${SC_ACCEPTANCE_RUNTIME_PROFILE:-local}" \
        bash "$ROOT_DIR/scripts/dev/frontend_acceptance_carrier_discard.sh"
      exit $?
      ;;
    carrier-provision)
      SC_ACCEPTANCE_RUNTIME_PROFILE="${SC_ACCEPTANCE_RUNTIME_PROFILE:-local}" \
        bash "$ROOT_DIR/scripts/dev/frontend_acceptance_carrier_provision.sh"
      exit $?
      ;;
  esac
  SC_ACCEPTANCE_RUNTIME_PROFILE="${SC_ACCEPTANCE_RUNTIME_PROFILE:-local}" \
    bash "$ROOT_DIR/scripts/dev/frontend_acceptance_runtime.sh" "$operation"
  exit $?
fi

case "$operation" in
  carrier-discard|carrier-provision)
    echo "DENY: managed acceptance carrier $operation is a local P4 environment entry and never runs in CI" >&2
    exit 2
    ;;
esac

source "$ROOT_DIR/scripts/common/frontend_release_ci_identity.sh"
verify_frozen_frontend_release_ci_identity "$ROOT_DIR"

ci_frontend_pidfile="$RUNNER_TEMP/sce-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}-frontend-release.pid"
ci_frontend_logfile="$RUNNER_TEMP/sce-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}-frontend-release.log"
ci_frontend_dist="$ROOT_DIR/frontend/apps/web/dist-release"
for requested_pair in \
  "${FRONTEND_ACCEPTANCE_MODE:-}=production" \
  "${FRONTEND_ACCEPTANCE_STATIC_DIST:-}=$ci_frontend_dist" \
  "${FRONTEND_ACCEPTANCE_PORT:-}=5175" \
  "${FRONTEND_ACCEPTANCE_PIDFILE:-}=$ci_frontend_pidfile" \
  "${FRONTEND_ACCEPTANCE_LOGFILE:-}=$ci_frontend_logfile" \
  "${VITE_API_PROXY_TARGET:-}=http://127.0.0.1:18082" \
  "${FRONTEND_ACCEPTANCE_DB:-}=sc_frontend_acceptance"; do
  requested="${requested_pair%%=*}"
  expected="${requested_pair#*=}"
  [[ -z "$requested" || "$requested" == "$expected" ]] || {
    echo "DENY: isolated CI frontend process override mismatch" >&2
    exit 2
  }
done
export FRONTEND_ACCEPTANCE_MODE=production
export FRONTEND_ACCEPTANCE_STATIC_DIST="$ci_frontend_dist"
export FRONTEND_ACCEPTANCE_PORT=5175
export FRONTEND_ACCEPTANCE_PIDFILE="$ci_frontend_pidfile"
export FRONTEND_ACCEPTANCE_LOGFILE="$ci_frontend_logfile"
export VITE_API_PROXY_TARGET=http://127.0.0.1:18082
export FRONTEND_ACCEPTANCE_DB=sc_frontend_acceptance

validate_ci_frontend_process_identity() {
  local expected_dist
  expected_dist="$(readlink -f "$ci_frontend_dist")"
  [[ "${FRONTEND_ACCEPTANCE_MODE:-development}" == "production" ]] || {
    echo "DENY: isolated CI frontend must use production mode" >&2; return 2;
  }
  [[ "$(readlink -f "${FRONTEND_ACCEPTANCE_STATIC_DIST:-/nonexistent}")" == "$expected_dist" ]] || {
    echo "DENY: isolated CI frontend dist identity mismatch" >&2; return 2;
  }
  [[ "${FRONTEND_ACCEPTANCE_PORT:-5175}" == "5175" \
    && "$FRONTEND_ACCEPTANCE_PIDFILE" == "$ci_frontend_pidfile" \
    && "$FRONTEND_ACCEPTANCE_LOGFILE" == "$ci_frontend_logfile" \
    && "${VITE_API_PROXY_TARGET:-http://127.0.0.1:18082}" == "http://127.0.0.1:18082" \
    && "${FRONTEND_ACCEPTANCE_DB:-sc_frontend_acceptance}" == "sc_frontend_acceptance" ]] || {
    echo "DENY: isolated CI frontend process identity mismatch" >&2; return 2;
  }
}

ci_frontend_port_open() {
  (exec 3<>"/dev/tcp/127.0.0.1/${FRONTEND_ACCEPTANCE_PORT}") >/dev/null 2>&1
}

validate_ci_frontend_pidfile() {
  [[ -f "$FRONTEND_ACCEPTANCE_PIDFILE" && ! -L "$FRONTEND_ACCEPTANCE_PIDFILE" \
    && "$(stat -c %u "$FRONTEND_ACCEPTANCE_PIDFILE")" == "$(id -u)" ]] || {
    echo "DENY: isolated CI frontend pidfile identity mismatch" >&2
    return 2
  }
  local pid
  pid="$(<"$FRONTEND_ACCEPTANCE_PIDFILE")"
  [[ "$pid" =~ ^[0-9]+$ ]] || {
    echo "DENY: isolated CI frontend pid is invalid" >&2
    return 2
  }
  printf '%s\n' "$pid"
}

validate_ci_frontend_live_process() {
  local pid="$1" proc_env proc_cmd
  kill -0 "$pid" 2>/dev/null || return 1
  [[ "$(stat -c %u "/proc/$pid")" == "$(id -u)" \
    && "$(readlink -f "/proc/$pid/cwd")" == "$ROOT_DIR" ]] || {
    echo "DENY: isolated CI frontend owner/cwd mismatch" >&2
    return 2
  }
  proc_cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
  [[ "$proc_cmd" == *"$ROOT_DIR/scripts/release/release_static_server.mjs"* ]] || {
    echo "DENY: isolated CI frontend command mismatch" >&2
    return 2
  }
  proc_env="$(tr '\0' '\n' < "/proc/$pid/environ")"
  for expected_env in \
    "GITHUB_RUN_ID=$GITHUB_RUN_ID" \
    "GITHUB_RUN_ATTEMPT=$GITHUB_RUN_ATTEMPT" \
    "COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME" \
    "SC_SOURCE_REVISION=$SC_SOURCE_REVISION" \
    "SC_FRONTEND_RELEASE_IDENTITY_FILE=$SC_FRONTEND_RELEASE_IDENTITY_FILE" \
    "STATIC_ROOT=$FRONTEND_ACCEPTANCE_STATIC_DIST" \
    "STATIC_PORT=$FRONTEND_ACCEPTANCE_PORT" \
    "API_PROXY_TARGET=$VITE_API_PROXY_TARGET" \
    "SC_ENTRY_NAMESPACE=$SC_ENTRY_NAMESPACE" \
    "SC_ENTRY_AUDIENCE=$SC_ENTRY_AUDIENCE" \
    "SC_ENTRY_SHARED_SECRET=$SC_ENTRY_SHARED_SECRET" \
    "SC_ENTRY_ROUTE_VERSION=$SC_ENTRY_ROUTE_VERSION"; do
    grep -Fxq "$expected_env" <<<"$proc_env" || {
      echo "DENY: isolated CI frontend environment mismatch" >&2
      return 2
    }
  done
  curl -fsS "http://127.0.0.1:${FRONTEND_ACCEPTANCE_PORT}/login" >/dev/null || {
    echo "DENY: isolated CI frontend process is unhealthy" >&2
    return 2
  }
}

case "$operation" in
  db-ensure)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" optional
    source "$ROOT_DIR/scripts/common/compose.sh"
    # Keep the HTTP carrier stopped while disposable Odoo processes install
    # and upgrade modules. Otherwise its cron runner can lock ir.cron while
    # XML data is being refreshed in the same database.
    compose_dev up -d --wait db redis
    compose_dev create odoo
    compose_dev run --rm -T --no-deps --entrypoint /bin/sh odoo -eu -c \
      'python3 /usr/local/bin/render_odoo_conf.py /etc/odoo/odoo.conf.template "${ODOO_CONF_OUT:-/var/lib/odoo/odoo.conf}"'
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    bash "$ROOT_DIR/scripts/test/frontend_acceptance_db_ensure.sh"
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    # Start the HTTP carrier only after the refreshed registry is durable.
    compose_dev up -d --wait odoo
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    echo "[frontend.acceptance.registry] RELOADED isolated_ci project=$COMPOSE_PROJECT_NAME sha=$SC_SOURCE_REVISION"
    ;;
  fixture)
    [[ -n "${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" ]] || {
      echo "DENY: frontend acceptance fixture password is required" >&2; exit 2;
    }
    bash "$ROOT_DIR/scripts/test/frontend_productization_fixture.sh"
    ;;
  release-snapshot)
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/test/frontend_acceptance_release_snapshot.py"
    ;;
  page-identity-runtime-ids)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    ODOO_SHELL_RUN_ISOLATED=1 bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/frontend_page_identity_runtime_metadata.py"
    ;;
  role-release-projection)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    ODOO_SHELL_RUN_ISOLATED=1 bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/frontend_role_release_projection.py"
    ;;
  delivery-hardening-runtime-ids)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    ODOO_SHELL_RUN_ISOLATED=1 bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/frontend_delivery_hardening_runtime_ids.py"
    ;;
  payment-create-init-prototype)
    [[ "${PAYMENT_REQUEST_DIAGNOSTIC:-0}" == "1" ]] || {
      echo "DENY: payment authority comparison is only available in the focused CI lane" >&2; exit 2;
    }
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    : "${PAYMENT_ONCHANGE_COMPARISON_INPUT:?missing private payment onchange capture}"
    {
      python3 -c 'import json, sys; print("PAYMENT_BROWSER_CAPTURE = " + repr(json.load(sys.stdin)))' \
        < "$PAYMENT_ONCHANGE_COMPARISON_INPUT"
      cat "$ROOT_DIR/scripts/verify/payment_create_init_prototype.py"
      cat "$ROOT_DIR/scripts/verify/payment_create_init_prototype_shell.py"
    } | ODOO_SHELL_RUN_ISOLATED=1 bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh"
    ;;
  be-close-01-runtime-ids)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    ODOO_SHELL_RUN_ISOLATED=1 bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/be_close_01_workflow_contract_runtime_ids.py"
    ;;
  core-record-form-journeys)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    # shellcheck source=../common/frontend_acceptance_make_identity.sh
    source "$ROOT_DIR/scripts/common/frontend_acceptance_make_identity.sh"
    frontend_acceptance_make "FE_PRO_03_JOURNEY=${FE_PRO_03_JOURNEY:-ALL}" verify.frontend.core_record_form.journeys
    ;;
  activity-surface-browser)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    # shellcheck source=../common/frontend_acceptance_make_identity.sh
    source "$ROOT_DIR/scripts/common/frontend_acceptance_make_identity.sh"
    frontend_acceptance_make verify.frontend.activity_surface.browser.internal
    ;;
  backend-up)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    source "$ROOT_DIR/scripts/common/compose.sh"
    container_id="$(compose_dev ps -q odoo)"
    [[ -n "$container_id" && "$(docker inspect "$container_id" --format '{{.State.Running}}')" == "true" ]] || {
      echo "DENY: isolated CI Odoo container is not running" >&2; exit 2;
    }
    [[ "$(docker inspect "$container_id" --format '{{index .Config.Labels "com.docker.compose.project"}}')" == "$COMPOSE_PROJECT_NAME" ]] || {
      echo "DENY: isolated CI Odoo compose project identity mismatch" >&2; exit 2;
    }
    [[ "$(docker inspect "$container_id" --format '{{(index (index .HostConfig.PortBindings "8069/tcp") 0).HostPort}}')" == "$ODOO_PORT" ]] || {
      echo "DENY: isolated CI Odoo published port identity mismatch" >&2; exit 2;
    }
    curl -fsS "http://127.0.0.1:${ODOO_PORT}/web/login" >/dev/null
    echo "[backend.acceptance.up] REUSED isolated_ci project=$COMPOSE_PROJECT_NAME port=$ODOO_PORT"
    ;;
  backend-down)
    echo "[backend.acceptance.down] RETAINED isolated_ci project=$COMPOSE_PROJECT_NAME for workflow cleanup"
    ;;
  login-probe)
    validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required
    source "$ROOT_DIR/scripts/common/frontend_acceptance_make_identity.sh"
    frontend_acceptance_make acceptance.runtime.login_probe.internal
    ;;
  frontend-up)
    validate_ci_frontend_process_identity
    if [[ -e "$FRONTEND_ACCEPTANCE_PIDFILE" || -L "$FRONTEND_ACCEPTANCE_PIDFILE" ]]; then
      frontend_pid="$(validate_ci_frontend_pidfile)"
      if kill -0 "$frontend_pid" 2>/dev/null; then
        validate_ci_frontend_live_process "$frontend_pid"
        export FRONTEND_ACCEPTANCE_ALLOW_REUSE=1
      fi
    fi
    bash "$ROOT_DIR/scripts/dev/frontend_acceptance_up.sh"
    ;;
  frontend-down)
    validate_ci_frontend_process_identity
    if [[ -e "$FRONTEND_ACCEPTANCE_PIDFILE" || -L "$FRONTEND_ACCEPTANCE_PIDFILE" ]]; then
      frontend_pid="$(validate_ci_frontend_pidfile)"
      if kill -0 "$frontend_pid" 2>/dev/null; then
        validate_ci_frontend_live_process "$frontend_pid"
      fi
    elif ci_frontend_port_open; then
      echo "DENY: isolated CI frontend port is owned without this run identity" >&2
      exit 2
    fi
    bash "$ROOT_DIR/scripts/dev/frontend_acceptance_down.sh"
    ;;
  *)
    echo "DENY: unsupported frontend acceptance operation=$operation" >&2
    exit 2
    ;;
esac
