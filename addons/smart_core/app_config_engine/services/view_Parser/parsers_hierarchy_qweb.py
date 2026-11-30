# -*- coding: utf-8 -*-
"""Lossless projections for native hierarchy views and QWeb templates."""
from __future__ import annotations

from typing import Any

from lxml import etree
from odoo.addons.smart_core.core.native_qweb_semantics import (
    project_qweb_semantics,
)


class _HierarchyQwebParserMixin:
    SOURCE_KIND = "odoo_hierarchy_qweb_parser_mixin"
    SOURCE_AUTHORITIES = (
        "ir.ui.view:hierarchy",
        "ir.ui.view:qweb",
        "ir.model.fields",
    )
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict[str, Any]:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "view_parser_mixin_only": True,
        }

    @staticmethod
    def _native_bool(value: Any) -> bool:
        return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}

    @staticmethod
    def _escaped_locator_value(value: Any) -> str:
        return str(value or "").replace("~", "~0").replace("/", "~1")

    def _structural_node_occurrences(self, root: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        source_position = 0

        def visit(node: Any, parent_locator: str) -> None:
            nonlocal source_position
            raw_tag = getattr(node, "tag", "")
            tag = raw_tag if isinstance(raw_tag, str) else ""
            if not tag:
                return
            attributes = dict(getattr(node, "attrib", {}) or {})
            identity = attributes.get("name") or attributes.get("t-name") or ""
            parent = getattr(node, "getparent", lambda: None)()
            siblings = list(parent) if parent is not None else [node]
            matching = [
                sibling for sibling in siblings
                if getattr(sibling, "tag", "") == tag
                and str(
                    (getattr(sibling, "attrib", {}) or {}).get("name")
                    or (getattr(sibling, "attrib", {}) or {}).get("t-name")
                    or ""
                ) == str(identity)
            ]
            occurrence_index = next(
                (
                    index for index, sibling in enumerate(matching, 1)
                    if sibling is node
                ),
                1,
            )
            identity_key = "name" if attributes.get("name") else (
                "t-name" if attributes.get("t-name") else ""
            )
            identity_part = (
                f"[{identity_key}={self._escaped_locator_value(identity)}]"
                if identity_key else f"[{occurrence_index}]"
            )
            if identity_key and len(matching) > 1:
                identity_part += f"[{occurrence_index}]"
            locator = (
                f"{parent_locator}/{tag}{identity_part}"
                if parent_locator else f"{tag}{identity_part}"
            )
            rows.append({
                "tag": tag,
                "native_locator": locator,
                "occurrence_index": occurrence_index,
                "source_position": source_position,
                "attributes": attributes,
                "text": str(getattr(node, "text", "") or "").strip(),
                "tail": str(getattr(node, "tail", "") or "").strip(),
            })
            source_position += 1
            for child in node:
                visit(child, locator)

        visit(root, "")
        return rows

    def _field_occurrences(
        self,
        root: Any,
        fields_info: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        from odoo.addons.smart_core.utils.native_field_descriptor import (
            project_native_field_descriptor,
        )

        rows: list[dict[str, Any]] = []
        seen: dict[str, int] = {}
        for field in root.xpath(".//field[@name]") if root is not None else []:
            name = str(field.get("name") or "").strip()
            if not name:
                continue
            seen[name] = seen.get(name, 0) + 1
            metadata = (fields_info or {}).get(name) or {}
            descriptor = project_native_field_descriptor(
                name,
                metadata,
                label=field.get("string") or None,
                widget=field.get("widget") or "",
            )
            rows.append({
                "name": name,
                "occurrence_index": seen[name],
                "label": str(descriptor.get("label") or name),
                "widget": str(field.get("widget") or ""),
                "field_type": str(descriptor.get("type") or ""),
                "currency_field": str(descriptor.get("currencyField") or ""),
                "digits": list(descriptor.get("digits") or []),
                "modifiers": str(field.get("modifiers") or ""),
                "attributes": dict(field.attrib),
                "fieldDescriptor": descriptor,
            })
        return rows

    def _parse_hierarchy_view(
        self,
        arch: str,
        fields_info: dict[str, Any] | None = None,
        root: Any = None,
        order: str = "id asc",
    ) -> dict[str, Any]:
        if root is None and not arch:
            raise ValueError("hierarchy view arch is required")
        if root is None:
            root = etree.fromstring(arch.encode("utf-8"))
        if str(root.tag or "") != "hierarchy":
            matches = root.xpath(".//hierarchy")
            if not matches:
                raise ValueError("hierarchy view root is required")
            root = matches[0]

        parent_field = str(root.get("parent_field") or "parent_id").strip()
        child_field = str(root.get("child_field") or "").strip()
        field_rows = self._field_occurrences(root, fields_info)
        field_names = list(dict.fromkeys(row["name"] for row in field_rows))
        label_field = next(
            (name for name in ("display_name", "name") if name in field_names),
            field_names[0] if field_names else "",
        )
        template_names = [
            str(node.get("t-name") or "").strip()
            for node in root.xpath(".//t[@t-name]")
            if str(node.get("t-name") or "").strip()
        ]
        actions = []
        for button in root.xpath(".//button[@name]"):
            button_type = str(button.get("type") or "").strip().lower()
            if button_type not in {"object", "action"}:
                continue
            actions.append({
                "name": str(button.get("name") or "").strip(),
                "type": button_type,
                "string": str(button.get("string") or "").strip(),
                "attributes": dict(button.attrib),
            })
        return {
            "view_type": "hierarchy",
            "parent_field": parent_field,
            "child_field": child_field,
            "label_field": label_field,
            "draggable": self._native_bool(root.get("draggable")),
            "icon": str(root.get("icon") or "fa-share-alt o_hierarchy_icon"),
            "js_class": str(root.get("js_class") or ""),
            "order": str(order or "id asc"),
            "fields": field_rows,
            "field_occurrences": field_rows,
            "node_occurrences": self._structural_node_occurrences(root),
            "template_names": template_names,
            "actions": actions,
            "native_attrs": dict(root.attrib),
            "source_authority": {
                "kind": "native_hierarchy_view_projection",
                "authorities": ["ir.ui.view:hierarchy", "ir.model.fields"],
                "projection_only": True,
                "no_business_fact_authority": True,
            },
        }

    def _parse_qweb_view(
        self,
        arch: str,
        *,
        root: Any = None,
        identity: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if root is None and not arch:
            raise ValueError("qweb view arch is required")
        if root is None:
            root = etree.fromstring(arch.encode("utf-8"))
        nodes = self._structural_node_occurrences(root)
        template_names = [
            str(row["attributes"].get("t-name") or "").strip()
            for row in nodes
            if str(row["attributes"].get("t-name") or "").strip()
        ]
        field_nodes = [
            row for row in nodes
            if (
                row["tag"] == "field"
                and str(row["attributes"].get("name") or "").strip()
            ) or any(
                str(row["attributes"].get(key) or "").strip()
                for key in ("t-field", "t-esc", "t-out", "t-raw")
            )
        ]
        expression_nodes = [
            row for row in nodes
            if any(key.startswith("t-") for key in row["attributes"])
        ]
        action_nodes = [
            row for row in nodes
            if row["tag"] == "button"
            and str(row["attributes"].get("name") or "").strip()
            and str(row["attributes"].get("type") or "").strip().lower()
            in {"object", "action"}
        ]
        include_nodes = [
            row for row in nodes
            if str(row["attributes"].get("t-call") or "").strip()
        ]
        identity_row = identity if isinstance(identity, dict) else {}
        return {
            "view_type": "qweb",
            "identity": {
                "view_id": int(identity_row.get("view_id") or 0),
                "xml_id": str(identity_row.get("xml_id") or ""),
                "name": str(identity_row.get("name") or ""),
                "model": str(identity_row.get("model") or ""),
                "key": str(identity_row.get("key") or ""),
                "inherit_id": int(identity_row.get("inherit_id") or 0),
            },
            "root_tag": str(root.tag or ""),
            "template_names": template_names,
            "node_occurrences": nodes,
            "field_occurrences": field_nodes,
            "expression_occurrences": expression_nodes,
            "action_occurrences": action_nodes,
            "include_occurrences": include_nodes,
            "native_attrs": dict(root.attrib),
            "semantics": project_qweb_semantics(
                root=root,
                model=str(identity_row.get("model") or ""),
                identity=identity_row,
            ),
            "raw_template_execution": False,
            "contract_semantic_execution": True,
            "source_authority": {
                "kind": "native_qweb_structure_projection",
                "authorities": ["ir.ui.view:qweb"],
                "projection_only": True,
                "no_business_fact_authority": True,
            },
        }
