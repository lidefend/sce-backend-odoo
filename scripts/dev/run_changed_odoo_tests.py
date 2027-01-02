#!/usr/bin/env python3
"""Run changed Odoo test classes through the governed local.test entry."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ci.contract_mechanism_impact import product_fact_closure_policy
from scripts.dev import changed_odoo_tests, local_test_runner as local
from scripts.dev.local_test_inputs import fingerprint as test_surface_fingerprint
from scripts.ops.agent_run_context import resolve_run
from scripts.verify.frontend_dev_incremental import TEST_AUXILIARY_PREFIXES, iteration_scope


def complete_template_module(root: Path) -> str:
    """Return the declared full product template used by changed tests."""
    value = product_fact_closure_policy(root).get("template_module")
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z][a-z0-9_]*",
        value,
    ):
        raise ValueError("invalid complete product template module")
    return value


def plan(root: Path) -> dict[str, list[str]]:
    selected = resolve_run(root)
    if selected is None:
        raise ValueError("no registered run")
    _, run = selected
    _, _, paths = iteration_scope(root, run, replay_closed_delta=True)
    test_modules: set[str] = set()
    for path in paths:
        match = re.match(r"addons/([a-z][a-z0-9_]*)/(.+)$", path)
        if not match:
            continue
        module, relative = match.groups()
        if (
            relative.startswith("tests/")
            and Path(relative).name.startswith("test_")
            and relative.endswith(".py")
            and (root / path).is_file()
            and changed_odoo_tests.odoo_test_classes(root / path)
        ):
            test_modules.add(module)
        elif (
            not relative.startswith("tests/")
            and not any(
                module == owner and relative.startswith(prefix)
                for owner, prefix in TEST_AUXILIARY_PREFIXES
            )
        ):
            # Production changes retain remote owning-module coverage. Locally,
            # changed tests in the same module still provide the exact behavior
            # evidence and must not be skipped merely because production code
            # also changed.
            continue
    modules = sorted(test_modules)
    return {
        module: changed_odoo_tests.selection(root, module, paths=paths)
        for module in modules
    }


def run(root: Path, selection: dict[str, list[str]]) -> int:
    if not selection:
        print("[changed-tests] BLOCKED no test-only module changes", file=sys.stderr)
        return 2
    current_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    if local.formal_candidate() and local.candidate_head(os.environ) != current_head:
        raise ValueError("formal candidate changed before selection")
    template_module = complete_template_module(root)
    total = 0
    reused = 0
    executed = 0
    for module, tags in selection.items():
        current_test_surface = test_surface_fingerprint(root, module)
        reusable = reusable_receipt(
            root,
            module,
            tags,
            head=current_head,
            test_surface_fingerprint=current_test_surface,
            template_module=template_module,
        )
        if reusable:
            count = receipt_count(root, reusable)
            print(
                f"[changed-tests] REUSE module={module} classes={len(tags)} "
                f"tests={count} receipt={reusable}",
                flush=True,
            )
            total += count
            reused += 1
            continue
        command = [
            "make",
            "--no-print-directory",
            "local.test.test",
            f"MODULE={module}",
            "TEST_TAGS=" + ",".join(tags),
        ]
        env = dict(
            os.environ,
            LOCAL_TEST_TEMPLATE_MODULE=template_module,
            LOCAL_TEST_REUSE_DATABASE="1",
            LOCAL_TEST_TEMPLATE_UPGRADE="1",
        )
        print(
            f"[changed-tests] module={module} classes={len(tags)}",
            flush=True,
        )
        result = subprocess.run(command, cwd=root, env=env, check=False)
        if result.returncode:
            return result.returncode
        receipt = reusable_receipt(
            root,
            module,
            tags,
            head=current_head,
            test_surface_fingerprint=current_test_surface,
            template_module=template_module,
        )
        if not receipt:
            print(
                f"[changed-tests] BLOCKED module={module} "
                "passed execution has no attributable nonzero receipt",
                file=sys.stderr,
            )
            return 2
        count = receipt_count(root, receipt)
        print(
            f"[changed-tests] EXECUTED module={module} classes={len(tags)} "
            f"tests={count} receipt={receipt}",
            flush=True,
        )
        total += count
        executed += 1
    if total <= 0:
        print("[changed-tests] BLOCKED no executed tests", file=sys.stderr)
        return 2
    print(
        f"[changed-tests] PASS tests={total} modules={len(selection)} "
        f"reused={reused} executed={executed}",
        flush=True,
    )
    return 0


def receipt_count(root: Path, relative: str) -> int:
    """Read one passed receipt's positive execution count."""
    receipt = json.loads((root / relative).read_text(encoding="utf-8"))
    count = receipt.get("count")
    if receipt.get("status") != "passed" or type(count) is not int or count <= 0:
        raise ValueError(f"invalid changed-test receipt: {relative}")
    return count


def class_identity(selector: str, module: str) -> str:
    """Return the `/module:Class` identity represented by a tagged selector."""
    marker = f"/{module}:"
    if marker not in selector:
        raise ValueError(f"selector is not module-qualified: {selector}")
    return selector[selector.index(marker):]


