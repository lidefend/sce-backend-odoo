# -*- coding: utf-8 -*-
# 📄 smart_core/handlers/file_download.py
# Minimal file download intent for portal attachments

import base64
import json
import logging
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict
from urllib.error import URLError
from urllib.request import Request, urlopen
from urllib.parse import quote, urljoin

from odoo.exceptions import AccessError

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
from ..utils.extension_hooks import call_extension_hook_first

_logger = logging.getLogger(__name__)

LEGACY_FILE_URL_PREFIX = "legacy-file://"
LEGACY_FILE_ID_URL_PREFIX = "legacy-file-id://"
LEGACY_ATTACHMENT_LABEL_RE = re.compile(r"^附件\([1-9]\d*\)$")
DEFAULT_ONLINE_LEGACY_BASE_URL = ""
DEFAULT_LEGACY_FILE_HTTP_BASE_URLS = ()
DEFAULT_LEGACY_FILE_ROOTS = (
    "/mnt/artifacts/legacy-online-mirror",
    "/mnt/legacy-online-mirror",
    "/mnt/legacy-files",
    "/mnt/legacy_files",
    "/opt/sce-legacy-files",
    "/opt/sce/legacy-files",
)
LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV = "SC_LEGACY_ONLINE_ATTACHMENT_FALLBACK"
NATIVE_REPORT_RENDERERS = {
    "qweb-pdf": ("_render_qweb_pdf", "application/pdf", "pdf"),
    "qweb-html": ("_render_qweb_html", "text/html", "html"),
    "qweb-text": ("_render_qweb_text", "text/plain", "txt"),
}
NATIVE_REPORT_SOURCE_KIND = "odoo_native_report_execution"
NATIVE_REPORT_SOURCE_AUTHORITIES = (
    "ir.actions.report",
    "sc.product.policy",
    "ir.actions.act_window",
    "ir.ui.view",
    "ir.rule",
    "ir.model.access",
    "record_context_model",
    "odoo.qweb",
)


def native_report_source_authority_contract():
    return {
        "kind": NATIVE_REPORT_SOURCE_KIND,
        "authorities": list(NATIVE_REPORT_SOURCE_AUTHORITIES),
        "projection_only": True,
        "rebuildable": True,
        "no_business_fact_authority": True,
        "runtime_carrier": "file.download",
    }


def allowed_file_download_models(env):
    values = set(FileDownloadHandler.ALLOWED_MODELS)
    payload = call_extension_hook_first(env, "smart_core_file_download_allowed_models", env)
    if isinstance(payload, (list, tuple, set)):
        values.update(str(item).strip() for item in payload if str(item).strip())
    return values


def resolve_file_download_auth_subject(env, attachment):
    model = str(getattr(attachment, "res_model", "") or "").strip()
    res_id = int(getattr(attachment, "res_id", 0) or 0)
    override = call_extension_hook_first(
        env,
        "smart_core_file_download_auth_subject",
        env,
        attachment,
        {"model": model, "res_id": res_id},
    )
    if isinstance(override, dict):
        override_model = str(override.get("model") or "").strip()
        override_res_id, override_error = parse_positive_int(override.get("res_id"))
        if override_model and not override_error:
            return override_model, override_res_id
    return model, res_id


@dataclass(frozen=True)
class _LegacyAttachmentRefs:
    primary: list[str]
    secondary: list[str]


