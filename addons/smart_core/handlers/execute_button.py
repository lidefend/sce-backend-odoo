# 📁 smart_core/handlers/execute_button.py
from typing import Any, Dict, List, Optional

from ..core.base_handler import BaseIntentHandler
try:
    from ..core.project_context import record_scope_denied_response
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from ..core.project_context import project_scope_denied_response as record_scope_denied_response
try:
    from ..core.project_context import record_in_business_scope
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from ..core.project_context import record_in_project_scope
    try:
        from ..core.project_context import selected_record_context_id_from_context
    except ImportError:  # pragma: no cover - compatibility for older lightweight boundary tests
        from ..core.project_context import selected_project_id_from_context as selected_record_context_id_from_context

    def record_in_business_scope(env_model, record_id, params=None, context=None):
        return record_in_project_scope(env_model, record_id, selected_record_context_id_from_context(params, context))
from ..core.navigation_entry_target import normalize_odoo_action_result
from ..core.native_action_permission import (
    action_rule_allows_execution,
    action_status_allows_execution,
    button_access_mode,
    resolve_action_status,
)
from ..core.page_block_action_contract import build_action_feedback_from_result
from ..core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from ..core.request_params import parse_bool
from ..core.native_operation_proxy import NativeOperationProxy
from ..delivery.scene_shell_compiler import native_delegate_scene_key
from odoo.exceptions import AccessError, UserError
from odoo import fields
import logging
import re
from ..utils.reason_codes import (
    REASON_BUSINESS_RULE_FAILED,
    REASON_DRY_RUN,
    REASON_METHOD_NOT_CALLABLE,
    REASON_MISSING_PARAMS,
    REASON_NOT_FOUND,
    REASON_OK,
    REASON_PERMISSION_DENIED,
    REASON_SYSTEM_ERROR,
    REASON_UNSUPPORTED_BUTTON_TYPE,
    failure_meta_for_reason,
)

_logger = logging.getLogger(__name__)
_CONTRACT_REASON_CODE = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")


class ExecuteButtonHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "native_business_command"
    INTENT_TYPE = "execute_button"
    DESCRIPTION = "执行模型按钮方法"
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    PLATFORM_CONTROL_ADMIN_ALLOWED = True
    ACL_MODE = "explicit_check"
    NON_IDEMPOTENT_ALLOWED = "button methods can trigger business side effects beyond replay-safe scope"
    READ_ONLY_METADATA_ENV_ALLOWED = True
    SOURCE_KIND = "odoo_model_button_proxy"
    SOURCE_AUTHORITIES = (
        "ui.contract.v2.actionContract",
        "odoo.model.method",
        "ir.actions",
        "ir.model.access",
        "ir.rule",
    )

    def _source_authority_contract(self, model: str, method_name: str, button_type: str):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "model": str(model or ""),
            "method": str(method_name or ""),
            "button_type": str(button_type or ""),
            "proxy_only": True,
        }

    def _button_access_mode(self, env_model, method_name: str) -> str:
        return button_access_mode(env_model, method_name)

    def _load_current_action_contract(
        self,
        *,
        model: str,
        record_id: Optional[int],
        action_id: int,
        menu_id: int,
        view_type: str = "form",
        scene_key: str = "",
        work_item_origin: dict | None = None,
    ) -> Dict[str, Any]:
        # Import lazily so execute_button remains independent from the read-only
        # projection module during handler discovery.
        from .ui_contract_v2 import UiContractV2Handler

        params = {
            "view_type": view_type,
            "render_profile": "readonly",
            "delivery_profile": "full",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        if record_id and record_id > 0:
            params["record_id"] = record_id
        if work_item_origin is not None:
            params["work_item_origin"] = work_item_origin
        normalized_scene_key = str(scene_key or "").strip()
        if normalized_scene_key:
            # Re-enter through the same Scene admission as the page. Menu
            # identity may be absent from client metadata and is recovered
            # from the Scene, never inferred from the model or supplied IDs.
            params.update(source_type="scene_contract", scene_key=normalized_scene_key)
        else:
            params.update(op="model", model=model, action_id=action_id, menu_id=menu_id)
            if action_id:
                from .ui_contract_v2_authority import native_relation_scene_key

                params["scene_key"] = native_relation_scene_key(self.env, action_id, menu_id)
        result = self.execute_intent(
            UiContractV2Handler.INTENT_TYPE,
            payload={"params": params},
            context=self.context,
        )
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            raise AccessError("ACTION_CONTRACT_AUTHORITY_UNAVAILABLE")
        contract = envelope.get("data")
        if not isinstance(contract, dict):
            raise AccessError("ACTION_CONTRACT_AUTHORITY_UNAVAILABLE")
        if normalized_scene_key:
            scene = contract.get("sceneEnvelope") or {}
            identity = scene.get("identity") or {}
            target = scene.get("nativeTarget") or {}
            page = contract.get("pageInfo") or {}
            resolved_view = str(page.get("viewType") or "").strip().lower()
            if resolved_view == "list":
                resolved_view = "tree"
            if (
                identity.get("key") != normalized_scene_key
                or target.get("model") != model
                or page.get("model") != model
                or _positive_int(target.get("actionId")) != action_id
                or (menu_id and _positive_int(target.get("menuId")) != menu_id)
                or resolved_view != view_type
            ):
                raise AccessError("ACTION_CONTRACT_SCENE_TARGET_MISMATCH")
        return contract

    def _authorize_contract_action(
        self,
        button: Dict[str, Any],
        *,
        model: str,
        record_id: Optional[int],
        method_name: str,
        button_type: str,
        source_view_type: str = "form",
        collection_execution: bool = False,
    ) -> Dict[str, Any]:
        payload_meta = self.payload.get("meta") if isinstance(self.payload, dict) else {}
        meta = payload_meta if isinstance(payload_meta, dict) else {}
        action_id = _positive_int(meta.get("action_id") or meta.get("actionId"))
        menu_id = _positive_int(meta.get("menu_id") or meta.get("menuId"))
        scene_key = str(meta.get("scene_key") or meta.get("sceneKey") or "").strip()
        authority_action_id = str(button.get("action_id") or button.get("actionId") or "").strip()
        backend_identity = str(button.get("backend_identity") or button.get("backendIdentity") or "").strip()
        source_widget_id = str(button.get("source_widget_id") or button.get("sourceWidgetId") or "").strip()
        source_channel = str(button.get("source_channel") or button.get("sourceChannel") or "").strip()
        if not authority_action_id or not backend_identity or not source_widget_id:
            raise AccessError("ACTION_CONTRACT_AUTHORITY_MISSING")
        collection_surface = source_view_type == "tree"
        if collection_surface and (
            not action_id
            or (not menu_id and (source_channel != "native_tree_row_action" or not scene_key))
            or meta.get("relation_origin")
            or meta.get("work_item_origin")
        ):
            raise AccessError("ACTION_COLLECTION_ENTRY_REQUIRED")
        work_access_mode = None
        work_origin = meta.get("work_item_origin")
        if work_origin is not None:
            from ..core.work_item_action_authority import validate_work_item_action_origin
            from ..utils.extension_hooks import call_extension_hook_first
            try:
                work_access_mode = validate_work_item_action_origin(work_origin, model=model, record_id=record_id, method_name=method_name,
                    authorize=lambda origin, **target: call_extension_hook_first(
                        self.env, "smart_core_authorize_work_item_origin", self.env, origin, **target))
            except ValueError as error:
                raise AccessError(str(error)) from error
            action_id = menu_id = 0
            scene_key = ""
        elif meta.get("relation_origin"):
            origin = meta.get("relation_origin")
            from ..core.relation_action_authority import validate_relation_action_origin
            from .route_authority_validate import RouteAuthorityValidateHandler

            try:
                action_id, menu_id = validate_relation_action_origin(
                    self.env, origin, model=model, record_id=record_id,
                    load_contract=self._load_current_action_contract,
                    validate_entry=lambda source, parent: RouteAuthorityValidateHandler._validate_relation_parent_entry(
                        self, source, parent,
                    ),
                )
            except ValueError as error:
                raise AccessError(str(error)) from error
            scene_key = ""
        elif not action_id:
            raise AccessError("ACTION_CONTRACT_AUTHORITY_MISSING")
        elif not menu_id and not scene_key:
            raise AccessError("ACTION_CONTRACT_AUTHORITY_MISSING")

        contract = self._load_current_action_contract(
            model=model,
            record_id=record_id,
            action_id=action_id,
            menu_id=menu_id,
            view_type=source_view_type,
            scene_key=scene_key,
            **({"work_item_origin": work_origin} if work_origin is not None else {}),
        )
        action_contract = contract.get("actionContract") if isinstance(contract.get("actionContract"), dict) else {}
        rules = action_contract.get("actionRuleList") if isinstance(action_contract.get("actionRuleList"), list) else []
        matches = [
            row for row in rules
            if isinstance(row, dict)
            and str(row.get("actionId") or "").strip() == authority_action_id
            and str(row.get("backendIdentity") or "").strip() == backend_identity
        ]
        if len(matches) != 1:
            raise AccessError("ACTION_CONTRACT_AUTHORITY_AMBIGUOUS")
        rule = matches[0]
        if collection_execution and rule.get("executionScope") != "recordset":
            raise AccessError("ACTION_COLLECTION_NOT_DECLARED")
        if str(rule.get("sourceWidgetId") or "").strip() != source_widget_id:
            raise AccessError("ACTION_CONTRACT_SOURCE_MISMATCH")
        expected_source_channel = str(rule.get("sourceChannel") or "").strip()
        if source_channel and expected_source_channel != source_channel:
            raise AccessError("ACTION_CONTRACT_CHANNEL_MISMATCH")
        rule_button = rule.get("button") if isinstance(rule.get("button"), dict) else {}
        expected_name = str(rule_button.get("name") or rule_button.get("method") or "").strip()
        expected_type = _normalized_button_type(rule_button.get("type") or rule_button.get("buttonType"))
        if expected_name != method_name or expected_type != _normalized_button_type(button_type):
            raise AccessError("ACTION_CONTRACT_BUTTON_MISMATCH")
        if expected_type == "server":
            expected_server_id = _positive_int(
                rule_button.get("server_action_id") or rule_button.get("serverActionId")
            )
            requested_server_id = _positive_int(
                button.get("server_action_id") or button.get("serverActionId")
            )
            expected_xml_id = str(rule_button.get("xml_id") or rule_button.get("xmlId") or "").strip()
            requested_xml_id = str(button.get("xml_id") or button.get("xmlId") or "").strip()
            if expected_server_id != requested_server_id or expected_xml_id != requested_xml_id:
                raise AccessError("ACTION_CONTRACT_SERVER_ACTION_MISMATCH")

        if expected_type == "action":
            target = rule.get("target") if isinstance(rule.get("target"), dict) else {}
            expected_target = str(
                target.get("action_id")
                or target.get("actionId")
                or target.get("action_ref")
                or target.get("xml_id")
                or ""
            ).strip()
            if not expected_target or expected_target != method_name:
                raise AccessError("ACTION_CONTRACT_WINDOW_ACTION_MISMATCH")

        validated_action_id = str(rule.get("actionId") or "").strip()
        if validated_action_id != authority_action_id:
            raise AccessError("ACTION_CONTRACT_ID_MISMATCH")
        self._validated_action_id = validated_action_id
        rule_execution_scope = str(rule.get("executionScope") or "record").strip().lower()
        requested_execution_scope = str(
            button.get("execution_scope") or button.get("executionScope") or rule_execution_scope
        ).strip().lower()
        if requested_execution_scope != rule_execution_scope:
            raise AccessError("ACTION_CONTRACT_EXECUTION_SCOPE_MISMATCH")
        if not record_id and rule_execution_scope != "context":
            raise AccessError("ACTION_RECORD_CONTEXT_REQUIRED")

        if not action_rule_allows_execution(rule):
            raise AccessError(str(rule.get("reasonCode") or "ACTION_CONTRACT_NOT_AUTHORIZED"))

        status_contract = contract.get("statusContract") if isinstance(contract.get("statusContract"), dict) else {}
        statuses = status_contract.get("buttonStatus") if isinstance(status_contract.get("buttonStatus"), list) else []
        status = resolve_action_status(rule, statuses, action_rules=rules)
        if status is None:
            raise AccessError("ACTION_STATUS_AUTHORITY_AMBIGUOUS")
        if not action_status_allows_execution(status):
            raise AccessError(str(status.get("reasonCode") or "ACTION_STATUS_NOT_AUTHORIZED"))
        return {
            **rule,
            "_validated_work_item_access_mode": work_access_mode,
            "_validated_work_item_origin": (work_origin["source"], work_origin["id"]) if work_access_mode else None,
        }

    def handle(self, payload=None, ctx=None):
        self._validated_action_id = ""
        result = self._handle(payload=payload, ctx=ctx)
        action_id = self._validated_action_id
        if not action_id or not isinstance(result, dict):
            return result
        meta = result.get("meta") if isinstance(result.get("meta"), dict) else {}
        trace_id = str(meta.get("trace_id") or meta.get("traceId") or "").strip()
        if not trace_id:
            trace_id = str(
                self.context.get("trace_id")
                if isinstance(self.context, dict)
                else ""
            ).strip()
        feedback = build_action_feedback_from_result(
            result,
            action_id=action_id,
            trace_id=trace_id,
        )
        out = dict(result)
        data = out.get("data")
        if data is not None and not isinstance(data, dict):
            raise AccessError("ACTION_RUNTIME_PATCH_INVALID")
        data = dict(data or {})
        runtime_patch = data.get("runtimePatch")
        if runtime_patch is not None and not isinstance(runtime_patch, dict):
            raise AccessError("ACTION_RUNTIME_PATCH_INVALID")
        runtime_patch = dict(runtime_patch or {})
        runtime_patch["actionFeedback"] = [feedback]
        data["runtimePatch"] = runtime_patch
        out["data"] = data
        if out.get("ok") is not True:
            error = out.get("error")
            if error is not None and not isinstance(error, dict):
                raise AccessError("ACTION_ERROR_ENVELOPE_INVALID")
            error = dict(error or {})
            details = error.get("details")
            if details is not None and not isinstance(details, dict):
                raise AccessError("ACTION_ERROR_DETAILS_INVALID")
            details = dict(details or {})
            details["runtimePatch"] = runtime_patch
            error["details"] = details
            out["error"] = error
        return out

    def _handle(self, payload=None, ctx=None):
        params = self.params if isinstance(self.params, dict) else {}
        model = params.get("model") or params.get("res_model")
        button = params.get("button") if isinstance(params.get("button"), dict) else {}

        button_type = button.get("type") or button.get("buttonType") or params.get("button_type") or "object"
        method_name = button.get("name") or params.get("method_name") or params.get("button_name")
        dry_run = parse_bool(params.get("dry_run"), False)

        res_id = params.get("res_id") or params.get("record_id") or self.context.get("record_id")
        res_ids, res_ids_error = _read_ids(res_id)
        if res_ids_error:
            return _failure_result(
                model=model,
                res_id=None,
                reason_code=REASON_MISSING_PARAMS,
                message="record_id 无效",
                trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                status_code=400,
            )

        try:
            normalized_button_type = _normalized_button_type(button_type)
            if not model or not method_name or (not res_ids and normalized_button_type != "server"):
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_MISSING_PARAMS,
                    message="后端未收到完整按钮执行参数",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=400,
                )

            # Contract V2 action availability is record-specific.  Never use
            # one record's authority to mutate a larger client-supplied set.
            source_channel = str(
                button.get("source_channel")
                or button.get("sourceChannel")
                or ""
            ).strip()
            collection_execution = button.get("execution_scope") == "recordset"
            source_view_type = (
                "tree"
                if collection_execution
                or source_channel in {"native_tree_toolbar_action", "native_tree_row_action"}
                else "form"
            )
            if button.get("execution_scope") not in (None, "record", "recordset", "context"):
                raise AccessError("ACTION_EXECUTION_SCOPE_INVALID")
            context_execution = (
                not res_ids
                and normalized_button_type == "server"
                and (
                    button.get("execution_scope")
                    or button.get("executionScope")
                ) == "context"
            )
            if len(res_ids) != 1 and not collection_execution and not context_execution:
                raise AccessError("ACTION_CONTRACT_SINGLE_RECORD_REQUIRED")

            if button_type not in ("object", "action", "server", "server_action"):
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_UNSUPPORTED_BUTTON_TYPE,
                    message=f"后端不支持按钮类型: {button_type}",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=400,
                )

            if model not in self.env:
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_NOT_FOUND,
                    message="后端目标模型不存在",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=404,
                )

            authorized_rule = self._authorize_contract_action(
                button,
                model=str(model),
                record_id=res_ids[0] if res_ids else 0,
                method_name=str(method_name),
                button_type=str(button_type),
                source_view_type=source_view_type,
                collection_execution=collection_execution,
            )
            if collection_execution:
                if _normalized_button_type(button_type) != "object":
                    raise AccessError("ACTION_COLLECTION_TYPE_NOT_SUPPORTED")
                for record_id in res_ids[1:]:
                    rule = self._authorize_contract_action(
                        button, model=str(model), record_id=record_id,
                        method_name=str(method_name), button_type=str(button_type),
                        source_view_type=source_view_type,
                        collection_execution=True,
                    )
                    if rule != authorized_rule:
                        raise AccessError("ACTION_COLLECTION_AUTHORITY_MISMATCH")
            action_params, action_params_error = _read_action_params(params, authorized_rule)
            if action_params_error:
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_MISSING_PARAMS,
                    message=action_params_error,
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=400,
                )

            env_model = self.env[model]
            native_operation = NativeOperationProxy(self.env)
            access_mode = (
                "write"
                if normalized_button_type == "server"
                else "read"
                if normalized_button_type == "action"
                else authorized_rule.get("_validated_work_item_access_mode") or self._button_access_mode(env_model, method_name)
            )
            native_operation.require_model_access(env_model, access_mode)

            recordset = env_model.browse(res_ids)
            if res_ids and (not recordset.exists() or (
                collection_execution
                and set(recordset.exists().ids) != set(res_ids)
            )):
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_NOT_FOUND,
                    message="后端未找到目标记录",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=404,
                )
            if res_ids:
                for record in recordset:
                    in_scope, scope_meta = record_in_business_scope(
                        env_model,
                        int(record.id),
                        params,
                        self.context if isinstance(self.context, dict) else {},
                    )
                    if not in_scope:
                        return record_scope_denied_response(scope_meta)

                native_operation.require_record_access(recordset, access_mode)

            method = None
            if normalized_button_type == "object":
                # Only the origin revalidated above may narrow the native operation.
                execution_context = dict(self.context or {})
                execution_context["_validated_work_item_origin"] = authorized_rule.get("_validated_work_item_origin")
                method = getattr(recordset.with_context(execution_context), method_name, None)
                if not callable(method):
                    return _failure_result(
                        model=model,
                        res_id=res_ids[0] if res_ids else None,
                        reason_code=REASON_METHOD_NOT_CALLABLE,
                        message=f"后端不可调用按钮方法: {method_name}",
                        trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                        status_code=400,
                    )

            if dry_run:
                payload = {
                    "type": "dry_run",
                    "status": "success",
                    "success": True,
                    "reason_code": REASON_DRY_RUN,
                    "message": "后端已完成 dry run 校验",
                    "res_model": model,
                    "res_id": res_ids[0] if res_ids else None,
                    "method": method_name,
                    "button_type": button_type,
                }
                effect = {
                    "type": "toast",
                    "message": "dry_run",
                }
                return {
                    "ok": True,
                    "data": {"result": payload, "effect": effect},
                    "meta": {"trace_id": self.context.get("trace_id") if isinstance(self.context, dict) else "", "source_authority": self._source_authority_contract(model, method_name, button_type)},
                }

            if normalized_button_type == "server":
                server_action_result = self._run_server_action(
                    button,
                    model=model,
                    res_ids=res_ids,
                )
                if server_action_result is not None:
                    return server_action_result
                server_action_id = button.get("server_action_id") or button.get("serverActionId")
                if server_action_id and not _positive_int(server_action_id):
                    return _failure_result(
                        model=model,
                        res_id=res_ids[0] if res_ids else None,
                        reason_code=REASON_MISSING_PARAMS,
                        message="server_action_id 无效",
                        trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                        status_code=400,
                    )
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_METHOD_NOT_CALLABLE,
                    message=f"后端不可调用服务端动作: {method_name}",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=400,
                )

            if normalized_button_type == "action":
                window_action_result = self._run_window_action(
                    authorized_rule,
                    model=model,
                    res_ids=res_ids,
                )
                if window_action_result is not None:
                    return window_action_result
                return _failure_result(
                    model=model,
                    res_id=res_ids[0] if res_ids else None,
                    reason_code=REASON_UNSUPPORTED_BUTTON_TYPE,
                    message="系统无法打开此操作对应的页面",
                    trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                    status_code=400,
                )

            if collection_execution:
                with self.env.cr.savepoint():
                    result = method(**action_params)
            else:
                result = method(**action_params)

            payload = {
                "type": "refresh",
                "status": "success",
                "success": True,
                "reason_code": REASON_OK,
                "message": "后端已执行动作",
                "res_model": model,
                "res_id": res_ids[0] if res_ids else None,
            }
            effect = {
                "type": "reload_record",
                "target": {
                    "kind": "record",
                    "model": model,
                    "id": res_ids[0] if res_ids else None,
                },
            }
            if isinstance(result, dict):
                normalized_action, failure = self._normalize_button_action(result, model, res_ids)
                if failure:
                    return failure
                source_record_id = res_ids[0] if res_ids else None
                target_record_id = _positive_int(normalized_action.get("res_id"))
                entry_target = normalized_action.get("entry_target") or {}
                if not isinstance(entry_target, dict):
                    entry_target = {}
                record_entry = entry_target.get("record_entry") or {}
                explicit_open = (
                    isinstance(record_entry, dict)
                    and record_entry.get("entry_intent") in {"explicit_edit", "explicit_readonly"}
                )
                same_record_refresh = bool(
                    source_record_id
                    and target_record_id == source_record_id
                    and str(normalized_action.get("res_model") or "").strip() == model
                    and normalized_action.get("target") != "new"
                    and not explicit_open
                )
                if not same_record_refresh:
                    _enrich_payload_with_action_navigation(payload, normalized_action)
                    payload["raw_action"] = normalized_action
                    if entry_target:
                        payload["entry_target"] = entry_target
                    effect = _effect_from_normalized_action(normalized_action, fallback_effect=effect)

            self._maybe_create_followup(recordset, method_name, payload)
            return {
                "ok": True,
                "data": {"result": payload, "effect": effect},
                "meta": {"trace_id": self.context.get("trace_id") if isinstance(self.context, dict) else "", "source_authority": self._source_authority_contract(model, method_name, button_type)},
            }
        except AccessError as exc:
            raw_reason = str(exc or "").strip()
            return _failure_result(
                model=model,
                res_id=res_ids[0] if res_ids else None,
                reason_code=REASON_PERMISSION_DENIED,
                message=raw_reason or "后端拒绝本次按钮执行",
                trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                status_code=403,
                action_reason_code=_contract_reason_code(raw_reason),
            )
        except UserError as exc:
            return _failure_result(
                model=model,
                res_id=res_ids[0] if res_ids else None,
                reason_code=_contract_reason_code(getattr(exc, "reason_code", "")) or REASON_BUSINESS_RULE_FAILED,
                message=str(exc) or "后端业务规则拒绝本次按钮执行",
                trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                status_code=400,
            )
        except Exception as exc:
            _logger.exception("execute_button failed: %s", exc)
            return _failure_result(
                model=model,
                res_id=res_ids[0] if res_ids else None,
                reason_code=REASON_SYSTEM_ERROR,
                message="后端执行按钮动作失败",
                trace_id=self.context.get("trace_id") if isinstance(self.context, dict) else "",
                status_code=500,
            )

    def _normalize_button_action(self, raw, model, res_ids):
        action = normalize_odoo_action_result(
            self.env, raw, source_model=model, source_record_id=res_ids[0] if res_ids else None,
            scene_key="" if raw.get("target") == "new" else _native_action_scene_key(raw),
        ) or raw
        notice = action.get("type") == "ir.actions.client" and action.get("tag") == "display_notification"
        window = action["params"].get("next") if notice else action
        if not (window and window.get("type") == "ir.actions.act_window"
                and str(window.get("target") or "").strip().lower() == "new"):
            return action, None
        target = window.get("entry_target")
        key = self._authorized_window_scene(window)
        if key and isinstance(target, dict):
            # Auxiliary windows are action-only delegates. Keep every delivery
            # carrier consistent with the menu-less identity used by Contract V2.
            for carrier in (action, window, target, target.get("compatibility_refs"), target.get("record_entry")):
                if isinstance(carrier, dict):
                    for alias in ("menu_id", "menuId", "menu_xmlid", "menuXmlid", "menuXmlId", "menu_xml_id",
                                  "scene_key", "sceneKey"):
                        carrier.pop(alias, None)
            target["scene_key"] = key
            action["entry_target"] = target
            return action, None
        return None, _failure_result(
            model=model, res_id=res_ids[0] if res_ids else None,
            reason_code="NATIVE_WINDOW_TARGET_MISSING", status_code=422,
            message="无法打开后续办理窗口，缺少有效的入口配置。请保留当前单据并联系管理员。",
            trace_id=self.context.get("trace_id", "") if isinstance(self.context, dict) else "",
        )

    def _authorized_window_scene(self, window):
        # Use only the returned window's own action, never the caller's menu
        # or an arbitrary scene label on a notification or explicit target.
        ids = {_positive_int(window.get(k)) for k in ("id", "action_id", "actionId") if window.get(k)}
        refs = {str(window[k]).strip() for k in ("xml_id", "xmlId", "action_xmlid", "actionXmlid", "actionXmlId", "action_xml_id")
                if window.get(k)}
        if len(ids) > 1 or len(refs) > 1 or 0 in ids:
            return ""
        xmlid = next(iter(refs), "")
        if xmlid:
            action = self.env.ref(xmlid, raise_if_not_found=False)
            if not action or action._name != "ir.actions.act_window" or (ids and action.id not in ids):
                return ""
        elif ids:
            action = self.env["ir.actions.act_window"].browse(next(iter(ids)))
            action = action and action.exists()
        else:
            return ""
        if not action:
            return ""
        action.check_access_rights("read")
        action.check_access_rule("read")
        groups = getattr(action, "groups_id", None)
        if groups and not (groups & self.env.user.groups_id):
            return ""
        if not action.res_model or action.res_model != window.get("res_model"):
            return ""
        from .ui_contract_v2_authority import native_relation_scene_key
        return native_relation_scene_key(self.env, action.id, 0)

    def _run_server_action(
        self,
        button: dict,
        *,
        model: str,
        res_ids: List[int],
    ):
        server_action_id = button.get("server_action_id") or button.get("serverActionId")
        xml_id = str(button.get("xml_id") or button.get("xmlId") or button.get("name") or "").strip()
        action = None
        if server_action_id:
            try:
                action = self.env["ir.actions.server"].browse(int(server_action_id)).exists()
            except Exception:
                action = None
        if not action and xml_id:
            try:
                resolved = self.env.ref(xml_id, raise_if_not_found=False)
                if resolved and resolved._name == "ir.actions.server":
                    action = resolved
            except Exception:
                action = None
        if not action or not _server_action_matches_model(action, model):
            return None
        action.check_access_rights("read")
        action.check_access_rule("read")
        action_groups = getattr(action, "groups_id", None)
        user_groups = getattr(getattr(self.env, "user", None), "groups_id", None)
        if action_groups and (not user_groups or not (action_groups & user_groups)):
            raise AccessError("ACTION_SERVER_GROUP_ACCESS_DENIED")
        result = action.with_context(
            dict(
                self.context if isinstance(self.context, dict) else {},
                active_model=model,
                active_id=res_ids[0] if res_ids else False,
                active_ids=res_ids,
            )
        ).run()
        payload = {
            "type": "refresh",
            "status": "success",
            "success": True,
            "reason_code": REASON_OK,
            "message": "后端已执行服务端动作",
            "res_model": model,
            "res_id": res_ids[0] if res_ids else None,
            "server_action_id": int(action.id),
        }
        effect = {
            "type": "reload_record",
            "target": {"kind": "record", "model": model, "id": res_ids[0] if res_ids else None},
        }
        if isinstance(result, dict):
            normalized_action, failure = self._normalize_button_action(result, model, res_ids)
            if failure:
                return failure
            _enrich_payload_with_action_navigation(payload, normalized_action)
            payload["raw_action"] = normalized_action
            entry_target = normalized_action.get("entry_target") if isinstance(normalized_action.get("entry_target"), dict) else {}
            if entry_target:
                payload["entry_target"] = entry_target
            effect = _effect_from_normalized_action(normalized_action, fallback_effect=effect)
        return {
            "ok": True,
            "data": {"result": payload, "effect": effect},
            "meta": {
                "trace_id": self.context.get("trace_id") if isinstance(self.context, dict) else "",
                "source_authority": self._source_authority_contract(model, str(action.id), "server_action"),
            },
        }

    def _run_window_action(self, rule: dict, *, model: str, res_ids: List[int]):
        target = rule.get("target") if isinstance(rule.get("target"), dict) else {}
        action_id = _positive_int(
            target.get("action_id")
            or target.get("actionId")
            or target.get("action_ref")
        )
        action_xmlid = str(target.get("xml_id") or "").strip()
        action = None
        if action_id:
            try:
                action = self.env["ir.actions.act_window"].browse(action_id).exists()
            except Exception:
                action = None
        elif action_xmlid:
            try:
                resolved = self.env.ref(action_xmlid, raise_if_not_found=False)
                if resolved and resolved._name == "ir.actions.act_window":
                    action = resolved
                    action_id = int(action.id)
            except Exception:
                action = None
        if not action:
            return None
        action.check_access_rights("read")
        action.check_access_rule("read")
        execution_context = {
            **(self.context if isinstance(self.context, dict) else {}),
            "active_model": model,
            "active_id": res_ids[0] if res_ids else False,
            "active_ids": list(res_ids),
        }
        context_raw = target.get("context_raw")
        if context_raw not in (None, False, ""):
            try:
                from odoo.tools.safe_eval import safe_eval

                evaluated_context = safe_eval(
                    str(context_raw),
                    {
                        **execution_context,
                        "context": dict(execution_context),
                    },
                )
            except Exception as exc:
                raise AccessError("ACTION_CONTRACT_WINDOW_CONTEXT_INVALID") from exc
            if not isinstance(evaluated_context, dict):
                raise AccessError("ACTION_CONTRACT_WINDOW_CONTEXT_INVALID")
            execution_context.update(evaluated_context)
        action_rows = action.with_context(execution_context).read()
        if not isinstance(action_rows, list) or len(action_rows) != 1 or not isinstance(action_rows[0], dict):
            return None
        raw_action = dict(action_rows[0])
        raw_action.setdefault("id", action_id)
        raw_action.setdefault("type", "ir.actions.act_window")
        raw_action["context"] = execution_context
        normalized_action, failure = self._normalize_button_action(raw_action, model, res_ids)
        if failure:
            return failure
        payload = {
            "type": "refresh",
            "status": "success",
            "success": True,
            "reason_code": REASON_OK,
            "message": "后端已加载窗口动作",
            "res_model": model,
            "res_id": res_ids[0] if res_ids else None,
            "window_action_id": action_id,
            "raw_action": normalized_action,
        }
        _enrich_payload_with_action_navigation(payload, normalized_action)
        entry_target = normalized_action.get("entry_target") if isinstance(normalized_action.get("entry_target"), dict) else {}
        if entry_target:
            payload["entry_target"] = entry_target
        return {
            "ok": True,
            "data": {
                "result": payload,
                "effect": _effect_from_normalized_action(
                    normalized_action,
                    fallback_effect={
                        "type": "reload_record",
                        "target": {"kind": "record", "model": model, "id": res_ids[0] if res_ids else None},
                    },
                ),
            },
            "meta": {
                "trace_id": self.context.get("trace_id") if isinstance(self.context, dict) else "",
                "source_authority": self._source_authority_contract(model, str(action_id), "action"),
            },
        }

    def _maybe_create_followup(self, recordset, method_name: str, payload: dict):
        if not _should_generate_todo(method_name):
            return
        if not recordset or not recordset.exists():
            return
        record = recordset[0]
        assignee = _resolve_assignee(record, self.env.user)
        if not assignee:
            return
        Activity = self.env.get("mail.activity")
        IrModel = self.env.get("ir.model")
        if not Activity or not IrModel:
            return
        model_rec = IrModel.sudo().search([("model", "=", record._name)], limit=1)
        if not model_rec:
            return
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        if not todo_type:
            return
        summary = _build_activity_summary(method_name, record)
        note = _build_activity_note(method_name, payload, self.env.user)
        deadline = fields.Date.context_today(self.env.user)
        existing = Activity.sudo().search(
            _followup_activity_domain(
                model_rec_id=model_rec.id,
                res_id=record.id,
                assignee_id=assignee.id,
                activity_type_id=todo_type.id,
                summary=summary,
                deadline=deadline,
            ),
            limit=1,
        )
        if existing:
            return
        try:
            Activity.sudo().create(
                {
                    "res_model_id": model_rec.id,
                    "res_id": record.id,
                    "user_id": assignee.id,
                    "activity_type_id": todo_type.id,
                    "summary": summary,
                    "note": note,
                    "date_deadline": deadline,
                }
            )
        except Exception as exc:
            _logger.warning("execute_button followup activity skipped: %s", exc)
            return
        try:
            if hasattr(record, "message_post"):
                partner_ids = [assignee.partner_id.id] if assignee.partner_id else []
                record.message_post(
                    body=note,
                    subject=summary,
                    partner_ids=partner_ids,
                )
        except Exception as exc:
            _logger.warning("execute_button followup notify skipped: %s", exc)


