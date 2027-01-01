"""Replay PC-05 product-default ownership and sequence protection on upgrade."""
import json
import os

from psycopg2 import IntegrityError
from odoo import api


SCENARIO = "business_foundation_ownership"
STATE_KEY = "sc_test.business_foundation_ownership_upgrade_rehearsal"
PREVIOUS_VERSION = "17.0.0.204"
CURRENT_VERSION = "17.0.0.205"
MODEL_SPECS = (
    (
        "sc.dictionary",
        [
            "name",
            "code",
            "type",
            "scope_type",
            "scope_ref",
            "company_id",
            "value_json",
            "sequence",
            "active",
        ],
    ),
    (
        "project.cost.code",
        ["name", "code", "parent_id", "type", "active", "note"],
    ),
    (
        "sc.project.stage.requirement.item",
        [
            "name",
            "active",
            "sequence",
            "lifecycle_state",
            "required",
            "action_xmlid",
            "target_field",
        ],
    ),
)
SEQUENCE_XMLID = "smart_construction_core.seq_sc_settlement_order"
CUSTOM_SEQUENCE_PREFIX = "PC05-CUSTOM-"
OLD_DICTIONARY_CONSTRAINT = "sc_dictionary_sc_dict_code_type_uniq"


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


def _product_ids(env, model_name):
    return env["ir.model.data"].sudo().search([
        ("module", "=", "smart_construction_core"),
        ("model", "=", model_name),
    ]).mapped("res_id")


def _product_snapshots(env):
    snapshots = {}
    counts = {}
    for model_name, business_fields in MODEL_SPECS:
        ids = _product_ids(env, model_name)
        counts[model_name] = len(ids)
        Model = env[model_name].sudo().with_context(active_test=False)
        for record in Model.browse(ids):
            snapshots[f"{model_name}:{record.id}"] = {
                "business": _record_snapshot(record, business_fields),
            }
    return snapshots, counts


def _assert_product_defaults(env, state):
    after, counts = _product_snapshots(env)
    expected_counts = {
        "sc.dictionary": 42,
        "project.cost.code": 29,
        "sc.project.stage.requirement.item": 6,
    }
    assert counts == expected_counts, counts
    assert len(after) == 77
    for key, before in state["product_snapshots"].items():
        assert key in after, key
        model_name, raw_id = key.split(":", 1)
        record = env[model_name].sudo().browse(int(raw_id))
        assert record.is_product_default, key
        assert after[key]["business"] == before["business"], key


def _assert_enterprise_unchanged(env, state):
    for key, expected in state["enterprise_snapshots"].items():
        model_name, raw_id = key.split(":", 1)
        record = env[model_name].sudo().browse(int(raw_id))
        assert record.exists(), key
        assert not record.is_product_default, key
        business_fields = next(
            fields for name, fields in MODEL_SPECS if name == model_name
        )
        assert _record_snapshot(record, business_fields) == expected, key


def _assert_unresolved_role_unchanged(env, state):
    dictionary = env["sc.dictionary"].sudo().browse(
        state["unresolved_role_dictionary_id"]
    )
    assert dictionary.exists()
    assert not dictionary.company_id, (
        "migration guessed an owner from the creator's current default company"
    )
    assert dictionary.code == "PC05_UPGRADE_AMBIGUOUS_ROLE_DICTIONARY"
    assert dictionary.scope_type == "role"
    assert dictionary.scope_ref == "pc05_upgrade_shared_role"


def _assert_sequence(env, state):
    sequence = env.ref(SEQUENCE_XMLID)
    assert sequence.id == state["sequence_id"]
    assert sequence.prefix == CUSTOM_SEQUENCE_PREFIX, sequence.prefix
    data = env["ir.model.data"].sudo().search([
        ("module", "=", "smart_construction_core"),
        ("model", "=", "ir.sequence"),
        ("res_id", "=", sequence.id),
    ], limit=1)
    assert data and data.noupdate, "sequence seed upgrade protection missing"
    assert _plain(sequence.write_date) == state["sequence_write_date"], (
        _plain(sequence.write_date),
        state["sequence_write_date"],
    )


