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
                if not isinstance(entry, dict) or set(entry) != {"path", "token"}:
                    errors.append(f"{field} consumer[{index}] must declare exactly path/token")
                    continue
                relative = entry.get("path")
                token = entry.get("token")
                if not isinstance(relative, str) or not relative or not isinstance(token, str) or not token:
                    errors.append(f"{field} consumer[{index}] path/token must be non-empty strings")
                    continue
                relative_path = Path(relative)
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    errors.append(f"{field} consumer path is invalid: {relative}")
                    continue
                candidate = root / relative_path
                if not candidate.is_file():
                    errors.append(f"{field} consumer path does not exist: {relative}")
                    continue
                if token not in candidate.read_text(encoding="utf-8"):
                    errors.append(f"{field} consumer token is missing from {relative}: {token}")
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
    for field in sorted(backend_only):
        if re.search(rf"\bresult\.{re.escape(field)}\b", session_text):
            errors.append(
                f"{field} is declared backend-only but Session reads result.{field}"
            )
        cast_pattern = (
            rf"result\s+as\s+AppInitResponse\s*&[^\n]*\b{re.escape(field)}\?:"
        )
        if re.search(cast_pattern, session_text):
            errors.append(
                f"{field} is declared backend-only but Session declares a client cast for it"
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

    def require_explicit(rule: dict, path: str) -> None:
        policy = rule.get("additionalProperties", "<missing>")
        if policy == "<missing>":
            errors.append(f"{path} must declare additionalProperties explicitly")
        elif not isinstance(policy, (bool, dict)):
            errors.append(f"{path}.additionalProperties must be boolean or a schema object")

    def check_reference(rule: dict, path: str) -> bool:
        reference = rule.get("$ref")
        if not isinstance(reference, str):
            return False
        prefix = "#/$defs/"
        if not reference.startswith(prefix):
            errors.append(f"{path} uses unsupported schema reference {reference}")
            return True
        name = reference[len(prefix):]
        definition = definitions.get(name)
        if not isinstance(definition, dict):
            errors.append(f"{path} references unknown definition {name}")
            return True
        require_explicit(definition, f"$defs.{name}")
        return True

    def check_property(rule: dict, path: str) -> None:
        if check_reference(rule, path):
            return
        raw_type = rule.get("type")
        types = {raw_type} if isinstance(raw_type, str) else set(raw_type or [])
        if "object" in types:
            require_explicit(rule, path)
        if "array" in types and isinstance(rule.get("items"), dict):
            item = rule["items"]
            item_type = item.get("type")
            item_types = {item_type} if isinstance(item_type, str) else set(item_type or [])
            if "object" in item_types or "$ref" in item:
                check_property(item, f"{path}.items")

    for name, rule in (schema.get("properties") or {}).items():
        if not isinstance(rule, dict):
            continue
        path = f"$.{name}"
        check_property(rule, path)
        if name == "startup_inspect":
            for child_name, child_rule in (rule.get("properties") or {}).items():
                if isinstance(child_rule, dict):
                    check_property(child_rule, f"{path}.{child_name}")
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
            if token not in text:
                errors.append(f"{binding} decoder token is missing from {relative}: {token}")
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
        if required_text not in decoder:
            errors.append(f"frontend decoder missing {required_text}")
    session = session_path.read_text(encoding="utf-8")
    if "decodeSystemInitResponse(await intentRequest" not in session:
        errors.append("session bootstrap does not decode system.init before applying state")
    if "result.startup_inspect?.scene_governance" not in session:
        errors.append("session bootstrap does not consume debug scene_governance from startup_inspect")
    if "result.version.scene_version" not in session:
        errors.append("session bootstrap does not consume version.scene_version")
    handler = handler_path.read_text(encoding="utf-8")
    if "require_valid_system_init_data(" not in handler:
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
