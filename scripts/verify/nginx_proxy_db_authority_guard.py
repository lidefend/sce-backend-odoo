#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The entry decides the namespace; it never lets a client pick a database.

ADR-007 batch C changed the mechanism this guard protects:

* the path prefix (``/t/<alias>`` or ``/platform-admin``) is the only selector;
* every client database hint (``X-Odoo-DB`` / ``X-DB`` / ``X-Odoo-DB-Locked`` /
  ``?db=``) is stripped at the entry and refused by Odoo as a conflict;
* the entry stamps the namespace, audience, route version and shared secret so
  Odoo can verify the request came through the single public face;
* the platform namespace is a declared two-layer hop: the serving entry face
  forwards ``/platform-admin/...`` unchanged, and only the platform duty face
  strips the prefix for its own Odoo (``SC_ENTRY_PLATFORM_STRIP``).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ops.daily_runtime_database_duty import runtime_route_maps  # noqa: E402

ENTRY = ROOT / "config/ops/daily_runtime_entry.v1.json"
DUTIES = ROOT / "config/ops/daily_runtime_database_duties.v1.json"
TEMPLATE = ROOT / "config/nginx/templates/default.conf.template"
COMPOSE = ROOT / "docker-compose.yml"
RENDERER = ROOT / "scripts/render_nginx_conf.sh"
DUTY_STACK = ROOT / "config/ops/daily_runtime_duty_stack.yml"
DUTY_ENV = ROOT / "config/ops/daily_runtime_duty_stack.env"
LOCAL_ROUTE_MAP = ROOT / "config/nginx/local.routes.map.conf"
LEGACY_LITERAL_CONF = ROOT / "config/nginx/conf.d/default.conf"

PATH_MAP = "map $uri $sc_path_ns {"
TENANT_RULE = "~^/t/([a-z0-9][a-z0-9-]*)(/|$)  $1;"
PLATFORM_RULE = "~^/platform-admin(/|$)               platform;"
AUDIENCE_MAP = "map $sc_path_ns $sc_ns_audience {"
UPSTREAM_MAP = "map $sc_path_ns $sc_proxy_upstream {"
ALIAS_MAP = "map $sc_path_ns $sc_declared_ns {"
ROUTE_MAP_INCLUDE = "include /etc/nginx/sc-routes/routes.map.conf;"

