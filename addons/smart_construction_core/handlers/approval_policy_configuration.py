# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import math
import re
from typing import Any

from odoo.exceptions import AccessError, ValidationError

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.utils.backend_contract_boundaries import (
    APPROVAL_POLICY_INTENTS,
    APPROVAL_POLICY_RUNTIME_SOURCE,
    APPROVAL_POLICY_SOURCE_TENANT_LOWCODING,
)


_logger = logging.getLogger(__name__)


BUSINESS_CONFIG_GROUPS = [
    "smart_core.group_smart_core_business_config_admin",
    "smart_core.group_smart_core_admin",
    "smart_construction_core.group_sc_cap_business_config_admin",
]

def _to_text(value: Any) -> str:
    return str(value or "").strip()


def _to_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


def _ref_id(value: Any) -> int:
    return _to_int(getattr(value, "id", value))


def _bool_param(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _float_or_false(value: Any):
    text = _to_text(value)
    if not text:
        return False
    try:
        parsed = float(text)
    except Exception:
        raise ValidationError("审批金额条件无效。")
    if not math.isfinite(parsed):
        raise ValidationError("审批金额条件必须是有限数值。")
    if parsed < 0:
        raise ValidationError("审批金额条件不能小于 0。")
    return parsed


def _iter_records(records):
    if not records:
        return []
    try:
        return list(records)
    except TypeError:
        return [records]


class ApprovalPolicyConfigGetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = APPROVAL_POLICY_INTENTS["config_get"]
    DESCRIPTION = "读取当前业务审批启用配置"
    VERSION = "1.0.0"
    ACL_MODE = "explicit_check"
    REQUIRED_GROUPS = BUSINESS_CONFIG_GROUPS
    SOURCE_KIND = "sc_approval_policy_low_code_projection"
    SOURCE_AUTHORITIES = ("sc.approval.policy", "res.groups", "base_tier_validation")
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
            "boundary": "industry_policy_runtime",
            "lowcode_boundary": "approval_policy",
            "policy_source": APPROVAL_POLICY_RUNTIME_SOURCE,
            "lowcode_source": APPROVAL_POLICY_SOURCE_TENANT_LOWCODING,
        }

    def _ensure_access(self):
        user = self.env.user
        if _to_int(getattr(user, "id", 0)) == 1:
            return
        if not any(user.has_group(xmlid) for xmlid in BUSINESS_CONFIG_GROUPS):
            raise AccessError("只有业务配置管理员或平台管理员可以配置审批规则。")
        if self.env.company.id not in user._sc_data_company_ids():
            raise AccessError("当前公司不在可配置的业务范围内。")

    def _policy_model(self):
        if "sc.approval.policy" not in self.env:
            raise ValidationError("当前行业模块未安装审批规则能力。")
        return self.env["sc.approval.policy"].sudo()

    def _selection_options(self, Policy, field_name: str) -> list[dict]:
        try:
            meta = Policy.fields_get([field_name]).get(field_name, {})
            selection = meta.get("selection") or []
        except Exception:
            selection = []
        return [{"value": _to_text(key), "label": _to_text(label or key)} for key, label in selection if _to_text(key)]

    def _scope_options(self, Policy) -> list[dict]:
        if hasattr(Policy, "_selection_approval_scope"):
            try:
                selection = Policy._selection_approval_scope()
            except Exception:
                selection = []
        else:
            selection = []
        return [{"value": _to_text(key), "label": _to_text(label or key)} for key, label in selection if _to_text(key)]

    def _diagnose_configuration(
        self,
        Policy,
        model: str,
        policy,
        *,
        proposed_steps=None,
        approval_required=None,
        mode=None,
    ):
        try:
            Diagnostic = self.env["sc.approval.configuration.diagnostic"]
        except KeyError:
            return None
        return Diagnostic.diagnose(
            policy,
            model=model,
            company=self.env.company,
            proposed_steps=proposed_steps,
            approval_required=approval_required,
            mode=mode,
        )

    def _policy_step_payload(self, policy) -> list[dict]:
        return [{
            "id": _ref_id(step),
            "name": _to_text(getattr(step, "name", "")),
            "approval_scope_key": _to_text(
                getattr(step, "approval_scope_key", "")
            ),
            "active": bool(getattr(step, "active", True)),
            "amount_min": getattr(step, "amount_min", False) or False,
            "amount_max": getattr(step, "amount_max", False) or False,
            "sequence": _to_int(getattr(step, "sequence", 0)),
        } for step in self._sorted_steps(policy)]

    def _model_label(self, Policy, model: str) -> str:
        for row in self._selection_options(Policy, "target_model"):
            if row["value"] == model:
                return row["label"]
        if model and model in self.env:
            try:
                return _to_text(self.env[model]._description) or model
            except Exception:
                _logger.debug("Unable to resolve approval policy target model label.", exc_info=True)
        return model

    def _find_policy(self, Policy, model: str):
        if not model:
            return Policy.browse()
        SearchPolicy = Policy.with_context(active_test=False) if hasattr(Policy, "with_context") else Policy
        domain = [
            ("target_model", "=", model),
            ("company_id", "=", self.env.company.id),
        ]
        return SearchPolicy.search(domain, order="company_id desc, sequence, id", limit=1)

    def _scope_label_map(self, Policy) -> dict:
        return {row["value"]: row["label"] for row in self._scope_options(Policy)}

    def _sorted_steps(self, policy):
        steps = getattr(policy, "step_ids", None)
        if not steps:
            return []
        if hasattr(steps, "sorted"):
            try:
                return _iter_records(steps.sorted(lambda row: (_to_int(getattr(row, "sequence", 0)), _ref_id(row))))
            except Exception:
                try:
                    return _iter_records(steps.sorted("sequence"))
                except Exception:
                    _logger.debug("Unable to sort approval policy steps with Odoo sorted helper.", exc_info=True)
        return sorted(_iter_records(steps), key=lambda row: (_to_int(getattr(row, "sequence", 0)), _ref_id(row)))

    def _serialize_steps(self, Policy, policy) -> list[dict]:
        labels = self._scope_label_map(Policy)
        rows = []
        for step in self._sorted_steps(policy):
            scope_key = _to_text(getattr(step, "approval_scope_key", ""))
            rows.append({
                "id": _ref_id(step),
                "name": _to_text(getattr(step, "name", "")),
                "approval_scope_key": scope_key,
                "approval_scope_label": labels.get(scope_key, scope_key),
                "sequence": _to_int(getattr(step, "sequence", 0)),
                "active": bool(getattr(step, "active", True)),
                "amount_min": getattr(step, "amount_min", False) or False,
                "amount_max": getattr(step, "amount_max", False) or False,
                "condition_note": _to_text(getattr(step, "condition_note", "")),
                "note": _to_text(getattr(step, "note", "")),
            })
        return rows

    def _serialize_policy(self, Policy, policy, model: str) -> dict:
        if not policy:
            return {
                "id": 0,
                "name": "",
                "target_model": model,
                "target_model_label": self._model_label(Policy, model),
                "approval_required": False,
                "mode": "none",
                "trigger": "submit",
                "runtime_state": "policy_only",
                "manager_scope_key": "",
                "step_count": 0,
                "steps": [],
                "active": True,
                "exists": False,
            }
        steps = self._serialize_steps(Policy, policy)
        return {
            "id": _ref_id(policy),
            "name": _to_text(getattr(policy, "name", "")),
            "target_model": _to_text(getattr(policy, "target_model", "")) or model,
            "target_model_label": self._model_label(Policy, _to_text(getattr(policy, "target_model", "")) or model),
            "approval_required": bool(getattr(policy, "approval_required", False)),
            "mode": _to_text(getattr(policy, "mode", "")) or "none",
            "trigger": _to_text(getattr(policy, "trigger", "")) or "submit",
            "runtime_state": _to_text(getattr(policy, "runtime_state", "")) or "policy_only",
            "manager_scope_key": _to_text(getattr(policy, "manager_scope_key", "")),
            "step_count": len([step for step in steps if step["active"]]),
            "steps": steps,
            "active": bool(getattr(policy, "active", True)),
            "exists": True,
        }

    def _payload(
        self,
        Policy,
        model: str,
        policy=None,
        diagnostics=None,
    ) -> dict:
        policy = policy if policy is not None else self._find_policy(Policy, model)
        required = False
        if model and hasattr(Policy, "is_approval_required"):
            try:
                required = bool(Policy.is_approval_required(model, company=self.env.company))
            except Exception:
                required = False
        if diagnostics is None:
            diagnostics = self._diagnose_configuration(
                Policy,
                model,
                policy,
            )
        scope_facts = {
            row["scope_key"]: row
            for row in (diagnostics or {}).get("scope_facts", [])
        }
        scope_options = []
        for option in self._scope_options(Policy):
            enriched = dict(option)
            fact = scope_facts.get(option["value"])
            if fact:
                enriched.update({
                    "effective_user_count": fact["effective_user_count"],
                    "qualified_pool_count": fact["qualified_pool_count"],
                    "resolution_mode": fact["resolution_mode"],
                    "role_sources": fact["role_sources"],
                    "available": fact["available"],
                    "applicant_dependent": fact["applicant_dependent"],
                })
            scope_options.append(enriched)
        return {
            "model": model,
            "policy": self._serialize_policy(Policy, policy, model),
            "amount_condition": Policy._amount_condition_authority(model),
            "runtime_approval_required": required,
            "mode_options": self._selection_options(Policy, "mode"),
            "trigger_options": self._selection_options(Policy, "trigger"),
            "scope_options": scope_options,
            "diagnostics": diagnostics,
            "boundary": "industry_policy_runtime",
        }

    def handle(self, payload=None, ctx=None):
        del payload, ctx
        self._ensure_access()
        params = self.params if isinstance(self.params, dict) else {}
        model = _to_text(params.get("model") or params.get("target_model") or params.get("targetModel"))
        if not model:
            return {"ok": False, "code": 400, "error": {
                "code": "MISSING_PARAMS", "message": "请选择需要配置审批的业务。",
            }}
        Policy = self._policy_model()
        policy = self._find_policy(Policy, model)
        diagnostics = None
        proposed = params.get("proposed")
        if isinstance(proposed, dict):
            proposed_steps = proposed.get("steps")
            if not isinstance(proposed_steps, list):
                raise ValidationError("审批步骤配置无效。")
            diagnostics = self._diagnose_configuration(
                Policy,
                model,
                policy,
                proposed_steps=proposed_steps,
                approval_required=proposed.get("approval_required"),
                mode=proposed.get("mode"),
            )
        return {
            "ok": True,
            "data": self._payload(
                Policy,
                model,
                policy,
                diagnostics=diagnostics,
            ),
            "meta": {
                "intent": self.INTENT_TYPE,
                "source_authority": self.source_authority_contract(),
            },
        }


