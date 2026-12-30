# -*- coding: utf-8 -*-
"""Resolve XML-owned product facts and their generated JSON projections.

The maintained source is ``data/product_policy_menu_sync.xml`` and is loaded
into the product policy by Odoo's data XML loader. JSON files are generated
transfer/verification artifacts and are never read as product facts.
"""
from __future__ import annotations

import ast
import copy
import importlib.util
from functools import lru_cache
from xml.etree import ElementTree
import json
import re
from pathlib import Path

SOURCE_PATH = (
    Path(__file__).resolve().parents[1] / "data/product_policy_menu_sync.xml"
)
GENERATED_SOURCE_PATH = SOURCE_PATH.with_name("product_menu_source.json")
CENTER_BASELINE_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "product_primary_center_baseline_v1.json"
)
_SCENE_IDENTITY_PATH = (
    Path(__file__).resolve().parents[2]
    / "smart_core"
    / "delivery"
    / "scene_identity.py"
)
_scene_identity_spec = importlib.util.spec_from_file_location(
    "sce_platform_scene_identity",
    _SCENE_IDENTITY_PATH,
)
_scene_identity = importlib.util.module_from_spec(_scene_identity_spec)
_scene_identity_spec.loader.exec_module(_scene_identity)
native_delegate_scene_key = _scene_identity.native_delegate_scene_key
_navigation_target_path = (
    Path(__file__).resolve().parents[2]
    / "smart_core"
    / "core"
    / "navigation_entry_target.py"
)
_navigation_target_spec = importlib.util.spec_from_file_location(
    "sce_platform_navigation_entry_target",
    _navigation_target_path,
)
_navigation_target = importlib.util.module_from_spec(_navigation_target_spec)
_navigation_target_spec.loader.exec_module(_navigation_target)
build_web_surface_entry_target = _navigation_target.build_web_surface_entry_target


@lru_cache(maxsize=1)
def center_identity_contract():
    """Load the P1-owned stable ten-center identity contract."""
    payload = json.loads(CENTER_BASELINE_PATH.read_text(encoding="utf-8"))
    if payload.get("schema") != "sce.product_primary_center_baseline.v1":
        raise ValueError("invalid product primary center baseline schema")
    centers = payload.get("primary_centers")
    if not isinstance(centers, list) or not centers:
        raise ValueError("product primary center baseline is empty")
    by_primary = {}
    by_legacy = {}
    normalized = []
    for raw in centers:
        if not isinstance(raw, dict):
            raise ValueError("product primary center row must be an object")
        primary_key = str(raw.get("key") or "").strip()
        stable_key = str(raw.get("stable_key") or "").strip()
        label = str(raw.get("name") or "").strip()
        if not primary_key or not stable_key or not label:
            raise ValueError("product primary center requires key, stable_key and name")
        if raw.get("navigation_placement") not in {"root", "scenario"}:
            raise ValueError(f"invalid navigation placement for product center: {primary_key}")
        if primary_key in by_primary:
            raise ValueError(f"duplicate product primary center key: {primary_key}")
        row = {
            **raw,
            "key": primary_key,
            "stable_key": stable_key,
            "center_key": stable_key,
            "group_key": stable_key,
            "name": label,
            "sequence": int(raw.get("sequence") or 10),
        }
        normalized.append(row)
        by_primary[primary_key] = row
        for alias in (
            primary_key,
            stable_key,
            label,
            str(raw.get("native_menu_xmlid") or "").strip(),
            f"construction.{label}",
            f"construction.{primary_key}",
            f"construction.center.{primary_key}",
        ):
            normalized_alias = str(alias or "").strip()
            if normalized_alias:
                by_legacy[normalized_alias] = row
    for transition in payload.get("legacy_center_transitions") or []:
        if not isinstance(transition, dict):
            continue
        source = str(transition.get("source") or "").strip()
        target = str(transition.get("target") or "").strip()
        if source and target and target in by_legacy:
            by_legacy[source] = by_legacy[target]
            by_legacy[f"construction.{source}"] = by_legacy[target]
    return {
        "schema": payload["schema"],
        "baseline_id": str(payload.get("baseline_id") or "").strip(),
        "centers": tuple(normalized),
        "by_primary": by_primary,
        "by_legacy": by_legacy,
    }


