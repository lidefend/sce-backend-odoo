"""Project actual assigned reviews into the existing current-user workspace."""
import json
from urllib.parse import urlencode

from lxml import etree
from odoo import fields
from odoo.exceptions import AccessError, MissingError
from odoo.addons.smart_core.core.project_context import apply_business_scope_domain, record_in_business_scope, selected_project_id_from_context
from odoo.addons.smart_core.core.published_record_navigation import published_form_record_target
from .project_task_state_support import ProjectTaskStateSupport
from .payment_request_action_projection import PaymentActionProjection
from .payment_request_work_item_service import PaymentRequestWorkItemService

_REVIEW_DECISION_METHODS = {
    "payment.request": {"action_approval_decision": "approve", "action_approval_reject": "reject"},
}
_DEFAULT_REVIEW_DECISION_METHODS = {"validate_tier": "approve", "reject_tier": "reject"}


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
    if not record_in_business_scope(env[model], record_id, {}, env.context)[0]:
        return False
    return _review_grant(env, model, record, review)


def _review_grant(env, model, record, review):
    """Both callers first establish record read access and business scope."""
    if "review_ids" not in record._fields or review.id not in record.review_ids.ids or not record.can_review:
        return False
    if (record.validation_status not in ("waiting", "pending")
            or review.sequence not in record._get_sequences_to_approve(env.user)
            or env.uid not in review._sc_current_eligible_reviewers().ids):
        return False
    company = record.company_id if "company_id" in record._fields else record.project_id.company_id if "project_id" in record._fields else env.company
    if company != env.company:
        return False
    # Role changes enforce assigned-review authority in the native decision methods.
    if model == "sc.business.role.change" or getattr(record, "_sc_tier_review_record_access_mode", "write") == "read":
        return {"allowed": True, "record_access_mode": "read"}
    return True


def review_action_inputs(env, model, record_id, origin, actions):
    """Describe prompts only for a current task. Preserve business-owned inputs."""
    if (not isinstance(origin, dict) or origin.get("source") != "tier.review"
            or type(origin.get("id")) is not int or origin["id"] <= 0
            or not authorize_review_origin(env, origin, model=model, record_id=record_id)):
        return []
    record = env[model].browse(record_id)
    methods = _REVIEW_DECISION_METHODS.get(model, _DEFAULT_REVIEW_DECISION_METHODS)
    inputs = []
    for method, purpose in methods.items():
        required = purpose == "approve" and bool(record.has_comment)
        presentation = {
            "requires_reason": required,
            "reason_input": {
                "title": "填写审批意见" if purpose == "approve" else "驳回申请",
                "label": "审批意见" if purpose == "approve" else "驳回意见（选填）",
                "submit_label": "确认同意" if purpose == "approve" else "确认驳回",
                "cancel_label": "取消",
                "help": "请填写本步意见。" if required else "可选，填写后将保存在本步审批记录中。",
            },
        }
        existing = [row for row in actions if row.get("method") == method]
        if existing:
            for row in existing:
                current = row.setdefault("presentation", {})
                if not current.get("reason_input") and not row.get("required_params"):
                    row["requires_reason"] = required
                    current.update(presentation)
        elif model not in _REVIEW_DECISION_METHODS:
            inputs.append({"method": method, "presentation": presentation})
    return inputs


def _payment_review_target(target, origin):
    route = target["route"]
    if route:
        query = urlencode({"work_item_source": origin["source"], "work_item_id": origin["id"]})
        route = f"{route}&{query}"
    return {**target, "route": route, "work_item_origin": origin}