class ApprovalPolicyConfigSetHandler(ApprovalPolicyConfigGetHandler):
    EXECUTION_POLICIES = ('write',)
    INTENT_TYPE = APPROVAL_POLICY_INTENTS["config_set"]
    DESCRIPTION = "保存当前业务审批启用配置"
    VERSION = "1.0.0"
    REQUIRED_GROUPS = BUSINESS_CONFIG_GROUPS
    NON_IDEMPOTENT_ALLOWED = "approval policy configuration writes sc.approval.policy"
    SOURCE_KIND = "sc_approval_policy_low_code_write_proxy"

    @classmethod
    def source_authority_contract(cls) -> dict:
        source = super().source_authority_contract()
        source.update({
            "kind": cls.SOURCE_KIND,
            "projection_only": False,
            "write_proxy": True,
        })
        return source

    def _policy_code(self, model: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9_]+", "_", model).strip("_") or "approval"
        return "low_code_%s_company_%s" % (slug, _to_int(getattr(self.env.company, "id", 0)))

    def _create_policy(self, Policy, model: str, vals: dict):
        label = self._model_label(Policy, model)
        create_vals = {
            "name": "%s审批规则" % label,
            "code": self._policy_code(model),
            "target_model": model,
            "company_id": self.env.company.id,
            "active": True,
            "approval_required": False,
            "mode": "none",
            "trigger": "submit",
            "runtime_state": "policy_only",
            "sequence": 50,
        }
        create_vals.update(vals)
        return Policy.create(create_vals)

    def handle(self, payload=None, ctx=None):
        del payload, ctx
        self._ensure_access()
        params = self.params if isinstance(self.params, dict) else {}
        model = _to_text(params.get("model") or params.get("target_model") or params.get("targetModel"))
        if not model:
            raise ValidationError("请选择需要配置审批的业务。")
        Policy = self._policy_model()
        policy = self._find_policy(Policy, model)
        mode = _to_text(params.get("mode"))
        approval_required = _bool_param(params.get("approval_required"))
        if not approval_required:
            mode = "none"
        elif mode in {"", "none"}:
            mode = "single"
        if mode not in {"none", "single", "linear"}:
            raise ValidationError("审批方式无效。")
        current_steps = self._policy_step_payload(policy)
        diagnostics = self._diagnose_configuration(
            Policy,
            model,
            policy,
            proposed_steps=current_steps,
            approval_required=approval_required,
            mode=mode,
        )
        if approval_required:
            self._assert_configuration_ready(
                model,
                current_steps,
                diagnostics,
            )
        vals = {
            "approval_required": approval_required,
            "mode": mode,
            "active": True,
        }
        trigger = _to_text(params.get("trigger"))
        if trigger:
            vals["trigger"] = trigger
        if "manager_scope_key" in params or "managerScopeKey" in params:
            scope_key = _to_text(params.get("manager_scope_key") or params.get("managerScopeKey"))
            vals["manager_scope_key"] = scope_key or False
        note = _to_text(params.get("note"))
        if note:
            vals["note"] = note
        if policy:
            policy.write(vals)
        else:
            policy = self._create_policy(Policy, model, vals)
        if hasattr(policy, "sync_tier_definitions"):
            policy.sync_tier_definitions()
        return {"ok": True, "data": self._payload(Policy, model, policy), "meta": {"intent": self.INTENT_TYPE, "source_authority": self.source_authority_contract()}}

    def _assert_enablement_has_effective_steps(self, model, steps):
        for step in _iter_records(steps):
            if isinstance(step, dict):
                is_effective = bool(
                    step.get("active")
                    and (
                        step.get("approve_group_id")
                        or step.get("approval_scope_key")
                    )
                )
            else:
                is_effective = bool(
                    getattr(step, "active", False)
                    and (
                        getattr(step, "approve_group_id", False)
                        or getattr(step, "approval_scope_key", False)
                    )
                )
            if is_effective:
                return
        raise ValidationError(
            "启用审批前至少需要配置一个有效审批步骤。"
        )

    def _assert_configuration_ready(self, model, steps, diagnostics):
        if diagnostics:
            blocking = [
                issue for issue in diagnostics.get("issues", [])
                if issue.get("blocking")
            ]
            if blocking:
                raise ValidationError(blocking[0]["message"])
        self._assert_enablement_has_effective_steps(model, steps)