def _coerce_ids(value: Any) -> List[int]:
    ids, _error = _read_ids(value)
    return ids


def _read_ids(value: Any):
    if value is None:
        return [], None
    if isinstance(value, (list, tuple)):
        out = []
        for raw in value:
            if raw is None:
                continue
            try:
                item = int(raw)
            except Exception:
                return [], "invalid"
            if item <= 0:
                return [], "invalid"
            out.append(item)
        return out, None
    try:
        item = int(value)
    except Exception:
        return [], "invalid"
    if item <= 0:
        return [], "invalid"
    return [item], None


def _read_action_params(params: dict, rule: dict):
    raw = params.get("action_params", params.get("actionParams", {}))
    if raw in (None, False):
        raw = {}
    if not isinstance(raw, dict):
        return {}, "action_params 必须是对象"
    declared = {
        str(name or "").strip()
        for name in (
            list(rule.get("requiredParams") or [])
            + list(rule.get("required_params") or [])
        )
        if str(name or "").strip()
    }
    presentation = rule.get("presentation") if isinstance(rule.get("presentation"), dict) else {}
    if rule.get("requires_reason") is True or rule.get("requiresReason") is True or presentation.get("requires_reason") is True:
        declared.add("reason")
    supplied = {str(name) for name in raw}
    # An optional prompt is explicit. A label alone never admits a parameter.
    reason = presentation.get("reason_input")
    optional = set()
    if (presentation.get("requires_reason") is False and isinstance(reason, dict)
            and isinstance(reason.get("label"), str) and reason["label"].strip()):
        optional.add("reason")
    undeclared = sorted(supplied - declared - optional)
    if undeclared:
        return {}, "按钮请求包含未在契约声明中的参数: %s" % ", ".join(undeclared)
    if "reason" in raw and not isinstance(raw["reason"], str):
        return {}, "操作原因必须是文本"
    missing = sorted(
        name for name in declared
        if name not in raw or raw.get(name) is None or (
            isinstance(raw.get(name), str) and not raw.get(name).strip()
        )
    )
    if missing:
        return {}, "按钮请求缺少契约要求的参数: %s" % ", ".join(missing)
    return dict(raw), ""


