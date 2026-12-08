# -*- coding: utf-8 -*-
"""Compile executable final-navigation leaves through scene routes."""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


CONTENT_DESIGNED_SCENE = "designed_scene"
CONTENT_NATIVE_DELEGATE = "native_delegate"
CONTENT_CONTAINER = "container"
SCENE_ENVELOPE_SCHEMA_VERSION = "1.0.0"
SCENE_ORGANIZATION_ATOMIC = "atomic"
SCENE_ORGANIZATION_COMPOSITE = "composite"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _to_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", _text(value).lower()).strip("_") or "entry"


def _target(node: dict) -> dict:
    meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
    entry_target = node.get("entry_target") if isinstance(node.get("entry_target"), dict) else {}
    refs = (
        entry_target.get("compatibility_refs")
        if isinstance(entry_target.get("compatibility_refs"), dict)
        else {}
    )
    return {
        "menu_id": _to_int(
            node.get("menu_id")
            or node.get("config_menu_id")
            or meta.get("menu_id")
            or meta.get("config_menu_id")
            or refs.get("menu_id")
        ),
        "action_id": _to_int(
            node.get("action_id")
            or meta.get("action_id")
            or refs.get("action_id")
        ),
        "menu_xmlid": _text(
            node.get("menu_xmlid")
            or node.get("xmlid")
            or node.get("xml_id")
            or meta.get("menu_xmlid")
        ),
        "action_xmlid": _text(node.get("action_xmlid") or meta.get("action_xmlid")),
        "scene_key": _text(
            node.get("scene_key")
            or meta.get("scene_key")
            or entry_target.get("scene_key")
        ),
        "route": _text(
            node.get("route")
            or meta.get("route")
            or entry_target.get("route")
        ),
        "model": _text(
            node.get("model")
            or meta.get("model")
            or refs.get("model")
        ),
        "view_modes": (
            list(node.get("view_modes"))
            if isinstance(node.get("view_modes"), list)
            else list(meta.get("view_modes"))
            if isinstance(meta.get("view_modes"), list)
            else list(refs.get("view_modes"))
            if isinstance(refs.get("view_modes"), list)
            else []
        ),
        "entry_target": deepcopy(entry_target),
    }


def _identity_component(value: str) -> str:
    # Preserve existing lossless routes. The reserved escaped namespace is
    # injective, including inputs that themselves begin with its prefix.
    if re.fullmatch(r"[a-z0-9_]+", value) and not value.startswith("x0_"):
        return value
    return "x0_" + value.encode("utf-8").hex()


def _native_scene_key(target: dict) -> str:
    menu_xmlid = _text(target.get("menu_xmlid"))
    if menu_xmlid:
        owner, _, tail = menu_xmlid.partition(".")
        return "entry.%s.%s" % (_identity_component(owner or "odoo"), _identity_component(tail or menu_xmlid))
    action_xmlid = _text(target.get("action_xmlid"))
    if action_xmlid and _to_int(target.get("menu_id")):
        return "entry.runtime.menu_%s.action_%s" % (
            _to_int(target.get("menu_id")), action_xmlid.encode("utf-8").hex(),
        )
    if action_xmlid:
        owner, _, tail = action_xmlid.partition(".")
        return "entry.%s.%s" % (_identity_component(owner or "odoo"), _identity_component(tail or action_xmlid))
    return "entry.runtime.menu_%s_action_%s" % (
        _to_int(target.get("menu_id")) or 0,
        _to_int(target.get("action_id")) or 0,
    )


def native_delegate_scene_key(
    *,
    menu_id: int = 0,
    action_id: int = 0,
    menu_xmlid: str = "",
    action_xmlid: str = "",
) -> str:
    """Return the stable Scene key for one native action/menu entry."""
    return _native_scene_key({
        "menu_id": _to_int(menu_id),
        "action_id": _to_int(action_id),
        "menu_xmlid": _text(menu_xmlid),
        "action_xmlid": _text(action_xmlid),
    })


def native_delegate_target(
    *,
    scene_key: str,
    menu_id: int = 0,
    action_id: int = 0,
    model: str = "",
    view_type: str = "",
) -> dict:
    view_modes = [_text(view_type)] if _text(view_type) else []
    return _native_target(
        {
            "menu_id": _to_int(menu_id),
            "action_id": _to_int(action_id),
            "model": _text(model),
            "view_modes": view_modes,
            "entry_target": {},
            "meta": {},
        },
        scene_key,
    )


