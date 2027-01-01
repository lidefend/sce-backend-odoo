# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from typing import Any, Dict, List

from odoo import fields
from odoo.exceptions import AccessError

from odoo.addons.smart_core.core.dictionary_scope_projection import (
    COMPANY_SCOPE,
    GLOBAL_BUCKET,
    authorized_company_references,
    deliverable_scope_domain,
    dictionary_payload_company_id,
    relation_company_reference,
    scope_disposition,
)

_logger = logging.getLogger(__name__)

def as_text(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("zh_CN", "en_US"):
            text = str(value.get(key) or "").strip()
            if text:
                return text
        return ""
    return str(value or "").strip()

def safe_search_read(
    env,
    model_name: str,
    domain: List[Any],
    fields: List[str],
    limit: int = 6,
    sudo: bool = False,
    order: str = "write_date desc, id desc",
) -> List[Dict[str, Any]]:
    if model_name not in env:
        return []
    model = env[model_name].sudo() if sudo else env[model_name]
    try:
        return model.search_read(domain, fields=fields, limit=limit, order=order)
    except AccessError:
        return []
    except Exception as exc:
        _logger.warning("[smart_core_extend_system_init] search_read failed model=%s error=%s", model_name, exc)
        return []

def model_has_field(env, model_name: str, field_name: str) -> bool:
    if model_name not in env:
        return False
    return field_name in env[model_name]._fields

def step_status_label(status: str) -> str:
    key = str(status or "").strip().lower()
    if key == "active":
        return "进行中"
    if key in {"done", "completed"}:
        return "已完成"
    if key in {"pending", "todo", "planned"}:
        return "待开始"
    return "后端未提供步骤状态标签"

def build_enterprise_enablement_contract(env, user) -> Dict[str, Any]:
    del user
    company = getattr(env, "company", None)
    company_id = int(getattr(company, "id", 0) or 0)
    company_name = str(getattr(company, "name", "") or "").strip()
    from odoo.addons.smart_construction_core.services.enterprise_initialization_diagnosis import (
        DOMAIN_CATALOG,
        READ_INTENT,
    )

    # The login payload carries only the light directory.  Domain status and
    # facts are read after the administrator opens one domain, never at login.
    steps = [{
        "key": row["key"],
        "domain_id": row["domain_id"],
        "label": row["label"],
        "load_mode": "on_demand",
        "read_intent": READ_INTENT,
        "next_hint": "打开领域后读取当前公司的权威配置事实。",
    } for row in DOMAIN_CATALOG]
    return {
        "mainline": {
            "version": "v2",
            "phase": "on_demand" if company_id else "bootstrap",
            "theme": "enterprise_enablement",
            "entry_root_xmlid": "",
            "current_company_id": company_id,
            "current_company_name": company_name,
            "primary_action": {},
            "steps": steps,
        }
    }

def build_task_action_rows(env, user) -> List[Dict[str, Any]]:
    task_fields = ["id", "name", "project_id", "date_deadline", "write_date"]
    if model_has_field(env, "project.task", "sc_state"):
        task_fields.append("sc_state")
    if model_has_field(env, "project.task", "kanban_state"):
        task_fields.append("kanban_state")
    user_domain: List[Any] = []
    if model_has_field(env, "project.task", "user_id"):
        task_fields.append("user_id")
        user_domain.append(("user_id", "=", user.id))
    if model_has_field(env, "project.task", "user_ids"):
        task_fields.append("user_ids")
        user_domain.append(("user_ids", "in", [user.id]))
    if len(user_domain) == 2:
        scoped_user_domain = ["|"] + user_domain
    else:
        scoped_user_domain = list(user_domain)
    rows = safe_search_read(
        env,
        "project.task",
        domain=[("sc_state", "in", ["draft", "ready", "in_progress"])] + scoped_user_domain,
        fields=task_fields,
        limit=6,
    ) if model_has_field(env, "project.task", "sc_state") else []
    if not rows:
        rows = safe_search_read(
            env,
            "project.task",
            domain=[("sc_state", "in", ["draft", "ready", "in_progress"])],
            fields=task_fields,
            limit=6,
        ) if model_has_field(env, "project.task", "sc_state") else []
    if not rows and model_has_field(env, "project.task", "kanban_state"):
        rows = safe_search_read(
            env,
            "project.task",
            domain=[("kanban_state", "in", ["normal", "blocked"])] + scoped_user_domain,
            fields=task_fields,
            limit=6,
        )
    if not rows and model_has_field(env, "project.task", "kanban_state"):
        rows = safe_search_read(
            env,
            "project.task",
            domain=[("kanban_state", "in", ["normal", "blocked"])],
            fields=task_fields,
            limit=6,
        )
    result: List[Dict[str, Any]] = []
    for row in rows:
        task_name = as_text(row.get("name")) or "待办任务"
        state = as_text(row.get("sc_state") or row.get("kanban_state"))
        status = "urgent" if state == "in_progress" else "normal"
        project_name = ""
        project_raw = row.get("project_id")
        if isinstance(project_raw, list) and len(project_raw) > 1:
            project_name = as_text(project_raw[1])
        result.append(
            {
                "id": f"task-{row.get('id')}",
                "title": task_name,
                "description": f"项目任务待处理：{project_name}" if project_name else "项目任务待处理",
                "status": status,
                "count": 1,
                "source_detail": "factual_record",
                "due_date": row.get("date_deadline"),
            }
        )
    return result

def build_payment_action_rows(env) -> List[Dict[str, Any]]:
    rows = safe_search_read(
        env,
        "payment.request",
        domain=[("state", "in", ["draft", "submit", "approve", "approved"])],
        fields=["id", "name", "project_id", "state", "amount", "date_request", "write_date"],
        limit=6,
    )
    result: List[Dict[str, Any]] = []
    for row in rows:
        req_name = as_text(row.get("name")) or "付款申请"
        amount = row.get("amount") or 0
        project_name = ""
        project_raw = row.get("project_id")
        if isinstance(project_raw, list) and len(project_raw) > 1:
            project_name = as_text(project_raw[1])
        result.append(
            {
                "id": f"payment-{row.get('id')}",
                "title": f"付款申请待审批 · {req_name}",
                "description": f"{project_name} 申请金额 {amount}" if project_name else f"申请金额 {amount}",
                "status": "urgent",
                "amount": amount,
                "count": 1,
                "source_detail": "factual_record",
                "deadline": row.get("date_request"),
            }
        )
    return result

def build_risk_action_rows(env) -> List[Dict[str, Any]]:
    actionable_rows = safe_search_read(
        env,
        "project.risk.action",
        domain=[("state", "in", ["open", "claimed", "escalated"])],
        fields=["id", "name", "state", "risk_level", "project_id", "write_date"],
        limit=6,
    )
    if actionable_rows:
        state_labels = dict(env["project.risk.action"].fields_get(
            ["state"], attributes=["selection"])["state"]["selection"])
        result: List[Dict[str, Any]] = []
        for row in actionable_rows:
            state = as_text(row.get("state")).lower()
            state_label = as_text(state_labels.get(state))
            if not state_label:
                raise ValueError("RISK_STATE_LABEL_MISSING")
            status = "urgent" if state in {"open", "escalated"} else "normal"
            title = as_text(row.get("name")) or "风险事项"
            project_name = ""
            project_raw = row.get("project_id")
            if isinstance(project_raw, list) and len(project_raw) > 1:
                project_name = as_text(project_raw[1])
            result.append(
                {
                    "id": f"risk-action-{row.get('id')}",
                    "title": f"风险处置 · {title}",
                    "description": f"{project_name} 风险状态：{state_label}" if project_name else f"风险状态：{state_label}",
                    "status": status,
                    "count": 1,
                    "risk_action_id": int(row.get("id") or 0),
                    # The card describes this factual risk, not a finance drilldown.
                    # The existing readonly record entry enforces the caller's ACL/rules.
                    "model": "project.risk.action",
                    "record_id": int(row.get("id") or 0),
                    "path": f"/r/project.risk.action/{int(row.get('id') or 0)}",
                    "source_detail": "factual_record",
                }
            )
        return result

    rows = safe_search_read(
        env,
        "project.risk",
        domain=[],
        fields=["id", "name", "health_state", "write_date"],
        limit=6,
    )
    if not rows:
        rows = safe_search_read(
            env,
            "project.project",
            domain=[("health_state", "in", ["risk", "warn"])],
            fields=["id", "name", "health_state", "write_date"],
            limit=6,
        )
    if not rows:
        task_fields = ["id", "name", "project_id", "date_deadline", "write_date"]
        if model_has_field(env, "project.task", "sc_state"):
            task_fields.append("sc_state")
        if model_has_field(env, "project.task", "kanban_state"):
            task_fields.append("kanban_state")
        overdue_rows = safe_search_read(
            env,
            "project.task",
            domain=[("date_deadline", "<", fields.Datetime.now())],
            fields=task_fields,
            limit=6,
        )
        result: List[Dict[str, Any]] = []
        for row in overdue_rows:
            task_name = as_text(row.get("name")) or "逾期任务"
            project_name = ""
            project_raw = row.get("project_id")
            if isinstance(project_raw, list) and len(project_raw) > 1:
                project_name = as_text(project_raw[1])
            result.append(
                {
                    "id": f"task-risk-{row.get('id')}",
                    "title": f"任务逾期风险 · {task_name}",
                    "description": f"{project_name} 存在逾期任务，请优先跟进。" if project_name else "存在逾期任务，请优先跟进。",
                    "status": "urgent",
                    "count": 1,
                    "model": "project.task",
                    "record_id": int(row.get("id") or 0),
                    "task_id": int(row.get("id") or 0),
                    "deadline": row.get("date_deadline"),
                    "source_detail": "factual_record",
                }
            )
        if result:
            return result
    result: List[Dict[str, Any]] = []
    for row in rows:
        health = as_text(row.get("health_state"))
        status = "urgent" if health == "risk" else "normal"
        title = as_text(row.get("name")) or "风险事项"
        result.append(
            {
                "id": f"risk-{row.get('id')}",
                "title": f"项目风险预警 · {title}",
                "description": "项目健康状态异常，请优先跟进。",
                "status": status,
                "count": 1,
                "project_id": int(row.get("id") or 0),
                "name": title,
                "source_detail": "factual_record",
            }
        )
    return result

def build_project_action_rows(env, user) -> List[Dict[str, Any]]:
    rows = safe_search_read(
        env,
        "project.project",
        domain=[("active", "=", True)],
        fields=["id", "name", "health_state", "lifecycle_state", "write_date", "user_id", "manager_id"],
        limit=6,
    )
    result: List[Dict[str, Any]] = []
    for row in rows:
        health = as_text(row.get("health_state"))
        lifecycle = as_text(row.get("lifecycle_state"))
        title = as_text(row.get("name")) or "项目事项"
        if health in {"risk", "warn"} or lifecycle in {"draft", "in_progress"}:
            status = "urgent" if health == "risk" else "normal"
            result.append(
                {
                    "id": f"project-{row.get('id')}",
                    "title": f"项目跟进 · {title}",
                    "description": "项目状态需要关注，请进入项目管理跟进。",
                    "status": status,
                    "count": 1,
                    "source_detail": "factual_record",
                }
            )
    return result

def selection_label(env, model_name: str, field_name: str, value: Any) -> str:
    key = as_text(value)
    if not key or model_name not in env or not model_has_field(env, model_name, field_name):
        return key
    field = env[model_name]._fields.get(field_name)
    selection = getattr(field, "selection", None)
    if not isinstance(selection, (list, tuple)):
        return key
    for item in selection:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and as_text(item[0]) == key:
            return as_text(item[1]) or key
    return key

def amount_display(env, amount: Any, currency_ref: Any) -> str:
    try:
        value = float(amount or 0)
    except (TypeError, ValueError):
        value = 0.0
    if not value:
        return ""
    symbol = ""
    if isinstance(currency_ref, (list, tuple)) and currency_ref and "res.currency" in env:
        try:
            currency = env["res.currency"].browse(int(currency_ref[0] or 0))
            symbol = as_text(getattr(currency, "symbol", ""))
        except (TypeError, ValueError):
            symbol = ""
    return f"{symbol}{value:,.2f}"

def build_home_object_rows(env) -> List[Dict[str, Any]]:
    """Return record-backed project, contract and payment rows for the home surface."""
    project_fields = ["id", "name", "write_date"]
    for field_name in ("health_state", "lifecycle_state"):
        if model_has_field(env, "project.project", field_name):
            project_fields.append(field_name)
    project_rows = safe_search_read(
        env,
        "project.project",
        domain=[("active", "=", True)],
        fields=project_fields,
        limit=4,
    )
    projects: List[Dict[str, Any]] = []
    for row in project_rows:
        record_id = int(row.get("id") or 0)
        name = as_text(row.get("name")) or "未命名项目"
        health = as_text(row.get("health_state"))
        lifecycle = as_text(row.get("lifecycle_state"))
        state = health or lifecycle
        state_label = selection_label(
            env,
            "project.project",
            "health_state" if health else "lifecycle_state",
            state,
        )
        projects.append(
            {
                "id": f"object-project-{record_id}",
                "key": f"project:{record_id}",
                "kind": "project",
                "kind_label": "项目",
                "title": name,
                "subtitle": selection_label(env, "project.project", "lifecycle_state", lifecycle),
                "state": state,
                "state_label": state_label,
                "amount": 0,
                "amount_display": "",
                "model": "project.project",
                "record_id": record_id,
                "route": f"/r/project.project/{record_id}",
                "reason": "",
                "authority": "smart_construction_core.home_objects.v1",
            }
        )

    contract_fields = ["id", "name", "subject", "type", "state", "amount_total", "project_id", "currency_id", "write_date"]
    contract_rows = safe_search_read(
        env,
        "construction.contract",
        domain=[("state", "!=", "cancel")],
        fields=[name for name in contract_fields if model_has_field(env, "construction.contract", name)],
        limit=4,
    )
    contracts: List[Dict[str, Any]] = []
    for row in contract_rows:
        record_id = int(row.get("id") or 0)
        project_name = ""
        project_raw = row.get("project_id")
        if isinstance(project_raw, (list, tuple)) and len(project_raw) > 1:
            project_name = as_text(project_raw[1])
        state = as_text(row.get("state"))
        contract_type = as_text(row.get("type"))
        contracts.append(
            {
                "id": f"object-contract-{record_id}",
                "key": f"contract:{record_id}",
                "kind": "contract",
                "kind_label": selection_label(env, "construction.contract", "type", contract_type) or "合同",
                "title": as_text(row.get("subject")) or as_text(row.get("name")) or "未命名合同",
                "subtitle": project_name,
                "state": state,
                "state_label": selection_label(env, "construction.contract", "state", state),
                "amount": float(row.get("amount_total") or 0),
                "amount_display": amount_display(env, row.get("amount_total"), row.get("currency_id")),
                "model": "construction.contract",
                "record_id": record_id,
                "route": f"/r/construction.contract/{record_id}",
                "reason": "",
                "authority": "smart_construction_core.home_objects.v1",
            }
        )

    payment_fields = ["id", "name", "project_id", "state", "amount", "currency_id", "date_request", "write_date"]
    payment_rows = safe_search_read(
        env,
        "payment.request",
        domain=[("state", "in", ["draft", "submit", "approve", "approved"])],
        fields=[name for name in payment_fields if model_has_field(env, "payment.request", name)],
        limit=4,
    )
    payments: List[Dict[str, Any]] = []
    for row in payment_rows:
        record_id = int(row.get("id") or 0)
        project_name = ""
        project_raw = row.get("project_id")
        if isinstance(project_raw, (list, tuple)) and len(project_raw) > 1:
            project_name = as_text(project_raw[1])
        state = as_text(row.get("state"))
        payments.append(
            {
                "id": f"object-payment-{record_id}",
                "key": f"payment:{record_id}",
                "kind": "payment",
                "kind_label": "资金",
                "title": as_text(row.get("name")) or "付款申请",
                "subtitle": project_name,
                "state": state,
                "state_label": selection_label(env, "payment.request", "state", state),
                "amount": float(row.get("amount") or 0),
                "amount_display": amount_display(env, row.get("amount"), row.get("currency_id")),
                "model": "payment.request",
                "record_id": record_id,
                "route": f"/r/payment.request/{record_id}",
                "reason": "",
                "authority": "smart_construction_core.home_objects.v1",
            }
        )

    rows = projects[:2] + contracts[:2] + payments[:2]
    if len(rows) < 6:
        for row in projects[2:] + contracts[2:] + payments[2:]:
            rows.append(row)
            if len(rows) >= 6:
                break
    return rows[:6]

def dictionary_fields(env) -> List[str]:
    fields_to_read = ["code", "name", "sequence"]
    for field_name in ("scope_type", "scope_ref", "company_id", "value_json"):
        if model_has_field(env, "sc.dictionary", field_name):
            fields_to_read.append(field_name)
    return fields_to_read

def build_role_entry_contract_rows(env) -> List[Dict[str, Any]]:
    authorized_companies, _authority = authorized_company_references(env)
    rows = safe_search_read(
        env,
        "sc.dictionary",
        domain=[
            ("type", "=", "role_entry"),
            ("active", "=", True),
        ] + deliverable_scope_domain(authorized_companies),
        fields=dictionary_fields(env),
        limit=200,
        sudo=True,
        order="sequence asc, id asc",
    )
    grouped: Dict[tuple, List[Dict[str, Any]]] = {}
    for row in rows:
        scope_type = as_text(row.get("scope_type")) or "global"
        scope_ref = as_text(row.get("scope_ref"))
        role_code, _reason = scope_disposition(
            scope_type,
            scope_ref,
            authorized_companies,
            relation_company_reference(row.get("company_id")),
        )
        if not role_code:
            continue

        value_json = row.get("value_json") if isinstance(row.get("value_json"), dict) else {}
        entry_key = (
            as_text(row.get("code"))
            or as_text(value_json.get("entry_key"))
            or as_text(row.get("name"))
        )
        if not entry_key:
            continue

        entry_type = as_text(value_json.get("entry_type")) or "menu"
        is_enabled = value_json.get("is_enabled")
        if isinstance(is_enabled, bool):
            enabled = is_enabled
        else:
            enabled = True
        sequence = int(row.get("sequence") or 10)

        company_id = dictionary_payload_company_id(row)
        group_company_id = 0 if role_code == GLOBAL_BUCKET else company_id
        grouped.setdefault((role_code, group_company_id), []).append(
            {
                "entry_key": entry_key,
                "entry_type": entry_type,
                "is_enabled": enabled,
                "sequence": sequence,
                "company_id": company_id or False,
            }
        )

    contract_rows: List[Dict[str, Any]] = []
    for (role_code, company_id), entries in grouped.items():
        sorted_entries = sorted(
            entries,
            key=lambda item: (
                int(item.get("sequence") or 10),
                str(item.get("entry_key") or ""),
            ),
        )
        contract_rows.append(
            {
                "role_code": role_code,
                "company_id": company_id or False,
                "entries": sorted_entries,
            }
        )

    return sorted(
        contract_rows,
        key=lambda item: (
            str(item.get("role_code") or ""),
            int(item.get("company_id") or 0),
        ),
    )

def build_home_block_contract_rows(env) -> List[Dict[str, Any]]:
    authorized_companies, _authority = authorized_company_references(env)
    current_company = relation_company_reference(
        getattr(getattr(env, "company", None), "id", None)
    )
    rows = safe_search_read(
        env,
        "sc.dictionary",
        domain=[
            ("type", "=", "home_block"),
            ("active", "=", True),
        ] + deliverable_scope_domain(
            authorized_companies,
            current_company_ref=current_company,
        ),
        fields=dictionary_fields(env),
        limit=200,
        sudo=True,
        order="sequence asc, id asc",
    )
    grouped: Dict[tuple, List[Dict[str, Any]]] = {}
    for row in rows:
        scope_type = as_text(row.get("scope_type")) or "global"
        scope_ref = as_text(row.get("scope_ref"))
        if scope_type == COMPANY_SCOPE and scope_ref != current_company:
            continue
        role_code, _reason = scope_disposition(
            scope_type,
            scope_ref,
            authorized_companies,
            relation_company_reference(row.get("company_id")),
        )
        if not role_code:
            continue

        value_json = row.get("value_json") if isinstance(row.get("value_json"), dict) else {}
        block_key = (
            as_text(row.get("code"))
            or as_text(value_json.get("block_key"))
            or as_text(row.get("name"))
        )
        if not block_key:
            continue

        is_enabled = value_json.get("is_enabled")
        if isinstance(is_enabled, bool):
            enabled = is_enabled
        else:
            enabled = True
        if not enabled:
            continue

        sequence = int(row.get("sequence") or 10)
        company_id = dictionary_payload_company_id(row)
        group_company_id = 0 if role_code == GLOBAL_BUCKET else company_id
        grouped.setdefault((role_code, group_company_id), []).append(
            {
                "block_key": block_key,
                "sequence": sequence,
                "company_id": company_id or False,
            }
        )

    contract_rows: List[Dict[str, Any]] = []
    for (role_code, company_id), blocks in grouped.items():
        sorted_blocks = sorted(
            blocks,
            key=lambda item: (
                int(item.get("sequence") or 10),
                str(item.get("block_key") or ""),
            ),
        )
        block_keys = []
        seen = set()
        for item in sorted_blocks:
            block_key = str(item.get("block_key") or "")
            if not block_key or block_key in seen:
                continue
            seen.add(block_key)
            block_keys.append(block_key)
        contract_rows.append({
            "role_code": role_code,
            "company_id": company_id or False,
            "blocks": block_keys,
        })

    return sorted(
        contract_rows,
        key=lambda item: (
            str(item.get("role_code") or ""),
            int(item.get("company_id") or 0),
        ),
    )

def apply_system_init_profile_overrides(data: dict) -> dict:
    ext_facts = data.get("ext_facts")
    if not isinstance(ext_facts, dict):
        ext_facts = {}
    workspace_keyword_overrides = ext_facts.get("workspace_keyword_overrides")
    if not isinstance(workspace_keyword_overrides, dict):
        workspace_keyword_overrides = {}
    business_action_scene_labels = dict(
        workspace_keyword_overrides.get("business_action_scene_labels")
        if isinstance(workspace_keyword_overrides.get("business_action_scene_labels"), dict)
        else {}
    )
    business_action_scene_labels.update(
        {
            "finance.payment_requests": "支付申请",
            "project.management": "项目管理",
            "projects.dashboard": "项目管理",
            "risk.center": "风险中心",
            "workspace.risk": "风险中心",
        }
    )
    token_labels = list(
        workspace_keyword_overrides.get("business_action_title_token_labels")
        if isinstance(workspace_keyword_overrides.get("business_action_title_token_labels"), list)
        else []
    )
    token_labels.extend(
        [
            {"token": "支付", "label": "支付申请"},
            {"token": "项目", "label": "项目管理"},
            {"token": "风险", "label": "风险中心"},
        ]
    )
    token_sets = dict(
        workspace_keyword_overrides.get("token_sets")
        if isinstance(workspace_keyword_overrides.get("token_sets"), dict)
        else {}
    )
    token_sets.update(
        {
            "build_urgent_capability_tokens": [
                "risk",
                "approval",
                "payment",
                "settlement",
                "风险",
                "审批",
                "支付",
                "结算",
            ],
            "build_risk_semantic_tokens": [
                "risk",
                "alert",
                "warning",
                "exception",
                "overdue",
                "blocked",
                "critical",
                "urgent",
                "payment",
                "cost",
                "contract",
                "delay",
                "风险",
                "预警",
                "异常",
                "逾期",
                "阻塞",
                "严重",
                "紧急",
                "支付",
                "成本",
                "合同",
                "延期",
            ],
        }
    )
    source_scene_routes = dict(
        workspace_keyword_overrides.get("source_scene_routes")
        if isinstance(workspace_keyword_overrides.get("source_scene_routes"), dict)
        else {}
    )
    source_scene_routes.update(
        {
            "cost": "workspace.cost",
            "boq": "workspace.cost",
            "成本": "workspace.cost",
            "payment": "workspace.home",
            "finance": "workspace.home",
            "支付": "workspace.home",
            "财务": "workspace.home",
            "project": "workspace.list",
            "项目": "workspace.list",
        }
    )
    workspace_keyword_overrides["business_action_scene_labels"] = business_action_scene_labels
    workspace_keyword_overrides["business_action_title_token_labels"] = token_labels
    workspace_keyword_overrides["token_sets"] = token_sets
    workspace_keyword_overrides["source_scene_routes"] = source_scene_routes
    workspace_keyword_overrides["extension_collection_keys"] = [
        "today_actions",
        "tasks",
        "project_actions",
        "task_items",
        "payment_requests",
        "risk_actions",
        "risk",
        "project_tasks",
    ]
    workspace_keyword_overrides["preferred_business_sources"] = [
        "today_actions",
        "tasks",
        "project_actions",
        "task_items",
        "payment_requests",
        "risk_actions",
        "risk",
        "project_tasks",
    ]
    ext_facts["workspace_keyword_overrides"] = workspace_keyword_overrides
    page_profile_overrides = ext_facts.get("page_profile_overrides")
    if not isinstance(page_profile_overrides, dict):
        page_profile_overrides = {}
    page_texts = page_profile_overrides.get("page_texts") if isinstance(page_profile_overrides.get("page_texts"), dict) else {}
    login_texts = dict(page_texts.get("login") if isinstance(page_texts.get("login"), dict) else {})
    login_texts.update(
        {
            "brand_name": "智能施工企业管理平台",
            "brand_subtitle": "工程项目全生命周期管理系统",
            "brand_slogan": "让项目透明 · 让合同可控 · 让资金协同 · 让风险可预警",
            "capability_project": "项目全过程管理",
            "capability_contract_cost": "合同成本联动",
            "capability_fund": "资金支付协同",
            "capability_risk": "风险预警驾驶舱",
            "value_line_1": "让项目透明",
            "value_line_2": "让合同可控",
            "value_line_3": "让资金协同",
            "value_line_4": "让风险可预警",
            "action_account_activation": "激活账号",
            "action_password_recovery": "忘记密码",
        }
    )
    home_texts = dict(page_texts.get("home") if isinstance(page_texts.get("home"), dict) else {})
    home_texts.update(
        {
            "hero_lead": "围绕项目经营、风险与审批，优先处理今天最关键事项。",
            "todo_label_approval": "审核付款申请",
            "todo_label_contract": "查看合同异常",
            "todo_keywords_approval": "付款,支付,approval,审批",
            "todo_keywords_contract": "合同,contract",
            "action_enter_approval": "审核付款申请",
            "action_enter_contract": "查看合同异常",
            "action_enter_keywords_approval": "payment,付款,支付,approval,审批",
            "action_enter_keywords_contract": "contract,合同",
        }
    )
    my_work_texts = dict(page_texts.get("my_work") if isinstance(page_texts.get("my_work"), dict) else {})
    my_work_texts.update(
        {
            "action_view_project": "查看项目",
            "model_label_project_task": "项目任务",
            "model_label_project_project": "项目主数据",
        }
    )
    action_texts = dict(page_texts.get("action") if isinstance(page_texts.get("action"), dict) else {})
    action_texts.update(
        {
            "intent_title_contract": "合同执行：优先识别付款与变更风险",
            "intent_summary_contract": "先看执行率与付款状态，再进入异常合同处理。",
            "intent_action_contract_todo": "处理合同待办",
            "empty_title_contract": "当前暂无合同记录",
            "empty_hint_contract": "可前往“我的工作”查看合同待办，或进入风险驾驶舱追踪履约风险。",
            "primary_action_contract": "处理合同待办",
            "intent_title_project": "项目视角：先判断是否可控",
            "intent_action_project_todo": "查看项目待办",
            "empty_title_project": "当前暂无项目记录",
            "empty_hint_project": "建议进入“我的工作”处理项目待办，或去风险驾驶舱查看全局状态。",
            "primary_action_project": "查看项目待办",
            "empty_reason_wbs": "当前尚未生成执行结构数据，可先在项目立项或工程结构中创建后再查看。",
            "intent_title_cost": "成本执行：先回答是否超支",
            "intent_summary_cost": "优先关注超支金额与超支项，再下钻到具体偏差来源。",
            "intent_action_cost_todo": "处理成本待办",
            "empty_title_cost": "当前暂无成本记录",
            "empty_hint_cost": "可前往“我的工作”处理成本待办，或进入风险驾驶舱继续巡检。",
            "primary_action_cost": "处理超支待办",
            "surface_kind_keywords_contract": "contract,合同",
            "surface_kind_keywords_cost": "cost,成本",
            "surface_kind_keywords_project": "project,项目",
            "columns_contract_bucket_amount": "amount_total,contract_amount,金额,合同额",
            "columns_contract_bucket_payment": "paid,payment,付款,支付",
            "columns_contract_bucket_identity": "title,name,合同",
            "columns_cost_bucket_overrun": "over,overrun,超支,偏差",
            "columns_cost_bucket_identity": "title,name,项目",
            "columns_project_bucket_identity": "title,name,项目",
            "columns_project_bucket_payment": "payment,付款",
            "columns_project_bucket_cost": "cost,成本",
        }
    )
    record_texts = dict(page_texts.get("record") if isinstance(page_texts.get("record"), dict) else {})
    record_texts.update(
        {
            "summary_status_stage": "项目执行阶段",
            "next_action_contract": "查看合同",
            "next_action_cost": "查看成本",
            "fallback_details_title": "项目详情",
            "project_pay_prefix": "付款比 ",
            "project_pay_unset": "付款比未配置",
        }
    )
    page_texts.update({"login": login_texts, "home": home_texts, "my_work": my_work_texts, "action": action_texts, "record": record_texts})
    page_profile_overrides["page_texts"] = page_texts
    ext_facts["page_profile_overrides"] = page_profile_overrides
    data["ext_facts"] = ext_facts
    return data