def center_identity(value):
    key = str(value or "").strip()
    return center_identity_contract()["by_legacy"].get(key) if key else None


def center_for_primary_key(key):
    return center_identity_contract()["by_primary"].get(str(key or "").strip())


def stable_center_key(value):
    center = center_identity(value)
    return str(center.get("stable_key") or "").strip() if center else ""

def load_raw_source(path=SOURCE_PATH):
    """Load canonical Odoo XML product facts without using Odoo ORM."""
    path = Path(path)
    if path.suffix.lower() != ".xml":
        raise ValueError("product facts must be loaded from Odoo XML")
    try:
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError) as exc:
        raise ValueError("invalid product fact XML: %s" % exc) from exc
    function = root.find(
        ".//function[@name='sync_construction_menu_product_policies']"
    )
    value = function.find("value") if function is not None else None
    raw = str(value.get("eval") or "").strip() if value is not None else ""
    if not raw:
        raise ValueError("product fact XML payload is missing")
    source = ast.literal_eval(raw)
    if not isinstance(source, dict):
        raise ValueError("product fact XML payload must contain one object")
    if source.get("schema") != "construction.product_menu_source.v1":
        raise ValueError("invalid product menu source schema")
    return source


def load_source(path=SOURCE_PATH):
    return resolve_native_source(load_raw_source(path))


def load_menu_release_states():
    """Read publication states from validated native menu bindings.

    ``load_source`` resolves and consumes the raw ``entries`` selection. Its
    consumers must read the resolved bindings rather than treating that removed
    input field as an empty publication. This projection grants no user access.
    """
    source = load_source()
    return {
        leaf["binding"]["menu_xmlid"]: leaf["binding"]["release_state"]
        for center in source["product_contract"]["centers"]
        for item in center["level_two"]
        for leaf in (item.get("children") or [item])
    }

def load_published_menu_release_projection(env, product_keys=None):
    """Return active publication states and the snapshot identities they used."""
    if env is None:
        raise ValueError("Published menu qualification requires an Odoo environment")
    from odoo.addons.smart_core.handlers.system_init import _load_platform_release_gate

    requested_keys = [
        str(item or "").strip()
        for item in (product_keys or ("construction.standard", "construction.preview"))
        if str(item or "").strip()
    ]
    gates = {
        product_key: _load_platform_release_gate(env, product_key=product_key)
        for product_key in requested_keys
    }
    states_by_product = {
        product_key: (
            dict(gate.get("menu_release_states") or {})
            if gate.get("applied")
            else {}
        )
        for product_key, gate in gates.items()
    }
    states = {}
    for product_key in requested_keys:
        inherited_state = "preview" if product_key.endswith(".preview") else None
        for key, state in states_by_product[product_key].items():
            states.setdefault(key, inherited_state or state)
    entry_centers = {}
    centers_by_product = {}
    product_centers = []
    for product_key in requested_keys:
        gate = gates[product_key]
        centers_by_product[product_key] = dict(gate.get("entry_centers") or {})
        if gate.get("applied"):
            for key, center in centers_by_product[product_key].items():
                entry_centers.setdefault(key, center)
            if not product_centers:
                product_centers = list(gate.get("product_centers") or [])
    snapshots = []
    for product_key in requested_keys:
        gate = gates[product_key]
        snapshots.append(
            {
                "product_key": product_key,
                "applied": bool(gate.get("applied")),
                "fail_closed": bool(gate.get("fail_closed")),
                "snapshot_id": int(gate.get("snapshot_id") or 0),
                "version": str(gate.get("version") or "").strip(),
                "fingerprint": str(gate.get("fingerprint") or "").strip(),
                "platform_db": str(gate.get("platform_db") or "").strip(),
                "reason": str(gate.get("reason") or "").strip(),
            }
        )
    return {
        "menu_release_states": states,
        "menu_release_states_by_product": states_by_product,
        "release_centers": entry_centers,
        "release_centers_by_product": centers_by_product,
        "product_centers": product_centers,
        "snapshots": snapshots,
        "standard_applied": bool(
            gates.get("construction.standard", {}).get("applied")
        ),
        "preview_applied": bool(
            gates.get("construction.preview", {}).get("applied")
        ),
        "applied_product_keys": [
            product_key
            for product_key in requested_keys
            if gates[product_key].get("applied")
        ],
    }


