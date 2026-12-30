# -*- coding: utf-8 -*-
from odoo import _, api, fields, models, Command
from odoo.exceptions import AccessError, UserError


PROJECT_MANAGER_GROUP_XMLID = (
    "smart_construction_core.group_sc_cap_project_manager"
)


def _company_scoped_reviewers(users, company):
    """Keep company members and apply the tenant owner's additional company boundary."""
    return users.filtered(
        lambda user: user.active and company in user.company_ids and (
            not user._sc_is_tenant_owner() or company.id in user._sc_authorized_company_ids()
        )
    )


def _company_group_reviewers(group, company):
    """Resolve the current company-eligible members of an approval group."""
    if not group:
        return company.env["res.users"].sudo().browse()
    return _company_scoped_reviewers(group.sudo().users, company)


def _is_project_manager_definition(definition):
    group = definition.reviewer_group_id
    if not group:
        return False
    return group == definition.env.ref(PROJECT_MANAGER_GROUP_XMLID, raise_if_not_found=False)


def _current_project(record):
    if record._name == "project.project":
        return record
    for field_name in ("project_id", "project"):
        if field_name not in record._fields:
            continue
        project = record[field_name]
        if project and project._name == "project.project":
            return project
    return record.browse()


def _group_reviewers(definition, record, company, requester_id):
    reviewers = _company_group_reviewers(
        definition.reviewer_group_id,
        company,
    )
    if _is_project_manager_definition(definition):
        owner = _current_project(record).sudo().user_id
        reviewers = reviewers.filtered(
            lambda user: bool(owner) and user.id == owner.id
        )
    return reviewers.filtered(lambda user: user.id != requester_id)


class ScApprovalDraftFormMixin(models.AbstractModel):
    _name = "sc.approval.draft.form.mixin"
    _description = "审批单据草稿编辑资格"

    sc_approval_form_editable = fields.Boolean(compute="_compute_sc_approval_form_editable")

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state == "draft" and self.validation_status not in ("waiting", "pending", "validated")

    @api.depends("state", "validation_status")
    def _compute_sc_approval_form_editable(self):
        for record in self:
            record.sc_approval_form_editable = record._sc_can_save_form()


