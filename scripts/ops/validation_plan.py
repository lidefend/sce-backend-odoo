#!/usr/bin/env python3
"""Normalize the semantic shadow planner into one validation plan contract.

The existing change-impact planner remains the only semantic analysis engine.
This adapter adds stage identity, complete RUN/REUSE/SKIP/BLOCK decisions and a
deterministic plan digest. It does not execute checks or replace required CI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import shutil
import shlex
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import change_impact_planner


SCHEMA = "sce.validation.plan.v1"
SOURCE_SCHEMA = "change_impact_plan.v2"
STAGES = ("local", "pr", "release")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DECISION_ORDER = ("RUN", "REUSE", "SKIP", "BLOCK")


def _canonical_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _id_list(value: Any, *, nonempty: bool = True) -> bool:
    return (isinstance(value, list) and (bool(value) or not nonempty)
            and all(_valid_id(item) for item in value) and len(value) == len(set(value)))


def _decision(
    *,
    decision: str,
    check_id: str,
    reason: str,
    stage: str,
    **extra: Any,
) -> dict[str, Any]:
    row = {
        "decision": decision,
        "check_id": check_id,
        "reason": reason,
        "stage": stage,
    }
    row.update(extra)
    return row


def normalize_plan(
    source: dict[str, Any],
    *,
    stage: str,
    tree_sha: str,
    dirty_worktree_sha256: str | None = None,
    no_changes_verified: bool = False,
) -> dict[str, Any]:
    """Convert one shadow semantic plan into the single validation plan contract."""
    if stage not in STAGES:
        raise ValueError(f"unsupported validation stage: {stage}")
    if not isinstance(source, dict) or source.get("schema") != SOURCE_SCHEMA:
        raise ValueError(f"validation plan source must use {SOURCE_SCHEMA}")
    identity = source.get("identity") if isinstance(source.get("identity"), dict) else {}
    base = str(identity.get("base") or "").strip()
    head = str(identity.get("head") or "").strip()
    if not FULL_SHA.fullmatch(base) or not FULL_SHA.fullmatch(head):
        raise ValueError("validation plan requires full lowercase base/head SHAs")
    if not FULL_SHA.fullmatch(str(tree_sha or "")):
        raise ValueError("validation plan requires a full lowercase tree SHA")
    if dirty_worktree_sha256 is not None and not SHA256.fullmatch(dirty_worktree_sha256):
        raise ValueError("validation plan requires a valid dirty worktree SHA256")
    empty_source = (
        source.get("status") == "passed"
        and all(source.get(key) == [] for key in ("change_facts", "obligations", "checks", "decisions", "unknowns"))
    )
    no_changes = empty_source and no_changes_verified
    for key in ("decisions", "checks", "obligations", "unknowns"):
        if not isinstance(source.get(key), list):
            raise ValueError(f"semantic planner {key} must be a list")
    if not isinstance(source.get("uncovered_assertions", [] if empty_source else None), list):
        raise ValueError("semantic planner uncovered_assertions must be a list")

    decisions: list[dict[str, Any]] = []
    def block(check_id: str, reason: str) -> None:
        decisions.append(_decision(decision="BLOCK", check_id=check_id, reason=reason, stage=stage))

    if source.get("change_facts") == [] and not no_changes:
        block("validation.no_changes", "empty analysis requires verified empty Git scope and the no-change source contract")
    if source.get("status") != "planned" and not no_changes:
        block("validation.source_status", "semantic planner is blocked or has an invalid status")
    coverage = source.get("coverage")
    if no_changes:
        if not isinstance(coverage, dict) or any(
            type(coverage.get(key)) is not int or coverage[key] != 0
            for key in ("required_obligations", "covered_obligations", "required_assertions", "covered_assertions")
        ):
            block("validation.no_changes", "empty analysis must declare zero obligations and assertions")
    elif not isinstance(coverage, dict) or coverage.get("assertion_closure") is not True:
        block("validation.assertion_closure", "semantic planner has not proven assertion closure")
    checks = source["checks"]
    check_ids: set[str] = set()
    for row in checks:
        if not isinstance(row, dict) or not _valid_id(row.get("id")):
            block("validation.check.invalid", "check definition requires a nonempty string ID")
            continue
        check_id = row["id"]
        if check_id in check_ids:
            block(check_id, "duplicate check definition")
        else:
            check_ids.add(check_id)
    seen: set[str] = set()
    for row in source.get("decisions") or []:
        if not isinstance(row, dict):
            block("validation.decision.invalid", "semantic planner emitted a non-object decision")
            continue
        value = str(row.get("decision") or "").strip().upper()
        check_id = row.get("check_id")
        if value not in {"RUN", "REUSE", "BLOCK"} or not _valid_id(check_id):
            decisions.append(_decision(
                decision="BLOCK",
                check_id=check_id if _valid_id(check_id) else "validation.decision.invalid",
                reason="semantic planner emitted an invalid check decision",
                stage=stage,
            ))
            continue
        if check_id not in check_ids or check_id in seen:
            block(check_id, "unknown or duplicate check decision")
            continue
        seen.add(check_id)
        if value == "REUSE" and (
            not SHA256.fullmatch(str(row.get("input_fingerprint") or ""))
            or row.get("input_fingerprint") != row.get("source_fingerprint")
            or row.get("assertion_closure") is not True
        ):
            block(check_id, "reuse requires matching fingerprints and proven assertion closure")
            continue
        decisions.append(_decision(
            decision=value,
            check_id=check_id,
            reason=str(row.get("reason") or "").strip(),
            stage=stage,
            input_fingerprint=str(row.get("input_fingerprint") or "").strip() or None,
            evidence_fingerprint=str(row.get("source_fingerprint") or "").strip() or None,
            assertion_closure=bool(row.get("assertion_closure")),
        ))
    for check_id in sorted(check_ids - seen):
        block(check_id, "selected check has no execution decision")

    # Validate the source's declared relationships, without selecting new checks.
    facts = source.get("change_facts")
    fact_sources: dict[str, set[str]] = {}
    if not isinstance(facts, list):
        block("validation.fact.invalid", "change facts must be a list")
        facts = []
    for fact in facts:
        if (not isinstance(fact, dict) or not _valid_id(fact.get("path"))
                or not _id_list(fact.get("obligation_ids"), nonempty=False)):
            block("validation.fact.invalid", "change fact requires a path and obligation references")
            continue
        disposition = fact.get("verification_disposition")
        if not fact["obligation_ids"]:
            if (not isinstance(disposition, dict) or disposition.get("state") != "not_applicable"
                    or not _valid_id(disposition.get("reason")) or not _valid_id(disposition.get("reverse_condition"))):
                block("validation.fact.unmapped", f"change fact has no verification responsibility: {fact['path']}")
            else:
                decisions.append(_decision(
                    decision="SKIP", check_id=f"validation.fact.{fact['path']}", stage=stage,
                    reason=disposition["reason"], reverse_condition=disposition["reverse_condition"],
                    scope="change_fact", path=fact["path"],
                ))
        elif disposition is not None:
            block("validation.fact.invalid", f"fact cannot declare both obligations and N/A: {fact['path']}")
        for obligation_id in fact["obligation_ids"]:
            fact_sources.setdefault(obligation_id, set()).add(fact["path"])

    blocked_check_ids = {row["check_id"] for row in decisions if row["decision"] == "BLOCK"}
    covered: set[str] = set()
    for check in checks:
        if not isinstance(check, dict) or not _valid_id(check.get("id")):
            continue
        declared = change_impact_planner.CHECKS.get(check["id"], {})
        if (not _valid_id(check.get("entrypoint"))
                or not _id_list(check.get("covers"), nonempty=False)
                or not _id_list(check.get("covered_assertions"), nonempty=False)
                or not set(check["covered_assertions"]).issubset(check["covers"])
                or check["entrypoint"] != declared.get("entrypoint")
                or not set(check["covers"]).issubset(declared.get("covers", []))):
            block(check["id"], "check has invalid entrypoint or inconsistent assertion coverage")
        elif check["id"] not in blocked_check_ids:
            covered.update(check["covered_assertions"])

    obligation_layers: set[str] = set()
    obligation_ids: set[str] = set()
    for row in source["obligations"]:
        if not isinstance(row, dict) or not _valid_id(row.get("id")):
            block("validation.obligation.invalid", "obligation requires a nonempty string ID")
            continue
        identifier = row["id"]
        if identifier in obligation_ids:
            block("validation.obligation.invalid", f"duplicate obligation ID: {identifier}")
            continue
        obligation_ids.add(identifier)
        if (not _valid_id(row.get("layer")) or row["layer"] not in change_impact_planner.LAYER_ORDER
                or not _id_list(row.get("required_assertions")) or not _id_list(row.get("sources"))):
            block("validation.obligation.invalid", f"malformed obligation: {identifier}")
            continue
        if set(row["sources"]) != fact_sources.get(identifier, set()):
            block("validation.obligation.source", f"obligation sources do not match change facts: {identifier}")
            continue
        missing = set(row["required_assertions"]) - covered
        if missing:
            block("validation.obligation.coverage", f"uncovered obligation {identifier}: {', '.join(sorted(missing))}")
            continue
        obligation_layers.add(row["layer"])
    for identifier in sorted(fact_sources.keys() - obligation_ids):
        block("validation.obligation.missing", f"change fact references a missing obligation: {identifier}")
    dispositions = source.get("layer_disposition")
    if not isinstance(dispositions, list):
        block("validation.layer.invalid", "layer dispositions must be a list")
        dispositions = []
    seen_layers: set[str] = set()
    for row in dispositions:
        if not isinstance(row, dict):
            block("validation.layer.invalid", "layer disposition must be an object")
            continue
        layer = row.get("layer")
        if not _valid_id(layer) or layer not in change_impact_planner.LAYER_ORDER:
            block("validation.layer.invalid", "layer disposition has invalid identity")
            continue
        layer_id = f"validation.layer.{layer.lower()}"
        if layer in seen_layers:
            block(layer_id, "duplicate layer disposition")
            continue
        seen_layers.add(layer)
        state = row.get("state")
        if no_changes and state != "not_applicable":
            block(layer_id, "empty analysis requires not_applicable layers")
        if state == "blocked_unknown":
            block(layer_id, "semantic planner declared blocked_unknown")
            continue
        if state == "required":
            if layer not in obligation_layers:
                block(layer_id, "required layer has no corresponding obligation")
            continue
        if state != "not_applicable":
            block(layer_id, "unknown layer disposition state")
            continue
        if layer in obligation_layers:
            block(layer_id, "layer skip conflicts with a required obligation")
            continue
        if not _valid_id(row.get("reason")) or not _valid_id(row.get("reverse_condition")):
            block(layer_id, "layer skip requires a reason and reverse trigger")
            continue
        decisions.append(_decision(
            decision="SKIP",
            check_id=f"validation.layer.{layer.lower()}",
            reason=row["reason"],
            stage=stage,
            scope="layer",
            reverse_condition=str(row.get("reverse_condition") or "").strip(),
        ))
    for layer in ("L1", "L2", "L3"):
        if layer not in seen_layers:
            block(f"validation.layer.{layer.lower()}", "missing required layer disposition")

    for unknown in source.get("unknowns") or []:
        decisions.append(_decision(
            decision="BLOCK",
            check_id="semantic.resolution",
            reason=str(unknown),
            stage=stage,
        ))
    for assertion in source.get("uncovered_assertions") or []:
        decisions.append(_decision(
            decision="BLOCK",
            check_id="validation.assertion_closure",
            reason=f"uncovered assertion: {assertion}",
            stage=stage,
        ))
    if source.get("obligations") and not source.get("decisions"):
        decisions.append(_decision(
            decision="BLOCK",
            check_id="validation.execution_decision",
            reason="obligations exist without an execution decision",
            stage=stage,
        ))

    blocked_ids = {row["check_id"] for row in decisions if row["decision"] == "BLOCK"}
    decisions = [row for row in decisions if row["decision"] == "BLOCK" or row["check_id"] not in blocked_ids]
    unique: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in decisions:
        unique[(
            str(row.get("check_id") or ""),
            str(row.get("decision") or ""),
            str(row.get("reason") or ""),
        )] = row
    decisions = sorted(
        unique.values(),
        key=lambda row: (
            DECISION_ORDER.index(row["decision"]),
            row["check_id"],
            row["reason"],
        ),
    )
    counts = {name.lower(): sum(row["decision"] == name for row in decisions)
              for name in DECISION_ORDER}
    source_coverage = source.get("coverage") if isinstance(source.get("coverage"), dict) else {}
    source_shape = _canonical_sha(source)
    plan = {
        "schema": SCHEMA,
        "identity": {
            "base_sha": base,
            "head_sha": head,
            "tree_sha": tree_sha,
            "stage": stage,
            **({"dirty_worktree_sha256": dirty_worktree_sha256} if dirty_worktree_sha256 else {}),
        },
        "source_plan": {
            "schema": SOURCE_SCHEMA,
            "status": str(source.get("status") or "").strip(),
            "shape": source_shape,
        },
        "environment_identity": source.get("environment_identity"),
        "change_facts": source.get("change_facts") or [],
        "obligations": source.get("obligations") or [],
        "checks": source.get("checks") or [],
        "decisions": decisions,
        "coverage": {
            **source_coverage,
            "decision_counts": counts,
            "unknown": len(source.get("unknowns") or []),
            "blocked": counts["block"],
        },
        "executor_contract": {
            "local": "consume plan decisions; no independent target selection",
            "pr": "allocate shards and workers without reinterpreting product impact",
            "release": "execute the same plan against exact-head release scope",
        },
        "implementation_mode": "shadow",
        "cutover_eligible": False,
        "status": "blocked" if counts["block"] else "no_changes" if no_changes else "planned",
    }
    plan["identity"]["plan_sha256"] = _canonical_sha(plan)
    return plan


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _worktree_digest() -> str:
    """Bind tracked diffs and untracked bytes, including modes and symlink targets."""
    diff = subprocess.check_output(["git", "diff", "--binary", "HEAD"], cwd=ROOT)
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=ROOT,
    )
    files = []
    for name in sorted(os.fsdecode(untracked).split("\0")):
        if not name:
            continue
        path = ROOT / name
        content = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
        files.append([name, path.lstat().st_mode, hashlib.sha256(content).hexdigest()])
    return _canonical_sha({"tracked_diff": hashlib.sha256(diff).hexdigest(), "untracked": files})


def _has_git_changes(base: str, head: str, worktree: bool) -> bool:
    """Check actual Git scope, independent of semantic classification or --path."""
    if _git("diff", "--no-renames", "--name-only", "-z", base, head):
        return True
    return worktree and bool(
        _git("diff", "--no-renames", "--name-only", "-z", head)
        or _git("ls-files", "--others", "--exclude-standard", "-z")
    )


def load_local_consumption(plan_path: Path, source_path: Path, *, root: Path, base: str) -> dict:
    """Consume one published analysis without invoking the semantic planner.

    First V4 profile: clean committed Local offline Make checks. A plan is not
    execution authority or proof of assertion coverage. The executor retains
    legacy checks and records this separate dual-track responsibility.
    """
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate plan/source field: " + key)
            result[key] = value
        return result
    def read(path):
        if path.is_symlink() or not path.is_file():
            raise ValueError("plan/source must be regular files")
        return json.loads(path.read_text(), object_pairs_hook=unique)
    if not FULL_SHA.fullmatch(base):
        raise ValueError("local consumption requires an exact baseline SHA")
    head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
    if git("status", "--porcelain=v2", "--untracked-files=all"):
        raise ValueError("local unified consumption requires a clean committed candidate")
    plan, source = read(plan_path), read(source_path)
    expected = {"base_sha": base, "head_sha": head, "tree_sha": tree, "stage": "local"}
    if not isinstance(plan, dict) or not isinstance(source, dict):
        raise ValueError("plan/source must be objects")
    identity = plan.get("identity")
    if (not isinstance(identity, dict) or any(identity.get(k) != v for k, v in expected.items())
            or set(identity) != {*expected, "plan_sha256"}
            or source.get("identity") != {"base": base, "head": head}):
        raise ValueError("local plan/source candidate or stage mismatch")
    paths = sorted(filter(None, git("diff", "--no-renames", "--name-only", "-z", base, head).split("\0")))
    canonical = normalize_plan(source, stage="local", tree_sha=tree, no_changes_verified=not paths)
    if canonical != plan or canonical["status"] == "blocked":
        raise ValueError("local plan/source mismatch or blocked validation plan")
    if sorted({fact["path"] for fact in source["change_facts"]}) != paths:
        raise ValueError("local plan facts do not cover the complete Git change scope")
    targets, bindings = [], []
    checks = {check["id"]: check for check in plan["checks"]}
    for row in plan["decisions"]:
        if row["decision"] == "SKIP":
            continue
        if row["decision"] == "REUSE":
            raise ValueError("REUSE blocked: certified Local source/closure adapter unavailable")
        if row["decision"] != "RUN":
            raise ValueError("local plan contains a blocked execution decision")
        check = checks[row["check_id"]]
        argv = shlex.split(check["entrypoint"])
        variables = {}
        if argv[:1] == ["ENV=dev"]:
            variables = {"ENV": "dev"}
            argv = argv[1:]
        if (check.get("kind") != "make"
                or change_impact_planner.CHECKS[check["id"]].get("kind") != "make"
                or len(argv) != 2 or argv[0] != "make"
                or not re.fullmatch(r"verify\.[a-zA-Z0-9_.-]+", argv[1])
                or argv[1] == "verify.frontend.dev.incremental.execute"):
            raise ValueError("unmapped Local offline execution responsibility: " + check["id"])
        if argv[1] in targets:
            raise ValueError("multiple Checks share an unproved local target mapping")
        targets.append(argv[1])
        bindings.append({"check_id": check["id"], "target": argv[1],
                         "required_assertions": check["covered_assertions"], "decision": "RUN",
                         "make_variables": variables})
    if (git("rev-parse", "HEAD") != head
            or git("status", "--porcelain=v2", "--untracked-files=all")):
        raise ValueError("candidate changed during plan consumption")
    return {"schema": "sce.validation.local_consumption.v1", "mode": "dual_track",
            "identity": dict(identity), "targets": sorted(targets), "checks": bindings,
            "changed_paths": paths, "strict_evidence_status": "not_collected",
            "assertion_execution_proven": False, "merge_eligible": False,
            "release_eligible": False, "cutover_eligible": False}


def verify_local_candidate(consumption: dict, root: Path) -> None:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
    identity = consumption["identity"]
    if (git("rev-parse", "HEAD") != identity["head_sha"]
            or git("rev-parse", "HEAD^{tree}") != identity["tree_sha"]
            or git("status", "--porcelain=v2", "--untracked-files=all")):
        raise ValueError("candidate changed since unified plan consumption")


def build_plan(
    *,
    base: str,
    head: str,
    stage: str,
    paths: list[str] | None = None,
    worktree: bool = False,
    evidence: dict[str, Any] | None = None,
    graph_output: Path | None = None,
    source_output: Path | None = None,
    output: Path | None = None,
) -> dict[str, Any]:
    resolved_base = _git("rev-parse", base)
    resolved_head = _git("rev-parse", "HEAD" if worktree else head)
    dirty_digest = _worktree_digest() if worktree else None
    destinations = [p.resolve() for p in (output, source_output, graph_output) if p is not None]
    if len(destinations) != len(set(destinations)):
        raise ValueError("plan, source and graph outputs must use distinct paths")
    # The legacy planner may write its graph before returning. Keep that write
    # private until candidate identity and all adapter invariants are checked.
    with tempfile.TemporaryDirectory(prefix="validation-plan-") as temporary:
        staged_graph = Path(temporary) / "graph.json" if graph_output is not None else None
        source = change_impact_planner.plan_from_git(
            base=resolved_base,
            head=resolved_head,
            paths=paths,
            worktree=worktree,
            evidence=evidence,
            graph_output=staged_graph,
        )
        tree_sha = _git("rev-parse", f"{resolved_head}^{{tree}}")
        if worktree and (dirty_digest != _worktree_digest() or resolved_head != _git("rev-parse", "HEAD")):
            raise ValueError("worktree changed while planning")
        if source.get("identity") != {"base": resolved_base, "head": resolved_head}:
            raise ValueError("semantic planner returned a different candidate identity")
        no_changes_verified = source.get("change_facts") == [] and not _has_git_changes(resolved_base, resolved_head, worktree)
        plan = normalize_plan(source, stage=stage, tree_sha=tree_sha, dirty_worktree_sha256=dirty_digest,
                              no_changes_verified=no_changes_verified)
        if plan["status"] == "blocked":
            return plan  # CLI reports failure; no formal output is published.
        outputs = {}
        for destination, value in ((source_output, source), (output, plan)):
            if destination is not None:
                outputs[destination] = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        if graph_output is not None:
            if staged_graph.is_file():
                outputs[graph_output] = staged_graph.read_bytes()
            elif source.get("semantic_graph") is None:
                # Governance-only analysis intentionally does not build a graph.
                # Replace any stale graph with the explicit JSON absence value.
                outputs[graph_output] = b"null\n"
            else:
                raise ValueError("semantic planner did not produce the requested graph")
        _publish_outputs(outputs)
    return plan


def _publish_outputs(outputs: dict[Path, bytes]) -> None:
    """Stage all files first; replace each atomically and roll back on I/O errors.

    Separate paths cannot form a crash-atomic filesystem transaction. The caller
    must use the successful command result; this guarantees no publication before
    validation and restores prior files for caught publication failures.
    """
    staged: dict[Path, Path] = {}
    backups: dict[Path, Path | None] = {}
    published: list[Path] = []
    preserve_backups = False
    try:
        for destination, content in outputs.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.is_symlink() or (destination.exists() and not destination.is_file()):
                raise ValueError("plan output must be a regular file")
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".validation-", delete=False) as handle:
                staged[destination] = Path(handle.name)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            backups[destination] = None
            if destination.exists():
                with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".validation-backup-", delete=False) as handle:
                    backups[destination] = Path(handle.name)
                shutil.copy2(destination, backups[destination])
        for destination, temporary in staged.items():
            os.replace(temporary, destination)
            published.append(destination)
    except BaseException:
        try:
            for destination in reversed(published):
                backup = backups[destination]
                if backup is None:
                    destination.unlink()
                else:
                    os.replace(backup, destination)
        except BaseException:
            preserve_backups = True  # Retain recoverable bytes if storage also refuses rollback.
            raise
        raise
    finally:
        for temporary in [*staged.values(), *([] if preserve_backups else backups.values())]:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--stage", choices=STAGES, required=True)
    parser.add_argument("--worktree", action="store_true")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--graph-output", type=Path)
    parser.add_argument("--source-output", type=Path, help="write the same analysis in its original schema")
    args = parser.parse_args(argv)
    outputs = [path.resolve() for path in (args.output, args.source_output, args.graph_output) if path is not None]
    if len(outputs) != len(set(outputs)):
        parser.error("plan, source and graph outputs must use distinct paths")
    evidence = (
        json.loads(args.evidence.read_text(encoding="utf-8"))
        if args.evidence
        else None
    )
    plan = build_plan(
        base=args.base,
        head=args.head,
        stage=args.stage,
        paths=args.path or None,
        worktree=args.worktree,
        evidence=evidence,
        graph_output=args.graph_output,
        source_output=args.source_output,
        output=args.output,
    )
    print(json.dumps({
        "status": plan["status"],
        "stage": args.stage,
        "base": plan["identity"]["base_sha"],
        "head": plan["identity"]["head_sha"],
        "tree": plan["identity"]["tree_sha"],
        "dirty": bool(plan["identity"].get("dirty_worktree_sha256")),
        "decisions": plan["coverage"]["decision_counts"],
        "plan_sha256": plan["identity"]["plan_sha256"],
    }, sort_keys=True))
    return 1 if plan["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