class FileDownloadHandler(BaseIntentHandler):
    """
    Intent: file.download
    - 按 allowlist 限定可下载附件 model
    - 受控执行当前用户已授权且绑定到业务记录的原生 Odoo 报表
    """
    EXECUTION_POLICIES = ('read', 'read_subject_mutation')
    EXECUTION_FAMILY = "file_transport"

    INTENT_TYPE = "file.download"
    DESCRIPTION = "Portal Shell attachment and native report download intent"
    VERSION = "0.1.0"
    ETAG_ENABLED = False

    REQUIRED_GROUPS = ["base.group_user", "base.group_portal"]
    ACL_MODE = "explicit_check"
    NON_IDEMPOTENT_ALLOWED = "Derived attachment locators reuse existing results; materialization is actor-authorized and does not mutate the business subject."

    @classmethod
    def execution_policy_for(cls, params=None):
        params = params or {}
        nested = params.get("params") if isinstance(params, dict) else None
        policy_params = nested if isinstance(nested, dict) else params
        if isinstance(policy_params, dict) and not _is_empty_param(policy_params.get("report_action_id")):
            # Native QWeb rendering may materialize report attachments.
            return "read_subject_mutation"
        attachment_id = params.get("id") if "id" in params else params.get("attachment_id")
        if not _is_empty_param(attachment_id):
            return "read"
        legacy_url = str(params.get("url") or "").strip().startswith((LEGACY_FILE_URL_PREFIX, LEGACY_FILE_ID_URL_PREFIX))
        return "read" if params.get("name") and not legacy_url else "read_subject_mutation"

    ALLOWED_MODELS = {"res.partner"}
    SOURCE_AUTHORITY = "ir.attachment"
    SOURCE_KIND = "odoo_attachment_download_projection"
    SOURCE_AUTHORITIES = ("ir.attachment", "odoo.orm", "ir.rule", "ir.model.access", "record_context_model")
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authority": cls.SOURCE_AUTHORITY,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def _allowed_models(self):
        return allowed_file_download_models(self.env)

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

    def _authorize_subject(self, model, res_id, params, *, enforce_model_allowlist):
        """Authorize the actor before resolving or materializing derived files."""
        if enforce_model_allowlist and model not in self._allowed_models():
            return self._err(403, "附件不可访问"), {}
        if model not in self.env:
            return self._err(404, "附件业务模型不存在"), {}
        try:
            subject = self.env[model]
            subject.check_access_rights("read")
            record = subject.browse(res_id).exists()
            if not record:
                return self._err(404, "附件业务记录不存在"), {}
            record.check_access_rule("read")
            in_scope, scope_meta = record_in_business_scope(
                subject, int(record.id), params,
                self.context if isinstance(self.context, dict) else {})
            if not in_scope:
                return record_scope_denied_response(scope_meta), scope_meta
            return None, scope_meta
        except AccessError:
            return self._err(403, "无下载权限"), {}

    def _authorize_download_subject(self, model, res_id, params):
        return self._authorize_subject(
            model,
            res_id,
            params,
            enforce_model_allowlist=True,
        )

    def _report_scene_context(self, params, model, view, record_ids):
        from odoo.osv.expression import AND
        from ..app_config_engine.services.view_Parser.base import fetch_native_view_data
        from ..core.native_action_view_set import (
            build_action_view_set, canonical_view_type, resolve_requested_action_view,
        )
        from ..core.project_context import apply_business_scope_domain, project_scope_domain, selected_business_scope_from_context
        from ..delivery.runtime_route_authority import (
            evaluate_published_action_data_scope, iter_published_entries, published_route_authority,
        )
        from .ui_contract_v2_authority import scene_native_target_admitted

        scene = params.get("scene_key")
        action_id, action_error = parse_positive_int(params.get("action_id"))
        menu_id, menu_error = parse_positive_int(params.get("menu_id"), allow_empty=True)
        if not isinstance(scene, str) or not scene.strip() or action_error or menu_error or self.env.su:
            raise AccessError("REPORT_SCENE_REQUIRED")
        company = self.env.company.id
        authority = published_route_authority(self.env)
        entries = [
            row for row in iter_published_entries(authority)
            if (row.get("scene_key") == scene or any(
                ref.get("scene_key") == scene for ref in row.get("scene_references") or []
                if isinstance(ref, dict)
            ))
            and row.get("allowed") is not False and row.get("allowed_operation") in {"read", "write"}
        ]
        if len(entries) != 1:
            raise AccessError("REPORT_SCENE_NOT_AUTHORIZED")
        entry = entries[0]
        source_menu = entry.get("menu_id") or 0
        if (
            entry.get("action_model") != "ir.actions.act_window" or entry.get("model") != model
            or entry.get("action_id") != action_id or (menu_id and menu_id != source_menu)
            or entry.get("context_requirements")
            or not scene_native_target_admitted(authority, company, source_menu, action_id)
            or canonical_view_type(view) not in {canonical_view_type(v) for v in entry.get("view_modes") or []}
        ):
            raise AccessError("REPORT_ACTION_MISMATCH")

        # Resolve the actual View ID from the admitted window, never from the caller.
        window = self.env["ir.actions.act_window"].sudo().browse(action_id).exists()
        if not window or window.res_model != model:
            raise AccessError("REPORT_WINDOW_MISMATCH")
        decision = resolve_requested_action_view(
            build_action_view_set(views=window.views, view_mode=window.view_mode),
            requested_view_type=view,
        )
        if not decision.get("allowed") or decision["view"]["viewType"] != canonical_view_type(view):
            raise AccessError("REPORT_VIEW_MISMATCH")

        # Only the published action supplies rendering context and domain.
        env = self.env(context={"allowed_company_ids": [company], "lang": self.env.lang,
                                "tz": self.env.user.tz or "UTC"})
        context, domain, action_context = evaluate_published_action_data_scope(
            env, entry, record_id=record_ids[0] if len(record_ids) == 1 else 0,
        )
        if action_context.get("sc_web_surface"):
            raise AccessError("REPORT_NATIVE_VIEW_REQUIRED")
        scope = {"company_id": company}
        for source in (params, params.get("context"), self.context, self.env.context, context):
            for key, value in selected_business_scope_from_context(source).items():
                if value and scope.setdefault(key, value) != value:
                    raise AccessError("REPORT_SCOPE_MISMATCH")
        records = env[model].with_context(context)
        project = scope.pop("project_id", 0)
        if project:
            if not project_scope_domain(records, project):
                raise AccessError("REPORT_PROJECT_SCOPE_UNAVAILABLE")
            scope["current_project_id"] = project
        scoped, _ = apply_business_scope_domain(records, domain, scope, context)
        if record_ids and records.search_count(AND([scoped, [("id", "in", record_ids)]])) != len(record_ids):
            raise AccessError("REPORT_RECORD_OUTSIDE_ACTION")
        native = fetch_native_view_data(
            records, canonical_view_type(view), view_id=decision["view"].get("viewId"),
        )
        toolbar = (native or {}).get("toolbar") or {}
        return context, toolbar.get("print") or []

    def native_print_actions(self, contract):
        """Refresh per-actor native print bindings after the structural cache."""

        page = contract.get("pageInfo") or {}
        scene = contract.get("sceneEnvelope") or {}
        target = scene.get("nativeTarget") or {}
        model, view = page.get("model"), page.get("viewType")
        if view not in ("form", "tree", "list") or not model or target.get("model") != model:
            return
        record_id = ((contract.get("dataContract") or {}).get("mainData") or {}).get("id")
        if view == "form" and (type(record_id) is not int or record_id <= 0):
            return
        params = {
            "scene_key": (scene.get("identity") or {}).get("key"),
            "action_id": target.get("actionId"), "menu_id": target.get("menuId") or None,
        }
        if not params["scene_key"] or not params["action_id"] or self.env.su:
            return
        if not self.env["ir.actions.actions"].get_bindings(model).get("report"):
            return
        try:
            _, rows = self._report_scene_context(
                params, model, view, [record_id] if view == "form" else [],
            )
        except (AccessError, TypeError, ValueError, KeyError):
            return
        report_ids = list(dict.fromkeys(row["id"] for row in rows if row.get("id")))
        for report in self.env["ir.actions.report"].sudo().browse(report_ids).exists():
            if (report.model != model or report.binding_model_id.model != model
                    or report.binding_type != "report" or report.attachment_use
                    or report.report_type not in NATIVE_REPORT_RENDERERS
                    or getattr(report, "active", True) is False
                    or (view == "form" and report.multi)
                    or ("list" if view == "tree" else view) not in self._report_view_types(report)):
                continue
            try:
                template = self.env["ir.ui.view"].sudo()._get(report.report_name).exists()
            except (ValueError, AssertionError, KeyError):
                continue
            if not template or not template.active or template.type != "qweb":
                continue
            yield {
                "key": f"report.{report.id}", "label": f"单据打印 · {report.name}" if report.report_type == "qweb-pdf" else f"下载单据 · {report.name}",
                "intent": "file.download", "target": {"report_action_id": report.id},
                "execution_scope": "record" if view == "form" else "recordset",
                "selection": "none" if view == "form" else "multi",
                "visible_profiles": ["readonly", "edit"],
                "source_channel": "native_form_toolbar.header" if view == "form" else "native_tree_toolbar_action",
                "backend_identity": f"ir.actions.report:{report.id}",
            }

    @staticmethod
    def _report_view_types(report):
        raw = str(getattr(report, "binding_view_types", "") or "")
        out = []
        for item in raw.split(","):
            normalized = item.strip().lower()
            normalized = "list" if normalized == "tree" else normalized
            if normalized and normalized not in out:
                out.append(normalized)
        return out

    @staticmethod
    def _report_record_ids(params):
        if "res_ids" in params and params.get("res_ids") is not None:
            if "res_id" in params and not _is_empty_param(params.get("res_id")):
                return [], "res_id 与 res_ids 只能提供其一"
            raw_ids = params.get("res_ids")
            if not isinstance(raw_ids, (list, tuple)) or not raw_ids:
                return [], "res_ids 必须是正整数列表"
        else:
            raw_ids = [params.get("res_id") if "res_id" in params else params.get("record_id")]
            if _is_empty_param(raw_ids[0]):
                return [], "缺少报表记录参数 res_id"
        record_ids = []
        for raw_id in raw_ids:
            record_id, error = parse_positive_int(raw_id)
            if error:
                return [], "res_id 无效"
            if record_id not in record_ids:
                record_ids.append(record_id)
        return record_ids, ""

    def _handle_native_report(self, params):
        trace_id = self.context.get("trace_id") or "" if isinstance(self.context, dict) else ""
        report_id, report_id_error = parse_positive_int(params.get("report_action_id"))
        if report_id_error:
            return self._err(400, "report_action_id 无效")
        model = str(params.get("model") or params.get("res_model") or "").strip()
        if not model:
            return self._err(400, "缺少报表模型")
        if model not in self.env:
            return self._err(404, "报表业务模型不存在")
        record_ids, record_ids_error = self._report_record_ids(params)
        if record_ids_error:
            return self._err(400, record_ids_error)

        report = self.env["ir.actions.report"].sudo().browse(report_id).exists()
        if not report or getattr(report, "active", True) is False:
            return self._err(404, "报表动作不存在")
        report_model = str(getattr(report, "model", "") or "").strip()
        if report_model != model:
            return self._err(403, "报表与业务模型不匹配")
        binding_model = str(getattr(getattr(report, "binding_model_id", False), "model", "") or "").strip()
        if binding_model != model or report.binding_type != "report":
            return self._err(403, "报表绑定模型不匹配")
        bindings = self.env["ir.actions.actions"].get_bindings(model)
        if not any(item["id"] == report.id for item in bindings.get("report", [])):
            return self._err(403, "当前用户无报表访问权限")

        requested_view = str(params.get("view_type") or "").strip().lower()
        requested_view = "list" if requested_view == "tree" else requested_view
        bound_views = self._report_view_types(report)
        if not requested_view or requested_view not in bound_views:
            return self._err(403, "报表不适用于当前视图")
        if requested_view == "form" and report.multi:
            return self._err(403, "报表不适用于当前视图")
        if requested_view == "form" and len(record_ids) > 1:
            return self._err(400, "该报表不支持多记录")

        report_type = str(getattr(report, "report_type", "") or "").strip().lower()
        renderer = NATIVE_REPORT_RENDERERS.get(report_type)
        if not renderer:
            return self._err(400, "不支持的报表类型")

        # A saved PDF may have been rendered under a different actor.
        if report.attachment_use:
            return self._err(403, "不能复用已保存的报表")
        try:
            render_context, rows = self._report_scene_context(params, model, requested_view, record_ids)
            if not any(row.get("id") == report_id for row in rows):
                raise AccessError("REPORT_NOT_IN_NATIVE_TOOLBAR")
        except (AccessError, TypeError, ValueError, KeyError):
            return self._err(403, "当前场景未授权该报表记录")

        scope_by_record = {}
        for record_id in record_ids:
            subject_params = dict(params, model=model, res_id=record_id)
            denied, scope_meta = self._authorize_subject(
                model, record_id, subject_params, enforce_model_allowlist=False,
            )
            if denied is not None:
                return denied
            scope_by_record[str(record_id)] = scope_meta

        render_method, mimetype, extension = renderer
        try:
            runtime_report = self.env["ir.actions.report"].with_context(render_context)
            rendered = getattr(runtime_report, render_method)(report.id, record_ids)
        except AccessError:
            return self._err(403, "无报表执行权限")
        except Exception as exc:
            # QWeb wraps field-level AccessError in a template exception.
            if isinstance(exc.__cause__, AccessError):
                return self._err(403, "无报表执行权限")
            _logger.exception("file.download native report failed action=%s model=%s", report_id, model)
            return self._err(500, "报表生成失败")
        raw = rendered[0] if isinstance(rendered, tuple) and rendered else rendered
        if raw is None:
            return self._err(500, "报表未生成内容")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            return self._err(500, "报表输出格式无效")
        if report_type == "qweb-pdf" and not raw.startswith(b"%PDF-"):
            return self._err(500, "报表未生成 PDF 文件")

        report_name = str(getattr(report, "name", "") or getattr(report, "report_name", "") or "report")
        report_name = report_name.replace("/", "_").replace("\\", "_")
        data = {
            "id": 0,
            "name": f"{report_name}.{extension}",
            "mimetype": mimetype,
            "datas": base64.b64encode(bytes(raw)).decode("ascii"),
            "type": "report",
            "url": "",
            "res_model": model,
            "res_id": record_ids[0],
            "res_ids": record_ids,
            "report_action_id": report.id,
            "report_type": report_type,
        }
        record_scope = (
            scope_by_record[str(record_ids[0])]
            if len(record_ids) == 1
            else scope_by_record
        )
        return {
            "ok": True,
            "data": data,
            "meta": {
                "trace_id": trace_id,
                "source": "portal-shell",
                "source_authority": native_report_source_authority_contract(),
                "record_scope": record_scope,
                "report_action_id": report.id,
                "view_type": requested_view,
            },
        }

    def handle(self, payload=None, ctx=None):
        payload = payload or {}
        params = self._collect_params(payload)

        report_action_id = params.get("report_action_id")
        attachment_locator = (
            params.get("id")
            if "id" in params
            else params.get("attachment_id")
        )
        if not _is_empty_param(report_action_id):
            if (
                not _is_empty_param(attachment_locator)
                or not _is_empty_param(params.get("url"))
            ):
                return self._err(400, "附件与报表下载参数不能混用")
            return self._handle_native_report(params)

        attachment_id = params.get("id") if "id" in params else params.get("attachment_id")
        attachment_url = str(params.get("url") or "").strip()
        model = str(params.get("model") or params.get("res_model") or "").strip()
        res_id = params.get("res_id") if "res_id" in params else params.get("record_id")
        name = str(params.get("name") or "").strip()

        attachment = None

        if not _is_empty_param(attachment_id):
            attachment_id, attachment_id_error = parse_positive_int(attachment_id)
            if attachment_id_error:
                return self._err(400, "id 无效")
        else:
            # A supplied business subject must be authorized before even a
            # privileged locator lookup can create a derived attachment.
            if model and not _is_empty_param(res_id):
                res_id, res_id_error = parse_positive_int(res_id)
                if res_id_error:
                    return self._err(400, "res_id 无效")
                denied, _scope = self._authorize_download_subject(model, res_id, params)
                if denied is not None:
                    return denied
            if attachment_url.startswith((LEGACY_FILE_URL_PREFIX, LEGACY_FILE_ID_URL_PREFIX)):
                domain = [("type", "=", "url"), ("url", "=", attachment_url)]
                if model:
                    domain.append(("res_model", "=", model))
                if not _is_empty_param(res_id):
                    res_id, res_id_error = parse_positive_int(res_id)
                    if res_id_error:
                        return self._err(400, "res_id 无效")
                    domain.append(("res_id", "=", res_id))
                attachment = self.env["ir.attachment"].sudo().search(domain, order="id desc", limit=1)
                if not attachment and (model or not _is_empty_param(res_id)):
                    attachment = self.env["ir.attachment"].sudo().search(
                        [("type", "=", "url"), ("url", "=", attachment_url)],
                        order="id desc",
                        limit=1,
                    )
                if not attachment and model and not _is_empty_param(res_id):
                    if model not in self._allowed_models():
                        return self._err(403, "附件不可访问")
                    if model not in self.env:
                        return self._err(404, "附件业务模型不存在")
                    attachment = self.env["ir.attachment"].sudo().create(
                        {
                            "name": name or Path(attachment_url.split("?", 1)[0]).name or "历史附件",
                            "res_model": model,
                            "res_id": res_id,
                            "type": "url",
                            "url": attachment_url,
                            "mimetype": mimetypes.guess_type(name or attachment_url)[0] or "application/octet-stream",
                        }
                    )
                if not attachment:
                    return self._err(404, "附件不存在")
                attachment_id = attachment.id
            else:
                # Fallback locator for contract/export scenarios where attachment id
                # is created in a prior step and only model/res_id/name are known.
                if not model or _is_empty_param(res_id):
                    return self._err(400, "缺少参数 id")
                if model not in self._allowed_models():
                    return self._err(403, "附件不可访问")
                if model not in self.env:
                    return self._err(404, "附件业务模型不存在")
                res_id, res_id_error = parse_positive_int(res_id)
                if res_id_error:
                    return self._err(400, "res_id 无效")
                attachment = None
                if not name and self._should_prefer_legacy_attachment_resolution(model):
                    attachment = self._legacy_attachment_for_record(model, res_id)
                domain = [("res_model", "=", model), ("res_id", "=", res_id)]
                if name:
                    domain.append(("name", "=", name))
                if not attachment:
                    attachment = self.env["ir.attachment"].sudo().search(domain, order="id desc", limit=1)
                if not attachment and not name:
                    attachment = self._legacy_attachment_for_record(model, res_id)
                if not attachment:
                    return self._err(404, "附件不存在")
                attachment_id = attachment.id

        trace_id = ""
        if isinstance(self.context, dict):
            trace_id = self.context.get("trace_id") or ""

        try:
            attachment = attachment or self.env["ir.attachment"].sudo().browse(attachment_id).exists()
            if not attachment:
                return self._err(404, "附件不存在")
            auth_model, auth_res_id = resolve_file_download_auth_subject(self.env, attachment)
            denied, scope_meta = self._authorize_download_subject(auth_model, auth_res_id, params)
            if denied is not None:
                return denied
        except AccessError as ae:
            _logger.warning("file.download AccessError on %s: %s", attachment_id, ae)
            return self._err(403, "无下载权限")
        except Exception as e:
            _logger.exception("file.download failed on %s", attachment_id)
            return self._err(500, str(e))

        legacy_file = self._read_legacy_file(attachment)
        if legacy_file.get("error"):
            return self._err(legacy_file["code"], legacy_file["message"])

        data = {
            "id": attachment.id,
            "name": legacy_file.get("name") or attachment.name,
            "mimetype": legacy_file.get("mimetype") or attachment.mimetype or "application/octet-stream",
            "datas": legacy_file.get("datas") or attachment.datas or "",
            "type": "binary" if legacy_file.get("datas") else attachment.type or "binary",
            "url": attachment.url or "",
            "res_model": attachment.res_model,
            "res_id": attachment.res_id,
            "legacy_url": attachment.url or "",
        }
        meta = {
            "trace_id": trace_id,
            "source": "portal-shell",
            "source_authority": self.source_authority_contract(),
            "legacy_source_authority": self.SOURCE_AUTHORITY,
            "project_scope": scope_meta,
            "record_scope": scope_meta,
        }
        return {"ok": True, "data": data, "meta": meta}

    def _read_legacy_file(self, attachment):
        url = str(attachment.url or "").strip()
        if attachment.type != "url":
            return {}
        if url and _is_online_legacy_file_url(url):
            return _read_online_legacy_file_url(url, attachment.name, attachment.mimetype)
        if not url.startswith((LEGACY_FILE_URL_PREFIX, LEGACY_FILE_ID_URL_PREFIX)):
            return {}
        relative_path = self._legacy_relative_path(url)
        if not relative_path:
            if url.startswith(LEGACY_FILE_ID_URL_PREFIX):
                legacy_file_id = url[len(LEGACY_FILE_ID_URL_PREFIX):].strip()
                file_info = _fetch_online_legacy_file_by_bill_id(
                    legacy_file_id,
                    _online_legacy_base_url_for_attachment(attachment),
                )
                online_url = str((file_info or {}).get("ATTR_PATH") or "").strip()
                if online_url:
                    online_name = str((file_info or {}).get("ATTR_NAME") or "").strip()
                    return _read_online_legacy_file_url(online_url, online_name or attachment.name, "")
            return {"error": True, "code": 404, "message": "旧系统未返回该历史附件文件"}
        path = _resolve_legacy_file_path(relative_path)
        if not path:
            remote_file = _read_remote_legacy_file_path(
                relative_path,
                attachment.name,
                attachment.mimetype,
                preferred_base_url=_online_legacy_base_url_for_attachment(attachment),
            )
            if not remote_file.get("error"):
                return remote_file
            _logger.warning("legacy attachment file missing: attachment=%s url=%s path=%s", attachment.id, url, relative_path)
            return {"error": True, "code": 404, "message": "历史附件文件不存在"}
        try:
            raw = path.read_bytes()
        except OSError:
            _logger.exception("legacy attachment file unreadable: attachment=%s path=%s", attachment.id, path)
            return {"error": True, "code": 500, "message": "历史附件读取失败"}
        mimetype = attachment.mimetype or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        return {
            "datas": base64.b64encode(raw).decode("ascii"),
            "name": attachment.name or path.name,
            "mimetype": mimetype,
        }

    def _legacy_relative_path(self, url: str) -> str:
        if url.startswith(LEGACY_FILE_URL_PREFIX):
            return url[len(LEGACY_FILE_URL_PREFIX):]
        legacy_file_id = url[len(LEGACY_FILE_ID_URL_PREFIX):].strip()
        if not legacy_file_id or "sc.legacy.file.index" not in self.env:
            return ""
        file_index = self.env["sc.legacy.file.index"].sudo().search(
            ["|", ("legacy_file_id", "=", legacy_file_id), ("legacy_file_key", "=", legacy_file_id)],
            limit=1,
        )
        if not file_index:
            return ""
        return _legacy_file_index_relative_path(file_index)

    def _legacy_attachment_for_record(self, model: str, res_id: int):
        if "sc.legacy.file.index" not in self.env:
            return None
        record = self.env[model].sudo().browse(res_id).exists()
        if not record:
            return None
        path_attachment = self._legacy_path_attachment_for_record(record, model, res_id)
        if path_attachment:
            return path_attachment
        legacy_refs = self._legacy_attachment_refs(record)
        if not legacy_refs.primary and not legacy_refs.secondary:
            return None
        file_index = self._legacy_file_index_for_refs(legacy_refs)
        if not file_index:
            return self._online_legacy_attachment_for_refs(model, res_id, legacy_refs.primary)
        path = _legacy_file_index_relative_path(file_index)
        if not path:
            return self._online_legacy_attachment_for_refs(model, res_id, legacy_refs.primary)
        url = LEGACY_FILE_URL_PREFIX + path.lstrip("/")
        attachment = self.env["ir.attachment"].sudo().search(
            [
                ("res_model", "=", model),
                ("res_id", "=", res_id),
                ("type", "=", "url"),
                ("url", "=", url),
            ],
            order="id desc",
            limit=1,
        )
        if attachment:
            return attachment
        return self.env["ir.attachment"].sudo().create(
            {
                "name": file_index.file_name or file_index.legacy_file_id or "历史附件",
                "res_model": model,
                "res_id": res_id,
                "type": "url",
                "url": url,
                "mimetype": mimetypes.guess_type(path)[0] or "application/octet-stream",
            }
        )

    def _legacy_path_attachment_for_record(self, record, model: str, res_id: int):
        fields = getattr(record, "_fields", {}) or {}
        if "legacy_attachment_path" not in fields:
            return None
        path = str(getattr(record, "legacy_attachment_path", "") or "").strip()
        if not path:
            return None
        name = ""
        if "legacy_attachment_name" in fields:
            name = str(getattr(record, "legacy_attachment_name", "") or "").strip()
        url = LEGACY_FILE_URL_PREFIX + path.lstrip("/")
        attachment = self.env["ir.attachment"].sudo().search(
            [
                ("res_model", "=", model),
                ("res_id", "=", res_id),
                ("type", "=", "url"),
                ("url", "=", url),
            ],
            order="id desc",
            limit=1,
        )
        if attachment:
            return attachment
        return self.env["ir.attachment"].sudo().create(
            {
                "name": name or Path(path).name or "历史附件",
                "res_model": model,
                "res_id": res_id,
                "type": "url",
                "url": url,
                "mimetype": mimetypes.guess_type(name or path)[0] or "application/octet-stream",
            }
        )

    def _legacy_file_index_for_refs(self, legacy_refs):
        FileIndex = self.env["sc.legacy.file.index"].sudo()
        if legacy_refs.primary:
            file_index = FileIndex.search(
                [
                    ("active", "=", True),
                    "|",
                    "|",
                    ("bill_id", "in", legacy_refs.primary),
                    ("legacy_file_id", "in", legacy_refs.primary),
                    ("legacy_file_key", "in", legacy_refs.primary),
                ],
                order="upload_time desc, id desc",
                limit=1,
            )
            if file_index:
                return file_index
        if legacy_refs.secondary:
            return FileIndex.search(
                [
                    ("active", "=", True),
                    "|",
                    ("business_id", "in", legacy_refs.secondary),
                    ("legacy_pid", "in", legacy_refs.secondary),
                ],
                order="upload_time desc, id desc",
                limit=1,
            )
        return None

    def _online_legacy_attachment_for_refs(self, model: str, res_id: int, legacy_refs: list[str]):
        if not _online_legacy_attachment_fallback_enabled():
            return None
        record = self.env[model].sudo().browse(res_id).exists() if model in self.env else None
        base_url = _online_legacy_base_url_for_record(record)
        for ref in legacy_refs:
            file_info = _fetch_online_legacy_file_by_bill_id(ref, base_url)
            if not file_info:
                continue
            url = str(file_info.get("ATTR_PATH") or "").strip()
            if not url:
                continue
            name = str(file_info.get("ATTR_NAME") or file_info.get("ID") or "历史附件").strip()
            attachment = self.env["ir.attachment"].sudo().search(
                [
                    ("res_model", "=", model),
                    ("res_id", "=", res_id),
                    ("type", "=", "url"),
                    ("url", "=", url),
                ],
                order="id desc",
                limit=1,
            )
            if attachment:
                return attachment
            return self.env["ir.attachment"].sudo().create(
                {
                    "name": name,
                    "res_model": model,
                    "res_id": res_id,
                    "type": "url",
                    "url": url,
                    "mimetype": mimetypes.guess_type(name or url)[0] or "application/octet-stream",
                }
            )
        return None

    def _should_prefer_legacy_attachment_resolution(self, model: str) -> bool:
        if model.startswith("sc.legacy."):
            return True
        if model not in self.env:
            return False
        env_model = self.env[model]
        fields = getattr(env_model, "_fields", {}) or {}
        return bool({"attachment_ref", "legacy_attachment_ref", "raw_payload", "legacy_record_id"} & set(fields))

    def _legacy_attachment_refs(self, record):
        primary_refs: list[str] = []
        secondary_refs: list[str] = []
        fields = getattr(record, "_fields", {}) or {}
        for field in (
            "attachment_ref",
            "attachment_links",
            "legacy_attachment_ref",
            "legacy_line_attachment_ref",
            "line_attachment_ref",
        ):
            if field not in fields:
                continue
            value = getattr(record, field, "")
            if isinstance(value, str):
                primary_refs.extend(_split_legacy_refs(value))
        primary_refs.extend(_legacy_inline_attachment_refs(getattr(record, "raw_payload", "")))
        for field in (
            "legacy_pid",
            "legacy_header_id",
            "legacy_contract_id",
            "legacy_record_id",
            "legacy_source_id",
            "legacy_file_id",
            "contract_no",
            "document_no",
        ):
            if field not in fields:
                continue
            value = getattr(record, field, "")
            if isinstance(value, str):
                secondary_refs.extend(_split_legacy_refs(value))
        primary = list(dict.fromkeys(primary_refs))
        secondary = [ref for ref in dict.fromkeys(secondary_refs) if ref not in set(primary)]
        return _LegacyAttachmentRefs(primary=primary, secondary=secondary)


