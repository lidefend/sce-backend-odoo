"""P0 scenario binding for platform-scope native capability candidates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "platform_capability_scenarios.v1"
SOURCE = "smart_core.platform_capability_scenarios"
DEFAULT_MANIFEST = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "platform_capability_scenarios_v1.json"
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def load_platform_scenario_manifest(
    path: Path = DEFAULT_MANIFEST,
) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("platform capability scenario manifest must be an object")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unexpected platform capability scenario manifest schema")
    scenarios = payload.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("platform capability scenarios must be a non-empty array")
    keys: set[str] = set()
    menu_xmlids: set[str] = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("platform capability scenarios must be objects")
        key = _text(scenario.get("key"))
        label = _text(scenario.get("label"))
        if not key.startswith("platform.") or not label:
            raise ValueError("platform capability scenario identity is invalid")
        if key in keys:
            raise ValueError(f"duplicate platform capability scenario: {key}")
        keys.add(key)
        contract = _dict(scenario.get("contract"))
        if contract.get("kind") != "platform_scenario_contract":
            raise ValueError(f"scenario contract is missing: {key}")
        for menu_xmlid in _list(scenario.get("menu_xmlids")):
            normalized = _text(menu_xmlid)
            if not normalized or "." not in normalized:
                raise ValueError(f"scenario menu XMLID is invalid: {key}")
            if normalized in menu_xmlids:
                raise ValueError(
                    f"menu XMLID belongs to multiple platform scenarios: {normalized}"
                )
            menu_xmlids.add(normalized)
    return payload


def source_authority_contract() -> dict[str, Any]:
    return {
        "kind": "platform_capability_scenario_binding",
        "authority": SOURCE,
        "projection_only": True,
        "no_capability_ownership_transfer": True,
        "scope": "platform",
    }


def build_platform_scenario_contributions(
    rows: list[dict[str, Any]],
    *,
    catalog_scope: dict[str, Any] | None = None,
    manifest_path: Path = DEFAULT_MANIFEST,
) -> dict[str, Any]:
    """Bind native rows into the approved platform responsibility scenarios."""

    scope = _dict(catalog_scope)
    if _text(scope.get("mode")) != "platform":
        return {
            "scene_bindings": {},
            "platform_scenarios": [],
            "unbound_menu_xmlids": [],
            "scene_authority_available": False,
            "providers": [],
            "token_facts": {},
        }
    manifest = load_platform_scenario_manifest(manifest_path)
    scenarios = [
        dict(row) for row in _list(manifest.get("scenarios")) if isinstance(row, dict)
    ]
    by_menu_xmlid = {
        _text(menu_xmlid): scenario
        for scenario in scenarios
        for menu_xmlid in _list(scenario.get("menu_xmlids"))
        if _text(menu_xmlid)
    }
    scene_bindings: dict[str, list[dict[str, Any]]] = {}
    bound_by_scenario: dict[str, list[str]] = {
        _text(scenario.get("key")): [] for scenario in scenarios
    }
    unbound_menu_xmlids: list[str] = []
    for row in rows:
        menu_id = _int(row.get("menu_id"))
        menu_xmlid = _text(row.get("menu_xmlid"))
        if menu_id <= 0 or not menu_xmlid:
            continue
        scenario = by_menu_xmlid.get(menu_xmlid)
        if not scenario:
            unbound_menu_xmlids.append(menu_xmlid)
            continue
        scenario_key = _text(scenario.get("key"))
        path = _list(row.get("menu_path"))
        scene_bindings.setdefault(str(menu_id), []).append(
            {
                "entry_id": 0,
                "scenario_key": scenario_key,
                "scenario_name": _text(scenario.get("label")),
                "scenario_active": True,
                "scenario_sequence": _int(scenario.get("sequence"), 10),
                "sequence": _int(row.get("menu_sequence"), 10),
                "intent": _text(_dict(scenario.get("contract")).get("runtime_intent")),
                "center_key": _text(path[0]) if path else "",
                "center_name": _text(path[0]) if path else "",
                "source": SOURCE,
                "contract": dict(_dict(scenario.get("contract"))),
            }
        )
        bound_by_scenario[scenario_key].append(menu_xmlid)

    scenario_rows = []
    for scenario in scenarios:
        key = _text(scenario.get("key"))
        bound = sorted(bound_by_scenario.get(key) or [])
        contract_status = (
            "scenario_bound"
            if bound
            else "scenario_declared_without_native_entry"
        )
        scenario_rows.append(
            {
                "key": key,
                "label": _text(scenario.get("label")),
                "sequence": _int(scenario.get("sequence"), 10),
                "bound_menu_xmlids": bound,
                "bound_entry_count": len(bound),
                "contract": dict(_dict(scenario.get("contract"))),
                "contract_status": contract_status,
                "contract_status_label": (
                    "已场景化，可生成运行时契约"
                    if contract_status == "scenario_bound"
                    else "场景已声明，等待能力入口"
                ),
                "source": SOURCE,
            }
        )
    return {
        "scene_bindings": scene_bindings,
        "platform_scenarios": scenario_rows,
        "unbound_menu_xmlids": sorted(set(unbound_menu_xmlids)),
        "scene_authority_available": True,
        "providers": [
            {
                "module": "smart_core",
                "status": "ok",
                "source_module": SOURCE,
                "scope": "platform",
            }
        ],
        "token_facts": {
            "source": SOURCE,
            "platform_scenarios": scenario_rows,
            "unbound_menu_xmlids": sorted(set(unbound_menu_xmlids)),
        },
    }
