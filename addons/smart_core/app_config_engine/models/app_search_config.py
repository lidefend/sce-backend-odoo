# -*- coding: utf-8 -*-
# models/app_search_config.py
from odoo import models, fields, api, _
from odoo.tools.safe_eval import safe_eval

from ...core.native_action_search_view import native_search_items, project_native_search_panel_section
import json, hashlib, logging, re

_logger = logging.getLogger(__name__)

# P0 声明：列表页可选的每页条数。前端只消费，不自行决定可选集合或范围。
DEFAULT_PAGE_SIZE_OPTIONS = (10, 20, 50)
# P0 声明：每页条数的合法范围（前端不自行夹取）。
DEFAULT_PAGE_SIZE_RANGE = {"min": 1, "max": 200}

try:
    from lxml import etree
except Exception:
    etree = None


class AppSearchConfig(models.Model):
    """
    契约 2.0 · 搜索配置聚合
    - 来源：search 视图(<filter/…>) + ir.filters（收藏/共享）
    - 输出：标准化搜索块（前端零推理）
    - 边界：本模型是可重建投影缓存，不是搜索事实主数据
    """
    _name = 'app.search.config'
    _description = 'Application Search Configuration'
    _rec_name = 'model'
    _order = 'model'

    # ===== 基础信息 =====
    model = fields.Char('Model', required=True, index=True)

    # ===== 版本/缓存 =====
    version = fields.Integer('Version', default=1)
    config_hash = fields.Char('Config Hash', readonly=True, index=True)
    last_generated = fields.Datetime('Last Generated', readonly=True)

    # ===== 标准化搜索定义（契约直用）=====
    # 结构示例见 _build_search_def() 注释
    search_def = fields.Json('Search Definition')

    # ===== 扩展 =====
    meta_info = fields.Json('Meta Info')
    is_active = fields.Boolean('Active', default=True)

    _sql_constraints = [
        ('uniq_model', 'unique(model)', '每个模型仅允许一条搜索配置。'),
    ]

    SOURCE_KIND = "odoo_native_search_projection"
    SOURCE_AUTHORITIES = ("ir.ui.view:search", "ir.filters", "ir.model.fields")

    # ======================= 生成（聚合） =======================

    @api.model
    def _generate_from_search(
        self,
        model_name,
        fields_get_snapshot=None,
        search_view_data=None,
        native_identity=None,
    ):
        """
        生成/更新 “搜索契约”：
        1) 解析 search 视图：filters（含 domain/context/groups）、默认 group_by
        2) 汇入 ir.filters：用户收藏与共享过滤器
        3) 提供 group_by 候选：基于 fields_get 推断
        仅当结构变化时 +1 版本
        """
        try:
            from odoo.addons.smart_core.core.native_action_search_view import (
                ACTION_SEARCH_VIEW_AUTHORITY,
            )

            if model_name not in self.env:
                raise ValueError(_("模型不存在：%s") % model_name)

            # 1) 视图解析
            view = search_view_data if isinstance(search_view_data, dict) else self._safe_get_search_view(model_name)
            arch = (view or {}).get('arch') or ''
            view_filters, view_groupbys, view_fields, panel_sections = self._parse_search_view(arch)

            # 2) ir.filters 是用户/action 作用域运行时事实，不写入
            # model 级单例缓存。get_search_contract() 按当前请求动态投影。
            saved_filters = []

            # 3) group_by 候选（基于字段元数据）
            groupby_candidates = self._infer_groupby_candidates(
                model_name,
                prefer=view_groupbys,
                fields_get_snapshot=fields_get_snapshot,
            )
            custom_search = self._build_custom_search_contract(
                model_name,
                prefer_groupbys=view_groupbys,
                fields_get_snapshot=fields_get_snapshot,
            )

            # 4) 统一结构
            search_def = self._build_search_def(
                model_name=model_name,
                filters=view_filters,
                fields=view_fields,
                saved_filters=saved_filters,
                group_by=groupby_candidates,
                facets={"enabled": True},
                custom=custom_search,
                defaults={
                    "limit": 20,
                    "order": getattr(self.env[model_name], "_order", "id desc") or "id desc",
                    "page_size_options": list(DEFAULT_PAGE_SIZE_OPTIONS),
                    "page_size_range": dict(DEFAULT_PAGE_SIZE_RANGE),
                }
            )
            if panel_sections:
                search_def["search_panel"] = {"sections": panel_sections}
            if isinstance(native_identity, dict) and native_identity:
                search_def["nativeIdentity"] = json.loads(
                    json.dumps(native_identity, ensure_ascii=False, default=str)
                )

            # 5) 稳定哈希并落库
            payload = json.dumps(search_def, sort_keys=True, ensure_ascii=False, default=str)
            new_hash = hashlib.md5(payload.encode('utf-8')).hexdigest()

            cfg = self.sudo().search([('model', '=', model_name)], limit=1)
            vals = {
                "model": model_name,
                "search_def": search_def,
                "config_hash": new_hash,
                "last_generated": fields.Datetime.now(),
            }
            runtime_projection = bool(self.env.context.get('contract_projection_readonly'))
            if (
                isinstance(native_identity, dict)
                and native_identity.get("authority") == ACTION_SEARCH_VIEW_AUTHORITY
            ):
                runtime_projection = True
            if runtime_projection:
                vals["version"] = cfg.version if cfg else 0
                vals["meta_info"] = {
                    "source": self._source_contract(model_name),
                    "transient": True,
                    "runtime_readonly": True,
                    "nativeIdentity": search_def.get("nativeIdentity") or {},
                }
                return self.new(vals)
            if cfg:
                if cfg.config_hash != new_hash:
                    vals["version"] = cfg.version + 1
                    cfg.write(vals)
                    _logger.info("Search config updated for %s → version %s", model_name, cfg.version)
                else:
                    _logger.info("Search config for %s unchanged, keep version %s", model_name, cfg.version)
            else:
                vals["version"] = 1
                cfg = self.sudo().create(vals)
                _logger.info("Search config created for %s → version 1", model_name)

            return cfg

        except Exception:
            _logger.exception("Failed to generate search config for %s", model_name)
            raise

    # ======================= 标准化输出 =======================

    def get_search_contract(
        self,
        filter_runtime=True,
        include_user_filters=True,
        action_id=None,
        native_identity=None,
    ):
        """
        返回标准化搜索契约：
        - filter_runtime=True：按当前用户组过滤“视图内置 filter”（基于 groups_xmlids）
        - include_user_filters=True：附带当前用户可见的 ir.filters（本人 + 共享）
        结构示例：
        {
          "model":"sale.order",
          "version":3,
          "filters":[{"key":"my_orders","label":"我的订单","domain":[...],"domain_raw":"...","context_raw":"...","groups_xmlids":[...]}],
          "saved_filters":[{"id":12,"name":"本月客户","owner":3,"is_shared":true,"domain_raw":"[]","context_raw":"{}"}],
          "group_by":[{"field":"state","label":"状态","type":"selection","default":false}, ...],
          "facets":{"enabled":true},
          "defaults":{"limit":20,"order":"id desc"}
        }
        """
        self.ensure_one()
        block = dict(self.search_def or {})
        if not block:
            return {}
        if isinstance(native_identity, dict) and native_identity:
            block["nativeIdentity"] = json.loads(
                json.dumps(native_identity, ensure_ascii=False, default=str)
            )

        if not filter_runtime and not include_user_filters:
            # 直接返回“全量定义”
            return {
                "model": self.model,
                "version": self.version,
                **json.loads(json.dumps(block, ensure_ascii=False, default=str)),
            }

        # 深拷贝，避免污染存库
        data = json.loads(json.dumps(block, ensure_ascii=False, default=str))

        # 运行态：过滤视图 filter 的 groups 限制
        if filter_runtime:
            user_groups = set(self.env.user.groups_id.ids)

            def xmlids_to_ids(xmlids):
                ids = set()
                for xid in (xmlids or []):
                    try:
                        g = self.env.ref(xid, raise_if_not_found=False)
                        if g and g._name == 'res.groups':
                            ids.add(g.id)
                    except Exception:
                        pass
                return ids

            filtered = []
            for f in data.get('filters', []):
                gx = set(f.get('groups_xmlids') or [])
                if not gx:
                    filtered.append(f)
                    continue
                gids = xmlids_to_ids(gx)
                if gids & user_groups:
                    filtered.append(f)
            data['filters'] = filtered
            panel = data.get("search_panel")
            if panel:
                visible_sections = []
                for section in panel["sections"]:
                    groups = section.pop("native_groups", [])
                    if all(not required or xmlids_to_ids(required) & user_groups for required in groups):
                        visible_sections.append(section)
                panel["sections"] = visible_sections

        # saved filters 不从 model 级缓存读取。每次按当前用户与
        # action scope 重建，防止同模型多 action 之间串收藏。
        if include_user_filters:
            uid = self.env.uid
            visible_saved = []
            for sf in self._collect_ir_filters(self.model, action_id=action_id):
                owner = sf.get('owner')
                shared = sf.get('is_shared', False)
                if shared or (owner and int(owner) == uid):
                    visible_saved.append(sf)
            data['saved_filters'] = visible_saved
        else:
            data['saved_filters'] = []

        contract = {
            "model": self.model,
            "version": self.version,
            **data
        }
        return self._project_saved_search_capability(contract, self.model)

    # ======================= 收藏能力：用户相关，只能运行时投影 =======================

    def _saved_search_save_capability(self, model_name):
        """按当前用户判定“保存为收藏”是否可用（权威来源，不做推断）。

        与写入代理 handlers/search_favorite_set.py 的门禁保持一致：
        内部用户(base.group_user)、目标模型可读、ir.filters 可 create；
        共享收藏由 core/search_favorite_policy 固定为不允许。
        该能力属于当前用户，故只在 get_search_contract() 运行时投影。
        """
        capability = {
            "save_enabled": False,
            "owner_scope": "current_user",
            "shared_enabled": False,
            "label": "加入收藏",
            "intent": "search.favorite.set",
            "disabled_reason": "SAVED_SEARCH_AUTHORITY_UNAVAILABLE",
        }
        try:
            if "ir.filters" not in self.env:
                return capability
            user = getattr(self.env, "user", None)
            has_group = getattr(user, "has_group", None)
            if not callable(has_group) or not has_group("base.group_user"):
                capability["disabled_reason"] = "SAVED_SEARCH_REQUIRES_INTERNAL_USER"
                return capability
            if model_name not in self.env:
                capability["disabled_reason"] = "SAVED_SEARCH_MODEL_UNAVAILABLE"
                return capability
            if not self.env[model_name].check_access_rights("read", raise_exception=False):
                capability["disabled_reason"] = "SAVED_SEARCH_MODEL_READ_DENIED"
                return capability
            if not self.env["ir.filters"].check_access_rights("create", raise_exception=False):
                capability["disabled_reason"] = "SAVED_SEARCH_CREATE_DENIED"
                return capability
        except Exception:
            _logger.warning(
                "saved search save capability unresolved for %s", model_name, exc_info=True
            )
            return capability
        capability["save_enabled"] = True
        capability["disabled_reason"] = ""
        return capability

    def _project_saved_filter_mutation_rows(self, rows, uid, model_name=None):
        """给收藏项补“归属 + 可变性”，用 Odoo 自身记录规则判定。

        归属用 ir.filters.user_id 这一业务身份字段，不用名称/顺序推断；
        write/unlink 能力由 _filter_access_rules 按当前用户实算，
        判定不了时保守为不可变（fail closed）。
        """
        ids = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                row_id = int(row.get("id") or 0)
            except (TypeError, ValueError):
                row_id = 0
            if row_id > 0:
                ids.append(row_id)
        writable, deletable = set(), set()
        if ids and "ir.filters" in self.env:
            try:
                records = self.env["ir.filters"].browse(ids)
                writable = set(records._filter_access_rules("write").ids)
                if (model_name in self.env
                        and self.env.user.has_group("base.group_user")
                        and self.env[model_name].check_access_rights("read", raise_exception=False)
                        and self.env["ir.filters"].check_access_rights("read", raise_exception=False)
                        and self.env["ir.filters"].check_access_rights("unlink", raise_exception=False)):
                    deletable = set(records._filter_access_rules("unlink").ids)
            except Exception:
                _logger.warning("saved filter mutation capability unresolved", exc_info=True)
                writable, deletable = set(), set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            owner = row.get("owner")
            try:
                owned = bool(owner) and uid is not None and int(owner) == int(uid)
            except (TypeError, ValueError):
                owned = False
            try:
                row_id = int(row.get("id") or 0)
            except (TypeError, ValueError):
                row_id = 0
            row["owned_by_current_user"] = owned
            row["writable"] = row_id in writable
            row["deletable"] = owned and row_id in deletable
            row["delete_action"] = {
                "intent": "search.favorite.delete", "label": "删除收藏",
                "enabled": row["deletable"],
                "disabled_reason": "" if row["deletable"] else "SAVED_SEARCH_DELETE_DENIED",
                "params": {"filter_id": row_id, "model": model_name,
                           "action_id": row.get("action_id") or False},
            }
        return rows

    @api.model
    def refresh_saved_search_runtime(self, contract, model_name, action_id=None):
        """Replace user/action facts after structural-cache lookup, including empty sets."""
        visible = []
        for row in self._collect_ir_filters(model_name, action_id=action_id):
            owner = row.get('owner')
            if row.get('is_shared') or (owner and int(owner) == self.env.uid):
                visible.append(row)
        contract['saved_filters'] = visible
        return self._project_saved_search_capability(contract, model_name)

    def _project_saved_search_capability(self, contract, model_name):
        """把“能否保存/修改收藏”的权威结论投影进搜索契约。"""
        custom = contract.get("custom")
        if not isinstance(custom, dict):
            custom = {}
        favorites = custom.get("favorites")
        if not isinstance(favorites, dict):
            favorites = {}
        merged = dict(favorites)
        merged.update(self._saved_search_save_capability(model_name))
        custom["favorites"] = merged
        contract["custom"] = custom
        rows = contract.get("saved_filters")
        if isinstance(rows, list):
            contract["saved_filters"] = self._project_saved_filter_mutation_rows(
                rows, getattr(self.env, "uid", None), model_name
            )
        return contract

    # ======================= 内部：统一结构构建 =======================

    def _build_search_def(self, model_name, filters, fields, saved_filters, group_by, facets, custom, defaults):
        """
        统一结构（契约 2.0）：
        {
          "filters":       [ 视图内置过滤器（权限可控） ],
          "saved_filters": [ ir.filters 收藏/共享 ],
          "group_by":      [ group_by 候选 ],
          "facets":        { "enabled": true },
          "custom":        { "filters": { "fields": [...] }, "group_by": { "fields": [...] }, "favorites": {...} },
          "defaults":      { "limit":20, "order":"id desc", "page_size_options":[10,20,50] }
        }
        """
        # 稳定排序（避免哈希抖动）
        filters_sorted = sorted(
            filters or [],
            key=lambda x: (
                x.get('sequence') if x.get('sequence') is not None else 9999,
                x.get('label') or '',
                x.get('key') or '',
            ),
        )
        saved_sorted = sorted(saved_filters or [], key=lambda x: (not x.get('is_shared', False), x.get('name') or ''))
        fields_sorted = sorted(
            self._project_native_search_fields(
                model_name,
                fields or [],
            ),
            key=lambda x: x.get('source_position', 9999),
        )
        group_sorted = sorted(
            group_by or [],
            key=lambda x: (
                x.get('source') != 'search_view',
                x.get('sequence') if x.get('sequence') is not None else 9999,
                not x.get('default', False),
                x.get('label') or '',
                x.get('field') or '',
            ),
        )

        return {
            "source": self._source_contract(model_name),
            "filters": filters_sorted,
            "fields": fields_sorted,
            "saved_filters": saved_sorted,
            "group_by": group_sorted,
            "facets": facets or {"enabled": True},
            "custom": custom or {
                "enabled": False,
                "filters": {"enabled": False, "fields": []},
                "group_by": {"enabled": False, "fields": []},
                "favorites": {"save_enabled": False},
            },
            "defaults": defaults or {"limit": 20, "order": "id desc", "page_size_options": list(DEFAULT_PAGE_SIZE_OPTIONS), "page_size_range": dict(DEFAULT_PAGE_SIZE_RANGE)}
        }

    def _project_native_search_fields(self, model_name, fields):
        """Project declared Search-view fields into executable query semantics.

        The raw XML and occurrence evidence remain available.  Consumers also
        receive the field type, value constraints, effective default operator,
        and the native query carrier, so they never have to infer an operator
        from an empty attribute or parse a field expression.
        """
        if not fields:
            return []
        env = getattr(self, "env", {})
        model = env[model_name] if model_name in env else None
        fields_meta = model.sudo().fields_get() if model is not None else {}
        projected = []
        for raw in fields:
            if not isinstance(raw, dict):
                continue
            row = dict(raw)
            name = str(row.get("name") or row.get("field") or "").strip()
            if not name:
                continue
            meta = fields_meta.get(name) or {}
            field_type = str(meta.get("type") or "char").strip() or "char"
            declared_label = str(row.get("label") or "").strip()
            if not declared_label or declared_label == name:
                declared_label = str(meta.get("string") or name).strip() or name
            attributes = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
            widget = str(attributes.get("widget") or "").strip()
            explicit_operator = str(row.get("operator") or "").strip()
            filter_domain_raw = str(
                row.get("filter_domain") or row.get("filter_domain_raw") or ""
            ).strip()
            domain_raw = str(row.get("domain") or row.get("domain_raw") or "").strip()
            context_raw = str(row.get("context") or row.get("context_raw") or "").strip()
            default_operator = explicit_operator or self._native_search_default_operator(
                field_type,
                widget=widget,
            )
            operators = self._custom_filter_operators(field_type)
            if explicit_operator:
                operators = [
                    next(
                        (item for item in operators if item["value"] == explicit_operator),
                        {"value": explicit_operator, "label": explicit_operator, "needs_value": True},
                    )
                ]
            elif operators:
                operators = sorted(
                    operators,
                    key=lambda item: 0 if item.get("value") == default_operator else 1,
                )
            choices = [
                {"value": str(value), "label": str(text or value)}
                for value, text in (meta.get("selection") or [])
                if value not in (None, False, "")
            ]
            domain_value = self._safe_eval_expr(domain_raw)
            context_value = self._safe_eval_expr(context_raw)
            occurrence_key = ""
            native_locator = str(row.get("native_locator") or "").strip()
            if native_locator:
                occurrence_key = "%s@%s" % (name, native_locator)
            row.update({
                "field": name,
                "label": declared_label,
                "type": field_type,
                "relation": str(meta.get("relation") or "").strip(),
                "choices": choices,
                "operator": default_operator,
                "operators": operators,
                "query_mode": "filter_domain" if filter_domain_raw else "domain",
                "value_domain": domain_value if isinstance(domain_value, list) else [],
                "value_context": context_value if isinstance(context_value, dict) else {},
                "filter_domain_raw": filter_domain_raw,
                "domain_raw": domain_raw,
                "context_raw": context_raw,
                "filter_domain_requires_input": bool(
                    filter_domain_raw and re.search(r"\bself\b", filter_domain_raw)
                ),
                "context_requires_input": bool(
                    context_raw and re.search(r"\bself\b", context_raw)
                ),
                "occurrence_key": occurrence_key,
            })
            projected.append(row)
        return projected

    def _native_search_default_operator(self, field_type, *, widget=""):
        operator_type = str(widget or field_type or "").strip().lower()
        if operator_type in ("char", "html", "many2many", "one2many", "text"):
            return "ilike"
        return "="

    def _source_contract(self, model_name):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "model": model_name,
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": True,
        }

    # ======================= 视图解析 =======================

    def _safe_get_search_view(self, model_name):
        """
        获取 search 视图（兼容 get_view / fields_view_get）
        返回：{"arch": "...", "fields": {...}, "toolbar": {...}}
        """
        Model = self.env[model_name]
        failures = []
        # 新接口
        try:
            data = Model.get_view(view_type='search')
            if isinstance(data, dict) and data.get('arch'):
                return {"arch": data.get('arch'), "fields": data.get('fields', {}), "toolbar": data.get('toolbar', {})}
        except Exception as exc:
            failures.append(exc)
        # 旧接口
        try:
            fv = Model.fields_view_get(view_type='search', toolbar=False)
            if isinstance(fv, dict) and fv.get('arch'):
                return {"arch": fv.get('arch'), "fields": fv.get('fields', {}), "toolbar": {}}
            failures.append(RuntimeError("fields_view_get returned empty arch"))
        except Exception as exc:
            failures.append(exc)
        raise RuntimeError("resolved search view unavailable for %s: %s" % (
            model_name,
            "; ".join(str(item) for item in failures if str(item)) or "no arch",
        ))

    def _parse_search_view(self, arch):
        """
        解析 <search>：
        - filters: name/string/domain/context/groups -> 统一为标准项
        - groupbys: 从 filter 的 context 中抽取 group_by 值与原生标签
        """
        filters, groupbys, search_fields, panel_sections = [], [], [], []
        if not arch or not etree:
            raise ValueError("resolved search arch is required")

        def native_identity(element):
            tag = str(getattr(element, 'tag', '') or '')
            name = element.get('name') if hasattr(element, 'get') else None
            duplicate_ordinal = 1
            segments = []
            current = element
            while current is not None and isinstance(getattr(current, 'tag', None), str):
                parent = current.getparent() if hasattr(current, 'getparent') else None
                tag_ordinal = 1
                if parent is not None:
                    tag_siblings = [child for child in parent if getattr(child, 'tag', None) == current.tag]
                    if current in tag_siblings:
                        tag_ordinal = tag_siblings.index(current) + 1
                    if current is element:
                        duplicates = [
                            child for child in parent
                            if getattr(child, 'tag', None) == tag and child.get('name') == name
                        ]
                        if current in duplicates:
                            duplicate_ordinal = duplicates.index(current) + 1
                segments.append('%s[%s]' % (current.tag, tag_ordinal))
                current = parent
            return {
                "native_locator": "/" + "/".join(reversed(segments)),
                "occurrence_index": duplicate_ordinal,
            }

        try:
            root = etree.fromstring(arch.encode('utf-8'))
            nodes = [root] if root.tag == 'search' else root.xpath('.//search')
            for search_index, s in enumerate(nodes):
                occurrence_nodes = [node for node in s.iter() if node is not s and node.tag in ('filter', 'field')]
                source_positions = {id(node): index for index, node in enumerate(occurrence_nodes)}
                contexts = {node: self._safe_eval_expr(node.get('context')) for node in occurrence_nodes if node.tag == 'filter'}
                def is_group_by(node):
                    ctx = contexts.get(node)
                    return isinstance(ctx, dict) and bool(ctx.get("group_by"))

                group_keys = {
                    node: group for node, _, group in native_search_items(s, is_group_by, f"/search/{search_index}")
                    if group is not None
                }
                for f in (node for node in occurrence_nodes if node.tag == 'filter'):
                    name = f.get('name') or ''
                    label = f.get('string') or name
                    domain_raw = f.get('domain')
                    context_raw = f.get('context')
                    groups_attr = f.get('groups') or ''
                    help_txt = f.get('help') or ''
                    occurrence = {
                        **native_identity(f),
                        "source_position": source_positions[id(f)],
                        "attributes": dict(f.attrib or {}),
                    }

                    # 安全求值
                    dom_val = self._safe_eval_expr(domain_raw)
                    ctx_val = contexts[f]

                    # group_by 收集
                    gb = None
                    if isinstance(ctx_val, dict):
                        gb = ctx_val.get('group_by')
                        if isinstance(gb, str):
                            group_values = [gb]
                        elif isinstance(gb, (list, tuple)):
                            group_values = [g for g in gb if isinstance(g, str)]
                        else:
                            group_values = []
                    else:
                        group_values = []

                    is_group_filter = bool(group_values) and not domain_raw
                    if is_group_filter:
                        for group_value in group_values:
                            groupbys.append({
                                "field": group_value,
                                "label": label or group_value,
                                "key": name or group_value,
                                "context_raw": context_raw,
                                "source": "search_view",
                                "sequence": len(groupbys),
                                **occurrence,
                            })
                        continue

                    filters.append({
                        "key": name or label,
                        "label": label or name or _("Filter"),
                        "help": help_txt,
                        "domain": dom_val if isinstance(dom_val, (list, tuple)) else [],
                        "domain_raw": domain_raw,
                        "context_raw": context_raw,
                        "groups_xmlids": [x.strip() for x in groups_attr.split(',') if x.strip()],
                        "tags": [],  # 预留：可用于 UI tag
                        "sequence": len(filters),
                        "date": f.get('date'),
                        "type": f.get('type'),
                        "combination_group": group_keys.get(f),
                        **occurrence,
                    })

                for field_node in (node for node in occurrence_nodes if node.tag == 'field'):
                    name = str(field_node.get('name') or '').strip()
                    if not name:
                        continue
                    attributes = dict(field_node.attrib or {})
                    occurrence = {"source_position": source_positions[id(field_node)], "attributes": attributes,
                                  **native_identity(field_node)}
                    panel = next((parent for parent in field_node.iterancestors() if parent.tag == "searchpanel"), None)
                    if panel is not None:
                        section = project_native_search_panel_section(field_node, panel, occurrence)
                        section["native_groups"] = [
                            [group.strip() for group in (node.get("groups") or "").split(",") if group.strip()]
                            for node in (panel, field_node)
                        ]
                        panel_sections.append(section)
                        continue
                    search_fields.append({
                        "name": name,
                        "key": name,
                        "label": field_node.get('string') or name,
                        "help": field_node.get('help') or '',
                        "operator": field_node.get('operator'),
                        "filter_domain": field_node.get('filter_domain'),
                        "domain_raw": field_node.get('domain'),
                        "context_raw": field_node.get('context'),
                        "optional": field_node.get('optional'),
                        "sum": field_node.get('sum'),
                        "groups_xmlids": [
                            item.strip() for item in str(field_node.get('groups') or '').split(',') if item.strip()
                        ],
                        **occurrence,
                    })
        except Exception:
            _logger.exception("parse search view failed")
            raise
        return filters, groupbys, search_fields, panel_sections

    # ======================= ir.filters 收集 =======================

    def _collect_ir_filters(self, model_name, action_id=None):
        """
        收集 ir.filters（收藏筛选器）：
        - user_id = False → 共享
        - user_id = 当前用户 → 本人
        - 统一返回：id/name/is_shared/owner/domain_raw/context_raw
        """
        res = []
        if 'ir.filters' not in self.env:
            return res
        F = self.env['ir.filters'].sudo()
        try:
            scoped_action_id = int(action_id or 0)
        except (TypeError, ValueError):
            scoped_action_id = 0
        domain = [('model_id', '=', model_name)]
        if 'action_id' in F._fields:
            if scoped_action_id > 0:
                domain.append(('action_id', 'in', [False, scoped_action_id]))
            else:
                domain.append(('action_id', '=', False))
        flt = F.search(domain)
        for r in flt:
            # domain/context 在 ir.filters 中通常为字符串；契约层统一补出结构化值，
            # 前端只消费契约，不解析 Odoo domain/context 表达式。
            domain_raw = getattr(r, 'domain', None)
            context_raw = getattr(r, 'context', None)
            domain_val = self._safe_eval_expr(domain_raw)
            context_val = self._safe_eval_expr(context_raw)
            res.append({
                "id": r.id,
                "name": r.name or f"filter_{r.id}",
                "is_shared": not bool(getattr(r, 'user_id', False)),
                "is_default": bool(getattr(r, 'is_default', False)),
                "action_id": getattr(getattr(r, 'action_id', False), 'id', False) or False,
                "owner": getattr(r.user_id, 'id', None),
                "domain": domain_val if isinstance(domain_val, (list, tuple)) else [],
                "domain_raw": domain_raw,
                "context": context_val if isinstance(context_val, dict) else {},
                "context_raw": context_raw,
            })
        return res

    # ======================= group_by 候选推断 =======================

    def _infer_groupby_candidates(self, model_name, prefer=None, fields_get_snapshot=None):
        """
        基于 fields_get 推断可 group_by 字段：
        - 优先：search 内显式提供的 group_by（prefer）
        - 推断规则（常见可分组字段）：
          many2one / selection / date / datetime / boolean
        返回：[{field,label,type,default}]
        """
        prefer = prefer or []
        fget = fields_get_snapshot if isinstance(fields_get_snapshot, dict) else self.env[model_name].sudo().fields_get()
        candidates = []

        def add_field(fname, default=False, label=None, key=None, context_raw=None, source=None, sequence=None, occurrence=None):
            base_fname = str(fname or '').split(':', 1)[0]
            meta = fget.get(base_fname) or fget.get(fname) or {}
            row = {
                "field": fname,
                "label": label or meta.get('string', fname),
                "type": meta.get('type', 'char'),
                "default": bool(default),
                "key": key or fname,
                "context_raw": context_raw,
                "source": source,
                "sequence": sequence,
            }
            if isinstance(occurrence, dict):
                for evidence_key in ('native_locator', 'occurrence_index', 'source_position', 'attributes'):
                    if evidence_key in occurrence:
                        row[evidence_key] = occurrence[evidence_key]
            candidates.append(row)

        # 1) 先加入显式 prefer 的字段
        seen = set()
        for gb in prefer:
            if isinstance(gb, dict):
                fname = str(gb.get("field") or '').strip()
                label = gb.get("label")
                key = gb.get("key")
                context_raw = gb.get("context_raw")
                source = gb.get("source")
                sequence = gb.get("sequence")
            else:
                fname = str(gb or '').strip()
                label = None
                key = None
                context_raw = None
                source = None
                sequence = None
            base_fname = fname.split(':', 1)[0]
            if fname and base_fname in fget:
                add_field(
                    fname,
                    default=False,
                    label=label,
                    key=key,
                    context_raw=context_raw,
                    source=source,
                    sequence=sequence,
                    occurrence=gb if isinstance(gb, dict) else None,
                )
                seen.add(fname)

        if candidates:
            return candidates

        # 2) 再按类型规则补齐
        for fname, meta in fget.items():
            if fname in seen:
                continue
            t = meta.get('type')
            if t in ('many2one', 'selection', 'date', 'datetime', 'boolean'):
                add_field(fname, default=False)
                seen.add(fname)

        # 3) 若一个都没有，兜底给 state（如果存在）
        if not candidates and 'state' in fget:
            add_field('state', default=False)

        return candidates

    # ======================= 工具 =======================

    def _build_custom_search_contract(self, model_name, prefer_groupbys=None, fields_get_snapshot=None):
        fields_meta = (
            fields_get_snapshot
            if isinstance(fields_get_snapshot, dict)
            else self.env[model_name].sudo().fields_get()
        )
        filter_fields = []
        group_fields = []
        seen_filter = set()
        seen_group = set()

        def add_filter(fname, meta):
            if fname in seen_filter:
                return
            row = self._normalize_custom_field(fname, meta, mode="filter")
            if row:
                filter_fields.append(row)
                seen_filter.add(fname)

        def add_group(fname, meta, *, explicit=False):
            if fname in seen_group:
                return
            row = self._normalize_custom_field(fname, meta, mode="group", explicit=explicit)
            if row:
                group_fields.append(row)
                seen_group.add(fname)

        for gb in prefer_groupbys or []:
            fname = str((gb or {}).get("field") or gb or '').split(':', 1)[0].strip()
            meta = fields_meta.get(fname)
            if meta:
                add_group(fname, meta, explicit=True)
                add_filter(fname, meta)

        for fname, meta in fields_meta.items():
            add_filter(fname, meta)
            add_group(fname, meta)

        return {
            "enabled": True,
            "filters": {
                "enabled": bool(filter_fields),
                "label": "添加自定义筛选",
                "fields": filter_fields[:40],
            },
            "group_by": {
                "enabled": bool(group_fields),
                "label": "添加自定义分组",
                "fields": group_fields[:30],
            },
            "favorites": {
                # 这里只声明与用户无关的静态语义。是否真的可以保存收藏取决于
                # 当前用户的组与权限，不能写进 model 级 search_def 缓存；
                # get_search_contract() 会按当前用户注入权威能力，
                # 缺省值保持保守（不可保存）。
                "label": "加入收藏",
                "intent": "search.favorite.set",
                "owner_scope": "current_user",
                "shared_enabled": False,
                "save_enabled": False,
            },
        }

    def _normalize_custom_field(self, fname, meta, mode="filter", explicit=False):
        field_name = str(fname or '').strip()
        if not field_name or not isinstance(meta, dict):
            return None
        if not self._is_business_search_field(field_name, meta):
            return None
        field_type = meta.get('type')
        if mode == "group":
            allowed_group_types = ('many2one', 'many2many', 'selection', 'date', 'datetime', 'boolean')
            if explicit:
                allowed_group_types = allowed_group_types + ('char',)
            if field_type not in allowed_group_types:
                return None
            if field_type == 'many2many' and not meta.get('store', True):
                return None
            if field_type != 'many2many' and meta.get('sortable') is False:
                return None
        elif field_type not in ('char', 'text', 'html', 'many2one', 'selection', 'date', 'datetime', 'boolean', 'integer', 'float', 'monetary'):
            return None
        label = meta.get('string') or field_name
        operators = self._custom_filter_operators(field_type)
        row = {
            "field": field_name,
            "label": label,
            "type": field_type,
        }
        if mode == "filter":
            row["operators"] = operators
            if field_type == 'selection':
                row["choices"] = [
                    {"value": str(value), "label": str(text or value)}
                    for value, text in (meta.get('selection') or [])
                    if value not in (None, False, '')
                ]
        return row

    def _is_business_search_field(self, fname, meta):
        if fname == 'id' or fname.startswith('__'):
            return False
        technical_prefixes = (
            'message_', 'activity_', 'website_', 'access_', 'portal_', 'rating_',
            'mail_', 'alias_', 'legacy_', 'validation_', 'hide_', 'can_', 'display_',
        )
        technical_names = {
            'create_uid', 'create_date', 'write_uid', 'write_date', 'display_name',
            'message_follower_ids', 'message_partner_ids', 'message_ids',
            'message_needaction', 'message_needaction_counter',
            'message_has_error', 'message_has_error_counter',
            'message_attachment_count', 'activity_ids', 'activity_state',
            'activity_user_id', 'activity_type_id', 'activity_date_deadline',
            'activity_summary', 'activity_exception_decoration',
            'activity_exception_icon', 'my_activity_date_deadline',
        }
        if fname in technical_names or any(fname.startswith(prefix) for prefix in technical_prefixes):
            return False
        label = str(meta.get('string') or '').strip()
        if not label or label == fname:
            return False
        if label.lower() in ('id', 'display name', 'created by', 'created on', 'last updated by', 'last updated on'):
            return False
        return True

    def _custom_filter_operators(self, field_type):
        if field_type in ('char', 'text', 'html', 'many2one'):
            return [
                {"value": "ilike", "label": "包含", "needs_value": True},
                {"value": "=", "label": "等于", "needs_value": True},
                {"value": "!=", "label": "不等于", "needs_value": True},
            ]
        if field_type == 'selection':
            return [
                {"value": "=", "label": "等于", "needs_value": True},
                {"value": "!=", "label": "不等于", "needs_value": True},
            ]
        if field_type == 'boolean':
            return [{"value": "=", "label": "等于", "needs_value": True}]
        if field_type in ('integer', 'float', 'monetary'):
            return [
                {"value": "=", "label": "等于", "needs_value": True},
                {"value": "!=", "label": "不等于", "needs_value": True},
                {"value": ">", "label": "大于", "needs_value": True},
                {"value": ">=", "label": "大于等于", "needs_value": True},
                {"value": "<", "label": "小于", "needs_value": True},
                {"value": "<=", "label": "小于等于", "needs_value": True},
            ]
        if field_type in ('date', 'datetime'):
            return [
                {"value": "=", "label": "等于", "needs_value": True},
                {"value": ">=", "label": "不早于", "needs_value": True},
                {"value": "<=", "label": "不晚于", "needs_value": True},
            ]
        return [{"value": "=", "label": "等于", "needs_value": True}]

    def _safe_eval_expr(self, expr):
        """安全求值：失败返回 None，不抛异常"""
        if not expr or not isinstance(expr, str):
            return None
        try:
            return safe_eval(expr, {})
        except Exception:
            return None