def load_published_menu_release_states(env):
    """Use the same active platform snapshots as navigation, never draft/seed.

    Standard-edition qualification can only come from its released snapshot.
    Preview-only entries stay preview even when a preview snapshot labels them
    released. Missing publication denies enablement; it never falls back to JSON.
    """
    return load_published_menu_release_projection(env)["menu_release_states"]


def native_facts(module_root=None, _visiting=None, _loaded=None, _facts=None):
    """Resolve shipped Odoo XML in manifest order; never infer from labels."""
    root = Path(module_root) if module_root else SOURCE_PATH.parents[1]
    manifest = ast.literal_eval((root / "__manifest__.py").read_text(encoding="utf-8"))
    loaded = _loaded if _loaded is not None else set()
    facts = _facts if _facts is not None else {}
    if root.name in loaded:
        return facts
    visiting = set(_visiting or ())
    if root.name in visiting:
        raise ValueError("native module dependency cycle")
    visiting.add(root.name)
    for dependency in manifest.get("depends", []):
        dependency_root = root.parent / dependency
        if (dependency_root / "__manifest__.py").is_file():
            native_facts(dependency_root, visiting, loaded, facts)
    def qualified(value):
        return value if "." in value else root.name + "." + value
    for filename in manifest["data"]:
        path = root / filename
        if path.suffix != ".xml":
            continue
        for node in ElementTree.parse(path).getroot().iter():
            if node.tag not in ("menuitem", "record") or not node.get("id"):
                continue
            model = "ir.ui.menu" if node.tag == "menuitem" else node.get("model")
            if model not in ("ir.ui.menu", "ir.actions.act_window", "ir.actions.client", "ir.actions.server"):
                continue
            row = facts.setdefault(qualified(node.get("id")), {})
            row["type"] = model
            if node.tag == "menuitem":
                for key in ("name", "sequence", "active"):
                    if key in node.attrib:
                        row[key] = node.get(key)
                for key in ("parent", "action"):
                    if key in node.attrib:
                        row["parent_id" if key == "parent" else key] = qualified(node.get(key))
            for field in node.findall("field"):
                if field.get("name") not in ("name", "sequence", "active", "parent_id", "action", "res_model", "view_mode", "context"):
                    continue
                if field.get("ref"):
                    row[field.get("name")] = qualified(field.get("ref"))
                elif field.text and field.text.strip():
                    row[field.get("name")] = field.text.strip()
                elif field.get("eval") in ("False", "True"):
                    row[field.get("name")] = field.get("eval")
                elif field.get("name") == "context":
                    row["context"] = field.get("eval") or ""
                else:
                    match = re.fullmatch(r"'ir\.actions\.act_window,%d' % ref\('([a-zA-Z0-9_.]+)'\)", field.get("eval", ""))
                    if field.get("name") == "action" and match:
                        row["action"] = qualified(match.group(1))
                    else:
                        raise ValueError(f"unsupported native menu/action declaration: {filename}/{node.get('id')}/{field.get('name')}")
    loaded.add(root.name)
    return facts


