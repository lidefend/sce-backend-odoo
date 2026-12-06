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
    for key in ("decisions", "checks", "obligations", "unknowns", "uncovered_assertions"):
        if not isinstance(source.get(key), list):
            raise ValueError(f"semantic planner {key} must be a list")

    decisions: list[dict[str, Any]] = []
    def block(check_id: str, reason: str) -> None:
        decisions.append(_decision(decision="BLOCK", check_id=check_id, reason=reason, stage=stage))

    if source.get("status") != "planned":
        block("validation.source_status", "semantic planner is blocked or has an invalid status")
    if (source.get("coverage") or {}).get("assertion_closure") is not True:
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

    obligation_layers = {
        row["layer"] for row in source["obligations"]
        if isinstance(row, dict) and _valid_id(row.get("layer"))
    }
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
        "status": "blocked" if counts["block"] else "planned",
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
) -> dict[str, Any]:
    resolved_base = _git("rev-parse", base)
    resolved_head = _git("rev-parse", "HEAD" if worktree else head)
    dirty_digest = _worktree_digest() if worktree else None
    source = change_impact_planner.plan_from_git(
        base=resolved_base,
        head=resolved_head,
        paths=paths,
        worktree=worktree,
        evidence=evidence,
        graph_output=graph_output,
    )
    tree_sha = _git("rev-parse", f"{resolved_head}^{{tree}}")
    if worktree and (dirty_digest != _worktree_digest() or resolved_head != _git("rev-parse", "HEAD")):
        raise ValueError("worktree changed while planning")
    if source.get("identity") != {"base": resolved_base, "head": resolved_head}:
        raise ValueError("semantic planner returned a different candidate identity")
    plan = normalize_plan(source, stage=stage, tree_sha=tree_sha, dirty_worktree_sha256=dirty_digest)
    if source_output is not None:
        _write_plan(source_output, source)
    return plan


def _write_plan(path: Path, plan: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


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
    )
    _write_plan(args.output, plan)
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
