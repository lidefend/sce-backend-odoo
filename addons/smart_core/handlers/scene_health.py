# -*- coding: utf-8 -*-
import time
from datetime import datetime

from ..core.base_handler import BaseIntentHandler
from ..core.contract_version_negotiation import with_internal_client_contract
from ..core.request_params import parse_bool, parse_non_negative_int, parse_positive_int
from ..governance.scene_drift_engine import build_scene_health_payload
from .system_init import SystemInitHandler


class SceneHealthHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "scene.health"
    DESCRIPTION = "Scene health dashboard contract"
    VERSION = "1.0.0"
    REQUIRED_GROUPS = []
    SOURCE_KIND = "scene_delivery_health_projection"
    SOURCE_AUTHORITIES = ("system.init", "sc.scene", "sc.capability", "ui_base_contract_asset")
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls):
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def _err(self, code, message):
        return {
            "status": "error",
            "ok": False,
            "code": code,
            "error": {"code": code, "message": message},
            "data": None,
            "meta": {
                "intent": self.INTENT_TYPE,
                "source_kind": self.SOURCE_KIND,
                "source_authorities": list(self.SOURCE_AUTHORITIES),
                "source_authority": self.source_authority_contract(),
            },
        }

    def _parse_since(self, raw):
        if not raw:
            return None
        try:
            txt = str(raw).strip()
            if txt.endswith("Z"):
                txt = txt[:-1] + "+00:00"
            return datetime.fromisoformat(txt)
        except Exception:
            return None

    def _entry_ts(self, entry):
        if not isinstance(entry, dict):
            return None
        raw = entry.get("created_at") or entry.get("ts") or entry.get("timestamp")
        if not raw:
            return None
        try:
            txt = str(raw).strip()
            if txt.endswith("Z"):
                txt = txt[:-1] + "+00:00"
            return datetime.fromisoformat(txt)
        except Exception:
            return None

    def _apply_window_and_paging(self, items, since_dt, limit, offset):
        rows = list(items or [])
        if since_dt is not None:
            rows = [row for row in rows if (self._entry_ts(row) is None or self._entry_ts(row) >= since_dt)]
        start = max(0, offset)
        end = start + max(1, limit)
        return rows[start:end]

    def handle(self, payload=None, ctx=None):
        payload = payload or {}
        params = payload.get("params") if isinstance(payload, dict) else None
        if not isinstance(params, dict):
            params = payload if isinstance(payload, dict) else {}
        params = with_internal_client_contract(params)
        ts0 = time.time()

        init_handler = SystemInitHandler(
            self.env,
            self.su_env,
            self.request,
            context=self.context,
            payload={"params": params},
        )
        init_result = init_handler.handle(payload={"params": params}, ctx=ctx)
        init_ok = init_result.ok if hasattr(init_result, "ok") else init_result.get("ok")
        if not init_ok:
            error = init_result.error if hasattr(init_result, "error") else init_result.get("error")
            error = error if isinstance(error, dict) else {}
            code = error.get("code") or 502
            try:
                code = int(code)
            except (TypeError, ValueError):
                code = 502
            return self._err(
                code,
                "场景健康检查上游初始化失败：%s"
                % str(error.get("message") or error.get("reason_code") or "system.init failed"),
            )
        init_data = (
            init_result.data
            if hasattr(init_result, "data")
            else init_result.get("data")
            if isinstance(init_result, dict)
            else {}
        )
        if not isinstance(init_data, dict):
            init_data = {}

        company_id, company_error = parse_positive_int(params.get("company_id"), allow_empty=True)
        if company_error:
            return self._err(400, "company_id 无效")

        trace_id = ""
        try:
            trace_id = str((self.context or {}).get("trace_id") or "")
        except Exception:
            trace_id = ""
        data = build_scene_health_payload(init_data, trace_id=trace_id, company_id=company_id)
        mode = str(params.get("mode") or "summary").strip().lower()
        if mode not in {"summary", "full"}:
            mode = "summary"
        limit, limit_error = parse_positive_int(params.get("limit"), allow_empty=True)
        if limit_error:
            return self._err(400, "limit 无效")
        limit = limit or 50
        offset, offset_error = parse_non_negative_int(params.get("offset"), allow_empty=True)
        if offset_error:
            return self._err(400, "offset 无效")
        offset = offset or 0
        since_dt = self._parse_since(params.get("since"))

        details = data.get("details") if isinstance(data.get("details"), dict) else {}
        for key in ("resolve_errors", "drift", "debt"):
            if isinstance(details.get(key), list):
                details[key] = self._apply_window_and_paging(details.get(key), since_dt, limit, offset)
        data["details"] = details

        with_details = parse_bool(params.get("with_details"), True)
        if mode == "summary" or not with_details:
            data.pop("details", None)
        data["query"] = {
            "mode": mode,
            "limit": limit,
            "offset": offset,
            "since": params.get("since"),
        }

        return {
            "status": "success",
            "ok": True,
            "data": data,
            "meta": {
                "intent": self.INTENT_TYPE,
                "elapsed_ms": int((time.time() - ts0) * 1000),
                "source_kind": self.SOURCE_KIND,
                "source_authorities": list(self.SOURCE_AUTHORITIES),
                "source_authority": self.source_authority_contract(),
            },
        }
