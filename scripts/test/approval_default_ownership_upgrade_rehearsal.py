"""Replay the PC-04 approval-default ownership repair on a disposable database."""
import json
import os

from odoo import api


SCENARIO = "approval_default_ownership"
STATE_KEY = "sc_test.approval_default_ownership_upgrade_rehearsal"
PREVIOUS_VERSION = "17.0.0.203"
CURRENT_VERSION = "17.0.0.204"
PRODUCT_POLICY_XMLIDS = (
    "approval_policy_project_contract",
    "approval_policy_general_contract",
    "approval_policy_material_plan",
    "approval_policy_material_outbound",
    "approval_policy_purchase_order",
    "approval_policy_settlement_order",
    "approval_policy_payment_request",
    "approval_policy_expense_claim",
    "approval_policy_receipt_income",
    "approval_policy_payment_execution",
    "approval_policy_invoice_registration",
    "approval_policy_financing_loan",
    "approval_policy_self_funding_registration",
    "approval_policy_treasury_reconciliation",
    "approval_policy_settlement_adjustment",
)
POLICY_FIELDS = [
    "id",
    "name",
    "code",
    "active",
    "sequence",
    "company_id",
    "target_model",
    "approval_required",
    "trigger",
    "mode",
    "runtime_state",
    "manager_scope_key",
    "manager_group_id",
    "note",
    "write_date",
]
POLICY_BUSINESS_FIELDS = [
    "name",
    "code",
    "active",
    "sequence",
    "target_model",
    "approval_required",
    "trigger",
    "mode",
    "runtime_state",
    "manager_scope_key",
    "manager_group_id",
    "note",
]
STEP_FIELDS = [
    "id",
    "policy_id",
    "active",
    "sequence",
    "name",
    "approval_scope_key",
    "approve_group_id",
    "tier_definition_id",
    "amount_min",
    "amount_max",
    "currency_id",
    "condition_note",
    "note",
    "write_date",
]
STEP_BUSINESS_FIELDS = [
    "id",
    "active",
    "sequence",
    "name",
    "approval_scope_key",
    "approve_group_id",
    "amount_min",
    "amount_max",
    "condition_note",
    "note",
]


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _record_snapshot(record, fields):
    row = record.read(fields)[0]
    return _plain({
        field: (
            row[field][0]
            if isinstance(row.get(field), (list, tuple)) and len(row[field]) == 2
            and isinstance(row[field][0], int)
            else row.get(field)
        )
        for field in fields
    })


def _policy_snapshot(policy):
    return {
        "policy": _record_snapshot(policy, POLICY_FIELDS),
        "policy_business": _record_snapshot(policy, POLICY_BUSINESS_FIELDS),
        "steps": [
            _record_snapshot(step, STEP_FIELDS)
            for step in policy.with_context(active_test=False).step_ids.sorted(
                lambda step: (step.sequence, step.id)
            )
        ],
        "steps_business": [
            _record_snapshot(step, STEP_BUSINESS_FIELDS)
            for step in policy.with_context(active_test=False).step_ids.sorted(
                lambda step: (step.sequence, step.id)
            )
        ],
    }


def _default_audit(env):
    rows = []
    for name in PRODUCT_POLICY_XMLIDS:
        policy = env.ref(
            "smart_construction_core." + name,
            raise_if_not_found=False,
        )
        assert policy, "missing product default policy: " + name
        rows.append({
            "xmlid": "smart_construction_core." + name,
            "id": policy.id,
            "company_id": policy.company_id.id or False,
            "write_date": _plain(policy.write_date),
        })
    return rows


def _assert_after_upgrade(env, state, phase):
    module = env["ir.module.module"].sudo().search([
        ("name", "=", "smart_construction_core"),
    ], limit=1)
    assert module.state == "installed"
    assert module.latest_version == CURRENT_VERSION, module.latest_version
    Policy = env["sc.approval.policy"].sudo().with_context(active_test=False)
    defaults_after = _default_audit(env)
    assert len(defaults_after) == 15
    assert all(not row["company_id"] for row in defaults_after), defaults_after

    default_ids = {row["id"] for row in state["defaults_before"]}
    for before, after in zip(state["defaults_before"], defaults_after):
        current = env["sc.approval.policy"].sudo().browse(after["id"])
        snapshot = _policy_snapshot(current)
        stored = state["default_snapshots"][before["xmlid"]]
        assert snapshot["policy_business"] == stored["policy_business"], before["xmlid"]
        assert snapshot["steps_business"] == stored["steps_business"], before["xmlid"]
        assert after["write_date"] == before["write_date"], before["xmlid"]

    non_defaults_after = [
        _policy_snapshot(policy)
        for policy in Policy.search([("id", "not in", sorted(default_ids))])
    ]
    assert non_defaults_after == state["non_defaults_before"], (
        "enterprise policy or steps changed",
        non_defaults_after,
        state["non_defaults_before"],
    )

    company_a = env["res.company"].browse(state["company_a_id"])
    company_b = env["res.company"].browse(state["company_b_id"])
    shared = env.ref(
        "smart_construction_core.approval_policy_project_contract"
    )
    enterprise = Policy.browse(state["enterprise_policy_id"])
    assert enterprise.exists()
    assert Policy.get_active_policy(
        "construction.contract",
        company=company_a,
    ) == shared
    assert Policy.get_active_policy(
        "construction.contract",
        company=company_b,
    ) == enterprise
    print(
        "APPROVAL_OWNERSHIP_UPGRADE_EVIDENCE=" + json.dumps({
            "phase": phase,
            "status": "passed",
            "database": env.cr.dbname,
            "module_version": module.latest_version,
            "defaults_before": state["defaults_before"],
            "defaults_after": defaults_after,
            "enterprise_policy_id": enterprise.id,
            "enterprise_unchanged": True,
            "company_a_effective_policy_id": shared.id,
            "company_b_effective_policy_id": enterprise.id,
        }, ensure_ascii=False),
        flush=True,
    )


