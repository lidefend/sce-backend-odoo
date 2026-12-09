#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "contracts" / "schemas" / "system-init.yaml"
SCHEMA_TS_PATH = ROOT / "frontend" / "packages" / "schema" / "src" / "index.ts"
DECODER_PATH = ROOT / "frontend" / "apps" / "web" / "src" / "app" / "systemInitContract.ts"
SESSION_PATH = ROOT / "frontend" / "apps" / "web" / "src" / "stores" / "session.ts"
HANDLER_PATH = ROOT / "addons" / "smart_core" / "handlers" / "system_init.py"
NESTED_TS_BINDINGS = {
    "SystemInitScenarioSurface": "scenarioSurface",
    "SystemInitVersion": "version",
}
CLIENT_LIFECYCLES = {"startup", "on_demand", "diagnostic", "extension"}
LOCAL_DECODER_BINDINGS = {
    "capabilities",
    "record_context",
    "page_contracts.pages.*.page_orchestration",
    "page_contracts.error_states",
    "scene_ready_contract",
    "navigation.route_authority",
    "navigation.scenario_surface",
}
CLIENT_CONSUMER_MODES = {"read", "stored_only"}


def _interface_fields(text: str, name: str) -> set[str]:
    marker = f"export interface {name} "
    start = text.find(marker)
    if start < 0:
        raise ValueError(f"interface not found: {name}")
    brace = text.find("{", start)
    depth = 0
    end = -1
    for index in range(brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                end = index
                break
    if end < 0:
        raise ValueError(f"interface body incomplete: {name}")
    body = text[brace + 1:end]
    fields: set[str] = set()
    depth = 0
    for line in body.splitlines():
        stripped = line.strip()
        if depth == 0:
            match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\??:", stripped)
            if match:
                fields.add(match.group(1))
        depth += line.count("{") - line.count("}")
    return fields


def executable_typescript_source(text: str) -> str:
    """Return executable TypeScript with comments and type declarations blanked."""
    chars = list(text)
    index = 0
    state = "code"
    while index < len(chars):
        current = chars[index]
        following = chars[index + 1] if index + 1 < len(chars) else ""
        if state == "code":
            if current == "/" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "line_comment"
                continue
            if current == "/" and following == "*":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "block_comment"
                continue
            if current in {"'", '"', "`"}:
                state = current
        elif state == "line_comment":
            if current == "\n":
                state = "code"
            else:
                chars[index] = " "
        elif state == "block_comment":
            if current == "*" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "code"
                continue
            if current != "\n":
                chars[index] = " "
        else:
            if current == "\\" and following:
                index += 2
                continue
            if current == state:
                state = "code"
        index += 1

    source = "".join(chars)

    def blank(start: int, end: int) -> None:
        nonlocal source
        source = source[:start] + "".join(
            "\n" if char == "\n" else " " for char in source[start:end]
        ) + source[end:]

    def matching_brace(start: int) -> int:
        depth = 0
        quote = ""
        cursor = start
        while cursor < len(source):
            char = source[cursor]
            if quote:
                if char == "\\":
                    cursor += 2
                    continue
                if char == quote:
                    quote = ""
            elif char in {"'", '"', "`"}:
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return cursor + 1
            cursor += 1
        return len(source)

    cursor = 0
    while True:
        match = re.search(r"\binterface\s+[A-Za-z_$][A-Za-z0-9_$]*(?:\s+extends\s+[^{]+)?\s*\{", source[cursor:])
        if not match:
            break
        start = cursor + match.start()
        brace = cursor + match.end() - 1
        end = matching_brace(brace)
        blank(start, end)
        cursor = end

    cursor = 0
    while True:
        match = re.search(r"\btype\s+[A-Za-z_$][A-Za-z0-9_$]*(?:\s*<[^;=]+>)?\s*=", source[cursor:])
        if not match:
            break
        start = cursor + match.start()
        scan = cursor + match.end()
        depths = {"{": 0, "[": 0, "(": 0, "<": 0}
        pairs = {"}": "{", "]": "[", ")": "(", ">": "<"}
        quote = ""
        end = len(source)
        while scan < len(source):
            char = source[scan]
            if quote:
                if char == "\\":
                    scan += 2
                    continue
                if char == quote:
                    quote = ""
            elif char in {"'", '"', "`"}:
                quote = char
            elif char in depths:
                depths[char] += 1
            elif char in pairs and depths[pairs[char]] > 0:
                depths[pairs[char]] -= 1
            elif char == ";" and not any(depths.values()):
                end = scan + 1
                break
            scan += 1
        blank(start, end)
        cursor = end
    return source


def _consumer_token_errors(relative: str, text: str, token: str) -> list[str]:
    if token not in executable_typescript_source(text):
        return [
            f"consumer token is missing from executable TypeScript in {relative}: {token}"
        ]
    return []


def client_boundary_errors(schema: dict, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    properties = set((schema.get("properties") or {}).keys())
    lifecycle = schema.get("x-sce-client-lifecycle") or {}
    if not isinstance(lifecycle, dict) or set(lifecycle) != CLIENT_LIFECYCLES:
        return [f"client lifecycle categories must be exactly {sorted(CLIENT_LIFECYCLES)}"]
    declared: dict[str, str] = {}
    for category, fields in lifecycle.items():
        if not isinstance(fields, list) or any(not isinstance(field, str) for field in fields):
            errors.append(f"client lifecycle {category} must be an array of field names")
            continue
        for field in fields:
            if field in declared:
                errors.append(
                    f"client lifecycle field {field} is declared in both "
                    f"{declared[field]} and {category}"
                )
            declared[field] = category
    missing = sorted(properties - set(declared))
    extra = sorted(set(declared) - properties)
    if missing:
        errors.append(f"schema fields missing client lifecycle disposition: {missing}")
    if extra:
        errors.append(f"client lifecycle declares unknown schema fields: {extra}")

    required = set(schema.get("required") or [])
    on_demand = set(lifecycle.get("on_demand") or [])
    required_on_demand = sorted(required & on_demand)
    if required_on_demand:
        errors.append(f"on-demand fields cannot be boot-required: {required_on_demand}")
    if declared.get("workspace_home") != "on_demand":
        errors.append("workspace_home must be classified as on_demand")
    preload_required = set((schema.get("x-sce-build-modes") or {}).get("preload", {}).get("required") or [])
    if "workspace_home" not in preload_required:
        errors.append("preload mode must require workspace_home")

    consumers = schema.get("x-sce-client-consumers") or {}
    backend_only = schema.get("x-sce-backend-only-dispositions") or {}
    if not isinstance(consumers, dict):
        return errors + ["x-sce-client-consumers must be an object"]
    if not isinstance(backend_only, dict):
        return errors + ["x-sce-backend-only-dispositions must be an object"]
    unknown_consumers = sorted(set(consumers) - properties)
    unknown_backend_only = sorted(set(backend_only) - properties)
    if unknown_consumers:
        errors.append(f"client consumers declare unknown schema fields: {unknown_consumers}")
    if unknown_backend_only:
        errors.append(f"backend-only dispositions declare unknown schema fields: {unknown_backend_only}")

    for field in sorted(properties):
        category = declared.get(field)
        field_consumers = consumers.get(field)
        disposition = backend_only.get(field)
        if field_consumers is not None:
            if not isinstance(field_consumers, list) or not field_consumers:
                errors.append(f"{field} client consumers must be a non-empty array")
                continue
            for index, entry in enumerate(field_consumers):
                if not isinstance(entry, dict) or set(entry) != {"path", "token", "mode"}:
                    errors.append(f"{field} consumer[{index}] must declare exactly path/token/mode")
                    continue
                relative = entry.get("path")
                token = entry.get("token")
                mode = entry.get("mode")
                if not isinstance(relative, str) or not relative or not isinstance(token, str) or not token:
                    errors.append(f"{field} consumer[{index}] path/token must be non-empty strings")
                    continue
                if mode not in CLIENT_CONSUMER_MODES:
                    errors.append(f"{field} consumer[{index}] mode must be one of {sorted(CLIENT_CONSUMER_MODES)}")
                    continue
                relative_path = Path(relative)
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    errors.append(f"{field} consumer path is invalid: {relative}")
                    continue
                candidate = root / relative_path
                if not candidate.is_file():
                    errors.append(f"{field} consumer path does not exist: {relative}")
                    continue
                errors.extend(
                    _consumer_token_errors(relative, candidate.read_text(encoding="utf-8"), token)
                )
        elif not isinstance(disposition, str) or not disposition.strip():
            errors.append(
                f"{field} must declare a client consumer or a backend-only disposition"
            )
        if category in {"startup", "on_demand"} and field_consumers is None:
            errors.append(f"{field} is {category} but has no declared client consumer")
        if category in {"startup", "on_demand"} and field in backend_only:
            errors.append(f"{field} is {category} and cannot be backend-only")
    session_path = root / SESSION_PATH.relative_to(ROOT)
    if session_path.is_file():
        errors.extend(
            backend_only_session_errors(schema, session_path.read_text(encoding="utf-8"))
        )
    return errors


def backend_only_session_errors(schema: dict, session_text: str) -> list[str]:
    errors: list[str] = []
    backend_only = schema.get("x-sce-backend-only-dispositions") or {}
    session_text = executable_typescript_source(session_text)
    aliases = {"result"}
    while True:
        discovered: set[str] = set()
        for alias in aliases:
            alias_pattern = (
                r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
                rf"\s*=\s*\(?\s*{re.escape(alias)}\b"
            )
            discovered.update(
                match.group(1) for match in re.finditer(alias_pattern, session_text)
            )
        additions = discovered - aliases
        if not additions:
            break
        aliases.update(additions)

    def destructured_fields(alias: str) -> set[str]:
        fields: set[str] = set()
        pattern = (
            rf"\b(?:const|let|var)\s*\{{([^{{}}]*)\}}\s*=\s*{re.escape(alias)}\b"
        )
        for match in re.finditer(pattern, session_text, flags=re.DOTALL):
            for item in match.group(1).split(","):
                key = item.split(":", 1)[0].split("=", 1)[0].strip()
                if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", key):
                    fields.add(key)
        return fields

    for field in sorted(backend_only):
        read = False
        escaped = re.escape(field)
        for alias in aliases:
            if field in destructured_fields(alias):
                read = True
                break
            escaped_alias = re.escape(alias)
            if re.search(rf"\b{escaped_alias}\s*\??\.\s*{escaped}\b", session_text):
                read = True
                break
            if re.search(
                rf"\b{escaped_alias}\s*\[\s*(['\"]){escaped}\1\s*\]",
                session_text,
            ):
                read = True
                break
        if read:
            errors.append(
                f"{field} is declared backend-only but Session reads result.{field}"
            )
    return errors


def json_schema_mode_rules(schema: dict) -> tuple[dict[str, dict[str, list[str]]], list[str]]:
    errors: list[str] = []
    rules: dict[str, dict[str, list[str]]] = {}
    for index, row in enumerate(schema.get("allOf") or []):
        if not isinstance(row, dict) or set(row) != {"if", "then"}:
            errors.append(f"allOf[{index}] must contain exactly if/then")
            continue
        condition = row.get("if") or {}
        properties = condition.get("properties") or {}
        mode_rule = properties.get("contract_mode") or {}
        mode = mode_rule.get("const")
        if not isinstance(mode, str) or mode in rules:
            errors.append(f"allOf[{index}] has an invalid or duplicate contract_mode")
            continue
        consequence = row.get("then") or {}
        if not isinstance(consequence, dict):
            errors.append(f"allOf[{index}].then must be an object")
            continue
        required = list(consequence.get("required") or [])
        forbidden: list[str] = []
        for item in consequence.get("allOf") or []:
            negative = item.get("not") if isinstance(item, dict) else None
            if not isinstance(negative, dict) or not isinstance(negative.get("required"), list):
                errors.append(f"allOf[{index}] contains an unsupported then condition")
                continue
            forbidden.extend(str(field) for field in negative["required"])
        if set(consequence) - {"required", "allOf"}:
            errors.append(f"allOf[{index}].then contains unsupported keys")
        rules[mode] = {
            "required": sorted(str(field) for field in required),
            "forbidden": sorted(forbidden),
        }
    return rules, errors


def mode_rule_errors(schema: dict) -> list[str]:
    json_rules, errors = json_schema_mode_rules(schema)
    declared = schema.get("x-sce-contract-modes") or {}
    normalized_declared = {
        str(mode): {
            "required": sorted(str(field) for field in (rule.get("required") or [])),
            "forbidden": sorted(str(field) for field in (rule.get("forbidden") or [])),
        }
        for mode, rule in declared.items()
        if isinstance(rule, dict)
    }
    if set(normalized_declared) != set(json_rules):
        errors.append(
            "contract mode declarations differ between JSON Schema allOf and "
            f"x-sce-contract-modes: schema={sorted(json_rules)} "
            f"declared={sorted(normalized_declared)}"
        )
    for mode in sorted(set(json_rules) & set(normalized_declared)):
        if json_rules[mode] != normalized_declared[mode]:
            errors.append(
                f"contract mode {mode} differs between JSON Schema allOf and "
                "x-sce-contract-modes"
            )
    return errors


def object_policy_errors(schema: dict) -> list[str]:
    errors: list[str] = []
    definitions = schema.get("$defs") or {}
    visited: set[int] = set()
    resolved_references: set[str] = set()

    def require_explicit(rule: dict, path: str) -> None:
        policy = rule.get("additionalProperties", "<missing>")
        if policy == "<missing>":
            errors.append(f"{path} must declare additionalProperties explicitly")
        elif not isinstance(policy, (bool, dict)):
            errors.append(f"{path}.additionalProperties must be boolean or a schema object")

    def check_reference(rule: dict, path: str) -> str | None:
        reference = rule.get("$ref")
        if not isinstance(reference, str):
            return None
        prefix = "#/$defs/"
        if not reference.startswith(prefix):
            errors.append(f"{path} uses unsupported schema reference {reference}")
            return ""
        name = reference[len(prefix):]
        definition = definitions.get(name)
        if not isinstance(definition, dict):
            errors.append(f"{path} references unknown definition {name}")
            return ""
        if name not in resolved_references:
            resolved_references.add(name)
            walk(definition, f"$defs.{name}")
        return name

    def walk(rule: dict, path: str) -> None:
        identity = id(rule)
        if identity in visited:
            return
        visited.add(identity)
        check_reference(rule, path)
        raw_type = rule.get("type")
        types = {raw_type} if isinstance(raw_type, str) else set(raw_type or [])
        if "object" in types or "additionalProperties" in rule or "patternProperties" in rule:
            require_explicit(rule, path)
        for container_name in ("$defs", "properties", "patternProperties"):
            container = rule.get(container_name)
            if not isinstance(container, dict):
                continue
            for name, child in container.items():
                if isinstance(child, dict):
                    if container_name == "$defs":
                        child_path = f"$defs.{name}"
                    elif container_name == "properties":
                        child_path = f"{path}.properties.{name}"
                    else:
                        child_path = f"{path}.{container_name}.{name}"
                    walk(child, child_path)
        items = rule.get("items")
        if isinstance(items, dict):
            walk(items, f"{path}.items")
        elif isinstance(items, list):
            for index, item in enumerate(items):
                if isinstance(item, dict):
                    walk(item, f"{path}.items[{index}]")
        for combination in ("allOf", "anyOf", "oneOf"):
            rows = rule.get(combination)
            if isinstance(rows, list):
                for index, child in enumerate(rows):
                    if isinstance(child, dict):
                        walk(child, f"{path}.{combination}[{index}]")
        not_rule = rule.get("not")
        if isinstance(not_rule, dict):
            walk(not_rule, f"{path}.not")
        additional = rule.get("additionalProperties")
        if isinstance(additional, dict):
            walk(additional, f"{path}.additionalProperties")

    for name, rule in (schema.get("properties") or {}).items():
        if not isinstance(rule, dict):
            continue
        walk(rule, f"$.{name}")
    for name, rule in definitions.items():
        if isinstance(rule, dict) and name not in resolved_references:
            walk(rule, f"$defs.{name}")
    return errors


def local_decoder_binding_errors(schema: dict, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    bindings = schema.get("x-sce-local-decoder-bindings") or {}
    if not isinstance(bindings, dict):
        return ["x-sce-local-decoder-bindings must be an object"]
    if set(bindings) != LOCAL_DECODER_BINDINGS:
        errors.append(
            "local decoder bindings must be exactly "
            f"{sorted(LOCAL_DECODER_BINDINGS)}; got {sorted(bindings)}"
        )
    for binding, rule in bindings.items():
        if not isinstance(rule, dict) or set(rule) != {"path", "tokens"}:
            errors.append(f"{binding} decoder binding must declare exactly path/tokens")
            continue
        relative = rule.get("path")
        tokens = rule.get("tokens")
        if (
            not isinstance(relative, str)
            or not relative
            or not isinstance(tokens, list)
            or not tokens
            or any(not isinstance(token, str) or not token for token in tokens)
        ):
            errors.append(f"{binding} decoder binding path/tokens are invalid")
            continue
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            errors.append(f"{binding} decoder path is invalid: {relative}")
            continue
        path = root / relative_path
        if not path.is_file():
            errors.append(f"{binding} decoder path does not exist: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        for token in tokens:
            errors.extend(_consumer_token_errors(relative, text, token))
    session_path = root / SESSION_PATH.relative_to(ROOT)
    session = session_path.read_text(encoding="utf-8")
    decode_index = session.find("decodeSystemInitResponse(await intentRequest")
    state_index = session.find("this.user = result.user")
    if decode_index < 0:
        errors.append("Session is missing startup decoder invocation")
    elif state_index < 0:
        errors.append("Session startup state commit boundary is missing")
    elif decode_index > state_index:
        errors.append("Session commits startup state before decoding the response")
    return errors


def collect_errors(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    schema_path = root / SCHEMA_PATH.relative_to(ROOT)
    schema_ts_path = root / SCHEMA_TS_PATH.relative_to(ROOT)
    decoder_path = root / DECODER_PATH.relative_to(ROOT)
    session_path = root / SESSION_PATH.relative_to(ROOT)
    handler_path = root / HANDLER_PATH.relative_to(ROOT)

    schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        errors.append(f"schema invalid: {exc}")
        return errors
    if schema.get("additionalProperties") is not False:
        errors.append("schema must reject undeclared top-level fields")
    properties = set((schema.get("properties") or {}).keys())
    required = set(schema.get("required") or [])
    missing_required = sorted(required - properties)
    if missing_required:
        errors.append(f"required fields missing properties: {missing_required}")
    forbidden_legacy = {"preload", "scene_governance", "scene_version", "intent_catalog", "intent_catalog_ref", "intents_meta"}
    leaked = sorted(properties & forbidden_legacy)
    if leaked:
        errors.append(f"retired/non-client top-level fields remain declared: {leaked}")
    if "startup_inspect" not in properties:
        errors.append("startup_inspect is not declared")
    build_modes = schema.get("x-sce-build-modes") or {}
    contract_modes = schema.get("x-sce-contract-modes") or {}
    if set(build_modes) != {"boot", "preload", "debug"}:
        errors.append(f"build mode contract must declare boot/preload/debug: {sorted(build_modes)}")
    if set(contract_modes) != {"user", "hud"}:
        errors.append(f"contract mode contract must declare user/hud: {sorted(contract_modes)}")

    try:
        app_fields = _interface_fields(schema_ts_path.read_text(encoding="utf-8"), "AppInitResponse")
    except ValueError as exc:
        errors.append(str(exc))
        app_fields = set()
    missing_ts = sorted(properties - app_fields)
    extra_ts = sorted(app_fields - properties)
    if missing_ts:
        errors.append(f"AppInitResponse missing schema fields: {missing_ts}")
    if extra_ts:
        errors.append(f"AppInitResponse declares fields absent from schema: {extra_ts}")
    schema_ts_text = schema_ts_path.read_text(encoding="utf-8")
    definitions = schema.get("$defs") or {}
    for interface_name, definition_name in NESTED_TS_BINDINGS.items():
        definition = definitions.get(definition_name) or {}
        schema_fields = set((definition.get("properties") or {}).keys())
        try:
            ts_fields = _interface_fields(schema_ts_text, interface_name)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if schema_fields != ts_fields:
            errors.append(
                f"{interface_name} nested fields differ from $defs.{definition_name}: "
                f"schema={sorted(schema_fields)} ts={sorted(ts_fields)}"
            )
    route_authority = definitions.get("routeAuthority") or {}
    route_source = ((route_authority.get("properties") or {}).get("source") or {})
    if route_source.get("const") != "delivery_engine.route_authority":
        errors.append("route_authority.source must remain delivery_engine.route_authority")
    scenario_nav = (
        ((definitions.get("scenarioSurface") or {}).get("properties") or {}).get("nav") or {}
    )
    if scenario_nav.get("type") != "array":
        errors.append("scenario_surface.nav must remain an array")
    errors.extend(client_boundary_errors(schema, root))
    errors.extend(mode_rule_errors(schema))
    errors.extend(object_policy_errors(schema))
    errors.extend(local_decoder_binding_errors(schema, root))

    decoder = decoder_path.read_text(encoding="utf-8")
    for required_text in (
        "SYSTEM_INIT_V2_CONTRACT.required",
        "SYSTEM_INIT_V2_CONTRACT.allowed",
        "SYSTEM_INIT_V2_CONTRACT.contractModes",
        "requireStructuredStartupCapabilities",
        "decodeRecordContextContract",
        "decodePageOrchestrationContract",
        "requireErrorStateContract",
        "normalizeRouteAuthorityContract",
        "parseScenarioSurface",
    ):
        errors.extend(
            _consumer_token_errors(
                "frontend/apps/web/src/app/systemInitContract.ts",
                decoder,
                required_text,
            )
        )
    session = session_path.read_text(encoding="utf-8")
    executable_session = executable_typescript_source(session)
    if "decodeSystemInitResponse(await intentRequest" not in executable_session:
        errors.append("session bootstrap does not decode system.init before applying state")
    if "result.startup_inspect?.scene_governance" not in executable_session:
        errors.append("session bootstrap does not consume debug scene_governance from startup_inspect")
    if "result.version.scene_version" not in executable_session:
        errors.append("session bootstrap does not consume version.scene_version")
    handler = handler_path.read_text(encoding="utf-8")
    if "require_valid_system_init_data(" not in executable_typescript_source(handler):
        errors.append("system.init handler does not validate the final response")

    generator_path = root / "scripts" / "contract" / "generate_system_init_contract.py"
    spec = importlib.util.spec_from_file_location("system_init_contract_generator", generator_path)
    if spec is None or spec.loader is None:
        errors.append("system-init generator cannot be loaded")
    else:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        schema_text = schema_path.read_text(encoding="utf-8")
        for relative, expected in (
            (
                "frontend/packages/schema/src/systemInitContract.generated.ts",
                module.render(schema_text, schema),
            ),
            (
                "addons/smart_core/core/system_init_contract_schema_generated.py",
                module.render_python(schema_text, schema),
            ),
        ):
            generated_path = root / relative
            actual = generated_path.read_text(encoding="utf-8") if generated_path.exists() else ""
            if actual != expected:
                errors.append(f"generated SystemInit contract is stale: {relative}")
    generated_ts = (
        root / "frontend/packages/schema/src/systemInitContract.generated.ts"
    ).read_text(encoding="utf-8")
    for governance_field in (
        "clientLifecycle",
        "clientConsumers",
        "backendOnlyDispositions",
    ):
        if governance_field in generated_ts:
            errors.append(
                f"governance-only {governance_field} must not enter the browser runtime constant"
            )
    return errors


def main() -> int:
    errors = collect_errors()
    if errors:
        print("[system_init_contract_guard] FAIL")
        for error in errors:
            print(f" - {error}")
        return 1
    print("[system_init_contract_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