def _is_empty_param(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _split_legacy_refs(value: str) -> list[str]:
    refs = []
    for part in value.replace("\n", " ").replace("\r", " ").split():
        clean = part.strip().strip(",;|")
        if clean.startswith(LEGACY_FILE_ID_URL_PREFIX):
            clean = clean[len(LEGACY_FILE_ID_URL_PREFIX):].strip()
        if clean and "://" not in clean:
            refs.append(clean)
    return refs


def _legacy_inline_attachment_refs(raw_payload: Any) -> list[str]:
    if not raw_payload:
        return []
    if isinstance(raw_payload, str):
        try:
            payload = json.loads(raw_payload)
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
    elif isinstance(raw_payload, dict):
        payload = raw_payload
    else:
        return []
    refs: list[str] = []
    for key, label_value in payload.items():
        key_text = str(key or "").strip()
        if not key_text.endswith("_FJ"):
            continue
        label_text = str(label_value or "").strip()
        if not LEGACY_ATTACHMENT_LABEL_RE.match(label_text):
            continue
        source_key = key_text[:-3]
        ref = str(payload.get(source_key) or "").strip()
        if ref and "://" not in ref:
            refs.append(ref)
    return list(dict.fromkeys(refs))


def _online_legacy_base_url_for_attachment(attachment) -> str:
    if not attachment or not getattr(attachment, "res_model", "") or not getattr(attachment, "res_id", 0):
        return os.environ.get("SC_ONLINE_LEGACY_BASE_URL", DEFAULT_ONLINE_LEGACY_BASE_URL).rstrip("/")
    try:
        record = attachment.env[attachment.res_model].sudo().browse(attachment.res_id).exists()
    except Exception:
        record = None
    return _online_legacy_base_url_for_record(record)


def _online_legacy_base_url_for_record(record) -> str:
    return os.environ.get("SC_ONLINE_LEGACY_BASE_URL", DEFAULT_ONLINE_LEGACY_BASE_URL).rstrip("/")


def _prefer_online_legacy_attachment_lookup(record) -> bool:
    if not record:
        return False
    try:
        source_table = str(getattr(record, "legacy_source_table", "") or "")
        source_system = str(getattr(record, "source_system", "") or "")
    except Exception:
        return False
    return source_table.startswith("online_legacy:") or source_system.startswith("online_legacy")


def _online_legacy_attachment_fallback_enabled() -> bool:
    value = os.environ.get(LEGACY_ONLINE_ATTACHMENT_FALLBACK_ENV, "0").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _fetch_online_legacy_file_by_bill_id(bill_id: str, base_url: str | None = None) -> dict[str, Any] | None:
    clean = str(bill_id or "").strip()
    if not clean:
        return None
    base_url = (base_url or os.environ.get("SC_ONLINE_LEGACY_BASE_URL", DEFAULT_ONLINE_LEGACY_BASE_URL)).rstrip("/")
    if not base_url:
        return None
    url = f"{base_url}/api/System/FileApi/GetFileByBillId?BillId={clean}"
    try:
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, ValueError, json.JSONDecodeError):
        _logger.exception("online legacy file lookup failed: bill_id=%s", clean)
        return None
    rows = payload.get("Data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("DEL") or "0") not in ("0", "False", "false", ""):
            continue
        if str(row.get("ATTR_PATH") or "").strip():
            return row
    return None


def _is_online_legacy_file_url(url: str) -> bool:
    clean = str(url or "").strip()
    if not clean:
        return False
    base_url = os.environ.get("SC_ONLINE_LEGACY_BASE_URL", DEFAULT_ONLINE_LEGACY_BASE_URL).rstrip("/")
    return bool(base_url) and clean.startswith(f"{base_url}/Api/System/FileApi/ShowFileById/")


def _legacy_file_index_relative_path(file_index) -> str:
    values = [
        str(getattr(file_index, "preview_path", "") or "").strip(),
        str(getattr(file_index, "file_path", "") or "").strip(),
    ]
    values = [value for value in values if value]
    for value in values:
        if _resolve_legacy_file_path(value):
            return value
    return values[0] if values else ""


def _read_online_legacy_file_url(url: str, fallback_name: str = "", fallback_mimetype: str = "") -> dict[str, Any]:
    try:
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=30) as response:
            raw = response.read()
            content_type = response.headers.get_content_type() if response.headers else ""
    except (OSError, URLError):
        _logger.exception("online legacy file read failed: url=%s", url)
        return {"error": True, "code": 502, "message": "历史附件在线读取失败"}
    name = fallback_name or Path(url.split("?", 1)[0]).name or "历史附件"
    mimetype = fallback_mimetype or content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    return {
        "datas": base64.b64encode(raw).decode("ascii"),
        "name": name,
        "mimetype": mimetype,
    }