ROUTE_MAP_PATH = "/etc/nginx/sc-routes/routes.map.conf"
ROUTE_MAP_MOUNT = "${ROUTE_MAP_FILE}:" + ROUTE_MAP_PATH + ":ro"
LOCAL_ROUTE_MAP_MOUNT = (
    "./config/nginx/local.routes.map.conf:" + ROUTE_MAP_PATH + ":ro"
)
LOCAL_ROUTE_ALIASES = {
    "clean": ("odoo:8069", "tenant"),
    "demo": ("odoo:8069", "tenant"),
    "platform": ("odoo:8069", "platform-admin"),
}
EMPTY_DB_HEADER = 'proxy_set_header X-Odoo-DB         "";'
NAMESPACE_HEADER = "proxy_set_header X-SC-Namespace"
SECRET_HEADER = "proxy_set_header X-SC-Entry-Secret"
VERSION_HEADER = "proxy_set_header X-SC-Route-Version"
MISSING_REFUSAL = 'return 400 \'{"error":"NS_NAMESPACE_REQUIRED"}\';'
ROOT_API_REFUSAL = re.compile(
    r"location /api/ \{[^}]*return 400 '\{\"error\":\"NS_NAMESPACE_REQUIRED\"\}'",
    re.S,
)
HINT_REFUSAL = 'return 409 \'{"error":"NS_DATABASE_HINT_CONFLICT"}\';'
TENANT_FALLBACK = "location ~ ^/t/ {"
UNKNOWN_NAMESPACE_REFUSAL = 'return 404 \'{"error":"NS_UNKNOWN_NAMESPACE"}\';'
VARIABLE_PROXY_PASSES = (
    "proxy_pass http://$sc_entry_upstream;",
    "proxy_pass http://$sc_proxy_upstream;",
)
# These variables may only appear as the *key* of a detection map.  Using them
# as a header value or an upstream would make a client hint a routing input.
HINT_VARIABLES = ("$http_x_odoo_database", "$http_x_odoo_db", "$http_x_db", "$arg_db", "$sc_proxy_db")
HEADER_HINT_MAP = 'map "$http_x_odoo_database:$http_x_odoo_db:$http_x_db:$http_x_odoo_db_locked" $sc_client_db_header_present {'
QUERY_HINT_MAP = "map $arg_db $sc_client_db_query_present {"
HINT_DETECTION_MAPS = {
    HEADER_HINT_MAP: ("header", '":::" 0'),
    QUERY_HINT_MAP: ("query", '"" 0'),
}
COOKIE_PATH_MAP = "map $sc_entry_cookie_scope $sc_proxy_cookie_path {"
PUBLIC_COOKIE_PATH_MAP = "map $request_uri $sc_entry_cookie_path {"
COOKIE_PATH_REWRITE = "proxy_cookie_path / $sc_proxy_cookie_path;"
COOKIE_PATH_DOUBLE_REWRITE = "proxy_cookie_path / $sc_entry_cookie_path;"
PLATFORM_STRIP_GUARD = 'if ($sc_entry_platform_strip = "1") {'
PLATFORM_API_REWRITE = "rewrite ^/platform-admin(/api/.*)$ $1 break;"
PLATFORM_WEB_REWRITE = "rewrite ^/platform-admin(/.*)$ $1 break;"
PLATFORM_STRIP_BLOCK = re.compile(
    r'if \(\$sc_entry_platform_strip = "1"\) \{\s*\n(?P<body>.*?)\n\s*\}', re.S
)
COMPOSE_REQUIRED = (
    "SC_PROXY_DEFAULT_UPSTREAM:",
    "SC_PROXY_PLATFORM_UPSTREAM:",
    "SC_DECLARED_NAMESPACE_ALIASES: ${SC_DECLARED_NAMESPACE_ALIASES:-demo}",
    "SC_ENTRY_SHARED_SECRET:",
    "SC_ENTRY_ROUTE_VERSION:",
    "SC_ENTRY_PLATFORM_STRIP:",
)
NGINX_STACK_ENV = (
    "SC_PROXY_DEFAULT_UPSTREAM",
    "SC_PROXY_PLATFORM_UPSTREAM",
    "SC_DECLARED_NAMESPACE_ALIASES",
    "SC_ENTRY_SHARED_SECRET",
    "SC_ENTRY_ROUTE_VERSION",
    "SC_ENTRY_PLATFORM_STRIP",
    "SC_ENTRY_COOKIE_SCOPE",
    "ROUTE_MAP_FILE",
)
STACK_RETIRED = (
    "SC_PROXY_DEFAULT_DB",
    "SC_PROXY_PLATFORM_DB",
    "SC_PROXY_ALLOWED_DB_PATTERN",
)
ENV_REQUIRED = (
    "SC_PROXY_DEFAULT_UPSTREAM=@SC_PROXY_DEFAULT_UPSTREAM@",
    "SC_PROXY_PLATFORM_UPSTREAM=@SC_PROXY_PLATFORM_UPSTREAM@",
    "SC_DECLARED_NAMESPACE_ALIASES=\"@SC_DECLARED_NAMESPACE_ALIASES@\"",
    "SC_ENTRY_SHARED_SECRET=@SC_ENTRY_SHARED_SECRET@",
    "SC_ENTRY_ROUTE_VERSION=@SC_ENTRY_ROUTE_VERSION@",
    "SC_ENTRY_PLATFORM_STRIP=@SC_ENTRY_PLATFORM_STRIP@",
    "SC_ENTRY_COOKIE_SCOPE=@SC_ENTRY_COOKIE_SCOPE@",
    "ROUTE_MAP_FILE=@ROUTE_MAP_FILE@",
)


def _read(path: Path, errors: list[str]) -> str:
    if not path.is_file():
        errors.append(f"missing file: {path.relative_to(ROOT).as_posix()}")
        return ""
    return path.read_text(encoding="utf-8")


# Quoted JSON and environment substitutions contain braces that do not
# delimit an Nginx block.
NGINX_SYNTAX = re.compile(
    r'''(?P<comment>\#[^\n]*)|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|'''
    r'''\$\{[A-Z_][A-Z0-9_]*\}|\\.|[{};]'''
)


