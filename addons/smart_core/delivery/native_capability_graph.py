"""Pure native capability discovery and relation graph for auto-scene work.

This module deliberately does not query Odoo. Runtime collectors must provide a
normalized snapshot made of installed model, field, action, view, menu and scene
claim facts. Keeping the derivation pure makes identity, ambiguity and
relationship rules testable without a database.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from typing import Any, Iterable, Mapping


SCHEMA_VERSION = "auto_scene.native_capability_graph.v1"

ACTION_FAMILY_BY_TYPE = {
    "ir.actions.act_window": "window_action",
    "ir.actions.server": "server_action",
    "ir.actions.client": "client_action",
    "ir.actions.report": "report_action",
    "ir.actions.act_url": "url_action",
}

RELATION_STRENGTH_BY_TYPE = {
    "many2one": "strong",
    "one2many": "strong",
    "many2many": "medium",
    "many2one_reference": "weak",
    "reference": "weak",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _rows(payload: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    value = payload.get(key) if isinstance(payload, Mapping) else None
    if not isinstance(value, list):
        return []
    return [dict(row) for row in value if isinstance(row, Mapping)]


def _module_from_xmlid(xmlid: str) -> str:
    return xmlid.partition(".")[0] if "." in xmlid else ""


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_field(model: str, field: Mapping[str, Any]) -> dict[str, Any]:
    field_type = _text(field.get("type")).lower()
    return {
        "model": model,
        "name": _text(field.get("name")),
        "type": field_type,
        "comodel_name": _text(field.get("comodel_name")),
        "inverse_name": _text(field.get("inverse_name")),
        "relation": _text(field.get("relation")),
        "required": bool(field.get("required")),
        "readonly": bool(field.get("readonly")),
        "store": field.get("store") is not False,
        "company_dependent": bool(field.get("company_dependent")),
    }


def normalize_native_facts(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalize an installed-fact snapshot without adding inferred fields."""
    payload = snapshot if isinstance(snapshot, Mapping) else {}
    models = []
    for raw in _rows(payload, "models"):
        model = _text(raw.get("model") or raw.get("name"))
        if not model:
            continue
        fields = [
            row
            for row in (
                _normalize_field(model, field)
                for field in raw.get("fields") or []
                if isinstance(field, Mapping)
            )
            if row["name"]
        ]
        models.append({
            "model": model,
            "module": _text(raw.get("module")),
            "transient": bool(raw.get("transient")),
            "abstract": bool(raw.get("abstract")),
            "fields": sorted(fields, key=lambda row: row["name"]),
        })

    actions = []
    for raw in _rows(payload, "actions"):
        xmlid = _text(raw.get("xmlid"))
        actions.append({
            "xmlid": xmlid,
            "module": _text(raw.get("module")) or _module_from_xmlid(xmlid),
            "action_type": _text(raw.get("action_type") or raw.get("type")),
            "model": _text(raw.get("model") or raw.get("res_model")),
            "view_modes": sorted({
                _text(mode).lower()
                for mode in raw.get("view_modes") or []
                if _text(mode)
            }),
            "view_xmlids": sorted({
                _text(xmlid)
                for xmlid in raw.get("view_xmlids") or []
                if _text(xmlid)
            }),
            "acl_summary": dict(raw.get("acl_summary") or {}),
        })

    menus = []
    for raw in _rows(payload, "menus"):
        xmlid = _text(raw.get("xmlid"))
        menus.append({
            "xmlid": xmlid,
            "module": _text(raw.get("module")) or _module_from_xmlid(xmlid),
            "parent_xmlid": _text(raw.get("parent_xmlid")),
            "action_xmlid": _text(raw.get("action_xmlid")),
            "sequence": int(raw.get("sequence") or 0),
            "active": raw.get("active") is not False,
        })

    views = []
    for raw in _rows(payload, "views"):
        xmlid = _text(raw.get("xmlid"))
        views.append({
            "xmlid": xmlid,
            "module": _text(raw.get("module")) or _module_from_xmlid(xmlid),
            "model": _text(raw.get("model")),
            "view_type": _text(raw.get("view_type") or raw.get("type")).lower(),
        })

    claims = []
    for raw in _rows(payload, "scene_claims"):
        claims.append({
            "scene_key": _text(raw.get("scene_key") or raw.get("key")),
            "identity_owner": bool(raw.get("identity_owner")),
            "alias_of": _text(raw.get("alias_of")),
            "action_xmlid": _text(raw.get("action_xmlid")),
            "menu_xmlid": _text(raw.get("menu_xmlid")),
            "model": _text(raw.get("model")),
            "view_mode": _text(raw.get("view_mode")).lower(),
        })

    return {
        "schema": SCHEMA_VERSION,
        "models": sorted(models, key=lambda row: row["model"]),
        "actions": sorted(actions, key=lambda row: (row["xmlid"], row["action_type"])),
        "menus": sorted(menus, key=lambda row: (row["xmlid"], row["sequence"])),
        "views": sorted(views, key=lambda row: row["xmlid"]),
        "scene_claims": sorted(
            claims,
            key=lambda row: (
                row["scene_key"],
                row["action_xmlid"],
                row["menu_xmlid"],
                row["model"],
                row["view_mode"],
            ),
        ),
    }


