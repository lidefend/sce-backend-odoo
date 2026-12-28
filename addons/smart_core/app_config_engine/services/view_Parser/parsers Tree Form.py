# -*- coding: utf-8 -*-
"""
services/view_Parser/parsers Tree Form.py

Tree / Form 解析、表单布局转换、按钮归一化（增强版，直接可用）
- tree：default_order / editable / create / delete / limit / 列级修饰 / 行装饰 / 行按钮 / columns_schema / search
- form：layout(notebook/page/group/field) / header_buttons / button_box(stat_buttons) / chatter / attachments /
        field_modifiers(arch + fields_info 合并) / x2many subviews（inline + 引用） / statusbar 智能识别 / search

依赖：
- _BaseViewParserMixin 中的：_safe_get_view_data, _lossless_parse_xml, _normalize_toolbar, _merge_search, _parse_search_from_arch,
  _serialize_odoo_view, _normalize_view_types 等通用能力
"""
from odoo import _
from lxml import etree
import logging
import ast
import json
import re
from odoo.addons.smart_core.utils.native_modifier import native_view_bool_attr, normalize_native_modifier
from odoo.addons.smart_core.utils.native_action_scope import (
    native_expression_references_current_record,
    native_stat_button_requires_record,
)
from odoo.addons.smart_core.utils.native_collection_presentation import (
    native_collection_presentation,
)
from odoo.addons.smart_core.utils.native_field_descriptor import project_declared_field_temporal
from odoo.addons.smart_core.core.file_transfer_policy import (
    resolve_file_upload_policy,
)
from odoo.addons.smart_core.core.native_action_permission import native_widget_navigation_method
from odoo.addons.smart_core.core.contract_runtime.semantic_resolver import (
    resolve as resolve_field_semantic,
)

_logger = logging.getLogger(__name__)


def _has_ancestor_tag(node, tag_name):
    """Walk native parent links without relying on an XPath axis."""

    get_parent = getattr(node, "getparent", None)
    current = get_parent() if callable(get_parent) else getattr(node, "_parent", None)
    while current is not None:
        if str(getattr(current, "tag", "") or "") == tag_name:
            return True
        current = getattr(current, "_parent", None)
    return False