def _server_action_matches_model(action, model: str) -> bool:
    action_model = str(getattr(getattr(action, "model_id", None), "model", "") or "").strip()
    if not action_model:
        return False
    return action_model == str(model or "").strip()


def _positive_int(value) -> int:
    try:
        parsed = int(value)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


def _native_action_scene_key(action: dict) -> str:
    row = action if isinstance(action, dict) else {}
    refs = dict(
        menu_id=_positive_int(row.get("menu_id")),
        action_id=_positive_int(row.get("id") or row.get("action_id")),
        menu_xmlid=str(row.get("menu_xmlid") or "").strip(),
        action_xmlid=str(row.get("xml_id") or row.get("action_xmlid") or "").strip(),
    )
    return native_delegate_scene_key(**refs) if any(refs.values()) else ""


def _normalized_button_type(value: Any) -> str:
    normalized = str(value or "object").strip().lower()
    if normalized in {"server", "server_action"}:
        return "server"
    return normalized


def _query_literal(value) -> str:
    if value in (None, False, ""):
        return ""
    if isinstance(value, str):
        return value.strip()
    return repr(value)


def _enrich_payload_with_action_navigation(payload: dict, action: dict) -> None:
    action_id = _positive_int(action.get("id") or action.get("action_id"))
    if action_id:
        payload["action_id"] = action_id
    domain_raw = _query_literal(action.get("domain_raw") or action.get("domain"))
    context_raw = _query_literal(action.get("context_raw") or action.get("context"))
    if domain_raw:
        payload["domain_raw"] = domain_raw
    if context_raw:
        payload["context_raw"] = context_raw
    entry_target = action.get("entry_target") if isinstance(action.get("entry_target"), dict) else {}
    refs = entry_target.get("compatibility_refs") if isinstance(entry_target.get("compatibility_refs"), dict) else {}
    if refs:
        if domain_raw:
            refs["domain_raw"] = domain_raw
        if context_raw:
            refs["context_raw"] = context_raw