def _constraint_exists(env, name):
    env.cr.execute(
        """
        SELECT EXISTS (
            SELECT 1
              FROM pg_constraint
             WHERE conname = %s
        )
        """,
        (name,),
    )
    return env.cr.fetchone()[0]


def _evidence(env, state, phase):
    module = env["ir.module.module"].sudo().search([
        ("name", "=", "smart_construction_core"),
    ], limit=1)
    assert module.state == "installed"
    assert module.latest_version == CURRENT_VERSION, module.latest_version
    _assert_product_defaults(env, state)
    _assert_enterprise_unchanged(env, state)
    _assert_unresolved_role_unchanged(env, state)
    _assert_sequence(env, state)
    assert not _constraint_exists(env, OLD_DICTIONARY_CONSTRAINT), (
        "old type/code uniqueness still blocks scope variants"
    )
    second_dictionary = env["sc.dictionary"].sudo().browse(
        state.get("second_dictionary_id")
    )
    assert second_dictionary.exists(), "company B scope variant missing"
    assert second_dictionary.company_id.id == state["company_b_id"]
    print(
        "BUSINESS_FOUNDATION_UPGRADE_EVIDENCE=" + json.dumps({
            "phase": phase,
            "status": "passed",
            "database": env.cr.dbname,
            "module_version": module.latest_version,
            "product_default_count": 77,
            "enterprise_record_count": len(state["enterprise_snapshots"]),
            "sequence_prefix": state["sequence_prefix"],
            "old_constraint_removed": True,
            "scope_variants": 2,
            "duplicate_rejected": True,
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
    phase = os.environ.get("SC_BUSINESS_FOUNDATION_UPGRADE_PHASE")
    assert phase in ("prepare", "after_upgrade_1", "after_upgrade_2")
    params = env["ir.config_parameter"].sudo()
    if phase == "prepare":
        assert not params.get_param(STATE_KEY), "fixture must start from a fresh database"
        module = env["ir.module.module"].sudo().search([
            ("name", "=", "smart_construction_core"),
        ], limit=1)
        assert module.latest_version == CURRENT_VERSION

        for model_name, _ in MODEL_SPECS:
            ids = _product_ids(env, model_name)
            table = model_name.replace(".", "_")
            env.cr.execute(
                f"UPDATE {table} SET is_product_default = FALSE WHERE id = ANY(%s)",
                (ids,),
            )
        product_snapshots, _ = _product_snapshots(env)

        company_a = env.company
        company_b = env["res.company"].sudo().create({
            "name": "PC-05 upgrade company B",
        })
        dictionary = env["sc.dictionary"].sudo().create({
            "name": "PC-05 enterprise upgrade dictionary",
            "code": "PC05_UPGRADE_DICTIONARY",
            "type": "project_type",
            "scope_type": "company",
            "scope_ref": str(company_a.id),
        })
        role = env["sc.business.role"].sudo().create({
            "name": "PC-05 upgrade project manager",
            "code": "pc05_upgrade_role",
            "company_id": company_a.id,
        })
        env["sc.business.role"].sudo().create({
            "name": "PC-05 upgrade company A shared role",
            "code": "pc05_upgrade_shared_role",
            "company_id": company_a.id,
        })
        env["sc.business.role"].sudo().create({
            "name": "PC-05 upgrade company B shared role",
            "code": "pc05_upgrade_shared_role",
            "company_id": company_b.id,
        })
        role_dictionary = env["sc.dictionary"].sudo().create({
            "name": "PC-05 enterprise upgrade role dictionary",
            "code": "PC05_UPGRADE_ROLE_DICTIONARY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": role.code,
            "company_id": company_a.id,
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })
        unresolved_role_dictionary = env["sc.dictionary"].sudo().create({
            "name": "PC-05 ambiguous historical role dictionary",
            "code": "PC05_UPGRADE_AMBIGUOUS_ROLE_DICTIONARY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": "pc05_upgrade_shared_role",
            "company_id": company_a.id,
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })
        cost_code = env["project.cost.code"].sudo().create({
            "name": "PC-05 enterprise upgrade cost",
            "code": "PC05_UPGRADE_COST",
            "type": "other",
        })
        requirement = env["sc.project.stage.requirement.item"].sudo().create({
            "name": "PC-05 enterprise upgrade requirement",
            "lifecycle_state": "draft",
            "required": False,
        })
        enterprise_snapshots = {
            f"sc.dictionary:{dictionary.id}": _record_snapshot(
                dictionary, MODEL_SPECS[0][1]
            ),
            f"sc.dictionary:{role_dictionary.id}": _record_snapshot(
                role_dictionary, MODEL_SPECS[0][1]
            ),
            f"project.cost.code:{cost_code.id}": _record_snapshot(
                cost_code, MODEL_SPECS[1][1]
            ),
            f"sc.project.stage.requirement.item:{requirement.id}": _record_snapshot(
                requirement, MODEL_SPECS[2][1]
            ),
        }

        sequence = env.ref(SEQUENCE_XMLID)
        sequence.write({"prefix": CUSTOM_SEQUENCE_PREFIX})
        sequence_data = env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "ir.sequence"),
            ("res_id", "=", sequence.id),
        ], limit=1)
        sequence_data.write({"noupdate": False})

        # Simulate the pre-205 schema: enterprise dictionaries had no stored
        # company owner; the migration must recover both company and role rows.
        env.cr.execute(
            "UPDATE sc_dictionary SET company_id = NULL WHERE id = ANY(%s)",
            ([
                dictionary.id,
                role_dictionary.id,
                unresolved_role_dictionary.id,
            ],),
        )
        env.cr.execute(
            f"""
            ALTER TABLE sc_dictionary
            ADD CONSTRAINT {OLD_DICTIONARY_CONSTRAINT}
            UNIQUE (code, type)
            """
        )
        module.write({"latest_version": PREVIOUS_VERSION})
        state = {
            "company_a_id": company_a.id,
            "company_b_id": company_b.id,
            "product_snapshots": product_snapshots,
            "enterprise_snapshots": enterprise_snapshots,
            "sequence_id": sequence.id,
            "sequence_prefix": CUSTOM_SEQUENCE_PREFIX,
            "sequence_write_date": _plain(sequence.write_date),
            "unresolved_role_dictionary_id": unresolved_role_dictionary.id,
        }
        params.set_param(STATE_KEY, json.dumps(state, ensure_ascii=False))
        print(
            "BUSINESS_FOUNDATION_UPGRADE_EVIDENCE=" + json.dumps({
                "phase": phase,
                "status": "passed",
                "database": env.cr.dbname,
                "module_version_before": PREVIOUS_VERSION,
                "product_default_count": len(product_snapshots),
                "enterprise_record_count": len(enterprise_snapshots),
                "sequence_prefix": CUSTOM_SEQUENCE_PREFIX,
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
    if phase == "after_upgrade_1":
        company_b = env["res.company"].sudo().browse(state["company_b_id"])
        second = env["sc.dictionary"].sudo().create({
            "name": "PC-05 company B scope variant",
            "code": "PC05_UPGRADE_DICTIONARY",
            "type": "project_type",
            "scope_type": "company",
            "scope_ref": str(company_b.id),
        })
        assert second.company_id == company_b
        state["second_dictionary_id"] = second.id
        duplicate_rejected = False
        try:
            with env.cr.savepoint():
                env["sc.dictionary"].sudo().create({
                    "name": "PC-05 duplicate company A scope",
                    "code": "PC05_UPGRADE_DICTIONARY",
                    "type": "project_type",
                    "scope_type": "company",
                    "scope_ref": str(state["company_a_id"]),
                })
        except IntegrityError:
            duplicate_rejected = True
        assert duplicate_rejected, (
            "same company/scope duplicate dictionary code must be rejected"
        )
        params.set_param(STATE_KEY, json.dumps(state, ensure_ascii=False))
    _evidence(env, state, phase)
    if phase == "after_upgrade_1":
        env.cr.commit()


try:
    run(env)
except Exception:
    env.cr.rollback()
    raise