class _TreeFormParserMixin:
    SOURCE_KIND = "odoo_tree_form_view_parser_mixin"
    SOURCE_AUTHORITIES = ("ir.ui.view:tree", "ir.ui.view:form", "ir.model.fields")
    NO_BUSINESS_FACT_AUTHORITY = True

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

    _SIMPLE_MODIFIER_RE = re.compile(
        r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(==|!=|>=|<=|>|<|=)\s*('([^']*)'|\"([^\"]*)\"|True|False|true|false|\d+(?:\.\d+)?)\s*$"
    )

    def _normalize_modifier_value(self, value):
        return normalize_native_modifier(value)

    def _normalize_modifier_structure(self, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (list, tuple)):
            return self._normalize_domain_modifier(list(value))
        if not isinstance(value, str):
            return None
        raw = value.strip()
        if not raw:
            return None
        try:
            expr = ast.parse(raw, mode='eval').body
        except Exception:
            return None
        node = self._normalize_python_modifier_expr(expr)
        if isinstance(node, dict):
            node.setdefault('raw', raw)
        return node

    def _normalize_python_modifier_expr(self, node):
        if isinstance(node, ast.Name):
            if node.id in ('True', 'False'):
                return node.id == 'True'
            return {'kind': 'field_truthy', 'field': node.id}
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, bool) else {'kind': 'static', 'value': node.value}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            child = self._normalize_python_modifier_expr(node.operand)
            return {'kind': 'not', 'expr': child} if child is not None else None
        if isinstance(node, ast.BoolOp):
            children = [self._normalize_python_modifier_expr(v) for v in node.values]
            children = [v for v in children if v is not None]
            if not children:
                return None
            return {'kind': 'all' if isinstance(node.op, ast.And) else 'any', 'exprs': children}
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            left = self._ast_field_name(node.left)
            if not left:
                return None
            op = self._ast_compare_operator(node.ops[0])
            if not op:
                return None
            normalized = {
                'kind': 'field_compare',
                'field': left,
                'operator': op,
                'value': self._ast_literal_value(node.comparators[0]),
            }
            comparator = node.comparators[0]
            if isinstance(comparator, (ast.Name, ast.Attribute)):
                right_field = self._ast_field_name(comparator)
                if right_field not in ('True', 'False', 'None'):
                    normalized.pop('value', None)
                    normalized['value_field'] = right_field
            return normalized
        return None

    def _ast_field_name(self, node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            parent = self._ast_field_name(node.value)
            return ("%s.%s" % (parent, node.attr)) if parent else node.attr
        return ""

    def _ast_compare_operator(self, op):
        if isinstance(op, ast.Eq):
            return '=='
        if isinstance(op, ast.NotEq):
            return '!='
        if isinstance(op, ast.Gt):
            return '>'
        if isinstance(op, ast.GtE):
            return '>='
        if isinstance(op, ast.Lt):
            return '<'
        if isinstance(op, ast.LtE):
            return '<='
        if isinstance(op, ast.In):
            return 'in'
        if isinstance(op, ast.NotIn):
            return 'not in'
        return ""

    def _ast_literal_value(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return [self._ast_literal_value(item) for item in node.elts]
        if isinstance(node, ast.Name):
            if node.id == 'False':
                return False
            if node.id == 'True':
                return True
            if node.id == 'None':
                return None
            return node.id
        return None

    def _normalize_domain_modifier(self, value):
        if not value:
            return False
        if len(value) == 3 and isinstance(value[0], str) and value[0] not in ('|', '&', '!'):
            return {
                'kind': 'field_compare',
                'field': value[0],
                'operator': '==' if value[1] == '=' else value[1],
                'value': value[2],
            }
        stack = list(value)
        parsed = self._parse_prefix_domain_modifier(stack)
        if parsed is not None and not stack:
            return parsed
        exprs = [parsed] if parsed is not None else []
        value = stack if parsed is not None else value
        for item in value:
            normalized = self._normalize_domain_modifier(list(item)) if isinstance(item, tuple) else None
            if normalized is not None:
                exprs.append(normalized)
        if exprs:
            return {'kind': 'all', 'exprs': exprs}
        return None

    def _parse_prefix_domain_modifier(self, stack):
        if not stack:
            return None
        token = stack.pop(0)
        if token == '|':
            left = self._parse_prefix_domain_modifier(stack)
            right = self._parse_prefix_domain_modifier(stack)
            return {'kind': 'any', 'exprs': [x for x in (left, right) if x is not None]}
        if token == '&':
            left = self._parse_prefix_domain_modifier(stack)
            right = self._parse_prefix_domain_modifier(stack)
            return {'kind': 'all', 'exprs': [x for x in (left, right) if x is not None]}
        if token == '!':
            expr = self._parse_prefix_domain_modifier(stack)
            return {'kind': 'not', 'expr': expr}
        if isinstance(token, tuple):
            return self._normalize_domain_modifier(list(token))
        return None

    def _field_widget_semantics(self, fname, widget, options):
        options = options if isinstance(options, dict) else {}
        semantics = {}
        if widget == 'analytic_distribution':
            semantics.update({
                'kind': 'weighted_relation', 'version': 1,
                'relation_model': 'account.analytic.account', 'label_field': 'display_name',
                'key_encoding': 'csv_ids', 'value_unit': '%', 'mode': 'readonly',
                'empty_text': '未分配',
            })
        if widget == 'daterange':
            end_field = (
                options.get('end_date_field')
                or options.get('related_end_date')
                or options.get('date_end')
                or options.get('end_field')
                or ''
            )
            semantics.update({
                'kind': 'date_range',
                'start_field': fname,
                'end_field': str(end_field or '').strip(),
            })
        semantic_feature = str(
            options.get('sc_semantic_feature')
            or options.get('semantic_feature')
            or ''
        ).strip()
        if semantic_feature:
            semantics['feature'] = semantic_feature
        if 'sc_readonly_empty_text' in options:
            empty_text = options.get('sc_readonly_empty_text')
            if not isinstance(empty_text, str) or not empty_text.strip() or len(empty_text.strip()) > 80:
                raise ValueError(
                    'sc_readonly_empty_text must be a non-empty string of at most 80 characters'
                )
            semantics['readonly_empty_text'] = empty_text.strip()
        return semantics

    def _resolve_action_label(self, btn_node, name_raw):
        label = (btn_node.get('string') or btn_node.get('title') or '').strip()
        if label:
            return label
        # Native object buttons may declare their translated label in markup.
        # Dynamic fields/widgets need their own renderer; do not flatten them
        # into a misleading partial label.
        descendants = list(btn_node.iter())[1:]
        static_tags = {'span', 'b', 'strong', 'i', 'em', 'small'}
        if all(node.tag in static_tags and not node.attrib for node in descendants):
            label = " ".join("".join(btn_node.itertext()).split())
            if label:
                return label
        try:
            if str(name_raw or '').strip().isdigit():
                action = self.env['ir.actions.actions'].sudo().browse(int(name_raw))
                if action.exists() and action.name:
                    return str(action.name).strip()
        except Exception:
            _logger.debug("failed to resolve action label for %s", name_raw, exc_info=True)
        return ""

    def _button_badge_meta(self, btn_node):
        try:
            for field_node in btn_node.xpath(".//field[contains(concat(' ', normalize-space(@widget), ' '), ' statinfo ')]"):
                field_name = (field_node.get('name') or field_node.get('field') or '').strip()
                if not field_name:
                    continue
                badge_label = (field_node.get('string') or field_node.get('title') or field_node.get('label') or '').strip()
                return {
                    "kind": "statinfo",
                    "field": field_name,
                    "count_field": field_name,
                    "label": badge_label or field_name,
                }
            if "oe_stat_button" in self._class_list(btn_node):
                amounts = btn_node.xpath(".//field[@name and @widget='monetary']")
                if len(amounts) == 1 and not amounts[0].get("invisible") and not amounts[0].get("options"):
                    field_node = amounts[0]
                    return {
                        "kind": "monetary",
                        "field": field_node.get("name"),
                        "label": field_node.get("string"),
                        "native_locator": self._native_element_identity(field_node)["native_locator"],
                    }
        except Exception:
            _logger.debug("failed to resolve button badge meta", exc_info=True)
        return {}

    def _class_list(self, node):
        return [c.strip() for c in (node.get('class') or '').split() if c.strip()]

    def _has_class(self, node, class_name):
        return class_name in self._class_list(node)

    def _native_expr_references_current_record(self, raw_expr):
        return native_expression_references_current_record(raw_expr)

    def _native_stat_button_requires_record(self, btn_node):
        return native_stat_button_requires_record(btn_node)

    def _native_button_contract_scope(self, btn_node, level='header'):
        classes = [c.strip() for c in (btn_node.get('class') or '').split() if c.strip()]
        if 'oe_stat_button' in classes or 'oe_stat_info' in classes:
            visible_profiles = ['create', 'edit', 'readonly']
            if self._native_stat_button_requires_record(btn_node):
                visible_profiles = ['edit', 'readonly']
            return {
                "level": "smart",
                "selection": "none",
                # Preserve the native execution mechanism: object buttons and
                # actions whose context/domain references the current record
                # cannot execute before that record exists. Independent window
                # actions (for example a target=new wizard) remain create-safe.
                "visible_profiles": visible_profiles,
            }

        in_header = False
        host = ""
        p = btn_node.getparent()
        while p is not None:
            tag = getattr(p, 'tag', '')
            if tag == 'header':
                in_header = True
            if tag in ('tree', 'list'):
                host = 'list'
                break
            if tag == 'form':
                host = 'form'
                break
            if tag == 'kanban':
                host = 'kanban'
                break
            p = p.getparent()

        if host == 'list':
            if in_header:
                button_type = (btn_node.get('type') or 'object').strip().lower()
                return {
                    "level": "toolbar",
                    # A window action or URL opens an independent page.  It is
                    # not an operation on the rows currently selected in the
                    # list.  Record operations keep the native recordset scope.
                    "selection": "none" if button_type in {"action", "url"} else "multi",
                    "visible_profiles": ["readonly", "list"],
                }
            return {
                "level": "row",
                "selection": "none",
                "visible_profiles": ["readonly", "list"],
            }

        if host == 'kanban':
            return {
                "level": "header" if in_header else "card",
                "selection": "none",
                "visible_profiles": ["create", "edit", "readonly"],
            }

        resolved_level = (
            "smart"
            if level == "smart"
            else "header"
            if in_header
            else "body"
        )
        return {
            "level": resolved_level,
            "selection": "none",
            "visible_profiles": ["create", "edit", "readonly"],
        }

    def _button_action_safety(self, *, btn_node, btype, method, label, classes, confirm, level):
        method_text = str(method or "").strip().lower()
        label_text = str(label or "").strip()
        label_lower = label_text.lower()
        class_set = set(classes or [])
        raw_level = str(level or "").strip().lower()

        navigation_prefixes = (
            "action_open_",
            "action_view_",
            "open_",
            "view_",
        )
        navigation_label_tokens = ("分析", "查看", "打开", "搜索", "明细", "台账")
        dangerous_method_tokens = (
            "cancel",
            "delete",
            "unlink",
            "archive",
            "reset",
            "rebuild",
            "generate",
            "import",
            "submit",
            "approve",
            "reject",
            "confirm",
            "done",
            "publish",
            "validate",
        )
        dangerous_label_tokens = (
            "取消",
            "作废",
            "删除",
            "归档",
            "重置",
            "重建",
            "生成",
            "导入",
            "提交",
            "批准",
            "审批",
            "驳回",
            "确认",
            "完成",
            "发布",
            "校验",
        )

        is_open = btype in ("action", "url", "workflow")
        is_navigation_object = (
            method_text.startswith(navigation_prefixes)
            or any(token in label_text for token in navigation_label_tokens)
        )
        native_confirm = str(confirm or "").strip()
        class_danger = bool(class_set.intersection({"btn-danger", "text-danger", "oe_danger"}))
        destructive = (
            class_danger
            or bool(native_confirm)
            or any(token in method_text for token in dangerous_method_tokens)
            or any(token in label_text for token in dangerous_label_tokens)
        )

        if is_open or is_navigation_object:
            return {
                "classification": "safe",
                "requires_confirm": False,
                "reason_code": "SAFE_NAVIGATION_ACTION",
            }

        if destructive:
            message = native_confirm or _("确认执行“%s”？") % (label_text or method or _("此操作"))
            return {
                "classification": "danger",
                "requires_confirm": raw_level in ("body", "row") or bool(native_confirm) or class_danger,
                "confirm_message": message,
                "reason_code": "NATIVE_BUTTON_DANGEROUS_ACTION",
            }

        return {
            "classification": "safe",
            "requires_confirm": False,
            "reason_code": "SAFE_ACTION",
        }

    # ---------------- tree 解析 ----------------
    @staticmethod
    def _native_element_identity(el):
        """Return a stable locator and 1-based duplicate ordinal for an XML node."""
        tag = str(getattr(el, 'tag', '') or '')
        name = el.get('name') if hasattr(el, 'get') else None
        duplicate_ordinal = 1
        segments = []
        current = el
        while current is not None and isinstance(getattr(current, 'tag', None), str):
            parent = current.getparent() if hasattr(current, 'getparent') else None
            current_tag = str(current.tag)
            tag_ordinal = 1
            if parent is not None:
                tag_siblings = [child for child in parent if getattr(child, 'tag', None) == current_tag]
                try:
                    tag_ordinal = tag_siblings.index(current) + 1
                except ValueError:
                    tag_ordinal = 1
                if current is el:
                    duplicate_siblings = [
                        child for child in parent
                        if getattr(child, 'tag', None) == tag and child.get('name') == name
                    ]
                    try:
                        duplicate_ordinal = duplicate_siblings.index(current) + 1
                    except ValueError:
                        duplicate_ordinal = 1
            segments.append(f"{current_tag}[{tag_ordinal}]")
            current = parent
        return {
            "native_locator": "/" + "/".join(reversed(segments)),
            "occurrence_index": duplicate_ordinal,
        }

    def _native_behavior_from_element(self, el, field_info=None):
        """Project occurrence-level native behavior without name-based merging."""
        return self._native_behavior_from_mapping(
            dict(el.attrib or {}) if hasattr(el, "attrib") else {},
            field_info,
        )

    def _native_attributes_without_relation_actions(self, attributes, relation_active_actions):
        """Keep get_view relation-target actions out of the generic attributes carrier."""
        clean = dict(attributes or {})
        if relation_active_actions:
            clean.pop('can_create', None)
            clean.pop('can_write', None)
        return clean

    def _native_widget_options(self, raw):
        """Preserve raw embedded-widget options and expose unresolved values."""
        if raw is None:
            return {}
        parsed = self._safe_eval_expr(raw)
        unresolved = isinstance(parsed, str) or (parsed is None and str(raw).strip() != "None")
        return {
            "options_raw": raw,
            "options": parsed,
            "options_resolution": "unsupported" if unresolved else "parsed",
        }

    def _native_behavior_from_mapping(self, attributes, field_info=None):
        """Normalize native modifier/relation attributes from a View node."""
        source = (
            attributes
            if isinstance(attributes, dict)
            else dict(attributes)
            if hasattr(attributes, "items")
            else {}
        )
        modifiers = {}
        for key in ('readonly', 'required', 'invisible', 'column_invisible'):
            value = source.get(key)
            if value is not None:
                modifiers[key] = self._normalize_modifier_value(value)

        for key, value in source.items():
            if key.startswith('decoration-') and value is not None:
                modifiers[key] = self._normalize_modifier_value(value)

        for source_key in ('attrs', 'modifiers'):
            raw_value = source.get(source_key)
            if not raw_value:
                continue
            parsed = self._safe_eval_expr(raw_value)
            if isinstance(parsed, dict):
                for key, value in parsed.items():
                    if key in ('readonly', 'required', 'invisible', 'column_invisible') or str(key).startswith('decoration-'):
                        modifiers[key] = self._normalize_modifier_value(value)

        relation_active_actions = {}
        info = field_info if isinstance(field_info, dict) else {}
        field_type = str(info.get('type') or '').strip().lower()
        widget = str(source.get('widget') or info.get('widget') or '').strip().lower()
        supported_attrs = ()
        if field_type == 'many2one':
            supported_attrs = (('can_create', 'create'), ('can_write', 'write'))
        elif field_type == 'many2many' and widget == 'many2many_tags':
            supported_attrs = (('can_create', 'create'), ('can_write', 'write'))
        for source_attr, action_name in supported_attrs:
            value = source.get(source_attr)
            if value is not None:
                relation_active_actions[action_name] = self._normalize_modifier_value(value)

        return modifiers, relation_active_actions

    def _parse_tree_view(self, arch, fields_info, root=None, model=None):
        columns, column_occurrences, row_actions, header_buttons, row_classes = [], [], [], [], []
        page_size = 50
        modifiers = {}
        capabilities = {
            "inline_edit": False,
            "can_create": True,
            "can_write": True,
            "can_delete": True,
            "can_import": True,
        }
        default_order = None
        collection_presentation = None
        create_controls = []

        try:
            if root is None:
                root = etree.fromstring(arch.encode('utf-8')) if arch else None
            if root is not None and root.tag in ('tree', 'list'):
                collection_presentation = native_collection_presentation(
                    root.get('js_class')
                )
                # default_order / editable / create / delete / limit
                default_order = root.get('default_order')
                editable = (root.get('editable') or '').strip().lower()  # bottom/top/''/true
                capabilities["inline_edit"] = editable in ('bottom', 'top', '1', 'true')
                capabilities["can_write"] = native_view_bool_attr(root, "edit", True)
                capabilities["can_create"] = (root.get('create', '1') not in ('0', 'false', 'False'))
                capabilities["can_delete"] = (root.get('delete', '1') not in ('0', 'false', 'False'))
                capabilities["can_import"] = (root.get('import', '1') not in ('0', 'false', 'False'))

                limit_attr = root.get('limit')
                if limit_attr:
                    try:
                        page_size = int(limit_attr)
                    except Exception:
                        page_size = 50

                # 1) 列与列级属性
                for source_position, el in enumerate(root.xpath('./field[@name]')):
                    fname = el.get('name')
                    if not fname:
                        continue
                    field_info = fields_info.get(fname) if isinstance(fields_info, dict) else {}
                    occurrence_modifiers, relation_active_actions = self._native_behavior_from_element(el, field_info)
                    attributes = self._native_attributes_without_relation_actions(
                        dict(el.attrib or {}),
                        relation_active_actions,
                    )
                    occurrence_identity = self._native_element_identity(el)
                    occurrence = {
                        "name": fname,
                        "field_type": str((field_info or {}).get("type") or "").strip().lower(),
                        "widget": str(el.get("widget") or (field_info or {}).get("widget") or "").strip().lower(),
                        "widget_source": "native_explicit" if el.get("widget") else "model_metadata_derived",
                        "source_position": source_position,
                        **occurrence_identity,
                        "attributes": attributes,
                        "modifiers": occurrence_modifiers,
                        "widget_options": self._safe_eval_expr(el.get("options")) if el.get("options") else {},
                        "context": (self._safe_eval_expr(el.get("context")) or el.get("context")) if el.get("context") else {},
                    }
                    temporal = project_declared_field_temporal(occurrence["field_type"])
                    if temporal:
                        occurrence["temporal"] = temporal
                    widget_semantics = self._field_widget_semantics(
                        fname, occurrence['widget'], self._safe_eval_expr(el.get('options')) if el.get('options') else {})
                    if occurrence["widget"] == "autosave_many2many_tags" and occurrence["field_type"] == "many2many":
                        widget_semantics = {
                            "kind": "autosave_relation_tags",
                            "watch_fields": [
                                code for code in ("balance", "account_id", "partner_id")
                                if code in fields_info
                            ],
                        }
                    if widget_semantics:
                        occurrence['widget_semantics'] = widget_semantics
                    resolved_semantic = resolve_field_semantic(field_info, occurrence["widget"])
                    if resolved_semantic.get("semantic") == "percentage":
                        occurrence["semantic_type"] = "percentage"
                    selection = (field_info or {}).get("selection")
                    if isinstance(selection, (list, tuple)):
                        occurrence["selection"] = [
                            [item[0], item[1]]
                            for item in selection
                            if isinstance(item, (list, tuple)) and len(item) >= 2
                        ]
                    if occurrence["field_type"] in {"float", "monetary"}:
                        digits = (field_info or {}).get("digits")
                        if isinstance(digits, (list, tuple)) and len(digits) == 2:
                            occurrence["digits"] = list(digits)
                    if occurrence["field_type"] == "monetary":
                        occurrence["currency_field"] = str(
                            (field_info or {}).get("currency_field") or "currency_id"
                        ).strip()
                    if relation_active_actions:
                        occurrence["relation_active_actions"] = relation_active_actions
                    column_occurrences.append(occurrence)
                    if fname not in columns:
                        columns.append(fname)
                    mods = modifiers.setdefault(fname, {})
                    field_string = (el.get('string') or '').strip()
                    if field_string:
                        mods['string'] = field_string
                        mods['label'] = field_string
                    # optional: hide/show/column
                    opt = el.get('optional')
                    if opt:
                        mods['optional'] = opt
                    # 列上 attrs/invisible/readonly/required
                    for key in ('readonly', 'required', 'invisible', 'column_invisible'):
                        val = el.get(key)
                        if val:
                            mods[key] = self._normalize_modifier_value(val)
                    # 列上的 widget / sum（页脚汇总）
                    if el.get('widget'):
                        mods['widget'] = el.get('widget')
                        mods['widget_source'] = 'native_explicit'
                    if el.get('domain'):
                        mods['domain'] = el.get('domain')
                    if el.get('context'):
                        mods['context'] = el.get('context')
                    if el.get('options'):
                        mods['options'] = el.get('options')
                        options_val = self._safe_eval_expr(el.get('options'))
                        if isinstance(options_val, dict):
                            mods['widget_options'] = options_val
                    if el.get('sum'):
                        mods['sum'] = el.get('sum')

                _logger.debug("TREE_PARSER_DEBUG: parsed_columns=%s", columns)

                # 2) Tree header and row buttons are distinct native regions.
                for btn in root.xpath('.//button'):
                    in_header = _has_ancestor_tag(btn, "header")
                    entry = self._button_to_action(
                        btn,
                        level='header' if in_header else 'row',
                    )
                    if entry:
                        if in_header:
                            header_buttons.append(entry)
                        else:
                            row_actions.append(entry)

                for field in root.xpath('./field[@widget="open_move_widget"]'):
                    method = native_widget_navigation_method(model, field.get("widget"))
                    if not method or not field.get("name"):
                        continue
                    synthetic = etree.Element(
                        "button", name=method, type="object",
                        string=field.get("string") or _("Open document"),
                    )
                    for attr in ("groups", "invisible"):
                        if field.get(attr):
                            synthetic.set(attr, field.get(attr))
                    if field.get("column_invisible") and field.get("column_invisible") != "False":
                        original = synthetic.get("invisible", "False")
                        synthetic.set("invisible", f"({original}) or ({field.get('column_invisible')})")
                    entry = self._button_to_action(synthetic, level="row")
                    if entry:
                        entry["trigger"] = "click"
                        entry["native_identity"].update(
                            self._native_element_identity(field),
                            canonical_region="row_actions", authoritative=True,
                        )
                        row_actions.append(entry)

                for index, control in enumerate(root.xpath('./control/create')):
                    label = (control.get("string") or "").strip()
                    try:
                        context = ast.literal_eval(control.get("context") or "{}")
                    except (SyntaxError, ValueError):
                        continue
                    if label and isinstance(context, dict) and all(
                            isinstance(key, str) and key.startswith("default_")
                            and (value is None or isinstance(value, (str, int, float, bool)))
                            for key, value in context.items()):
                        create_controls.append({"key": str(index), "label": label, "context": context})

                # 3) 行样式：decoration-xxx
                for k, v in root.attrib.items():
                    if k.startswith('decoration-') and v:
                        row_classes.append({
                            "expr_raw": v,
                            "expr": self._safe_eval_expr(v),
                            "class": k.replace('decoration-', '')
                        })

        except Exception:
            _logger.exception("parse tree view failed")

        open_form_view = (
            (root.get('open_form_view', '1') if root is not None else '1')
            or '1'
        ).strip().lower() not in ('0', 'false')
        if open_form_view and not any(
            str(action.get('name') or '').strip() == 'open_form'
            for action in row_actions
        ):
            row_actions.append({
                "name": "open_form",
                "label": _("打开"),
                "kind": "open",
                "level": "row",
                "selection": "single",
                "trigger": "row_click",
                "display_mode": "row_click",
                "intent": "open",
                "payload": {"ref": None, "view_mode": "form"},
            })
        if not columns:
            # 没有列时，取 fields_info 前几列兜底
            columns = [k for k in (fields_info or {}).keys() if not k.startswith('__')][:6] or ['id']

        # 列模式（兼容 + 原生字段语义）
        columns_schema = [
            self._tree_column_schema(c, fields_info.get(c, {}) if isinstance(fields_info, dict) else {}, modifiers.get(c, {}))
            for c in columns
        ]

        _logger.debug("TREE_PARSER_DEBUG: final_columns=%s fields_info_keys=%s", columns, list((fields_info or {}).keys())[:10])

        return {
            "columns": columns,
            "columns_schema": columns_schema,
            "column_occurrences": column_occurrences,
            "create_controls": create_controls,
            "row_actions": row_actions,
            "header_buttons": header_buttons,
            "page_size": page_size,
            "row_classes": row_classes,
            "modifiers": modifiers,
            "capabilities": capabilities,
            "default_order": default_order,
            # 让服务层不需要再兜底 search
            "search": {"filters": [], "group_by": [], "facets": {"enabled": True}},
            **(
                {"collection_presentation": collection_presentation}
                if collection_presentation
                else {}
            ),
        }

    def _tree_column_schema(self, name, field_meta, modifiers):
        meta = field_meta if isinstance(field_meta, dict) else {}
        mods = modifiers if isinstance(modifiers, dict) else {}
        widget = str(mods.get('widget') or meta.get('type') or 'char').strip() or 'char'
        label = mods.get('string') or mods.get('label') or meta.get('string') or name
        schema = {
            "name": name,
            "label": label,
            "string": label,
            "type": meta.get('type') or 'char',
            "widget": widget,
        }
        temporal = project_declared_field_temporal(meta.get('type'))
        if temporal:
            schema['temporal'] = temporal
        semantics = self._field_widget_semantics(name, widget, mods.get('options'))
        if semantics:
            schema['widget_semantics'] = semantics
        resolved_semantic = resolve_field_semantic(meta, widget)
        if resolved_semantic.get("semantic") == "percentage":
            schema["semantic_type"] = "percentage"
        selection = meta.get('selection')
        if isinstance(selection, (list, tuple)):
            schema["selection"] = [
                {"value": item[0], "label": item[1]}
                for item in selection
                if isinstance(item, (list, tuple)) and len(item) >= 2
            ]
        for key, value in mods.items():
            if key == 'widget':
                continue
            schema[key] = value
        return schema

    # ---------------- form 解析（增强） ----------------
    def _parse_form_view(self, arch, fields_info, model_name, root=None, parsed_structure=None):
        """
        返回契约块：
        {
          layout, statusbar, header_buttons, button_box, stat_buttons, field_modifiers,
          subviews, chatter, attachments, search
        }
        """
        if root is None and arch:
            try:
                root = etree.fromstring(arch.encode('utf-8'))
            except Exception:
                _logger.exception("FORM_PARSER_DEBUG: XML parse failed, fallback to minimal layout")

        capabilities = {
            "can_create": native_view_bool_attr(root, "create", True),
            "can_write": native_view_bool_attr(root, "edit", True),
            "can_delete": native_view_bool_attr(root, "delete", True),
            "can_duplicate": native_view_bool_attr(root, "duplicate", True),
            "native_root_attributes": {
                key: root.get(key)
                for key in ("create", "edit", "delete", "duplicate")
                if root is not None and root.get(key) is not None
            },
        }

        # 1) DOM 优先解析真实布局（避免 lossless 未还原导致空表单）
        layout_dom = self._extract_form_layout_dom(root, fields_info) if root is not None else []
        _logger.debug("FORM_PARSER_DEBUG: layout_dom=%s", layout_dom)

        # 2) lossless 结果作为兜底/补充
        if parsed_structure is None:
            parsed_structure = self._lossless_parse_xml(root if root is not None else arch)
        layout_ll = self._convert_parsed_structure_to_layout(parsed_structure, fields_info)
        layout = self._merge_layout(layout_dom, layout_ll)
        _logger.debug("FORM_PARSER_DEBUG: merged layout=%s", layout)

        # 3) statusbar 智能识别 + 状态集
        statusbar = self._build_statusbar(root, fields_info, model_name)
        _logger.debug("FORM_PARSER_DEBUG: statusbar=%s", statusbar)

        # 4) header 按钮
        header_buttons = self._extract_header_buttons(root) if root is not None else []
        _logger.debug("FORM_PARSER_DEBUG: header_buttons=%s", header_buttons)

        # 5) Smart Buttons（oe_button_box/oe_stat_button）
        stat_buttons = self._extract_button_box(root) if root is not None else []
        # 兼容：有些版本直接把 oe_stat_button 放 sheet/header 下
        if root is not None and not stat_buttons:
            for b in root.xpath(".//button[contains(concat(' ', normalize-space(@class), ' '), ' oe_stat_button ')]"):
                norm = self._button_to_action(b, level='smart')
                if norm:
                    stat_buttons.append(norm)
        button_box = list(stat_buttons)
        _logger.debug("FORM_PARSER_DEBUG: button_box=%s", button_box)

        # 6) 字段修饰（字段级 + arch 覆盖）
        field_modifiers = self._collect_field_modifiers(fields_info, root)
        _logger.debug("FORM_PARSER_DEBUG: field_modifiers keys=%s", list(field_modifiers.keys()))

        # 7) 子视图（inline + 引用式）
        subviews = self._collect_x2many_subviews_from_dom(root, fields_info)
        if not subviews:
            subviews = self._infer_x2many_subviews(fields_info)
        _logger.debug("FORM_PARSER_DEBUG: subviews keys=%s", list(subviews.keys()))

        # 8) 协作能力（优先模型字段判定，其次 DOM 探测）
        chatter, attachments = self._detect_chatter_and_attachments_model_first(model_name, fields_info, root)
        _logger.debug("FORM_PARSER_DEBUG: chatter=%s, attachments=%s", chatter, attachments)

        # 9) 最小 search（表单内置搜索占位）
        search = {"filters": [], "group_by": [], "facets": {"enabled": True}}

        result = {
            "layout": layout if isinstance(layout, list) else [layout],
            "capabilities": capabilities,
            "statusbar": statusbar,
            "header_buttons": header_buttons,
            "button_box": button_box,
            "stat_buttons": stat_buttons,
            "field_modifiers": field_modifiers,
            "subviews": subviews,
            "chatter": chatter,
            "attachments": attachments,
            "collaboration": {
                "user_search_intent": "collaboration.users.search",
            } if chatter.get("enabled") else {},
            "search": search,
        }
        _logger.debug("FORM_PARSER_DEBUG: final result keys=%s", list(result.keys()))
        return result

    # ---------------- 按钮归一 ----------------
    def _button_to_action(self, btn_node, level='header'):
        try:
            btype    = (btn_node.get('type') or 'object').strip().lower()
            name_raw = (btn_node.get('name') or '').strip()
            label    = self._resolve_action_label(btn_node, name_raw)
            classes  = [c.strip() for c in (btn_node.get('class') or '').split() if c.strip()]
            states   = [s.strip() for s in (btn_node.get('states') or '').split(',') if s and s.strip()]
            # ``help`` and ``confirm`` are independent Odoo capabilities.
            # Descriptive help must never manufacture a destructive prompt.
            confirm  = btn_node.get('confirm') or ''
            icon     = btn_node.get('icon') or next((c for c in classes if c.startswith('fa-') or c.startswith('oi-')), '')
            options_raw = btn_node.get('options')
            native_options = self._safe_eval_expr(options_raw) if options_raw else {}
            domain_raw  = btn_node.get('domain')
            context_raw = btn_node.get('context')
            priority    = btn_node.get('priority')
            badge       = self._button_badge_meta(btn_node)

            scope = self._native_button_contract_scope(btn_node, level=level)
            lvl = scope["level"]
            selection = scope["selection"]
            visible_profiles = scope["visible_profiles"]
            ctx_val = self._safe_eval_expr(context_raw)
            if isinstance(ctx_val, dict):
                sel = ctx_val.get('selection')
                if isinstance(sel, str) and sel in ('single', 'multi', 'none'):
                    selection = sel

            # groups 与可见性
            groups_attr   = btn_node.get('groups') or ''
            groups_xmlids = [g.strip() for g in groups_attr.split(',') if g.strip()]
            attrs_raw     = btn_node.get('attrs')
            attrs_parsed  = self._safe_eval_expr(attrs_raw) if attrs_raw else None

            visible_attrs = {
                "readonly": self._normalize_modifier_value(btn_node.get('readonly')) if btn_node.get('readonly') else None,
                "required": self._normalize_modifier_value(btn_node.get('required')) if btn_node.get('required') else None,
                "invisible": self._normalize_modifier_value(btn_node.get('invisible')) if btn_node.get('invisible') else None,
            }
            if isinstance(attrs_parsed, dict):
                for k in ('readonly', 'required', 'invisible'):
                    if k in attrs_parsed:
                        visible_attrs[k] = attrs_parsed.get(k)

            try:
                priority_val = int(priority) if (priority is not None and str(priority).strip().lstrip('-').isdigit()) else None
            except Exception:
                priority_val = None

            base = {
                "name": name_raw or ('open_action' if btype == 'action' else ('open_url' if btype == 'url' else 'button')),
                "label": label,
                "kind": "object",
                "level": lvl,
                # The form command bar only consumes actions whose placement
                # authority is explicit.  Native <header> buttons are already
                # authoritative page-header actions; preserve that fact in the
                # legacy projection so the V2 projection and renderer do not
                # have to infer it from a model or action name.
                "source_widget_id": (
                    "page.header"
                    if lvl in {"header", "toolbar"}
                    else "page.card"
                    if lvl == "card"
                    else ""
                ),
                "selection": selection,
                "execution_scope": (
                    "recordset" if lvl == "toolbar" and btype == "object"
                    and isinstance(ctx_val, dict)
                    and ctx_val.get("execution_scope") == "recordset"
                    else "record"
                ),
                "visible_profiles": visible_profiles,
                "groups": [],
                "visible": {"domain": [], "states": states, "attrs": visible_attrs},
                "intent": "execute",
                "icon": icon,
                "action_safety": self._button_action_safety(
                    btn_node=btn_node,
                    btype=btype,
                    method=name_raw,
                    label=label,
                    classes=classes,
                    confirm=confirm,
                    level=level,
                ),
                "presentation": {
                    "tier": (
                        "primary"
                        if ("btn-primary" in classes or "oe_highlight" in classes)
                        else "secondary"
                        if "btn-secondary" in classes
                        else "overflow"
                    ),
                    **({"icon": icon} if icon else {}),
                    **{key: native_options[key] for key in ("action_guidance", "submission_requirements")
                       if isinstance(native_options, dict) and key in native_options},
                },
                "badge": badge or None,
                "native_identity": {
                    "type": btype,
                    "name": name_raw,
                    "id": btn_node.get('id'),
                    "string": btn_node.get('string'),
                    "title": btn_node.get('title'),
                    "help": btn_node.get('help'),
                    "data_hotkey": btn_node.get('data-hotkey'),
                    "special": btn_node.get('special'),
                    "context_raw": context_raw,
                    "domain_raw": domain_raw,
                    "confirm_raw": btn_node.get('confirm'),
                    "icon": icon,
                    **self._native_element_identity(btn_node),
                },
                "payload": {
                    "method": None,
                    "ref": None,
                    "url": '',
                    "confirm": confirm,
                    "groups_xmlids": groups_xmlids,
                    "priority": priority_val,
                    "type": btype,
                    "domain_raw": domain_raw,
                    "context_raw": context_raw,
                    "options_raw": options_raw,
                }
            }

            native_scope = base["native_identity"]
            locator = native_scope.get("native_locator") or ""
            classes_set = set(classes)
            if "/header[" in locator:
                canonical_region = "header_buttons"
            elif "/tree[" in locator or "/list[" in locator:
                canonical_region = "row_actions"
            elif "/kanban[" in locator and lvl != "header":
                canonical_region = "card_actions"
            elif "oe_stat_button" in classes_set:
                canonical_region = "stat_buttons"
            else:
                canonical_region = "layout"
            projection_region = {
                "row": "row_actions",
                "header": "header_buttons",
                "card": "card_actions",
                "stat": "stat_buttons",
                "smart": "stat_buttons",
                "body": "layout",
            }.get(level, str(level or "layout"))
            native_scope["canonical_region"] = canonical_region
            native_scope["projection_region"] = projection_region
            native_scope["authoritative"] = projection_region == canonical_region

            def _finalize(base, btype):
                if base.get("selection") not in ("single", "multi", "none"):
                    base["selection"] = "none"
                if btype == 'object':
                    base["kind"] = "object"; base["intent"] = "execute"
                    if not base["payload"].get("method"):
                        base["payload"]["method"] = "object_method"
                    if not base.get("name"):
                        base["name"] = base["payload"]["method"]
                if btype == 'action':
                    base["kind"] = "open"; base["intent"] = "open"
                    if base.get("level") not in ("row", "toolbar"):
                        base["selection"] = "none"
                if btype == 'url' or base["payload"].get("url"):
                    base["kind"] = "url"; base["intent"] = "url"; base["selection"] = "none"
                if not (base.get("label") or '').strip():
                    base["label"] = (base["payload"].get("method") or base["payload"].get("ref") or base["payload"].get("url") or "Button")
                return base

            if btype == 'object':
                final_method = name_raw or 'object_method'
                base["name"] = final_method
                base["kind"] = "object"
                base["intent"] = "execute"
                base["payload"]["method"] = final_method
                required = native_options.get("required_params") if isinstance(native_options, dict) else None
                if isinstance(required, list) and all(isinstance(key, str) and key.isidentifier() and not key.startswith("_")
                                                      for key in required):
                    base["required_params"] = required
                if not (base["label"] or '').strip():
                    base["label"] = final_method
                return _finalize(base, btype)

            if btype == 'action':
                ref = name_raw or 'open_action'
                base["name"] = ref
                base["kind"] = "open"
                base["intent"] = "open"
                base["payload"]["ref"] = ref
                if not (base["label"] or '').strip():
                    base["label"] = self._resolve_action_label(btn_node, name_raw) or "Action"
                return _finalize(base, btype)

            if btype == 'url' or btn_node.get('url'):
                url_val = (btn_node.get('url') or name_raw or '').strip()
                if not url_val:
                    return None
                base["name"] = name_raw or 'open_url'
                base["kind"] = "url"
                base["intent"] = "url"
                base["selection"] = "none"
                base["payload"]["url"] = url_val
                if btn_node.get('target'):
                    base["payload"]["target"] = btn_node.get('target')
                if not (base["label"] or '').strip():
                    base["label"] = "Open"
                return _finalize(base, btype)

            if btype == 'workflow':
                ref = name_raw or 'workflow_action'
                base["name"] = ref
                base["kind"] = "open"
                base["intent"] = "open"
                base["payload"]["ref"] = ref
                if not (base["label"] or '').strip():
                    base["label"] = "Workflow"
                return _finalize(base, btype)

            # 样式提示（不改变语义）
            if 'oe_highlight' in classes:
                base["payload"]["level"] = "primary"
            if 'btn-danger' in classes:
                base["payload"]["level"] = "danger"
            if 'oe_link' in classes:
                base["payload"]["appearance"] = "link"

            if not base["name"]:
                base["name"] = 'button'
            if base["payload"]["method"] is None:
                base["payload"]["method"] = base["name"]

            return _finalize(base, btype)

        except Exception:
            _logger.exception("button to action failed")
            return None

    # ---------------- 表单布局（DOM 直读） ----------------
    def _extract_form_layout_dom(self, root, fields_info):
        if root is None:
            return []
        # 锚定 <form>
        form = root if root.tag == 'form' else (root.xpath('.//form') or [None])[0]
        if form is None:
            # 如果没有找到form节点，尝试直接使用root节点
            form = root if root.tag != 'form' else None
            if form is None:
                return []
        
        source_nodes = list(form.iter())
        out = []
        for ch in form:
            node = self._node_to_layout_from_dom(ch, fields_info, source_nodes)
            if node:
                out.append(node)
        
        # 如果没有任何可识别子节点，给一个最小 sheet
        if not out:
            out = [{"type": "sheet", "children": []}]
        else:
            # 确保所有节点都有完整的结构
            for node in out:
                self._ensure_complete_layout_structure(node)
        
        _logger.debug("FORM_PARSER_DEBUG: _extract_form_layout_dom result=%s", out)
        return out

    def _ensure_complete_layout_structure(self, node):
        """确保布局节点具有完整的结构，特别是 children 属性"""
        if not isinstance(node, dict):
            return
            
        # 确保节点有 children 属性
        if 'children' not in node:
            # 对于某些特殊节点类型，可能不需要children属性
            if node.get('type') in ('field', 'button'):
                # field和button节点通常不需要children属性
                pass
            elif node.get('type') == 'notebook':
                # notebook节点可能使用tabs而不是children
                if 'tabs' not in node:
                    node['tabs'] = []
            else:
                node['children'] = []
                
        # 递归处理子节点
        if 'children' in node and isinstance(node['children'], list):
            for child in node['children']:
                self._ensure_complete_layout_structure(child)
                
        # 特殊处理 notebook 节点
        if node.get('type') == 'notebook' and 'tabs' in node and isinstance(node['tabs'], list):
            for tab in node['tabs']:
                self._ensure_complete_layout_structure(tab)

    def _node_to_layout_from_dom(self, el, fields_info, source_nodes=None):
        tag = getattr(el, 'tag', '')
        if not tag or not isinstance(tag, str):
            return None

        def _attrs(e):
            return {k: (v if v is None or not v.strip() else v) for k, v in (e.attrib or {}).items()}

        if self._has_class(el, 'oe_chatter'):
            chatter_fields = [f.get('name') for f in el.xpath(".//field[@name]") if f.get('name')]
            return {
                'type': 'chatter',
                'name': 'chatter',
                'label': _('沟通记录'),
                'attributes': _attrs(el),
                'fields': chatter_fields,
                'children': [],
            }

        # 容器节点：sheet/group/notebook/page/div/header/footer/separator + h1/h2/h3（oe_title 标题区字段必须进入布局，否则必填标题字段丢失）
        if tag in ('sheet', 'group', 'notebook', 'page', 'div', 'header', 'footer', 'separator', 'h1', 'h2', 'h3', 'a', 'b', 'bold', 'span', 'p'):
            if tag == 'a' and 'alert-link' in (el.get('class') or '').split():
                # Odoo soft fragment anchors (href="#...") have no declared target
                # in the contract form; render the link text as plain content and
                # never treat the raw fragment as an authorized navigation target.
                return {
                    'type': 'text',
                    **self._native_element_identity(el),
                    'text': " ".join((el.text or "").split()),
                    'attributes': {},
                    'children': [],
                }
            node = {
                'type': self._layout_type(tag),
                'attributes': _attrs(el),
                **self._native_element_identity(el),
            }
            if el.get('name'):
                node['name'] = el.get('name')
            text = " ".join((el.text or "").split())
            is_legacy_alert = any(
                token in (el.get('class') or '').split() for token in ('alert', 'alert-info', 'alert-warning', 'alert-danger')
            ) or (el.get('role') or '').strip().lower() == 'alert'
            if text and not is_legacy_alert:
                node['text'] = text
            # 标签/列数等
            if tag in ('group', 'page', 'notebook'):
                node['label'] = el.get('string', '')
                node['name'] = el.get('name', '')
                if tag == 'group':
                    try:
                        node['cols'] = int(el.get('col', '2'))
                    except Exception:
                        node['cols'] = 2
            # 容器级修饰（显隐/只读）
            mods, relation_active_actions = self._native_behavior_from_element(el)
            if mods:
                node['modifiers'] = mods
            if relation_active_actions:
                node['relation_active_actions'] = relation_active_actions

            # 递归子节点
            children = []
            if is_legacy_alert and text:
                # Legacy native alert text must be a declared content source, not
                # the host's own text; project it as a real text child with the
                # host's native identity so the feedback projection can bind it.
                identity = self._native_element_identity(el)
                children.append({
                    'type': 'text',
                    'text': text,
                    'attributes': {},
                    'children': [],
                    'native_locator': (identity.get('native_locator') or '') + '/text[1]',
                    'occurrence_index': 1,
                    'source_authority': {'kind': 'native_view'},
                })
            for ch in el:
                cv = self._node_to_layout_from_dom(ch, fields_info, source_nodes)
                if cv:
                    children.append(cv)
                tail = " ".join((ch.tail or "").split())
                if tail:
                    children.append({
                        'type': 'text',
                        'text': tail,
                        'attributes': {},
                        'children': [],
                    })
            if children:
                if tag == 'notebook':
                    # notebook → tabs
                    node['tabs'] = []
                    for cv in children:
                        if cv.get('type') == 'page':
                            node['tabs'].append(cv)
                    node['children'] = []  # 与 tabs 并存时保持空，避免前端重复
                else:
                    node['children'] = children
            else:
                # 确保所有容器节点都有 children 属性，即使为空
                node['children'] = []
            return node

        # 字段节点
        if tag == 'field':
            fname = el.get('name') or ''
            if not fname:
                return None
            node = {
                'type': 'field',
                'name': fname,
                'attributes': _attrs(el),
                **self._native_element_identity(el),
            }
            if source_nodes is None:
                raise ValueError('form field source position authority is missing')
            try:
                node['source_position'] = source_nodes.index(el)
            except ValueError as exc:
                raise ValueError('form field source position is unresolved') from exc
            meta = self._field_info_for_layout(fname, fields_info)
            # 覆盖 label/help/widget
            if el.get('string'):
                meta['label'] = el.get('string')
            if el.get('help'):
                meta['help'] = el.get('help')
            if el.get('widget'):
                meta['widget'] = el.get('widget')
                meta['widget_source'] = 'native_explicit'
            if el.get('domain'):
                meta['domain'] = el.get('domain')
            if el.get('context'):
                meta['context'] = el.get('context')
            # Label presentation is a native view atom. Keep it explicit so
            # downstream renderers never infer it from container shape.
            node['label'] = meta.get('label') or fname
            node['nolabel'] = native_view_bool_attr(el, 'nolabel', False)
            if el.get('options'):
                options_val = self._safe_eval_expr(el.get('options'))
                meta['widget_options'] = options_val if isinstance(options_val, dict) else {}
            semantics = self._field_widget_semantics(fname, meta.get('widget'), meta.get('widget_options'))
            meta.pop('widget_semantics', None)
            if semantics:
                meta['widget_semantics'] = semantics
            if el.get('filename'):
                node['filename'] = el.get('filename')
                meta['filename'] = el.get('filename')
            # 局部修饰
            fmods, relation_active_actions = self._native_behavior_from_element(el, meta)
            if fmods:
                meta.setdefault('modifiers', {}).update(fmods)
                node['modifiers'] = fmods
            if relation_active_actions:
                node['relation_active_actions'] = relation_active_actions
            node['attributes'] = self._native_attributes_without_relation_actions(
                node.get('attributes'),
                relation_active_actions,
            )
            node['fieldInfo'] = meta

            # inline 子视图在这里不展开（交给 _collect_x2many_subviews_from_dom）
            return node

        # 按钮占位（通常不把按钮放进布局树，header/smart 会单独抽取）
        if tag == 'button':
            node = {
                'type': 'button',
                'name': el.get('name', ''),
                'label': self._resolve_action_label(el, el.get('name', '')),
                'buttonType': el.get('type', 'object'),
                'attributes': _attrs(el),
                **self._native_element_identity(el),
                'action': self._button_to_action(el, level='body'),
            }
            mods, permissions = self._native_behavior_from_element(el)
            if mods:
                node['modifiers'] = mods
            if permissions:
                node['permissions'] = permissions
            return node

        if tag == 'widget':
            if source_nodes is None:
                raise ValueError('form widget source position authority is missing')
            node = {
                'type': 'widget',
                'name': el.get('name', ''),
                'widget': el.get('name', ''),
                'label': el.get('title') or (el.get('text', '') if el.get('name') == 'web_ribbon' else ''),
                'attributes': dict(el.attrib or {}),
                'children': [],
                **self._native_element_identity(el),
            }
            try:
                node['source_position'] = source_nodes.index(el)
            except ValueError as exc:
                raise ValueError('form widget source position is unresolved') from exc
            options_raw = el.get('options')
            if options_raw is not None:
                node.update(self._native_widget_options(options_raw))
            mods, relation_active_actions = self._native_behavior_from_element(el)
            if mods:
                node['modifiers'] = mods
            if relation_active_actions:
                node['relation_active_actions'] = relation_active_actions
            return node

        # 其他未知节点：以 container 兜底
        node = {'type': self._layout_type(tag), 'attributes': _attrs(el),
                **self._native_element_identity(el)}
        mods, relation_active_actions = self._native_behavior_from_element(el)
        if mods:
            node['modifiers'] = mods
        if relation_active_actions:
            node['relation_active_actions'] = relation_active_actions
        text = " ".join((el.text or "").split())
        if text:
            node['text'] = text
        children = []
        for ch in el:
            cv = self._node_to_layout_from_dom(ch, fields_info, source_nodes)
            if cv:
                children.append(cv)
            tail = " ".join((ch.tail or "").split())
            if tail:
                children.append({
                    'type': 'text',
                    'text': tail,
                    'attributes': {},
                    'children': [],
                })
        # 确保所有节点都有 children 属性
        node['children'] = children
        return node

    # ---------------- 布局合并 ----------------
    def _merge_layout(self, primary, fallback):
        """优先使用 DOM 解析结果；DOM 为空时使用 lossless 兜底。"""
        if isinstance(primary, list) and primary:
            return primary
        if isinstance(fallback, list) and fallback:
            return fallback
        if isinstance(fallback, dict) and fallback:
            return [fallback]
        return [{"type": "sheet", "children": []}]

    # ---------------- 状态条构建 ----------------
    def _build_statusbar(self, root, fields_info, model_name):
        field_name = None
        if root is not None:
            sb = root.xpath(".//field[@widget='statusbar' and @name]")
            if sb:
                field_name = sb[0].get('name')
        # A statusbar is an explicit native-view capability. Merely having a
        # stage/state field does not authorize the custom client to invent one.
        if not field_name:
            return {"field": None, "states": []}
        states = []
        # selection → 直接构造；状态字段不一定叫 state，例如 project.lifecycle_state。
        if field_name and fields_info.get(field_name, {}).get('selection'):
            for v, lbl in (fields_info[field_name].get('selection') or []):
                states.append({'value': v, 'label': lbl})
        # stage_id（many2one）→ 若能安全 name_search 就取若干候选
        try:
            if field_name == 'stage_id':
                # 尝试轻量取 20 个阶段作为候选；失败则留空由前端懒加载
                Stage = self.env.get((fields_info.get('stage_id') or {}).get('relation', ''))
                if Stage is not None:
                    for rec_id, name in (Stage.sudo().name_search('', operator='ilike', limit=20) or []):
                        states.append({'value': rec_id, 'label': name})
        except Exception:
            pass
        return {"field": field_name, "states": states}

    # ---------------- 头部按钮抽取 ----------------
    def _extract_header_buttons(self, root):
        """抽取 <header>//button → 归一化为契约按钮"""
        if root is None:
            return []
        btns = []
        for b in root.xpath('.//header//button'):
            entry = self._button_to_action(b, level='header')
            if entry:
                btns.append(entry)
        return btns

    # ---------------- Smart Buttons 抽取 ----------------
    def _extract_button_box(self, root):
        """抽取 oe_button_box 内的 oe_stat_button"""
        if root is None:
            return []
        stats = []
        for b in root.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' oe_button_box ')]//button[contains(concat(' ', normalize-space(@class), ' '), ' oe_stat_button ')]"):
            norm = self._button_to_action(b, level='smart')
            if norm:
                # label/icon 兜底
                if not norm.get('label'):
                    norm['label'] = (b.get('string') or 'Stat')
                if not norm.get('icon'):
                    norm['icon'] = (b.get('icon') or '')
                stats.append(norm)
        return stats

    # ---------------- Chatter/Attachments（模型优先） ----------------
    def _detect_chatter_and_attachments_model_first(self, model_name, fields_info, root=None):
        chatter_enabled = any(k in (fields_info or {}) for k in ('message_ids', 'message_follower_ids', 'website_message_ids'))
        attach_enabled = any(k in (fields_info or {}) for k in ('message_attachment_count', 'doc_count'))
        # DOM 辅助探测
        if root is not None:
            try:
                has_chatter = bool(root.xpath(".//*[@widget='mail_thread']")) or bool(
                    root.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' oe_chatter ')]")
                )
                has_attachments = bool(root.xpath(".//*[@widget='many2many_binary']")) or bool(
                    root.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' oe_attachment_box ')]")
                )
                chatter_enabled = chatter_enabled or has_chatter
                attach_enabled = attach_enabled or has_attachments
            except Exception:
                _logger.exception("detect chatter/attachments failed")
        attach_enabled = attach_enabled or chatter_enabled
        chatter = {'enabled': bool(chatter_enabled)}
        if chatter['enabled']:
            chatter['label'] = _('沟通记录')
            chatter['fields'] = [
                name for name in ('message_follower_ids', 'activity_ids', 'message_ids', 'website_message_ids')
                if name in (fields_info or {})
            ]
            chatter['features'] = {'message': True, 'note': True, 'activity': True}
            chatter['actions'] = [
                {
                    'key': 'chatter_send_message',
                    'label': _('记录沟通'),
                    'kind': 'chatter',
                    'level': 'chatter',
                    'selection': 'none',
                    'intent': 'message',
                    'payload': {
                        'mode': 'message',
                        'execute_intent': 'chatter.post',
                        'allows_notification_recipients': True,
                    },
                },
                {
                    'key': 'chatter_log_note',
                    'label': _('记录备注'),
                    'kind': 'chatter',
                    'level': 'chatter',
                    'selection': 'none',
                    'intent': 'note',
                    'payload': {
                        'mode': 'note',
                        'execute_intent': 'chatter.post',
                        'allows_notification_recipients': False,
                    },
                },
                {
                    'key': 'chatter_schedule_activity',
                    'label': _('活动'),
                    'kind': 'chatter',
                    'level': 'chatter',
                    'selection': 'none',
                    'intent': 'activity',
                    'payload': {
                        'mode': 'activity',
                        'execute_intent': 'chatter.activity.schedule',
                        'allows_notification_recipients': False,
                        'activity_type_xmlid': 'mail.mail_activity_data_todo',
                        'fields': [
                            {'name': 'summary', 'label': _('摘要'), 'type': 'char', 'required': True},
                            {'name': 'date_deadline', 'label': _('截止日期'), 'type': 'date', 'required': False},
                            {'name': 'note', 'label': _('备注'), 'type': 'text', 'required': False},
                            {'name': 'user_id', 'label': _('指派给'), 'type': 'many2one', 'required': False},
                        ],
                    },
                },
            ]
        attachments = {'enabled': bool(attach_enabled)}
        if attachments['enabled']:
            attachments.update({
                'label': _('附件'),
                'upload': resolve_file_upload_policy(self.env, model_name),
                'download': {
                    'intent': 'file.download',
                },
                'ui_labels': {
                    'upload': _('上传附件'),
                    'uploading': _('上传中...'),
                    'download': _('下载'),
                    'upload_failed': _('附件上传失败'),
                    'download_failed': _('附件下载失败'),
                    'size_exceeded': _('文件过大'),
                    'type_not_allowed': _('文件类型不允许'),
                },
            })
        return chatter, attachments

    # ---------------- 字段修饰聚合 ----------------
    def _collect_field_modifiers(self, fields_info, root):
        """
        合并两处信息：
        - fields_info[f]['modifiers'] / ['domain'] / ['context'] / ['groups']
        - arch 的 <field name="f"> 上的 @readonly/@required/@invisible/@widget/@domain/@context/@groups
        """
        out = {}
        # 先从 fields_info 带过来
        for fname, meta in (fields_info or {}).items():
            mods = {}
            base_mods = (meta or {}).get('modifiers') or {}
            for k in ('readonly', 'required', 'invisible', 'column_invisible'):
                if k in base_mods:
                    mods[k] = base_mods[k]
            for k in ('widget', 'domain', 'context', 'groups'):
                if k in (meta or {}):
                    mods[k] = meta.get(k)
            if mods:
                out[fname] = mods

        # 再从 arch 覆盖/补充
        if root is not None:
            for el in root.xpath(".//field[@name]"):
                fname = el.get('name')
                if not fname:
                    continue
                mods = out.setdefault(fname, {})
                for k in ('readonly', 'required', 'invisible', 'column_invisible'):
                    if el.get(k):
                        mods[k] = self._safe_eval_expr(el.get(k)) or el.get(k)
                if el.get('widget'):
                    mods['widget'] = el.get('widget')
                if el.get('domain'):
                    mods['domain'] = self._safe_eval_expr(el.get('domain')) or el.get('domain')
                if el.get('context'):
                    mods['context'] = self._safe_eval_expr(el.get('context')) or el.get('context')
                if el.get('groups'):
                    mods['groups_xmlids'] = [x.strip() for x in el.get('groups').split(',') if x.strip()]

        return out

    # ---------------- 子视图收集（inline + 引用） ----------------
    @staticmethod
    def _x2many_default_ui_labels(field_type):
        if str(field_type or '').strip().lower() == 'many2many':
            return {
                'add_row': _('添加关联'),
                'remove': _('解除关联'),
                'cancel_create': _('取消新增'),
                'restore': _('恢复关联'),
                'removed_summary': _('已解除 {count} 个关联，提交前可恢复'),
                'pending_removal': _('待解除关联'),
            }
        return {
            'add_row': _('添加行'),
            'remove': _('删除'),
            'cancel_create': _('取消新增'),
            'restore': _('撤销删除'),
            'removed_summary': _('已标记删除 {count} 行，提交前可撤销'),
            'pending_removal': _('待删除'),
        }

    def _merge_x2many_ui_labels(self, policies, field_type):
        labels = policies.get('ui_labels') if isinstance(policies.get('ui_labels'), dict) else {}
        labels = dict(labels)
        for key, value in self._x2many_default_ui_labels(field_type).items():
            labels.setdefault(key, value)
        policies['ui_labels'] = labels

    def _collect_x2many_subviews_from_dom(self, root, fields_info):
        sub = {}
        if root is None:
            return sub
        for el in root.xpath(".//field[@name]"):
            fname = el.get('name')
            finfo = (fields_info or {}).get(fname) or {}
            ftype = finfo.get('type')
            if ftype not in ('one2many', 'many2many'):
                continue
            if fname in sub:
                previous = sub[fname]
                previous['host_occurrence_ambiguous'] = True
                previous['host_occurrence_count'] = int(previous.get('host_occurrence_count') or 1) + 1
                previous.setdefault('policies', {}).update({
                    'inline_edit': False,
                    'can_create': False,
                    'can_unlink': False,
                    'reason_code': 'AMBIGUOUS_NATIVE_HOST_OCCURRENCE',
                })
                continue
            entry = {}
            entry['host_occurrence_count'] = 1
            relation = finfo.get('relation')
            relation_fields = self._safe_relation_fields_for_subview(relation)
            # 1) inline 定义
            inline_tree = el.xpath('./tree')
            inline_form = el.xpath('./form')
            if inline_tree:
                entry['tree'] = self._parse_tree_view('', relation_fields, root=inline_tree[0])
            if inline_form:
                entry['form'] = {"layout": self._extract_form_layout_dom(inline_form[0], relation_fields)}

            # 2) 引用式（views/context）
            try:
                # views="[(tree,ref),(form,ref)]" 风格
                views_attr = (el.get('views') or '').strip()
                if views_attr:
                    views_spec = self._safe_eval_expr(views_attr)
                    if isinstance(views_spec, (list, tuple)):
                        for vt, vid in views_spec:
                            if vt in ('tree', 'form'):
                                blk = self._safe_get_view_data(self.env[relation], vt)
                                if vt == 'tree':
                                    entry['tree'] = self._parse_tree_view(
                                        '',
                                        relation_fields,
                                        root=etree.fromstring((blk or {}).get('arch', '').encode('utf-8')),
                                    ) if (blk or {}).get('arch') else entry.get('tree')
                                else:
                                    entry['form'] = {"layout": self._extract_form_layout_dom(
                                        etree.fromstring((blk or {}).get('arch','').encode('utf-8')),
                                        relation_fields,
                                    )} if (blk or {}).get('arch') else entry.get('form')
                # context="{'tree_view_ref': 'xmlid'}" 风格
                ctx = self._safe_eval_expr(el.get('context')) if el.get('context') else None
                xmlid = (isinstance(ctx, dict) and (ctx.get('tree_view_ref') or ctx.get('form_view_ref')))
                if relation and xmlid and not entry.get('tree'):
                    Model = self.env[relation]
                    # 通过 xmlid 解析（容错处理）
                    try:
                        res = self.env['ir.model.data']._xmlid_to_res_model_res_id(xmlid)
                        if res and res[0] == 'ir.ui.view':
                            view_rec = self.env['ir.ui.view'].browse(res[1])
                            if view_rec.type == 'tree':
                                entry['tree'] = self._parse_tree_view(
                                    '',
                                    relation_fields,
                                    root=etree.fromstring(view_rec.arch_db.encode('utf-8')),
                                )
                            elif view_rec.type == 'form':
                                entry['form'] = {"layout": self._extract_form_layout_dom(
                                    etree.fromstring(view_rec.arch_db.encode('utf-8')),
                                    relation_fields,
                                )}
                    except Exception:
                        pass
            except Exception:
                _logger.exception("collect x2many subviews (ref) failed for %s", fname)
                entry['reference_parse_outcome'] = 'error'
                entry.setdefault('policies', {}).update({
                    'inline_edit': False,
                    'can_create': False,
                    'can_unlink': False,
                    'reason_code': 'NATIVE_SUBVIEW_REFERENCE_PARSE_FAILED',
                })

            # 最小兜底
            if not entry.get('tree'):
                entry['tree'] = {'columns': ['display_name']}
            tree_contract = entry.get('tree') or {}
            tree_capabilities = tree_contract.get('capabilities') or {}
            business_columns = self._business_x2many_tree_columns(
                tree_contract.get('columns_schema') or tree_contract.get('columns') or [],
                relation_fields,
                allow_autosave_tags=(
                    ftype == 'one2many'
                    and tree_capabilities.get('inline_edit') is True
                    and tree_capabilities.get('can_write') is True
                    and entry.get('policies', {}).get('inline_edit', True)
                ),
            )
            entry['tree']['columns'] = business_columns
            entry['tree']['column_policy'] = {
                'surface': 'business_edit',
                'source': 'backend_native_contract',
                'front_end_filtering': False,
            }
            policies = entry.setdefault(
                'policies',
                {'inline_edit': True, 'can_create': True, 'can_unlink': True},
            )
            if isinstance(tree_capabilities, dict):
                for policy_key, capability_key in (
                    ('inline_edit', 'inline_edit'),
                    ('can_create', 'can_create'),
                    ('can_unlink', 'can_delete'),
                ):
                    capability = tree_capabilities.get(capability_key)
                    if isinstance(capability, bool):
                        policies[policy_key] = bool(policies.get(policy_key, capability)) and capability
            self._merge_x2many_ui_labels(policies, ftype)
            if relation_fields:
                entry['fields'] = relation_fields
            if not business_columns:
                entry['policies'].update({
                    'inline_edit': False,
                    'can_create': False,
                    'can_unlink': False,
                    'reason_code': 'NO_BUSINESS_EDIT_COLUMNS',
                })
            sub[fname] = entry
        return sub

    def _safe_relation_fields_for_subview(self, relation):
        relation_model = str(relation or '').strip()
        if not relation_model:
            return {}
        try:
            fields_map = self.env[relation_model].fields_get()
        except Exception:
            _logger.exception("collect x2many relation fields failed for %s", relation_model)
            return {}
        for field_meta in fields_map.values():
            if not isinstance(field_meta, dict):
                continue
            temporal = project_declared_field_temporal(field_meta.get('type'))
            if temporal:
                field_meta['temporal'] = temporal
        return fields_map if isinstance(fields_map, dict) else {}

    def _business_x2many_tree_columns(self, columns, relation_fields, *, allow_autosave_tags=False):
        out = []
        for col in columns or []:
            name = col.get('name') if isinstance(col, dict) else col
            name = str(name or '').strip()
            meta = (relation_fields or {}).get(name) or {}
            ttype = str(meta.get('type') or 'char')
            if not self._is_business_edit_x2many_column(
                    name, meta, ttype, col if isinstance(col, dict) else {},
                    allow_autosave_tags=allow_autosave_tags):
                continue
            selection = meta.get('selection')
            temporal = project_declared_field_temporal(ttype)
            out.append({
                'name': name,
                'label': meta.get('string') or (col.get('label') if isinstance(col, dict) else name),
                'ttype': ttype,
                'required': bool(meta.get('required')),
                'readonly': bool(meta.get('readonly')),
                'selection': selection if isinstance(selection, list) else [],
                'surface_role': 'business_read' if bool(meta.get('readonly')) else 'business_edit',
                **({'temporal': temporal} if temporal else {}),
            })
        return out

    def _is_business_edit_x2many_column(self, name, meta, ttype, column_contract=None, *, allow_autosave_tags=False):
        if not name:
            return False
        column_contract = column_contract or {}
        modifiers = column_contract.get('modifiers') if isinstance(column_contract.get('modifiers'), dict) else {}
        if self._static_truthy_modifier(column_contract.get('invisible')) or self._static_truthy_modifier(modifiers.get('invisible')):
            return False
        autosave_tags = (
            allow_autosave_tags and ttype == 'many2many'
            and column_contract.get('widget_source') == 'native_explicit'
            and column_contract.get('widget') == 'autosave_many2many_tags'
        )
        if column_contract.get('optional') == 'hide' and not autosave_tags:
            return False
        if column_contract.get('column_invisible') is not None or modifiers.get('column_invisible') is not None:
            return False
        blocked_names = {
            'id',
            'sequence',
            'display_name',
            'subtask_count',
            'closed_subtask_count',
            'create_uid',
            'create_date',
            'write_uid',
            'write_date',
        }
        if name in blocked_names:
            return False
        if ttype == 'many2many':
            readonly = column_contract.get('readonly', meta.get('readonly'))
            return (
                autosave_tags
                and bool(meta.get('relation'))
                and not self._static_truthy_modifier(readonly)
            )
        if ttype in ('one2many', 'binary', 'html', 'properties'):
            return False
        return True

    def _static_truthy_modifier(self, value):
        if value is True or value == 1:
            return True
        if isinstance(value, str):
            return value.strip() in ('1', 'true', 'True')
        return False

    def _parse_inline_tree_columns(self, tree_el):
        try:
            cols = []
            for f in tree_el.xpath('./field[@name]'):
                n = f.get('name')
                if not n or any((col.get('name') if isinstance(col, dict) else col) == n for col in cols):
                    continue
                col = {'name': n}
                for key in ('optional', 'readonly', 'required', 'invisible', 'column_invisible', 'widget'):
                    if f.get(key) is not None:
                        col[key] = self._safe_eval_expr(f.get(key)) or f.get(key)
                if f.get('string'):
                    col['label'] = f.get('string')
                if f.get('attrs'):
                    attrs = self._safe_eval_expr(f.get('attrs'))
                    if isinstance(attrs, dict):
                        col['modifiers'] = attrs
                cols.append(col)
            return {'columns': cols or ['display_name']}
        except Exception:
            return {'columns': ['display_name']}

    # ---------------- 工具函数 ----------------
    def _convert_parsed_structure_to_layout(self, parsed_structure, fields_info=None):
        if not parsed_structure:
            return {'type': 'form', 'children': []}
        node = parsed_structure
        root_type = node.get('tag')
        if root_type != 'form':
            if root_type and node.get('children'):
                for ch in node['children']:
                    if ch.get('tag') == 'form':
                        node = ch
                        break
        return self._convert_node_to_layout(node, fields_info or {})

    def _convert_node_to_layout(self, node, fields_info):
        if not node:
            return None
        tag = node.get('tag', '')
        attrs = node.get('attributes', {}) or {}
        children = node.get('children', []) or []

        layout_node = {'type': self._layout_type(tag), 'attributes': dict(attrs)}

        if tag in ('group', 'page', 'notebook'):
            layout_node['label'] = attrs.get('string', '')
            layout_node['name'] = attrs.get('name', '')
            if tag == 'group':
                try:
                    layout_node['cols'] = int(attrs.get('col', '2'))
                except Exception:
                    layout_node['cols'] = 2
        elif tag == 'field':
            fname = attrs.get('name', '')
            layout_node['name'] = fname
            meta = self._field_info_for_layout(fname, fields_info)
            if attrs.get('string'):
                meta['label'] = attrs.get('string')
            if attrs.get('help'):
                meta['help'] = attrs.get('help')
            if attrs.get('widget'):
                meta['widget'] = attrs.get('widget')
                meta['widget_source'] = 'native_explicit'
            if attrs.get('domain'):
                meta['domain'] = attrs.get('domain')
            if attrs.get('context'):
                meta['context'] = attrs.get('context')
            if attrs.get('options'):
                options_val = self._safe_eval_expr(attrs.get('options'))
                meta['widget_options'] = options_val if isinstance(options_val, dict) else {}
            semantics = self._field_widget_semantics(fname, meta.get('widget'), meta.get('widget_options'))
            meta.pop('widget_semantics', None)
            if semantics:
                meta['widget_semantics'] = semantics
            field_modifiers, relation_active_actions = self._native_behavior_from_mapping(attrs, meta)
            if field_modifiers:
                meta.setdefault('modifiers', {}).update(field_modifiers)
                layout_node['modifiers'] = field_modifiers
            if relation_active_actions:
                layout_node['relation_active_actions'] = relation_active_actions
            layout_node['attributes'] = self._native_attributes_without_relation_actions(
                attrs,
                relation_active_actions,
            )
            layout_node['label'] = meta.get('label') or fname
            layout_node['nolabel'] = str(attrs.get('nolabel') or '').strip().lower() in ('1', 'true', 'yes', 'on')
            layout_node['fieldInfo'] = meta
        elif tag == 'button':
            layout_node['name'] = attrs.get('name', '')
            layout_node['label'] = attrs.get('string', '')
            layout_node['buttonType'] = attrs.get('type', 'object')
            mods = {}
            for key in ('readonly', 'required', 'invisible'):
                if attrs.get(key):
                    mods[key] = self._normalize_modifier_value(attrs.get(key))
            if attrs.get('attrs'):
                parsed = self._safe_eval_expr(attrs.get('attrs'))
                if isinstance(parsed, dict):
                    for key in ('readonly', 'required', 'invisible'):
                        if key in parsed:
                            mods[key] = parsed[key]
            if mods:
                layout_node['modifiers'] = mods
                layout_node.setdefault('attributes', {})['modifiers'] = mods
            try:
                fake = etree.Element('button', **{str(k): str(v) for k, v in attrs.items() if v is not None})
                layout_node['action'] = self._button_to_action(fake, level='body')
            except Exception:
                layout_node['action'] = None
        elif tag == 'widget':
            node_name = attrs.get('name', '')
            layout_node['name'] = node_name
            layout_node['widget'] = node_name
            layout_node['label'] = attrs.get('title') or (attrs.get('text', '') if node_name == 'web_ribbon' else '')
            for source_key in ('native_locator', 'occurrence_index', 'source_position'):
                if source_key in node:
                    layout_node[source_key] = node.get(source_key)
            options_raw = attrs.get('options')
            if options_raw is not None:
                layout_node.update(self._native_widget_options(options_raw))
            mods, relation_active_actions = self._native_behavior_from_mapping(attrs)
            if mods:
                layout_node['modifiers'] = mods
            if relation_active_actions:
                layout_node['relation_active_actions'] = relation_active_actions

        ch_list = []
        for ch in children:
            cv = self._convert_node_to_layout(ch, fields_info)
            if cv:
                ch_list.append(cv)
        if ch_list:
            layout_node['children'] = ch_list

        return layout_node

    def _layout_type(self, tag):
        mapping = {
            'form': 'form', 'sheet': 'sheet', 'group': 'group', 'page': 'page',
            'notebook': 'notebook', 'field': 'field', 'button': 'button',
            'header': 'header', 'footer': 'footer', 'div': 'container',
            'separator': 'separator', 'newline': 'newline', 'label': 'label'
        }
        return mapping.get(tag, tag)

    def _field_info_for_layout(self, fname, fields_info):
        meta = (fields_info or {}).get(fname, {}) or {}
        from odoo.addons.smart_core.utils.native_field_descriptor import project_native_field_descriptor
        return project_native_field_descriptor(
            fname,
            meta,
            widget=str(meta.get('widget') or ''),
        )

    # ---------------- 推断x2many子视图 ----------------
    def _infer_x2many_subviews(self, fields_meta):
        """
        小工具：识别 x2many 并构造最小子视图
        """
        sub = {}
        for fname, meta in (fields_meta or {}).items():
            t = meta.get('type')
            if t in ('one2many', 'many2many'):
                sub[fname] = {
                    'tree': {'columns': ['display_name']},
                    'policies': {
                        'inline_edit': True,
                        'can_create': True,
                        'can_unlink': True,
                        'ui_labels': self._x2many_default_ui_labels(t),
                    },
                }
        return sub

    # ---------------- 安全表达式求值 ----------------
    def _safe_eval_expr(self, text):
        if text is None:
            return None
        t = text.strip()
        if not t:
            return t
        # 已经是 JSON 的场景
        try:
            if (t.startswith('{') and t.endswith('}')) or (t.startswith('[') and t.endswith(']')):
                return json.loads(t)
        except Exception:
            pass
        # Python 风格 domain/attrs/context
        try:
            return ast.literal_eval(t)
        except Exception:
            return t
