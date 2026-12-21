# -*- coding: utf-8 -*-
from __future__ import annotations

import logging

from odoo import api, models
from odoo.addons.smart_construction_core.models.support import operating_metrics as opm
from odoo.tools.float_utils import float_compare

from odoo.addons.smart_construction_core.services.workflow_contract_profile_registry import (
    external_workflow_contract_profiles,
)
from odoo.addons.smart_construction_core.services.workflow_surface_classification import (
    PROFILE_SURFACE_KIND_BY_MODEL,
    PROFILE_SURFACE_KINDS,
)

_logger = logging.getLogger(__name__)


class ScWorkflowContractService(models.AbstractModel):
    _name = "sc.workflow.contract.service"
    _description = "施工业务表单状态与审批流统一投影服务"

    SOURCE_KIND = "sc_backend_workflow_contract"
    SOURCE_AUTHORITIES = (
        "odoo_model_state",
        "base_tier_validation",
        "sc.approval.policy",
        "business_model_methods",
    )
    SURFACE_KINDS = PROFILE_SURFACE_KINDS
    SURFACE_KIND_BY_MODEL = PROFILE_SURFACE_KIND_BY_MODEL

    PROFILE_BY_MODEL = {
        "payment.request": {
            "state_field": "state",
            "editable_phases": ["draft", "rejected"],
            "state_phase": {
                "draft": "draft",
                "submit": "under_review",
                "approve": "under_review",
                "approved": "approved",
                "rejected": "rejected",
                "done": "done",
                "cancel": "cancelled",
            },
            "state_actions": {
                "draft": ["submit", "cancel"],
                "submit": ["approve", "reject", "cancel"],
                "approve": ["approve", "reject", "cancel"],
                "approved": ["done", "cancel"],
                "rejected": ["submit", "cancel"],
            },
            "method_by_action": {
                "submit": "action_submit",
                "approve": "action_approval_decision",
                "reject": "action_approval_reject",
                "done": "action_done",
                "cancel": "action_cancel",
            },
            "action_inputs": {
                "reject": {
                    "required_params": ["reason"],
                    "requires_reason": True,
                    "presentation": {
                        "requires_reason": True,
                        "reason_input": {
                            "title": "驳回付款申请",
                            "label": "拒绝原因",
                            "help": "请说明拒绝原因，提交后会写入正式审批记录。",
                            "submit_label": "确认驳回",
                            "cancel_label": "取消",
                        },
                    },
                },
            },
        },
        "sc.expense.claim": {
            "submission_requirements": [{
                "kind": "relation_required",
                "field": "attachment_ids",
                "requiredWhen": {"field": "submission_attachment_policy", "equals": "required"},
                "pendingSource": "native_attachment",
                "reasonCode": "EXPENSE_ATTACHMENT_REQUIRED",
                "message": "当前业务分类要求上传附件后才能提交、批准或完成。",
            }],
            "state_field": "state",
            "state_phase": {
                "draft": "draft",
                "submit": "under_review",
                "approved": "approved",
                "done": "done",
                "legacy_confirmed": "legacy_confirmed",
                "cancel": "cancelled",
            },
            "state_actions": {
                "draft": ["submit", "cancel"],
                "submit": ["approve", "reject", "cancel"],
                "approved": ["complete", "cancel"],
            },
            "method_by_action": {
                "submit": "action_submit",
                "approve": "validate_tier",
                "reject": "reject_tier",
                "complete": "action_done",
                "cancel": "action_cancel",
            },
        },
        "construction.contract": {
            "state_field": "state",
            "state_phase": {
                "draft": "draft",
                "confirmed": "approved",
                "running": "effective",
                "closed": "done",
                "cancel": "cancelled",
            },
            "state_actions": {
                "draft": ["submit", "cancel"],
                "confirmed": ["activate", "complete", "cancel"],
                "running": ["complete", "cancel"],
                "cancel": ["reopen"],
            },
            "approval_actions": ["approve", "reject"],
            "method_by_action": {
                "submit": "action_confirm",
                "approve": "validate_tier",
                "reject": "reject_tier",
                "activate": "action_set_running",
                "complete": "action_close",
                "cancel": "action_cancel",
                "reopen": "action_reset_draft",
            },
        },
        "construction.contract.expense": {
            "state_field": "state",
            "state_phase": {
                "draft": "draft",
                "confirmed": "approved",
                "running": "effective",
                "closed": "done",
                "cancel": "cancelled",
            },
            "state_actions": {
                "draft": ["submit", "cancel"],
                "confirmed": ["activate", "complete", "cancel"],
                "running": ["complete", "cancel"],
                "cancel": ["reopen"],
            },
            "approval_actions": ["approve", "reject"],
            "method_by_action": {
                "submit": "action_confirm",
                "approve": "validate_tier",
                "reject": "reject_tier",
                "activate": "action_set_running",
                "complete": "action_close",
                "cancel": "action_cancel",
                "reopen": "action_reset_draft",
            },
        },
        "construction.contract.income": {
            "state_field": "state",
            "state_phase": {
                "draft": "draft",
                "confirmed": "approved",
                "running": "effective",
                "closed": "done",
                "cancel": "cancelled",
            },
            "state_actions": {
                "draft": ["submit", "cancel"],
                "confirmed": ["activate", "complete", "cancel"],
                "running": ["complete", "cancel"],
                "cancel": ["reopen"],
            },
            "approval_actions": ["approve", "reject"],
            "method_by_action": {
                "submit": "action_confirm",
                "approve": "validate_tier",
                "reject": "reject_tier",
                "activate": "action_set_running",
                "complete": "action_close",
                "cancel": "action_cancel",
                "reopen": "action_reset_draft",
            },
        },
        "project.project": {
            "state_field": "lifecycle_state",
            "state_phase": {"draft": "draft", "in_progress": "effective", "paused": "paused", "done": "done", "closing": "closing", "warranty": "warranty", "closed": "closed"},
            "field_editable_phases": ["effective", "paused", "done", "closing", "warranty", "closed"],
            "state_actions": {
                "draft": ["submit", "activate", "pause", "close"],
                "in_progress": ["pause", "complete", "advance_closing", "close"],
                "paused": ["resume", "close"],
                "done": ["advance_closing", "advance_warranty", "close"],
                "closing": ["advance_warranty", "close"],
                "warranty": ["close"], "closed": [],
            },
            "approval_actions": ["approve", "reject"],
            "action_domains": {
                "submit": [("sc_approval_state", "=", "draft"), ("validation_status", "not in", ["waiting", "pending", "validated"])],
                "activate": [("sc_approval_state", "=", "approved")],
            },
            "action_domain_denials": {
                "submit": {
                    "reasonCode": "PROJECT_SUBMISSION_NOT_AVAILABLE",
                    "message": "当前立项审批状态或审批结果不允许重复提交。",
                },
                "activate": {
                    "reasonCode": "PROJECT_NOT_APPROVED_FOR_START",
                    "message": "项目立项尚未审批通过，暂不能启动项目。",
                },
            },
            "method_by_action": {
                "submit": "action_sc_submit", "activate": "action_sc_start",
                "approve": "validate_tier", "reject": "reject_tier",
                "pause": "action_sc_pause", "resume": "action_sc_resume",
                "complete": "action_sc_mark_done", "advance_closing": "action_sc_begin_closing",
                "advance_warranty": "action_sc_start_warranty", "close": "action_sc_close",
            },
            "label_by_action": {"submit": "提交立项", "activate": "启动项目", "pause": "暂停项目", "resume": "恢复项目", "complete": "标记竣工", "advance_closing": "进入结算", "advance_warranty": "进入保修期", "close": "关闭项目"},
        },
    }

    ACTIONS = {
        "return_rental": {"label": "确认退还", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "confirm_settlement": {"label": "确认结算", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "accept_result": {"label": "验收通过", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "reject_result": {"label": "验收不通过", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "pause": {"label": "暂停执行", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "pause_execution", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "resume": {"label": "恢复执行", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "start_execution", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "advance_closing": {"label": "推进阶段", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "advance_phase", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "advance_warranty": {"label": "推进阶段", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "advance_phase", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "close": {"label": "关闭记录", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "close_record", "executor": "contract.action", "origin": "workflow.contract.service"}},

        "submit": {"label": "提交审批", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "submit", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "approve": {"label": "审批通过", "intent": "server.object", "kind": "approval", "action_semantics": {"kind": "business", "purpose": "approve", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "reject": {"label": "审批驳回", "intent": "server.object", "kind": "approval", "action_semantics": {"kind": "business", "purpose": "reject", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "activate": {"label": "开始执行", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "start_execution", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "complete": {"label": "完成", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "done": {"label": "完成", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "cancel": {"label": "取消", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "cancel_record", "executor": "contract.action", "origin": "workflow.contract.service"}},
        # A separate command from pre-execution cancellation: the model owns
        # reversing the posted ledger before entering the cancelled state.
        "reverse_payment": {"label": "撤销付款", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "cancel_record", "executor": "contract.action", "origin": "workflow.contract.service"}},
        # `reopen` 在本平台语义是「重置为草稿」（`cancel` -> `draft`）。分包登记
        # `已关闭` -> `已登记` 是另一个目标状态、另一个方法，所以用独立键，避免同一个
        # 键在 `已取消` 与 `已关闭` 两个状态上声明两个互斥的方法与标签。
        # 两者的 `purpose` 同为 `reopen`：它只声明“把记录恢复到可继续办理的状态”，
        # 具体目标状态仍由各自的 `method` / 动作规则承载。
        "reopen": {"label": "重置为草稿", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "reopen", "executor": "contract.action", "origin": "workflow.contract.service"}},
        "reactivate": {"label": "重新打开", "intent": "server.object", "kind": "transition", "action_semantics": {"kind": "business", "purpose": "reopen", "executor": "contract.action", "origin": "workflow.contract.service"}},
    }

    TERMINAL_PHASES = {"done", "cancelled", "legacy_confirmed"}
    STATUSBAR_BASE_STATES = (
        ("draft", "草稿"),
        ("submitted", "已提交"),
        ("under_review", "审批中"),
        ("approved", "已批准"),
        ("effective", "执行中"),
        ("done", "已完成"),
    )
    STATUSBAR_EXTRA_LABELS = {
        "cancelled": "已取消",
        "rejected": "已驳回",
        "legacy_confirmed": "历史确认",
        "closed": "已关闭",
        "paused": "停工",
        "closing": "结算中",
        "warranty": "保修期",
        "open": "处理中",
    }

    @api.model
    def source_authority_contract(self):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "runtime_carrier": self._name,
        }

    @api.model
    def supported_model_names(self):
        return sorted(self.profile_by_model())

    @api.model
    def is_model_supported(self, model_name):
        return str(model_name or "").strip() in self.profile_by_model()

    @api.model
    def _external_profile_by_model(self):
        """Profiles contributed by the module that owns the model.

        `smart_construction_core` owns the construction-industry projection.
        A model owned by a user/product module publishes its own profile
        through the P0 registry; the industry layer merges it instead of
        declaring rules for a model it does not own.
        """
        return external_workflow_contract_profiles()

    @api.model
    def _profile_is_executable(self, model_name, profile):
        if model_name not in self.env.registry:
            return False
        model = self.env[model_name]
        for method_name in (profile.get("method_by_action") or {}).values():
            # `hasattr` raises on a non-string name; treat that shape as
            # non-executable rather than letting the read fail behind a caller's
            # try/except.
            if method_name is None:
                continue
            if not isinstance(method_name, str):
                return False
            if method_name and not hasattr(model, method_name):
                return False
        return True

    @api.model
    def profile_by_model(self):
        def with_declared_surface_kind(model_name, profile):
            normalized = dict(profile)
            declared_kind = str(normalized.get("surface_kind") or "").strip()
            registry_kind = self.SURFACE_KIND_BY_MODEL.get(model_name)
            if declared_kind and registry_kind and declared_kind != registry_kind:
                raise ValueError(
                    "WORKFLOW_PROFILE_SURFACE_KIND_CONFLICT:%s:%s:%s"
                    % (model_name, declared_kind, registry_kind)
                )
            surface_kind = declared_kind or registry_kind
            if not surface_kind:
                raise ValueError("WORKFLOW_PROFILE_SURFACE_KIND_UNDECLARED:%s" % model_name)
            if surface_kind not in self.SURFACE_KINDS:
                raise ValueError(
                    "WORKFLOW_PROFILE_SURFACE_KIND_INVALID:%s:%s"
                    % (model_name, surface_kind)
                )
            normalized["surface_kind"] = surface_kind
            governance = dict(normalized.get("form_governance") or {})
            if surface_kind != "business_document":
                if governance.get("primary_action_purpose"):
                    raise ValueError(
                        "WORKFLOW_PROFILE_NON_DOCUMENT_HAS_PRIMARY_PURPOSE:%s"
                        % model_name
                    )
                return normalized
            method_by_action = normalized.get("method_by_action") or {}
            draft_states = {
                raw_state
                for raw_state, phase in (normalized.get("state_phase") or {}).items()
                if phase == "draft"
            }
            if "submit" not in method_by_action or not any(
                "submit" in (normalized.get("state_actions", {}).get(raw_state) or [])
                for raw_state in draft_states
            ):
                raise ValueError(
                    "WORKFLOW_PROFILE_BUSINESS_DOCUMENT_SUBMIT_UNDECLARED:%s"
                    % model_name
                )
            governance.setdefault("primary_action_purpose", "save_draft")
            normalized["form_governance"] = governance
            return normalized

        merged = {
            name: with_declared_surface_kind(name, profile)
            for name, profile in self.PROFILE_BY_MODEL.items()
        }
        for model_name, profile in self._external_profile_by_model().items():
            if model_name in merged:
                continue
            if not self._profile_is_executable(model_name, profile):
                _logger.warning(
                    "[workflow.contract] external profile for %s does not resolve in this registry; "
                    "its actions stay undeclared",
                    model_name,
                )
                continue
            merged[model_name] = with_declared_surface_kind(model_name, profile)
        return merged

    @api.model
    def profile_surface_kind(self, model_name):
        """Return the explicit runtime-surface classification for a profile."""
        profile = self.profile_by_model().get(str(model_name or "").strip())
        if not profile:
            raise ValueError("WORKFLOW_PROFILE_NOT_PUBLISHED:%s" % model_name)
        return profile["surface_kind"]

    @api.model
    def describe_model_actions(self, model_name):
        """Compatibility facade; P0 owns the canonical contract production."""
        return self.env["smart_core.workflow.contract"].describe_model_actions(model_name)

    @api.model
    def describe_record(self, record):
        """Compatibility facade; P0 owns the canonical contract production."""
        return self.env["smart_core.workflow.contract"].describe_record(record)

    @api.model
    def _declared_actions(self, profile):
        actions = []
        ordered_keys = list((profile.get("method_by_action") or {}).keys())
        for state_keys in (profile.get("state_actions") or {}).values():
            for key in state_keys:
                if key not in ordered_keys:
                    ordered_keys.append(key)
        for key in ordered_keys:
            semantics = (self.ACTIONS.get(key) or {}).get("action_semantics")
            spec = dict(self.ACTIONS.get(key) or {})
            method = (profile.get("method_by_action") or {}).get(key, spec.get("method"))
            if not semantics and not (spec.get("intent") and spec.get("kind")):
                continue
            action = {
                "key": key,
                "method": method,
                "intent": spec.get("intent") or "server.object",
                "kind": spec.get("kind") or "transition",
            }
            if semantics:
                action["action_semantics"] = dict(semantics)
            action.update(self._action_input_contract(profile, key))
            actions.append(action)
        return actions

    @api.model
    def _assert_workflow_contract_consistency(self, contract):
        return self.env["smart_core.workflow.contract"]._assert_workflow_contract_consistency(
            contract
        )

    @api.model
    def _action_input_contract(self, profile, key):
        raw = (profile.get("action_inputs") or {}).get(key) or {}
        required_params = [
            str(item or "").strip()
            for item in (raw.get("required_params") or [])
            if str(item or "").strip()
        ]
        presentation = dict(raw.get("presentation") or {})
        requires_reason = (
            raw.get("requires_reason") is True
            or presentation.get("requires_reason") is True
            or "reason" in required_params
        )
        if requires_reason and "reason" not in required_params:
            required_params.append("reason")
            presentation["requires_reason"] = True
        contract = {}
        if required_params:
            contract["required_params"] = required_params
        if requires_reason:
            contract["requires_reason"] = True
        if presentation:
            contract["presentation"] = presentation
        return contract

    @api.model
    def _statusbar_projection(self, record, state_field, raw_state):
        current = str(raw_state or "").strip()
        field_info = record.fields_get([state_field]).get(state_field) or {}
        selection = field_info.get("selection") or []
        states = [
            {"value": str(value), "label": str(label)}
            for value, label in selection
            if value not in (None, False, "")
        ]
        if current and current not in {row["value"] for row in states}:
            states.append({"value": current, "label": current})
        if not current and states:
            current = states[0]["value"]
        if not current:
            current = "unknown"
            states.append({"value": "unknown", "label": "未知"})
        return {
            "field": state_field,
            "current": current,
            "states": states,
            "readonly": True,
            "source": "workflowContract",
        }

    @api.model
    def _approval_phase(self, record, *, raw_state, business_phase):
        status = str(getattr(record, "validation_status", "") or "").strip()
        if status in ("waiting", "pending"):
            return status
        if status in ("validated", "approved"):
            return "approved"
        if status in ("rejected",):
            return "rejected"
        if business_phase in ("under_review",) and raw_state in ("submit", "approve"):
            return "pending"
        if business_phase in ("approved", "done", "legacy_confirmed"):
            return "approved"
        return "none"

    @api.model
    def _editability(self, profile, business_phase, approval_phase):
        # Execution-field exceptions apply only outside an active review.
        if approval_phase in ("waiting", "pending"):
            return "readonly"
        field_editable_phases = {
            str(value or "").strip()
            for value in (profile.get("field_editable_phases") or [])
            if str(value or "").strip()
        }
        if business_phase in field_editable_phases:
            return "editable"
        if business_phase in self.TERMINAL_PHASES:
            return "locked"
        editable_phases = {
            str(value or "").strip()
            for value in (profile.get("editable_phases") or ["draft"])
            if str(value or "").strip()
        }
        if business_phase in editable_phases and approval_phase not in ("waiting", "pending", "approved"):
            return "editable"
        if business_phase in ("under_review", "approved", "rejected") or approval_phase in ("waiting", "pending", "approved"):
            return "readonly"
        return "editable"

    @api.model
    def _available_actions(self, record, profile, raw_state, business_phase, approval_phase, evidence_gate):
        del business_phase
        keys = list(profile.get("state_actions", {}).get(raw_state, []))
        if approval_phase in ("waiting", "pending"):
            for key in profile.get("approval_actions", []):
                if key not in keys:
                    keys.append(key)
        if approval_phase in ("waiting", "pending") and "approve" in keys:
            if not bool(getattr(record, "can_review", False)):
                keys.remove("approve")
        if approval_phase in ("waiting", "pending") and "reject" in keys:
            if not bool(getattr(record, "can_review", False)):
                keys.remove("reject")
        method_by_action = profile.get("method_by_action", {})
        actions = []
        seen_keys = set()
        for key in keys:
            if key in seen_keys:
                continue
            seen_keys.add(key)
            action_authorizer = getattr(record, "_workflow_action_is_authorized", None)
            if action_authorizer and not action_authorizer(key):
                continue
            domain = (profile.get("action_domains") or {}).get(key)
            domain_blockers = []
            if domain:
                try:
                    domain_matches = bool(record.filtered_domain(domain))
                except Exception as exc:
                    raise ValueError("WORKFLOW_ACTION_DOMAIN_EVALUATION_FAILED:%s" % key) from exc
                if not domain_matches:
                    denial = (profile.get("action_domain_denials") or {}).get(key)
                    if not denial:
                        continue
                    domain_blockers.append(self._gate(
                        denial["reasonCode"],
                        denial["message"],
                        action_keys=[key],
                    ))
            spec = dict(self.ACTIONS.get(key) or {})
            if not spec:
                continue
            method = method_by_action.get(key, spec.get("method"))
            blockers = domain_blockers + [
                row for row in evidence_gate
                if row.get("blocking") and key in (row.get("actionKeys") or [])
            ]
            advisories = [row for row in evidence_gate if row.get("blocking") is False
                          and key in (row.get("actionKeys") or []) and row.get("message")]
            enabled = not blockers
            input_contract = self._action_input_contract(profile, key)
            presentation = dict(input_contract.pop("presentation", {}) or {})
            if advisories:
                presentation.update({
                    "requires_confirmation": True,
                    "warning_message": "\n".join(row["message"] for row in advisories),
                })
            actions.append(
                {
                    "key": key,
                    "label": profile.get("label_by_action", {}).get(key) or spec.get("label") or key,
                    "intent": spec.get("intent") or "server.object",
                    "kind": spec.get("kind") or "transition",
                    **({"action_semantics": dict(spec["action_semantics"])} if spec.get("action_semantics") else {}),
                    "method": method,
                    "enabled": enabled,
                    **input_contract,
                    **({"presentation": presentation} if presentation else {}),
                    "reason_code": blockers[0].get("reasonCode") if blockers else "OK",
                    "blocked_message": blockers[0].get("message") if blockers else "",
                    "target": {
                        "model": record._name,
                        "id": record.id,
                        "method": method,
                    },
                }
            )
        return actions

    @api.model
    def _evidence_gate(self, record):
        if record._name in {"payment.request", "project.project"}:
            profile = self.profile_by_model().get(record._name) or {}
            action_keys = set(profile.get("approval_actions") or [])
            for state_keys in (profile.get("state_actions") or {}).values():
                action_keys.update(state_keys)
            return list(record._workflow_business_blockers(action_keys))
        if record._name == "sc.expense.claim":
            return self._expense_claim_evidence_gate(record)
        if record._name == "payment.request":
            return self._payment_request_evidence_gate(record)
        if record._name in ("construction.contract", "construction.contract.expense", "construction.contract.income"):
            return self._construction_contract_evidence_gate(record)
        return []

    @api.model
    def _gate(self, reason_code, message, *, action_keys=None, blocking=True, severity="block"):
        return {
            "reasonCode": reason_code,
            "message": message,
            "actionKeys": list(action_keys or ["submit", "approve", "complete"]),
            "blocking": bool(blocking),
            "severity": severity,
        }

    @api.model
    def _expense_claim_evidence_gate(self, record):
        return [self._gate(code, message) for code, message in record._business_readiness_errors()]

    @api.model
    def _payment_request_evidence_gate(self, record):
        return list(record._workflow_business_blockers({"submit", "approve", "done"}))

    @api.model
    def _construction_contract_evidence_gate(self, record):
        gates = []
        if not record.project_id:
            gates.append(self._gate("CONTRACT_MISSING_PROJECT", "项目合同必须关联项目。"))
        if not record.partner_id:
            gates.append(self._gate("CONTRACT_MISSING_PARTNER", "项目合同必须选择合同方。"))
        if getattr(record, "validation_status", "") in ("waiting", "pending"):
            gates.append(
                self._gate(
                    "CONTRACT_APPROVAL_IN_PROGRESS",
                    "项目合同已经在统一审批流程中，请等待审批完成后再重复提交。",
                    action_keys=["submit"],
                )
            )
        if getattr(record, "state", "") in ("confirmed", "running") and not record.line_ids:
            gates.append(
                self._gate(
                    "CONTRACT_MISSING_LINES_FOR_CLOSE",
                    "无合同明细的合同不可关闭，请补充明细。",
                    action_keys=["complete"],
                )
            )
        if getattr(record, "is_locked", False):
            gates.append(
                self._gate(
                    "CONTRACT_LOCKED_BY_DOWNSTREAM_FACTS",
                    "合同已被付款申请/结算单引用，禁止取消或重置为草稿。",
                    action_keys=["cancel", "reopen"],
                )
            )
        return gates
