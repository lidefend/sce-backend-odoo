# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class MaterialPlanToRfqWizard(models.TransientModel):
    _name = "material.plan.to.rfq.wizard"
    _description = "Material Plan To RFQ"

    partner_id = fields.Many2one(
        "res.partner",
        string="主供应商",
        required=True,
        domain=[("supplier_rank", ">", 0)],
    )
    partner_ids = fields.Many2many(
        "res.partner",
        string="其他参与供应商",
        domain=[("supplier_rank", ">", 0)],
        help="同一询比价可同时维护多家供应商报价；主供应商会自动纳入参与范围。",
    )
    note = fields.Text(string="备注")

    def _get_active_records(self):
        """Return active records from context without hard-coding model names."""
        self.ensure_one()
        active_model = self._context.get("active_model")
        active_ids = self._context.get("active_ids", [])
        if active_model not in ("project.material.plan", "project.material.plan.line") or not active_ids:
            raise UserError(_("请从物资计划中选择待生成的行后再操作。"))
        try:
            records = self.env[active_model].browse(active_ids)
        except KeyError:
            raise UserError(_("无法解析当前数据类型，请联系管理员。"))
        return records

    def _iter_plan_lines(self, records):
        """Yield plan lines for further processing."""
        for rec in records:
            lines = getattr(rec, "line_ids", False)
            if lines:
                for line in lines:
                    yield line, rec
            else:
                yield rec, rec.plan_id if rec._name == "project.material.plan.line" else rec

    def action_generate_rfq(self):
        self.ensure_one()
        records = self._get_active_records()

        # 权限：物资经办或主管
        if not self.env.user.has_group("smart_construction_core.group_sc_cap_material_user") and not self.env.user.has_group("smart_construction_core.group_sc_cap_material_manager"):
            raise UserError(_("你没有生成询比价的权限。"))
        # 仅允许已批准的计划生成询比价
        for rec in records:
            parent = rec if rec._name == "project.material.plan" else getattr(rec, "plan_id", False)
            if parent and getattr(parent, "state", False) != "approved":
                raise UserError(_("物资计划未批准，不能生成询比价。"))
            if rec._name == "project.material.plan" and rec.state != "approved":
                raise UserError(_("物资计划未批准，不能生成询比价。"))

        suppliers = self.partner_id | self.partner_ids
        matched_lines = []
        for line, parent in self._iter_plan_lines(records):
            partner = getattr(line, "partner_id", False) or getattr(line, "vendor_id", False)
            if partner and partner in suppliers:
                matched_lines.append((line, parent))

        # 如果明细未标注供应商或与选择不符，回退为“该计划下全部明细”
        if not matched_lines:
            matched_lines = list(self._iter_plan_lines(records))

        MaterialRfq = self.env["sc.material.rfq"]
        created_rfqs = MaterialRfq.browse()
        grouped_lines = {}

        for line, parent in matched_lines:
            grouped_lines.setdefault(parent, []).append(line)

        for parent, lines in grouped_lines.items():
            parent._check_business_anchor()
            project = parent.project_id
            rfq_vals = {
                "project_id": project.id,
                "source_material_plan_id": parent.id if parent._name == "project.material.plan" else False,
                "note": self.note or getattr(parent, "name", False) or _("物资计划生成"),
                "line_ids": [],
            }
            for line in lines:
                demand = parent._prepare_purchase_request_line_vals(line)
                for supplier in suppliers:
                    rfq_vals["line_ids"].append(
                        (
                            0,
                            0,
                            {
                                **demand,
                                "supplier_id": supplier.id,
                                "unit_price": getattr(line, "price_unit", None) or getattr(line, "price", None) or 0.0,
                            },
                        )
                    )
            created_rfqs |= MaterialRfq._sc_create_from_demand(rfq_vals)

        _logger.warning("✅ material_plan_to_rfq.py 已加载")
        action = {
            "type": "ir.actions.act_window",
            "name": _("询价单"),
            "res_model": "sc.material.rfq",
            "view_mode": "tree,form",
            "domain": [("id", "in", created_rfqs.ids)],
        }
        return action