def current_runtime(root: Path, module: str, template_module: str) -> dict:
    """Compare with today's governed worktree, not just the previous run's flags."""
    profile = Path(os.environ.get("LOCAL_TEST_ENV_FILE") or local.PROFILE)
    _, identity, profile_sha, env, _, config = local.managed_runtime(profile)
    if identity != local.test_identity(root):
        raise ValueError("different local.test worktree")
    return {
        "schema": "local-test-execution/v1", "purpose": "test", "profile": identity,
        "profile_sha256": profile_sha, "image_id": local.image_identity(config, env),
        "scope_sha256": local.test_scope_receipt_values()[2],
        "template_module": template_module,
        "order": os.environ.get("LOCAL_TEST_ORDER") or "forward", "seed": 20261026,
        "product_fact_release_mode": local.product_fact_release_mode(),
        "extension_matrix": os.environ.get("SC_EXTENSION_LIFECYCLE_MATRIX", "0"),
    }


def logged_execution_matches(text: str, receipt: dict) -> bool:
    # outcome() normalizes the case set. Keep the original method sequence as
    # a separate witness, including across multiple selected classes.
    markers = {
        "LOCAL_TEST_ORDER=": f"LOCAL_TEST_ORDER={receipt['order']} seed={receipt['seed']}",
        "LOCAL_TEST_RELEASE_MODE=": "LOCAL_TEST_RELEASE_MODE=" + receipt["product_fact_release_mode"],
        "LOCAL_TEST_PACKAGES=": "LOCAL_TEST_PACKAGES=" + receipt["packages_sha256"],
    }
    lines = text.splitlines()
    return (
        local.execution_order(text, receipt["attempt_database"]) == receipt["execution_order"]
        and all([line for line in lines if line.startswith(key)] == [value] for key, value in markers.items())
    )


def reusable_receipt(
    root: Path,
    module: str,
    tags: list[str],
    *,
    head: str,
    test_surface_fingerprint: str,
    template_module: str,
) -> str:
    """Return an unchanged passed local.test receipt for this exact selection."""
    if os.environ.get("LOCAL_TEST_UPGRADE_SCENARIO"):
        return ""
    runtime = None
    for path in sorted(
        (root / ".runtime/test-baseline").glob("*/receipt.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(receipt, dict) or path.is_symlink() or path.parent.is_symlink():
                continue
            receipt_head = receipt.get("head")
            if local.formal_candidate() and (
                receipt_head != head or receipt.get("formal_candidate") is not True or receipt.get("dirty") != ""
            ):
                continue
            if not (
                receipt.get("status") == "passed"
                and receipt.get("test_surface_fingerprint") == test_surface_fingerprint
                and receipt.get("test_surface_unchanged") is True
                and receipt.get("source_unchanged") is True
                and receipt.get("profile_unchanged") is True
                and receipt.get("image_unchanged") is True
                and receipt.get("module") == module
                and receipt.get("tags") == ",".join(tags)
                and receipt.get("frozen_inputs") is True
                and receipt.get("head_unchanged") is True
                and receipt.get("fresh_database") is True
                and receipt.get("transient_application_state") is True
                and receipt.get("cleanup") in ("absent", "removed_exact_carrier")
                and receipt.get("process_status") == receipt.get("guard_status") == 0
                and receipt.get("upgrade_rehearsal") == []
                and type(receipt.get("count")) is int
                and receipt.get("count") > 0
                and isinstance(receipt_head, str)
                and re.fullmatch(r"[0-9a-f]{40}", receipt_head)
            ):
                continue
            if receipt_head != head:
                ancestor = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", receipt_head, head],
                    cwd=root,
                    check=False,
                )
                if ancestor.returncode:
                    continue
            log = path.parent / "odoo.log"
            if receipt.get("log") != log.relative_to(root).as_posix() or log.is_symlink():
                continue
            if not log.is_file():
                continue
            contents = log.read_bytes()
            if hashlib.sha256(contents).hexdigest() != receipt.get("log_sha256"):
                continue
            text = contents.decode()
            cases = local.outcome(text, module, receipt["attempt_database"])
            executed = {f"/{module}:" + case.partition(":")[2].partition(".")[0]
                        for case in cases if case.startswith(module + ".tests.")}
            expected = {class_identity(tag, module) for tag in tags}
            if (executed != expected or cases != receipt.get("cases") or len(cases) != receipt["count"]
                    or not re.fullmatch("[a-f0-9]{64}", receipt["packages_sha256"])
                    or not logged_execution_matches(text, receipt)):
                continue
            if runtime is None:
                runtime = current_runtime(root, module, template_module)
            if local.formal_candidate() and local.candidate_head(os.environ) != head:
                return ""
            if any(receipt.get(k) != value for k, value in runtime.items()):
                continue
        except subprocess.SubprocessError:
            return ""
        except (OSError, ValueError, TypeError, KeyError):
            continue
        return path.relative_to(root).as_posix()
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        selected = plan(root)
    except (OSError, ValueError, TypeError) as exc:
        print(f"[changed-tests] BLOCKED {exc}", file=sys.stderr)
        return 2
    return run(root, selected)


if __name__ == "__main__":
    raise SystemExit(main())
