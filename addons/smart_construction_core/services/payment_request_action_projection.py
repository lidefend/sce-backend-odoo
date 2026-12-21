# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from uuid import uuid4

from odoo.exceptions import AccessError
from odoo.addons.smart_core.core.form_configuration_compiler import FormConfigurationError
from odoo.addons.smart_core.core.project_context import (
    project_scope_denied_response,
)
try:
    from odoo.addons.smart_core.core.project_context import record_in_business_scope
except ImportError:  # pragma: no cover - standalone boundary-test fallback
    from odoo.addons.smart_core.core.project_context import record_in_project_scope, selected_project_id_from_context

    def record_in_business_scope(env_model, record_id, params=None, context=None):
        return record_in_project_scope(env_model, record_id, selected_project_id_from_context(params, context))
from odoo.addons.smart_core.handlers.reason_codes import (
    REASON_BUSINESS_RULE_FAILED,
    REASON_MISSING_PARAMS,
    REASON_NOT_FOUND,
    REASON_OK,
    REASON_PERMISSION_DENIED,
    failure_meta_for_reason,
)
from odoo.addons.smart_construction_core.services.capability_registry import (
    role_code_for_group,
)

from odoo.addons.smart_construction_core.models.support.state_machine import ScStateMachine


class PaymentActionProjection:
    def __init__(self, env, *, payload=None, context=None, request=None):
        self.env = env
        self.context = dict(getattr(env, "context", {}) or {})
        self.context.update(context or {})
        self.params = payload or {}
        self.request = request

    @staticmethod
    def work_item_action_key(action_key):
        return f"payment_work_item_{action_key}" if action_key in {"approve", "reject"} else ""

    OPERATION_NAME = "payment_available_actions"
    DESCRIPTION = "Describe available payment request actions for current user"
    VERSION = "1.0.0"
    ETAG_ENABLED = False

    _ACTION_SPECS = [
        {
            "key": "submit",
            "action_semantics": {"kind": "business", "purpose": "submit", "executor": "contract.action", "origin": "payment_available_actions"},
            "label": "提交审批",
            "intent": "execute_button",
            "method": "action_submit",
            "transition_target": "submit",
            "delivery_priority": 10,
            "presentation": {"tier": "primary", "semantic": "default"},
        },
        {
            "key": "approve",
            "action_semantics": {"kind": "business", "purpose": "approve", "executor": "contract.action", "origin": "payment_available_actions"},
            "label": "审批",
            "intent": "execute_button",
            "method": "action_approval_decision",
            # A live review is a state from which the decision can also reject.
            # Approval alone would match completed payments with a reversal path.
            "transition_target": "rejected",
            "delivery_priority": 20,
            "presentation": {"tier": "primary", "semantic": "default"},
        },
        {
            "key": "reject",
            "action_semantics": {"kind": "business", "purpose": "reject", "executor": "contract.action", "origin": "payment_available_actions"},
            "label": "驳回",
            "intent": "execute_button",
            "method": "action_approval_reject",
            "transition_target": "rejected",
            "required_params": ["reason"],
            "delivery_priority": 30,
            "presentation": {
                "tier": "secondary",
                "semantic": "destructive",
                "reason_input": {
                    "title": "驳回付款申请",
                    "label": "拒绝原因",
                    "help": "请说明拒绝原因，提交后会写入正式审批记录。",
                    "submit_label": "确认驳回",
                    "cancel_label": "取消",
                },
            },
        },
        {
            "key": "done",
            "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "payment_available_actions"},
            "label": "完成",
            "intent": "execute_button",
            "method": "action_done",
            "transition_target": "done",
            "delivery_priority": 40,
            "presentation": {"tier": "primary", "semantic": "default"},
        },
    ]
    _EXECUTE_INTENT = "execute_button"
    _NEXT_STATE_HINT = {
        "reject": "rejected",
        "done": "done",
    }

    SOURCE_AUTHORITY = {
        "kind": "payment_request_action_availability_projection",
        "authorities": [
            "payment.request",
            "tier.review",
            "res.groups",
            "ir.model.access",
            "ir.rule",
            "odoo.orm",
        ],
        "projection_only": True,
        "runtime_carrier": "payment_request_available_actions_contract",
    }
    _SUBMIT_GROUP_XMLID = "smart_construction_core.group_sc_cap_finance_user"
    _DONE_GROUP_XMLID = "smart_construction_core.group_sc_cap_finance_manager"

    def _pending_reviewer_group(self, record):
        """First waiting/pending tier.review reviewer group, or an empty group."""
        reviews = record.review_ids.filtered(
            lambda review: review.status in ("waiting", "pending")
        )
        if reviews and hasattr(reviews, "sorted"):
            reviews = reviews.sorted(lambda review: (review.sequence, review.id))
        for review in reviews:
            group = review.reviewer_group_id
            if group:
                return group
        return self.env["res.groups"].browse()

    def _fallback_approver_group(self, record):
        """Declared first active approval step group, then the manager group."""
        Policy = self.env["sc.approval.policy"]
        policy = Policy.sudo().get_active_policy(
            "payment.request", company=getattr(record, "company_id", False) or self.env.company
        )
        if not policy:
            return self.env["res.groups"].browse()
        steps = policy.step_ids.filtered("active")
        if steps and hasattr(steps, "sorted"):
            steps = steps.sorted(lambda step: (step.sequence, step.id))
        for step in steps:
            if step.approve_group_id:
                return step.approve_group_id
        if policy.manager_group_id:
            return policy.manager_group_id
        return self.env["res.groups"].browse()

    def _role_fact_for_action(self, record, action_key):
        """Role handoff facts from tier.review + the declared org-scope table.

        No static role copy. Approve/reject scope is the pending tier.review
        reviewer group mapped through ``sc.approval.policy`` org-scope labels;
        submit/done use their declared authorization groups with the matching
        org-scope label. The group remains the authorization gate; these fields
        are handoff hints only.
        """
        key = str(action_key or "").strip()
        Policy = self.env["sc.approval.policy"]
        if key in {"approve", "reject"}:
            group = self._pending_reviewer_group(record)
            if not group:
                group = self._fallback_approver_group(record)
            scope_key = Policy._approval_scope_for_group(group) if group else ""
            xmlid = group.get_external_id().get(group.id) if group else ""
            label = Policy.APPROVAL_SCOPE_LABELS.get(scope_key, "") if scope_key else ""
            if key == "approve":
                hint = ("请由%s执行审批决策。" % label) if label else ""
            else:
                hint = ("请由%s执行驳回并填写原因。" % label) if label else ""
            return {
                "required_group_xmlid": str(xmlid or ""),
                "required_role_label": str(label or ""),
                "handoff_hint": hint,
            }
        if key == "submit":
            label = Policy.APPROVAL_SCOPE_LABELS.get("finance_user", "")
            return {
                "required_group_xmlid": self._SUBMIT_GROUP_XMLID,
                "required_role_label": str(label or ""),
                "handoff_hint": ("请由%s提交申请后进入审批链路。" % label) if label else "",
            }
        if key == "done":
            label = Policy.APPROVAL_SCOPE_LABELS.get("finance_manager", "")
            return {
                "required_group_xmlid": self._DONE_GROUP_XMLID,
                "required_role_label": str(label or ""),
                "handoff_hint": ("审批完成后由%s确认办结。" % label) if label else "",
            }
        return {
            "required_group_xmlid": "",
            "required_role_label": "",
            "handoff_hint": "",
        }
    def _actor_has_capability(self, group_xmlid: str) -> bool:
        xmlid = str(group_xmlid or "").strip()
        if not xmlid:
            return False
        try:
            # Odoo's authority includes transitive implied groups.  Directly
            # enumerating groups_id can lose that capability inheritance and
            # must not be used as an authorization verdict.
            return bool(self.env.user.has_group(xmlid))
        except Exception:
            return False

    def _authorization_for_action(self, record, action_key: str) -> bool:
        """Project the model's capability verdict; role hints are never authority."""
        key = str(action_key or "").strip()
        if key == "submit":
            return bool(getattr(record, '_has_submit_access', lambda: True)())
        if key in {"approve", "reject"}:
            if str(getattr(record, "validation_status", "") or "") in ("waiting", "pending"):
                return bool(getattr(record, "can_review", False))
            finance_allowed = bool(
                getattr(record, "_has_finance_approve_access", lambda: False)()
            )
            return finance_allowed
        if key == "done":
            return bool(
                self.env.user.has_group(
                    "smart_construction_core.group_sc_cap_finance_manager"
                )
            )
        return False

    def _reason_from_exception(self, exc: Exception) -> str:
        match = re.search(r"\[SC_GUARD:([A-Z0-9_]+)\]", str(exc or ""))
        if match:
            return str(match.group(1) or "").strip().upper() or REASON_BUSINESS_RULE_FAILED
        return REASON_BUSINESS_RULE_FAILED

    def _evaluate_prerequisites(
        self,
        record,
        action_key: str,
        *,
        advisories: list[dict] | None = None,
    ) -> tuple[bool, str]:
        key = str(action_key or "").strip()
        if key == "submit":
            from ..services.baseline_readiness import submission_checks
            checks = submission_checks(record, advisories=advisories)
            blocking = [item for item in checks if item["status"] == "blocked"]
            self._submission_readiness_block = blocking[0] if blocking else None
            return (False, blocking[0]["reason_code"]) if blocking else (True, REASON_OK)
        if key == "approve":
            validation_status = str(record.validation_status or "").strip()
            if not record.review_ids or validation_status not in ("waiting", "pending", "validated"):
                return False, REASON_BUSINESS_RULE_FAILED
            resolved_advisories = (
                advisories
                if advisories is not None
                else record._collect_payment_advisories("approve")
                if hasattr(record, "_collect_payment_advisories")
                else []
            )
            blocking = [item for item in resolved_advisories if item.get("force_block_enabled")]
            if blocking:
                return False, str(blocking[0].get("reason_code") or REASON_BUSINESS_RULE_FAILED)
            return True, REASON_OK
        if key == "reject":
            if not record.review_ids or record.validation_status not in ("waiting", "pending"):
                return False, REASON_BUSINESS_RULE_FAILED
            return True, REASON_OK
        if key == "done":
            if str(record.type or "") == "pay":
                return False, "PAYMENT_EXECUTION_REQUIRED"
            if str(record.validation_status or "") != "validated":
                return False, REASON_BUSINESS_RULE_FAILED
            if str(record.state or "") != "approved":
                return False, REASON_BUSINESS_RULE_FAILED
            resolved_advisories = (
                advisories
                if advisories is not None
                else record._collect_payment_advisories("done")
                if hasattr(record, "_collect_payment_advisories")
                else []
            )
            blocking = [item for item in resolved_advisories if item.get("force_block_enabled")]
            if blocking:
                return False, str(blocking[0].get("reason_code") or REASON_BUSINESS_RULE_FAILED)
            return True, REASON_OK
        return False, REASON_BUSINESS_RULE_FAILED

    def _advisories_for_action(self, record, action_key: str) -> list[dict]:
        key = str(action_key or "").strip()
        if key not in {"submit", "approve", "done"} or not hasattr(record, "_collect_payment_advisories"):
            return []
        evaluation_cache = getattr(self, "_advisory_evaluation_cache", None)
        if not isinstance(evaluation_cache, dict):
            evaluation_cache = {}
            self._advisory_evaluation_cache = evaluation_cache
        from ..services.baseline_readiness import payment_advisories
        return payment_advisories(record, key, evaluation_cache=evaluation_cache)

    def _trace_id(self) -> str:
        if isinstance(self.context, dict):
            value = str(self.context.get("trace_id") or "").strip()
            if value:
                return value
        return f"pay_req_actions_{uuid4().hex[:12]}"

    def _error(self, *, reason_code: str, message: str, trace_id: str, code: int):
        return {
            "ok": False,
            "data": {
                "success": False,
                "reason_code": reason_code,
                "message": str(message or ""),
            },
            "error": {
                "code": reason_code,
                "reason_code": reason_code,
                "message": str(message or ""),
                **failure_meta_for_reason(reason_code),
            },
            "code": int(code),
            "meta": {"intent": self.OPERATION_NAME, "trace_id": trace_id, "source_authority": self.SOURCE_AUTHORITY},
        }

    def _next_state_hint(self, record, action_key):
        if action_key == "submit":
            company = getattr(record, "company_id", None) or self.env.company
            # Policy lookup is platform configuration, not business record data.
            # The contract projection must not fail for a business user who has
            # no ACL on the approval-policy table but may legitimately act here.
            return (
                self.env["sc.approval.policy"]
                .sudo()
                .next_state_after_submit(
                    "payment.request", "submit", "approved", company=company,
                )
            )
        if action_key == "approve":
            # A pending multi-tier decision does not promise full approval.
            return "approved" if record.review_ids and record.validation_status == "validated" else ""
        return self._NEXT_STATE_HINT.get(action_key, "")

    def _action_entry(
        self, record, spec: dict, *, include_handoff: bool = True, executable_only: bool = False,
    ) -> dict | None:
        state = str(record.state or "")
        action_key = str(spec.get("key") or "")
        method_name = str(spec.get("method") or "")
        fn = getattr(record, method_name, None)
        method_ok = callable(fn)
        allowed_states = sorted(
            source for source, targets in ScStateMachine.transitions("payment.request").items()
            if spec["transition_target"] in targets
        )
        state_ok = state in allowed_states
        authorization_allowed = self._authorization_for_action(record, action_key)
        if executable_only and not (method_ok and state_ok and authorization_allowed):
            return None

        advisories = []
        precheck_ok = False
        precheck_reason = REASON_BUSINESS_RULE_FAILED
        if method_ok and state_ok and authorization_allowed:
            try:
                advisories = self._advisories_for_action(record, action_key)
                precheck_ok, precheck_reason = self._evaluate_prerequisites(
                    record,
                    action_key,
                    advisories=advisories,
                )
            except AccessError:
                # Protected business fields must not turn an unavailable action
                # into a 500 or leak prerequisite details to an unauthorized actor.
                authorization_allowed = False
                advisories = []
                precheck_ok = False
                precheck_reason = REASON_PERMISSION_DENIED
        business_available = bool(
            method_ok and state_ok and (precheck_ok or not authorization_allowed)
        )
        allowed = bool(business_available and authorization_allowed)
        if executable_only and not allowed:
            return None
        if allowed:
            reason_code = REASON_OK
        elif business_available and not authorization_allowed:
            reason_code = REASON_PERMISSION_DENIED
        elif not method_ok or not state_ok:
            reason_code = REASON_BUSINESS_RULE_FAILED
        else:
            reason_code = precheck_reason or REASON_BUSINESS_RULE_FAILED
        reason_meta = failure_meta_for_reason(reason_code)
        blocked_message = ""
        suggested_action = ""
        warning_message = ""
        advisory_reason_codes = [
            str(item.get("reason_code") or "").strip()
            for item in advisories
            if str(item.get("reason_code") or "").strip()
        ]
        if allowed and advisories:
            warning_message = "\n".join(
                str(item.get("message") or item.get("reason_code") or "").strip()
                for item in advisories
                if str(item.get("message") or item.get("reason_code") or "").strip()
            )
            suggested_action = str(advisories[0].get("suggested_action") or "")
        if not allowed:
            blocked_message = str(reason_meta.get("message") or reason_code)
            suggested_action = str(reason_meta.get("suggested_action") or "")
            block = getattr(self, "_submission_readiness_block", None)
            if action_key == "submit" and method_ok and state_ok and block and authorization_allowed:
                blocked_message = block["message"]
                suggested_action = block["next_step"]
        execute_payload = {"model": "payment.request", "res_id": int(record.id or 0),
                           "button": {"name": method_name, "type": "object"}}
        required_params = list(spec.get("required_params") or [])
        handoff = {}
        if include_handoff:
            role_fact = self._role_fact_for_action(record, action_key)
            required_group_xmlid = str(role_fact.get("required_group_xmlid") or "")
            handoff = {
                "required_role_key": role_code_for_group(required_group_xmlid, env=self.env),
                "required_role_label": str(role_fact.get("required_role_label") or ""),
                "required_group_xmlid": required_group_xmlid,
                "handoff_hint": str(role_fact.get("handoff_hint") or ""),
                "handoff_required": bool(business_available and not authorization_allowed),
            }
        label = str(spec.get("label") or "")
        if action_key == "submit" and state == "rejected":
            label = "重新提交审批"
        return {
            "key": action_key,
            "label": label,
            "intent": str(spec.get("intent") or ""),
            **({"action_semantics": dict(spec["action_semantics"])} if spec.get("action_semantics") else {}),
            "method": method_name,
            "required_params": required_params,
            "allowed": allowed,
            "business_available": business_available,
            "authorization_allowed": authorization_allowed,
            "entitlement_evaluated": True,
            "reason_code": reason_code,
            "state_required": allowed_states,
            "current_state": state,
            "next_state_hint": self._next_state_hint(record, action_key),
            "allowed_by_state": bool(state_ok),
            "allowed_by_method": bool(method_ok),
            "allowed_by_precheck": bool(precheck_ok),
            "execute_intent": self._EXECUTE_INTENT,
            "execute_params": execute_payload,
            "idempotency_required": False,
            "requires_reason": "reason" in required_params,
            "blocked_message": blocked_message,
            "warning_message": warning_message,
            "advisory_warnings": advisories,
            "advisory_reason_codes": advisory_reason_codes,
            "force_block_available": bool(advisories),
            "suggested_action": suggested_action,
            **handoff,
            "actor_matches_required_role": authorization_allowed,
            "delivery_priority": int(spec.get("delivery_priority") or 100),
            "presentation": {
                **dict(spec.get("presentation") or {}),
                "requires_confirmation": bool(warning_message),
                "requires_reason": "reason" in required_params,
            },
        }

    def handle(self, payload=None, ctx=None):
        params = payload or self.params or {}
        if isinstance(params, dict) and isinstance(params.get("params"), dict):
            params = params.get("params") or {}

        trace_id = self._trace_id()
        raw_id = params.get("id") or params.get("payment_request_id") or params.get("res_id")
        try:
            payment_request_id = int(raw_id)
        except Exception:
            payment_request_id = 0
        if payment_request_id <= 0:
            return self._error(
                reason_code=REASON_MISSING_PARAMS,
                message="missing id/payment_request_id",
                trace_id=trace_id,
                code=400,
            )

        PaymentRequest = self.env["payment.request"]
        if not PaymentRequest.check_access_rights("read", raise_exception=False):
            return self._error(
                reason_code=REASON_PERMISSION_DENIED,
                message="permission denied",
                trace_id=trace_id,
                code=403,
            )
        record = PaymentRequest.browse(payment_request_id).exists()
        if not record:
            return self._error(
                reason_code=REASON_NOT_FOUND,
                message="payment request not found",
                trace_id=trace_id,
                code=404,
            )
        try:
            record.check_access_rule("read")
        except AccessError:
            return self._error(
                reason_code=REASON_PERMISSION_DENIED,
                message="permission denied",
                trace_id=trace_id,
                code=403,
            )
        in_scope, scope_meta = record_in_business_scope(
            PaymentRequest,
            payment_request_id,
            params,
            self.context if isinstance(self.context, dict) else {},
        )
        if not in_scope:
            return project_scope_denied_response(scope_meta)

        actions = [self._action_entry(record, spec) for spec in self._ACTION_SPECS]
        primary_action_key = ""
        for item in actions:
            if bool(item.get("allowed")):
                primary_action_key = str(item.get("key") or "")
                break
        return {
            "ok": True,
            "data": {
                "success": True,
                "reason_code": REASON_OK,
                "payment_request": {
                    "id": int(record.id),
                    "name": str(record.name or ""),
                    "state": str(record.state or ""),
                    "type": str(record.type or ""),
                },
                "actions": actions,
                "primary_action_key": primary_action_key,
            },
            "meta": {"intent": self.OPERATION_NAME, "trace_id": trace_id, "source_authority": self.SOURCE_AUTHORITY},
        }
