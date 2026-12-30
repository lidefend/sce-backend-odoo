# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError


_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _inherit = "res.company"
    _sc_readonly_navigation_button_methods = {"action_sc_open_enterprise_profile"}

    vat = fields.Char(string="统一社会信用代码")

    sc_cost_from_account_move = fields.Boolean(
        string="成本台账来源：凭证",
        default=True,
    )
    sc_cost_from_purchase = fields.Boolean(
        string="成本台账来源：采购",
        default=False,
    )
    sc_cost_from_stock = fields.Boolean(
        string="成本台账来源：入库",
        default=False,
    )
    sc_default_payment_terms = fields.Selection(
        [
            ("net30", "账期 30 天"),
            ("net60", "账期 60 天"),
            ("advance", "预付款"),
            ("custom", "自定义"),
        ],
        string="默认付款条件",
        required=True,
        default="net30",
        help="新建采购、销售等业务单据时默认采用的付款条件。",
    )

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        profile = self.env.ref(
            "smart_construction_core.view_sc_enterprise_company_form", raise_if_not_found=False)
        if profile and view == profile:
            # Odoo's company root delegation rewrites readonly attributes. Keep
            # stronger static restrictions from this native profile declaration;
            # the view remains the only maintained field-policy authority.
            declared = profile._get_combined_arch()
            readonly_names = {node.get("name") for node in declared.iter("field")
                              if node.get("readonly") in ("1", "True", "true")}
            for node in arch.iter("field"):
                if node.get("name") in readonly_names:
                    node.set("readonly", "1")
        return arch, view

    def _sc_check_tenant_owner_company_scope(self):
        user = self.env.user
        if user._sc_is_tenant_owner() and not set(self.ids) <= set(user._sc_authorized_company_ids()):
            raise AccessError(_("目标公司不在当前租户的授权范围内。"))

    def action_sc_open_enterprise_profile(self):
        """Open the native maintenance form for the current company."""
        self.ensure_one()
        if (
            not self.env.su
            and not self.env.user.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
        ):
            raise AccessError(_("只有业务配置管理员可以维护企业信息。"))
        if self != self.env.company:
            raise AccessError(_("只能维护当前公司的企业资料，请先切换公司。"))
        self._sc_check_tenant_owner_company_scope()
        self.check_access_rights("read")
        self.check_access_rule("read")
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "smart_construction_core.action_sc_enterprise_company"
        )
        view = self.env.ref(
            "smart_construction_core.view_sc_enterprise_company_form"
        )
        action.update({
            "name": _("企业信息"),
            "res_id": self.id,
            "view_mode": "form",
            "views": [(view.id, "form")],
            "domain": [("id", "=", self.id)],
            "context": {"create": False, "delete": False},
            "entry_intent": "explicit_edit",
            "target": "current",
        })
        return action

    def action_sc_document_layout(self, document_layout=None):
        """Delegate only current-company layout settings, never arbitrary company writes."""
        from odoo.addons.smart_core.core.document_layout import company_document_layout

        self.ensure_one()
        if (self != self.env.company or not self.env.user.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin")):
            raise AccessError(_("仅业务配置管理员可设置当前企业的打印样式。"))
        self._sc_check_tenant_owner_company_scope()
        self.check_access_rights("write")
        self.check_access_rule("write")
        return company_document_layout(self, document_layout)

    def write(self, vals):
        if not self.env.su:
            self._sc_check_tenant_owner_company_scope()
        if (not self.env.su
                and self.env.user.has_group("smart_construction_core.group_sc_cap_business_config_admin")
                and not self.env.user.has_group("base.group_system")):
            profile_fields = {"name", "vat", "phone", "email", "website", "country_id",
                              "state_id", "city", "street", "street2", "zip"}
            if set(vals) - profile_fields:
                raise AccessError(_("企业初始化仅允许维护企业基本资料。"))
            if any(company != self.env.company for company in self):
                raise AccessError(_("只能维护当前公司的企业资料，请先切换公司。"))
            # Odoo stores several company profile fields on the company partner.
            # The business-configuration role owns this bounded profile update,
            # but not a general partner-management ACL. Complete the already
            # authorized company write in the same command scope.
            return super(ResCompany, self.sudo()).write(vals)
        parameter_fields = {
            "sc_default_payment_terms", "sc_cost_from_account_move",
            "sc_cost_from_purchase", "sc_cost_from_stock",
        }
        if not self.env.su and parameter_fields.intersection(vals):
            raise AccessError(_("请通过系统参数变更集发布或回滚参数。"))
        return super().write(vals)

    @api.constrains(
        "sc_cost_from_account_move",
        "sc_cost_from_purchase",
        "sc_cost_from_stock",
    )
    def _check_single_cost_fact_authority(self):
        for company in self:
            if sum(
                bool(value)
                for value in (
                    company.sc_cost_from_account_move,
                    company.sc_cost_from_purchase,
                    company.sc_cost_from_stock,
                )
            ) > 1:
                raise ValidationError(_("每家公司只能启用凭证、采购或入库中的一个成本事实来源。"))

    @api.model
    def _sc_ensure_cny_currency(self):
        """Keep the product RMB-only for business users on install and upgrade."""
        currency = self.env.ref("base.CNY", raise_if_not_found=False)
        if not currency:
            return False
        currency.sudo().active = True
        for company in self.sudo().search([]):
            if company.currency_id == currency:
                continue
            # Odoo forbids changing a company's currency after journal items
            # exist.  Product upgrades must preserve those accounting facts
            # instead of making the whole module migration fail.
            has_journal_items = bool(
                self.env["account.move.line"].sudo().search_count(
                    [("company_id", "=", company.id)], limit=1
                )
            )
            if has_journal_items:
                _logger.warning(
                    "Keep company %s currency %s: journal items already exist; "
                    "automatic CNY migration is unsafe.",
                    company.display_name,
                    company.currency_id.display_name,
                )
                continue
            _logger.info("Set company %s currency to CNY.", company.display_name)
            company.currency_id = currency
        return True
