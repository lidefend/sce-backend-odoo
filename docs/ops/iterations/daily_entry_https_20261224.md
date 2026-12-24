# Daily Entry HTTPS — 2026-12-24

- Branch: `fix/daily-entry-https-20261224`
- Baseline: `1b915cdf698c5f0120b44fe6290c7e71fd77e5ed`
- Formal Product Layer: P4 operations delivery tooling
- Layer Target: daily runtime public entry TLS termination and certificate renewal
- Module: `config/ops`, `config/nginx`, `deploy/daily-entry`, `scripts/ops`, `make/codex.mk`

## Problem

GitHub issue #1356 reports that a cloud browser reaches the confirmed daily
development HTTP entry and fails before the practice login page with
`net::ERR_CERT_COMMON_NAME_INVALID`.

Read-only diagnosis on 2026-12-24 confirmed:

- `http://1.95.85.92:18081/t/practice/` returns the application HTML with HTTP
  200.
- TLS on port 18081 is not served.
- No host listener owns port 443.
- The daily application therefore has no browser-trusted HTTPS entry.

## Responsibility and boundary

`Formal Product Layer`: P4.

`Layer Target`: host entry TLS termination for the existing daily runtime.

`Why Here`: certificate issuance, TLS termination, renewal, and public ingress
are environment-delivery responsibilities.

`Why Not Elsewhere`: Odoo models, tenant modules, customer data, and frontend
code have no role in transport certificates or the host reverse proxy.

`Standard vs User-Specific`: platform-generic operations for the daily host;
no tenant-specific product behavior is added.

`Blast Radius`: one host-level HTTPS listener on `1.95.85.92:443` proxies to the
already-declared daily entry at `127.0.0.1:18081`. The existing HTTP entry stays
available for compatibility, and the unrelated site on host port 80 is not
changed.

## Implementation

- Declare the canonical HTTPS endpoint, short-lived IP certificate profile,
  renewal hook, and upstream in `config/ops/daily_runtime_entry.v1.json`.
- Add a root-only, idempotent daily-host installer with separate read-only plan
  and explicitly confirmed apply modes.
- Use the existing host port-80 server only as the ACME HTTP-01 webroot; do not
  replace or redirect that site.
- Terminate TLS with a host-level virtual server for `1.95.85.92:443`, proxy to
  the existing daily entry, and preserve incoming HTTPS scheme information
  through the inner daily Nginx.
- Install a Certbot deployment hook so short-lived certificate renewal reloads
  the host Nginx without manual action.
- Require system-CA verification of the IP certificate and a successful HTTPS
  `/healthz` readback before reporting apply success.

## Validation plan

| Gate | State | Owner | Reason |
| --- | --- | --- | --- |
| Exact branch/base and worktree identity | required | local preflight | P4 candidate identity |
| Daily entry declaration and proxy contract | required | `make verify.daily.runtime.entry` | The changed surface is the entry contract |
| Installer syntax and refusal boundaries | required | `verify.daily.runtime.entry` | Root remote writes require explicit confirmation |
| Path ownership | required | `make verify.ci.path_ownership.unit` | New delivery paths must route to owner checks |
| Real certificate issuance and HTTPS readback | required | `make daily.runtime.entry.verify DAILY_RUNTIME_ENTRY_HTTPS_MODE=install DAILY_ENTRY_HTTPS_CONFIRM=INSTALL_DAILY_ENTRY_HTTPS` plus independent HTTPS probe | Only the host can prove trusted termination and service reachability |
| Odoo ORM/frontend runtime | excluded | n/a | No product model, contract, permission, frontend, or database change |

## Result

The live daily entry now has a browser-trusted HTTPS endpoint:

- canonical URL: `https://1.95.85.92`;
- certificate: Let's Encrypt short-lived public-IP profile, SAN
  `IP Address:1.95.85.92`, issuer `YE2`, valid through
  `2026-12-30 22:44:21 GMT`;
- TLS probe: TLS 1.3 with system-CA hostname/IP validation enabled;
- practice entry: `https://1.95.85.92/t/practice/` returned HTTP 200,
  `text/html`, and the SPA root;
- health endpoint: `https://1.95.85.92/healthz` returned HTTP 200 JSON;
- persistent host firewall: only the existing SSH rule and TCP 443 for this
  entry were added; the temporary TCP 80 rule used for ACME HTTP-01 was removed;
- renewal: Certbot 5.12.1, the dedicated
  `daily-entry-https-certificate.timer`, and the Nginx deploy hook are active.

The installer is idempotent and never stops the BT Nginx process. It keeps the
unrelated port-80 virtual server available internally, opens the temporary
port-80 iptables allow rule only while Certbot performs ACME, and restores the
prior Nginx configuration if validation fails.

Real-host execution found and corrected four environment/tool defects before
readback passed:

1. the Ubuntu mirror was mid-sync, so Certbot installation now reuses the
   existing snapd instead of unconditionally invoking apt;
2. UFW blocked inbound port 80, so ACME uses a tagged temporary iptables rule
   that is removed on success, failure, or exit;
3. BT Nginx reload opens port 443 asynchronously, so the installer now polls
   listener readiness instead of failing immediately;
4. OpenSSL IP verification requires `-verify_ip`, not the DNS-oriented
   `-verify_hostname`.

## Verification evidence

- `make verify.daily.runtime.entry`: 39 tests passed and the shipped guard
  passed.
- `make verify.ci.path_ownership.unit`: 33 tests passed.
- `make ci.local.iteration`: all 13 selected governance targets passed;
  receipt:
  `.runtime/frontend-dev-validation/executions/20261224T074904Z-1751398-227693516/receipt.json`
  (the follow-up run executed the five affected targets and reused nine
  unchanged governance targets).
- `make daily.runtime.entry.verify DAILY_RUNTIME_ENTRY_HTTPS_MODE=install
  DAILY_ENTRY_HTTPS_CONFIRM=INSTALL_DAILY_ENTRY_HTTPS`: host-side certificate,
  listener, Nginx, renewal, system-trust, and health checks passed; report:
  `.runtime/final-acceptance/daily-deployed/entry-https-install.json`.
- `systemd-analyze verify` accepted the renewal units, the timer is active, and
  a manual service run completed with status 0 and no ACME port-80 rule left
  behind.

The cloud-browser environment itself remains for the reporter/business user to
revalidate with browser certificate checks kept enabled. This does not change
the server-side HTTPS result or authorize bypassing TLS checks.
