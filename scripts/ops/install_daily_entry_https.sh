#!/usr/bin/env bash
set -euo pipefail

mode="${1:-plan}"
case "${mode}" in
  plan|apply) ;;
  *)
    echo "[daily_entry_https] usage: $0 plan|apply" >&2
    exit 2
    ;;
esac

branch="$(git branch --show-current)"
if [ "${mode}" = "apply" ] &&
  ! [[ "${branch}" =~ ^(feature|fix|refactor|audit|release|codex)/.+$ ]]; then
  echo "[daily_entry_https] denied branch=${branch}" >&2
  exit 2
fi

if [ "${mode}" = "apply" ] &&
  [ "${DAILY_ENTRY_HTTPS_CONFIRM:-}" != "INSTALL_DAILY_ENTRY_HTTPS" ]; then
  echo "[daily_entry_https] DAILY_ENTRY_HTTPS_CONFIRM=INSTALL_DAILY_ENTRY_HTTPS is required" >&2
  exit 2
fi

readonly ssh_host="${DAILY_RUNTIME_SSH_HOST:-sc-root}"
readonly installer="deploy/daily-entry/install_https.sh"
[ -f "${installer}" ] || {
  echo "[daily_entry_https] missing installer: ${installer}" >&2
  exit 2
}

case "${ssh_host}" in
  *[!A-Za-z0-9._-]*|'')
    echo "[daily_entry_https] invalid DAILY_RUNTIME_SSH_HOST=${ssh_host}" >&2
    exit 2
    ;;
esac

if [ "${mode}" = "apply" ]; then
  ssh -o BatchMode=yes -o ConnectTimeout=10 \
    "${ssh_host}" \
    "DAILY_ENTRY_HTTPS_CONFIRM='INSTALL_DAILY_ENTRY_HTTPS' bash -s -- apply" \
    < "${installer}"
else
  ssh -o BatchMode=yes -o ConnectTimeout=10 \
    "${ssh_host}" \
    "bash -s -- plan" \
    < "${installer}"
fi
