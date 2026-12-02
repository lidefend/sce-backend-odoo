"""P0-only platform capability catalog intent."""

from __future__ import annotations

from odoo.exceptions import AccessError

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.core.platform_capability_catalog import (
    build_platform_capability_catalog,
)
from odoo.addons.smart_core.security.platform_admin import platform_control_scope


class PlatformCapabilityCatalogHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "platform_operation"
    INTENT_TYPE = "platform.capability.catalog"
    DESCRIPTION = "Project P0 platform capabilities for the verified platform audience"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = []
    ACL_MODE = "explicit_check"

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": "platform_capability_catalog_projection",
            "authorities": [
                "smart_core.core.platform_duty_contract",
                "smart_core.security.platform_admin",
            ],
            "formal_product_layer": "P0",
            "projection_only": True,
            "supports_industry_module": False,
            "runtime_carrier": "smart_core.handlers.platform_capability_catalog",
        }

    def _check_permissions(self):
        decision = platform_control_scope(self.env.user, env=self.env)
        if not decision.get("is_platform_control_admin"):
            raise AccessError("PERMISSION_DENIED: platform capability catalog requires platform control")
        self.authorization_decision = decision
        return True

    def handle(self, payload=None, ctx=None):
        decision = getattr(self, "authorization_decision", {})
        catalog = build_platform_capability_catalog(
            is_platform_control_admin=bool(decision.get("is_platform_control_admin")),
            namespace_id=decision.get("namespace_id"),
        )
        return {
            "ok": True,
            "data": {
                **catalog,
                "success": True,
                "reason_code": "OK",
            },
            "meta": {
                "intent": self.INTENT_TYPE,
                "source_authority": self.source_authority_contract(),
            },
        }
