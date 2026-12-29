# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo.exceptions import AccessError
from odoo.addons.smart_core.core.navigation_entry_target import scene_route
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    build_runtime_route_authority,
    iter_published_entries,
)

from odoo.addons.smart_construction_core.services.payment_request_action_projection import (
    PaymentActionProjection,
)


class PaymentRequestWorkItemService:
    """Current-user payment work projection.

    The service intentionally uses the caller environment.  ACLs, record rules,
    active companies and the canonical available-actions contract are therefore
    all part of the result.  It never turns an inaccessible record into a work
    item and derives counters from the returned rows.
    """

    VERSION = "payment-request-workspace-v1"
    MODEL = "payment.request"
    ACTION_XMLID = "smart_construction_core.action_payment_request_user_payment_apply"
    MENU_XMLID = "smart_construction_core.menu_sc_user_payment_apply"
    COMPLETION_EVENTS = (
        "PAYMENT_REQUEST_SUBMIT_INTENT",
        "PAYMENT_REQUEST_APPROVE_INTENT",
        "PAYMENT_REQUEST_REJECT_INTENT",
        "PAYMENT_REQUEST_DONE_INTENT",
    )
    SECTION_LABELS = {
        "todo": "待我处理",
        "initiated": "我发起的",
        "completed": "最近完成",
    }

    def __init__(self, env, *, params=None, context=None):
        self.env = env
        self.params = params or {}
        self.context = context or {}
        self.PaymentRequest = env[self.MODEL]
        self._action_handler = PaymentActionProjection(env, payload={})
        self._action_specs = list(self._action_handler._ACTION_SPECS)
        self._state_labels = dict(self.PaymentRequest._fields["state"].selection or [])
        self._allowed_actions_cache = {}
        self._record_target_context_cache = None
        self._record_scene_key_cache = None

    def _active_company_id(self):
        raw = self.params.get("company_id") or self.context.get("company_id")
        try:
            company_id = int(raw or 0)
        except (TypeError, ValueError):
            company_id = 0
        allowed_ids = set(self.env.user.company_ids.ids)
        if company_id and company_id in allowed_ids:
            return company_id
        # A missing explicit scope is intentionally the current company only;
        # an invalid scope can never broaden the query to all allowed companies.
        return int(self.env.company.id)

    def _has_workspace_capability(self):
        return bool(
            self.env.user.has_group("smart_construction_core.group_sc_cap_finance_read")
            or self.env.user.has_group("smart_construction_core.group_sc_cap_finance_user")
            or self.env.user.has_group("smart_construction_core.group_sc_cap_finance_manager")
        )

    def _company_domain(self):
        return [("company_id", "=", self._active_company_id())]

    def _project_domain(self):
        raw = self.params.get("project_id") or self.context.get("current_project_id")
        try:
            project_id = int(raw or 0)
        except (TypeError, ValueError):
            project_id = 0
        return [("project_id", "=", project_id)] if project_id else []

    def _search(self, domain, *, limit=80):
        if not self.PaymentRequest.check_access_rights("read", raise_exception=False):
            return self.PaymentRequest.browse()
        return self.PaymentRequest.search(
            list(domain or []) + self._company_domain() + self._project_domain(),
            order="write_date desc, id desc",
            limit=limit,
        )

    def _allowed_actions(self, record):
        cache_key = int(record.id or 0)
        if cache_key in self._allowed_actions_cache:
            return list(self._allowed_actions_cache[cache_key])
        rows = []
        for spec in self._action_specs:
            try:
                action = self._action_handler._action_entry(
                    record, spec, include_handoff=False, executable_only=True,
                )
            except AccessError:
                # A protected prerequisite makes this action unavailable to the actor.
                continue
            if action and action.get("allowed") and action.get("actor_matches_required_role"):
                params = dict(action.get("execute_params") or {})
                button = dict(params.get("button") or {})
                button["source_action_key"] = "payment_%s" % action["key"]
                reason = (action.get("presentation") or {}).get("reason_input") or {}
                rows.append(
                    {
                        "key": str(action.get("key") or ""),
                        "label": str(action.get("label") or ""),
                        "intent": str(action.get("execute_intent") or ""),
                        "params": {**params, "button": button, "meta": self._record_target_context()},
                        "requires_reason": bool(action.get("requires_reason")),
                        "reason_label": reason.get("label", ""),
                        "reason_help": reason.get("help", ""),
                        "next_state": str(action.get("next_state_hint") or ""),
                        "presentation": dict(action.get("presentation") or {}),
                    }
                )
        self._allowed_actions_cache[cache_key] = list(rows)
        return list(rows)

    @staticmethod
    def _ref(value):
        if not value:
            return None
        return {"id": int(value.id), "label": str(value.display_name or "")}

    def _record_target_context(self):
        if self._record_target_context_cache is not None:
            return dict(self._record_target_context_cache)
        action = self.env.ref(self.ACTION_XMLID, raise_if_not_found=False)
        menu = self.env.ref(self.MENU_XMLID, raise_if_not_found=False)
        context = {
            "action_id": int(action.id) if action and action.exists() else 0,
            "menu_id": int(menu.id) if menu and menu.exists() else 0,
        }
        self._record_target_context_cache = dict(context)
        return context

    def _record_scene_key(self, action_context):
        if self._record_scene_key_cache is not None:
            return self._record_scene_key_cache
        action_id = action_context["action_id"]
        menu_id = action_context["menu_id"]
        self._record_scene_key_cache = ""
        if not action_id or not menu_id:
            return self._record_scene_key_cache

        authority = build_runtime_route_authority(self.env)
        admitted_entries = [
            row for row in iter_published_entries(authority)
            if row.get("allowed") is not False and row.get("allowed_operation") != "none"
        ]
        candidates = [
            row for row in admitted_entries
            if row.get("model") == self.MODEL
            and row.get("action_id") == action_id
            and row.get("menu_id") == menu_id
            and row.get("allowed_operation") == "read"
            and not (row.get("context_requirements") or {}).get("required_query")
            and "form" in (row.get("view_modes") or ())
            and row.get("scene_key")
            and row.get("route")
        ]
        if len(candidates) == 1:
            scene_key = candidates[0]["scene_key"]
            # The detail URL carries only the scene key and record id. It
            # cannot disambiguate another published use of the same scene.
            if sum(row.get("scene_key") == scene_key for row in admitted_entries) == 1:
                self._record_scene_key_cache = scene_key
        return self._record_scene_key_cache

    def detail_target(self, record):
        action_context = self._record_target_context()
        scene_key = self._record_scene_key(action_context)
        return {
            "kind": "record",
            "model": self.MODEL,
            "scene_key": scene_key,
            "record_id": int(record.id),
            "action_ref": self.ACTION_XMLID,
            "action_xmlid": self.ACTION_XMLID,
            "menu_xmlid": self.MENU_XMLID,
            **action_context,
            "route": f"{scene_route(scene_key)}?record_id={record.id}" if scene_key else "",
        }

    def _list_target(self):
        authority = build_runtime_route_authority(self.env)
        entries = [
            row
            for bucket in ("primary_actions", "role_home_actions", "contextual_actions")
            for row in authority.get(bucket) or []
            if isinstance(row, dict)
            and row.get("model") == self.MODEL
            and row.get("allowed_operation") == "read"
            and not (row.get("context_requirements") or {}).get("required_query")
            and row.get("route")
        ]
        if not entries:
            return None
        target = next((row for row in entries if row.get("action_xmlid") == self.ACTION_XMLID), entries[0])
        return {
            "key": "payment_request_list",
            "label": "付款申请",
            "detail": "查看授权范围内的付款申请",
            "route": target["route"],
        }

    def _presentation(self, *, include_quick_links):
        quick_link = self._list_target() if include_quick_links else None
        return {
            "description": "只展示当前账号和当前业务范围内可处理的事项。",
            "search_label": "查找工作事项",
            "search_placeholder": "输入业务编号或关键信息",
            "default_sort": "updated_desc",
            "sort_options": [
                {"key": "updated_desc", "label": "最近更新", "kind": "text_desc"},
                {"key": "amount_desc", "label": "金额从高到低", "kind": "number_desc"},
                {"key": "amount_asc", "label": "金额从低到高", "kind": "number_asc"},
            ],
            "quick_links": [quick_link] if quick_link else [],
        }

    def _item(self, record, *, section, actions=None, completed_event=None):
        currency = record.currency_id
        project = record.project_id
        company = record.company_id
        partner = record.partner_id
        create_uid = record.create_uid
        write_uid = record.write_uid
        amount = record.amount
        money = {
            "value": amount if amount is not None else None,
            "currency": str(currency.name or "") if currency else "",
            "currency_symbol": str(currency.symbol or "") if currency else "",
            "digits": int((currency.decimal_places if currency else 2) or 2),
        }
        # 业务字段：与付款申请业务属性相关
        business_facts = [
            {"key": "project", "label": "项目", "field_group": "business", "value": str(project.display_name or "") if project else "未关联"},
            {"key": "company", "label": "公司", "field_group": "business", "value": str(company.display_name or "") if company else "未关联"},
            {"key": "partner", "label": "往来方", "field_group": "business", "value": str(partner.display_name or "") if partner else "未填写"},
            {"key": "amount", "label": "金额", "field_group": "business", "display_role": "money", "money": money},
        ]
        # 审计字段：系统记录的创建/更新信息
        audit_facts = [
            {"key": "create_uid", "label": "创建人", "field_group": "audit", "value": str(create_uid.display_name or "") if create_uid else "未知"},
            {"key": "create_date", "label": "创建时间", "field_group": "audit", "display_role": "datetime", "value": str(record.create_date or "")},
            {"key": "write_uid", "label": "最后更新人", "field_group": "audit", "value": str(write_uid.display_name or "") if write_uid else "未知"},
            {"key": "write_date", "label": "最后更新时间", "field_group": "audit", "display_role": "datetime", "value": str(record.write_date or "")},
        ]
        facts = business_facts + audit_facts
        if record.state == "rejected":
            facts.insert(
                0,
                {
                    "key": "reject_reason",
                    "label": "驳回原因",
                    "field_group": "business",
                    "value": str(record.reject_reason or "未提供原因"),
                },
            )
        state_label = record._sc_approval_state_label() or self._state_labels.get(record.state) or record.state
        search_text = " ".join(
            filter(
                None,
                [
                    str(record.display_name or record.name or ""),
                    "付款申请",
                    str(state_label or ""),
                    *(str(row.get("value") or "") for row in facts),
                ],
            )
        )
        return {
            "key": "payment.request:%s" % record.id,
            "section": section,
            "business_type": "付款申请",
            "record": {"label": str(record.display_name or record.name or "付款申请")},
            "state": {
                "key": str(record.state or ""),
                "label": str(state_label or "未知状态"),
            },
            "project": self._ref(project),
            "company": self._ref(company),
            "partner": self._ref(partner),
            "amount": money,
            "create_uid": self._ref(create_uid),
            "create_date": str(record.create_date or ""),
            "write_uid": self._ref(write_uid),
            "write_date": str(record.write_date or ""),
            "facts": facts,
            "search_text": search_text,
            "sort_values": {
                "updated_desc": str(record.write_date or record.create_date or ""),
                "amount_desc": amount if amount is not None else 0,
                "amount_asc": amount if amount is not None else 0,
            },
            "actions": list(actions or []),
            "completed_event": dict(completed_event or {}),
            "target": self.detail_target(record),
            "source_authority": "payment.request + native action projection",
        }

    def _todo(self):
        rows = []
        candidates = self._search(
            [("type", "=", "pay"), ("state", "in", ["draft", "rejected", "submit", "approved"])]
        )
        for record in candidates:
            actions = self._allowed_actions(record)
            if actions:
                rows.append(self._item(record, section="todo", actions=actions))
        return rows

    def _initiated(self):
        records = self._search(
            [("type", "=", "pay"), ("create_uid", "=", self.env.user.id), ("state", "!=", "cancel")]
        )
        return [self._item(record, section="initiated", actions=self._allowed_actions(record)) for record in records]

    def _payment_requests_by_id(self, record_ids):
        unique_ids = list(dict.fromkeys(int(record_id or 0) for record_id in record_ids if int(record_id or 0) > 0))
        records = self.PaymentRequest.browse(unique_ids).exists()
        return {int(record.id): record for record in records}

    def _completed(self):
        Audit = self.env.get("sc.audit.log")
        if not Audit or not Audit.check_access_rights("read", raise_exception=False):
            return [], "AUDIT_READ_NOT_AVAILABLE"
        try:
            audits = Audit.search(
                [
                    ("model", "=", self.MODEL),
                    ("event_code", "in", list(self.COMPLETION_EVENTS)),
                    ("actor_uid", "=", self.env.user.id),
                    ("company_id", "=", self._active_company_id()),
                ],
                order="ts desc, id desc",
                limit=40,
            )
        except AccessError:
            return [], "AUDIT_READ_DENIED"
        latest_audits = []
        seen = set()
        for audit in audits:
            record_id = int(audit.res_id or 0)
            if record_id <= 0 or record_id in seen:
                continue
            seen.add(record_id)
            latest_audits.append(audit)
        records_by_id = self._payment_requests_by_id(audit.res_id for audit in latest_audits)
        rows = []
        for audit in latest_audits:
            record = records_by_id.get(int(audit.res_id or 0))
            if not record:
                continue
            try:
                record.check_access_rule("read")
            except AccessError:
                continue
            rows.append(
                self._item(
                    record,
                    section="completed",
                    actions=self._allowed_actions(record),
                    completed_event={
                        "code": str(audit.event_code or ""),
                        "label": str(audit.action or "已处理"),
                        "at": str(audit.ts or ""),
                    },
                )
            )
        return rows, ""

    def build(self):
        if not self._has_workspace_capability():
            sections = [
                {"key": "todo", "label": self.SECTION_LABELS["todo"], "count": 0, "items": []},
                {"key": "initiated", "label": self.SECTION_LABELS["initiated"], "count": 0, "items": []},
            ]
            return {
                "version": self.VERSION,
                "query_scope": {
                    "user_id": int(self.env.user.id),
                    "company_ids": [self._active_company_id()],
                    "project_id": int((self._project_domain()[0][2] if self._project_domain() else 0)),
                },
                "sections": sections,
                "counts": {row["key"]: 0 for row in sections},
                "total": 0,
                "completed_unavailable_reason": "FINANCE_CAPABILITY_NOT_AVAILABLE",
                "presentation": self._presentation(include_quick_links=False),
                "source_authority": "finance capability boundary + current-user ACL/rules",
            }
        todo = self._todo()
        initiated = self._initiated()
        completed, completed_unavailable_reason = self._completed()
        section_specs = [
            ("todo", self.SECTION_LABELS["todo"], todo),
            ("initiated", self.SECTION_LABELS["initiated"], initiated),
        ]
        if not completed_unavailable_reason:
            section_specs.append(("completed", self.SECTION_LABELS["completed"], completed))
        sections = [
            {"key": key, "label": label, "count": len(rows), "items": rows}
            for key, label, rows in section_specs
        ]
        return {
            "version": self.VERSION,
            "query_scope": {
                "user_id": int(self.env.user.id),
                "company_ids": [self._active_company_id()],
                "project_id": int((self._project_domain()[0][2] if self._project_domain() else 0)),
            },
            "sections": sections,
            "counts": {row["key"]: int(row["count"]) for row in sections},
            "total": sum(int(row["count"]) for row in sections),
            "completed_unavailable_reason": completed_unavailable_reason,
            "presentation": self._presentation(include_quick_links=True),
            "source_authority": "current-user ACL/rules + canonical payment action contract",
        }
