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
        index=True,
        copy=False,
        help='企业扩展字典的归属公司；产品标准保持为空。',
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
            "DROP INDEX IF EXISTS sc_dictionary_code_type_scope_uniq"
        )
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS sc_dictionary_code_type_scope_company_uniq
                ON sc_dictionary (
                    type, code, scope_type,
                    COALESCE(scope_ref, ''),
                    COALESCE(company_id, 0)
                )
            """
        )

    def _sc_is_product_maintainer(self):
        return self.env.su or self.env.user.has_group("base.group_system")

    def _sc_companies_from_reference(self, reference):
        value = str(reference or "").strip()
        if not value.isdigit():
            return self.env["res.company"]
        return self.env["res.company"].sudo().browse(int(value)).exists()

    def _sc_normalize_scope(self, values, default_company_id):
        normalized = dict(values)
        scope_type = normalized.get("scope_type") or "company"
        scope_ref = str(normalized.get("scope_ref") or "").strip()
        company_value = normalized.get("company_id") or False
        normalized["scope_type"] = scope_type

        if scope_type == "global":
            normalized["scope_ref"] = False
            normalized["company_id"] = False
            return normalized

        if scope_type == "company":
            referenced = self._sc_companies_from_reference(scope_ref)
            if company_value:
                company = self.env["res.company"].sudo().browse(
                    int(company_value)
                ).exists()
                if not company:
                    raise AccessError("公司范围字典必须指向有效的允许公司。")
                if referenced and referenced != company:
                    raise AccessError("公司范围和归属企业必须指向同一家公司。")
            else:
                company = referenced
            if not company:
                company = self.env["res.company"].sudo().browse(
                    int(company_value or default_company_id)
                ).exists()
            if not company:
                raise AccessError("公司范围字典必须指定有效的归属公司。")
            normalized["company_id"] = company.id
            normalized["scope_ref"] = str(company.id)
            return normalized

        if scope_type == "role":
            if not scope_ref:
                raise AccessError("角色范围字典必须指定角色编码。")
            company = self.env["res.company"].sudo().browse(
                int(company_value or default_company_id)
            ).exists()
            if not company:
                raise AccessError("角色范围字典必须指定有效的归属公司。")
            normalized["company_id"] = company.id
            normalized["scope_ref"] = scope_ref
            return normalized

        return normalized

    def _sc_validate_enterprise_scope(self, values, record=None):
        scope_type = values.get(
            "scope_type", record.scope_type if record else "company"
        )
        company_id = values.get(
            "company_id", record.company_id.id if record else False
        )
        scope_ref = str(
            values.get(
                "scope_ref",
                record.scope_ref if record else "",
            )
            or ""
        ).strip()
        allowed = set(self.env.companies.ids)
        if scope_type not in {"company", "role"} or company_id not in allowed:
            raise AccessError(
                "企业配置管理员只能维护当前允许公司的公司或角色范围字典。"
            )
        if scope_type == "company" and scope_ref != str(company_id):
            raise AccessError("公司范围和归属企业必须指向同一家公司。")
        if scope_type == "role":
            role_exists = self.env["sc.business.role"].sudo().search_count([
                ("company_id", "=", company_id),
                ("code", "=", scope_ref),
            ], limit=1)
            if not role_exists:
                raise AccessError("角色范围必须绑定归属公司内已存在的角色编码。")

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
                values = self._sc_normalize_scope(
                    values,
                    default_company_id=self.env.company.id,
                )
                self._sc_validate_enterprise_scope(values)
            elif values.get("is_product_default"):
                values["scope_type"] = "global"
                values["scope_ref"] = False
                values["company_id"] = False
            else:
                values = self._sc_normalize_scope(
                    values,
                    default_company_id=self.env.company.id,
                )
            normalized.append(values)
        return super().create(normalized)

    def write(self, values):
        maintainer = self._sc_is_product_maintainer()
        prepared = []
        for record in self:
            if "is_product_default" in values:
                if not maintainer:
                    raise AccessError("产品标准来源不能由企业配置修改。")
            elif not maintainer and record.is_product_default:
                raise AccessError("产品标准字典只能由产品发布管理维护。")
            if (
                not maintainer
                and not record.company_id
                and str(record.scope_type or "").strip() != "global"
            ):
                raise AccessError("归属待核实的企业字典只能由产品维护。")

            merged = dict(values)
            for field_name in ("scope_type", "scope_ref", "company_id"):
                if field_name not in merged:
                    current = record[field_name]
                    merged[field_name] = current.id if field_name == "company_id" else current
            product_default = merged.get(
                "is_product_default",
                record.is_product_default,
            )
            if product_default:
                merged["scope_type"] = "global"
                merged["scope_ref"] = False
                merged["company_id"] = False
            else:
                merged = self._sc_normalize_scope(
                    merged,
                    default_company_id=(
                        record.company_id.id or self.env.company.id
                    ),
                )
            if not maintainer:
                self._sc_validate_enterprise_scope(merged, record)
                if "is_product_default" in values:
                    raise AccessError("产品标准来源不能由企业配置修改。")

            record_values = dict(values)
            for field_name in ("scope_type", "scope_ref", "company_id"):
                record_values[field_name] = merged[field_name]
            prepared.append((record, record_values))

        for record, record_values in prepared:
            super(ScDictionary, record).write(record_values)
        return True

    def unlink(self):
        if not self._sc_is_product_maintainer():
            if any(self.mapped("is_product_default")):
                raise AccessError("产品标准字典不能由企业配置删除。")
            if any(
                not record.company_id
                and str(record.scope_type or "").strip() != "global"
                for record in self
            ):
                raise AccessError("归属待核实的企业字典不能由企业配置删除。")
        return super().unlink()
