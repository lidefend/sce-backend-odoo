"""Explicit tenant configuration commands; no independent HTTP execution path."""
from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from ..services.scene_template_service import SceneTemplateService
from ..services.configuration_pack_service import ConfigurationPackService


class _ConfigurationPackHandler(BaseIntentHandler):
    EXECUTION_FAMILY = "configuration_lifecycle"
    REQUIRED_GROUPS = ["smart_core.group_smart_core_business_config_admin"]
    ACL_MODE = "explicit_check"
    SOURCE_KIND = "tenant_scene_pack_configuration"
    SOURCE_AUTHORITIES = ("sc.scene", "sc.capability", "sc.pack.registry", "sc.pack.installation", "ir.model.access", "ir.rule")
    NO_BUSINESS_FACT_AUTHORITY = True
    MACHINE_ACCESS = "deny"
    NON_IDEMPOTENT_ALLOWED = "Explicit configuration lifecycle, protected by native actor permission and the request transaction"


class SceneTemplateExportHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'scene.template.export'
    EXECUTION_POLICIES = ('read_subject_mutation',)

    def handle(self, payload=None, ctx=None):
        return SceneTemplateService(self.env).export_scenes(self.params)

class SceneTemplateImportHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'scene.template.import'
    EXECUTION_POLICIES = ('write',)

    def handle(self, payload=None, ctx=None):
        return SceneTemplateService(self.env).import_scenes(self.params)

class ConfigurationPackPublishHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'pack.publish'
    EXECUTION_POLICIES = ('write',)

    def handle(self, payload=None, ctx=None):
        return ConfigurationPackService(self.env).publish_pack(self.params)

class ConfigurationPackCatalogHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'pack.catalog'
    EXECUTION_POLICIES = ('read',)
    REQUIRED_GROUPS = ["smart_construction_core.group_sc_internal_user"]

    def handle(self, payload=None, ctx=None):
        return ConfigurationPackService(self.env).catalog(self.params)

class ConfigurationPackInstallHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'pack.install'
    EXECUTION_POLICIES = ('write',)

    def handle(self, payload=None, ctx=None):
        return ConfigurationPackService(self.env).install_pack(self.params)

class ConfigurationPackUpgradeHandler(_ConfigurationPackHandler):
    INTENT_TYPE = 'pack.upgrade'
    EXECUTION_POLICIES = ('write',)

    def handle(self, payload=None, ctx=None):
        return ConfigurationPackService(self.env).upgrade_pack(self.params)


class ConfigurationPackBatchUpgradeHandler(_ConfigurationPackHandler):
    INTENT_TYPE = "pack.batch_upgrade"
    EXECUTION_POLICIES = ('write',)

    def handle(self, payload=None, ctx=None):
        from odoo.exceptions import AccessError
        requested = self.params.get("company_ids") or [self.env.company.id]
        if (not isinstance(requested, list) or any(type(value) is not int for value in requested)
                or not set(requested).issubset(set(self.env.user.company_ids.ids))):
            raise AccessError("Batch configuration companies must belong to the actor")
        results = []
        for company_id in dict.fromkeys(requested):
            params = {key: value for key, value in self.params.items() if key != "company_ids"}
            result = self.execute_intent("pack.upgrade", payload={"params": params},
                                         context={"allowed_company_ids": [company_id]})
            results.append({"company_id": company_id, "result": result})
            if result.get("ok") is not True:
                return {"ok": False, "error": result.get("error"), "code": result.get("code", 400),
                        "data": {"results": results}}
        return {"ok": True, "data": {"results": results}}


class SceneConfigurationAuditHandler(_ConfigurationPackHandler):
    INTENT_TYPE = "scene.audit.search"
    EXECUTION_POLICIES = ('read',)

    def handle(self, payload=None, ctx=None):
        return SceneTemplateService(self.env).audit_search(self.params)
