# Candidate Runtime Security Remediation

## Scope

- Layer: P4 production candidate runtime packaging.
- Baseline main: `e28cac7338b56f43d2bad31db1cd64abe159d804`.
- Affected paths: Odoo dependency and runtime package inputs, frontend runtime
  base image and entrypoint, and production release contract assertions.
- Excluded: product business source, contract semantics, scan thresholds,
  registry publication, tag creation, release publication and deployment.

## Failure Evidence

The local candidate attempt
`20261220T001456Z-2049971f11ee4ff6843824109ce4539a` built both images but
failed the existing scan policy:

- Odoo: 1 Critical and 14 High occurrences across 11 unique CVEs. All had fixed
  versions; `PyJWT 2.13.0` required `2.14.0`, and eight Ubuntu packages had
  security updates.
- Frontend: 2 Critical and 147 High occurrences across 59 unique CVEs, of which
  32 had no fixed version in the current Debian Nginx image.
- A scan of the digest-pinned `nginx:alpine` replacement reported 0 Critical and
  3 High unique CVEs, all in BusyBox packages with fixed Alpine releases.

## Remediation

- Upgrade explicit Odoo security packages without introducing a generic
  distribution upgrade.
- Pin `PyJWT==2.14.0`.
- Replace the full Debian Nginx runtime with a digest-pinned Nginx Alpine image
  and upgrade only the vulnerable BusyBox packages.
- Keep the frontend entrypoint POSIX-shell compatible so the static runtime
  does not need Bash.
- Render the production proxy's required `ODOO_DB` header value and require the
  legacy entry shared secret only when the selected template consumes it; the
  production candidate template uses neither `SC_ENTRY_SHARED_SECRET` nor a
  route-version value.
- Preserve all vulnerability severities, the zero Critical/High policy, and
  secret scanning.
- Align four stale production release contract assertions with the current
  production-tool allowlist and Python 3.10 generic execution loop; the literal
  per-tool workflow commands they required no longer exist and the affected
  workflow/Make files are unchanged from the baseline.
- Align the formal-synchronization catalog-fallback assertion with the current
  XML publication loader; no product implementation changed.
- Align the environment-tier runbook navigation count with the already
  authoritative contract-derived value (144); no threshold or runtime
  behavior changed.
- Register `scripts/render_nginx_conf.sh` under the existing production
  frontend static-delivery ownership category so the governed publish
  preflight can select the existing topology guard without an unknown-path
  blocker.

## Verification

- `make verify.production.release_contract`: passed, 778 tests.
- `sh -n scripts/render_nginx_conf.sh`: passed.
- Local diagnostic Odoo and frontend images rebuilt with the changed inputs.
  Both reported 0 Critical and 0 High under the pinned Trivy 0.63.0 policy.
- The Odoo image imports `PyJWT 2.14.0` and contains the fixed versions of all
  eight explicitly upgraded Ubuntu packages.
- The frontend container starts with only `ODOO_DB`, renders the correct
  `X-Odoo-DB` proxy headers, and returns the expected `/healthz` response.
- Integration: exact-head required PR checks, followed by exact-main release
  qualification and a new immutable candidate attempt after merge.
