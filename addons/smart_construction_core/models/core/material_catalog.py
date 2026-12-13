# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


_MATERIAL_PRODUCT_BINDING_TOKEN = object()


class ScMaterialCatalog(models.Model):
    _name = "sc.material.catalog"
    _description = "材料档案"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "code, id"

    name = fields.Char(string="材料名称", required=True, index=True, tracking=True)
    code = fields.Char(string="材料编码", index=True, tracking=True)
    category_id = fields.Many2one("product.category", string="材料分类", index=True, ondelete="set null")
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="restrict",
    )
    project_id = fields.Many2one("project.project", string="项目", index=True, ondelete="set null")
    spec_model = fields.Char(string="规格型号", index=True)
    uom_id = fields.Many2one(
        "uom.uom",
        string="库存单位",
        required=True,
        index=True,
        tracking=True,
        ondelete="restrict",
    )
    uom_po_id = fields.Many2one(
        "uom.uom",
        string="采购单位",
        required=True,
        index=True,
        tracking=True,
        ondelete="restrict",
    )
    product_id = fields.Many2one(
        "product.product",
        string="库存产品",
        index=True,
        readonly=True,
        copy=False,
        ondelete="restrict",
        help="由材料档案自动维护的原生产品身份；材料规格变化时保持一一对应。",
    )
    planned_price = fields.Float(string="计划价")
    internal_price = fields.Float(string="内部价")
    depth = fields.Char(string="层级", index=True)
    pinyin = fields.Char(string="拼音")
    short_pinyin = fields.Char(string="拼音简码")
    remark = fields.Text(string="备注")
    source_origin = fields.Selection(
        [("manual", "新系统登记"), ("legacy", "历史迁移")],
        string="来源",
        default="manual",
        required=True,
        index=True,
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_catalog_attachment_rel",
        "material_catalog_id",
        "attachment_id",
        string="附件",
    )
    active = fields.Boolean(string="有效", default=True, index=True)

    _sql_constraints = [
        (
            "unique_material_catalog_product",
            "unique(product_id)",
            "每个原生产品只能关联一个材料档案。",
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "product_id" in vals and not self.env.user._is_superuser():
                raise UserError(_("材料档案不能绑定由业务用户指定的原生产品。"))
            if not vals.get("uom_po_id") and vals.get("uom_id"):
                vals["uom_po_id"] = vals["uom_id"]
        records = super().create(vals_list)
        records._sync_native_product_from_catalog()
        return records

    def write(self, vals):
        if (
            "product_id" in vals
            and self.env.context.get("sc_material_product_binding_token")
            is not _MATERIAL_PRODUCT_BINDING_TOKEN
        ):
            raise UserError(_("材料档案不能由业务用户指定、替换或清空原生产品身份。"))
        sync_product = bool(
            {
                "name",
                "code",
                "category_id",
                "company_id",
                "spec_model",
                "uom_id",
                "uom_po_id",
                "active",
            }
            & set(vals)
        )
        result = super(
            ScMaterialCatalog,
            self.with_context(skip_material_product_identity_check=True),
        ).write(vals)
        if sync_product:
            self._sync_native_product_from_catalog()
            self._check_native_product_identity()
        return result

    def _native_product_name(self):
        self.ensure_one()
        return " / ".join(
            value for value in (self.name, self.spec_model) if value
        ) or self.code or _("材料")

    def _native_product_code(self):
        self.ensure_one()
        return self.code or "SC-MAT-%s" % self.id

    def _native_product_vals(self):
        self.ensure_one()
        vals = {
            "name": self._native_product_name(),
            "default_code": self._native_product_code(),
            "type": "product",
            "uom_id": self.uom_id.id,
            "uom_po_id": self.uom_po_id.id,
            "company_id": self.company_id.id,
            "purchase_ok": True,
            "sale_ok": False,
            "active": self.active,
        }
        if self.category_id:
            vals["categ_id"] = self.category_id.id
        return vals

    def _sync_native_product_from_catalog(self):
        Product = self.env["product.product"].sudo()
        for record in self:
            if not record.uom_id or not record.uom_po_id:
                raise ValidationError(_("材料档案必须维护库存单位和采购单位。"))
            vals = record._native_product_vals()
            product = record.product_id.sudo()
            if product:
                product.write(vals)
            else:
                product = Product.with_company(record.company_id).create(vals)
                record._bind_native_product(product)
        return self.product_id

    def _bind_native_product(self, product):
        for record in self:
            record.with_context(
                sc_material_product_binding_token=_MATERIAL_PRODUCT_BINDING_TOKEN
            ).write({"product_id": product.id})

    def _get_native_product(self):
        self.ensure_one()
        product = self.product_id.sudo()
        if not product:
            raise ValidationError(_("材料档案缺少原生产品身份。"))
        if product.company_id != self.company_id:
            raise ValidationError(_("材料档案与原生产品必须属于同一公司。"))
        if product.uom_id != self.uom_id:
            raise ValidationError(_("材料档案与库存产品的库存单位不一致。"))
        if product.uom_po_id != self.uom_po_id:
            raise ValidationError(_("材料档案与库存产品的采购单位不一致。"))
        return product

    @api.constrains("company_id", "project_id")
    def _check_project_company(self):
        for record in self:
            if record.project_id and record.project_id.company_id != record.company_id:
                raise ValidationError(_("材料档案所属项目必须属于同一公司。"))

    @api.constrains("uom_id", "uom_po_id")
    def _check_purchase_uom_category(self):
        for record in self:
            if (
                record.uom_id
                and record.uom_po_id
                and record.uom_id.category_id != record.uom_po_id.category_id
            ):
                raise ValidationError(_("采购单位必须与库存单位同类别。"))

    @api.constrains("company_id", "product_id", "uom_id", "uom_po_id")
    def _check_native_product_identity(self):
        if self.env.context.get("skip_material_product_identity_check"):
            return
        for record in self:
            product = record.product_id
            if not product:
                continue
            if product.company_id != record.company_id:
                raise ValidationError(_("材料档案的原生产品必须属于同一公司。"))
            if (
                product.uom_id != record.uom_id
                or product.uom_po_id != record.uom_po_id
            ):
                raise ValidationError(_("材料档案与原生产品的库存单位或采购单位不一致。"))

    @api.depends("name", "code", "spec_model")
    def _compute_display_name(self):
        for record in self:
            label = record.name or record.code or _("材料档案")
            details = [value for value in (record.spec_model, record.code) if value]
            if details:
                label = "%s（%s）" % (label, " / ".join(details))
            record.display_name = label


class ScMaterialPrice(models.Model):
    _name = "sc.material.price"
    _description = "材料价格库"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "effective_date desc, id desc"

    name = fields.Char(string="价格名称", compute="_compute_name", store=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", required=True, index=True, tracking=True)
    company_id = fields.Many2one("res.company", string="公司", related="material_catalog_id.company_id", store=True, index=True)
    product_id = fields.Many2one("product.product", string="关联产品", index=True)
    supplier_id = fields.Many2one("res.partner", string="供应商", index=True, tracking=True)
    project_id = fields.Many2one("project.project", string="项目", index=True)
    price_type = fields.Selection(
        [
            ("planned", "计划价"),
            ("internal", "内部价"),
            ("quote", "报价"),
            ("contract", "合同价"),
            ("latest_purchase", "最近采购价"),
        ],
        string="价格类型",
        default="quote",
        required=True,
        index=True,
        tracking=True,
    )
    spec_model = fields.Char(string="规格型号", related="material_catalog_id.spec_model", store=True, index=True)
    uom_id = fields.Many2one(
        "uom.uom",
        string="单位",
        related="material_catalog_id.uom_id",
        store=True,
        readonly=True,
        index=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    unit_price = fields.Monetary(string="单价", currency_field="currency_id", required=True, tracking=True)
    tax_rate = fields.Float(string="税率%")
    tax_included = fields.Boolean(string="含税", default=True)
    effective_date = fields.Date(string="生效日期", default=fields.Date.context_today, index=True)
    expiry_date = fields.Date(string="失效日期", index=True)
    source_model = fields.Char(string="来源模型", index=True)
    source_res_id = fields.Integer(string="来源记录ID", index=True)
    source_type = fields.Char(string="来源类型", index=True)
    note = fields.Text(string="备注")
    active = fields.Boolean(string="有效", default=True, index=True)

    @api.depends("material_catalog_id", "supplier_id", "price_type", "unit_price", "currency_id")
    def _compute_name(self):
        type_labels = dict(self._fields["price_type"].selection)
        for record in self:
            material = record.material_catalog_id.name or _("材料")
            supplier = record.supplier_id.name or _("通用")
            price_type = type_labels.get(record.price_type, record.price_type or "")
            record.name = "%s / %s / %s" % (material, supplier, price_type)

    @api.constrains("unit_price", "tax_rate", "effective_date", "expiry_date")
    def _check_price_values(self):
        for record in self:
            if record.unit_price < 0:
                raise ValidationError(_("材料价格不能为负数。"))
            if record.tax_rate < 0:
                raise ValidationError(_("税率不能为负数。"))
            if record.effective_date and record.expiry_date and record.effective_date > record.expiry_date:
                raise ValidationError(_("生效日期不能晚于失效日期。"))

    @api.constrains("material_catalog_id", "project_id")
    def _check_project_company(self):
        for record in self:
            if record.project_id and record.material_catalog_id.company_id != record.project_id.company_id:
                raise ValidationError(_("材料价格所属项目必须与材料档案属于同一公司。"))