def resolve_native_source(raw, facts=None):
    """Publication selects identities; Odoo declarations supply existing facts."""
    source = copy.deepcopy(raw)
    facts = native_facts() if facts is None else facts
    root_id = source["root_menu_xmlid"]
    root_label = facts[root_id]["name"]
    source["root_label"] = root_label
    centers = {}
    for center in source["product_contract"]["centers"]:
        center_fact = center_for_primary_key(center.get("key"))
        if not center_fact:
            raise ValueError(f"unknown product center identity: {center.get('key')}")
        xmlid = center.pop("native_menu_xmlid")
        native = facts[xmlid]
        if native.get("parent_id") != root_id or native.get("active") == "False":
            raise ValueError(f"invalid native product center: {xmlid}")
        center.update(
            center_key=center_fact["stable_key"],
            group_key=center_fact["stable_key"],
            name=center_fact["name"],
            sequence=int(center_fact["sequence"]),
            native_menu_xmlid=xmlid,
            level_two=[],
        )
        centers[xmlid] = center
    groups = {}
    seen = set()
    excluded = {row["menu_xmlid"] for row in source.get("excluded_entries", [])}
    for entry in source.pop("entries"):
        xmlid = entry["menu_xmlid"]
        if xmlid in excluded:
            raise ValueError("retired product entry cannot be republished without explicit disposition change")
        selection_keys = {"menu_xmlid", "delivery", "source_kind", "entry_target_policy", "target_scene_key", "external_presentation", "external_action_model", "release_state"}
        if set(entry) - selection_keys:
            raise ValueError("product selection cannot redefine native facts")
        if xmlid in seen:
            raise ValueError(f"duplicate menu identity: {xmlid}")
        seen.add(xmlid)
        if entry.get("release_state") not in {"released", "preview"}:
            raise ValueError("product entry requires explicit release state")
        external = entry.get("external_presentation")
        if "external_action_model" in entry and (external or entry.get("entry_target_policy")):
            raise ValueError(f"external action model requires a native action menu: {xmlid}")
        if external:
            module = xmlid.split(".", 1)[0]
            module_source = SOURCE_PATH.parents[2] / module / "__manifest__.py"
            if xmlid in facts or module_source.is_file():
                raise ValueError("external presentation cannot override a module-owned native menu")
            if external.get("source_module") != module or not str(external.get("integration_reason") or "").strip():
                raise ValueError("external presentation requires source module and integration reason")
            center_id = external["center_xmlid"]
            if type(external.get("sequence")) is not int:
                raise ValueError("external presentation requires explicit product placement sequence")
            leaf = {"name": external["label"], "delivery": entry["delivery"], "binding": {"menu_xmlid":xmlid, "action_xmlid":external["action_xmlid"], "model":external["model"], "source_kind":external["source_kind"], "sequence":external["sequence"], "release_state":entry["release_state"]}}
            centers[center_id]["level_two"].append(leaf)
            continue
        native = facts[xmlid]
        if native["type"] != "ir.ui.menu" or native.get("active") == "False":
            raise ValueError(f"published native menu missing or inactive: {xmlid}")
        parent = native["parent_id"]
        group_id = None
        if parent not in centers:
            group_id = parent
            if facts[group_id].get("active") == "False":
                raise ValueError(f"published menu has inactive native parent: {xmlid}")
            parent = facts[parent]["parent_id"]
        if parent not in centers:
            raise ValueError(f"published native menu outside declared product centers: {xmlid}")
        binding = {"menu_xmlid":xmlid, "source_kind":entry["source_kind"], "sequence":int(native["sequence"]), "release_state":entry["release_state"]}
        leaf = {"name":native["name"], "delivery":entry["delivery"], "binding":binding}
        if entry.get("entry_target_policy") == "scene_entry":
            binding.update(entry_target_policy="scene_entry", target_scene_key=entry["target_scene_key"])
            leaf.update(entry_target_policy="scene_entry", target_scene_key=entry["target_scene_key"])
        else:
            action_id = native["action"]
            if "external_action_model" in entry:
                # Only the model is supplied for an upstream dependency outside this checkout.
                # Product policy sync checks both identifiers against the installed menu.action.
                module, _, name = action_id.partition(".")
                model = entry["external_action_model"]
                manifest = ast.literal_eval((SOURCE_PATH.parents[1] / "__manifest__.py").read_text(encoding="utf-8"))
                if (action_id in facts or not name or module not in manifest["depends"]
                        or (SOURCE_PATH.parents[2] / module / "__manifest__.py").is_file()
                        or not isinstance(model, str) or not re.fullmatch(r"[a-z][a-z0-9_]*(?:[.][a-z][a-z0-9_]*)+", model)):
                    raise ValueError(f"invalid external action model mapping: {xmlid}")
                binding.update(action_xmlid=action_id, model=model)
            else:
                action = facts[action_id]
                declared_target = {}
                if action.get("context"):
                    candidate = build_web_surface_entry_target(action.get("context"))
                    if candidate.get("type") == "admin_surface" and candidate.get("route"):
                        declared_target = candidate
                binding.update(
                    action_xmlid=action_id,
                    model=action["res_model"],
                    view_modes=[mode.strip() for mode in action["view_mode"].split(",") if mode.strip()],
                )
                if declared_target:
                    binding["entry_target"] = declared_target
                    leaf["entry_target"] = declared_target
        if group_id:
            if group_id not in groups:
                groups[group_id] = {"name":facts[group_id]["name"], "children":[]}
                centers[parent]["level_two"].append(groups[group_id])
            groups[group_id]["children"].append(leaf)
        else:
            centers[parent]["level_two"].append(leaf)
    return source