def _nginx_directives(text: str) -> list[tuple[str, str | None]]:
    """Return directives and any attached blocks at the current depth."""
    directives = []
    depth = start = body_start = 0
    head = ""
    for match in NGINX_SYNTAX.finditer(text):
        token = match.group()
        if token == "{":
            if not depth:
                head = " ".join(text[start:match.start()].split())
                body_start = match.end()
            depth += 1
        elif token == "}":
            depth -= 1
            if depth < 0:
                raise ValueError("unexpected Nginx block end")
            if not depth:
                directives.append((head, text[body_start:match.start()]))
                start = match.end()
        elif token == ";" and not depth:
            directives.append((" ".join(text[start:match.start()].split()), None))
            start = match.end()
    if depth or text[start:].strip():
        raise ValueError("unfinished Nginx directive")
    return directives


def _check_nginx_service(duty_stack: str, errors: list[str]) -> None:
    label = "config/ops/daily_runtime_duty_stack.yml"
    try:
        nginx = yaml.safe_load(duty_stack)["services"]["nginx"]
        environment = nginx["environment"]
        volumes = nginx["volumes"]
    except (yaml.YAMLError, KeyError, TypeError):
        errors.append(f"{label}: missing or invalid nginx service")
        return
    if not isinstance(environment, dict) or not isinstance(volumes, list):
        errors.append(f"{label}: invalid nginx environment or volumes")
        return
    mounts = [
        item for item in volumes
        if (isinstance(item, str) and item.split(":")[1:2] == [ROUTE_MAP_PATH])
        or (isinstance(item, dict) and item.get("target") == ROUTE_MAP_PATH)
    ]
    if mounts != [ROUTE_MAP_MOUNT]:
        errors.append(f"{label}: nginx requires the active read-only mount {ROUTE_MAP_MOUNT}")
    for name in NGINX_STACK_ENV:
        if environment.get(name) != "$" + "{" + name + "}":
            errors.append(f"{label}: nginx service must inject {name}")


def _map_rules(text: str, header: str) -> list[str] | None:
    blocks = re.findall(r"(?m)^" + re.escape(header) + r"([^}]*)}", text)
    if len(blocks) != 1:
        return None
    return [" ".join(rule.split()) for rule in blocks[0].strip().split(";") if rule.strip()]


def _read_route_maps() -> tuple[dict[str, str], dict[str, dict[str, tuple[str, str]]]]:
    entry = json.loads(ENTRY.read_text(encoding="utf-8"))
    duties = json.loads(DUTIES.read_text(encoding="utf-8"))
    rendered = runtime_route_maps(entry, duties)["maps"]
    serving = entry["public_entry"]["serving_duty"]
    upstreams = {route["duty"]: route["upstream"] for route in entry["routes"]}
    expected: dict[str, dict[str, tuple[str, str]]] = {duty["duty"]: {} for duty in duties["duties"]}
    for namespace in entry["namespace_routes"]["namespaces"]:
        if namespace.get("lifecycle_state", "active") != "active":
            continue
        duty = namespace["duty"]
        alias = namespace["alias"]
        audience = namespace.get("audience") or ("platform-admin" if alias == "platform" else "tenant")
        expected[serving][alias] = (upstreams[duty], audience)
        if duty != serving:
            expected[duty][alias] = ("odoo:8069", audience)
    return rendered, expected


def _check_route_maps(
    rendered: dict[str, str], expected: dict[str, dict[str, tuple[str, str]]], errors: list[str],
) -> None:
    if rendered.keys() != expected.keys():
        errors.append("generated route maps must match the declared duties")
    for duty, aliases in expected.items():
        text = rendered.get(duty, "")
        if not isinstance(text, str):
            errors.append(f"generated route map {duty}: missing text")
            continue
        selectors = [
            " ".join(TENANT_RULE.rstrip(";").split()),
            " ".join(PLATFORM_RULE.rstrip(";").split()),
            'default ""',
        ]
        rules = (
            (PATH_MAP, selectors, "path selector"),
            (ALIAS_MAP, ['default ""', *(f'"{alias}" "{alias}"' for alias in aliases)], "declared-alias whitelist"),
            (UPSTREAM_MAP, ['default ""', *(f'"{alias}" "{value[0]}"' for alias, value in aliases.items())], "namespace upstream"),
            (AUDIENCE_MAP, ["default tenant", *(f'"{alias}" "{value[1]}"' for alias, value in aliases.items())], "namespace audience"),
        )
        for header, entries, authority in rules:
            actual = _map_rules(text, header)
            if actual is None or sorted(actual) != sorted(entries):
                errors.append(f"generated route map {duty}: {authority} differs from the declaration")
        if any(hint in text for hint in HINT_VARIABLES):
            errors.append(f"generated route map {duty}: a client database hint is still a routing input")