def _effect_from_normalized_action(action: dict, *, fallback_effect: dict) -> dict:
    entry_target = action.get("entry_target") if isinstance(action.get("entry_target"), dict) else {}
    action_type = action.get("type")
    action_id = _positive_int(action.get("id") or action.get("action_id"))
    action_model = str(action.get("res_model") or "").strip()
    action_res_id = _positive_int(action.get("res_id"))
    action_url = str(action.get("url") or "").strip()
    if entry_target:
        target = {
            "kind": "entry_target",
            "entry_target": entry_target,
        }
        domain_raw = _query_literal(action.get("domain_raw") or action.get("domain"))
        context_raw = _query_literal(action.get("context_raw") or action.get("context"))
        if domain_raw:
            target["domain_raw"] = domain_raw
        if context_raw:
            target["context_raw"] = context_raw
        return {
            "type": "navigate",
            "target": target,
        }
    if action_model and action_res_id:
        return {"type": "navigate", "target": {"kind": "record", "model": action_model, "id": action_res_id}}
    if action_id:
        return {"type": "navigate", "target": {"kind": "action", "action_id": action_id}}
    if action_type == "ir.actions.act_url" and action_url:
        return {"type": "navigate", "target": {"kind": "url", "url": action_url}}
    return fallback_effect