def _read_remote_legacy_file_path(
    relative_path: str,
    fallback_name: str = "",
    fallback_mimetype: str = "",
    preferred_base_url: str = "",
) -> dict[str, Any]:
    base_urls = _legacy_file_http_base_urls(preferred_base_url)
    if not base_urls:
        return {"error": True}
    clean = str(relative_path or "").strip().replace("\\", "/").lstrip("/")
    path_candidates = [clean]
    if clean.startswith("UploadFile/"):
        path_candidates.append(clean[len("UploadFile/"):])
    elif clean and not clean.startswith(("http://", "https://")):
        path_candidates.append("UploadFile/" + clean)
    if clean.startswith("~/"):
        without_home = clean[2:]
        path_candidates.append(without_home)
        if without_home.startswith("File_New/"):
            path_candidates.append("OldSystem/" + without_home)
            path_candidates.append("UploadFile/OldSystem/" + without_home)
    if clean.startswith("File_New/"):
        path_candidates.append("OldSystem/" + clean)
        path_candidates.append("UploadFile/OldSystem/" + clean)
    path_candidates = [item for item in dict.fromkeys(path_candidates) if item]
    last_url = ""
    for base_url in base_urls:
        for candidate in path_candidates:
            quoted = "/".join(quote(part) for part in candidate.split("/") if part)
            url = urljoin(base_url.rstrip("/") + "/", quoted)
            last_url = url
            try:
                request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(request, timeout=30) as response:
                    raw = response.read()
                    content_type = response.headers.get_content_type() if response.headers else ""
            except (OSError, URLError):
                continue
            name = fallback_name or Path(candidate).name or "历史附件"
            mimetype = fallback_mimetype or content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
            return {
                "datas": base64.b64encode(raw).decode("ascii"),
                "name": name,
                "mimetype": mimetype,
            }
    _logger.warning("remote legacy file read failed: last_url=%s", last_url)
    return {"error": True, "code": 404, "message": "历史附件文件不存在"}


