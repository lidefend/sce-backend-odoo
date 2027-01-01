"""Prepare bounded #1498 clean-demo fixtures and report runtime identities."""

import hashlib
import json
import os

from odoo.exceptions import AccessDenied


TARGET_WBS_NAME = "P4-1498-RUNTIME-WP-20270101"
TARGET_WBS_CODE = "P4-1498-RT-WP-20270101"
PROGRESS_NOTE = "P4-1500-1504-RUNTIME-PROGRESS-20270101"
FOREIGN_PROJECT_NAME = "P4-1498-OTHER-PROJECT"
FOREIGN_WBS_NAME = "P4-1498-FOREIGN-WP"
READER_LOGIN = "p4_1498_project_reader"


def xmlid(record):
    return record.get_external_id().get(record.id, "")


if env.cr.dbname != "sc_clean":
    raise RuntimeError("project progress 1498 fixture requires sc_clean")

project = env["project.project"].sudo().browse(3)
if not project.exists() or project.company_id.id != 1 or not project.user_id:
    raise RuntimeError("project 3 identity or manager assignment drifted")
user = project.user_id
if not user.active:
    raise RuntimeError("project 3 manager is not active")
if (
    not user.has_group("smart_construction_core.group_sc_cap_project_manager")
    or not user.has_group("smart_construction_core.group_sc_cap_project_user")
):
    raise RuntimeError("project 3 manager lacks the ordinary project-manager role")
if user.id == env.ref("base.user_admin").id:
    raise RuntimeError("project 3 manager is the platform administrator")
fixture_password = os.environ.get("SC_ACCEPTANCE_FIXTURE_PASSWORD", "")
if not fixture_password:
    raise RuntimeError("registered acceptance fixture password is missing")
credential_user = user.with_user(user)
try:
    credential_user._check_credentials(fixture_password, {"interactive": True})
except AccessDenied:
    user.write({"password": fixture_password})
    credential_user = user.with_user(user)
    credential_user._check_credentials(fixture_password, {"interactive": True})

base_user = env.ref("base.group_user")
project_user_group = env.ref(
    "smart_construction_core.group_sc_cap_project_user"
)
users = env["res.users"].sudo().with_context(no_reset_password=True)
reader = users.search([("login", "=", READER_LOGIN)], limit=1)
reader_groups = base_user | project_user_group
if reader:
    if reader.company_id.id != 1 or 1 not in reader.company_ids.ids:
        raise RuntimeError("project reader company mismatch")
    if set(reader_groups.ids) - set(reader.groups_id.ids):
        raise RuntimeError("project reader lost required role")
else:
    reader = users.create({
        "login": READER_LOGIN,
        "name": "P4 #1498 项目只读角色",
        "active": True,
        "company_id": 1,
        "company_ids": [(6, 0, [1])],
        "groups_id": [(6, 0, reader_groups.ids)],
    })

reader_work = env["construction.work.breakdown"].with_user(reader)
reader_denied = {
    "create": not reader_work.check_access_rights("create", raise_exception=False),
    "write": not reader_work.check_access_rights("write", raise_exception=False),
    "unlink": not reader_work.check_access_rights("unlink", raise_exception=False),
}
if not all(reader_denied.values()):
    raise RuntimeError(f"project read role unexpectedly can maintain work packages: {reader_denied}")

foreign_projects = env["project.project"].sudo().search([
    ("name", "=", FOREIGN_PROJECT_NAME),
    ("company_id", "=", 1),
])
if len(foreign_projects) > 1:
    raise RuntimeError("foreign project fixture is not unique")
if foreign_projects:
    foreign_project = foreign_projects.ensure_one()
    if foreign_project.user_id != user:
        raise RuntimeError("foreign project fixture manager drifted")
else:
    foreign_project = env["project.project"].sudo().create({
        "name": FOREIGN_PROJECT_NAME,
        "company_id": 1,
        "user_id": user.id,
    })

foreign_works = env["construction.work.breakdown"].sudo().search([
    ("name", "=", FOREIGN_WBS_NAME),
    ("project_id", "=", foreign_project.id),
])
if len(foreign_works) > 1:
    raise RuntimeError("foreign work-package fixture is not unique")
if foreign_works:
    foreign_work = foreign_works.ensure_one()
else:
    foreign_work = env["construction.work.breakdown"].sudo().create({
        "name": FOREIGN_WBS_NAME,
        "code": "P4-1498-FOREIGN",
        "project_id": foreign_project.id,
        "level_type": "work_package",
    })

foreign_work_visible = foreign_work.with_user(user)
foreign_work_visible.check_access_rights("read")
foreign_work_visible.check_access_rule("read")

project_menu = env.ref("smart_construction_core.menu_sc_project_project")
project_action = env.ref("smart_construction_core.action_sc_project_list")
progress_menu = env.ref("smart_construction_core.menu_sc_construction_progress")
progress_action = env.ref("smart_construction_core.action_project_progress_entry")
if project_menu.action != project_action or project_action.res_model != "project.project":
    raise RuntimeError("project menu/action authority mismatch")