class CurrentWorkItemService:
    def __init__(self, env, *, params=None, context=None):
        self.env, self.params, self.context = env, params or {}, context or {}
        self._views = {}
        self._state_labels = {}
        self._actors = {}

    def _pending(self, review_env):
        seen = set()
        domain = [("reviewer_ids", "in", [review_env.uid]), ("status", "in", ["waiting", "pending"])]
        while True:
            reviews = review_env["tier.review"].sudo().search(domain, order="id desc", limit=128)
            if not reviews:
                break
            # Search as the caller, never as the privileged step cursor. Apply
            # the same two scopes as the single-record execution and list checks.
            records = {}
            for model, batch in reviews.grouped("model").items():
                if model not in review_env or "review_ids" not in review_env[model]._fields:
                    continue
                try:
                    source = review_env[model]
                    ids = [step.res_id for step in batch if (model, step.res_id) not in seen]
                    allowed, _ = apply_business_scope_domain(source, [("id", "in", ids)], {}, review_env.context)
                    allowed, _ = apply_business_scope_domain(source, allowed, self.params, self.context)
                    records.update({(model, row.id): row for row in source.search(allowed)})
                except (AccessError, MissingError):
                    continue
            for review in reviews:
                identity = (review.model, review.res_id)
                record = records.get(identity)
                if identity in seen or not record:
                    continue
                try:
                    if not _review_grant(review_env, review.model, record, review):
                        continue
                    seen.add(identity)
                    yield record, {"source": "tier.review", "id": review.id}
                except (AccessError, MissingError):
                    continue
            domain = domain[:2] + [("id", "<", reviews[-1].id)]

    def _assigned_records(self, env):
        tasks = env["project.task"]
        if tasks.check_access_rights("read", raise_exception=False):
            domain = [("user_ids", "in", [env.uid])] + ProjectTaskStateSupport.native_open_domain(tasks)
            domain, _ = apply_business_scope_domain(tasks, domain, self.params, self.context)
            for record in tasks.search(domain):
                yield record, record.display_name, record.date_deadline, "project.task.user_ids"

        activities = env["mail.activity"]
        if not activities.check_access_rights("read", raise_exception=False):
            return
        for model, rows in activities.search([("user_id", "=", env.uid)]).grouped("res_model").items():
            if model not in env or not env[model].check_access_rights("read", raise_exception=False):
                continue
            domain, _ = apply_business_scope_domain(
                env[model], [("id", "in", rows.mapped("res_id"))], self.params, self.context,
            )
            records = {record.id: record for record in env[model].search(domain)}
            for activity in rows:
                record = records.get(activity.res_id)
                if record:
                    yield record, activity.summary or record.display_name, activity.date_deadline, "mail.activity"

    def build(self):
        if self.params.get("product_workspace") == "approvals":
            return self._approvals()

        workspace = PaymentRequestWorkItemService(self.env, params=self.params, context=self.context).build()
        todo = next(section for section in workspace["sections"] if section["key"] == "todo")
        existing = {(item["target"]["model"], item["target"]["record_id"]) for item in todo["items"]}
        company_id = workspace["query_scope"]["company_ids"][0]
        if company_id not in self.env.companies.ids:
            return workspace
        review_env = self.env(context={**self.env.context, "allowed_company_ids": [company_id]})
        payment_reviews = None
        for record, origin in self._pending(review_env):
            identity = (record._name, record.id)
            try:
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
                    continue
                if record._name == PaymentRequestWorkItemService.MODEL:
                    if payment_reviews is None:
                        payment_reviews = PaymentRequestWorkItemService(review_env)
                    target = _payment_review_target(payment_reviews.detail_target(record), origin)
                else:
                    target = {
                        "model": record._name, "record_id": record.id, "work_item_origin": origin,
                        "route": "",
                    }
                todo["items"].append({
                    "key": "%s:%s" % identity, "section": "todo", "business_type": business_type,
                    "record": {"label": label}, "state": {"key": "pending", "label": "待我审批"},
                    "decisions": self._decisions(record), "facts": self._facts(record), "search_text": "%s %s" % (label, business_type),
                    "sort_values": {"updated_desc": str(record.write_date or "")},
                    "actions": [], "target": target,
                    "source_authority": "assigned tier.review + current record ACL/rules/can_review",
                })
            except AccessError:
                continue
        if self.params.get("product_workspace") == "global":
            existing = {(item["target"]["model"], item["target"]["record_id"]) for item in todo["items"]}
            for record, label, deadline, authority in self._assigned_records(review_env):
                identity = (record._name, record.id)
                if identity in existing:
                    continue
                target = published_form_record_target(record)
                if not target:
                    continue
                existing.add(identity)
                todo["items"].append({
                    "key": "%s:%s" % identity, "section": "todo", "business_type": record._description,
                    "record": {"label": label}, "state": {"key": "todo", "label": "待办理"},
                    "facts": [{"key": "deadline", "label": "期限", "value": str(deadline)}] if deadline else [],
                    "search_text": f"{label} {record.display_name}", "sort_values": {"updated_desc": str(record.write_date or "")},
                    "actions": [], "target": {**target, "model": record._name, "record_id": record.id},
                    "source_authority": authority,
                })
        todo["count"] = len(todo["items"])
        workspace["counts"] = {section["key"]: section["count"] for section in workspace["sections"]}
        workspace["total"] = sum(workspace["counts"].values())
        workspace["version"] = "current-user-workspace-v2"
        workspace["source_authority"] = "current-user payment action contract + assigned review authority"
        return workspace

    @staticmethod
    def _decisions(record):
        methods = _REVIEW_DECISION_METHODS.get(record._name, _DEFAULT_REVIEW_DECISION_METHODS)
        return [{"method": method, "purpose": purpose,
                 "source_key": PaymentActionProjection.work_item_action_key(purpose)
                 if record._name == PaymentRequestWorkItemService.MODEL else ""}
                for method, purpose in methods.items()]

    def _facts(self, record, *, facets_only=False):
        """Only fields surviving the native view and caller's ORM read are projected."""
        model = record._name
        if model not in self._views:
            view = record.env.ref("smart_construction_core.view_review_summary_" + model.replace(".", "_"),
                                  raise_if_not_found=False)
            names = []
            if view:
                arch = record.get_view(view_id=view.id, view_type="tree")["arch"]
                names = etree.fromstring(arch.encode()).xpath("./field[not(@invisible) and not(@column_invisible)]/@name")
            metadata = record.fields_get(names, attributes=["string", "type", "selection"]) if names else {}
            self._views[model] = {name: metadata[name] for name in names if name in metadata}
        facts = []
        names = [name for name in self._views[model] if not facets_only or name in ("project_id", "variation_scope")]
        if not names:
            return facts
        try:
            values = record.read(names)[0]
        except AccessError:
            # A restricted amount or related name must not hide other readable facts.
            values = {}
            for name in names:
                try:
                    values.update(record.read([name])[0])
                except AccessError:
                    continue
        for name in names:
            field = self._views[model][name]
            try:
                value = values.get(name)
                if value is None or value is False or value == "":
                    continue
                fact = {"key": name, "label": field["string"], "field_group": "business"}
                if field["type"] == "monetary":
                    currency = record[record._fields[name].currency_field]
                    if not currency:
                        continue
                    fact.update(display_role="money", money={
                        "value": value, "currency": currency.name, "digits": currency.decimal_places,
                    })
                elif field["type"] == "many2one":
                    fact["value"] = value[1]
                elif field["type"] == "selection":
                    fact["value"] = dict(field["selection"])[value]
                else:
                    fact["value"] = str(value)
                facts.append(fact)
            except AccessError:
                continue
        return facts

    def _history(self, env, section, *, step_id=None):
        is_done = section == "completed"
        domain = [("done_by", "=", env.uid), ("status", "in", ["approved", "rejected"])] if is_done else [
            ("requested_by", "=", env.uid)]
        seen = set()
        for step in (() if step_id else env["tier.review"].search(domain, order="id desc")):
            key = step.model, step.res_id
            if key not in seen:
                seen.add(key)
                yield step.model, step.res_id, None
        # The log is private. Never return log payloads or bypass source-document access.
        log = env["sc.audit.log"]
        # The archive writer serializes numeric ids with json.dumps. Narrow the
        # private log before fetching JSON. The exact participant test below is mandatory.
        participant = "done_by" if is_done else "requested_by"
        filters = [("event_code", "=", log._review_archive_code), ("company_id", "=", env.company.id)]
        for key, value in [(participant, env.uid)] + ([("id", step_id)] if step_id else []):
            filters.extend(["|", ("before_json", "like", f'"{key}": {value}'),
                            ("before_json", "like", f'"{key}":{value}')])
        for event in log.sudo().search(filters, order="id desc"):
            steps = json.loads(event.before_json)
            if any(row[participant] == env.uid and
                   (not is_done or row["status"] in ("approved", "rejected")) for row in steps):
                yield event.model, event.res_id, steps

    def _history_record(self, env, model, rid):
        if model not in env or "review_ids" not in env[model]._fields:
            return None
        record = env[model].search([("id", "=", rid)], limit=1)
        if not record:
            return None
        if "company_id" in record._fields and record.company_id != env.company:
            return None
        if not record_in_business_scope(record, rid, self.params, self.context)[0]:
            return None
        return record

    def _rounds(self, env, section):
        if section == "todo":
            for record, origin in self._pending(env):
                yield record, origin, None
            return
        for model, rid, archived in self._history(env, section):
            try:
                record = self._history_record(env, model, rid)
                if record:
                    yield record, None, archived
            except (AccessError, MissingError):
                continue

    def _actor(self, env, uid):
        if not uid:
            return ""
        if uid not in self._actors:
            actor = env["res.users"].browse(uid).exists()
            self._actors[uid] = actor.display_name if actor else ""
        return self._actors[uid]

    def _round_index(self, record, origin, archived, *, search):
        if archived:
            first = archived[0]
        else:
            step = record.review_ids.sorted(lambda row: (row.sequence, row.id))[:1]
            if not step:
                return None
            first = {"id": step.id, "submitted": fields.Datetime.to_string(step.create_date),
                     "requested_by": step.requested_by.id}
        submitted = fields.Datetime.to_datetime(first["submitted"])
        facts = self._facts(record, facets_only=not search)
        business = next((f["value"] for f in facts if f["key"] == "variation_scope"), str(record._description))
        project = next((f["value"] for f in facts if f["key"] == "project_id"), "")
        text = ""
        if search:
            text = " ".join([str(record.display_name), business, self._actor(record.env, first["requested_by"]),
                             *(str(f.get("value", "")) for f in facts)])
        return {"key": f"{record._name}:{record.id}:{first['id']}", "submitted": first["submitted"],
                "submitted_day": fields.Datetime.context_timestamp(record, submitted).date().isoformat(),
                "business_type": business, "project": project, "search_text": text,
                "target": {"work_item_origin": origin}, "round": (record, origin, archived)}

    def _round_item(self, record, origin, archived, section):
        steps = archived or record.review_ids._sc_review_steps()
        if not steps:
            return None
        env = record.env
        status = {"approved": "已同意", "rejected": "已驳回", "pending": "待审批", "waiting": "等待上一步"}
        rejected = any(step["status"] == "rejected" for step in steps)
        passed = all(step["status"] == "approved" for step in steps)
        state = ("rejected", "审批已驳回") if rejected else ("approved", record._sc_approval_progress_label("validated")) if passed else (
            ("closed", "本轮已结束") if archived else ("pending", record._sc_approval_progress_label("pending")))
        for step in steps:
            step["label"] = status[step["status"]]
            if step["status"] in ("pending", "waiting"):
                if archived or rejected:
                    step["label"] = "未办理"
                elif origin and step["id"] == origin["id"]:
                    step["label"] = "待我审批"
            step["actor"] = self._actor(env, step["done_by"])
        first = steps[0]
        submitted = fields.Datetime.to_datetime(first["submitted"])
        submitted_day = fields.Datetime.context_timestamp(record, submitted).date().isoformat()
        applicant = self._actor(env, first["requested_by"])
        facts = self._facts(record)
        business = next((f["value"] for f in facts if f["key"] == "variation_scope"), str(record._description))
        project = next((f["value"] for f in facts if f["key"] == "project_id"), "")
        label = str(record.display_name)
        target = {"model": record._name, "record_id": record.id, "route": ""}
        if origin:
            target["work_item_origin"] = origin
        business_state = ""
        state_field = record._state_field
        if record._name not in self._state_labels:
            meta = record.fields_get([state_field], attributes=["selection"]).get(state_field, {})
            self._state_labels[record._name] = dict(meta.get("selection") or [])
        if self._state_labels[record._name]:
            value = record.read([state_field])[0][state_field]
            business_state = record._sc_approval_state_label() or self._state_labels[record._name].get(value, "")
            # Preview is a batch preparation stage, not the beneficiary's access status.
            if record._name == "sc.business.role.change" and value == "preview":
                business_state = record.next_step_text or ""
        return {
            "key": f"{record._name}:{record.id}:{first['id']}", "section": section,
            "business_type": business, "record": {"label": label}, "project": project,
            "state": {"key": state[0], "label": state[1]}, "business_state": business_state,
            "applicant": applicant, "submitted": first["submitted"], "steps": steps, "facts": facts,
            "submitted_day": submitted_day,
            "search_text": " ".join([label, business, applicant, *(str(f.get("value", "")) for f in facts)]),
            "sort_values": {"submitted": first["submitted"]}, "target": target,
            "actions": [], "decisions": self._decisions(record) if origin else [],
            "source_authority": "sc.audit.log" if archived else "tier.review",
        }

    def _decision_result(self, env, step_id):
        """Read back only the caller's own decision, including immediate chain cleanup."""
        step = env["tier.review"].search([("id", "=", step_id), ("done_by", "=", env.uid)], limit=1)
        if step:
            model, rid, archived = step.model, step.res_id, None
        else:
            match = next(((model, rid, rows) for model, rid, rows in self._history(env, "completed", step_id=step_id)
                          if rows and any(r["id"] == step_id and r["done_by"] == env.uid for r in rows)), None)
            if not match:
                return None
            model, rid, archived = match
        try:
            record = self._history_record(env, model, rid)
            if not record:
                return None
            item = self._round_item(record, None, archived, "completed")
            if item:
                for row in item["steps"]:
                    if row["id"] == step_id and row["done_by"] == env.uid and row["status"] in ("approved", "rejected"):
                        return {"step_id": step_id, "decision": row["label"], "flow": item["state"]["label"],
                                "business": item["business_state"]}
        except (AccessError, MissingError):
            return None

    def _approvals(self):
        labels = {"todo": "待我审批", "completed": "我已审批", "initiated": "我发起的"}
        section = self.params.get("section")
        if section not in labels:
            section = "todo"
        company_id = int(self.params.get("company_id") or self.context.get("company_id") or self.env.company.id)
        if company_id not in self.env.companies.ids or not self.env.user.has_group("base.group_user"):
            raise AccessError("当前账号不能访问该公司审批。")
        env = self.env(context={**self.env.context, "allowed_company_ids": [company_id]})
        scope = {"company_ids": [company_id], "user_id": env.uid,
                 "project_id": selected_project_id_from_context(self.params, self.context)}
        menu = env.ref("smart_construction_core.menu_sc_my_approval")
        if not menu.active:
            raise AccessError("审批工作台未启用。")
        presentation = {
            "title": menu.name,
            "description": "按提交时间排序 · 审批结果与原单业务状态分别展示",
            "search_label": "搜索", "search_placeholder": "搜索单号、项目或申请人",
            "default_sort": "submitted", "sort_options": [{"key": "submitted", "label": "提交时间", "kind": "text_desc"}],
            "quick_links": [],
        }
        workspace = {"version": "approval-workspace-v1", "query_scope": scope, "presentation": presentation,
                     "sections": [{"key": k, "label": v, "items": []} for k, v in labels.items()],
                     "counts": {}, "source_authority": "tier.review + sc.audit.log"}
        if self.params.get("count_only"):
            workspace["total"] = sum(1 for _ in self._pending(env))
            return workspace
        if self.params.get("result_step"):
            workspace["outcome"] = self._decision_result(env, int(self.params["result_step"]))
        rows = []
        for record, origin, archived in self._rounds(env, section):
            try:
                item = self._round_index(record, origin, archived, search=bool(self.params.get("search")))
                if item:
                    rows.append(item)
            except (AccessError, MissingError):
                continue
        workspace["facets"] = {key: sorted({r[key] for r in rows if r[key]}) for key in ("business_type", "project")}
        page, size, rows, total = _page(rows, self.params)
        selected = next(s for s in workspace["sections"] if s["key"] == section)
        items = []
        for row in rows:
            try:
                item = self._round_item(*row["round"], section)
                if item:
                    items.append(item)
            except (AccessError, MissingError):
                continue
        selected.update(items=items, count=total)
        workspace.update(total=total, counts={section: total}, page=page, page_size=size, section=section)
        return workspace


def _page(rows, params):
    query = str(params.get("search") or "").strip().casefold()
    since, until = params.get("since"), params.get("until")
    rows = [row for row in rows if query in row["search_text"].casefold()
            and all(not params.get(key) or params[key] == row[key] for key in ("business_type", "project"))
            and (not since or row["submitted_day"] >= since)
            and (not until or row["submitted_day"] <= until)]
    rows.sort(key=lambda row: (row["submitted"], row["key"]), reverse=True)
    size = min(100, max(1, int(params.get("page_size") or 25)))
    requested = int(params.get("page") or 1)
    if params.get("focus_step"):
        focus = int(params["focus_step"])
        requested = next((i // size + 1 for i, row in enumerate(rows)
                          if (row["target"].get("work_item_origin") or {}).get("id") == focus), requested)
    page = max(1, min(requested, (len(rows) + size - 1) // size))
    start = (page - 1) * size
    return page, size, rows[start:start + size], len(rows)
