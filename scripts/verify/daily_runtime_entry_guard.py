#!/usr/bin/env python3
"""The daily development server must expose exactly one public entry.

The platform control duty and the demo duty keep separate databases, clusters
and application containers.  What they must not keep are two public faces: the
serving duty's nginx owns the only public port, and the path namespace carried by
the request chooses which duty's nginx answers.  This guard locks the
declaration, the proxy template and the duty stack together so a port, upstream
or database name cannot drift into a second entry.  Batch C retired the client
database hint: the guard now requires the namespace map, the JSON refusals and
the two-layer platform hop instead of the old header/query selector.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ops"))
import daily_runtime_database_duty as duty_entry  # noqa: E402


ENTRY = ROOT / "config/ops/daily_runtime_entry.v1.json"
DECLARATION = ROOT / "config/ops/daily_runtime_database_duties.v1.json"
TEMPLATE = ROOT / "config/nginx/templates/default.conf.template"
STACK = ROOT / "config/ops/daily_runtime_duty_stack.yml"
ENV_TEMPLATE = ROOT / "config/ops/daily_runtime_duty_stack.env"
HTTPS_INSTALLER = ROOT / "deploy/daily-entry/install_https.sh"
HTTPS_WRAPPER = ROOT / "scripts/ops/install_daily_entry_https.sh"


def _read(path: Path, errors: list[str]) -> str:
    if not path.is_file():
        errors.append(f"missing file: {path.relative_to(ROOT).as_posix()}")
        return ""
    return path.read_text(encoding="utf-8")


def probe() -> list[str]:
    errors: list[str] = []
    try:
        entry = json.loads(ENTRY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [f"config/ops/daily_runtime_entry.v1.json: {error}"]
    declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
    errors.extend(duty_entry.validate_entry(entry, declaration))

    template = _read(TEMPLATE, errors)
    stack = _read(STACK, errors)
    env_template = _read(ENV_TEMPLATE, errors)
    https_installer = _read(HTTPS_INSTALLER, errors)
    https_wrapper = _read(HTTPS_WRAPPER, errors)

    if template:
        for token in (
            "include /etc/nginx/sc-routes/routes.map.conf;",
            "map $uri $sc_path_ns {",
            "~^/t/([a-z0-9][a-z0-9-]*)(/|$)  $1;",
            "SC_ENTRY_PLATFORM_STRIP",
            "SC_ENTRY_COOKIE_SCOPE",
            "absolute_redirect off;",
            "default_type application/json;",
            "return 409 '{\"error\":\"NS_DATABASE_HINT_CONFLICT\"}';",
            "return 400 '{\"error\":\"NS_NAMESPACE_REQUIRED\"}';",
            "return 404 '{\"error\":\"NS_UNKNOWN_NAMESPACE\"}';",
            "proxy_set_header X-SC-Namespace",
            "map $request_uri $sc_entry_cookie_path {",
            "map $sc_entry_cookie_scope $sc_proxy_cookie_path {",
            "proxy_cookie_path / $sc_proxy_cookie_path;",
            "proxy_pass http://$sc_entry_upstream;",
            "proxy_pass http://$sc_proxy_upstream;",
            "resolver 127.0.0.11 valid=10s ipv6=off;",
            'map $http_x_forwarded_proto $sc_forwarded_proto {',
            '"~^https$" https;',
            "proxy_set_header X-Forwarded-Proto $sc_forwarded_proto;",
        ):
            if token not in template:
                errors.append(f"config/nginx/templates/default.conf.template: missing `{token}`")
        for retired in ("$sc_proxy_db", "unknown_database"):
            if retired in template:
                errors.append(
                    "config/nginx/templates/default.conf.template: the database selector must stay "
                    f"retired (`{retired}`)"
                )
        if "proxy_set_header X-Forwarded-Proto $scheme;" in template:
            errors.append(
                "config/nginx/templates/default.conf.template: preserve the host TLS scheme "
                "instead of replacing it with the container hop scheme"
            )

    if stack:
        for token in (
            '"${ODOO_BIND_HOST:-127.0.0.1}:${ODOO_PORT}:8069"',
            '"${NGINX_BIND_HOST:-127.0.0.1}:${NGINX_PORT}:80"',
            "SC_PROXY_DEFAULT_UPSTREAM: ${SC_PROXY_DEFAULT_UPSTREAM}",
            "SC_PROXY_PLATFORM_UPSTREAM: ${SC_PROXY_PLATFORM_UPSTREAM}",
            "SC_DECLARED_NAMESPACE_ALIASES: ${SC_DECLARED_NAMESPACE_ALIASES}",
            "ROUTE_MAP_FILE: ${ROUTE_MAP_FILE}",
            "${ROUTE_MAP_FILE}:/etc/nginx/sc-routes/routes.map.conf:ro",
            "SC_ENTRY_SHARED_SECRET: ${SC_ENTRY_SHARED_SECRET}",
            "SC_ENTRY_ROUTE_VERSION: ${SC_ENTRY_ROUTE_VERSION}",
            "SC_ENTRY_PLATFORM_STRIP: ${SC_ENTRY_PLATFORM_STRIP}",
            "SC_ENTRY_COOKIE_SCOPE: ${SC_ENTRY_COOKIE_SCOPE}",
            "NGINX_ENVSUBST_FILTER: '^SC_(PROXY_(DEFAULT_NAMESPACE|DEFAULT_UPSTREAM|PLATFORM_UPSTREAM)|ENTRY_(SHARED_SECRET|ROUTE_VERSION|PLATFORM_STRIP|COOKIE_SCOPE)|DECLARED_NAMESPACE_ALIASES)$'",
            "sc-daily-entry:",
            "name: ${SC_DAILY_ENTRY_NETWORK:-sc-daily-entry}",
        ):
            if token not in stack:
                errors.append(f"config/ops/daily_runtime_duty_stack.yml: missing `{token}`")
        for retired in ("SC_PROXY_DEFAULT_DB", "SC_PROXY_PLATFORM_DB", "SC_PROXY_ALLOWED_DB_PATTERN"):
            if retired in stack:
                errors.append(
                    "config/ops/daily_runtime_duty_stack.yml: the database selector must stay "
                    f"retired (`{retired}`)"
                )

    if env_template:
        for key in (
            "ODOO_BIND_HOST=@ODOO_BIND_HOST@",
            "NGINX_BIND_HOST=@NGINX_BIND_HOST@",
            "SC_PROXY_DEFAULT_UPSTREAM=@SC_PROXY_DEFAULT_UPSTREAM@",
            "SC_PROXY_PLATFORM_UPSTREAM=@SC_PROXY_PLATFORM_UPSTREAM@",
            "SC_DECLARED_NAMESPACE_ALIASES=\"@SC_DECLARED_NAMESPACE_ALIASES@\"",
            "ROUTE_MAP_FILE=@ROUTE_MAP_FILE@",
            "SC_ENTRY_SHARED_SECRET=@SC_ENTRY_SHARED_SECRET@",
            "SC_ENTRY_ROUTE_VERSION=@SC_ENTRY_ROUTE_VERSION@",
            "SC_ENTRY_PLATFORM_STRIP=@SC_ENTRY_PLATFORM_STRIP@",
            "SC_ENTRY_COOKIE_SCOPE=@SC_ENTRY_COOKIE_SCOPE@",
            "SC_DAILY_ENTRY_NETWORK=@SC_DAILY_ENTRY_NETWORK@",
        ):
            if key not in env_template:
                errors.append(f"config/ops/daily_runtime_duty_stack.env: missing `{key}`")
        for retired in ("SC_PROXY_PLATFORM_DB=", "SC_PROXY_ALLOWED_DB_PATTERN="):
            if retired in env_template:
                errors.append(
                    "config/ops/daily_runtime_duty_stack.env: the database selector must stay "
                    f"retired (`{retired.rstrip('=')}`)"
                )

    https = entry.get("https_entry") or {}
    certificate = https.get("certificate") or {}
    public_ip = str(https.get("host") or "")
    expected_installer_tokens = (
        'readonly public_ip="%s"' % public_ip,
        'readonly upstream_url="%s"' % str(https.get("upstream") or ""),
        'readonly cert_name="%s"' % str(certificate.get("name") or ""),
        'readonly cert_profile="%s"' % str(certificate.get("profile") or ""),
        'readonly cert_webroot="%s"' % str(certificate.get("webroot") or ""),
        '--preferred-profile "${cert_profile}"',
        '--ip-address "${public_ip}"',
        '--webroot-path "${cert_webroot}"',
        "certbot_major",
        '-ge 5',
        "systemctl enable --now",
        "openssl x509",
        "-checkip",
        'proxy_set_header X-Forwarded-Proto https;',
        '-verify_ip "${public_ip}"',
        "-verify_return_error",
        '-connect-to "${public_ip}:443:127.0.0.1:443"',
        '/etc/letsencrypt/renewal-hooks/deploy/reload-daily-entry-nginx',
    )
    if https_installer:
        for token in expected_installer_tokens:
            if token not in https_installer:
                errors.append(f"{HTTPS_INSTALLER.relative_to(ROOT).as_posix()}: missing `{token}`")
        for token in (
            "INSTALL_DAILY_ENTRY_HTTPS",
            "DAILY_ENTRY_HTTPS_CONFIRM",
            "apply requires root",
            "another vhost already owns",
            "daily-entry-acme-temp",
            "remove_temporary_acme_allow",
            "ufw allow 443/tcp",
            "daily-entry-https.log",
            "daily-entry-https.error.log",
            "error_log ${https_error_log} info;",
            "log_format daily_entry_https_tls escape=json",
            "logrotate -d",
        ):
            if token not in https_installer:
                errors.append(f"{HTTPS_INSTALLER.relative_to(ROOT).as_posix()}: missing `{token}`")
        for forbidden in (
            "nginx -s stop",
            "systemctl stop nginx",
            "rm -rf /www",
            "return 301 https://",
            "ufw allow 80/tcp",
        ):
            if forbidden in https_installer:
                errors.append(
                    f"{HTTPS_INSTALLER.relative_to(ROOT).as_posix()}: forbidden host mutation `{forbidden}`"
                )

    if https_wrapper:
        for token in (
            "DAILY_ENTRY_HTTPS_CONFIRM",
            "INSTALL_DAILY_ENTRY_HTTPS",
            "DAILY_RUNTIME_SSH_HOST:-sc-root",
            "deploy/daily-entry/install_https.sh",
            "BatchMode=yes",
        ):
            if token not in https_wrapper:
                errors.append(
                    f"{HTTPS_WRAPPER.relative_to(ROOT).as_posix()}: missing `{token}`"
                )
    return errors


def main() -> int:
    errors = probe()
    if errors:
        print("[daily.runtime.entry.guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[daily.runtime.entry.guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
