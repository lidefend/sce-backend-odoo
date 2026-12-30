"""Fail-closed semantic readiness check for a governed demo database."""

import json
import os

from odoo.exceptions import UserError
from odoo.addons.smart_core.core.platform_database_contract import resolve_platform_database
from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService


def require(condition, message):
    if not condition:
        raise UserError(message)


demo_module = env["ir.module.module"].sudo().search(  # noqa: F821
    [("name", "=", "smart_construction_demo")], limit=1
)
require(
    demo_module and demo_module.state == "installed",
    "DEMO_AUTHORITY_MODULE_MISSING: smart_construction_demo is not installed",
)

finance_user = env.ref(  # noqa: F821
    "smart_construction_demo.user_demo_role_finance", raise_if_not_found=False
)
require(
    finance_user and finance_user._name == "res.users" and finance_user.exists(),
    "DEMO_AUTHORITY_FINANCE_ROLE_XMLID_MISSING",
)
require(
    finance_user.active and finance_user.login == "demo_role_finance",
    "DEMO_AUTHORITY_FINANCE_ROLE_IDENTITY_INVALID",
)
finance_group = env.ref(  # noqa: F821
    "smart_construction_core.group_sc_role_finance_manager",
    raise_if_not_found=False,
)
require(
    finance_group and finance_group._name == "res.groups" and finance_group.exists(),
    "DEMO_AUTHORITY_FINANCE_GROUP_XMLID_MISSING",
)
require(
    finance_group in finance_user.groups_id,
    "DEMO_AUTHORITY_FINANCE_ROLE_MEMBERSHIP_MISSING",
)

company = env.ref("base.main_company")  # noqa: F821
cny = env.ref("base.CNY", raise_if_not_found=False)  # noqa: F821
require(cny and company.currency_id == cny, "DEMO_AUTHORITY_COMPANY_CNY_MISSING")
sale_tax = (
    env["account.tax"]  # noqa: F821
    .sudo()
    .with_company(company)
    .with_context(active_test=False, allowed_company_ids=[company.id])
    .search(
        [
            ("company_id", "=", company.id),
            ("type_tax_use", "=", "sale"),
            ("amount_type", "=", "percent"),
            ("amount", "=", 9.0),
        ],
        limit=1,
    )
)
require(sale_tax, "DEMO_AUTHORITY_SALE_TAX_9_MISSING")

# Identity readback only. Widget validation belongs to the explicit freeze.
product_key = "construction.standard"
service = EditionReleaseSnapshotService(env)  # noqa: F821
draft = service.build_policy_draft_contract(product_key=product_key, _deferred_widget_targets=[])
delta = draft["diff_from_active"]
fields = ("fingerprint", "policy_sha256", "page_count", "total_page_count")
current = {key: draft[key] for key in fields}
platform_db = resolve_platform_database(env)  # noqa: F821
receipt = {
    "source_revision": os.environ["PRODUCT_RELEASE_SOURCE_REVISION"],
    "database": env.cr.dbname,  # noqa: F821
    "platform_db": platform_db,
    "platform_readback": "COLOCATED" if platform_db == env.cr.dbname else "EXTERNAL_NOT_CHECKED",  # noqa: F821
    "product_key": product_key,
    "current_draft": current,
    "diff_from_active": delta,
    "effective_snapshot": None,
}
if not delta["base_snapshot_id"]:
    receipt["status"] = "NO_ACTIVE_SNAPSHOT"
else:
    snapshot = env["sc.edition.release.snapshot"].sudo().browse(delta["base_snapshot_id"])  # noqa: F821
    frozen = (snapshot.snapshot_json or {}).get("release_draft")
    if not isinstance(frozen, dict):
        frozen = {}
    published = {key: frozen.get(key) for key in fields}
    receipt["effective_snapshot"] = {"snapshot_id": snapshot.id, "version": snapshot.version, **published}
    if not published["fingerprint"] or not published["policy_sha256"]:
        receipt["status"] = "SNAPSHOT_DRAFT_UNAVAILABLE"
    else:
        receipt["status"] = "CURRENT" if current == published else "PENDING_PUBLICATION"
print("LOCAL_DEV_PRODUCT_RELEASE_READBACK=" + json.dumps(receipt, ensure_ascii=False, sort_keys=True))
if receipt["status"] == "SNAPSHOT_DRAFT_UNAVAILABLE":
    print("[local.dev] 本库有效快照缺少草稿摘要，无法对账。模块升级未发布快照。")
elif receipt["status"] in {"NO_ACTIVE_SNAPSHOT", "PENDING_PUBLICATION"}:
    print("[local.dev] 产品配置待发布，模块升级未发布快照。单库发布入口为 local.dev.product_release.prepare PRODUCT_RELEASE_SCOPE=local")

print(
    "[local.dev.demo.authority] PASS "
    f"db={env.cr.dbname} module=installed finance_xmlid=present "  # noqa: F821
    "finance_membership=authoritative "
    "company_currency=CNY sale_tax_9=present"
)
