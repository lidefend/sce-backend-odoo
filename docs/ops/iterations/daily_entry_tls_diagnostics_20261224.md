# Daily Entry TLS Diagnostics — 2026-12-24

- Branch: `fix/daily-entry-tls-diagnostics-20261224`
- Baseline: `161a317edf230aab61f459ee903b9fbdefa63116`
- Formal Product Layer: P4 operations delivery tooling
- Layer Target: host-level TLS termination observability
- Module: `deploy/daily-entry`, `scripts/ops`, `scripts/verify`

## Trigger

After PR #1357 was deployed, a ChatGPT cloud Chrome retry at approximately
2026-12-24 16:08 China time (`08:08` UTC) still failed with
`net::ERR_CERT_COMMON_NAME_INVALID` while certificate verification remained
enabled. The browser could not expose certificate details.

## Read-only evidence collected

- Current independent TLS clients verify the server chain and SAN
  `IP Address:1.95.85.92`.
- A Chromium instance with normal certificate validation enabled rendered the
  practice login page at `16:12` China time.
- The daily upstream Nginx log contains one successful external
  `GET /t/practice/` at `08:05:44` UTC, but no request during the reported
  `08:07`–`08:09` UTC reproduction window.
- The host HTTPS virtual server had no dedicated access or error log, so the
  historical connection could not be classified beyond “no HTTP request
  reached the application.”

## Required correction

Add a dedicated, bounded host access log with request and TLS metadata, plus an
info-level TLS error log for the existing IP virtual server. This lets the next
cloud-browser attempt prove one of:

1. no TCP/TLS connection reached the host;
2. a TLS handshake reached the host but failed before HTTP;
3. HTTP reached the host and failed in the daily-entry/upstream chain.

Issue #1356 remains open until the cloud-browser environment itself is
successfully revalidated or an explicit environment limitation is established.

## Deployed observability

The corrected installer was applied to the daily host at `16:16` China time:

- `/www/wwwlogs/daily-entry-https.log` records JSON fields for time,
  connection identity, remote address, Host, SNI, method, URI, protocol,
  status, TLS version/cipher, session reuse, timing, upstream, and user agent;
- `/www/wwwlogs/daily-entry-https.error.log` records TLS handshake failures and
  connection-level errors at info level;
- `/etc/logrotate.d/daily-entry-https` retains 14 daily compressed rotations
  and reopens Nginx logs.

A negative TLS test expecting the wrong IP was captured as an `application data
bad certificate` alert in the dedicated error log, confirming that client-side
certificate rejection can now be distinguished from requests that reach HTTP.

The HTTPS listener on TCP 443 was independently rechecked as open and returned
HTTP 200 from `/healthz`. Port 18081 remains plaintext HTTP by design, so
`https://1.95.85.92:18081/...` producing `ERR_SSL_PROTOCOL_ERROR` is expected;
that URL is not the deployed HTTPS endpoint.