def _menu_row(center: dict, label: str, menu_xmlid: str, action_xmlid: str, model: str, path: tuple[str, ...], *, maturity: str, source_kind: str = "p1_locked_menu_surface_projection", entry_target: dict | None = None) -> dict:
    center_name = center["name"]
    center_key = center["center_key"]
    capability_key = "construction.menu.%s" % menu_xmlid.replace(".", "_")
    scene_key = native_delegate_scene_key(
        menu_xmlid=menu_xmlid,
        action_xmlid=action_xmlid,
    )
    domain_label = path[-2] if len(path) > 1 else center_name
    row = {
        "access_level": "public", "action_xmlid": action_xmlid,
        "business_entry_contract_version": "business_entry_disposition.v1",
        "capability_key": capability_key, "capability_maturity": maturity,
        "identity_kind": "entry_compatibility_alias",
        "business_capability": False,
        "identity_contract_version": "capability.identity.v1",
        "qualification_authority": "published_product_release",
        "provider_authority": "native_menu_action_entry",
        "control_granularity": "user_visible_menu_page",
        "control_object": "P1 施工行业正式产品入口", "disposition_policy": "keep_list_form",
        "enabled": True, "entry_intent": "handling", "entry_intent_label": "办理",
        "entry_target_policy": "keep_list_form", "center_key": center_key,
        "group_key": center_key, "group_sequence": int(center["sequence"]),
        "group_label": center_name, "integration_target": f"{model} {label}", "label": label,
        "locked_data_policy": "odoo_model_acl_and_record_rules", "menu_key": menu_xmlid,
        "menu_xmlid": menu_xmlid, "model": model, "name": label, "page_key": menu_xmlid,
        "page_label": label, "policy_note": "locked_complete_product_menu_surface",
        "product_domain": center_name, "product_domain_label": domain_label, "product_key": center_name,
        "productization_source": source_kind, "release_domain": "construction",
        "release_state": "released", "res_model": model, "source_kind": source_kind,
        "scene_key": scene_key,
        "target_scene_key": scene_key,
        "title": label, "view_modes": ["tree", "form"],
        "visible_menu_path": " / ".join(("智慧施工管理平台", center_name, *path)),
    }
    if entry_target:
        row["entry_target"] = entry_target
    return row


def _scene_entry_row(center: dict, label: str, menu_xmlid: str, scene_key: str, path: tuple[str, ...], *, maturity: str) -> dict:
    """Contracted navigation entry whose identity is a declared scene.

    It deliberately carries no action_xmlid/res_model: the entry is authorized
    by the same native (menu_id, action_id=0) pair as any other entry, and the
    backend owns the route/entry_target projection so the tree cannot drift.
    """
    capability_key = "construction.menu.%s" % menu_xmlid.replace(".", "_")
    center_name = center["name"]
    center_key = center["center_key"]
    domain_label = path[-2] if len(path) > 1 else center_name
    return {
        "access_level": "public", "action_xmlid": "",
        "business_entry_contract_version": "business_entry_disposition.v1",
        "capability_key": capability_key, "capability_maturity": maturity,
        "identity_kind": "entry_compatibility_alias",
        "business_capability": False,
        "identity_contract_version": "capability.identity.v1",
        "qualification_authority": "published_product_release",
        "provider_authority": "scene_entry_target",
        "control_granularity": "user_visible_menu_page",
        "control_object": "P1 施工行业正式产品入口", "disposition_policy": "scene_entry",
        "enabled": True, "entry_intent": "handling", "entry_intent_label": "办理",
        "entry_target_policy": "scene_entry", "center_key": center_key,
        "group_key": center_key, "group_sequence": int(center["sequence"]),
        "group_label": center_name, "integration_target": f"{scene_key} {label}", "label": label,
        "locked_data_policy": "odoo_model_acl_and_record_rules", "menu_key": menu_xmlid,
        "menu_xmlid": menu_xmlid, "model": "", "name": label, "page_key": menu_xmlid,
        "page_label": label, "policy_note": "locked_complete_product_menu_surface",
        "product_domain": center_name, "product_domain_label": domain_label, "product_key": center_name,
        "productization_source": "p1_locked_menu_surface_projection",
        "release_domain": "construction",
        "release_state": "released", "res_model": "", "scene_key": scene_key,
        "source_kind": "p1_locked_menu_surface_projection",
        "target_scene_key": scene_key, "title": label, "view_modes": [],
        "visible_menu_path": " / ".join(("智慧施工管理平台", center_name, *path)),
    }


