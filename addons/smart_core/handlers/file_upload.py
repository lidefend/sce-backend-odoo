# -*- coding: utf-8 -*-
# 📄 smart_core/handlers/file_upload.py
# Minimal file upload intent for portal chatter attachments

import base64
import logging
from typing import Any, Dict

from odoo.exceptions import AccessError

from ..core.base_handler import BaseIntentHandler
from ..core.native_operation_proxy import NativeOperationProxy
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
from ..core.record_write_version import RETURN_FIELDS_PARAM, TOKEN_PREFIX, read_row_version
from ..core.file_transfer_policy import (
    attachment_upload_parent_write_policy,
    mimetype_is_accepted,
    normalize_mimetype,
    resolve_file_upload_policy,
)

_logger = logging.getLogger(__name__)


class FileUploadHandler(BaseIntentHandler):
    """
    Intent: file.upload
    - 传入 base64 数据，由 Odoo 原生 ACL 与记录规则控制权限
    """
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "file_transport"

    INTENT_TYPE = "file.upload"
    DESCRIPTION = "Portal Shell file upload intent"
    VERSION = "0.1.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    ACL_MODE = "explicit_check"

    SOURCE_AUTHORITY = "ir.attachment"
    SOURCE_KIND = "odoo_attachment_upload_proxy"
    SOURCE_AUTHORITIES = ("ir.attachment", "odoo.orm", "ir.rule", "ir.model.access", "record_context_model")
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

    def _err(self, code: int, message: str):
        return {"ok": False, "error": {"code": code, "message": message}, "code": code}

    def _collect_params(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        params = {}
        if isinstance(payload, dict):
            params.update(payload.get("params") or {})
            params.update(payload.get("payload") or {})
        if isinstance(self.params, dict):
            params.update(self.params)
        return params

    def handle(self, payload=None, ctx=None):
        payload = payload or {}
        params = self._collect_params(payload)

        model = str(params.get("model") or params.get("res_model") or "").strip()
        res_id = params.get("res_id") if "res_id" in params else params.get("record_id")
        name = str(params.get("name") or "upload.bin").strip() or "upload.bin"
        mimetype = normalize_mimetype(
            params.get("mimetype") or "application/octet-stream"
        )
        data = params.get("data") or ""

        if not model:
            return self._err(400, "缺少参数 model")
        if model not in self.env:
            return self._err(404, f"未知模型: {model}")
        if _is_empty_param(res_id):
            return self._err(400, "缺少参数 res_id")

        res_id, res_id_error = parse_positive_int(res_id)
        if res_id_error:
            return self._err(400, "res_id 无效")

        upload_policy = resolve_file_upload_policy(self.env, model)
        if upload_policy.get("enabled") is not True:
            return self._err(403, "模型不允许上传附件")
        if not mimetype_is_accepted(
            mimetype,
            upload_policy.get("accepted_types"),
        ):
            return self._err(415, "文件类型不允许")

        if not data or not isinstance(data, str):
            return self._err(400, "缺少参数 data")

        try:
            raw = base64.b64decode(data, validate=True)
        except Exception:
            return self._err(400, "data 不是合法 base64")

        if len(raw) > int(upload_policy["max_bytes"]):
            return self._err(413, "文件过大")

        trace_id = ""
        if isinstance(self.context, dict):
            trace_id = self.context.get("trace_id") or ""
        env_model = self.env[model]
        parent_policy = attachment_upload_parent_write_policy(env_model)
        versioned = parent_policy["effect"] == "versioned_parent_link"
        parent_receipt = {"effect": parent_policy["effect"]}
        context = self.context if isinstance(self.context, dict) else {}
        if versioned:
            from .api_data import ApiDataHandler

            if_match = params.get("if_match")
            return_fields = params.get(RETURN_FIELDS_PARAM)
            if not isinstance(if_match, str) or not if_match.startswith(TOKEN_PREFIX):
                return self._err(400, "缺少有效的父记录版本，请重新加载后再上传。")
            if not isinstance(return_fields, list) or not return_fields or not all(
                isinstance(field, str) and field.isidentifier() for field in return_fields
            ):
                return self._err(400, "return_fields 必须是非空的字段名称列表")
            api_data = ApiDataHandler(self.env, context=context)
            context = api_data._request_context({**params, "op": "write"})
            env_model = env_model.with_context(context)
        native_operation = NativeOperationProxy(self.env)

        try:
            native_operation.require_model_access(env_model, "write")
            record = env_model.browse(res_id).exists()
            if not record:
                return self._err(404, "记录不存在")
            in_scope, scope_meta = record_in_business_scope(
                env_model, int(record.id), params, context,
            )
            if not in_scope:
                return record_scope_denied_response(scope_meta)
            native_operation.require_record_access(record, "write")
            with self.env.cr.savepoint():
                if versioned and read_row_version(record, scope_meta, lock=True) != if_match:
                    return api_data._record_version_conflict()
                attachment_model = self.env["ir.attachment"]
                if versioned:
                    attachment_model = attachment_model.with_context(context)
                attachment = attachment_model.create(
                    {
                        "name": name,
                        "datas": data,
                        "mimetype": mimetype,
                        "res_model": model,
                        "res_id": res_id,
                    }
                )
                if "field" in parent_policy:
                    native_operation.write(record, {parent_policy["field"]: [(4, attachment.id)]})
                if versioned:
                    parent_receipt.update(api_data._write_record_projection(record, return_fields, params, context))
                    record.env.flush_all()
                    version = read_row_version(record, scope_meta)
                    if not version or version == if_match:
                        raise RuntimeError("Attachment link did not produce a new parent revision")
                    parent_receipt["record_version"] = version
        except AccessError as ae:
            _logger.warning("file.upload AccessError on %s: %s", model, ae)
            return self._err(403, "无上传权限")
        except Exception as e:
            if versioned and getattr(e, "pgcode", None) in {"55P03", "40001"}:
                return api_data._record_version_conflict()
            _logger.exception("file.upload failed on %s", model)
            return self._err(500, str(e))

        data = {"id": attachment.id, "name": attachment.name, "model": model, "res_id": res_id,
                "parent_record": parent_receipt}
        meta = {
            "trace_id": trace_id,
            "write_mode": "upload",
            "source": "portal-shell",
            "source_authority": self.source_authority_contract(),
            "legacy_source_authority": self.SOURCE_AUTHORITY,
            "project_scope": scope_meta,
            "record_scope": scope_meta,
            "upload_policy": upload_policy,
        }
        return {"ok": True, "data": data, "meta": meta}


def _is_empty_param(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())
