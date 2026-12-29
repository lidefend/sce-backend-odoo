# -*- coding: utf-8 -*-
"""Project explicit product scene entries through current native menu facts.

The product menu source is the only authority that decides a product menu is a
designed scene entry. This module never keeps a second scene-to-menu table: it
reads that declaration and resolves the menu/action currently active in Odoo.
Ordinary native pages do not use this module; they receive a request-time
native-delegate Scene shell from smart_core.
"""
from __future__ import annotations

from functools import lru_cache
import importlib.util
from pathlib import Path
import sys
from typing import Any


def _text(value: Any) -> str:
    return str(value or "").strip()


def _metadata(record):
    sudo = getattr(record, "sudo", None)
    return sudo() if callable(sudo) else record


def _product_menu_source():
    module_name = "odoo.addons.smart_construction_core.services.product_menu_source"
    module = sys.modules.get(module_name)
    if module is not None:
        return module
    source_path = (
        Path(__file__).resolve().parents[2]
        / "smart_construction_core"
        / "services"
        / "product_menu_source.py"
    )
    spec = importlib.util.spec_from_file_location(module_name, source_path)
    if spec is None or spec.loader is None:
        raise ImportError("PRODUCT_MENU_SOURCE_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def scene_entry_declarations() -> tuple[dict[str, str], ...]:
    """Read the same product declaration after a managed source refresh."""
    path = _product_menu_source().SOURCE_PATH
    stat = path.stat()
    revision = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return _scene_entry_declarations(path, revision)


@lru_cache(maxsize=1)
def _scene_entry_declarations(path: Path, _source_revision: tuple[int, int, int, int]) -> tuple[dict[str, str], ...]:
    source = _product_menu_source().load_source(path)
    rows: list[dict[str, str]] = []
    seen_scenes: set[str] = set()
    seen_menus: set[str] = set()
    centers = ((source.get("product_contract") or {}).get("centers") or [])
    for center in centers:
        if not isinstance(center, dict):
            continue
        for item in center.get("level_two") or []:
            if not isinstance(item, dict):
                continue
            for leaf in item.get("children") or [item]:
                if not isinstance(leaf, dict):
                    continue
                binding = leaf.get("binding") if isinstance(leaf.get("binding"), dict) else {}
                if binding.get("entry_target_policy") != "scene_entry":
                    continue
                scene_key = _text(binding.get("target_scene_key"))
                menu_xmlid = _text(binding.get("menu_xmlid"))
                if not scene_key or not menu_xmlid:
                    raise ValueError("SCENE_PRODUCT_ENTRY_INVALID")
                if scene_key in seen_scenes:
                    raise ValueError(f"SCENE_PRODUCT_ENTRY_SCENE_DUPLICATE:{scene_key}")
                if menu_xmlid in seen_menus:
                    raise ValueError(f"SCENE_PRODUCT_ENTRY_MENU_DUPLICATE:{menu_xmlid}")
                seen_scenes.add(scene_key)
                seen_menus.add(menu_xmlid)
                rows.append({
                    "scene_key": scene_key,
                    "name": _text(leaf.get("name")) or scene_key,
                    "menu_xmlid": menu_xmlid,
                })
    return tuple(sorted(rows, key=lambda row: row["scene_key"]))


def scene_menu_bindings() -> tuple[tuple[str, str], ...]:
    return tuple(
        (row["scene_key"], row["menu_xmlid"])
        for row in scene_entry_declarations()
    )


def resolve_scene_menu(scene_key: str) -> str:
    key = _text(scene_key)
    return dict(scene_menu_bindings()).get(key, "")


def _first_view_type(action) -> str:
    for row in getattr(action, "view_ids", []) or []:
        view_mode = _text(getattr(row, "view_mode", ""))
        if view_mode:
            return view_mode
    view_mode = _text(getattr(action, "view_mode", ""))
    return view_mode.split(",", 1)[0].strip() if view_mode else ""


def resolve_native_target(env, *, menu_xmlid: str) -> dict[str, str]:
    """Resolve one declared scene menu to its current native action facts."""
    menu_ref = _text(menu_xmlid)
    if not menu_ref or env is None:
        raise ValueError("SCENE_PRODUCT_ENTRY_MENU_INVALID")
    menu = env.ref(menu_ref, raise_if_not_found=False)
    if not menu or not bool(getattr(menu, "active", False)):
        raise ValueError(f"SCENE_PRODUCT_ENTRY_MENU_INACTIVE:{menu_ref}")
    target = {"menu_xmlid": menu_ref}
    action = getattr(_metadata(menu), "action", None)
    if not action:
        return target
    action = _metadata(action)
    action_xmlid = _text(action.get_external_id().get(action.id) or "")
    model = _text(getattr(action, "res_model", ""))
    if not action_xmlid:
        raise ValueError("SCENE_PRODUCT_ENTRY_ACTION_XMLID_MISSING")
    if not model:
        raise ValueError(f"SCENE_PRODUCT_ENTRY_MODEL_MISSING:{action_xmlid}")
    target.update({
        "action_xmlid": action_xmlid,
        "model": model,
        "view_type": _first_view_type(action),
    })
    return target


def project_declarations(env, declarations: Any) -> list[dict]:
    """Add native targets only to product-declared designed scene entries."""
    if not isinstance(declarations, list):
        return declarations
    bindings = dict(scene_menu_bindings())
    if not bindings:
        return declarations
    projected: list[dict] = []
    for declaration in declarations:
        if not isinstance(declaration, dict):
            projected.append(declaration)
            continue
        scene_key = _text(
            declaration.get("code")
            or declaration.get("key")
            or declaration.get("scene_key")
        )
        menu_xmlid = bindings.get(scene_key)
        if not menu_xmlid:
            projected.append(declaration)
            continue
        next_declaration = dict(declaration)
        try:
            next_declaration["target"] = resolve_native_target(
                env,
                menu_xmlid=menu_xmlid,
            )
        except ValueError:
            next_declaration["target"] = {"menu_xmlid": menu_xmlid}
        projected.append(next_declaration)
    return projected


def navigation_scene_maps(env) -> dict[str, dict]:
    """Project only explicit product scene identities into reverse indexes."""
    menu_scene_map: dict[str, str] = {}
    action_xmlid_scene_map: dict[str, str] = {}
    model_view_scene_map: dict[tuple[str, str], str] = {}
    for row in scene_entry_declarations():
        scene_key = row["scene_key"]
        menu_xmlid = row["menu_xmlid"]
        menu_scene_map[menu_xmlid] = scene_key
        if env is None:
            continue
        try:
            target = resolve_native_target(env, menu_xmlid=menu_xmlid)
        except ValueError:
            continue
        action_xmlid = _text(target.get("action_xmlid"))
        if action_xmlid:
            action_xmlid_scene_map[action_xmlid] = scene_key
        model = _text(target.get("model"))
        view_type = _text(target.get("view_type"))
        if model and view_type:
            model_view_scene_map[(model, view_type)] = scene_key
    return {
        "menu_scene_map": menu_scene_map,
        "action_xmlid_scene_map": action_xmlid_scene_map,
        "model_view_scene_map": model_view_scene_map,
    }