class ApprovalPolicyStepsSetHandler(ApprovalPolicyConfigSetHandler):
    EXECUTION_POLICIES = ('write',)
    INTENT_TYPE = APPROVAL_POLICY_INTENTS["steps_set"]
    DESCRIPTION = "保存当前业务审批步骤编排"
    VERSION = "1.0.0"
    REQUIRED_GROUPS = BUSINESS_CONFIG_GROUPS
    NON_IDEMPOTENT_ALLOWED = "approval step configuration writes sc.approval.step"
    SOURCE_KIND = "sc_approval_step_low_code_write_proxy"

    def _step_model(self):
        if "sc.approval.step" not in self.env:
            raise ValidationError("当前行业模块未安装审批步骤能力。")
        return self.env["sc.approval.step"].sudo()

    def _step_writer(self, step):
        return step.with_context(skip_tier_sync=True) if hasattr(step, "with_context") else step

    def _valid_scope_keys(self, Policy) -> set[str]:
        return {row["value"] for row in self._scope_options(Policy)}

    def _step_vals(self, Policy, raw: dict, sequence: int) -> dict:
        name = _to_text(raw.get("name"))
        scope_key = _to_text(raw.get("approval_scope_key") or raw.get("approvalScopeKey"))
        active = _bool_param(raw.get("active", True))
        if active and not name:
            raise ValidationError("审批步骤名称不能为空。")
        if active and not scope_key:
            raise ValidationError("审批步骤必须选择审批岗位。")
        if scope_key and scope_key not in self._valid_scope_keys(Policy):
            raise ValidationError("审批岗位无效。")
        amount_min = _float_or_false(raw.get("amount_min") if "amount_min" in raw else raw.get("amountMin"))
        amount_max = _float_or_false(raw.get("amount_max") if "amount_max" in raw else raw.get("amountMax"))
        if amount_min and amount_max and amount_min > amount_max:
            raise ValidationError("审批金额下限不能大于上限。")
        return {
            "name": name,
            "approval_scope_key": scope_key or False,
            "active": active,
            "sequence": sequence,
            "amount_min": amount_min,
            "amount_max": amount_max,
            "condition_note": _to_text(raw.get("condition_note") or raw.get("conditionNote")),
            "note": _to_text(raw.get("note")),
        }

    def _steps_set_rule_state(self, policy, params: dict) -> tuple[dict, bool, str]:
        has_approval_state = "approval_required" in params
        has_mode = "mode" in params
        current_required = bool(policy.approval_required) if policy else False
        current_mode = _to_text(policy.mode) if policy else "none"
        approval_required = (
            _bool_param(params.get("approval_required"))
            if has_approval_state
            else current_required
        )
        mode = _to_text(params.get("mode")) if has_mode else current_mode
        if not approval_required:
            mode = "none"
        elif approval_required and mode in {"", "none"}:
            mode = "single"
        if mode not in {"none", "single", "linear"}:
            raise ValidationError("审批方式无效。")

        rule_vals = {}
        if not policy or has_approval_state or has_mode:
            rule_vals.update({
                "approval_required": approval_required,
                "mode": mode,
            })
        trigger = _to_text(params.get("trigger"))
        if trigger:
            rule_vals["trigger"] = trigger
        if "manager_scope_key" in params or "managerScopeKey" in params:
            scope_key = _to_text(
                params.get("manager_scope_key")
                or params.get("managerScopeKey")
            )
            rule_vals["manager_scope_key"] = scope_key or False
        note = _to_text(params.get("note"))
        if note:
            rule_vals["note"] = note
        return rule_vals, approval_required, mode

    def handle(self, payload=None, ctx=None):
        del payload, ctx
        self._ensure_access()
        params = self.params if isinstance(self.params, dict) else {}
        model = _to_text(params.get("model") or params.get("target_model") or params.get("targetModel"))
        if not model:
            raise ValidationError("请选择需要配置审批的业务。")
        steps = params.get("steps")
        if not isinstance(steps, list):
            raise ValidationError("审批步骤配置无效。")
        Policy = self._policy_model()
        Step = self._step_model()
        policy = self._find_policy(Policy, model)
        existing = {_ref_id(step): step for step in self._sorted_steps(policy) if _ref_id(step)} if policy else {}
        amount_condition = Policy._amount_condition_authority(model)
        prepared = []
        seen_ids = set()
        # Validate the entire submitted collection before the first policy/step mutation.
        for index, raw in enumerate(steps):
            if not isinstance(raw, dict):
                raise ValidationError("审批步骤配置无效。")
            raw_id = raw.get("id")
            if isinstance(raw_id, (bool, float)) or (raw_id not in (None, 0, "") and not (
                isinstance(raw_id, int) and raw_id > 0
                or isinstance(raw_id, str) and re.fullmatch(r"[1-9][0-9]*", raw_id)
            )):
                raise ValidationError("审批步骤标识无效。")
            step_id = _to_int(raw_id)
            if step_id and (step_id not in existing or step_id in seen_ids):
                raise ValidationError("审批步骤不属于当前规则或已重复。")
            vals = self._step_vals(Policy, raw, (index + 1) * 10)
            if not amount_condition["supported"] and (vals["amount_min"] or vals["amount_max"]):
                raise ValidationError(amount_condition["message"])
            if step_id:
                seen_ids.add(step_id)
            prepared.append((step_id, vals))
        rule_vals, approval_required, mode = self._steps_set_rule_state(
            policy,
            params,
        )
        proposed_steps = [
            {
                "id": step_id or 0,
                **vals,
            }
            for step_id, vals in prepared
        ]
        diagnostics = self._diagnose_configuration(
            Policy,
            model,
            policy,
            proposed_steps=proposed_steps,
            approval_required=approval_required,
            mode=mode,
        )
        if approval_required:
            self._assert_configuration_ready(
                model,
                proposed_steps,
                diagnostics,
            )
        policy_was_existing = bool(policy)
        if not policy:
            policy = self._create_policy(Policy, model, rule_vals)
        for step_id, vals in prepared:
            if step_id:
                self._step_writer(existing[step_id]).write(vals)
            else:
                Step.create(dict(vals, policy_id=_ref_id(policy)))
        for step_id, step in existing.items():
            if step_id not in seen_ids:
                self._step_writer(step).write({"active": False})
        if policy_was_existing and rule_vals:
            self._step_writer(policy).write(rule_vals)
        if hasattr(policy, "sync_tier_definitions"):
            policy.sync_tier_definitions()
        return {"ok": True, "data": self._payload(Policy, model, policy), "meta": {"intent": self.INTENT_TYPE, "source_authority": self.source_authority_contract()}}
