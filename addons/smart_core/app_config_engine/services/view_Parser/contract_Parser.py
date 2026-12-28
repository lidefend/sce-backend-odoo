# -*- coding: utf-8 -*-
"""
services/view_Parser/contract_Parser.py

Odoo 模型入口：app.view.parser
将各解析 Mixin 汇总，输出契约 2.0 结构。
"""
from odoo import models, api
import logging

from .base import _BaseViewParserMixin
from importlib import import_module
from lxml import etree

_logger = logging.getLogger(__name__)

LEGACY_MIXIN_MODULES = {
    "_TreeFormParserMixin": "odoo.addons.smart_core.app_config_engine.services.view_Parser.parsers Tree Form",
    "_KanbanPivotGraphParserMixin": "odoo.addons.smart_core.app_config_engine.services.view_Parser.parsers Kanban Pivot Graph",
    "_CalendarGanttActivitySearchParserMixin": (
        "odoo.addons.smart_core.app_config_engine.services.view_Parser.parsers_Calendar_Gantt Activity"
    ),
    "_HierarchyQwebParserMixin": (
        "odoo.addons.smart_core.app_config_engine.services.view_Parser.parsers_hierarchy_qweb"
    ),
}


def _load_legacy_mixin(class_name):
    """Load parser mixins kept under legacy filenames with spaces."""
    module = import_module(LEGACY_MIXIN_MODULES[class_name])
    return getattr(module, class_name)


_TreeFormParserMixin = _load_legacy_mixin("_TreeFormParserMixin")
_KanbanPivotGraphParserMixin = _load_legacy_mixin("_KanbanPivotGraphParserMixin")
_CalendarGanttActivitySearchParserMixin = _load_legacy_mixin("_CalendarGanttActivitySearchParserMixin")
_HierarchyQwebParserMixin = _load_legacy_mixin("_HierarchyQwebParserMixin")