def run(env):
    expected_database = os.environ.get("SC_TEST_DB_NAME", "")
    if (
        not expected_database.startswith("sc_test_")
        or env.cr.dbname != expected_database
        or os.environ.get("SC_ENVIRONMENT") != "test"
        or os.environ.get("SC_TEST_UPGRADE_REHEARSAL") != SCENARIO
    ):
        raise RuntimeError(
            "Only the governed fresh local.test upgrade attempt may run this fixture"
        )
    phase = os.environ.get("SC_APPROVAL_OWNERSHIP_UPGRADE_PHASE")
    assert phase in ("prepare", "after_upgrade_1", "after_upgrade_2")
    params = env["ir.config_parameter"].sudo()
    if phase == "prepare":
        assert not params.get_param(STATE_KEY), "fixture must start from a fresh database"
        module = env["ir.module.module"].sudo().search([
            ("name", "=", "smart_construction_core"),
        ], limit=1)
        assert module.latest_version == CURRENT_VERSION, module.latest_version
        defaults = [
            env.ref("smart_construction_core." + name)
            for name in PRODUCT_POLICY_XMLIDS
        ]
        assert all(not policy.company_id for policy in defaults), (
            "fresh install must ship all approval defaults as shared"
        )
        company_a = env.company
        env.cr.execute(
            """
            UPDATE sc_approval_policy
               SET company_id = %s
             WHERE id = ANY(%s)
            """,
            (company_a.id, [policy.id for policy in defaults]),
        )
        for policy in defaults:
            policy.invalidate_recordset(["company_id", "write_date"])
        defaults_before = _default_audit(env)
        assert all(row["company_id"] == company_a.id for row in defaults_before)
        default_snapshots = {
            row["xmlid"]: _policy_snapshot(
                env["sc.approval.policy"].sudo().browse(row["id"])
            )
            for row in defaults_before
        }

        company_b = env["res.company"].create({
            "name": "Synthetic approval policy upgrade company",
        })
        enterprise = env["sc.approval.policy"].sudo().create({
            "name": "Synthetic enterprise contract approval",
            "code": "synthetic_pc04_enterprise_contract",
            "company_id": company_b.id,
            "target_model": "construction.contract",
            "approval_required": True,
            "mode": "linear",
            "trigger": "confirm",
            "runtime_state": "tier_validation",
            "sequence": 15,
            "manager_scope_key": "contract_manager",
            "note": "Enterprise-owned policy that must survive the product default migration.",
            "step_ids": [
                (0, 0, {
                    "name": "Enterprise contract review",
                    "approval_scope_key": "contract_manager",
                    "sequence": 10,
                }),
                (0, 0, {
                    "name": "Enterprise executive review",
                    "approval_scope_key": "executive",
                    "sequence": 20,
                }),
            ],
        })
        default_ids = {row["id"] for row in defaults_before}
        non_defaults_before = [
            _policy_snapshot(policy)
            for policy in env["sc.approval.policy"].sudo().with_context(
                active_test=False
            ).search([("id", "not in", sorted(default_ids))])
        ]
        module.write({"latest_version": PREVIOUS_VERSION})
        state = {
            "company_a_id": company_a.id,
            "company_b_id": company_b.id,
            "enterprise_policy_id": enterprise.id,
            "defaults_before": defaults_before,
            "default_snapshots": default_snapshots,
            "non_defaults_before": non_defaults_before,
        }
        params.set_param(STATE_KEY, json.dumps(state, ensure_ascii=False))
        print(
            "APPROVAL_OWNERSHIP_UPGRADE_EVIDENCE=" + json.dumps({
                "phase": phase,
                "status": "passed",
                "database": env.cr.dbname,
                "module_version_before": PREVIOUS_VERSION,
                "defaults_before": defaults_before,
                "enterprise_policy_count": len(non_defaults_before),
                "enterprise_policy_id": enterprise.id,
            }, ensure_ascii=False),
            flush=True,
        )
        env.cr.commit()
        return

    state = json.loads(params.get_param(STATE_KEY))
    env = api.Environment(
        env.cr,
        env.uid,
        {**env.context, "allowed_company_ids": [state["company_a_id"]]},
        su=True,
    )
    _assert_after_upgrade(env, state, phase)


try:
    run(env)
except Exception:
    env.cr.rollback()
    raise
