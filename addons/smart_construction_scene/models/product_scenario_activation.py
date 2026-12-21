# -*- coding: utf-8 -*-
"""Native company-scoped enablement for published product scenarios."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.smart_construction_core.services.product_menu_source import (
    center_identity_contract,
    stable_center_key,
)
from odoo.addons.smart_construction_core.services.scenario_surface_projection import build_menu_index, load_runtime_surface
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    BUSINESS_SCOPE,
    business_key,
    company_delivery_selection,
)
from odoo.addons.smart_construction_scene.services.tenant_scene_activation import (
    published_business_scene_keys,
    read_tenant_enablement,
    resolve_product_released,
    write_tenant_enablement,
)


class ScProductScenario(models.Model):
    _inherit = "sc.product.scenario"

    # These commands protect the company decision in the method itself.
    # The product catalog record only supplies the read-authorized identity.
    _sc_read_scoped_button_methods = (
        "action_enable_for_company",
        "action_disable_for_company",
    )

    sc_enablement_center = fields.Selection(
        selection=lambda self: [
            (center["stable_key"], center["name"]) for center in center_identity_contract()["centers"]
        ],
        string="业务中心",
        compute="_compute_enablement_center",
        store=True,
    )
    sc_product_released = fields.Boolean(
        string="产品已发布",
        compute="_compute_company_enablement_facts",
    )
    sc_product_release_label = fields.Char(
        string="产品状态",
        compute="_compute_company_enablement_facts",
    )
    sc_company_enabled = fields.Boolean(
        string="企业已启用",
        compute="_compute_company_enablement_facts",
    )
    sc_company_status_label = fields.Char(
        string="企业状态",
        compute="_compute_company_enablement_facts",
    )

    @api.depends("owner_center")
    def _compute_enablement_center(self):
        for scenario in self:
            scenario.sc_enablement_center = stable_center_key(scenario.owner_center) or False

    @api.depends("active", "code")
    @api.depends_context("company")
    def _compute_company_enablement_facts(self):
        published = published_business_scene_keys(self.env)
        released_keys = {
            business_key(scenario.code) for scenario in self
            if scenario.active and business_key(scenario.code) in published
        }
        surface = load_runtime_surface(self.env)
        enabled_by_key, choices, _index = company_delivery_selection(
            self.env, self.env.company.id, surface, build_menu_index(surface),
        )
        for scenario in self:
            key = business_key(scenario.code)
            released = scenario.active and key in released_keys
            enabled = released and enabled_by_key.get(scenario.code, False)
            scenario.sc_product_released = released
            scenario.sc_product_release_label = _("已发布") if released else _("未发布")
            scenario.sc_company_enabled = enabled
            choice = choices.get(key)
            if not released:
                status = _("待发布")
            elif choice is False:
                status = _("企业已停用")
            elif not enabled:
                status = _("当前未生效")
            elif choice is True:
                status = _("企业已启用")
            else:
                status = _("默认启用")
            scenario.sc_company_status_label = status

    def _ensure_company_enablement_administrator(self):
        if not self.env.user.has_group(
            "smart_construction_core.group_sc_cap_business_config_admin"
        ):
            raise AccessError(_("只有企业业务配置管理员可以调整企业场景启停。"))

    def _set_company_enablement(self, enabled):
        self.ensure_one()
        self._ensure_company_enablement_administrator()
        self.check_access_rights("read")
        self.check_access_rule("read")
        if (self.enablement_scope or BUSINESS_SCOPE) != BUSINESS_SCOPE:
            raise UserError(_("请通过该配置场景对应的配置入口办理。"))
        company = self.env.company
        if company.id not in self.env.user._sc_authorized_company_ids():
            raise AccessError(_("当前企业不在用户允许的公司范围内。"))
        stored_key = business_key(self.code)
        if enabled and not resolve_product_released(stored_key, env=self.env):
            raise UserError(_("该业务场景尚未发布，当前企业不能启用。"))
        write_tenant_enablement(self.env, company.id, stored_key, bool(enabled))
        readback = read_tenant_enablement(self.env, company.id, stored_key)
        if readback is not bool(enabled):
            raise UserError(_("企业场景启停写入后回读不一致。"))
        self.invalidate_recordset([
            "sc_product_released",
            "sc_product_release_label",
            "sc_company_enabled",
            "sc_company_status_label",
        ])
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_enable_for_company(self):
        return self._set_company_enablement(True)

    def action_disable_for_company(self):
        return self._set_company_enablement(False)