def _legacy_file_http_base_urls(preferred_base_url: str = "") -> list[str]:
    raw = str(os.environ.get("SC_LEGACY_FILE_HTTP_BASE") or "").strip()
    values: list[str] = []
    for item in raw.replace("\n", ",").replace("\r", ",").split(","):
        clean = item.strip().rstrip("/")
        if clean:
            values.append(clean)
    preferred = str(preferred_base_url or "").strip().rstrip("/")
    if preferred:
        values.append(preferred)
    values.extend(DEFAULT_LEGACY_FILE_HTTP_BASE_URLS)
    return list(dict.fromkeys(values))


def _legacy_file_roots():
    raw = os.environ.get("SC_LEGACY_FILE_ROOTS") or os.environ.get("LEGACY_FILE_ROOTS") or ""
    roots = []
    for item in raw.replace(",", os.pathsep).split(os.pathsep):
        item = item.strip()
        if item:
            roots.append(Path(item))
    roots.extend(Path(item) for item in DEFAULT_LEGACY_FILE_ROOTS)
    deduped = []
    seen = set()
    for root in roots:
        marker = str(root)
        if marker not in seen:
            seen.add(marker)
            deduped.append(root)
    return deduped


def _resolve_legacy_file_path(relative_path: str):
    clean = relative_path.replace("\\", "/").lstrip("/")
    if not clean or ".." in Path(clean).parts:
        return None
    candidates = [clean]
    if clean.startswith("UploadFile/UserFile/"):
        candidates.append(clean[len("UploadFile/"):])
    if clean.startswith("~/"):
        without_home = clean[2:]
        candidates.append(without_home)
        if without_home.startswith("File_New/"):
            candidates.append("OldSystem/" + without_home)
            candidates.append("UploadFile/OldSystem/" + without_home)
    if clean.startswith("File_New/"):
        candidates.append("OldSystem/" + clean)
        candidates.append("UploadFile/OldSystem/" + clean)
    for root in _legacy_file_roots():
        root_resolved = root.resolve()
        for candidate in candidates:
            full_path = (root_resolved / candidate).resolve()
            try:
                full_path.relative_to(root_resolved)
            except ValueError:
                continue
            if full_path.is_file():
                return full_path
    return None
