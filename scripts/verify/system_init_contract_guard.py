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
