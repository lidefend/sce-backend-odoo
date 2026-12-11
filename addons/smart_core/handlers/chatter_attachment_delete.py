# -*- coding: utf-8 -*-
import logging

from odoo.exceptions import AccessError, UserError

from ..core.base_handler import BaseIntentHandler
from ..core.file_transfer_policy import (
    attachment_delete_parent_write_policy, attachment_parent_fields_writable,
    attachment_parent_links, attachments_with_external_references,
)
from ..core.native_relation_context import SCOPE_KEYS
from ..core.record_write_version import RETURN_FIELDS_PARAM, RECORD_AVAILABLE, TOKEN_PREFIX, read_row_version
from ..core.request_params import parse_positive_int
try:
    from ..core.project_context import record_scope_denied_response
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from ..core.project_context import project_scope_denied_response as record_scope_denied_response
try:
    from ..core.project_context import record_in_business_scope
except ImportError:  # pragma: no cover
    from ..core.project_context import record_in_project_scope
    from ..core.project_context import selected_record_context_id_from_context

    def record_in_business_scope(env_model, record_id, params=None, context=None):
        return record_in_project_scope(env_model, record_id, selected_record_context_id_from_context(params, context))


_logger = logging.getLogger(__name__)
_ATTACHMENT_SCOPE_KEYS = (SCOPE_KEYS - {"context", "uid", "su", "force_company"}) | {"lang", "tz"}


class _AttachmentInUse(Exception):
    pass


class ChatterAttachmentDeleteHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "collaboration_command"
    INTENT_TYPE = "chatter.attachment.delete"
    DESCRIPTION = "Delete an owned direct attachment from a collaboration record"
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    ACL_MODE = "explicit_check"
    NON_IDEMPOTENT_ALLOWED = "Deleting an attachment changes the collaboration record"
    SOURCE_AUTHORITY = "ir.attachment"
    SOURCE_KIND = "odoo_collaboration_attachment_delete_proxy"
    SOURCE_AUTHORITIES = ("ir.attachment", "odoo.orm", "ir.rule", "record_context_model")
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authority": cls.SOURCE_AUTHORITY,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": False,
            "write_proxy": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def handle(self, payload=None, ctx=None):
        params = self.params if isinstance(self.params, dict) else {}
        model = str(params.get("model") or "").strip()
        raw_res_id = params.get("res_id") if "res_id" in params else params.get("record_id")
        raw_attachment_id = params.get("attachment_id") if "attachment_id" in params else params.get("id")
        if not model or raw_res_id is None or raw_attachment_id is None:
            return self._err(400, "缺少参数 model/res_id/attachment_id")
        if model not in self.env:
            return self._err(404, "模型不存在")
        res_id, res_id_error = parse_positive_int(raw_res_id)
        attachment_id, attachment_id_error = parse_positive_int(raw_attachment_id)
        if res_id_error or attachment_id_error:
            return self._err(400, "res_id/attachment_id 无效")

        Model = self.env[model]
        policy = attachment_delete_parent_write_policy(Model)
        context = self.context if isinstance(self.context, dict) else {}
        versioned = policy["effect"] == "versioned_parent_link"
        if_match = params.get("if_match")
        return_fields = params.get(RETURN_FIELDS_PARAM)
        if versioned:
            from .api_data import ApiDataHandler

            if not isinstance(if_match, str) or not if_match.startswith(TOKEN_PREFIX):
                return self._err(400, "缺少有效的父记录版本，请重新加载后再删除。")
            if not isinstance(return_fields, list) or not return_fields or not all(
                isinstance(field, str) and field.isidentifier() for field in return_fields
            ):
                return self._err(400, "return_fields 必须是非空的字段名称列表")
            api_data = ApiDataHandler(self.env, context=context)
            context = api_data._request_context({**params, "op": "write"})
        elif if_match is not None or return_fields is not None:
            return self._err(400, "当前附件删除不支持版本化父记录回执。")
        context = {key: value for key, value in context.items() if key in _ATTACHMENT_SCOPE_KEYS}
        Model = Model.with_context(context)

        try:
            Model.check_access_rights("write")
            record = Model.browse(res_id).exists()
            if not record:
                return self._err(404, "记录不存在")
            in_scope, scope_meta = record_in_business_scope(
                Model,
                int(record.id),
                params,
                context,
            )
            if not in_scope:
                return record_scope_denied_response(scope_meta)
            record.check_access_rule("write")

            Attachment = record.env["ir.attachment"]
            Attachment.check_access_rights("unlink")
            attachment = Attachment.search(
                [
                    ("id", "=", attachment_id),
                    ("res_model", "=", model),
                    ("res_id", "=", int(record.id)),
                ],
                limit=1,
            )
            if not attachment:
                return self._err(404, "附件不存在或不属于当前记录")
            attachment.check_access_rule("unlink")
            is_owner = bool(attachment.create_uid and attachment.create_uid.id == self.env.user.id)
            if not self.env.user._is_admin() and not is_owner:
                return self._err(403, "只能删除自己上传的附件")
            deleted_id = int(attachment.id)
            parent_receipt = {"effect": "attachment_only"}
            with record.env.cr.savepoint():
                if versioned and read_row_version(record, scope_meta, lock=True) != if_match:
                    return api_data._record_version_conflict()
                record.env.cr.execute("SELECT id FROM ir_attachment WHERE id = %s FOR UPDATE NOWAIT", [deleted_id])
                linked = attachment_parent_links(record, {deleted_id}).get(deleted_id, [])
                if not attachment_parent_fields_writable(record, linked, deleted_id):
                    return self._err(403, "当前父记录不允许移除关联附件")
                if attachments_with_external_references(record, {deleted_id}):
                    return self._err(409, "附件仍有其他用途，当前操作无法删除。", "ATTACHMENT_IN_USE")
                if linked:
                    from ..core.native_operation_proxy import NativeOperationProxy

                    NativeOperationProxy(self.env).write(record, {field: [(3, deleted_id)] for field in linked})
                    record.env.flush_all()
                    if attachments_with_external_references(record, {deleted_id}, include_parent_links=True):
                        raise _AttachmentInUse
                    parent_receipt["effect"] = policy["effect"]
                attachment.unlink()
                if versioned and linked:
                    parent_receipt.update(api_data._write_record_projection(record, return_fields, params, context))
                    record.env.flush_all()
                    version = read_row_version(record, scope_meta)
                    if not version or version == if_match:
                        raise RuntimeError("Attachment unlink did not produce a new parent revision")
                    if parent_receipt["record_status"] == RECORD_AVAILABLE:
                        parent_receipt["record_version"] = version
            data = {
                "result": {"attachment_id": deleted_id, "deleted": True},
                "source_authority": self.source_authority_contract(),
                "parent_record": parent_receipt,
            }
            return data, {"source_authority": self.source_authority_contract()}
        except _AttachmentInUse:
            return self._err(409, "附件仍有其他用途，当前操作无法删除。", "ATTACHMENT_IN_USE")
        except AccessError:
            return self._err(403, "无权限删除附件")
        except UserError as exc:
            return self._err(400, str(exc) or "业务规则不允许")
        except Exception as exc:
            if getattr(exc, "pgcode", None) in {"55P03", "40001"}:
                if versioned:
                    return api_data._record_version_conflict()
                return self._err(409, "附件正在变化，请重新加载。", "ATTACHMENT_CHANGED")
            _logger.exception("Attachment delete failed for %s", model)
            return self._err(500, "删除附件失败")

    def _err(self, code: int, message: str, reason_code: str | None = None):
        error = {"code": code, "message": message}
        if reason_code:
            error["reason_code"] = reason_code
        return {
            "ok": False,
            "error": error,
            "code": code,
            "meta": {"source_authority": self.source_authority_contract()},
        }
