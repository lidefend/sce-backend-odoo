#!/usr/bin/env python3
"""Run the focused Release L3 business-completion obligations."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.dev import local_test_runner


CONFIG = ROOT / "config/ci/release_business_completion_v1.json"
SCHEMA = "release-business-completion-evidence/v1"
CONFIG_SCHEMA = "release-business-completion/v1"
RECEIPT_RE = re.compile(r"^\[local\.test\] receipt=(.+)$", re.M)


class BusinessCompletionError(ValueError):
    pass


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_contract(path: Path = CONFIG) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BusinessCompletionError(f"unreadable release business contract: {exc}") from exc
    if payload.get("schema_version") != CONFIG_SCHEMA or payload.get("id") != "RELEASE-BUSINESS-COMPLETION-V1":
        raise BusinessCompletionError("invalid release business-completion identity")
    module = payload.get("module")
    if not isinstance(module, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", module):
        raise BusinessCompletionError("invalid release business-completion module")
    selectors = payload.get("selectors")
    if not isinstance(selectors, list) or not selectors:
        raise BusinessCompletionError("release business-completion selectors are missing")
    seen = set()
    for index, row in enumerate(selectors):
        if not isinstance(row, dict):
            raise BusinessCompletionError("invalid release business-completion selector")
        selector = row.get("selector")
        if (
            not isinstance(selector, str)
            or not selector.startswith(f"/{module}:")
            or selector in seen
        ):
            raise BusinessCompletionError(f"invalid or duplicate selector: {selector!r}")
        seen.add(selector)
        relative_path = str(row.get("path") or "")
        path = ROOT / relative_path
        if (
            not relative_path
            or Path(relative_path).is_absolute()
            or ".." in Path(relative_path).parts
            or not path.is_file()
            or path.is_symlink()
        ):
            raise BusinessCompletionError(f"selector source is missing: {selector}")
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            raise BusinessCompletionError(f"selector source is invalid: {selector}") from exc
        class_node = next(
            (
                node
                for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == row.get("class")
            ),
            None,
        )
        method_node = next(
            (
                node
                for node in (class_node.body if class_node else [])
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == row.get("method")
            ),
            None,
        )
        if method_node is None:
            raise BusinessCompletionError(f"selector test identity is missing: {selector}")
        method_source = ast.get_source_segment(source, method_node) or ""
        tokens = row.get("assertion_tokens")
        if (
            not isinstance(tokens, list)
            or not tokens
            or any(not isinstance(token, str) or not token for token in tokens)
            or any(token not in method_source for token in tokens)
        ):
            raise BusinessCompletionError(f"selector method assertion contract is missing: {selector}")
    obligations = payload.get("obligations")
    if not isinstance(obligations, list) or not obligations:
        raise BusinessCompletionError("release business-completion obligations are missing")
    obligation_ids = set()
    for row in obligations:
        identity = row.get("id") if isinstance(row, dict) else None
        indexes = row.get("selector_indexes") if isinstance(row, dict) else None
        if (
            not isinstance(identity, str)
            or not identity
            or identity in obligation_ids
            or not isinstance(indexes, list)
            or not indexes
            or any(type(index) is not int or index < 0 or index >= len(selectors) for index in indexes)
        ):
            raise BusinessCompletionError("invalid release business-completion obligation")
        obligation_ids.add(identity)
    minimum = payload.get("minimum_test_count")
    if type(minimum) is not int or minimum < len(selectors):
        raise BusinessCompletionError("release business-completion minimum test count is invalid")
    return payload


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _log_cases(log_bytes: bytes, module: str, database: str) -> list[str]:
    text = log_bytes.decode("utf-8")
    if re.search(r"^(?:FAIL|ERROR):", text, re.M):
        raise BusinessCompletionError("release business-completion execution log contains a failure")
    summary_rows = re.findall(
        r"odoo\.tests\.result:.*?\b(\d+) failed\b.*?\b(\d+) error\(s\)",
        text,
    )
    if not summary_rows or any(int(failed) or int(errors) for failed, errors in summary_rows):
        raise BusinessCompletionError("release business-completion execution log has no clean result")
    try:
        return local_test_runner.outcome(text, module, database)
    except ValueError as exc:
        raise BusinessCompletionError(
            f"release business-completion execution log identity mismatch: {exc}"
        ) from exc


def _receipt(
    document: dict,
    module: str,
    selectors: list[str],
    *,
    log_bytes: bytes | None = None,
) -> Path:
    if (
        document.get("schema") != "local-test-execution/v1"
        or document.get("status") != "passed"
        or document.get("module") != module
        or document.get("source_unchanged") is not True
        or document.get("test_surface_unchanged") is not True
        or document.get("profile_unchanged") is not True
        or document.get("image_unchanged") is not True
        or document.get("cleanup") not in {"removed_exact_carrier", "absent"}
        or document.get("dirty")
    ):
        raise BusinessCompletionError("release business-completion receipt is not a clean exact pass")
    cases = document.get("cases")
    if (
        not isinstance(cases, list)
        or document.get("count") != len(cases)
        or any(not isinstance(case, str) for case in cases)
    ):
        raise BusinessCompletionError("release business-completion test receipt count is invalid")
    database = document.get("attempt_database")
    if not isinstance(database, str) or not local_test_runner.ATTEMPT_DATABASE_RE.fullmatch(database):
        raise BusinessCompletionError("release business-completion receipt database is invalid")
    if log_bytes is not None:
        if document.get("log_sha256") != _sha256(log_bytes):
            raise BusinessCompletionError("release business-completion receipt log hash mismatch")
        actual = _log_cases(log_bytes, module, database)
        if sorted(cases) != actual:
            raise BusinessCompletionError("release business-completion receipt cases differ from execution log")
    for selector in selectors:
        suffix = selector.split(":", 1)[1]
        class_name, method_name = suffix.split(".", 1)
        expected = f":{class_name}.{method_name}"
        if sum(case.endswith(expected) for case in cases) != 1:
            raise BusinessCompletionError(f"release business-completion test is missing: {selector}")
    return Path(document["log"])


def verify_artifacts(
    members: dict[str, bytes],
    *,
    head: str,
    tree: str,
    minimum_test_count: int,
) -> dict:
    contract = load_contract()
    try:
        summary = json.loads(members["release-business-completion.json"])
        receipt = json.loads(members["local-test-receipt.json"])
        execution_log = members["execution.log"]
    except (KeyError, ValueError, TypeError) as exc:
        raise BusinessCompletionError("release business-completion artifact is incomplete") from exc
    if not isinstance(summary, dict) or not isinstance(receipt, dict):
        raise BusinessCompletionError("release business-completion artifact is not an object")
    count = summary.get("count")
    if (
        summary.get("schema_version") != SCHEMA
        or summary.get("result") != "PASS"
        or summary.get("head") != head
        or summary.get("tree") != tree
        or summary.get("contract_id") != contract["id"]
        or summary.get("selectors")
        != [row["selector"] for row in contract["selectors"]]
        or summary.get("obligations") != contract["obligations"]
        or type(count) is not int
        or count < minimum_test_count
        or summary.get("receipt_sha256")
        != _sha256(json.dumps(receipt, indent=2, sort_keys=True).encode() + b"\n")
        or summary.get("execution_log_sha256") != _sha256(execution_log)
    ):
        raise BusinessCompletionError("release business-completion summary identity mismatch")
    if receipt.get("head") != head or receipt.get("status") != "passed":
        raise BusinessCompletionError("release business-completion receipt head/result mismatch")
    if receipt.get("log_sha256") != _sha256(execution_log):
        raise BusinessCompletionError("release business-completion receipt log hash mismatch")
    if (
        receipt.get("schema") != "local-test-execution/v1"
        or receipt.get("module") != contract["module"]
        or receipt.get("tags") != ",".join(summary["selectors"])
        or receipt.get("source_unchanged") is not True
        or receipt.get("test_surface_unchanged") is not True
        or receipt.get("profile_unchanged") is not True
        or receipt.get("image_unchanged") is not True
        or receipt.get("cleanup") not in {"removed_exact_carrier", "absent"}
        or receipt.get("dirty")
    ):
        raise BusinessCompletionError("release business-completion receipt is not a clean exact pass")
    actual_cases = _log_cases(
        execution_log,
        contract["module"],
        str(receipt.get("attempt_database") or ""),
    )
    if actual_cases != sorted(receipt.get("cases") or []):
        raise BusinessCompletionError("release business-completion artifact log cases mismatch")
    if receipt.get("count") != summary.get("count") or receipt.get("cases") != summary.get("cases"):
        raise BusinessCompletionError("release business-completion receipt cases mismatch")
    return {
        "status": "VERIFIED",
        "contract_id": summary.get("contract_id"),
        "head": head,
        "tree": tree,
        "database": receipt.get("attempt_database"),
        "count": receipt.get("count"),
        "cases": receipt.get("cases"),
        "obligations": summary.get("obligations"),
        "receipt_sha256": summary.get("receipt_sha256"),
        "execution_log_sha256": summary.get("execution_log_sha256"),
    }


def run(output: Path) -> int:
    contract = load_contract()
    module = contract["module"]
    selectors = [row["selector"] for row in contract["selectors"]]
    output.mkdir(parents=True, exist_ok=True)
    command = [
        "make",
        "--no-print-directory",
        "local.test.test",
        "MODULE=" + module,
        "TEST_TAGS=" + ",".join(selectors),
    ]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    print(result.stdout, end="")
    print(result.stderr, end="")
    (output / "execution.log").write_text(
        result.stdout + result.stderr,
        encoding="utf-8",
    )
    if result.returncode:
        return result.returncode
    match = RECEIPT_RE.search(result.stdout)
    if not match:
        raise BusinessCompletionError("release business-completion receipt path is missing")
    receipt_path = Path(match.group(1).strip())
    if not receipt_path.is_absolute():
        receipt_path = ROOT / receipt_path
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    log_path = _receipt(receipt, module, selectors)
    if not log_path.is_absolute():
        log_path = ROOT / log_path
    resolved_log = log_path.resolve()
    if not resolved_log.is_relative_to(ROOT.resolve()):
        raise BusinessCompletionError("release business-completion log escaped the repository")
    log_path = resolved_log
    if receipt.get("head") != _git("rev-parse", "HEAD"):
        raise BusinessCompletionError("release business-completion receipt head drifted")
    if receipt.get("count") < contract["minimum_test_count"]:
        raise BusinessCompletionError("release business-completion test count is below the contract")
    receipt_bytes = json.dumps(receipt, indent=2, sort_keys=True).encode() + b"\n"
    log_bytes = log_path.read_bytes()
    _receipt(receipt, module, selectors, log_bytes=log_bytes)
    (output / "local-test-receipt.json").write_bytes(receipt_bytes)
    shutil.copyfile(log_path, output / "execution.log")
    summary = {
        "schema_version": SCHEMA,
        "contract_id": contract["id"],
        "result": "PASS",
        "head": receipt["head"],
        "tree": _git("rev-parse", "HEAD^{tree}"),
        "database": receipt["attempt_database"],
        "count": receipt["count"],
        "cases": receipt["cases"],
        "selectors": selectors,
        "obligations": contract["obligations"],
        "receipt_sha256": _sha256(receipt_bytes),
        "execution_log_sha256": _sha256(log_bytes),
    }
    (output / "release-business-completion.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        "[release.business_completion] PASS "
        f"tests={summary['count']} output={output}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-config", action="store_true")
    args = parser.parse_args()
    try:
        if args.check_config:
            load_contract()
            print("[release.business_completion] contract=PASS")
            return 0
        if args.output is None:
            parser.error("--output is required")
        return run(args.output)
    except (BusinessCompletionError, OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"[release.business_completion] BLOCKED {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
