"""Project actual assigned reviews into the existing current-user workspace."""
from urllib.parse import urlencode

from odoo import _
from odoo.exceptions import AccessError
from odoo.addons.smart_core.core.project_context import record_in_business_scope
from .payment_request_action_projection import PaymentActionProjection
from .payment_request_work_item_service import PaymentRequestWorkItemService

_REVIEW_DECISION_METHODS = {
    "payment.request": frozenset({"action_approval_decision", "action_approval_reject"}),
}
_DEFAULT_REVIEW_DECISION_METHODS = frozenset({"validate_tier", "reject_tier"})


def authorize_review_origin(env, origin, *, model, record_id, method_name=None):
    if origin.get("source") != "tier.review":
        return None
    allowed_methods = _REVIEW_DECISION_METHODS.get(model, _DEFAULT_REVIEW_DECISION_METHODS)
    if method_name is not None and method_name not in allowed_methods:
        return False
    review = env["tier.review"].sudo().browse(origin["id"]).exists()
    if not review or review.model != model or review.res_id != record_id:
        return False
    if review.status not in ("waiting", "pending") or env.uid not in review.reviewer_ids.ids:
        return False
    if model not in env:
        return False
    record = env[model].browse(record_id).exists()
    if not record:
        return False
    record.check_access_rights("read")
    record.check_access_rule("read")
    if "review_ids" not in record._fields or review.id not in record.review_ids.ids or not record.can_review:
        return False
    company = record.company_id if "company_id" in record._fields else record.project_id.company_id if "project_id" in record._fields else env.company
    if not (company == env.company and record_in_business_scope(env[model], record_id, {}, env.context)[0]):
        return False
    # Role changes enforce assigned-review authority in the native decision methods.
    if model == "sc.business.role.change" or getattr(record, "_sc_tier_review_record_access_mode", "write") == "read":
        return {"allowed": True, "record_access_mode": "read"}
    return True


def _payment_review_target(target, origin):
    route = target["route"]
    if route:
        query = urlencode({"work_item_source": origin["source"], "work_item_id": origin["id"]})
        route = f"{route}&{query}"
    return {**target, "route": route, "work_item_origin": origin}


class CurrentWorkItemService:
    def __init__(self, env, *, params=None, context=None):
        self.env, self.params, self.context = env, params or {}, context or {}

    def build(self):
        workspace = PaymentRequestWorkItemService(self.env, params=self.params, context=self.context).build()
        todo = next(section for section in workspace["sections"] if section["key"] == "todo")
        existing = {(item["target"]["model"], item["target"]["record_id"]) for item in todo["items"]}
        company_id = workspace["query_scope"]["company_ids"][0]
        if company_id not in self.env.companies.ids:
            return workspace
        review_env = self.env(context={**self.env.context, "allowed_company_ids": [company_id]})
        payment_reviews = None
        projected_reviews = set()
        reviews = review_env["tier.review"].sudo().search([
            ("reviewer_ids", "in", self.env.uid), ("status", "in", ["waiting", "pending"]),
        ], order="id desc", limit=80)
        for review in reviews:
            identity = (review.model, review.res_id)
            if identity in projected_reviews:
                continue
            try:
                if not authorize_review_origin(
                    review_env, {"source": "tier.review", "id": review.id},
                    model=review.model, record_id=review.res_id,
                ):
                    continue
                record = review_env[review.model].browse(review.res_id)
                if not record_in_business_scope(review_env[review.model], record.id, self.params, self.context)[0]:
                    continue
                user = review_env.user
                sequences = record._get_sequences_to_approve(user)
                # Discovery is ordered by review ID for the worklist. The
                # card's origin belongs to an executable step on the document.
                current = record.review_ids.filtered(
                    lambda row: row.status in ("waiting", "pending")
                    and row.sequence in sequences
                    and user in row._sc_current_eligible_reviewers()
                ).sorted(lambda row: (row.sequence, row.id))[:1]
                if not current:
                    continue
                origin = {"source": "tier.review", "id": current.id}
                label, business_type = str(record.display_name), str(record._description)
                if identity in existing:
                    for item in todo["items"]:
                        item_target = item["target"]
                        if (item_target["model"], item_target["record_id"]) != identity:
                            continue
                        item["target"] = _payment_review_target(item_target, origin)
                        for action in item.get("actions") or []:
                            if action.get("intent") == "execute_button":
                                params = dict(action.get("params") or {})
                                button = dict(params.get("button") or {})
                                source_key = PaymentActionProjection.work_item_action_key(action.get("key"))
                                if source_key:
                                    button["source_action_key"] = source_key
                                action["params"] = {**params, "button": button,
                                                    "meta": {"work_item_origin": dict(origin)}}
                    projected_reviews.add(identity)
                    continue
                actions = []
                if review.model == PaymentRequestWorkItemService.MODEL:
                    if payment_reviews is None:
                        payment_reviews = PaymentRequestWorkItemService(review_env)
                    target = _payment_review_target(payment_reviews.detail_target(record), origin)
                else:
                    target = {
                        "model": review.model, "record_id": record.id, "work_item_origin": origin,
                        "route": "",
                    }
                    actions = [{
                        "key": method, "label": title, "intent": "execute_button",
                        "params": {
                            "model": review.model, "res_id": record.id,
                            "button": {"type": "object", "name": method},
                            "meta": {"work_item_origin": origin},
                        },
                    } for method, title in (
                        ("validate_tier", _("批准")),
                        ("reject_tier", _("驳回")),
                    )]
                todo["items"].append({
                    "key": "%s:%s" % identity, "section": "todo", "business_type": business_type,
                    "record": {"label": label}, "state": {"key": "pending", "label": "待我审批"},
                    "facts": [], "search_text": "%s %s" % (label, business_type),
                    "sort_values": {"updated_desc": str(record.write_date or "")},
                    "actions": actions, "target": target,
                    "source_authority": "assigned tier.review + current record ACL/rules/can_review",
                })
                projected_reviews.add(identity)
            except AccessError:
                continue
        todo["count"] = len(todo["items"])
        workspace["counts"] = {section["key"]: section["count"] for section in workspace["sections"]}
        workspace["total"] = sum(workspace["counts"].values())
        workspace["version"] = "current-user-workspace-v2"
        workspace["source_authority"] = "current-user payment action contract + assigned review authority"
        return workspace
