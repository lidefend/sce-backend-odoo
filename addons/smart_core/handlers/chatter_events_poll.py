# -*- coding: utf-8 -*-
from collections.abc import Iterable
import logging
from typing import Any

from odoo.exceptions import AccessError, UserError

from ..core.base_handler import BaseIntentHandler
from ..core.project_context import record_in_business_scope
from ..core.request_params import parse_non_negative_int
from ..utils.reason_codes import (
    REASON_PERMISSION_DENIED,
    REASON_SYSTEM_ERROR,
    REASON_USER_ERROR,
    failure_meta_for_reason,
)

_logger = logging.getLogger(__name__)

POLL_BATCH_LIMIT = 100
TIMELINE_REFRESH_SIGNAL = "timeline_refresh"
FORBIDDEN_CLIENT_AUTHORITY_PARAMS = frozenset({"channel", "channels"})


def _as_positive_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _record_candidate(model: Any, res_id: Any) -> tuple[str, int] | None:
    normalized_model = str(model or "").strip()
    normalized_id = _as_positive_int(res_id)
    if not normalized_model or not normalized_id:
        return None
    return normalized_model, normalized_id


def _direct_record_candidate(value: Any) -> tuple[str, int] | None:
    if not isinstance(value, dict):
        return None
    return _record_candidate(
        value.get("model") or value.get("res_model"),
        value.get("res_id"),
    )


def _origin_thread_candidate(value: Any) -> tuple[str, int] | None:
    if not isinstance(value, list):
        return None
    for operation in value:
        if not isinstance(operation, (list, tuple)) or len(operation) != 2:
            continue
        candidate = _direct_record_candidate(operation[1])
        if candidate:
            return candidate
    return None


def _related_record_candidate(env, record: Any) -> tuple[str, int] | None:
    if not record:
        return None
    try:
        if not record.exists():
            return None
        if record._name == "mail.message":
            return _record_candidate(record.model, record.res_id)
        if record._name == "mail.activity":
            return _record_candidate(record.res_model, record.res_id)
        if record._name == "ir.attachment":
            direct = _record_candidate(record.res_model, record.res_id)
            if direct:
                return direct
            message = record.mail_message_id
            if message:
                return _related_record_candidate(env, message)
    except (AccessError, UserError, AttributeError, KeyError, TypeError, ValueError):
        return None
    return None


def _event_record_candidates(env, event_type: str, payload: Any) -> list[tuple[str, int]]:
    candidates: list[tuple[str, int]] = []
    if event_type == "mail.message/inbox":
        candidate = _direct_record_candidate(payload)
        if candidate:
            candidates.append(candidate)
    elif event_type == "mail.message/notification_update":
        elements = payload.get("elements") if isinstance(payload, dict) else None
        if isinstance(elements, list):
            candidates.extend(
                candidate
                for candidate in (_direct_record_candidate(row) for row in elements)
                if candidate
            )
    elif event_type == "mail.record/insert" and isinstance(payload, dict):
        direct = _direct_record_candidate(payload)
        if direct:
            candidates.append(direct)
        for key, model_name in (
            ("Message", "mail.message"),
            ("Activity", "mail.activity"),
            ("Attachment", "ir.attachment"),
        ):
            row = payload.get(key)
            if not isinstance(row, dict):
                continue
            related = _direct_record_candidate(row)
            if related:
                candidates.append(related)
                continue
            origin = _origin_thread_candidate(row.get("originThread"))
            if origin:
                candidates.append(origin)
                continue
            record_id = _as_positive_int(row.get("id"))
            if record_id and model_name in env:
                related = _related_record_candidate(env, env[model_name].browse(record_id))
                if related:
                    candidates.append(related)
    elif event_type == "ir.attachment/delete" and isinstance(payload, dict):
        message_id = _as_positive_int(
            (payload.get("message") or {}).get("id")
            if isinstance(payload.get("message"), dict)
            else 0
        )
        if message_id and "mail.message" in env:
            related = _related_record_candidate(
                env,
                env["mail.message"].browse(message_id),
            )
            if related:
                candidates.append(related)
    return candidates


def _authorized_record_candidate(env, candidate: tuple[str, int], context: dict) -> tuple[str, int] | None:
    model_name, res_id = candidate
    if model_name not in env:
        return None
    Model = env[model_name]
    try:
        Model.check_access_rights("read")
        record = Model.search([("id", "=", res_id)], limit=1)
        if not record or not record.exists():
            return None
        record.check_access_rule("read")
        in_scope, _scope_meta = record_in_business_scope(
            Model,
            res_id,
            {},
            context,
        )
    except (AccessError, UserError):
        return None
    except Exception:
        _logger.debug(
            "chatter.events.poll skipped an unresolvable event target",
            exc_info=True,
        )
        return None
    if not in_scope:
        return None
    return model_name, int(record.id)


