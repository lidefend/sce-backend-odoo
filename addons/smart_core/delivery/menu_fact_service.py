# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import dataclass

from odoo.addons.smart_core.core.source_authority import build_source_authority_contract


@dataclass(frozen=True)
class MenuFactSnapshot:
    flat: list[dict]
    tree: list[dict]
    source_authority: dict


class MenuFactService:
    """Facts-only scanner for ir.ui.menu."""

    SOURCE_KIND = "odoo_menu_fact_projection"
    SOURCE_AUTHORITIES = ("ir.ui.menu", "ir.actions", "res.groups", "ir.model.data")
    NO_BUSINESS_FACT_AUTHORITY = True

    ACTION_MODELS = {
        "ir.actions.act_window",
        "ir.actions.server",
        "ir.actions.client",
        "ir.actions.act_url",
    }

    def __init__(self, env):
        self.env = env

    @classmethod
    def source_authority_contract(cls) -> dict:
        return build_source_authority_contract(
            kind=cls.SOURCE_KIND,
            authorities=cls.SOURCE_AUTHORITIES,
            no_business_fact_authority=cls.NO_BUSINESS_FACT_AUTHORITY,
            fact_authority="odoo_native_menu_registry",
            runtime_carrier="ir.ui.menu",
        )

    def export_visible_menu_facts(self) -> MenuFactSnapshot:
        """Menus Odoo would render for the current user (action-bearing entries).

        Odoo resolves this set from ``ir.ui.menu`` actions: only a menu that
        carries a resolvable action -- or that is an ancestor of one -- can be
        visible. That is the right question for rendering, and the wrong one for
        navigation authorization: a declared product carrier with no action (a
        scene-entry page such as the role home) can never appear here even when
        the user's groups allow the menu node itself.
        """
        return self._export_menu_facts(self._visible_menu_ids(self.env["ir.ui.menu"]))

    def export_authorized_menu_facts(self) -> MenuFactSnapshot:
        """Menu carriers the current user's groups actually authorize.

        Navigation authorization asks whether this user's groups allow a menu
        node, so this export applies exactly that node-level ACL filter -- the
        same ``groups_id`` intersection Odoo itself uses -- including Odoo's
        non-debug removal of the developer-only ``base.group_no_one`` set. It
        deliberately does not infer a capability from the presence or absence of
        an action, so an action-less declared carrier stays observable, and a
        menu the user's groups do not grant can never be admitted by capability
        discovery.

        Ancestors are not re-tested. Odoo admits a granted leaf even when an
        intermediate folder's groups deny the user, because it only lifts
        *granted* folders up the tree; requiring the whole path here would be
        stricter than the platform and would silently drop released entries
        whose parent folder is granted to another role (the chart of accounts
        under a manager-only configuration folder). A denied ancestor is simply
        absent from the facts, and the tree builder re-parents the orphan
        exactly as the native projection does.
        """
        return self._export_menu_facts(self._authorized_menu_ids())

    def entry_access(
        self,
        *,
        menu_id: int = 0,
        menu_xmlid: str = "",
        action_id: int = 0,
        action_xmlid: str = "",
        access_mode: str = "read",
    ) -> dict:
        """Resolve one entry through native menu, action and model authority.

        This method is a projection adapter, not another policy engine. It calls
        Odoo's menu visibility, native group relations and native ACL entry
        points. Record rules remain enforced by the real ORM operation.
        """
        menu = self._resolve_menu(menu_id=menu_id, menu_xmlid=menu_xmlid)
        action = self._resolve_action(action_id=action_id, action_xmlid=action_xmlid)
        requested_action = bool(str(action_xmlid or "").strip() or int(action_id or 0) > 0)
        if not action and menu:
            action = menu.sudo().action

        visible_ids = self._visible_menu_ids(self.env["ir.ui.menu"])
        authorized_ids = self._authorized_menu_ids()
        native_menu = menu if menu and menu.exists() else None
        native_action = action if action and action.exists() else None
        action_bound = bool(native_menu and native_menu.action)
        scene_bound = bool(native_menu and not action_bound and native_action)

        if native_menu:
            if action_bound:
                visible = int(native_menu.id) in visible_ids
            else:
                visible = int(native_menu.id) in authorized_ids
        else:
            visible = True

        if native_action:
            if "groups_id" in native_action._fields:
                action_groups = native_action.sudo().groups_id
                groups_allowed = (
                    not action_groups
                    or bool(action_groups & self.env.user.groups_id)
                )
            else:
                groups_allowed = True
            try:
                native_action.with_user(self.env.user).check_access_rights("read")
                action_acl_allowed = True
            except Exception:
                action_acl_allowed = False
        else:
            groups_allowed = False
            action_acl_allowed = False

        model_name = self._action_model(native_action) if native_action else ""
        model_acl_allowed = True
        if model_name:
            try:
                model_acl_allowed = bool(
                    self.env[model_name]
                    .with_user(self.env.user)
                    .check_access_rights(access_mode or "read", raise_exception=False)
                )
            except Exception:
                model_acl_allowed = False

        if native_menu and not action_bound and not scene_bound and not requested_action:
            entry_kind = "container"
            allowed = False
            reason_code = ""
        elif not native_action:
            entry_kind = "scene" if native_menu else "action"
            allowed = False
            reason_code = "NATIVE_ACTION_MISSING"
        elif not groups_allowed:
            entry_kind = "action"
            allowed = False
            reason_code = "NATIVE_ACTION_GROUP_DENIED"
        elif not action_acl_allowed:
            entry_kind = "action"
            allowed = False
            reason_code = "NATIVE_ACTION_RECORD_DENIED"
        elif not model_acl_allowed:
            entry_kind = "action"
            allowed = False
            reason_code = "NATIVE_MODEL_ACL_DENIED"
        else:
            entry_kind = "scene" if scene_bound else "action"
            allowed = bool(visible)
            reason_code = "" if visible else "NATIVE_MENU_NOT_VISIBLE"

        return {
            "visible": bool(visible),
            "allowed": bool(allowed),
            "entry_kind": entry_kind,
            "menu_id": int(native_menu.id) if native_menu else 0,
            "menu_xmlid": self._record_xmlid(native_menu) if native_menu else str(menu_xmlid or ""),
            "action_id": int(native_action.id) if native_action else 0,
            "action_xmlid": self._record_xmlid(native_action) if native_action else str(action_xmlid or ""),
            "action_model": str(native_action._name) if native_action else "",
            "target_model": model_name,
            "reason_code": reason_code,
            "source_authority": "odoo_native_menu_action_acl",
        }

    def _resolve_menu(self, *, menu_id: int = 0, menu_xmlid: str = ""):
        if menu_xmlid:
            menu = self.env.ref(str(menu_xmlid), raise_if_not_found=False)
        else:
            menu = self.env["ir.ui.menu"].browse(int(menu_id or 0)).exists()
        return menu if menu and menu._name == "ir.ui.menu" else None

    def _resolve_action(self, *, action_id: int = 0, action_xmlid: str = ""):
        if action_xmlid:
            action = self.env.ref(str(action_xmlid), raise_if_not_found=False)
            return action if action and action._name in self.ACTION_MODELS else None
        action_id = int(action_id or 0)
        if action_id <= 0:
            return None
        for model_name in self.ACTION_MODELS:
            action = self.env[model_name].sudo().browse(action_id).exists()
            if action:
                return action
        return None

    @staticmethod
    def _action_model(action) -> str:
        if not action:
            return ""
        model_name = str(getattr(action, "res_model", "") or "").strip()
        if model_name:
            return model_name
        metadata = action.sudo()
        model = getattr(getattr(metadata, "model_id", None), "model", "")
        return str(model or "").strip()

    @staticmethod
    def _record_xmlid(record) -> str:
        if not record:
            return ""
        try:
            return str(record.get_external_id().get(record.id) or "").strip()
        except Exception:
            return ""

    def _export_menu_facts(self, visible_ids: set[int]) -> MenuFactSnapshot:
        menu_model = self.env["ir.ui.menu"]
        if not visible_ids:
            return MenuFactSnapshot(flat=[], tree=[], source_authority=self.source_authority_contract())

        menus = menu_model.browse(sorted(visible_ids)).exists()
        raw_action_map = self._read_action_raw_map(visible_ids)
        group_xmlids = self._read_group_xmlids(menus)
        menu_xmlids = self._read_menu_xmlids(menus)

        by_id: dict[int, dict] = {}
        for menu in menus:
            menu_id = int(menu.id)
            parent_id = int(menu.parent_id.id) if menu.parent_id else None
            groups = []
            for group in menu.groups_id:
                xmlid = group_xmlids.get(int(group.id))
                groups.append(
                    {
                        "id": int(group.id),
                        "xmlid": xmlid or "",
                        "name": str(group.display_name or group.name or ""),
                    }
                )
            groups.sort(key=lambda item: (item["xmlid"] or f"id:{item['id']}"))

            child_ids = [
                int(child.id)
                for child in menu.child_id.sorted(lambda row: (row.sequence or 10, row.id))
                if int(child.id) in visible_ids
            ]
            action_raw = str(raw_action_map.get(menu_id) or "").strip()
            by_id[menu_id] = {
                "menu_id": menu_id,
                "menu_xmlid": menu_xmlids.get(menu_id, ""),
                "name": str(menu.name or ""),
                "parent_id": parent_id,
                "complete_name": str(menu.complete_name or ""),
                "sequence": int(menu.sequence or 0),
                "action_raw": action_raw,
                "has_action": bool(action_raw),
                "groups": groups,
                "web_icon": str(menu.web_icon or ""),
                "child_ids": child_ids,
            }

        self._attach_action_facts(by_id)

        flat = sorted(
            by_id.values(),
            key=lambda row: (
                row["complete_name"],
                row["sequence"],
                row["menu_id"],
            ),
        )
        tree = self._build_tree(by_id)
        return MenuFactSnapshot(flat=flat, tree=tree, source_authority=self.source_authority_contract())

    def _visible_menu_ids(self, menu_model) -> set[int]:
        try:
            return {int(menu_id) for menu_id in menu_model._visible_menu_ids()}
        except Exception:
            return set()

    def _authorized_menu_ids(self) -> set[int]:
        """Menu nodes the current user's groups grant, mirroring Odoo's own ACL.

        The filter is the node-level ``groups_id`` intersection Odoo's
        ``_visible_menu_ids`` applies before it considers actions, so a granted
        carrier is authorized regardless of whether it owns an action and
        regardless of whether an intermediate folder is granted to the user.
        Fail closed: an unreadable menu registry yields no authorized carriers
        instead of falling back to a wider projection.
        """
        menu_model = self.env["ir.ui.menu"]
        try:
            menus = menu_model.with_context({"ir.ui.menu.full_list": True}).search([]).sudo()
        except Exception:
            return set()
        user_groups = self.env.user.groups_id
        try:
            user_groups = user_groups - self.env.ref("base.group_no_one")
        except Exception:
            pass
        allowed = menus.filtered(
            lambda menu: not menu.groups_id or bool(menu.groups_id & user_groups)
        )
        return {int(menu.id) for menu in allowed}

    def _read_menu_xmlids(self, menus) -> dict[int, str]:
        menu_ids = [int(menu.id) for menu in menus]
        if not menu_ids:
            return {}
        model_data = self.env["ir.model.data"].sudo().search(
            [("model", "=", "ir.ui.menu"), ("res_id", "in", menu_ids)]
        )
        return {
            int(row.res_id): f"{row.module}.{row.name}"
            for row in model_data
            if row.module and row.name
        }

    def _read_action_raw_map(self, visible_ids: set[int]) -> dict[int, str]:
        query = """
            SELECT id, action
            FROM ir_ui_menu
            WHERE id = ANY(%s)
        """
        self.env.cr.execute(query, (list(visible_ids),))
        rows = self.env.cr.fetchall()
        return {int(menu_id): str(action or "") for menu_id, action in rows}

    def _read_group_xmlids(self, menus) -> dict[int, str]:
        group_ids = list({int(group.id) for menu in menus for group in menu.groups_id})
        if not group_ids:
            return {}
        model_data = self.env["ir.model.data"].sudo().search(
            [
                ("model", "=", "res.groups"),
                ("res_id", "in", group_ids),
            ]
        )
        mapping: dict[int, str] = {}
        for row in model_data:
            mapping[int(row.res_id)] = f"{row.module}.{row.name}"
        return mapping

    def _build_tree(self, by_id: dict[int, dict]) -> list[dict]:
        children_by_parent: dict[int | None, list[int]] = {}
        for row in by_id.values():
            parent_id = row["parent_id"]
            if parent_id not in by_id:
                parent_id = None
            children_by_parent.setdefault(parent_id, []).append(row["menu_id"])

        for parent_id, rows in children_by_parent.items():
            rows.sort(key=lambda menu_id: (by_id[menu_id]["sequence"], menu_id))

        def _node(menu_id: int) -> dict:
            base = by_id[menu_id]
            return {
                "menu_id": base["menu_id"],
                "menu_xmlid": base["menu_xmlid"],
                "name": base["name"],
                "parent_id": base["parent_id"],
                "complete_name": base["complete_name"],
                "sequence": base["sequence"],
                "action_raw": base["action_raw"],
                "action_type": base["action_type"],
                "action_id": base["action_id"],
                "action_model": base["action_model"],
                "action_exists": base["action_exists"],
                "action_meta": base["action_meta"],
                "action_parse_error": base["action_parse_error"],
                "has_action": base["has_action"],
                "groups": base["groups"],
                "web_icon": base["web_icon"],
                "child_ids": base["child_ids"],
                "children": [_node(child_id) for child_id in children_by_parent.get(menu_id, [])],
            }

        return [_node(menu_id) for menu_id in children_by_parent.get(None, [])]

    def _attach_action_facts(self, by_id: dict[int, dict]) -> None:
        bindings: dict[int, dict] = {}
        ids_by_model: dict[str, set[int]] = {}

        for menu_id, row in by_id.items():
            parsed = self._parse_action_raw(str(row.get("action_raw") or ""))
            bindings[menu_id] = parsed
            action_model = parsed["action_model"]
            action_id = parsed["action_id"]
            if action_model and isinstance(action_id, int) and action_id > 0:
                ids_by_model.setdefault(action_model, set()).add(action_id)

        action_facts = self._read_action_facts(ids_by_model)

        for menu_id, row in by_id.items():
            parsed = bindings[menu_id]
            action_model = parsed["action_model"]
            action_id = parsed["action_id"]
            key = (action_model, action_id)
            raw_fact = action_facts.get(key)
            row["action_type"] = parsed["action_type"]
            row["action_id"] = action_id
            row["action_model"] = action_model
            row["action_exists"] = bool(raw_fact and raw_fact.get("action_exists"))
            row["action_meta"] = raw_fact.get("action_meta") if raw_fact else {}
            row["action_parse_error"] = parsed["action_parse_error"]
            if action_model and action_model not in self.ACTION_MODELS and not row["action_parse_error"]:
                row["action_parse_error"] = "unsupported_action_model"
            if row["has_action"] and action_model in self.ACTION_MODELS and not row["action_exists"] and not row["action_parse_error"]:
                row["action_parse_error"] = "action_not_found"

    def _parse_action_raw(self, action_raw: str) -> dict:
        value = str(action_raw or "").strip()
        if not value:
            return {
                "action_type": "",
                "action_id": None,
                "action_model": "",
                "action_parse_error": "",
            }
        if "," not in value:
            return {
                "action_type": "",
                "action_id": None,
                "action_model": "",
                "action_parse_error": "invalid_action_raw",
            }
        model_name, action_id_raw = value.split(",", 1)
        model_name = str(model_name or "").strip()
        try:
            action_id = int(str(action_id_raw or "").strip())
        except Exception:
            return {
                "action_type": model_name,
                "action_id": None,
                "action_model": model_name,
                "action_parse_error": "invalid_action_id",
            }
        if action_id <= 0:
            return {
                "action_type": model_name,
                "action_id": None,
                "action_model": model_name,
                "action_parse_error": "invalid_action_id",
            }
        return {
            "action_type": model_name,
            "action_id": action_id,
            "action_model": model_name,
            "action_parse_error": "",
        }

    def _read_action_facts(self, ids_by_model: dict[str, set[int]]) -> dict[tuple[str, int | None], dict]:
        out: dict[tuple[str, int | None], dict] = {}
        for model_name, action_ids in ids_by_model.items():
            ids = sorted({int(item) for item in action_ids if isinstance(item, int) and item > 0})
            if not ids:
                continue
            if model_name not in self.ACTION_MODELS:
                for action_id in ids:
                    out[(model_name, action_id)] = {
                        "action_exists": False,
                        "action_meta": {},
                    }
                continue
            records = self.env[model_name].sudo().browse(ids).exists()
            existing = {int(record.id): record for record in records}
            for action_id in ids:
                record = existing.get(action_id)
                if not record:
                    out[(model_name, action_id)] = {
                        "action_exists": False,
                        "action_meta": {},
                    }
                    continue
                out[(model_name, action_id)] = {
                    "action_exists": True,
                    "action_meta": self._build_action_meta(model_name, record),
                }
        return out

    def _build_action_meta(self, model_name: str, record) -> dict:
        if model_name != "ir.actions.act_window":
            return {}
        view_id = int(record.view_id.id) if getattr(record, "view_id", None) else None
        return {
            "res_model": str(record.res_model or ""),
            "view_mode": str(record.view_mode or ""),
            "view_id": view_id,
            "domain": str(record.domain or ""),
            "context": str(record.context or ""),
        }

    def audit_menu_facts(self, flat: list[dict]) -> dict:
        rows = [row for row in (flat or []) if isinstance(row, dict)]
        by_id = {
            int(row.get("menu_id")): row
            for row in rows
            if isinstance(row.get("menu_id"), int)
        }

        orphan_menus: list[dict] = []
        empty_menus: list[dict] = []
        invalid_action_menus: list[dict] = []
        mixed_menus: list[dict] = []
        sequence_missing: list[dict] = []
        sequence_duplicate: list[dict] = []

        sibling_sequence_index: dict[int | None, dict[int, list[int]]] = {}

        for row in rows:
            menu_id = row.get("menu_id")
            parent_id = row.get("parent_id")
            child_ids = row.get("child_ids") if isinstance(row.get("child_ids"), list) else []
            action_raw = str(row.get("action_raw") or "").strip()
            parse_error = str(row.get("action_parse_error") or "").strip()
            action_exists = bool(row.get("action_exists"))
            sequence = row.get("sequence")

            if isinstance(parent_id, int) and parent_id not in by_id:
                orphan_menus.append(self._menu_ref(row, reason="parent_not_found"))

            if not action_raw and not child_ids:
                empty_menus.append(self._menu_ref(row, reason="no_action_no_children"))

            if action_raw and (parse_error or not action_exists):
                reason = parse_error or "action_not_found"
                invalid_action_menus.append(self._menu_ref(row, reason=reason))

            if action_raw and child_ids:
                mixed_menus.append(self._menu_ref(row, reason="has_action_and_children"))

            if not isinstance(sequence, int):
                sequence_missing.append(self._menu_ref(row, reason="sequence_missing_or_invalid"))
            bucket = sibling_sequence_index.setdefault(parent_id if isinstance(parent_id, int) else None, {})
            if isinstance(sequence, int):
                bucket.setdefault(sequence, []).append(int(menu_id) if isinstance(menu_id, int) else -1)

        for parent_id, seq_map in sibling_sequence_index.items():
            for sequence, menu_ids in seq_map.items():
                valid_ids = [menu_id for menu_id in menu_ids if isinstance(menu_id, int) and menu_id > 0]
                if len(valid_ids) <= 1:
                    continue
                sequence_duplicate.append(
                    {
                        "parent_id": parent_id,
                        "sequence": sequence,
                        "menu_ids": sorted(valid_ids),
                    }
                )

        directory_menu_count = sum(
            1
            for row in rows
            if not str(row.get("action_raw") or "").strip()
        )
        action_menu_count = sum(
            1
            for row in rows
            if str(row.get("action_raw") or "").strip()
        )

        return {
            "source_authority": self.source_authority_contract(),
            "summary": {
                "menu_total": len(rows),
                "directory_menu_count": directory_menu_count,
                "action_menu_count": action_menu_count,
                "anomaly_menu_count": len(
                    {
                        item["menu_id"]
                        for item in (orphan_menus + empty_menus + invalid_action_menus + mixed_menus)
                        if isinstance(item.get("menu_id"), int)
                    }
                ),
            },
            "anomalies": {
                "orphan_menus": orphan_menus,
                "empty_menus": empty_menus,
                "invalid_action_menus": invalid_action_menus,
                "mixed_menus": mixed_menus,
                "sequence_risk": {
                    "missing_or_invalid": sequence_missing,
                    "duplicate": sequence_duplicate,
                },
            },
        }

    def _menu_ref(self, row: dict, reason: str) -> dict:
        return {
            "menu_id": row.get("menu_id"),
            "name": row.get("name"),
            "parent_id": row.get("parent_id"),
            "complete_name": row.get("complete_name"),
            "action_raw": row.get("action_raw"),
            "reason": reason,
        }