class TierValidationReviewerGuard(models.AbstractModel):
    _inherit = "tier.validation"

    @api.model
    def _sc_approval_progress_label(self, status):
        if status in ("pending", "waiting"):
            return _("审批中")
        if status == "validated":
            return _("审批通过")
        return ""

    def _sc_approval_state_label(self):
        """Label the current decision stage without changing the business key.

        OCA computes validation_status from this document's steps, independently
        of today's policy. An execution after the decision keeps its own label.
        """
        self.ensure_one()
        status = self.validation_status
        if status in ("waiting", "pending"):
            return self._sc_approval_progress_label(status)
        state = self[self._state_field]
        # Some finance models use approved instead of OCA's default confirmed.
        # A subsequent manual confirmation (e.g. settlement) is a separate act.
        decision = (
            state == "approved"
            or (state in ("confirmed", "accepted") and state in self._state_to)
            or (state == "approve" and self._name == "sc.settlement.order")
        )
        if decision and status == "validated":
            return self._sc_approval_progress_label(status)
        if decision and status == "no":
            return _("已确认")
        return ""

    def _sc_selection_display_values(self, field_names):
        """Batch display projection for authorized native selection fields."""
        field = self._state_field
        names = {field, "validation_status"}.intersection(field_names)
        if not self or not names:
            return {}
        readable = self.fields_get([field, "validation_status"], attributes=["type"])
        if "validation_status" not in readable:
            return {}
        result = {}
        for record in self:
            labels = {}
            if field in names and field in readable:
                label = record._sc_approval_state_label()
                if label:
                    labels[field] = {"value": record[field], "label": label}
            if "validation_status" in names:
                status = record.validation_status
                if status in ("waiting", "pending", "validated"):
                    labels["validation_status"] = {
                        "value": status, "label": self._sc_approval_progress_label(status),
                    }
            if labels:
                result[record.id] = labels
        return result

    def _tier_validation_check_state_on_write(self, vals):
        if self._state_field in vals:
            # A review can complete in this transaction before its state callback.
            self.invalidate_recordset(["need_validation"])
        return super()._tier_validation_check_state_on_write(vals)

    def _get_sequences_to_approve(self, user):
        all_reviews = self.review_ids.filtered(
            lambda review: review.status in ("waiting", "pending")
        )
        my_reviews = all_reviews.filtered(
            lambda review: user in review._sc_current_eligible_reviewers()
        )
        sequences = my_reviews.filtered(
            lambda review: not review.approve_sequence
        ).mapped("sequence")
        approve_sequences = my_reviews.filtered(
            "approve_sequence"
        ).mapped("sequence")
        if approve_sequences:
            my_sequence = min(approve_sequences)
            min_sequence = min(all_reviews.mapped("sequence"))
            if my_sequence <= min_sequence:
                sequences.append(my_sequence)
        return sequences

    def _assert_current_review_configuration(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(
            lambda review: review.status in ("waiting", "pending")
        )
        for review in reviews.sorted(
            lambda item: (
                item.model or "",
                item.res_id or 0,
                item.sequence or 0,
                item.id or 0,
            )
        ):
            if review._sc_current_eligible_reviewers():
                continue
            raise UserError(_(
                "当前审批步骤「%s」没有仍具备审批资格的原审批人，请先修复审批配置。",
                review.name or _("未命名审批步骤"),
            ))
        return reviews

    def _assert_current_reviewer_eligible(self):
        reviews = self._assert_current_review_configuration()
        if any(
            self.env.user in review._sc_current_eligible_reviewers()
            for review in reviews
        ):
            return reviews
        raise AccessError(_("当前用户不具备该审批步骤的当前有效审批资格。"))

    def _prepare_tier_review_vals(self, definition, sequence):
        self.ensure_one()
        if definition.review_type == "group":
            company = (
                self.company_id
                if "company_id" in self._fields and self.company_id
                else self.env.company
            )
            company_reviewers = _company_group_reviewers(
                definition.reviewer_group_id,
                company,
            )
            if not company_reviewers:
                raise UserError(_(
                    "审批步骤「%s」没有启用状态的审批人，无法提交，请先配置审批岗位人员。",
                    definition.name or _("未命名审批步骤"),
                ))
            reviewers = _group_reviewers(
                definition,
                self,
                company,
                self.env.uid,
            )
            if _is_project_manager_definition(definition) and not reviewers:
                raise UserError(_(
                    "审批步骤「%s」的当前项目负责人不在有效审批资格内，无法提交。",
                    definition.name or _("未命名审批步骤"),
                ))
            if not reviewers:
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

    def request_validation(self):
        """Create a review chain without repeating presenters across tiers."""
        if self.env.context.get("_sc_finalize_tier_review"):
            return self.env["tier.review"].browse()
        TierDefinition = self.env["tier.definition"]
        TierReview = self.env["tier.review"]
        vals_list = []
        for record in self:
            if not (
                record._check_state_from_condition()
                and record.need_validation
            ):
                continue
            definitions = TierDefinition.search([
                ("model", "=", record._name),
                ("company_id", "in", [False] + record._get_company().ids),
            ], order="sequence desc")
            sequence = 0
            previous_reviewer_ids = set()
            for definition in definitions:
                if not record.evaluate_tier(definition):
                    continue
                sequence += 1
                vals = record._prepare_tier_review_vals(definition, sequence)
                if definition.review_type == "group":
                    company = (
                        record.company_id
                        if "company_id" in record._fields
                        and record.company_id
                        else record.env.company
                    )
                    candidates = _group_reviewers(
                        definition,
                        record,
                        company,
                        record.env.uid,
                    )
                    eligible_ids = set(candidates.ids) - previous_reviewer_ids
                    if not eligible_ids:
                        raise UserError(_(
                            "连续审批步骤没有不同于上一步的审批人，无法提交。"
                        ))
                    previous_reviewer_ids = eligible_ids
                vals_list.append(vals)
        created_reviews = TierReview.create(vals_list)
        if any(self.mapped("can_review")):
            self._update_counter({"review_created": True})
        self._notify_review_requested(created_reviews)
        return created_reviews

    def _sc_decide_with_comment(self, decision, reason):
        """Let the native wizard write the opinion and run the normal tier callbacks."""
        self.ensure_one()
        origin = self.env.context.get("_validated_work_item_origin")
        if reason is None and origin:
            reason = ""
        if not isinstance(reason, str) or (
            decision == "validate" and not reason.strip() and (not origin or self.has_comment)
        ):
            raise UserError(_("请填写审批意见。"))
        sequences = self._get_sequences_to_approve(self.env.user)
        current = self.review_ids.filtered(
            lambda step: step.sequence in sequences and step.status in ("pending", "waiting")
            and self.env.user in step._sc_current_eligible_reviewers()
        )
        if origin:
            # Match by real review id, never by sequence or round. An empty
            # recordset would make OCA fall back to every review on the record.
            current = current.filtered(lambda step: origin == ("tier.review", step.id))
        if not current or not self.can_review or self.validation_status not in ("pending", "waiting"):
            raise AccessError(_("当前用户不是本审批步骤的审批人。"))
        if not reason.strip():
            if decision == "validate":
                self._validate_tier(current)
            else:
                self._rejected_tier(current)
            self._update_counter({"review_deleted": True})
            return None
        return self.env["comment.wizard"].create({
            "validate_reject": decision, "res_model": self._name, "res_id": self.id,
            "review_ids": [Command.set(current.ids)], "comment": reason.strip(),
        }).add_comment()

    def validate_tier(self, reason=None):
        self._assert_not_self_approver()
        self._assert_current_reviewer_eligible()
        if reason is not None or self.env.context.get("_validated_work_item_origin"):
            return self._sc_decide_with_comment("validate", reason)
        return super().validate_tier()

    def reject_tier(self, reason=None):
        self._assert_not_self_approver()
        self._assert_current_reviewer_eligible()
        if reason is not None or self.has_comment or self.env.context.get("_validated_work_item_origin"):
            return self._sc_decide_with_comment("reject", reason or "")
        return super().reject_tier()


class TierReviewCompanyScope(models.Model):
    _inherit = "tier.review"

    def _sc_review_steps(self):
        return [{
            "id": step.id, "name": step.name or "", "sequence": step.sequence,
            "status": step.status, "requested_by": step.requested_by.id,
            "submitted": fields.Datetime.to_string(step.create_date),
            "done_by": step.done_by.id, "at": fields.Datetime.to_string(step.reviewed_date),
            "comment": step.comment or "",
        } for step in self.sorted(lambda row: (row.sequence, row.id))]

    @api.ondelete(at_uninstall=False)
    def _archive_removed_review_rounds(self):
        models = dict(self.env["sc.approval.policy"].BUSINESS_MODEL_SELECTION)
        for (model, res_id), steps in self.grouped(lambda row: (row.model, row.res_id)).items():
            if model not in models or not res_id:
                continue
            record = self.env[model].browse(res_id).exists()
            if record and set(record.review_ids.ids) == set(steps.ids):
                self.env["sc.audit.log"]._archive_review_round(record, steps._sc_review_steps())

    def _get_reviewer_fields(self):
        # This is the immutable assignment created with the review. Current
        # qualification is re-adjudicated before every decision, so later
        # membership changes neither substitute reviewers nor erase who was
        # originally asked to approve.
        return [
            "company_id",
            "requested_by",
            "model",
            "res_id",
            "sequence",
            "reviewer_id",
            "reviewer_field_id",
        ]

    def _compute_reviewer_ids(self):
        ordered = self.sorted(lambda review: (
            review.model or "",
            review.res_id or 0,
            review.sequence or 0,
            review.id or 0,
        ))
        previous_by_chain = {}
        for review in ordered:
            reviewers = review._get_reviewers()
            chain = (review.model, review.res_id)
            previous = previous_by_chain.get(chain)
            if previous is None:
                previous_review = self.env["tier.review"].sudo().search([
                    ("model", "=", review.model),
                    ("res_id", "=", review.res_id),
                    ("sequence", "<", review.sequence),
                    ("id", "!=", review.id or 0),
                ], order="sequence desc", limit=1)
                previous = previous_review.reviewer_ids
            previous_ids = set(previous.sudo().ids)
            review.reviewer_ids = reviewers.filtered(
                lambda user: user.id not in previous_ids
            )
            previous_by_chain[chain] = review.reviewer_ids

    def _get_reviewers(self):
        reviewers = super()._get_reviewers()
        company = self.company_id or self.env.company
        requester_id = self.requested_by.id or 0
        if self.review_type == "group" and self.definition_id:
            record = self.env[self.model].sudo().browse(self.res_id)
            allowed_ids = set(_group_reviewers(
                self.definition_id.sudo(),
                record,
                company,
                requester_id,
            ).ids)
        else:
            allowed_ids = set(_company_scoped_reviewers(
                reviewers.sudo(),
                company,
            ).ids)
            allowed_ids.discard(requester_id)
        return reviewers.filtered(lambda user: user.id in allowed_ids)

    def _sc_current_eligible_reviewers(self):
        """Re-adjudicate the original assignment against current eligibility."""
        self.ensure_one()
        assigned = self.reviewer_ids.sudo()
        if not assigned:
            return assigned
        company = self.company_id or self.env.company
        requester_id = self.requested_by.id or 0
        if self.review_type == "group" and self.definition_id:
            record = self.env[self.model].sudo().browse(self.res_id)
            allowed_ids = set(_group_reviewers(
                self.definition_id.sudo(),
                record,
                company,
                requester_id,
            ).ids)
            return assigned.filtered(
                lambda user: user.id in allowed_ids
            )
        return _company_scoped_reviewers(
            assigned,
            company,
        ).filtered(lambda user: user.id != requester_id)
