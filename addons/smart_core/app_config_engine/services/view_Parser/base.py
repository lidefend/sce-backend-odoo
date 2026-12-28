# -*- coding: utf-8 -*-
"""
services/view_Parser/base.py

通用工具 & XML 保真解析 & toolbar/modifiers 等
供 contract_Parser.OdooViewParser 通过 MRO 继承使用。

注意：本文件仅提供普通 Python Mixin，不继承 Odoo 模型。
"""
from odoo import models, api, _
from odoo.tools.safe_eval import safe_eval
from lxml import etree
import logging
import json

_logger = logging.getLogger(__name__)
SOURCE_KIND = "odoo_view_parser_base_projection"
SOURCE_AUTHORITIES = ("ir.ui.view", "ir.model.fields", "odoo.get_views", "odoo.get_view")
NO_BUSINESS_FACT_AUTHORITY = True


def source_authority_contract():
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "rebuildable": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "runtime_carrier": "app_config_engine.view_parser_base",
    }


def fetch_native_view_data(model, view_type, *, view_id=False):
    """Fetch one composed native view without dropping Odoo 17 bindings.

    Odoo 17 ``get_view`` does not attach contextual actions. ``get_views``
    attaches ``toolbar`` only when ``options['toolbar']`` is true, and returns
    field metadata separately under ``models``. Preserve that native fact here
    so both the main page assembler and legacy parser consume the same source.
    """
    get_views = getattr(model, "get_views", None)
    if callable(get_views):
        # Odoo 17 resolves list architecture as tree but attaches actions to
        # the requested "list" key. Keep the internal view type unchanged.
        request_type = "list" if view_type == "tree" else view_type
        result = get_views(
            [(view_id or False, request_type)],
            options={"toolbar": True},
        )
        if isinstance(result, dict):
            views = result.get("views")
            if isinstance(views, dict):
                raw = views.get(request_type)
                if not isinstance(raw, dict) and len(views) == 1:
                    raw = next(iter(views.values()))
                if isinstance(raw, dict) and raw.get("arch"):
                    payload = dict(raw)
                    returned_models = result.get("models")
                    if isinstance(returned_models, dict):
                        payload["models"] = returned_models
                        model_fields = returned_models.get(getattr(model, "_name", ""))
                        if not payload.get("fields") and isinstance(model_fields, dict):
                            payload["fields"] = dict(model_fields)
                    return payload

    get_view = getattr(model, "get_view", None)
    if callable(get_view):
        return get_view(view_id=view_id or False, view_type=view_type)

    fields_view_get = getattr(model, "fields_view_get", None)
    if callable(fields_view_get):
        return fields_view_get(view_type=view_type, toolbar=True)
    return None


