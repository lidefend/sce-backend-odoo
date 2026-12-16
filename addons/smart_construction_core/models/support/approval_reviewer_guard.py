# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import AccessError, UserError


def _company_scoped_reviewers(users, company):
    """Keep enabled users who are allowed to operate in the review company."""
    return users.filtered(
        lambda user: user.active and company in user.company_ids
    )


class TierValidationReviewerGuard(models.AbstractModel):
    _inherit = "tier.validation"

    def _prepare_tier_review_vals(self, definition, sequence):
        self.ensure_one()
        if definition.review_type == "group":
            company = (
                self.company_id
                if "company_id" in self._fields and self.company_id
                else self.env.company
            )
            active_reviewers = _company_scoped_reviewers(
                definition.reviewer_group_id.sudo().users,
                company,
            )
            if not active_reviewers:
                raise UserError(_(
                    "审批步骤「%s」没有启用状态的审批人，无法提交，请先配置审批岗位人员。",
                    definition.name or _("未命名审批步骤"),
                ))
            independent_reviewers = active_reviewers.filtered(
                lambda user: user.id != self.env.uid
            )
            if not independent_reviewers:
                raise UserError(_(
                    "审批步骤「%s」没有独立于申请人的审批人，申请人不能审批本人单据。",
                    definition.name or _("未命名审批步骤"),
                ))
        return super()._prepare_tier_review_vals(definition, sequence)

    def _assert_not_self_approver(self):
        self.ensure_one()
        user = self.env.user
        forbidden = self.review_ids.filtered(
            lambda review: (
                review.requested_by == user
                and review.status in ("waiting", "pending")
                and (
                    user in review.reviewer_ids
                    or (
                        review.review_type == "group"
                        and user in review.reviewer_group_id.users
                    )
                )
            )
        )
        if forbidden:
            raise AccessError(_("申请人不能审批或驳回本人单据。"))

    def validate_tier(self):
        self._assert_not_self_approver()
        return super().validate_tier()

    def reject_tier(self):
        self._assert_not_self_approver()
        return super().reject_tier()


class TierReviewCompanyScope(models.Model):
    _inherit = "tier.review"

    def _get_reviewer_fields(self):
        names = list(super()._get_reviewer_fields())
        for field_name in (
            "company_id",
            "requested_by",
            "reviewer_group_id.users.company_ids",
            "reviewer_group_id.users.active",
        ):
            if field_name not in names:
                names.append(field_name)
        return names

    def _get_reviewers(self):
        reviewers = super()._get_reviewers()
        company = self.company_id or self.env.company
        allowed_ids = set(_company_scoped_reviewers(
            reviewers.sudo(),
            company,
        ).ids)
        if self.requested_by:
            allowed_ids.discard(self.requested_by.id)
        return reviewers.filtered(lambda user: user.id in allowed_ids)