class OdooViewParser(_BaseViewParserMixin,
                     _TreeFormParserMixin,
                     _KanbanPivotGraphParserMixin,
                     _CalendarGanttActivitySearchParserMixin,
                     _HierarchyQwebParserMixin,
                     models.AbstractModel):
    """对外唯一模型入口。"""
    _name = 'app.view.parser'
    _description = 'Lossless Odoo View Parser (Contract 2.0)'
    SOURCE_KIND = "odoo_view_contract_parser_projection"
    SOURCE_AUTHORITIES = ("ir.ui.view", "ir.model.fields", "odoo.get_views", "odoo.get_view")
    NO_BUSINESS_FACT_AUTHORITY = True

    @api.model
    def source_authority_contract(self):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": self.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": "app.view.parser",
        }

    # ---------------- 公共入口 ----------------
    @api.model
    def parse_odoo_view(self, model_name, view_type, view_data=None):
        """
        保真解析 Odoo 原生视图，返回完整结构（单视图或多视图）
        返回：
          - 单视图：dict（标准化视图块）
          - 多视图：{ view_type: dict, ... }
        """
        view_types = self._normalize_view_types(view_type)
        if view_types == ["qweb"]:
            return self._parse_qweb_odoo_view(model_name, view_data)

        if len(view_types) > 1:
            if view_data:
                raise ValueError("explicit view_data requires exactly one view type")
            out = {}
            for vt in view_types:
                out[vt] = self._get_and_parse_view(model_name, vt)
            return out
        else:
            return self._get_and_parse_view(model_name, view_types[0], view_data=view_data)

    # ---------------- 主流程 ----------------
    def _get_and_parse_view(self, model_name, view_type, *, view_data=None):
        """
        获取最终视图（已合并继承）并解析为标准化结构
        - 首选 model.get_views(..., options={'toolbar': True})
        - 兼容 model.get_view(view_type=...)
        - 兼容回退 fields_view_get(view_type=..., toolbar=True)
        """
        # Use the current user for view composition. Odoo's get_view applies
        # groups while resolving inherited XML, and the custom client must
        # receive the same structure as the native client for that user.
        model = self.env[model_name]
        odoo_view = view_data if isinstance(view_data, dict) else self._safe_get_view_data(model, view_type)
        arch = (odoo_view or {}).get('arch') or ''
        root = self._view_root(odoo_view)
        fields_info = self._enrich_view_fields_info(
            model,
            arch,
            (odoo_view or {}).get('fields') or {},
            root=root,
            fields_snapshot=(odoo_view or {}).get('_fields_snapshot'),
        )
        toolbar_raw = (odoo_view or {}).get('toolbar') or {}

        _logger.debug("VIEW_PARSER_DEBUG: model=%s view_type=%s arch_length=%s fields_count=%s",
                     model_name, view_type, len(arch) if arch else 0, len(fields_info))
        if arch:
            _logger.debug("VIEW_PARSER_DEBUG: arch_preview=%s", arch[:200])

        parsed_structure = self._lossless_parse_xml(root if root is not None else arch)

        # search 合并（主视图内嵌） + 独立 search 视图
        try:
            if view_type in ('form', 'tree'):
                # PageAssembler obtains the effective search contract from
                # app.search.config. Both parsers replace this local value
                # with an empty placeholder, so loading it here is discarded.
                search_view = None
            else:
                search_view = odoo_view if view_type == 'search' else self._safe_get_view_data(model, 'search')
        except Exception:
            search_view = None
        search_root = self._view_root(search_view)

        base = {
            "modifiers": self._collect_modifiers(arch, root=root),
            "search": self._merge_search(
                self._parse_search_from_arch(arch, root=root),
                self._parse_search_from_arch('', root=None if view_type == 'search' else search_root)
            ),
            "toolbar": self._normalize_toolbar(toolbar_raw),
            "order": getattr(model, '_order', 'id desc') or 'id desc',
        }

        vt = view_type
        if vt == 'tree':
            tree_blk = self._parse_tree_view(arch, fields_info, root=root, model=model)
            # tree 的 default_order 覆盖全局 order
            if tree_blk.get('default_order'):
                base["order"] = tree_blk['default_order']
            base.update(tree_blk)
        elif vt == 'form':
            form_blk = self._parse_form_view(
                arch,
                fields_info,
                model_name,
                root=root,
                parsed_structure=parsed_structure,
            )
            _logger.debug("VIEW_PARSER_DEBUG: form_blk keys=%s", list(form_blk.keys()))
            _logger.debug("VIEW_PARSER_DEBUG: form_blk layout=%s", form_blk.get('layout'))
            if form_blk.get('layout'):
                _logger.debug("VIEW_PARSER_DEBUG: form_blk layout type=%s length=%s", type(form_blk['layout']), len(form_blk['layout']))
                if len(form_blk['layout']) > 0:
                    _logger.debug("VIEW_PARSER_DEBUG: form_blk first layout item=%s", form_blk['layout'][0])
            base.update(form_blk)
        elif vt == 'kanban':
            base.update({"kanban": self._parse_kanban_view(arch, fields_info, root=root)})
        elif vt == 'pivot':
            base.update({"pivot": self._parse_pivot_view(arch, fields_info, root=root)})
        elif vt == 'graph':
            base.update({"graph": self._parse_graph_view(arch, fields_info, root=root)})
        elif vt == 'calendar':
            base.update({"calendar": self._parse_calendar_view(arch, root=root)})
        elif vt == 'gantt':
            base.update({"gantt": self._parse_gantt_view(arch, root=root)})
        elif vt == 'activity':
            base.update({"activity": self._parse_activity_view(arch, fields_info, root=root)})
        elif vt == 'hierarchy':
            base.update({
                "hierarchy": self._parse_hierarchy_view(
                    arch,
                    fields_info,
                    root=root,
                    order=base.get("order") or "id asc",
                )
            })
        elif vt == 'search':
            pass
        else:
            _logger.warning("Unknown view_type %s for %s; return minimal block.", vt, model_name)

        _logger.debug("VIEW_PARSER_DEBUG: final result keys=%s", list(base.keys()))
        return {
            "id": f"{model_name}_{view_type}",
            "model": model_name,
            "view_type": view_type,
            "original_odoo_view": self._serialize_odoo_view(odoo_view),
            "parsed_structure": parsed_structure,
            **base,
        }

    def _parse_qweb_odoo_view(self, model_name, view_data=None):
        payload = dict(view_data or {})
        view_id = int(payload.get("view_id") or 0)
        arch = str(payload.get("arch") or "").strip()
        identity = {
            "view_id": view_id,
            "xml_id": payload.get("xml_id") or "",
            "name": payload.get("name") or "",
            "model": model_name or "",
            "key": payload.get("key") or "",
            "inherit_id": int(payload.get("inherit_id") or 0),
        }
        if arch:
            root = etree.fromstring(arch.encode("utf-8"))
        elif view_id:
            view = self.env["ir.ui.view"].browse(view_id).exists()
            if not view:
                raise ValueError("qweb view identity is missing")
            view.check_access_rights("read")
            if str(view.type or "") != "qweb":
                raise ValueError("declared view_id is not a qweb view")
            root = view.get_combined_arch()
            arch = etree.tostring(root, encoding="unicode")
            identity.update({
                "xml_id": view.get_external_id().get(view.id) or "",
                "name": str(view.name or ""),
                "model": str(view.model or model_name or ""),
                "key": str(view.key or ""),
                "inherit_id": int(view.inherit_id.id or 0),
            })
        else:
            raise ValueError("qweb parsing requires arch or view_id")
        return {
            "id": f"{identity.get('model') or 'qweb'}_qweb_{view_id or identity.get('name') or 'template'}",
            "model": identity.get("model") or model_name or "",
            "view_type": "qweb",
            "original_odoo_view": identity,
            "parsed_structure": self._lossless_parse_xml(root),
            "qweb": self._parse_qweb_view(arch, root=root, identity=identity),
        }

    def _enrich_view_fields_info(self, model, arch, fields_info, root=None, fields_snapshot=None):
        """
        Odoo get_view can omit fields that only appear inside inline x2many
        subviews. Those fields still define native form structure, so the
        parser must use fields_get as the model-level source of truth.
        """
        out = {name: dict(meta) if isinstance(meta, dict) else meta for name, meta in (fields_info or {}).items()}
        # ``many2one_reference`` resolves its target model at runtime through a
        # sibling pointer field, and ``fields_get()`` never publishes that
        # pointer.  Read it from the field object so the contract can carry the
        # declared type *and* the target-model authority instead of degrading to
        # "some record".
        for name, meta in out.items():
            if not isinstance(meta, dict):
                continue
            if str(meta.get("type") or meta.get("ttype") or "").strip().lower() != "many2one_reference":
                continue
            field = getattr(model, "_fields", {}).get(name)
            model_field = str(getattr(field, "model_field", "") or "").strip()
            if model_field:
                meta["model_field"] = model_field
        missing = []
        if root is not None or arch:
            try:
                if root is None:
                    root = self._parse_arch_root(arch)
                for el in root.xpath(".//field[@name]"):
                    fname = (el.get("name") or "").strip()
                    field_string = (el.get("string") or "").strip()
                    if fname and field_string and isinstance(out.get(fname), dict):
                        out[fname]["string"] = field_string
                        out[fname]["label"] = field_string
                    if fname and fname not in out and fname not in missing:
                        missing.append(fname)
            except Exception:
                _logger.exception("VIEW_PARSER_DEBUG: enrich fields_info parse failed")
        if not missing:
            return out
        if isinstance(fields_snapshot, dict):
            model_fields = {name: fields_snapshot.get(name) for name in missing if fields_snapshot.get(name)}
        else:
            try:
                model_fields = model.fields_get(missing)
            except Exception:
                _logger.exception("VIEW_PARSER_DEBUG: fields_get enrich failed for %s", missing)
                model_fields = {}
        for fname in missing:
            meta = (model_fields or {}).get(fname)
            if isinstance(meta, dict):
                out[fname] = meta
        for fname, meta in out.items():
            if not isinstance(meta, dict):
                continue
            if str(meta.get("type") or meta.get("ttype") or "").strip().lower() != "many2one_reference":
                continue
            field = getattr(model, "_fields", {}).get(fname)
            model_field = str(getattr(field, "model_field", "") or "").strip()
            if model_field:
                meta["model_field"] = model_field
        _logger.debug(
            "VIEW_PARSER_DEBUG: enriched fields_info with arch fields=%s",
            [name for name in missing if name in out],
        )
        return out