def _check_local_route_map(compose_text, route_map_text, errors):
    """Validate the base local profile's static namespace maps."""

    label = "docker-compose.yml"
    try:
        nginx = yaml.safe_load(compose_text)["services"]["nginx"]
        mounts = nginx.get("volumes") or []
    except (yaml.YAMLError, KeyError, TypeError):
        errors.append(f"{label}: missing or invalid nginx service")
        mounts = []
    if LOCAL_ROUTE_MAP_MOUNT not in mounts:
        errors.append(f"{label}: nginx requires the local read-only mount {LOCAL_ROUTE_MAP_MOUNT}")

    label = "config/nginx/local.routes.map.conf"
    if not route_map_text.strip():
        errors.append(f"{label}: missing route map")
        return
    if PATH_MAP in route_map_text:
        errors.append(f"{label}: the template already owns {PATH_MAP!r}; the include must not duplicate it")
    aliases = sorted(LOCAL_ROUTE_ALIASES)
    expected = (
        (ALIAS_MAP, ['default ""', *(f'"{alias}" "{alias}"' for alias in aliases)], "declared-alias whitelist"),
        (
            UPSTREAM_MAP,
            ['default ""', *(f'"{alias}" "{LOCAL_ROUTE_ALIASES[alias][0]}"' for alias in aliases)],
            "namespace upstream",
        ),
        (
            AUDIENCE_MAP,
            ["default tenant", *(f'"{alias}" "{LOCAL_ROUTE_ALIASES[alias][1]}"' for alias in aliases)],
            "namespace audience",
        ),
    )
    for header, entries, authority in expected:
        actual = _map_rules(route_map_text, header)
        if actual is None or sorted(actual) != sorted(entries):
            errors.append(f"{label}: {authority} differs from the local profile contract")


