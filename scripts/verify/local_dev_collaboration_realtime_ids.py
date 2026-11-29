"""Resolve the governed two-user realtime collaboration target without writes."""

import json


SENDER_LOGIN = "pm1"
RECIPIENT_LOGIN = "ct1"


def user_identity(user):
    return {
        "id": int(user.id),
        "login": user.login,
        "name": user.name,
        "partner_id": int(user.partner_id.id),
        "notification_type": user.notification_type,
    }


def can_access(record, user, operation):
    actor_record = record.with_user(user).with_context(
        allowed_company_ids=user.company_ids.ids,
        active_test=False,
    )
    try:
        actor_record.check_access_rights(operation)
        actor_record.check_access_rule(operation)
    except Exception:
        return False
    return True


sender = env["res.users"].sudo().search(
    [("login", "=", SENDER_LOGIN), ("active", "=", True)],
    limit=1,
)
recipient = env["res.users"].sudo().search(
    [("login", "=", RECIPIENT_LOGIN), ("active", "=", True)],
    limit=1,
)
if not sender.active or not recipient.active:
    raise RuntimeError("realtime collaboration users must be active")
if sender.company_id != recipient.company_id:
    raise RuntimeError("realtime collaboration users must share the active company")

Project = env["project.project"].with_context(active_test=False)
projects = Project.search([("active", "=", True)], order="id", limit=200)
primary = None
secondary = None
for record in projects:
    if not can_access(record, sender, "write"):
        continue
    if not can_access(record, recipient, "read"):
        continue
    if primary is None:
        primary = record
        continue
    if record.id != primary.id:
        secondary = record
        break
if not primary or not secondary:
    raise RuntimeError("no pair of shared project projects is accessible to both users")

menu = env.ref("smart_construction_core.menu_sc_project_dashboard")
action = menu.sudo().action
if action.res_model != "project.project":
    raise RuntimeError("project collaboration menu does not target project.project")

payload = {
    "database": env.cr.dbname,
    "menu_id": int(menu.id),
    "action_id": int(action.id),
    "sender": user_identity(sender),
    "recipient": user_identity(recipient),
    "record": {
        "model": "project.project",
        "id": int(primary.id),
        "name": primary.display_name,
    },
    "unrelated_record": {
        "model": "project.project",
        "id": int(secondary.id),
        "name": secondary.display_name,
    },
}
print(
    "LOCAL_DEV_COLLABORATION_REALTIME_JSON=%s"
    % json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
)
