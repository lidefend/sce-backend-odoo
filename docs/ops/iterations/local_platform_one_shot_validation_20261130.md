# Local platform-kernel-only validation

## Identity

- Baseline: `6e975ffdd94cb1ea2b1d6d4ce3ca1c84e47bb9d7`
- Candidate branch: `codex/local-platform-one-shot-validation-20261130`
- Runtime profile: `sc-local-platform`
- Database: `sc_platform_control`
- Filter: `^sc_platform_control$`
- Installed product module: `smart_core`
- Frontend artifact: `frontend/apps/web/dist-platform`

## Failure found

The first rebuild inherited `DB_DATA=sc_local_dev_db_data` from the invoking
Make process. `docker compose --env-file` does not override variables already
present in its process environment, so the platform project attempted to mount
the dev database volume. The platform containers were stopped immediately.
The dev volume remained intact with its database directories present.

## Repair

`local_platform_control.compose()` now removes every key declared by the target
environment file from the child environment before invoking Docker Compose.
The target `.env.local.platform` therefore becomes the only source for database,
volume, port and runtime identity.

The platform frontend now builds before runtime startup and writes the exact
`dist-platform/.build-sha256` value into `FRONTEND_BUILD_SHA256`. The runtime
therefore publishes the custom-frontend artifact it actually serves.

`make verify.local.development_lifecycle.unit` passed with 77 tests.

## Runtime proof

The rebuilt environment reports:

- `smart_core`: installed.
- `smart_construction*`: zero installed modules.
- PostgreSQL app owner: `sc_platform_control_app`.
- Database role attributes: `false|false|false|true`.
- DB container mount: `sc_local_platform_db_data`.
- Odoo container mount: `sc_local_platform_odoo_data`.
- Nginx frontend mount: current-worktree `dist-platform`.
- Platform admin group: `smart_core.group_smart_core_admin`.

The platform administrator logged in through
`http://127.0.0.1:18092/t/platform/login` and landed at
`/t/platform/s/workspace.home`. The session claims identify
`sc_platform_control`, namespace `ns_000000000001` and audience
`platform-admin`.

The page presents platform control duties only. No project, contract, payment,
cost, construction, finance, tender or settlement navigation was present.
Opening `租户登记表` reached `/t/platform/a/92` and rendered the controlled
tenant registry. `app.nav` and `runtime-version` both returned HTTP 200, with
zero console, page or failed-request errors.

The runtime publishes the same SHA-256 as `dist-platform/.build-sha256`, and
its source revision matches the candidate commit used by the final rebuild.
Runtime version also identifies namespace `ns_000000000001` and audience
`platform-admin`. Exact values are recorded in `evidence/summary.json`.

Evidence:

- `.runtime/local-platform-validation/evidence/summary.json`
- `.runtime/local-platform-validation/evidence/platform-admin-after-login.png`
- `.runtime/local-platform-validation/evidence/platform-duty-tenant-registry.png`

## Status

The design target is achieved for the platform-admin login and
platform-kernel-only custom frontend. The environment isolation repair remains
to be published through the normal PR process.