def probe(
    *,
    template: str | None = None,
    compose: str | None = None,
    renderer: str | None = None,
    duty_stack: str | None = None,
    duty_env: str | None = None,
    local_route_map: str | None = None,
    route_maps: dict[str, str] | None = None,
    legacy_conf_exists: bool | None = None,
) -> list[str]:
    errors: list[str] = []
    template = _read(TEMPLATE, errors) if template is None else template
    compose = _read(COMPOSE, errors) if compose is None else compose
    renderer = _read(RENDERER, errors) if renderer is None else renderer
    duty_stack = _read(DUTY_STACK, errors) if duty_stack is None else duty_stack
    duty_env = _read(DUTY_ENV, errors) if duty_env is None else duty_env
    local_route_map = _read(LOCAL_ROUTE_MAP, errors) if local_route_map is None else local_route_map
    if legacy_conf_exists is None:
        legacy_conf_exists = LEGACY_LITERAL_CONF.exists()

    try:
        rendered, expected = _read_route_maps()
        _check_route_maps(rendered if route_maps is None else route_maps, expected, errors)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        errors.append(f"daily route map generation failed: {type(error).__name__}")

    if template:
        template = NGINX_SYNTAX.sub(lambda match: "" if match.lastgroup == "comment" else match.group(), template)
        serving_body = ""
        serving_directives = []
        try:
            directives = _nginx_directives(template)
            if (ROUTE_MAP_INCLUDE[:-1], None) not in directives:
                errors.append("config/nginx/templates/default.conf.template: the generated namespace route map must be included")
            servers = [
                (body, _nginx_directives(body))
                for head, body in directives if head == "server" and body is not None
            ]
            serving = [
                (body, statements) for body, statements in servers
                if any(statement.split()[:2] == ["listen", "80"] for statement, _ in statements)
            ]
            if len(serving) == 1:
                serving_body, serving_directives = serving[0]
            else:
                errors.append("config/nginx/templates/default.conf.template: expected one entry server listening on port 80")
        except ValueError as error:
            errors.append(f"config/nginx/templates/default.conf.template: {error}")
        for needle, reason in (
            (PATH_MAP, "the path namespace map must be declared"),
            (TENANT_RULE, "the /t/<alias> prefix must resolve to the alias"),
            (PLATFORM_RULE, "the /platform-admin prefix must resolve to the platform namespace"),
        ):
            if needle not in template:
                errors.append(f"config/nginx/templates/default.conf.template: {reason} (`{needle}`)")
        for line in template.splitlines():
            if not any(token in line for token in HINT_VARIABLES):
                continue
            if line.strip() in HINT_DETECTION_MAPS:
                continue
            errors.append(
                "config/nginx/templates/default.conf.template: a client database hint is still a routing "
                f"input (`{line.strip()}`)"
            )
        # nginx cannot lex a `{n,m}` regex quantifier in map keys or location
        # patterns; quoting does not help, and the failure only appears after
        # the container renders the template. Bound the alias length in the
        # resolver instead and keep the nginx pattern equivalent but brace-free.
        if re.search(r"\{\d+,\d*\}", template):
            errors.append(
                "config/nginx/templates/default.conf.template: nginx cannot parse a `{n,m}` regex "
                "quantifier; use an equivalent brace-free pattern and validate length in the resolver"
            )
        if template.count(EMPTY_DB_HEADER) < 8:
            errors.append(
                "config/nginx/templates/default.conf.template: every proxied location must blank "
                f"`X-Odoo-DB` (`{EMPTY_DB_HEADER}`)"
            )
        if template.count(NAMESPACE_HEADER) < 8:
            errors.append(
                "config/nginx/templates/default.conf.template: every proxied location must stamp "
                f"`X-SC-Namespace`"
            )
        if SECRET_HEADER not in template or VERSION_HEADER not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: the entry stamp must carry the shared secret "
                "and route version"
            )
        if MISSING_REFUSAL not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: a missing namespace must be refused with "
                "HTTP 400 `NS_NAMESPACE_REQUIRED`"
            )
        if not ROOT_API_REFUSAL.search(template):
            errors.append(
                "config/nginx/templates/default.conf.template: the namespace-less `/api/` entry must be "
                "refused with HTTP 400 `NS_NAMESPACE_REQUIRED`, not served the SPA fallback"
            )
        for needle in VARIABLE_PROXY_PASSES:
            if needle not in template:
                errors.append(
                    "config/nginx/templates/default.conf.template: proxied locations must use the namespace upstream"
                )
        for header, (hint, empty_rule) in HINT_DETECTION_MAPS.items():
            if _map_rules(template, header) != ["default 1", empty_rule]:
                errors.append(f"config/nginx/templates/default.conf.template: invalid database {hint} hint detection map")
            guard = f"if ($sc_client_db_{hint}_present)"
            blocks = [body for directive, body in serving_directives if directive == guard and body is not None]
            if len(blocks) != 1 or _nginx_directives(blocks[0]) != [(HINT_REFUSAL[:-1], None)]:
                errors.append(
                    f"config/nginx/templates/default.conf.template: a database {hint} hint must be refused with "
                    "HTTP 409 `NS_DATABASE_HINT_CONFLICT`"
                )
        if "$http_x_odoo_database" not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: the declared `X-Odoo-Database` hint must "
                "be detected, not silently ignored"
            )
        # The platform namespace crosses two nginx faces.  Only the serving face
        # may map `Path=/` to the public prefix; the duty face must leave the
        # path unchanged or the browser receives `/platform-admin/platform-admin/`.
        local_maps = r"(?m)^[ \t]*map\s+\$sc_path_ns\s+\$(?:sc_declared_ns|sc_proxy_upstream|sc_ns_audience)\s+\{"
        if re.search(local_maps, template):
            errors.append("the template must use the generated namespace maps without local overrides")
        public_cookie_paths = [
            r"~^/t/([a-z0-9][a-z0-9-]*)(?:/|\?|$) /t/$1/",
            r"~^/platform-admin(?:/|\?|$) /platform-admin/",
            "default /",
        ]
        if (_map_rules(template, PUBLIC_COOKIE_PATH_MAP) != public_cookie_paths
                or _map_rules(template, COOKIE_PATH_MAP) != ["default $sc_entry_cookie_path", '"1" /']
                or ('set $sc_entry_cookie_scope "${SC_ENTRY_COOKIE_SCOPE}"', None) not in serving_directives
                or COOKIE_PATH_REWRITE not in serving_body):
            errors.append(
                "config/nginx/templates/default.conf.template: the session cookie path must be scoped "
                "through the declared serving/private cookie scope"
            )
        if COOKIE_PATH_DOUBLE_REWRITE in template:
            errors.append(
                "config/nginx/templates/default.conf.template: both nginx faces rewrite the cookie path; "
                "the platform hop would double the namespace prefix"
            )
        if not re.search(r"server\s*\{[^}]*absolute_redirect off;", template):
            errors.append(
                "config/nginx/templates/default.conf.template: the bare-root redirect must set "
                "`absolute_redirect off` at server level, or the public port is dropped from Location"
            )
        if not re.search(r"server\s*\{[^}]*default_type application/json;", template):
            errors.append(
                "config/nginx/templates/default.conf.template: refusals must default to "
                "`application/json` at server level"
            )
        if TENANT_FALLBACK not in template or UNKNOWN_NAMESPACE_REFUSAL not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: an illegal `/t/` prefix must be refused "
                "with HTTP 404 `NS_UNKNOWN_NAMESPACE`, never served the SPA fallback"
            )
        if "$sc_declared_ns" not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: every tenant route must gate on the "
                "rendered declared-alias whitelist, never on the alias-shaped path alone"
            )
        if "SC_ENTRY_PLATFORM_STRIP" not in template or PLATFORM_STRIP_GUARD not in template:
            errors.append(
                "config/nginx/templates/default.conf.template: the platform two-layer hop must be declared "
                "with `SC_ENTRY_PLATFORM_STRIP`"
            )
        blocks = [match.group("body") for match in PLATFORM_STRIP_BLOCK.finditer(template)]
        guarded_rewrites = sum(block.count("rewrite ^/platform-admin") for block in blocks)
        declared_rewrites = template.count("rewrite ^/platform-admin")
        if guarded_rewrites != declared_rewrites or not declared_rewrites:
            errors.append(
                "config/nginx/templates/default.conf.template: every platform rewrite must sit inside the "
                "`SC_ENTRY_PLATFORM_STRIP` guard (the entry face must not strip the platform prefix)"
            )
        else:
            joined = "\n".join(blocks)
            for rewrite, reason in (
                (PLATFORM_API_REWRITE, "the platform API prefix must be stripped by the duty face"),
                (PLATFORM_WEB_REWRITE, "the platform web faces must be stripped by the duty face"),
            ):
                if rewrite not in joined:
                    errors.append(
                        f"config/nginx/templates/default.conf.template: {reason} (`{rewrite}`)"
                    )
    if compose:
        _check_local_route_map(compose, local_route_map, errors)
        for needle in COMPOSE_REQUIRED:
            if needle not in compose:
                errors.append(f"docker-compose.yml: nginx/odoo environment must inject `{needle}`")
        if "SC_PROXY_DEFAULT_DB:" in compose:
            errors.append("docker-compose.yml: the database-name injection must be retired")
        if "SC_PROXY_ALLOWED_DB_PATTERN:" in compose:
            errors.append("docker-compose.yml: the allowed-database pattern must be retired")
    if renderer:
        if "SC_ENTRY_SHARED_SECRET" not in renderer or "SC_ENTRY_ROUTE_VERSION" not in renderer:
            errors.append("scripts/render_nginx_conf.sh: the entry stamp variables must be substituted")
        if "SC_ENTRY_PLATFORM_STRIP" not in renderer:
            errors.append(
                "scripts/render_nginx_conf.sh: the platform two-layer hop variable must be substituted"
            )
        if "odooDb" in renderer:
            errors.append("scripts/render_nginx_conf.sh: runtime-config must not publish a database name")
        if '"entryContract":"v2"' not in renderer:
            errors.append("scripts/render_nginx_conf.sh: runtime-config must publish the v2 entry contract")
    if duty_stack:
        _check_nginx_service(duty_stack, errors)
        for retired in STACK_RETIRED:
            if retired in duty_stack:
                errors.append(
                    "config/ops/daily_runtime_duty_stack.yml: the database selector must be retired "
                    f"(`{retired}`)"
                )
    if duty_env:
        for needle in ENV_REQUIRED:
            if needle not in duty_env:
                errors.append(
                    "config/ops/daily_runtime_duty_stack.env: the duty env template must declare "
                    f"`{needle}`"
                )
        for retired in STACK_RETIRED:
            if retired + "=" in duty_env:
                errors.append(
                    "config/ops/daily_runtime_duty_stack.env: the database selector must be retired "
                    f"(`{retired}`)"
                )
    if legacy_conf_exists:
        errors.append(
            "config/nginx/conf.d/default.conf exists and would shadow the templated entry"
        )
    return errors


def main() -> int:
    errors = probe()
    if errors:
        print("FAIL nginx_proxy_db_authority_guard")
        for item in errors:
            print(f" - {item}")
        return 1
    print("OK nginx_proxy_db_authority_guard: path namespace is the only database selector")
    return 0


if __name__ == "__main__":
    sys.exit(main())
