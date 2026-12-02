# -*- coding: utf-8 -*-
# 📁 smart_core/handlers/chatter_post.py
import re
from email.utils import formataddr
from typing import List

from odoo.exceptions import AccessError, UserError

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
from ..core.request_params import parse_positive_int
from .collaboration_users import is_collaboration_visible_user
from ..utils.reason_codes import (
    REASON_MISSING_PARAMS,
    REASON_METHOD_NOT_CALLABLE,
    REASON_NOT_FOUND,
    REASON_OK,
    REASON_PERMISSION_DENIED,
    REASON_SYSTEM_ERROR,
    REASON_USER_ERROR,
    failure_meta_for_reason,
)

class ChatterPostHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "collaboration_command"
    INTENT_TYPE = "chatter.post"
    DESCRIPTION = "Post a chatter message (mail.thread)"
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    ACL_MODE = "explicit_check"
    NON_IDEMPOTENT_ALLOWED = "message_post appends chatter history and should not replay"
    SOURCE_AUTHORITY = "mail.message"
    SOURCE_KIND = "odoo_collaboration_message_write_proxy"
    SOURCE_AUTHORITIES = (
        "mail.message",
        "mail.thread",
        "mail.notification",
        "bus.bus",
        "ir.attachment",
        "res.partner",
        "res.users",
        "odoo.orm",
        "ir.rule",
        "record_context_model",
    )
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authority": cls.SOURCE_AUTHORITY,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "write_proxy": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def handle(self, payload=None, ctx=None):
        params = self.params if isinstance(self.params, dict) else {}
        model = params.get("model")
        res_id = params.get("res_id") if "res_id" in params else params.get("record_id")
        body = params.get("body")
        subject = params.get("subject")
        parent_id = params.get("parent_id")
        mode = str(params.get("mode") or "message").strip().lower()
        explicit_user_ids = _list_ints(params.get("mention_user_ids") or params.get("mentioned_user_ids"))
        explicit_partner_ids = _list_ints(params.get("partner_ids") or params.get("mention_partner_ids"))
        attachment_ids, attachment_ids_error = _positive_int_list(params.get("attachment_ids"))
        trace_id = self.context.get("trace_id") if isinstance(self.context, dict) else ""

        if not model or _is_empty_param(res_id) or not body:
            return self._failure(REASON_MISSING_PARAMS, "缺少参数 model/res_id/body", 400, trace_id)
        if attachment_ids_error:
            return self._failure(REASON_USER_ERROR, "attachment_ids 无效", 400, trace_id)
        if mode not in {"message", "note"}:
            return self._failure(REASON_USER_ERROR, "mode 无效", 400, trace_id)
        if model not in self.env:
            return self._failure(REASON_NOT_FOUND, "模型不存在", 404, trace_id)
        res_id, res_id_error = parse_positive_int(res_id)
        if res_id_error:
            return self._failure(REASON_USER_ERROR, "res_id 无效", 400, trace_id)

        try:
            self.env[model].check_access_rights("write")
            record = self.env[model].browse(res_id)
            if not record.exists():
                return self._failure(REASON_NOT_FOUND, "记录不存在", 404, trace_id)
            in_scope, scope_meta = record_in_business_scope(
                self.env[model],
                int(record.id),
                params,
                self.context if isinstance(self.context, dict) else {},
            )
            if not in_scope:
                return record_scope_denied_response(scope_meta)
            record.check_access_rule("write")

            if not hasattr(record, "message_post"):
                return self._failure(REASON_METHOD_NOT_CALLABLE, "模型不支持 chatter", 400, trace_id)

            if mode == "note" and (explicit_user_ids or explicit_partner_ids):
                return self._failure(
                    REASON_USER_ERROR,
                    "内部备注不能指定通知接收人",
                    400,
                    trace_id,
                )
            authorized_attachment_ids = self._authorized_attachment_ids(
                record,
                model,
                attachment_ids,
            )
            if authorized_attachment_ids is None:
                return self._failure(
                    REASON_USER_ERROR,
                    "附件不属于当前业务记录或无权访问",
                    400,
                    trace_id,
                )
            recipient_users = (
                self.env["res.users"]
                if mode == "note"
                else self._resolve_recipient_users(
                    record=record,
                    body=str(body or ""),
                    user_ids=explicit_user_ids,
                    partner_ids=explicit_partner_ids,
                    resolve_body_mentions=True,
                )
            )
            if recipient_users is None:
                return self._failure(
                    REASON_PERMISSION_DENIED,
                    "接收人无权访问当前业务记录",
                    403,
                    trace_id,
                )
            mention_partner_ids = sorted({
                int(partner.id)
                for partner in recipient_users.mapped("partner_id")
                if partner.id
            })
            subtype_xmlid = "mail.mt_note" if mode == "note" else "mail.mt_comment"
            post_kwargs = {
                "body": body,
                "subject": subject,
                "message_type": "comment",
                "subtype_xmlid": subtype_xmlid,
                "email_from": _resolve_email_from(self.env.user),
            }
            if mention_partner_ids:
                post_kwargs["partner_ids"] = mention_partner_ids
            if authorized_attachment_ids:
                post_kwargs["attachment_ids"] = authorized_attachment_ids
            if not _is_empty_param(parent_id):
                parent_id, parent_error = parse_positive_int(parent_id)
                if parent_error:
                    return self._failure(REASON_USER_ERROR, "parent_id 无效", 400, trace_id)
                parent = self.env["mail.message"].search(
                    [
                        ("id", "=", parent_id),
                        ("model", "=", model),
                        ("res_id", "=", record.id),
                    ],
                    limit=1,
                )
                if not parent:
                    return self._failure(
                        REASON_USER_ERROR,
                        "回复消息不属于当前业务记录",
                        400,
                        trace_id,
                    )
                post_kwargs["parent_id"] = parent.id

            # Foundation R1: use the native thread lifecycle. Immediate SMTP
            # delivery is suppressed, while native inbox/Bus facts and recipient
            # computation stay authoritative.
            message = record.with_context(
                mail_create_nosubscribe=True,
                mail_notify_force_send=False,
                mail_post_autofollow=False,
                tracking_disable=True,
            ).message_post(**post_kwargs)
            return {
                "ok": True,
                "data": {
                    "result": {
                        "message_id": message.id,
                        "success": True,
                        "reason_code": REASON_OK,
                        "message": "Note posted" if mode == "note" else "Comment posted",
                        "mode": mode,
                        "mentioned_partner_ids": mention_partner_ids,
                        "attachment_ids": authorized_attachment_ids,
                    }
                },
                "meta": {
                    "trace_id": trace_id,
                    "source_authority": self.source_authority_contract(),
                    "legacy_source_authority": self.SOURCE_AUTHORITY,
                },
            }
        except AccessError:
            return self._failure(REASON_PERMISSION_DENIED, "无权限发布评论", 403, trace_id)
        except UserError as exc:
            return self._failure(REASON_USER_ERROR, str(exc) or "业务规则不允许", 400, trace_id)
        except Exception:
            return self._failure(REASON_SYSTEM_ERROR, "发布评论失败", 500, trace_id)

    def _resolve_recipient_users(
        self,
        *,
        record,
        body: str,
        user_ids: List[int],
        partner_ids: List[int],
        resolve_body_mentions: bool,
    ):
        users = self._authorized_users(record, user_ids)
        if users is None:
            return None
        partner_users = self._authorized_partner_users(record, partner_ids)
        if partner_users is None:
            return None
        users |= partner_users
        if resolve_body_mentions:
            mentions = self._resolve_body_mention_users(record, body)
            if mentions is None:
                return None
            users |= mentions
        return users

    def _authorized_users(self, record, user_ids: List[int]):
        ids = sorted({int(uid) for uid in user_ids if int(uid or 0) > 0})
        if not ids:
            return self.env["res.users"]
        users = self.env["res.users"].sudo().browse(ids).exists()
        if set(users.ids) != set(ids):
            return None
        authorized = users.filtered(lambda user: self._record_readable_by_user(record, user))
        return authorized.with_env(self.env) if set(authorized.ids) == set(ids) else None

    def _authorized_partner_users(self, record, partner_ids: List[int]):
        ids = sorted({int(pid) for pid in partner_ids if int(pid or 0) > 0})
        if not ids:
            return self.env["res.users"]
        partners = self.env["res.partner"].sudo().browse(ids).exists()
        if set(partners.ids) != set(ids):
            return None
        authorized = self.env["res.users"]
        for partner in partners:
            partner_users = partner.sudo().user_ids.filtered(
                lambda user: self._record_readable_by_user(record, user)
            )
            if not partner_users:
                return None
            authorized |= partner_users.with_env(self.env)
        return authorized.with_env(self.env)

    def _resolve_body_mention_users(self, record, body: str):
        tokens = set(re.findall(r"@([A-Za-z0-9_.-]{2,64})", body or ""))
        if not tokens:
            return self.env["res.users"]
        users = self.env["res.users"].sudo().search(
            [("login", "in", sorted(tokens))],
            limit=20,
        )
        if not users:
            return self.env["res.users"]
        authorized = users.filtered(lambda user: self._record_readable_by_user(record, user))
        return authorized.with_env(self.env) if set(authorized.ids) == set(users.ids) else None

    def _record_readable_by_user(self, record, user) -> bool:
        if not user or not user.active or user.share:
            return False
        internal_group = self.env.ref("base.group_user", raise_if_not_found=False)
        if internal_group and internal_group not in user.groups_id:
            return False
        if not is_collaboration_visible_user(user):
            return False
        company = getattr(record, "company_id", None) if "company_id" in record._fields else None
        if company and company not in user.company_ids:
            return False
        try:
            scoped = record.with_user(user)
            scoped.check_access_rights("read")
            scoped.check_access_rule("read")
        except AccessError:
            return False
        return True

    def _authorized_attachment_ids(self, record, model: str, attachment_ids: List[int]):
        ids = sorted({int(attachment_id) for attachment_id in attachment_ids})
        if not ids:
            return []
        attachments = self.env["ir.attachment"].browse(ids).exists()
        if set(attachments.ids) != set(ids):
            return None
        for attachment in attachments:
            if (
                str(attachment.res_model or "") != str(model)
                or int(attachment.res_id or 0) != int(record.id)
            ):
                return None
            try:
                attachment.check_access_rights("read")
                attachment.check_access_rule("read")
            except AccessError:
                return None
        return ids

    def _failure(self, reason_code: str, message: str, status_code: int, trace_id: str):
        return {
            "ok": False,
            "error": {
                "code": reason_code,
                "message": message,
                "reason_code": reason_code,
                **failure_meta_for_reason(reason_code),
            },
            "data": {"result": {"success": False, "reason_code": reason_code, "message": message}},
            "code": status_code,
            "meta": {"trace_id": trace_id, "source_authority": self.source_authority_contract()},
        }


def _resolve_email_from(user) -> str:
    email = str(user.email or user.partner_id.email or "").strip()
    if email:
        return user.email_formatted or formataddr((user.display_name or user.login or "User", email))
    login = re.sub(r"[^A-Za-z0-9_.-]+", ".", str(user.login or "user").strip()).strip(".") or "user"
    display = str(user.display_name or user.login or "User").strip() or "User"
    return formataddr((display, f"{login}@example.invalid"))


def _is_empty_param(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _list_ints(value) -> List[int]:
    if value is None or value is False:
        return []
    raw = value if isinstance(value, (list, tuple, set)) else [value]
    out: List[int] = []
    for item in raw:
        try:
            parsed = int(item)
        except Exception:
            continue
        if parsed > 0 and parsed not in out:
            out.append(parsed)
    return out


def _positive_int_list(value):
    if value is None or value is False:
        return [], None
    raw = value if isinstance(value, (list, tuple, set)) else [value]
    out: List[int] = []
    for item in raw:
        try:
            parsed = int(item)
        except (TypeError, ValueError):
            return [], "invalid"
        if parsed <= 0:
            return [], "invalid"
        if parsed not in out:
            out.append(parsed)
    return out, None
