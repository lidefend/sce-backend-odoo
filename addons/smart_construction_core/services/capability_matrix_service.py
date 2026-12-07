# -*- coding: utf-8 -*-
from __future__ import annotations


class CapabilityMatrixService:
    """Project the native Odoo entry surface without a second policy engine."""

    def __init__(self, env):
        self.env = env

    def build_matrix(self):
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        menu_facts = MenuFactService(self.env)
        facts = menu_facts.export_navigation_menu_facts()
        scene_targets = self._scene_targets_by_menu()
        sections = []

        def item_for(node):
            menu_xmlid = str(node.get("menu_xmlid") or "").strip()
            scene = scene_targets.get(menu_xmlid) or {}
            action_xmlid = str(scene.get("action_xmlid") or "").strip()
            action_id = int(node.get("action_id") or scene.get("action_id") or 0)
            access = menu_facts.entry_access(
                menu_id=int(node.get("menu_id") or 0),
                menu_xmlid=menu_xmlid,
                action_id=action_id,
                action_xmlid=action_xmlid,
                access_mode="read",
            )
            if not access.get("allowed"):
                return None
            scene_key = str(scene.get("scene_key") or "").strip()
            route = (
                f"/s/{scene_key}"
                if scene_key
                else f"/a/{action_id}" + (
                    f"?menu_id={int(node.get('menu_id') or 0)}"
                    if action_id and node.get("menu_id")
                    else ""
                )
            )
            return {
                "key": scene_key or menu_xmlid or f"menu:{int(node.get('menu_id') or 0)}",
                "label": str(node.get("name") or "").strip(),
                "icon": "",
                "desc": "",
                "target_url": route,
                "action_id": action_id or None,
                "menu_id": int(node.get("menu_id") or 0) or None,
                "scene_key": scene_key,
                "allowed": True,
                "deny_reason": [],
                "order": int(node.get("sequence") or 999),
            }

        def section_for(node, fallback_sequence):
            items = []
            child_sections = []
            for child in node.get("children") or []:
                if child.get("children"):
                    child_section = section_for(child, fallback_sequence + 1)
                    if child_section:
                        child_sections.append(child_section)
                else:
                    item = item_for(child)
                    if item:
                        items.append(item)
            leaf = item_for(node) if not node.get("children") else None
            if leaf:
                items.append(leaf)
            if not items and not child_sections:
                return None
            section = {
                "key": str(node.get("menu_xmlid") or node.get("menu_id") or ""),
                "label": str(node.get("name") or "").strip(),
                "icon": "",
                "sequence": int(node.get("sequence") or fallback_sequence),
                "items": sorted(items, key=lambda row: (row["order"], row["key"])),
            }
            if child_sections:
                section["sections"] = child_sections
            return section

        for root in facts.tree:
            section = section_for(root, int(root.get("sequence") or 999))
            if section:
                sections.append(section)
        sections.sort(
            key=lambda row: (row.get("sequence") or 999, row.get("key") or "")
        )
        return {"sections": sections}

    def _scene_targets_by_menu(self):
        targets = {}
        native_targets = None
        try:
            from odoo.addons.smart_construction_scene import scene_registry
            from odoo.addons.smart_construction_scene.services.capability_scene_targets import (
                native_capability_targets_by_menu,
            )

            native_targets = native_capability_targets_by_menu
            scenes = scene_registry.load_effective_scene_declarations(self.env)
        except Exception:
            scenes = []
        for scene in scenes or []:
            target = scene.get("target") if isinstance(scene, dict) else None
            if not isinstance(target, dict):
                continue
            menu_xmlid = str(target.get("menu_xmlid") or "").strip()
            action_xmlid = str(target.get("action_xmlid") or "").strip()
            if not menu_xmlid or not action_xmlid:
                continue
            action = self.env.ref(action_xmlid, raise_if_not_found=False)
            if not action:
                continue
            targets[menu_xmlid] = {
                "scene_key": str(scene.get("code") or scene.get("key") or "").strip(),
                "action_xmlid": action_xmlid,
                "action_id": int(action.id),
            }
        if callable(native_targets):
            targets.update(native_targets(self.env))
        return targets