if progress_menu.action != progress_action or progress_action.res_model != "project.progress.entry":
    raise RuntimeError("progress menu/action authority mismatch")

target_works = env["construction.work.breakdown"].sudo().search([
    ("project_id", "=", project.id),
    ("name", "=", TARGET_WBS_NAME),
])
if len(target_works) > 1:
    raise RuntimeError("target work package is not unique")
target_work = target_works.ensure_one() if target_works else env["construction.work.breakdown"]

target_progress = env["project.progress.entry"].sudo().search([
    ("project_id", "=", project.id),
    ("note", "=", PROGRESS_NOTE),
])
if len(target_progress) > 1:
    raise RuntimeError("target progress is not unique")
target_progress = target_progress.ensure_one() if target_progress else env["project.progress.entry"]

unrelated_works = env["construction.work.breakdown"].sudo().search([
    ("project_id", "=", project.id),
    ("id", "not in", target_work.ids),
], order="id")
unrelated_progress = env["project.progress.entry"].sudo().search([
    ("project_id", "=", project.id),
    ("id", "not in", target_progress.ids),
], order="id")
project_progress = env["project.progress.entry"].sudo().search([
    ("project_id", "=", project.id),
], order="id")
project_progress_source_count = len(project_progress)
project_progress_source_rate = max(
    (float(row.progress_rate or 0.0) for row in project_progress),
    default=0.0,
)
fixture_state = {
    "foreign_project": {
        "id": int(foreign_project.id),
        "name": foreign_project.name,
        "manager_id": int(foreign_project.user_id.id),
        "write_date": foreign_project.write_date.isoformat() if foreign_project.write_date else "",
    },
    "foreign_work": {
        "id": int(foreign_work.id),
        "name": foreign_work.name,
        "code": foreign_work.code or "",
        "project_id": int(foreign_work.project_id.id),
        "write_date": foreign_work.write_date.isoformat() if foreign_work.write_date else "",
    },
    "reader": {
        "id": int(reader.id),
        "login": reader.login,
        "groups": sorted(xmlid(group) for group in reader_groups),
    },
    "unrelated_works": [
        {"id": int(row.id), "name": row.name, "write_date": row.write_date.isoformat() if row.write_date else ""}
        for row in unrelated_works
    ],
    "unrelated_progress": [
        {
            "id": int(row.id),
            "state": row.state,
            "progress_rate": float(row.progress_rate),
            "write_date": row.write_date.isoformat() if row.write_date else "",
        }
        for row in unrelated_progress
    ],
    "reader_denied": reader_denied,
    "foreign_work_visible_to_user": True,
}
target = {
    "database": env.cr.dbname,
    "user": {
        "id": int(user.id),
        "login": user.login,
        "xmlid": xmlid(user),
        "company_id": int(user.company_id.id),
        "data_company_ids": list(user.with_user(user)._sc_data_company_ids()),
    },
    "project": {
        "id": int(project.id),
        "name": project.name,
        "manager_id": int(project.user_id.id),
        "progress_entry_count": int(project.progress_entry_count),
        "progress_rate_latest": float(project.progress_rate_latest),
        "progress_entry_source_count": project_progress_source_count,
        "progress_rate_latest_source": project_progress_source_rate,
    },
    "project_entry": {
        "menu": {"id": int(project_menu.id), "xmlid": xmlid(project_menu)},
        "action": {
            "id": int(project_action.id),
            "xmlid": xmlid(project_action),
            "model": project_action.res_model,
        },
    },
    "progress_entry": {
        "menu": {"id": int(progress_menu.id), "xmlid": xmlid(progress_menu)},
        "action": {
            "id": int(progress_action.id),
            "xmlid": xmlid(progress_action),
            "model": progress_action.res_model,
        },
    },
    "foreign_project": {
        "id": int(foreign_project.id),
        "name": foreign_project.name,
    },
    "foreign_work": {
        "id": int(foreign_work.id),
        "name": foreign_work.name,
        "code": foreign_work.code or "",
    },
    "target_work": {
        "id": int(target_work.id),
        "name": target_work.name,
        "code": target_work.code or "",
        "project_id": int(target_work.project_id.id),
        "level_type": target_work.level_type or "",
        "create_uid": int(target_work.create_uid.id),
    } if target_work else None,
    "target_progress": {
        "id": int(target_progress.id),
        "project_id": int(target_progress.project_id.id),
        "wbs_id": int(target_progress.wbs_id.id),
        "qty_done": float(target_progress.qty_done),
        "qty_cum": float(target_progress.qty_cum),
        "progress_rate": float(target_progress.progress_rate),
        "state": target_progress.state,
        "note": target_progress.note or "",
        "create_uid": int(target_progress.create_uid.id),
    } if target_progress else None,
    "reader_denied": reader_denied,
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(fixture_state, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")
    ).hexdigest(),
}
env.cr.commit()
print(
    "PROJECT_PROGRESS_1498_TARGET="
    + json.dumps(target, ensure_ascii=True, separators=(",", ":"))
)
