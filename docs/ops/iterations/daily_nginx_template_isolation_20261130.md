# Daily Nginx Template Isolation 01

## Identity

- Main baseline: `f356937ed166fc7de6c50f4f2a624557058519e0`
- Branch: `fix/daily-nginx-production-template-isolation-20261130`
- Formal Product Layer: P4 operations delivery tooling
- Layer Target: daily Nginx compose mount and production gateway template location

## Failure

The first governed daily deployment of `f356937ed` completed code sync,
product-version allocation and frontend build. `duty-refresh` then failed for
both `demo` and `platform_control`: each Nginx container restarted because the
nginx image auto-rendered every file under `/etc/nginx/templates`, including the
new production gateway template. That template requires a production route map
which the daily stack does not mount.

Observed error:

```text
open() "/etc/nginx/sc-routes/routes.map.conf" failed
```

The remote repository is already at `f356937ed`; the databases remain intact
and the Odoo containers are healthy. Both public Nginx faces are unavailable
until this deployment boundary is fixed.

## Fix

- Daily duty stacks mount only `config/nginx/templates/default.conf.template`
  into the image's auto-render directory.
- The production gateway template moves outside that directory to
  `config/nginx/production-gateway.conf.template`.
- A daily-stack regression test rejects a broad template-directory mount.
- A production-route test requires the production gateway template to remain
  outside the auto-rendered directory.

## Local evidence

- `verify.daily.runtime.database.duty`: PASS, 268 tests.
- `verify.production.route.manifest`: PASS, 23 tests.
- `make ci.local.iteration`: PASS, 8 affected governance targets.

## Recovery

After protected integration, rerun `daily.runtime.main.release` with
`DAILY_RUNTIME_RELEASE_RESUME_FROM=duty-refresh` so sync, version allocation and
frontend build are not replayed unnecessarily.