def _failure_result(
    model: Optional[str],
    res_id: Optional[int],
    reason_code: str,
    message: str,
    trace_id: str = "",
    status_code: int = 400,
    action_reason_code: str = "",
):
    payload = {
        "type": "noop",
        "status": "failure",
        "success": False,
        "reason_code": reason_code,
        "message": message or "Action failed",
        "res_model": model,
        "res_id": res_id,
    }
    effect = {"type": "toast", "message": payload["message"]}
    return {
        "ok": False,
        "error": {
            "code": reason_code,
            "message": payload["message"],
            "reason_code": reason_code,
            **failure_meta_for_reason(reason_code),
        },
        "data": {"result": payload, "effect": effect},
        "code": int(status_code),
        "meta": {
            "trace_id": trace_id,
            **({"action_reason_code": action_reason_code} if action_reason_code else {}),
        },
    }


def _contract_reason_code(value: str) -> str:
    text = str(value or "").strip()
    return text if _CONTRACT_REASON_CODE.fullmatch(text) else ""


def _should_generate_todo(method_name: str) -> bool:
    value = str(method_name or "").lower()
    keywords = ("submit", "confirm", "approve", "reject", "done", "complete")
    return any(token in value for token in keywords)


def _resolve_assignee(record, fallback_user):
    user_field = getattr(record, "_fields", {}).get("user_id")
    if user_field and getattr(user_field, "comodel_name", "") == "res.users":
        assignee = getattr(record, "user_id", False)
        if assignee:
            return assignee
    return fallback_user