def _capability_from_menu(row: dict) -> dict:
    keys = ("access_level", "capability_key", "capability_maturity", "center_key", "identity_kind", "business_capability", "identity_contract_version", "qualification_authority", "provider_authority", "control_object", "disposition_policy", "enabled", "entry_intent", "entry_intent_label", "entry_target", "entry_target_policy", "group_key", "group_sequence", "group_label", "integration_target", "label", "menu_xmlid", "product_domain", "product_domain_label", "product_key", "release_state", "res_model", "source_kind", "target_scene_key", "visible_menu_path")
    capability = {key: row[key] for key in keys if key in row}
    capability["entry_kind"] = "user_visible_menu_page"
    capability["target_page_key"] = row["page_key"]
    return capability



def project(source):
    contract = copy.deepcopy(source["product_contract"])
    publication = copy.deepcopy(source["product_policy_profiles"])
    groups = []
    seen = set()
    paths = set()
    for center in contract["centers"]:
        center_name = center["name"]
        center_key = center["center_key"]
        rows = []
        for item in center["level_two"]:
            for leaf in item.get("children") or [item]:
                binding = leaf.pop("binding")
                menu_xmlid = binding["menu_xmlid"]
                path = (item["name"], leaf["name"]) if item.get("children") else (leaf["name"],)
                full_path = (center_name, *path)
                if not menu_xmlid or menu_xmlid in seen or full_path in paths:
                    raise ValueError("duplicate or empty product menu identity")
                seen.add(menu_xmlid)
                paths.add(full_path)
                if binding.get("entry_target_policy") == "scene_entry":
                    if not binding.get("target_scene_key") or binding.get("action_xmlid") or binding.get("model"):
                        raise ValueError("scene entry must declare only a scene target")
                    row = _scene_entry_row(center, leaf["name"], menu_xmlid, binding["target_scene_key"], path, maturity=leaf["delivery"])
                else:
                    if not binding.get("action_xmlid") or not binding.get("model"):
                        raise ValueError("native entry must declare action and model")
                    row = _menu_row(center, leaf["name"], menu_xmlid, binding["action_xmlid"], binding["model"], path, maturity=leaf["delivery"], source_kind=binding["source_kind"], entry_target=binding.get("entry_target"))
                if "sequence" in binding:
                    row["sequence"] = binding["sequence"]
                if "view_modes" in binding:
                    row["view_modes"] = binding["view_modes"]
                row["release_state"] = binding["release_state"]
                leaf["release_state"] = binding["release_state"]
                row["visible_menu_path"] = " / ".join((source["root_label"], center_name, *path))
                rows.append(row)
        groups.append({
            "category": "user_visible_menu",
            "center_key": center_key,
            "group_key": center_key,
            "group_label": center_name,
            "label": center_name,
            "title": center_name,
            "sequence": int(center["sequence"]),
            "menus": rows,
        })
    if not seen:
        raise ValueError("empty formal menu source")
    counts = {}
    for product in publication["products"]:
        if "menu_groups" in product or "capabilities" in product:
            raise ValueError("publication template cannot redefine menu facts")
        included = product.get("included_release_states")
        expected = {"standard": ["released"], "preview": ["released", "preview"]}.get(product.get("edition_key"))
        if included != expected or expected is None:
            raise ValueError("invalid edition release scope")
        selected = [{**copy.deepcopy(group), "menus": [copy.deepcopy(row) for row in group["menus"] if row["release_state"] in included]} for group in groups]
        product["menu_groups"] = selected
        product["capabilities"] = [_capability_from_menu(row) for group in selected for row in group["menus"]]
        counts[product["product_key"]] = len(product["capabilities"])
    released_count = sum(row["release_state"] == "released" for group in groups for row in group["menus"])
    publication["policy_strategy"]["effective_menu_count_per_product"] = released_count
    publication["policy_strategy"]["effective_capability_count_per_product"] = released_count
    publication["policy_strategy"]["menu_count_by_product"] = counts
    publication["policy_strategy"]["full_product_entry_count"] = len(seen)
    return contract, publication
