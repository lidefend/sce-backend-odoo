# -*- coding: utf-8 -*-
"""
services/view_Parser/parsers Kanban Pivot Graph.py

kanban / pivot / graph 解析
"""
from lxml import etree
import logging
from odoo.addons.smart_core.core.native_qweb_semantics import (
    project_qweb_semantics,
)

_logger = logging.getLogger(__name__)


class _KanbanPivotGraphParserMixin:
    SOURCE_KIND = "odoo_kanban_pivot_graph_view_parser_mixin"
    SOURCE_AUTHORITIES = ("ir.ui.view:kanban", "ir.ui.view:pivot", "ir.ui.view:graph", "ir.model.fields")
    NO_BUSINESS_FACT_AUTHORITY = True
    _GRAPH_GROUPABLE_TYPES = {
        "boolean", "char", "date", "datetime", "integer",
        "many2one", "many2many", "selection", "tags",
    }

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "view_parser_mixin_only": True,
        }

    # ---------------- kanban 解析 ----------------
    def _parse_kanban_view(self, arch, fields_info, root=None):
        out = {
            "template_qweb": None,
            "quick_create": True,
            "stages_field": "stage_id",
            "default_group_by": None,
            "class_list": [],
            "decorations": [],
            "fields": [],
            "collection_presentation": {
                "semantic": "card",
                "label": "卡片",
                "group_field": None,
                "capabilities": {"grouped_lanes": False},
                "source": "native_view_derived",
            },
        }
        try:
            if root is None and not arch:
                return out
            if root is None:
                root = etree.fromstring(arch.encode('utf-8'))
            if root.tag != 'kanban':
                kn = root.xpath('.//kanban')
                if kn:
                    root = kn[0]

            out["default_group_by"] = root.get('default_group_by') or None
            if out["default_group_by"]:
                out["stages_field"] = out["default_group_by"]

            qc = root.get('quick_create')
            if isinstance(qc, str):
                qc_l = qc.strip().lower()
                out["quick_create"] = qc_l not in ('0', 'false', 'no', 'off')

            cls = root.get('class') or ''
            if cls.strip():
                out["class_list"] = [c for c in cls.strip().split() if c]
            for k, v in (root.attrib or {}).items():
                if k.startswith('decoration-') and v:
                    out["decorations"].append({
                        "class": k.replace('decoration-', ''),
                        "expr_raw": v,
                        "expr": self._safe_eval_expr(v)
                    })

            seen_fields = set()
            known_fields = set((fields_info or {}).keys())
            for field_node in root.xpath('.//field[@name]'):
                fname = (field_node.get('name') or '').strip()
                if not fname or fname in seen_fields:
                    continue
                if known_fields and fname not in known_fields:
                    continue
                seen_fields.add(fname)
                out["fields"].append(fname)

            # Keep operational widget occurrences in the native templates. The
            # same field may occur above the template as a plain load field.
            template_widgets = {}
            for node in root.xpath('.//templates//field[@widget="kanban_activity"]'):
                name = node.get("name")
                if name not in seen_fields:
                    continue
                dependencies = {
                    role: code for role, code in (
                        ("summary", "activity_summary"),
                        ("state", "activity_state"),
                        ("exception", "activity_exception_decoration"),
                    ) if code in known_fields
                }
                template_widgets[name] = {
                    "name": name,
                    "widget": "kanban_activity",
                    "widget_source": "native_explicit",
                    "readonly": True,
                    "widget_options": {"activityPreviewFields": dependencies},
                }
            for node in root.xpath(
                './/templates//field[@widget="label_selection" or @widget="many2one_avatar_employee"'
                ' or @widget="many2one_avatar_user" or @widget="monetary" or @widget="many2many_tags"]'
            ):
                name = node.get("name")
                if name not in seen_fields:
                    continue
                options = self._safe_eval_expr(node.get("options") or "{}")
                template_widgets[name] = {
                    "name": name,
                    "widget": node.get("widget"),
                    "widget_source": "native_explicit",
                    "readonly": True,
                    "widget_options": options if isinstance(options, dict) else {},
                }
            if template_widgets:
                out["columns_schema"] = list(template_widgets.values())

            group_field = out["default_group_by"]
            if group_field and (not known_fields or group_field in known_fields):
                out["collection_presentation"] = {
                    "semantic": "workflow_board",
                    "label": "流程看板",
                    "group_field": group_field,
                    "capabilities": {"grouped_lanes": True},
                    "source": "native_view_derived",
                }

            tmpl = root.xpath('.//templates')
            out["template_qweb"] = tmpl and etree.tostring(tmpl[0], encoding='unicode') or None
            if out["template_qweb"]:
                out["template_semantics"] = project_qweb_semantics(
                    arch=out["template_qweb"],
                    fields=fields_info,
                )
                for field_name in out["template_semantics"].get("fieldNames") or []:
                    if field_name not in out["fields"]:
                        out["fields"].append(field_name)

            quick = []
            for btn in root.xpath('.//button'):
                entry = self._button_to_action(btn, level='header')
                if entry:
                    quick.append(entry)
            if quick:
                out["quick_actions"] = quick

        except Exception:
            _logger.exception("parse kanban view failed")
        return out

    @staticmethod
    def _analysis_field_metadata(node, fields_info):
        name = node.get('name')
        native = (fields_info or {}).get(name) or {}
        result = {
            "name": name,
            "label": node.get('string') or native.get('string'),
            "fieldType": native.get('type'),
            "invisible": node.get("invisible") in ("1", "True"),
        }
        if native.get('type') == 'selection':
            result["selection"] = native.get('selection')
        return result

    # ---------------- pivot 解析 ----------------
    def _parse_pivot_view(self, arch, fields_info, root=None):
        measures, dimensions = [], []
        defaults = {}
        try:
            if root is not None or arch:
                if root is None:
                    root = etree.fromstring(arch.encode('utf-8'))
                for fld in root.xpath('.//field[@name]'):
                    name = fld.get('name')
                    ftype = fld.get('type')
                    if ftype == 'measure' or fld.get("operator") is not None:
                        measures.append({
                            **self._analysis_field_metadata(fld, fields_info),
                            "aggregate": fld.get('aggregate') or None
                        })
                    else:
                        dim_type = ftype if ftype in ('row', 'col') else None
                        dimensions.append({
                            **self._analysis_field_metadata(fld, fields_info),
                            "axis": dim_type,
                            "interval": fld.get('interval') or None
                        })
                for ms in root.xpath('.//measure[@name]'):
                    measures.append({
                        **self._analysis_field_metadata(ms, fields_info),
                        "aggregate": ms.get('aggregate') or None
                    })
                active_measures = [item["name"] for item in measures if not item["invisible"]]
                if not active_measures or self._analysis_boolean(root, "display_quantity"):
                    active_measures.insert(0, "__count")
                defaults = {
                    "rowGroupBy": self._analysis_groups(dimensions, "row"),
                    "columnGroupBy": self._analysis_groups(dimensions, "col"),
                    "measures": active_measures,
                    "disableLinking": self._analysis_boolean(root, "disable_linking"),
                    "order": root.get("default_order") or "",
                }
        except Exception:
            _logger.exception("parse pivot view failed")
        return {"measures": measures, "dimensions": dimensions, "defaults": defaults}

    @staticmethod
    def _analysis_boolean(root, name, default=False):
        value = root.get(name)
        return str(value).lower() in ("1", "true") if value is not None else default

    @staticmethod
    def _analysis_groups(dimensions, axis=None):
        return [
            item["name"] + (f":{item['interval']}" if item["interval"] else "")
            for item in dimensions
            if not item["invisible"] and (axis is None or item.get("axis") == axis)
        ]

    # ---------------- graph 解析 ----------------
    def _parse_graph_view(self, arch, fields_info, root=None):
        measures, dimensions = [], []
        type_default = "bar"
        defaults = {}
        try:
            if root is not None or arch:
                if root is None:
                    root = etree.fromstring(arch.encode('utf-8'))
                type_default = root.get('type') or type_default
                for fld in root.xpath('.//field[@name]'):
                    name = fld.get('name')
                    ftype = fld.get('type')
                    if name == "id":
                        continue
                    if ftype == 'measure':
                        measures.append({
                            **self._analysis_field_metadata(fld, fields_info),
                            "aggregate": fld.get('aggregate') or None,
                            "format": fld.get('format') or None
                        })
                    else:
                        metadata = self._analysis_field_metadata(fld, fields_info)
                        if metadata["fieldType"] and metadata["fieldType"] not in self._GRAPH_GROUPABLE_TYPES:
                            continue
                        dimensions.append({
                            **metadata,
                            "interval": fld.get('interval') or None
                        })
                for ms in root.xpath('.//measure[@name]'):
                    name = ms.get('name')
                    measures.append({
                        **self._analysis_field_metadata(ms, fields_info),
                        "aggregate": ms.get('aggregate') or None,
                        "format": ms.get('format') or None
                    })
                visible = [item["name"] for item in measures if not item["invisible"]]
                defaults = {
                    "groupBy": self._analysis_groups(dimensions),
                    "measure": visible[-1] if visible else "__count",
                    "disableLinking": self._analysis_boolean(root, "disable_linking"),
                    "stacked": self._analysis_boolean(root, "stacked", True),
                    "cumulated": self._analysis_boolean(root, "cumulated"),
                    "cumulatedStart": self._analysis_boolean(root, "cumulated_start"),
                    "order": (root.get("order") or "").upper(),
                }
        except Exception:
            _logger.exception("parse graph view failed")
        return {"type_default": type_default, "measures": measures, "dimensions": dimensions, "defaults": defaults}