class _BaseViewParserMixin:
    """基础工具：视图读取、XML 保真、序列化、modifiers/toolbar 归一、工具函数"""

    # ---------------- 视图数据获取 ----------------
    def _parse_arch_root(self, arch):
        if not arch:
            return None
        try:
            return etree.fromstring(arch.encode('utf-8') if isinstance(arch, str) else arch)
        except Exception:
            _logger.exception("view arch parse failed")
            return None

    def _view_root(self, view_data):
        if not isinstance(view_data, dict):
            return None
        root = view_data.get('_arch_root')
        if root is None:
            root = self._parse_arch_root(view_data.get('arch') or '')
            if root is not None:
                view_data['_arch_root'] = root
        return root

    def _safe_get_view_data(self, model, view_type):
        """
        兼容不同 Odoo 版本：
        - 新：model.get_views(..., options={'toolbar': True})
        - 兼容：model.get_view(view_type=view_type)
        - 旧：model.fields_view_get(view_type=view_type, toolbar=True)
        返回：{"arch":str,"fields":dict,"toolbar":dict}
        """
        try:
            context = dict(getattr(self.env, "context", {}) or {})
            action_id = context.get("contract_action_id")
            view_id = False
            if action_id:
                act = self.env["ir.actions.act_window"].sudo().browse(int(action_id))
                if act.exists() and getattr(act, "res_model", None) == getattr(model, "_name", ""):
                    for view_spec in (act.views or []):
                        if view_spec and len(view_spec) >= 2 and view_spec[1] == view_type:
                            view_id = view_spec[0]
                            break
            data = fetch_native_view_data(model, view_type, view_id=view_id)
            if isinstance(data, dict) and data.get('arch'):
                payload = {
                    "arch": data.get('arch'),
                    "fields": data.get('fields', {}),
                    "toolbar": data.get('toolbar', {}),
                }
                if isinstance(data.get('models'), dict):
                    payload["models"] = data.get('models')
                if data.get('id') not in (None, False, ''):
                    payload["_source_view_id"] = data.get('id')
                self._view_root(payload)
                return payload
        except Exception:
            pass

        try:
            fv = model.fields_view_get(view_type=view_type, toolbar=True)
            payload = {"arch": fv.get('arch'), "fields": fv.get('fields', {}), "toolbar": fv.get('toolbar', {})}
            self._view_root(payload)
            return payload
        except Exception as e:
            _logger.error("fields_view_get failed: %s", e)
            return {"arch": "", "fields": {}, "toolbar": {}}

    # ---------------- XML 保真解析 ----------------
    def _lossless_parse_xml(self, xml_content):
        """
        保真 XML -> dict：保存 tag/attributes/text/tail/children/raw_xml
        失败时返回包含错误信息的结构，不抛异常
        """
        try:
            if not xml_content or (isinstance(xml_content, str) and not xml_content.strip()):
                return {}
            root = etree.fromstring(xml_content.encode('utf-8')) if isinstance(xml_content, str) else xml_content
            return self._xml_to_dict(root, preserve_all=True)
        except Exception as e:
            _logger.error("XML parsing failed: %s", e)
            return {'error': str(e), 'raw_content': (xml_content or '')[:200]}

    def _xml_to_dict(self, node, preserve_all=False):
        if node is None:
            return None
        tag_name = str(node.tag) if not callable(node.tag) else 'comment'
        result = {'tag': tag_name}
        if node.attrib:
            result['attributes'] = dict(node.attrib)
        if node.text and node.text.strip():
            result['text'] = node.text.strip()
        if node.tail and node.tail.strip():
            result['tail'] = node.tail.strip()
        children = []
        for child in node:
            cdict = self._xml_to_dict(child, preserve_all=preserve_all)
            if cdict:
                children.append(cdict)
        if children:
            result['children'] = children
        if preserve_all:
            try:
                result['raw_xml'] = etree.tostring(node, encoding='unicode')
            except Exception:
                result['raw_xml'] = ''
        return result

    # ---------------- 安全求值/序列化 ----------------
    def _safe_eval_expr(self, expr):
        """
        安全求值：把字符串 expr 尝试解析为 Python 对象
        - 失败返回 None，不抛异常
        - 不注入危险变量，仅使用空上下文
        """
        if not expr or not isinstance(expr, str):
            return None
        try:
            return safe_eval(expr, {})
        except Exception:
            return None

    def _serialize_odoo_view(self, odoo_view):
        """将 get_view/fields_view_get 的结果转为可 JSON 序列化结构"""
        out = {}
        for k, v in (odoo_view or {}).items():
            if str(k).startswith('_'):
                continue
            try:
                json.dumps(v)
                out[k] = v
            except Exception:
                out[k] = str(v)
        return out

    # ---------------- modifiers 收集 ----------------
    def _collect_modifiers(self, arch, root=None):
        """
        收集字段级 modifiers（为服务层后续与权限/ir.rule 合并做准备）
        - 支持 attrs/invisible/readonly/required 三类
        - 返回：
          {"field_name": {"readonly":[{"raw":"...", "parsed":[...]}], "required":[...], "invisible":[...]}}
        """
        res = {}
        try:
            if root is None and not arch:
                return {}
            if root is None:
                root = self._parse_arch_root(arch)
            if root is None:
                return {}
            for fld in root.xpath('.//field[@name]'):
                name = fld.get('name')
                if not name:
                    continue
                item = res.setdefault(name, {"readonly": [], "required": [], "invisible": []})

                # attrs
                attrs_raw = fld.get('attrs')
                attrs_parsed = self._safe_eval_expr(attrs_raw) if attrs_raw else None
                if isinstance(attrs_parsed, dict):
                    for key in ('readonly', 'required', 'invisible'):
                        if key in attrs_parsed:
                            item[key].append({"raw": attrs_raw, "parsed": attrs_parsed.get(key)})

                # 顶层布尔/表达式属性
                for key in ('readonly', 'required', 'invisible'):
                    val_raw = fld.get(key)
                    if val_raw:
                        item[key].append({"raw": val_raw, "parsed": self._safe_eval_expr(val_raw)})
        except Exception:
            _logger.exception("collect modifiers failed")
        return res

    # ---------------- toolbar 归一 ----------------
    def _normalize_toolbar(self, toolbar_raw):
        """
        Odoo 会返回 toolbar: {'print': [...], 'action':[...], 'relate':[...]}
        这里归一化为：{"header":[...],"sidebar":[...],"footer":[...]}
        """
        tb = {"header": [], "sidebar": [], "footer": []}
        raw = toolbar_raw or {}

        def _string_list(value):
            if isinstance(value, str):
                return [part.strip() for part in value.split(',') if part.strip()]
            if isinstance(value, (list, tuple, set)):
                return [str(part).strip() for part in value if str(part).strip()]
            return []

        def _coerce(items, level='header', source_group='action', default_kind='open'):
            out = []
            for it in (items or []):
                native_type = str(it.get('type') or '').strip()
                action_kind = (
                    'report'
                    if source_group == 'print' or native_type == 'ir.actions.report'
                    else default_kind
                )
                raw_groups = it.get('groups')
                if raw_groups in (None, False, ''):
                    raw_groups = it.get('groups_id')
                payload = {
                    "action_id": it.get('id'),
                    "xml_id": it.get('xml_id'),
                    "context_raw": it.get('context'),
                    "domain_raw": it.get('domain'),
                    "groups_xmlids": _string_list(raw_groups),
                    "native_type": native_type,
                    "binding_type": it.get('binding_type') or '',
                    "binding_view_types": _string_list(it.get('binding_view_types')),
                }
                for native_key in (
                    "report_name",
                    "report_type",
                    "report_file",
                    "print_report_name",
                    "res_model",
                    "sequence",
                ):
                    if it.get(native_key) not in (None, False, ''):
                        payload[native_key] = it.get(native_key)
                entry = {
                    "key": it.get('xml_id') or (it.get('id') and f"id:{it['id']}") or (it.get('name') or ''),
                    "label": it.get('name') or it.get('string') or it.get('help') or '',
                    "kind": action_kind,
                    "level": level,
                    "intent": "open",
                    "source_group": source_group,
                    "payload": payload,
                }
                out.append(entry)
            return out

        tb["header"] = (
            _coerce(raw.get('action'), 'header', source_group='action', default_kind='open')
            + _coerce(raw.get('print'), 'header', source_group='print', default_kind='open')
        )
        tb["sidebar"] = _coerce(raw.get('relate'), 'sidebar', source_group='relate', default_kind='open')
        tb["footer"]  = []
        return tb

    # ---------------- 视图类型归一 ----------------
    def _normalize_view_types(self, view_type):
        if isinstance(view_type, str):
            return [vt.strip() for vt in view_type.split(',') if vt.strip()]
        if isinstance(view_type, (list, tuple)):
            return [str(v).strip() for v in view_type if str(v).strip()]
        raise ValueError("Invalid view_type: %r" % (view_type,))

    # ---------------- 字段元信息（form 布局用） ----------------
    def _widget_for_field(self, meta):
        ftype = (meta or {}).get('type', 'char')
        mapping = {
            'many2one': 'many2one', 'one2many': 'one2many_list',
            'binary': 'image', 'html': 'html', 'text': 'textarea', 'date': 'date',
            'datetime': 'datetime', 'boolean': 'boolean', 'integer': 'integer',
            'float': 'float', 'monetary': 'monetary'
        }
        # many2many 不再默认补 many2many_tags（标签选择器），
        # 走标准多选（relation-select-editor），与表单其他关系字段渲染一致。
        #
        # 引用类型（``many2one_reference`` / ``reference``）的值是 (model, id)
        # 对，上面的别名都无法承载，视图也不会为它们声明 widget。把字段类型当作
        # widget 名透传，下游会当成显式 widget 声明并绑定该类型不能使用的文本输入
        # （文本输入组件只接受 char）。这两类保持未声明，由类型定向解析决定呈现。
        # 其余未映射类型维持原有透传，本次修复不改动无关渲染。
        if ftype in ("many2one_reference", "reference"):
            return ""
        return mapping.get(ftype, ftype)

    def _field_info_for_layout(self, field_name, fields_info):
        meta = (fields_info or {}).get(field_name, {}) or {}
        from odoo.addons.smart_core.utils.native_field_descriptor import project_native_field_descriptor
        descriptor = project_native_field_descriptor(
            field_name,
            meta,
            widget=self._widget_for_field(meta),
        )
        descriptor["widget_source"] = "model_metadata_derived"
        return descriptor