def native_fact_fingerprint(snapshot: Mapping[str, Any] | None) -> str:
    return _canonical_sha256(normalize_native_facts(snapshot))


def build_atomic_capabilities(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Build atomic candidates while retaining every source fact and reason code."""
    facts = normalize_native_facts(snapshot)
    menus_by_action: dict[str, list[str]] = defaultdict(list)
    for menu in facts["menus"]:
        if menu["action_xmlid"]:
            menus_by_action[menu["action_xmlid"]].append(menu["xmlid"])

    capabilities = []
    diagnostics = []
    for action in facts["actions"]:
        action_xmlid = action["xmlid"]
        if not action_xmlid:
            diagnostics.append({
                "reason_code": "NATIVE_IDENTITY_INCOMPLETE",
                "subject": "action",
                "detail": "action XMLID is required",
            })
            continue
        family = ACTION_FAMILY_BY_TYPE.get(action["action_type"], "unsupported")
        reason_codes = []
        if family == "unsupported":
            reason_codes.append("ACTION_TYPE_UNSUPPORTED")
        if family == "window_action" and not action["model"]:
            reason_codes.append("MODEL_NOT_FOUND")
        capabilities.append({
            "capability_key": "native:%s:%s" % (family, action_xmlid),
            "capability_family": family,
            "action_xmlid": action_xmlid,
            "module": action["module"],
            "model": action["model"],
            "view_modes": list(action["view_modes"]),
            "view_xmlids": list(action["view_xmlids"]),
            "menu_xmlids": sorted(menus_by_action.get(action_xmlid, [])),
            "acl_summary": dict(action["acl_summary"]),
            "maturity": "DISCOVERED" if not reason_codes else "REJECTED",
            "reason_codes": reason_codes,
            "evidence": [
                {"source": "action", "ref": action_xmlid},
                *[
                    {"source": "menu", "ref": menu_xmlid}
                    for menu_xmlid in sorted(menus_by_action.get(action_xmlid, []))
                ],
                *[
                    {"source": "view", "ref": view_xmlid}
                    for view_xmlid in action["view_xmlids"]
                ],
            ],
        })

    for menu in facts["menus"]:
        if menu["action_xmlid"] or not menu["xmlid"]:
            continue
        capabilities.append({
            "capability_key": "native:navigation_container:%s" % menu["xmlid"],
            "capability_family": "navigation_container",
            "action_xmlid": "",
            "module": menu["module"],
            "model": "",
            "view_modes": [],
            "view_xmlids": [],
            "menu_xmlids": [menu["xmlid"]],
            "acl_summary": {},
            "maturity": "DISCOVERED",
            "reason_codes": [],
            "evidence": [{"source": "menu", "ref": menu["xmlid"]}],
        })

    return {
        "schema": SCHEMA_VERSION,
        "fact_fingerprint": _canonical_sha256(facts),
        "capabilities": sorted(capabilities, key=lambda row: row["capability_key"]),
        "diagnostics": sorted(
            diagnostics,
            key=lambda row: (row["reason_code"], row.get("ref", ""), row.get("detail", "")),
        ),
    }


def _edge(
    edge_type: str,
    source: str,
    target: str,
    *,
    proof: Mapping[str, Any],
    strength: str = "structural",
) -> dict[str, Any]:
    return {
        "type": edge_type,
        "source": source,
        "target": target,
        "strength": strength,
        "proof": dict(proof),
    }


def build_relation_graph(
    snapshot: Mapping[str, Any] | None,
    *,
    capabilities: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a deterministic graph with a proof on every edge."""
    facts = normalize_native_facts(snapshot)
    atomic = (
        [dict(row) for row in capabilities or []]
        if capabilities is not None
        else build_atomic_capabilities(snapshot)["capabilities"]
    )
    nodes: set[tuple[str, str]] = set()
    edges = []
    diagnostics = []
    model_fields = {
        model["model"]: {field["name"] for field in model["fields"]}
        for model in facts["models"]
    }

    for model in facts["models"]:
        model_id = "model:%s" % model["model"]
        nodes.add(("model", model["model"]))
        for field in model["fields"]:
            field_id = "field:%s.%s" % (model["model"], field["name"])
            nodes.add(("field", "%s.%s" % (model["model"], field["name"])))
            edges.append(_edge(
                "model_has_field",
                model_id,
                field_id,
                proof={"model": model["model"], "field": field["name"]},
            ))
            if not field["comodel_name"]:
                continue
            nodes.add(("model", field["comodel_name"]))
            if field["comodel_name"] not in model_fields:
                diagnostics.append({
                    "reason_code": "COMODEL_NOT_FOUND",
                    "model": model["model"],
                    "field": field["name"],
                    "comodel_name": field["comodel_name"],
                })
            inverse_resolved = bool(
                field["inverse_name"]
                and field["inverse_name"] in model_fields.get(field["comodel_name"], set())
            )
            strength = RELATION_STRENGTH_BY_TYPE.get(field["type"], "weak")
            if field["type"] == "one2many" and not inverse_resolved:
                strength = "weak"
                diagnostics.append({
                    "reason_code": "INVERSE_FIELD_NOT_FOUND",
                    "model": model["model"],
                    "field": field["name"],
                    "comodel_name": field["comodel_name"],
                    "inverse_name": field["inverse_name"],
                })
            edges.append(_edge(
                "field_targets_model",
                field_id,
                "model:%s" % field["comodel_name"],
                strength=strength,
                proof={
                    "model": model["model"],
                    "field": field["name"],
                    "field_type": field["type"],
                    "comodel_name": field["comodel_name"],
                    "inverse_name": field["inverse_name"],
                    "relation": field["relation"],
                },
            ))
            if inverse_resolved:
                edges.append(_edge(
                    "field_has_inverse",
                    field_id,
                    "field:%s.%s" % (field["comodel_name"], field["inverse_name"]),
                    strength="strong",
                    proof={
                        "model": model["model"],
                        "field": field["name"],
                        "comodel_name": field["comodel_name"],
                        "inverse_name": field["inverse_name"],
                    },
                ))

    for action in facts["actions"]:
        action_xmlid = action["xmlid"]
        if not action_xmlid:
            continue
        nodes.add(("action", action_xmlid))
        if action["model"]:
            nodes.add(("model", action["model"]))
            edges.append(_edge(
                "action_targets_model",
                "action:%s" % action_xmlid,
                "model:%s" % action["model"],
                proof={
                    "action_xmlid": action_xmlid,
                    "action_type": action["action_type"],
                    "model": action["model"],
                },
            ))
        for view_xmlid in action["view_xmlids"]:
            nodes.add(("view", view_xmlid))
            edges.append(_edge(
                "action_uses_view",
                "action:%s" % action_xmlid,
                "view:%s" % view_xmlid,
                proof={"action_xmlid": action_xmlid, "view_xmlid": view_xmlid},
            ))

    for menu in facts["menus"]:
        menu_xmlid = menu["xmlid"]
        if not menu_xmlid:
            continue
        nodes.add(("menu", menu_xmlid))
        if menu["action_xmlid"]:
            nodes.add(("action", menu["action_xmlid"]))
            edges.append(_edge(
                "menu_opens_action",
                "menu:%s" % menu_xmlid,
                "action:%s" % menu["action_xmlid"],
                proof={
                    "menu_xmlid": menu_xmlid,
                    "action_xmlid": menu["action_xmlid"],
                    "sequence": menu["sequence"],
                },
            ))

    for claim in facts["scene_claims"]:
        if not claim["scene_key"] or not claim["identity_owner"] or claim["alias_of"]:
            continue
        scene_id = "scene:%s" % claim["scene_key"]
        nodes.add(("scene", claim["scene_key"]))
        if claim["action_xmlid"]:
            edges.append(_edge(
                "scene_claims_native_target",
                scene_id,
                "action:%s" % claim["action_xmlid"],
                proof=dict(claim),
            ))
        if claim["menu_xmlid"]:
            edges.append(_edge(
                "scene_claims_native_target",
                scene_id,
                "menu:%s" % claim["menu_xmlid"],
                proof=dict(claim),
            ))
        if claim["model"]:
            edges.append(_edge(
                "scene_uses_model",
                scene_id,
                "model:%s" % claim["model"],
                proof=dict(claim),
            ))

    for capability in atomic:
        capability_key = _text(capability.get("capability_key"))
        if not capability_key:
            continue
        capability_id = "capability:%s" % capability_key
        nodes.add(("capability", capability_key))
        if capability.get("action_xmlid"):
            edges.append(_edge(
                "capability_uses_action",
                capability_id,
                "action:%s" % capability["action_xmlid"],
                proof={"capability_key": capability_key},
            ))
        if capability.get("model"):
            edges.append(_edge(
                "capability_uses_model",
                capability_id,
                "model:%s" % capability["model"],
                proof={"capability_key": capability_key},
            ))
        for menu_xmlid in capability.get("menu_xmlids") or []:
            edges.append(_edge(
                "capability_uses_menu",
                capability_id,
                "menu:%s" % menu_xmlid,
                proof={"capability_key": capability_key},
            ))

    edge_rows = sorted(
        edges,
        key=lambda row: (
            row["type"],
            row["source"],
            row["target"],
            row["strength"],
            json.dumps(row["proof"], sort_keys=True, default=str),
        ),
    )
    return {
        "schema": SCHEMA_VERSION,
        "fact_fingerprint": _canonical_sha256(facts),
        "graph_fingerprint": _canonical_sha256({
            "nodes": sorted(nodes),
            "edges": edge_rows,
        }),
        "nodes": [
            {"node_type": node_type, "key": key}
            for node_type, key in sorted(nodes)
        ],
        "edges": edge_rows,
        "diagnostics": sorted(
            diagnostics,
            key=lambda row: (
                row["reason_code"],
                row["model"],
                row["field"],
                row["comodel_name"],
            ),
        ),
    }


def resolve_scene_claim(
    snapshot: Mapping[str, Any] | None,
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve one capability to a unique canonical Scene claim, or fail closed."""
    facts = normalize_native_facts(snapshot)
    claims = [
        row
        for row in facts["scene_claims"]
        if row["scene_key"] and row["identity_owner"] and not row["alias_of"]
    ]
    action_xmlid = _text(capability.get("action_xmlid"))
    menu_xmlids = {
        _text(menu_xmlid)
        for menu_xmlid in capability.get("menu_xmlids") or []
        if _text(menu_xmlid)
    }
    model = _text(capability.get("model"))
    view_modes = {
        _text(view_mode).lower()
        for view_mode in capability.get("view_modes") or []
        if _text(view_mode)
    }

    candidates = set()
    for claim in claims:
        if action_xmlid and claim["action_xmlid"] == action_xmlid:
            candidates.add(claim["scene_key"])
            continue
        if menu_xmlids and claim["menu_xmlid"] in menu_xmlids:
            candidates.add(claim["scene_key"])
            continue
        if (
            model
            and claim["model"] == model
            and claim["view_mode"]
            and claim["view_mode"] in view_modes
        ):
            candidates.add(claim["scene_key"])

    if len(candidates) == 1:
        return {
            "status": "RESOLVED",
            "scene_key": next(iter(candidates)),
            "reason_codes": [],
            "candidates": sorted(candidates),
        }
    if len(candidates) > 1:
        return {
            "status": "AMBIGUOUS",
            "scene_key": "",
            "reason_codes": ["AMBIGUOUS_SCENE_CLAIM"],
            "candidates": sorted(candidates),
        }
    return {
        "status": "UNRESOLVED",
        "scene_key": "",
        "reason_codes": ["NO_PROVABLE_SCENE_CLAIM"],
        "candidates": [],
    }


def build_auto_scene_graph(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the A01/A02 artifact consumed by later Scene inference phases."""
    atomic = build_atomic_capabilities(snapshot)
    graph = build_relation_graph(snapshot, capabilities=atomic["capabilities"])
    resolutions = [
        {
            "capability_key": capability["capability_key"],
            **resolve_scene_claim(snapshot, capability),
        }
        for capability in atomic["capabilities"]
        if capability["capability_family"] != "navigation_container"
    ]
    return {
        "schema": SCHEMA_VERSION,
        "fact_fingerprint": atomic["fact_fingerprint"],
        "graph_fingerprint": graph["graph_fingerprint"],
        "capabilities": atomic["capabilities"],
        "diagnostics": atomic["diagnostics"],
        "scene_resolutions": sorted(
            resolutions,
            key=lambda row: (row["capability_key"], row["status"], row["scene_key"]),
        ),
        "graph": {
            "nodes": graph["nodes"],
            "edges": graph["edges"],
            "diagnostics": graph["diagnostics"],
        },
    }