def _request_has_bearer_auth(request_obj: Any) -> bool:
    if request_obj is None:
        return True
    try:
        header = request_obj.httprequest.headers.get("Authorization")
    except Exception:
        return False
    parts = str(header or "").strip().split()
    return len(parts) == 2 and parts[0].lower() == "bearer" and bool(parts[1])


class ChatterEventsPollHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "collaboration_command"
    INTENT_TYPE = "chatter.events.poll"
    DESCRIPTION = "Poll the authenticated user's native Odoo Bus channel for collaboration invalidations"
    SOURCE_KIND = "odoo_bus_collaboration_invalidation_projection"
    SOURCE_AUTHORITIES = (
        "bus.bus",
        "mail.message",
        "mail.activity",
        "ir.attachment",
        "ir.rule",
    )
    NO_BUSINESS_FACT_AUTHORITY = True
    MACHINE_ACCESS = "deny"

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def handle(self, payload=None, ctx=None):
        params = self.params if isinstance(self.params, dict) else {}
        trace_id = self.context.get("trace_id") if isinstance(self.context, dict) else ""
        if not _request_has_bearer_auth(self.request):
            return self._failure(
                REASON_PERMISSION_DENIED,
                "协作事件轮询仅接受 JWT Bearer 身份",
                403,
                trace_id,
            )
        if FORBIDDEN_CLIENT_AUTHORITY_PARAMS.intersection(params):
            return self._failure(
                REASON_USER_ERROR,
                "不接受客户端频道参数",
                400,
                trace_id,
            )
        last_event_id, cursor_error = parse_non_negative_int(
            params.get("last_event_id", 0),
        )
        if cursor_error:
            return self._failure(
                REASON_USER_ERROR,
                "last_event_id 无效",
                400,
                trace_id,
            )

        try:
            partner = self.env.user.partner_id
            if not partner:
                return self._failure(
                    REASON_PERMISSION_DENIED,
                    "当前用户缺少合作伙伴身份",
                    403,
                    trace_id,
                )
            notifications = self.env["bus.bus"]._poll(
                [partner],
                last=last_event_id,
            )
        except AccessError:
            return self._failure(
                REASON_PERMISSION_DENIED,
                "无权限读取协作事件",
                403,
                trace_id,
            )
        except Exception:
            _logger.exception("chatter.events.poll failed")
            return self._failure(
                REASON_SYSTEM_ERROR,
                "读取协作事件失败",
                500,
                trace_id,
            )

        ordered = sorted(
            (
                row
                for row in notifications
                if isinstance(row, dict) and _as_positive_int(row.get("id"))
            ),
            key=lambda row: int(row["id"]),
        )
        page = ordered[:POLL_BATCH_LIMIT]
        cursor = int(page[-1]["id"]) if page else last_event_id
        signals = self._signals_from_notifications(page)
        return {
            "mode": "poll",
            "cursor": cursor,
            "has_more": len(ordered) > len(page),
            "signals": signals,
        }, {
            "source_authority": self.source_authority_contract(),
            "polled_channel_type": "res.partner",
        }

    def _signals_from_notifications(self, notifications: Iterable[dict]) -> list[dict]:
        signals: list[dict] = []
        context = self.context if isinstance(self.context, dict) else {}
        for notification in notifications:
            message = notification.get("message")
            if not isinstance(message, dict):
                continue
            event_type = str(message.get("type") or "").strip()
            payload = message.get("payload")
            seen: set[tuple[str, int]] = set()
            for candidate in _event_record_candidates(self.env, event_type, payload):
                if candidate in seen:
                    continue
                seen.add(candidate)
                authorized = _authorized_record_candidate(self.env, candidate, context)
                if not authorized:
                    continue
                model_name, res_id = authorized
                signals.append({
                    "kind": TIMELINE_REFRESH_SIGNAL,
                    "event_id": int(notification["id"]),
                    "model": model_name,
                    "res_id": res_id,
                })
        return signals

    def _failure(self, reason_code: str, message: str, status_code: int, trace_id: str):
        return {
            "ok": False,
            "error": {
                "code": reason_code,
                "message": message,
                "reason_code": reason_code,
                **failure_meta_for_reason(reason_code),
            },
            "data": {
                "result": {
                    "success": False,
                    "reason_code": reason_code,
                    "message": message,
                }
            },
            "code": status_code,
            "meta": {
                "trace_id": trace_id,
                "source_authority": self.source_authority_contract(),
            },
        }
