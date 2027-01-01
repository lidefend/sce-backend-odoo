# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError


class ScDictionary(models.Model):
    """
    全局业务字典:
      - project_type  项目类型
      - cost_item     成本项
      - uom           计量单位
      - doc_type      工程资料大类
      - doc_subtype   工程资料细类
      - expense_type  费用类别
      - contract_type     合同方向（收入/支出）
      - contract_category 合同类别（施工、监理、材料采购等）
      - expense_contract_category 支出合同分类（材料、劳务、机械等）
      - settlement_stage  结算阶段（计划、申报、审核、定案等）
    """
    _name = 'sc.dictionary'
    _description = 'Smart Construction Dictionary'
    _order = 'type, sequence, name'

    name = fields.Char('名称', required=True)
    code = fields.Char('编码', help='可选业务编码')

    type = fields.Selection([
        ('project_type', '项目类型'),
        ('project_category', '项目类别'),
        ('cost_item', '成本项'),
        ('uom', '计量单位'),
        ('doc_type', '工程资料大类'),
        ('doc_subtype', '工程资料细类'),
        ('expense_type', '费用类别'),
        ('fee_type', '规费类别'),
        ('tax_type', '税种'),
        ('contract_type', '合同方向'),
        ('contract_category', '合同类别'),
        ('expense_contract_category', '支出合同分类'),
        ('settlement_stage', '结算阶段'),
        ('role_entry', '角色入口配置'),
        ('home_block', '首页区块配置'),
    ], string='字典类型', required=True, index=True)

    scope_type = fields.Selection([
        ('global', '全局'),
        ('company', '公司'),
        ('role', '角色'),
    ], string='作用范围', default='company', required=True, index=True)
    scope_ref = fields.Char('范围标识', index=True)
    company_id = fields.Many2one(
        'res.company',
        string='归属企业',
        compute='_sc_compute_company_id',
        store=True,
        readonly=True,
        index=True,
        help='公司范围字典的派生归属，用于企业配置隔离；产品标准的公司为空。',
    )
    value_json = fields.Json('配置值', default=dict)
    sequence = fields.Integer('排序', default=10)
    active = fields.Boolean('启用', default=True)
    is_product_default = fields.Boolean(
        '产品标准',
        index=True,
        readonly=True,
        copy=False,
        help='由产品交付并随版本维护；企业只能扩展自己的字典记录。',
    )

    def init(self):
        super().init()
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS sc_dictionary_code_type_scope_uniq
                ON sc_dictionary (type, code, scope_type, COALESCE(scope_ref, ''))
            """
        )

    def _sc_is_product_maintainer(self):
        return self.env.su or self.env.user.has_group("base.group_system")

    @api.depends("scope_type", "scope_ref")
    def _sc_compute_company_id(self):
        Company = self.env["res.company"].sudo()
        for record in self:
            company_id = False
            if record.scope_type == "company" and (record.scope_ref or "").isdigit():
                company_id = Company.search([("id", "=", int(record.scope_ref))], limit=1).id
            record.company_id = company_id or False

    def _sc_validate_enterprise_scope(self, values, record=None):
        scope_type = values.get("scope_type", record.scope_type if record else "company")
        scope_ref = values.get(
            "scope_ref",
            record.scope_ref if record else str(self.env.company.id),
        )
        allowed = {str(company_id) for company_id in self.env.companies.ids}
        if scope_type != "company" or str(scope_ref or "") not in allowed:
            raise AccessError("企业配置管理员只能维护当前允许公司的公司范围字典。")

    @api.model_create_multi
    def create(self, vals_list):
        maintainer = self._sc_is_product_maintainer()
        normalized = []
        for raw_values in vals_list:
            values = dict(raw_values)
            if not maintainer:
                if values.get("is_product_default"):
                    raise AccessError("产品标准字典只能由产品发布管理维护。")
                values["is_product_default"] = False
                values.setdefault("scope_type", "company")
                values.setdefault("scope_ref", str(self.env.company.id))
                self._sc_validate_enterprise_scope(values)
            elif values.get("is_product_default"):
                values["scope_type"] = "global"
                values["scope_ref"] = False
            normalized.append(values)
        return super().create(normalized)

    def write(self, values):
        if not self._sc_is_product_maintainer():
            if "is_product_default" in values:
                raise AccessError("产品标准来源不能由企业配置修改。")
            if any(self.mapped("is_product_default")):
                raise AccessError("产品标准字典只能由产品发布管理维护。")
            for record in self:
                record._sc_validate_enterprise_scope(values, record)
        return super().write(values)

    def unlink(self):
        if not self._sc_is_product_maintainer() and any(
            self.mapped("is_product_default")
        ):
            raise AccessError("产品标准字典不能由企业配置删除。")
        return super().unlink()
