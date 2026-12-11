# -*- coding: utf-8 -*-
# 📄 smart_core/handlers/api_data_import.py
# Governed collection import: the contract declares ``import`` as a
# collection-scope capability (intent ``api.data.import``); this handler is the
# single executor behind it.

import base64
import binascii
import codecs
import hashlib
import json
import logging
from pathlib import PurePath
from typing import Any, Dict, List
from uuid import uuid4

from odoo import _
from odoo.exceptions import AccessError, UserError, ValidationError

from ..core.base_handler import BaseIntentHandler
from ..core.import_idempotency_protocol import IMPORT_KEY_PREFIX, import_idempotency_policy
from ..core.project_context import apply_business_scope_domain, selected_business_scope_from_context
from ..core.request_params import parse_bool, parse_positive_int
from ..utils.idempotency import (
    apply_idempotency_identity,
    build_idempotency_conflict_response,
    build_idempotency_in_flight_response,
    claim_write_idempotency,
    complete_write_idempotency,
    normalize_request_id,
)
from ..utils.reason_codes import (
    REASON_BUSINESS_RULE_FAILED,
    REASON_MISSING_PARAMS,
    REASON_NOT_FOUND,
    REASON_PERMISSION_DENIED,
    REASON_SYSTEM_ERROR,
    REASON_UNSUPPORTED_SOURCE,
    failure_meta_for_reason,
)

_logger = logging.getLogger(__name__)

# The Odoo import kernel owns file parsing, field matching and row validation.
# These are the kernel's own web-client defaults, so this handler drives the
# native logic instead of re-implementing any of it.
IMPORT_KERNEL_MODEL = "base_import.import"
DEFAULT_IMPORT_OPTIONS = {
    "encoding": "",
    "sheet": "",
    "separator": "",
    "quoting": '"',
    "has_headers": True,
    "date_format": "",
    "datetime_format": "",
    "float_thousand_separator": ",",
    "float_decimal_separator": ".",
    "keep_matches": False,
    "advanced": False,
}
PREVIEW_ROWS = 10


class _ImportRollback(Exception):
    """Return native diagnostics after rolling back the enclosing savepoint."""

    def __init__(self, response):
        super().__init__("Import savepoint rollback")
        self.response = response


