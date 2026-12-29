"""Installed safety disclosure project and recovery assertions."""
from odoo.exceptions import UserError, ValidationError

from odoo.addons.smart_core.core.native_relation_context import (
    candidate_dependency_status, load_relation_view, relation_fields,
)
from odoo.addons.smart_core.handlers.api_data import ApiDataHandler


def assert_safety_disclosure_project_scope(case, actor, home, other):
    case.assertFalse(actor.su)
    plans = actor["sc.safety.plan"]
    disclosures = actor["sc.safety.disclosure"]
    home_plan, other_plan, draft_plan = plans.create([
        {"name": "Home approved source", "project_id": home.id, "description": "Protect the edge"},
        {"name": "Other approved source", "project_id": other.id, "description": "Protect the trench"},
        {"name": "Home draft source", "project_id": home.id, "description": "Check the trench"},
    ])
    approved = home_plan | other_plan
    approved.action_submit()
    case.assertEqual(approved.mapped("state"), ["approved", "approved"])
    plan_ids = (approved | draft_plan).ids
    plan_domain = [("id", "in", plan_ids)]
    case.assertEqual(set(plans.search(plan_domain).ids), set(plan_ids))

    view = actor.ref("smart_construction_core.view_sc_safety_disclosure_form")
    action = case.env.ref("smart_construction_core.menu_sc_safety_disclosure_v2").action
    case.assertEqual(action.res_model, disclosures._name)
    action_form, = [view_id for view_id, kind in action.views if kind == "form"]
    case.assertEqual(disclosures.get_view(view_id=action_form, view_type="form")["id"], view.id)
    form = load_relation_view(disclosures, view.id)
    (locator, node), = [(path, field) for path, field in relation_fields(form) if field.get("name") == "safety_plan_id"]
    case.assertEqual(candidate_dependency_status(disclosures, 0, "safety_plan_id", "{}", node.get("domain")), (
        "requires_draft_values", {"parent_field": "project_id", "target_field": "project_id", "operator": "="},
    ))
    reference = {"model": disclosures._name, "view_id": view.id, "field": "safety_plan_id", "locator": locator}
    api = ApiDataHandler(actor)
    for project, expected in ((home, home_plan | draft_plan), (other, other_plan)):
        candidates, _meta = api.handle(params={
            "op": "list", "model": plans._name, "fields": ["id"],
            "domain": [*plan_domain, ("project_id", "=", project.id)],
            "relation_context": {**reference, "record_id": 0},
        })
        case.assertEqual({row["id"] for row in candidates["records"]}, set(expected.ids))

    values = {"name": "Crew briefing", "project_id": home.id, "participant_note": "Crew", "content": "Edge protection"}
    cross_project_error = "关联安全方案必须属于安全交底的项目"
    with case.assertRaisesRegex(ValidationError, cross_project_error):
        disclosures.create(dict(values, safety_plan_id=other_plan.id))
    case.assertFalse(disclosures.search_count([("name", "=", values["name"])]))

    disclosure = disclosures.create(dict(values, safety_plan_id=draft_plan.id))
    candidates, _meta = api.handle(params={
        "op": "list", "model": plans._name, "fields": ["id"], "domain": plan_domain,
        "relation_context": {**reference, "record_id": disclosure.id},
    })
    case.assertEqual({row["id"] for row in candidates["records"]}, set((home_plan | draft_plan).ids))
    with case.assertRaisesRegex(UserError, "关联安全施工方案审批通过后"):
        disclosure.action_submit()
    case.assertEqual(disclosure.state, "draft")
    disclosure.write({"safety_plan_id": home_plan.id})
    for changes in ({"project_id": other.id}, {"safety_plan_id": other_plan.id}):
        with case.assertRaisesRegex(ValidationError, cross_project_error):
            disclosure.write(changes)
        disclosure.invalidate_recordset()
        case.assertEqual((disclosure.project_id.id, disclosure.safety_plan_id.id), (home.id, home_plan.id))
    disclosure.write({"project_id": other.id, "safety_plan_id": other_plan.id})
    case.assertEqual((disclosure.project_id.id, disclosure.safety_plan_id.id), (other.id, other_plan.id))

    disclosure.write({"project_id": home.id, "safety_plan_id": draft_plan.id})
    draft_plan.write({"project_id": other.id})
    draft_plan.action_submit()
    case.assertEqual(draft_plan.state, "approved")
    with case.assertRaisesRegex(ValidationError, cross_project_error):
        disclosure.action_submit()
    case.assertEqual(disclosure.state, "draft")
    disclosure.action_cancel()
    case.assertEqual(disclosure.state, "cancel")
    disclosure.action_reset_draft()
    case.assertEqual((disclosure.state, disclosure.safety_plan_id.id), ("draft", draft_plan.id))
    disclosure.write({"safety_plan_id": False})
    case.assertFalse(disclosure.safety_plan_id)
    disclosure.write({"safety_plan_id": home_plan.id})
    disclosure.action_submit()
    case.assertEqual((disclosure.state, disclosure.safety_plan_id.id), ("approved", home_plan.id))
    print("SAFETY_DISCLOSURE_PROJECT_SCOPE=ordinary_actor_candidates_cross_project_rejected_recovered_and_submitted", flush=True)
    return view.id