def _native_target(node: dict, scene_key: str) -> dict:
    target = _target(node)
    native_target = {
        "type": "action",
        "route": "/s/%s" % scene_key,
        "menu_id": target["menu_id"],
        "action_id": target["action_id"],
        **({"model": target["model"]} if target["model"] else {}),
        **({"view_modes": target["view_modes"]} if target["view_modes"] else {}),
        "compatibility_refs": {
            "menu_id": target["menu_id"],
            "action_id": target["action_id"],
            **({"model": target["model"]} if target["model"] else {}),
        },
    }
    record_entry = target["entry_target"].get("record_entry")
    if isinstance(record_entry, dict) and record_entry:
        native_target["record_entry"] = deepcopy(record_entry)
    return native_target


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def scene_declaration_key(declaration: dict) -> str:
    row = declaration if isinstance(declaration, dict) else {}
    return _text(row.get("code") or row.get("key") or row.get("scene_key"))


def scene_declaration_organization(declaration: dict) -> str:
    """Classify only the generic composition shape, never business semantics."""
    row = declaration if isinstance(declaration, dict) else {}
    scene_type = _text(row.get("scene_type") or row.get("type")).lower()
    if scene_type in {"workspace", "dashboard", "composite", "composition"}:
        return SCENE_ORGANIZATION_COMPOSITE
    if scene_type == SCENE_ORGANIZATION_ATOMIC:
        return SCENE_ORGANIZATION_ATOMIC
    if any(
        row.get(key)
        for key in (
            "action_specs",
            "blocks",
            "data_sources",
            "layout",
            "page",
            "product_policy",
            "provider_refs",
            "providers",
            "role_variants",
            "zone_blocks",
        )
    ):
        return SCENE_ORGANIZATION_COMPOSITE
    return SCENE_ORGANIZATION_ATOMIC


def scene_definition_fingerprint(declaration: dict) -> str:
    return _canonical_sha256(declaration if isinstance(declaration, dict) else {})


def scene_composition_fingerprint(declaration: dict) -> str:
    row = declaration if isinstance(declaration, dict) else {}
    page = row.get("page") if isinstance(row.get("page"), dict) else {}
    composition = {
        "blocks": row.get("blocks") or page.get("blocks") or [],
        "providers": row.get("providers") or row.get("provider_refs") or [],
        "related_scenes": row.get("related_scenes") or [],
        "tiles": row.get("tiles") or [],
        "zones": page.get("zones") or [],
    }
    return _canonical_sha256(composition)


def scene_provider_refs(declaration: dict) -> list[str]:
    row = declaration if isinstance(declaration, dict) else {}
    refs: list[str] = []
    for item in row.get("providers") or row.get("provider_refs") or []:
        if isinstance(item, dict):
            value = _text(item.get("key") or item.get("name") or item.get("ref"))
        else:
            value = _text(item)
        if value and value not in refs:
            refs.append(value)
    return refs


@dataclass(frozen=True)
class SceneShellCompilation:
    nav: list[dict]
    scene_shell_rows: list[dict] = field(default_factory=list)
    designed_scene_keys: list[str] = field(default_factory=list)
    native_delegate_scene_keys: list[str] = field(default_factory=list)
    diagnostics: dict = field(default_factory=dict)