class ApiDataImportHandler(BaseIntentHandler):
    """Intent: api.data.import — import rows through the Odoo base_import kernel."""
    EXECUTION_POLICIES = ('create',)
    EXECUTION_FAMILY = "native_crud"

    INTENT_TYPE = "api.data.import"
    DESCRIPTION = "Governed collection import through the Odoo base_import kernel"
    VERSION = "0.1.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    MACHINE_ACCESS = "write"
    ACL_MODE = "explicit_check"
    SOURCE_KIND = "odoo_native_import_proxy"
    SOURCE_AUTHORITIES = (
        "odoo.orm",
        "ir.model.access",
        "ir.rule",
        "ir.model.fields",
        "base_import.import",
    )
    IDEMPOTENCY_EVENT_CODE = "API_DATA_IMPORT"

    # ---- error / authority helpers ----

    def _err(self, code: int, message: str, reason_code: str):
        return {
            "ok": False,
            "error": {
                "code": reason_code,
                "message": message,
                "reason_code": reason_code,
                **failure_meta_for_reason(reason_code),
            },
            "code": code,
        }

    def _source_authority_contract(self, model: str) -> Dict[str, Any]:
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "model": str(model or ""),
            "op": "import",
            "proxy_only": True,
        }

    def _execution_model(self, model_name, params):
        model = self.env[model_name]
        requested = params.get("context")
        requested = requested if isinstance(requested, dict) else {}
        context = dict(self.env.context)
        for key, value in requested.items():
            if key in {"allowed_company_ids", "lang", "tz"} or (
                key.startswith("default_") and key[8:] in model._fields
            ):
                context[key] = value
        selected = selected_business_scope_from_context(params, context)
        if selected["company_id"]:
            context["allowed_company_ids"] = [selected["company_id"]]
            context["company_id"] = selected["company_id"]
        if selected["project_id"]:
            context["current_project_id"] = selected["project_id"]
            if "project_id" in model._fields:
                context.setdefault("default_project_id", selected["project_id"])
        if selected["operation_strategy"]:
            context["operation_strategy"] = selected["operation_strategy"]
        for key in ("trace_id", "request_id", "idempotency_key"):
            context.pop(key, None)

        model = model.with_context(context)
        company_id = model.env.company.id
        companies = list(model.env.companies.ids)
        domain, scope_meta = apply_business_scope_domain(model, [], params, model.env.context)
        if scope_meta.get("project_operation_strategy_mismatch"):
            raise AccessError("当前项目不属于所选业务范围")
        scope = {
            "company_id": company_id,
            "allowed_company_ids": companies,
            "selected": selected,
            "domain": domain,
        }
        return model, scope

    @staticmethod
    def _idempotency_fingerprint(model, scope, file_data, columns, fields, options):
        identity = {
            "actor": model.env.uid,
            "model": model._name,
            "operation": "execute",
            "scope": scope,
            "native_context": dict(model.env.context),
            "file_sha256": file_data["file_digest"],
            "file_suffix": PurePath(file_data["file_name"]).suffix.lower(),
            "file_type": file_data["file_type"],
            "columns": columns,
            "fields": fields,
            "parser_options": options,
        }
        serialized = json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def _write_import_audit(self, *, trace_id, model, company_id, imported_count):
        audit = self.env.get("sc.audit.log")
        if audit is None:
            return
        try:
            with self.env.cr.savepoint():
                audit.write_event(
                    event_code=self.IDEMPOTENCY_EVENT_CODE, model=model, res_id=0,
                    action="import", after={"imported_count": imported_count},
                    reason="api.data.import", trace_id=trace_id, company_id=company_id,
                )
        except Exception as exc:
            if getattr(exc, "pgcode", None) in {"40001", "40P01"}:
                raise
            _logger.warning("Could not record native import audit", exc_info=True)

    def _committed_receipt(self, model, scope, stored, request_id, key, fingerprint, *, replayed):
        ids = stored["ids"]
        visible_ids = set()
        if ids:
            try:
                visible_ids = set(model.with_context(active_test=False).search(
                    scope["domain"] + [("id", "in", list(set(ids)))],
                ).ids)
            except AccessError:
                pass
        allowed = [record_id for record_id in ids if record_id in visible_ids]
        data = apply_idempotency_identity(
            {
                **stored,
                "ids": allowed,
                "receipt_status": "available" if len(allowed) == len(ids) else "restricted",
                "idempotent_replay": replayed,
                "replay_supported": True,
            },
            request_id=request_id, idempotency_key=key, idempotency_fingerprint=fingerprint,
            trace_id=stored["trace_id"],
        )
        return self._response(model._name, data, "import", stored["trace_id"])

    def _response(self, model, data, write_mode, trace_id=""):
        return {"ok": True, "data": data, "meta": {
            "trace_id": trace_id,
            "write_mode": write_mode,
            "source": "portal-shell",
            "source_authority": self._source_authority_contract(model),
        }}

    # ---- payload helpers ----

    def _collect_params(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        params = {}
        if isinstance(payload, dict):
            if isinstance(payload.get("context"), dict):
                params.setdefault("context", {}).update(payload.get("context") or {})
            params.update(payload.get("params") or {})
            params.update(payload.get("payload") or {})
        if isinstance(self.params, dict):
            params.update(self.params)
        return params

    def _read_file_payload(self, params: Dict[str, Any]):
        raw = params.get("file") or params.get("content") or ""
        if isinstance(raw, bytes):
            content = raw
        else:
            text = str(raw or "").strip()
            if "," in text and text.lower().startswith("data:"):
                text = text.split(",", 1)[1]
            if not text:
                return b"", self._err(400, "缺少参数 file", REASON_MISSING_PARAMS)
            try:
                content = base64.b64decode(text, validate=True)
            except (binascii.Error, ValueError):
                return b"", self._err(400, "file 不是合法的 base64 内容", REASON_MISSING_PARAMS)
        if not content:
            return b"", self._err(400, "导入文件内容为空", REASON_MISSING_PARAMS)
        return content, None

    @staticmethod
    def _normalize_options(raw):
        raw = raw if isinstance(raw, dict) else {}
        values = {
            key: parse_bool(raw.get(key), default) if isinstance(default, bool)
            else raw.get(key) if isinstance(raw.get(key), str) else default
            for key, default in DEFAULT_IMPORT_OPTIONS.items()
        }
        if values["encoding"]:
            try:
                values["encoding"] = codecs.lookup(values["encoding"]).name
            except LookupError:
                pass
        limit, error = parse_positive_int(raw.get("limit"), allow_empty=True)
        if not error and limit is not None:
            values["limit"] = limit
        return values

    def _read_import_options(self, params):
        raw = params.get("options")
        supplied = dict(raw) if isinstance(raw, dict) else {}
        has_headers = params.get("has_headers")
        if has_headers is None:
            has_headers = params.get("hasHeaders")
        if has_headers is not None:
            supplied["has_headers"] = has_headers
        if params.get("limit") is not None:
            supplied["limit"] = params["limit"]
        return self._normalize_options(supplied)

    def _read_columns(self, params: Dict[str, Any]):
        raw = params.get("columns")
        if raw is None:
            return None, None
        if not isinstance(raw, list):
            return None, self._err(400, "columns 必须是数组", REASON_MISSING_PARAMS)
        return [str(item or "") for item in raw], None

    def _read_fields(self, params: Dict[str, Any]):
        raw = params.get("fields")
        if raw is None:
            return None, None
        if not isinstance(raw, list):
            return None, self._err(400, "fields 必须是数组", REASON_MISSING_PARAMS)
        fields: List[Any] = []
        for item in raw:
            value = str(item or "").strip()
            fields.append(value or False)
        return fields, None

    @staticmethod
    def _suggested_fields(headers: List[str], matches: Any) -> List[Any]:
        """Kernel field suggestion, aligned to the file's own column order."""

        if not isinstance(matches, dict):
            return [False for _header in headers]
        fields: List[Any] = []
        for index, _header in enumerate(headers):
            # Native base_import keys suggestions by column position, not by
            # header text; repeated headers may map to distinct relation paths.
            value = matches.get(index, matches.get(str(index)))
            if isinstance(value, (list, tuple)):
                value = "/".join([str(part) for part in value if str(part or "").strip()])
            fields.append(str(value or "").strip() or False)
        return fields

    def _import_kernel(self):
        Kernel = self.env.get(IMPORT_KERNEL_MODEL)
        return Kernel

    @staticmethod
    def _row_label(rows, row_offset):
        if not isinstance(rows, dict) or type(rows.get("from")) is not int or type(rows.get("to")) is not int:
            return ""
        first, last = rows["from"] + row_offset, rows["to"] + row_offset
        return (_("第 %s 行") % first) if first == last else (_("第 %s 至 %s 行") % (first, last))

    def _kernel_result(self, result: Any, row_offset=1) -> Dict[str, Any]:
        if not isinstance(result, dict):
            return {"ids": [], "messages": []}
        return {
            "ids": [int(item) for item in (result.get("ids") or []) if item],
            "messages": [
                {
                    "type": str(row.get("type") or "error"),
                    "message": str(row.get("message") or ""),
                    "record": row.get("record") if isinstance(row.get("record"), dict) else None,
                    "rows": row.get("rows") if isinstance(row.get("rows"), dict) else None,
                    "field": row.get("field"),
                    "field_path": row.get("field_path"),
                    "row_label": self._row_label(row.get("rows"), row_offset),
                }
                for row in (result.get("messages") or [])
                if isinstance(row, dict)
            ],
        }

    @staticmethod
    def _wizard_contract():
        return {
            "schema": "native_import.v1", "authority": IMPORT_KERNEL_MODEL,
            "title": _("批量导入"), "file_label": _("文件"),
            "row_count_label": _("数据行数"), "column_label": _("文件列"),
            "field_label": _("系统字段"), "preview_label": _("数据预览"),
            "ignore_label": _("不导入此列"), "validate_label": _("校验数据"),
            "execute_label": _("确认导入"), "cancel_label": _("取消"),
            "valid_label": _("校验通过，可以导入"),
            "mapping_changed_label": _("字段映射已变更，请重新校验"),
            "choose_file_label": _("选择导入文件"), "empty_file_label": _("尚未选择文件"),
            "preview_action_label": _("读取预览"), "options_label": _("文件解析选项"),
            "headers_label": _("首行为列标题"), "templates_label": _("原生导入模板"),
            "file_accept": ".csv,.xls,.xlsx,.ods",
            "done_label": _("完成并返回列表"), "result_label": _("导入结果"),
            "imported_label": _("成功记录数"), "record_ids_label": _("记录编号"),
        }

    @staticmethod
    def _option_fields():
        # Parsing settings understood by base_import; values remain kernel-owned.
        return [
            {"name": name, "label": _(label), "type": kind}
            for name, label, kind in [
                ("has_headers", "首行为列标题", "boolean"),
                ("encoding", "编码（留空自动检测）", "text"),
                ("sheet", "工作表（留空使用首张）", "text"),
                ("separator", "分隔符（留空自动检测）", "text"),
                ("quoting", "文本引用符", "text"),
                ("date_format", "日期格式（留空自动检测）", "text"),
                ("datetime_format", "日期时间格式（留空自动检测）", "text"),
                ("float_thousand_separator", "千位分隔符", "text"),
                ("float_decimal_separator", "小数分隔符", "text"),
            ]
        ]

    # ---- execution ----

    def _describe(self, model, Kernel):
        templates = model.get_import_templates() if callable(getattr(model, "get_import_templates", None)) else []
        return self._response(model._name, {
            "model": model._name, "phase": "describe", "file_name": "", "file_digest": "",
            "headers": [], "mapping": [], "preview": [], "file_length": 0,
            "native_fields": Kernel.get_fields_tree(model._name), "native_options": dict(DEFAULT_IMPORT_OPTIONS),
            "native_templates": templates, "wizard": self._wizard_contract(),
            "idempotency_policy": import_idempotency_policy(),
            "update_export": {
                "enabled": bool(model.check_access_rights("read", raise_exception=False)
                    and (self.env.is_admin() or self.env.user.has_group("base.group_allow_export"))),
                "fields": list(dict.fromkeys(["id", model._rec_name or "id"])),
                "import_compatible": True,
                "label": _("下载更新标识文件"),
                "empty_label": _("当前范围没有可导出的记录"),
            },
            "option_fields": self._option_fields(),
            "dry_run": True, "ids": [], "imported_count": 0, "messages": [], "error_count": 0, "valid": False,
        }, "import_describe")

    def handle(self, payload=None, ctx=None):
        params = self._collect_params(payload or {})
        model_name = str(params.get("model") or params.get("res_model") or "").strip()
        if not model_name:
            return self._err(400, "缺少参数 model", REASON_MISSING_PARAMS)
        if model_name not in self.env:
            return self._err(404, f"未知模型: {model_name}", REASON_NOT_FOUND)
        if self._import_kernel() is None:
            return self._err(501, "当前部署未提供 base_import 导入内核", REASON_UNSUPPORTED_SOURCE)
        try:
            model, scope = self._execution_model(model_name, params)
            model.check_access_rights("create")
            Kernel = model.env[IMPORT_KERNEL_MODEL]
            if params.get("phase") == "describe":
                return self._describe(model, Kernel)
            return self._run_import(model, Kernel, scope, params)
        except _ImportRollback as exc:
            return exc.response
        except AccessError:
            return self._err(403, "无权在当前业务范围内导入", REASON_PERMISSION_DENIED)
        except (UserError, ValidationError) as exc:
            return self._err(400, str(exc) or "导入被业务规则拒绝", REASON_BUSINESS_RULE_FAILED)
        except Exception as exc:
            if getattr(exc, "pgcode", None) in {"40001", "40P01"}:
                raise
            _logger.exception("Native import failed on %s", model_name)
            return self._err(500, "导入执行失败，请使用原幂等键重试", REASON_SYSTEM_ERROR)

    def _run_import(self, model, Kernel, scope, params):
        file_name = str(params.get("file_name") or params.get("fileName") or "").strip()
        if not file_name:
            return self._err(400, "缺少参数 file_name", REASON_MISSING_PARAMS)
        content, file_error = self._read_file_payload(params)
        if file_error:
            return file_error
        dry_run = parse_bool(params.get("dry_run"), False)
        phase = str(params.get("phase") or ("validate" if dry_run else "execute"))
        if phase not in {"inspect", "validate", "execute"} or (phase == "execute" and dry_run):
            return self._err(400, "导入阶段和 dry_run 不一致或无效", REASON_MISSING_PARAMS)
        supplied_key = params.get("idempotency_key")
        key = supplied_key.strip() if isinstance(supplied_key, str) else ""
        if phase == "execute" and (not key.startswith(IMPORT_KEY_PREFIX) or not key[len(IMPORT_KEY_PREFIX):]):
            return self._err(400, "执行导入需要当前契约声明的 idempotency_key", REASON_MISSING_PARAMS)
        columns, columns_error = self._read_columns(params)
        fields, fields_error = self._read_fields(params)
        if columns_error or fields_error:
            return columns_error or fields_error
        file_data = {
            "file_name": file_name,
            "file_digest": hashlib.sha256(content).hexdigest(),
            "file_type": str(params.get("file_type") or params.get("fileType") or "").strip(),
        }
        request_id = normalize_request_id(params.get("request_id"), prefix="adi_req")
        trace_id = str(self.context.get("trace_id") or f"adi_{uuid4().hex}")
        with self.env.cr.savepoint():
            # base_import.import.file expects raw bytes.
            importer = Kernel.create({
                "res_model": model._name, "file": content,
                "file_name": file_name, "file_type": file_data["file_type"],
            })
            options = self._read_import_options(params)
            preview = importer.parse_preview(dict(options), count=PREVIEW_ROWS)
            if not isinstance(preview, dict) or preview.get("error"):
                message = (preview.get("error") if isinstance(preview, dict) else "") or "导入文件解析失败"
                raise _ImportRollback(self._err(400, str(message), REASON_BUSINESS_RULE_FAILED))
            native_options = preview.get("options") or {}
            effective_options = self._normalize_options({**options, **native_options})
            headers = [str(item or "") for item in (preview.get("headers") or [])]
            if not headers:
                headers = [_("列 %s") % (index + 1) for index in range(len(preview.get("preview") or []))]
            columns = headers if columns is None else columns
            fields = self._suggested_fields(headers, preview.get("matches")) if fields is None else fields
            if phase != "inspect" and (not any(fields) or len(columns) != len(fields)):
                raise _ImportRollback(self._err(400, "缺少有效字段映射或列数不一致", REASON_BUSINESS_RULE_FAILED))
            data = {
                "model": model._name, "file_name": file_name, "file_digest": file_data["file_digest"],
                "headers": headers, "mapping": fields, "preview": preview.get("preview") or [],
                "file_length": max(0, int(preview.get("file_length") or 0) - bool(headers and effective_options["has_headers"])),
                "advanced_mode": bool(preview.get("advanced_mode")), "native_fields": preview.get("fields") or [],
                "native_options": {**native_options, **effective_options}, "phase": phase,
                "wizard": self._wizard_contract(), "idempotency_policy": import_idempotency_policy(),
            }
            if phase == "inspect":
                data.update(dry_run=True, ids=[], imported_count=0, messages=[], error_count=0, valid=False)
                raise _ImportRollback(self._response(model._name, data, "import_inspect", trace_id))
            if phase == "validate":
                self._execute_native(importer, fields, columns, effective_options, data, dry_run=True)
                raise _ImportRollback(self._response(model._name, data, "import_preview", trace_id))

            fingerprint = self._idempotency_fingerprint(model, scope, file_data, columns, fields, effective_options)
            return self._commit_import(
                model, scope, importer, fields, columns, effective_options, data, request_id, key, fingerprint, trace_id,
            )

    def _execute_native(self, importer, fields, columns, options, data, *, dry_run):
        raw = importer.execute_import(list(fields), list(columns), dict(options), dryrun=dry_run)
        if not isinstance(raw, dict) or ("ids" not in raw and not raw.get("messages")):
            raise RuntimeError("Native importer returned no execution result")
        result = self._kernel_result(raw, row_offset=2 if options["has_headers"] else 1)
        errors = [row for row in result["messages"] if row["type"] == "error"]
        if raw.get("ids") is False and not errors:
            raise RuntimeError("Native importer rejected writes without diagnostics")
        data.update({
            "dry_run": dry_run, "ids": result["ids"], "imported_count": len(result["ids"]),
            "messages": result["messages"], "error_count": len(errors), "valid": not errors,
        })

    def _commit_import(self, model, scope, importer, fields, columns, options, data, request_id, key, fingerprint, trace_id):
        stored_key = f"{self.IDEMPOTENCY_EVENT_CODE}:{hashlib.sha256(key.encode()).hexdigest()}"
        identity = {
            "event_code": self.IDEMPOTENCY_EVENT_CODE, "idempotency_key": stored_key,
            "fingerprint": fingerprint, "model": model._name, "company_id": scope["company_id"],
        }
        response_identity = {
            "intent_type": self.INTENT_TYPE, "request_id": request_id, "idempotency_key": key, "trace_id": trace_id,
        }
        try:
            claim = claim_write_idempotency(self.env, **identity, trace_id=trace_id, fallback_to_audit=False)
        except Exception as exc:
            # With a transaction snapshot older than the winner, PostgreSQL can
            # confirm the uniqueness conflict before the winner is readable.
            if (getattr(exc, "pgcode", None) == "23505"
                    and getattr(getattr(exc, "diag", None), "constraint_name", None) == "sc_idempotency_record_key_unique"):
                raise _ImportRollback(build_idempotency_in_flight_response(**response_identity)) from exc
            raise
        mode = claim["mode"]
        if mode == "replay":
            raise _ImportRollback(self._committed_receipt(
                model, scope, claim["replay_payload"], request_id, key, fingerprint, replayed=True,
            ))
        if mode in {"conflict", "in_flight"}:
            error = build_idempotency_conflict_response if mode == "conflict" else build_idempotency_in_flight_response
            raise _ImportRollback(error(**response_identity))
        if not claim.get("record_id") or mode not in {"claimed", "takeover"}:
            raise RuntimeError("Import did not acquire a persisted write claim")

        self._execute_native(importer, fields, columns, options, data, dry_run=False)
        if not data["valid"]:
            data.update(ids=[], imported_count=0)
            raise _ImportRollback(self._response(model._name, data, "import", trace_id))

        receipt = {field: data[field] for field in (
            "model", "file_name", "file_digest", "phase", "ids", "imported_count", "dry_run", "valid", "error_count",
        )}
        receipt.update({"trace_id": trace_id, "messages": []})
        completed = complete_write_idempotency(
            self.env, **identity, result=receipt, trace_id=trace_id, private_result=True,
        )
        if not completed.get("recorded") or completed.get("record_id") != claim["record_id"]:
            raise RuntimeError("Import could not commit its receipt with the write")
        self._write_import_audit(
            trace_id=trace_id, model=model._name, company_id=scope["company_id"], imported_count=receipt["imported_count"],
        )
        response = self._committed_receipt(model, scope, receipt, request_id, key, fingerprint, replayed=False)
        if response["data"]["receipt_status"] == "available":
            response["data"]["messages"] = data["messages"]
        return response