def _build_activity_summary(method_name: str, record) -> str:
    label = _semantic_action_label(method_name)
    name = getattr(record, "display_name", "") or getattr(record, "name", "") or f"{record._name}#{record.id}"
    return f"{label}待处理: {name}"


def _build_activity_note(method_name: str, payload: dict, actor) -> str:
    reason = payload.get("reason_code") or "OK"
    actor_name = actor.display_name or actor.login or "System"
    action_key = str(method_name or "")
    action_label = _semantic_action_label(method_name)
    # 结构化首行，供 my.work.summary 解析并展示可解释字段
    structured = f"SC_FOLLOWUP action_key={action_key} action_label={action_label} reason_code={reason}"
    detail = f"{actor_name} 执行了“{action_label}”操作。reason={reason}"
    return f"{structured}\n{detail}"


def _semantic_action_label(method_name: str) -> str:
    name = str(method_name or "").lower()
    if "submit" in name:
        return "提交"
    if "confirm" in name:
        return "确认"
    if "approve" in name:
        return "审批"
    if "reject" in name:
        return "退回"
    if "done" in name or "complete" in name:
        return "完成"
    return "处理"


def _followup_activity_domain(
    *,
    model_rec_id: int,
    res_id: int,
    assignee_id: int,
    activity_type_id: int,
    summary: str,
    deadline,
):
    return [
        ("res_model_id", "=", model_rec_id),
        ("res_id", "=", res_id),
        ("user_id", "=", assignee_id),
        ("activity_type_id", "=", activity_type_id),
        ("summary", "=", summary),
        ("date_deadline", "=", deadline),
    ]
