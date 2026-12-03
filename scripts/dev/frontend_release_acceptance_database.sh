#!/usr/bin/env bash
set -euo pipefail

case "${SC_REUSE_RELEASE_PERFORMANCE:-0}" in
  1)
    echo "[verify.frontend.release.audit] REUSE performance-prepared acceptance database"
    ;;
  0)
    exec make --no-print-directory db.frontend.acceptance.ensure
    ;;
  *)
    echo "[verify.frontend.release.audit] DENY invalid SC_REUSE_RELEASE_PERFORMANCE=${SC_REUSE_RELEASE_PERFORMANCE}" >&2
    exit 2
    ;;
esac
