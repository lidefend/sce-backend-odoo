# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class TierValidationReviewerGuard(models.AbstractModel):
    _inherit = "tier.validation"

    def _prepare_tier_review_vals(self, definition, sequence):
        self.ensure_one()
        if definition.review_type == "group":
            active_reviewers = definition.reviewer_group_id.sudo().users.filtered("active")
            if not active_reviewers:
                raise UserError(_(
                    "审批步骤「%s」没有启用状态的审批人，无法提交，请先配置审批岗位人员。",
                    definition.name or _("未命名审批步骤"),
                ))
        return super()._prepare_tier_review_vals(definition, sequence)
