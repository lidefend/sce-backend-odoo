#!/usr/bin/env python3
"""Run and strictly validate the sole installed-fact product closure."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.dev import local_test_runner


POLICY_PATH = Path("config/ci/contract_mechanism_impact_v1.json")
LOCAL_TEST_RECEIPT = re.compile(r"^\[local\.test\] receipt=(.+)$", re.M)


def _policy(root: Path = ROOT) -> dict:
    payload = json.loads((root / POLICY_PATH).read_text(encoding="utf-8"))
    closure = payload.get("product_fact_closure")
    if (
        not isinstance(closure, dict)
        or closure.get("schema") != "product-fact-closure/v1"
        or closure.get("target") != "verify.product.fact_closure.orm"
        or closure.get("module") != "smart_construction_core"
        or not isinstance(closure.get("template_module"), str)
        or not closure.get("template_module")
        or not isinstance(closure.get("selector"), str)
        or not isinstance(closure.get("test_path"), str)
        or closure.get("evidence_obligations")
        != [
            "database_installation",
            "installed_facts_to_generated_contract",
        ]
    ):
        raise ValueError("invalid product fact closure policy")
    return closure


def normalized_scope(value, label: str):
    if value is None:
        return None
    if isinstance(value, str):
        if not value.strip() or value.strip() == "null":
            return None
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{label} is invalid JSON") from exc
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object or null")
    return value


def scope_identity(configuration_scope=None, native_field_scope=None):
    configuration_scope = normalized_scope(
        configuration_scope,
        "configuration fact scope",
    )
    native_field_scope = normalized_scope(
        native_field_scope,
        "native field scope",
    )
    payload = {
        "configuration_fact_scope": configuration_scope,
        "native_field_scope": native_field_scope,
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return configuration_scope, native_field_scope, hashlib.sha256(encoded).hexdigest()


def identity(root: Path = ROOT) -> dict:
    closure = _policy(root)
    module = closure["module"]
    selector = closure["selector"]
    prefix = f"*/{module}:"
    if not selector.startswith(prefix):
        raise ValueError("product fact closure selector is invalid")
    class_and_method = selector[len(prefix):]
    if class_and_method.count(".") != 1:
        raise ValueError("product fact closure selector is invalid")
    class_name, method_name = class_and_method.split(".", 1)
    stem = Path(closure["test_path"]).stem
    return {
        "module": module,
        "template_module": closure["template_module"],
        "selector": selector,
        "tag": "/" + selector.removeprefix("*/"),
        "case": f"{module}.tests.{stem}:{class_name}.{method_name}",
        "obligations": list(closure["evidence_obligations"]),
    }


# PR 1448 replay on 636d6da05: 3,333 post-test queries, no generated page
# contracts. Keep headroom for fixture variation, never rebase on the last PR.
FIXED_SQL_LIMIT = 4000


def _iteration_cost(log, database, receipt, scope, fields):
    metrics = local_test_runner.orm_execution_metrics(log, database)
    reported = receipt.get("orm_metrics")
    if (not isinstance(reported, dict) or metrics.get("post_test_count") != 1
            or any(reported.get(k) != v for k, v in metrics.items())):
        raise ValueError("missing or inconsistent ORM post-test counters")

    selected = scope.get("business_regressions", [])
    for check, marker in (
        ("payment_print", "The PDF report has been generated for model:"),
        ("enterprise", "done importing data into model: res.users"),
        ("contract_duties", "contract_duties: AUTH-NAV-01"),
        ("settlement_authority", "contract_settlement_authority: AUTH-NAV-01"),
    ):
        if marker in log and check not in selected:
            raise ValueError(f"unplanned ORM work: {check}")

    # Subtract only delimited, plan-bound work, including on large mixed PRs.
    expected = [
        name for name, active in (
            ("business", selected),
            ("widget", scope.get("native_widget_impact")),
            ("configuration", receipt["configuration_fact_scope"] is not None
             and not scope.get("widget_only") and not (scope.get("regression_only") and not scope.get("paths"))),
            ("analysis", scope.get("native_analysis_required") is True),
            ("fields", fields is not None),
        ) if active
    ]
    segments = list(re.finditer(
        r"^FACT_WORK_BEGIN=(\w+)\r?\n(.*?)^FACT_WORK_END=\1 sql=(\d+) seconds=(\d+\.\d+)\s*$",
        log, re.M | re.S,
    ))
    if ([m[1] for m in segments] != expected or log.count("FACT_WORK_BEGIN=") != len(expected)
            or log.count("FACT_WORK_END=") != len(expected)):
        raise ValueError(f"invalid ORM work boundaries, expected {expected}")
    cost = {m[1]: {"sql": int(m[3]), "contracts": m[2].count("contractSlo {"), "seconds": float(m[4])}
            for m in segments}
    fixed_sql = metrics["post_test_sql_queries"] - sum(row["sql"] for row in cost.values())
    fixed_contracts = metrics["contract_generations"] - sum(row["contracts"] for row in cost.values())
    fixed_seconds = metrics["post_test_seconds"] - sum(row["seconds"] for row in cost.values())
    if not 0 < fixed_sql <= FIXED_SQL_LIMIT or fixed_contracts != 0 or fixed_seconds < -0.01:
        raise ValueError(f"fixed ORM work outside budget: SQL={fixed_sql}/{FIXED_SQL_LIMIT}, "
                         f"contracts={fixed_contracts}/0, seconds={fixed_seconds:.2f}, scoped={cost}")
    cost["fixed"] = {"sql": fixed_sql, "contracts": fixed_contracts, "seconds": round(fixed_seconds, 2)}
    return cost


def validate_evidence(
    receipt_bytes: bytes,
    log_bytes: bytes,
    *,
    expected_head: str,
    expected_configuration_scope=None,
    expected_native_field_scope=None,
    require_clean_head: bool = False,
    expected_release_mode: str = "iteration",
    root: Path = ROOT,
) -> dict:
    """Validate one exact execution without requiring any external service."""
    expected = identity(root)
    (
        configuration_scope,
        native_field_scope,
        expected_scope_sha256,
    ) = scope_identity(
        expected_configuration_scope,
        expected_native_field_scope,
    )
    try:
        receipt = json.loads(receipt_bytes)
    except (TypeError, ValueError) as exc:
        raise ValueError("product fact closure receipt is invalid") from exc
    if not isinstance(receipt, dict):
        raise ValueError("product fact closure receipt is invalid")
    required = {
        "schema": "local-test-execution/v1",
        "status": "passed",
        "head": expected_head,
        "module": expected["module"],
        "template_module": expected["template_module"],
        "tags": expected["tag"],
        "count": 1,
        "cases": [expected["case"]],
        "execution_order": [expected["case"]],
        "source_unchanged": True,
        "test_surface_unchanged": True,
        "profile_unchanged": True,
        "image_unchanged": True,
        "fresh_database": True,
        "configuration_fact_scope": configuration_scope,
        "native_field_scope": native_field_scope,
        "scope_sha256": expected_scope_sha256,
    }
    if any(receipt.get(key) != value for key, value in required.items()):
        raise ValueError("product fact closure receipt identity mismatch")
    for key in ("process_status", "guard_status"):
        if type(receipt.get(key)) is not int or receipt[key] != 0:
            raise ValueError(
                "product fact closure receipt exit status mismatch: " + key
            )
    if require_clean_head and receipt.get("dirty"):
        raise ValueError("product fact closure receipt is not clean")
    if receipt.get("cleanup") not in {"removed_exact_carrier", "absent"}:
        raise ValueError("product fact closure receipt is not clean")
    database = str(receipt.get("attempt_database") or "")
    if not local_test_runner.ATTEMPT_DATABASE_RE.fullmatch(database):
        raise ValueError("product fact closure database identity mismatch")
    if receipt.get("log_sha256") != hashlib.sha256(log_bytes).hexdigest():
        raise ValueError("product fact closure log digest mismatch")
    log_text = log_bytes.decode("utf-8", errors="replace")
    try:
        cases = local_test_runner.outcome(
            log_text,
            expected["module"],
            database,
        )
    except ValueError as exc:
        raise ValueError(
            "product fact closure method/count evidence invalid: " + str(exc)
        ) from exc
    if cases != [expected["case"]]:
        raise ValueError("product fact closure method/count mismatch")
    plain_log = re.sub(r"\x1b\[[0-9;]*m", "", log_text)
    summaries = [
        match.groups()
        for match in re.finditer(
            r"(?P<log_database>[A-Za-z0-9_]+)\s+"
            r"odoo\.tests\.result:\s+"
            r"(?P<failed>\d+) failed,\s+"
            r"(?P<errors>\d+) error\(s\) of "
            r"(?P<total>\d+) tests\s+when loading database "
            r"'(?P<loaded_database>[A-Za-z0-9_]+)'",
            plain_log,
        )
    ]
    if (
        len(summaries) != 1
        or summaries[0][0] != database
        or summaries[0][4] != database
    ):
        raise ValueError(
            "product fact closure test result database mismatch"
        )
    if summaries[0][1:4] != ("0", "0", "1"):
        raise ValueError("product fact closure test result mismatch")
    marker = "CONFIG_FACT_ALIGNMENT="
    if plain_log.count(marker) != 1:
        raise ValueError("product fact closure alignment missing or ambiguous")
    alignment_text = plain_log.split(marker, 1)[1].splitlines()[0]
    try:
        alignment = json.loads(alignment_text)
    except json.JSONDecodeError as exc:
        raise ValueError("product fact closure alignment is invalid JSON") from exc
    if not isinstance(alignment, dict):
        raise ValueError("product fact closure alignment is invalid")
    if (
        alignment.get("result") != "matched"
        or alignment.get("database") != database
        or alignment.get("installed_module") != expected["module"]
        or alignment.get("obligations") != expected["obligations"]
        or alignment.get("scope_sha256") != expected_scope_sha256
        or alignment.get("release_verification") != expected_release_mode
    ):
        raise ValueError("product fact closure alignment identity mismatch")
    for key in (
        "scenarios",
        "scenario_entries",
        "direct_menus",
        "roles",
        "centers",
    ):
        if type(alignment.get(key)) is not int or alignment[key] <= 0:
            raise ValueError(
                "product fact closure alignment evidence missing: " + key
            )
    if type(alignment.get("published_snapshot_checked")) is not bool:
        raise ValueError(
            "product fact closure alignment evidence missing: published_snapshot_checked"
        )
    enterprise_settings_checks = alignment.get(
        "enterprise_settings_checks"
    )
    required_enterprise_settings_checks = {
        "blocking_policy",
        "default_business_scope",
        "default_scene_renderability",
        "enterprise_profile_maintenance",
        "enterprise_settings_entries",
        "no_employee_auto_create",
        "project_initiation_after_role_assignment",
        "request_reuse",
        "system_user_role_approval",
        "system_user_role_batch_limit",
        "system_user_role_creation",
        "system_user_role_import",
    }
    regressions = (configuration_scope or {}).get("business_regressions", [])
    if expected_release_mode == "iteration" and alignment.get("business_regressions") != regressions:
        raise ValueError("product fact closure business regression scope mismatch")
    enterprise_required = expected_release_mode == "release" or "enterprise" in regressions
    if enterprise_required:
        if (
            not isinstance(enterprise_settings_checks, dict)
            or set(enterprise_settings_checks) != required_enterprise_settings_checks
            or any(value is not True for value in enterprise_settings_checks.values())
        ):
            raise ValueError("product fact closure enterprise settings assertion evidence mismatch")
    elif enterprise_settings_checks is not None:
        raise ValueError("unexpected enterprise settings evidence outside selected scope")
    cost = None
    if expected_release_mode == "iteration":
        cost = _iteration_cost(plain_log, database, receipt, configuration_scope or {}, native_field_scope)
    return {
        "status": "VERIFIED",
        "module": expected["module"],
        "template_module": expected["template_module"],
        "selector": expected["selector"],
        "method": expected["case"],
        "test_count": 1,
        "iteration_cost": cost,
        "database": database,
        "result": "matched",
        "obligations": expected["obligations"],
        "configuration_fact_scope": configuration_scope,
        "native_field_scope": native_field_scope,
        "scope_sha256": expected_scope_sha256,
        "published_snapshot_checked": alignment[
            "published_snapshot_checked"
        ],
        "business_regressions": alignment.get("business_regressions"),
        "enterprise_settings_checks": enterprise_settings_checks,
        "release_verification": alignment["release_verification"],
        "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
        "execution_log_sha256": hashlib.sha256(log_bytes).hexdigest(),
    }


def run_current(*, root: Path = ROOT) -> int:
    expected = identity(root)
    try:
        release_mode = local_test_runner.product_fact_release_mode()
        configuration_scope, native_field_scope, _ = scope_identity(
            local_test_runner.normalized_test_scope(
                "SC_CONFIGURATION_FACT_SCOPE",
                "configuration fact scope",
            ),
            local_test_runner.normalized_test_scope(
                "SC_NATIVE_FIELD_SCOPE",
                "native field scope",
            ),
        )
    except ValueError as exc:
        print(f"[product.fact.closure] BLOCKED {exc}", file=sys.stderr)
        return 2
    expected_head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    environment = os.environ.copy()
    environment["LOCAL_TEST_TEMPLATE_MODULE"] = expected[
        "template_module"
    ]
    environment["LOCAL_TEST_TEMPLATE_UPGRADE"] = (
        "0" if release_mode == "release" else "1"
    )
    result = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "local.test.test",
            "MODULE=" + expected["module"],
            "TEST_TAGS=" + expected["tag"],
        ],
        cwd=root,
        env=environment,
        text=True,
        capture_output=True,
    )
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        return result.returncode
    receipt_match = LOCAL_TEST_RECEIPT.search(result.stdout)
    if not receipt_match:
        print(
            "[product.fact.closure] BLOCKED local.test receipt is missing",
            file=sys.stderr,
        )
        return 2
    receipt_path = Path(receipt_match.group(1).strip())
    if not receipt_path.is_absolute():
        receipt_path = root / receipt_path
    try:
        receipt_bytes = receipt_path.read_bytes()
        receipt = json.loads(receipt_bytes)
        log_path = Path(str(receipt.get("log") or ""))
        if not log_path.is_absolute():
            log_path = root / log_path
        validation = validate_evidence(
            receipt_bytes,
            log_path.read_bytes(),
            expected_head=expected_head,
            expected_configuration_scope=configuration_scope,
            expected_native_field_scope=native_field_scope,
            expected_release_mode=release_mode,
            require_clean_head=(
                os.environ.get("GITHUB_ACTIONS") == "true"
            ),
            root=root,
        )
    except (OSError, ValueError) as exc:
        print(
            f"[product.fact.closure] BLOCKED {exc}",
            file=sys.stderr,
        )
        return 2
    cost = validation["iteration_cost"]
    if cost:
        print("[product.fact.closure] work=" + json.dumps(cost, sort_keys=True))
        fixed = cost["fixed"]
        if (fixed["sql"] >= FIXED_SQL_LIMIT * 0.9 or fixed["seconds"] > 10
                or (not validation["business_regressions"] and receipt["orm_metrics"]["post_test_seconds"] > 60)):
            print(f"::warning::Review ORM cost by scope. Fixed SQL {fixed['sql']}/{FIXED_SQL_LIMIT}, "
                  f"fixed seconds {fixed['seconds']}, post-test seconds {receipt['orm_metrics']['post_test_seconds']}")
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
                print("## Iteration ORM work\n\n| Scope | SQL | Contracts | Seconds |\n|---|---:|---:|---:|", file=output)
                for name, row in cost.items():
                    print(f"| {name} | {row['sql']} | {row['contracts']} | {row['seconds']} |", file=output)
                print(file=output)
    print(
        "[product.fact.closure] VERIFIED "
        f"selector={validation['selector']} "
        f"scope_sha256={validation['scope_sha256']}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("run",), default="run", nargs="?")
    parser.parse_args(argv)
    return run_current()


if __name__ == "__main__":
    raise SystemExit(main())