class SceneShellCompiler:
    """Create scene shells without creating menu/action/view facts."""

    SOURCE_KIND = "scene_shell_final_contract_projection"

    @staticmethod
    def _collapse_target_carrier(container: dict, key: str) -> None:
        meta = container.get("meta")
        if not isinstance(meta, dict):
            return
        meta_target = meta.pop(key, None)
        top_target = container.get(key)
        if meta_target is not None and top_target is not None and meta_target != top_target:
            raise ValueError("conflicting %s carriers" % key)
        target = top_target if top_target is not None else meta_target
        if target is not None:
            container[key] = deepcopy(target)

    @classmethod
    def normalize_consumer_target_carriers(
        cls,
        nav: list[dict] | None,
        scene_ready_contract: dict | None,
    ) -> tuple[list[dict], dict]:
        normalized_nav = deepcopy(nav) if isinstance(nav, list) else []

        def visit(nodes: list[dict]) -> None:
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                cls._collapse_target_carrier(node, "entry_target")
                visit(node.get("children") if isinstance(node.get("children"), list) else [])

        visit(normalized_nav)
        normalized_scene_ready = deepcopy(scene_ready_contract) if isinstance(scene_ready_contract, dict) else {}
        for row in normalized_scene_ready.get("scenes") or []:
            if isinstance(row, dict):
                cls._collapse_target_carrier(row, "target")
        return normalized_nav, normalized_scene_ready

    def compile(
        self,
        nav: list[dict],
        *,
        designed_scene_keys,
    ) -> SceneShellCompilation:
        designed = {_text(key) for key in designed_scene_keys or [] if _text(key)}
        seen_scene_keys: set[str] = set()
        native_targets: dict[str, dict] = {}
        shell_rows: list[dict] = []
        designed_keys: list[str] = []
        delegate_keys: list[str] = []
        sequence = 0

        def compile_node(node: dict) -> dict | None:
            nonlocal sequence
            if not isinstance(node, dict):
                return None
            candidate = deepcopy(node)
            meta = dict(candidate.get("meta") if isinstance(candidate.get("meta"), dict) else {})
            children = [
                child
                for raw_child in candidate.get("children") or []
                if (child := compile_node(raw_child)) is not None
            ]
            if children:
                for key in (
                    "route",
                    "scene_key",
                    "entry_target",
                    "action_id",
                    "target",
                ):
                    candidate.pop(key, None)
                    meta.pop(key, None)
                candidate.update({
                    "children": children,
                    "content_kind": CONTENT_CONTAINER,
                    "target_type": "directory",
                    "delivery_mode": "none",
                    "is_clickable": False,
                    "reason_code": "DIRECTORY_ONLY",
                    "meta": meta,
                })
                return candidate

            target = _target(candidate)
            if (
                _text(target["entry_target"].get("type")) == "admin_surface"
                and _text(target["entry_target"].get("route"))
            ):
                route = _text(target["entry_target"].get("route"))
                candidate["route"] = route
                candidate["entry_target"] = deepcopy(target["entry_target"])
                candidate.pop("scene_key", None)
                meta.pop("scene_key", None)
                meta["route"] = route
                candidate["meta"] = meta
                return candidate
            scene_key = target["scene_key"]
            if scene_key:
                if scene_key not in designed:
                    raise ValueError(
                        "scene target lacks an explicitly designed scene contract: %s"
                        % scene_key
                    )
                candidate["content_kind"] = CONTENT_DESIGNED_SCENE
                candidate["scene_key"] = scene_key
                candidate["route"] = "/s/%s" % scene_key
                meta.update({
                    "content_kind": CONTENT_DESIGNED_SCENE,
                    "scene_key": scene_key,
                    "route": candidate["route"],
                })
                candidate["meta"] = meta
                if scene_key not in seen_scene_keys:
                    seen_scene_keys.add(scene_key)
                    designed_keys.append(scene_key)
                return candidate

            if target["action_id"] <= 0:
                return None
            scene_key = _native_scene_key(target)
            if scene_key in designed:
                raise ValueError("scene key has conflicting execution kinds: %s" % scene_key)
            native_target = _native_target(candidate, scene_key)
            existing_target = native_targets.get(scene_key)
            if existing_target is not None and existing_target != native_target:
                raise ValueError("scene key has conflicting native targets: %s" % scene_key)
            new_shell = existing_target is None
            native_targets[scene_key] = native_target
            seen_scene_keys.add(scene_key)
            if new_shell:
                delegate_keys.append(scene_key)
                sequence += 1
            candidate["scene_key"] = scene_key
            candidate["route"] = "/s/%s" % scene_key
            candidate["content_kind"] = CONTENT_NATIVE_DELEGATE
            candidate["entry_target"] = {
                "type": "scene",
                "scene_key": scene_key,
                "route": "/s/%s" % scene_key,
                "content_kind": CONTENT_NATIVE_DELEGATE,
                "native_target": native_target,
            }
            if isinstance(native_target.get("record_entry"), dict):
                candidate["entry_target"]["record_entry"] = deepcopy(
                    native_target["record_entry"]
                )
            meta.update({
                "scene_key": scene_key,
                "route": candidate["route"],
                "content_kind": CONTENT_NATIVE_DELEGATE,
            })
            candidate["meta"] = meta
            if new_shell:
                shell_rows.append(
                    self._scene_ready_row(
                        scene_key=scene_key,
                        label=_text(
                            candidate.get("label") or candidate.get("title")
                            or candidate.get("name") or scene_key
                        ),
                        native_target=native_target,
                        sequence=sequence,
                    )
                )
            return candidate

        compiled_nav = [
            row
            for node in nav or []
            if (row := compile_node(node)) is not None
        ]
        return SceneShellCompilation(
            nav=compiled_nav,
            scene_shell_rows=shell_rows,
            designed_scene_keys=sorted(designed_keys),
            native_delegate_scene_keys=sorted(delegate_keys),
            diagnostics={
                "source_kind": self.SOURCE_KIND,
                "designed_scene_count": len(designed_keys),
                "native_delegate_scene_count": len(delegate_keys),
                "total_scene_count": len(seen_scene_keys),
            },
        )

    def compile_native_action_carriers(
        self,
        carriers: list[dict] | None,
    ) -> SceneShellCompilation:
        """Compile authority-only native actions through the same scene shell.

        Some declared entries, such as platform duties, have route authority but
        no navigation node. They still need the same native-delegate scene
        identity and scene-ready shell as navigation leaves.
        """

        nodes: list[dict] = []
        for index, row in enumerate(carriers or []):
            if not isinstance(row, dict):
                continue
            action_id = _to_int(row.get("action_id"))
            if action_id <= 0:
                continue
            action_xmlid = _text(row.get("action_xmlid"))
            label = _text(row.get("name") or row.get("action_name") or action_xmlid)
            nodes.append({
                "key": "carrier:%s" % (action_xmlid or action_id),
                "label": label,
                "title": label,
                "sequence": index,
                "menu_id": _to_int(row.get("menu_id")),
                "menu_xmlid": _text(row.get("menu_xmlid")),
                "action_id": action_id,
                "action_xmlid": action_xmlid,
                "model": _text(row.get("model")),
                "view_modes": list(row.get("view_modes") or []),
                "children": [],
            })
        return self.compile(nodes, designed_scene_keys=set())

    @staticmethod
    def _scene_ready_row(
        *,
        scene_key: str,
        label: str,
        native_target: dict,
        sequence: int,
    ) -> dict:
        target = {
            "route": "/s/%s" % scene_key,
            "action_id": native_target.get("action_id"),
            "menu_id": native_target.get("menu_id"),
            "model": native_target.get("model"),
            "view_mode": ",".join(native_target.get("view_modes") or []),
            **(
                {"record_entry": deepcopy(native_target["record_entry"])}
                if isinstance(native_target.get("record_entry"), dict)
                else {}
            ),
        }
        return {
            "scene": {
                "key": scene_key,
                "title": label,
            },
            "page": {
                "scene_key": scene_key,
                "title": label,
                "route": "/s/%s" % scene_key,
                "page_type": CONTENT_NATIVE_DELEGATE,
                "layout_mode": "single_flow",
            },
            "target": deepcopy(target),
            "permission_surface": {
                "visible": True,
                "allowed": True,
                "reason_code": "",
                "required_capabilities": [],
            },
            "meta": {
                "mode": "scene_shell",
                "content_kind": CONTENT_NATIVE_DELEGATE,
                "designed": False,
                "sequence": sequence,
                "source_authority": {
                    "kind": SceneShellCompiler.SOURCE_KIND,
                    "projection_only": True,
                    "no_business_fact_authority": True,
                },
            },
        }

    @staticmethod
    def merge_scene_ready_contract(contract: dict | None, shell_rows: list[dict] | None) -> dict:
        result = deepcopy(contract) if isinstance(contract, dict) else {}
        rows = [
            deepcopy(row)
            for row in result.get("scenes") or []
            if isinstance(row, dict)
        ]
        seen = {
            _text(
                (row.get("scene") or {}).get("key")
                if isinstance(row.get("scene"), dict)
                else ""
            )
            for row in rows
        }
        for row in shell_rows or []:
            if not isinstance(row, dict):
                continue
            scene = row.get("scene") if isinstance(row.get("scene"), dict) else {}
            scene_key = _text(scene.get("key"))
            if not scene_key:
                continue
            if scene_key in seen:
                existing = next(item for item in rows if _text((item.get("scene") or {}).get("key")) == scene_key)
                if (existing.get("meta") or {}).get("content_kind") != CONTENT_NATIVE_DELEGATE or existing.get("target") != row.get("target"):
                    raise ValueError("scene-ready key has conflicting execution meaning: %s" % scene_key)
                continue
            rows.append(deepcopy(row))
            seen.add(scene_key)
        result["scenes"] = rows
        meta = dict(result.get("meta") if isinstance(result.get("meta"), dict) else {})
        meta["scene_count"] = len(rows)
        meta["scene_shell_count"] = sum(
            1
            for row in rows
            if _text(
                (row.get("meta") or {}).get("mode")
                if isinstance(row.get("meta"), dict)
                else ""
            ) == "scene_shell"
        )
        result["meta"] = meta
        return result
