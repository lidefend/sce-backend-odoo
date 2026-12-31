#!/usr/bin/env python3
"""Lock the repository's baseline-backed iteration execution policy."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MARKER = "BASELINE_ITERATION_EXECUTION_POLICY=v1"

DOCUMENT_REQUIREMENTS = {
    Path("AGENTS.md"): (
        "机制基线验证转换规则；日常配置变更只验证受影响配置及其契约投影。",
        "P0 独占契约协议结构",
        "全量审计是独立入口，不是配置迭代默认路径。",
        "complete tracked+untracked fingerprint",
        "zero tests is a failure",
        "full immutable Git blob SHA",
        "Shared acceptance database mutations are serialized",
        "one independently acceptable product result (PFL)",
        "All five conditions are mandatory",
        "At most two active worktrees are allowed",
        "Layered Validation Efficiency (Hard Lock)",
        "Stage-Scoped Evidence (Hard Lock)",
        "Completion Status Boundaries (Hard Lock)",
        "Report batch status, mainline status, deployment status and user acceptance status separately",
        "Daily development uses HEAD plus explicit dirty state",
        "Evidence invalidation follows changed inputs and dependencies",
        "Never run a broad gate to discover a defect that a cheaper owning-layer check can determine",
        "Do not rerun unchanged passing layers for reassurance",
        "resume from the earliest invalidated layer",
        "Do not retry an unchanged failure",
        "the full required matrix runs once at the frozen delivery head",
        "make ci.local.iteration",
        "executes every required mapped target",
        "deferred_remote",
        "verify.changed_tests.orm",
        "A plan, a zero-target run or an unexecuted target never counts as a validation PASS",
        "make ci.local.quick` is reserved for a clean frozen delivery HEAD",
        "Diagnosis Before Delivery (Hard Lock)",
        "Close known delivery blockers before finalization",
        "Collect independent same-layer failures before refreezing",
        "Diagnostic-only changes must not trigger a delivery cycle",
        "Maintain one result index and reference original evidence",
        "Reuse a successful Quick for an unchanged candidate",
        "Final Quick and required remote checks remain mandatory for delivery",
    ),
    Path("docs/ops/codex_execution_allowlist.md"): (
        "禁止新增或派生 Compose project",
        "personal_data_false_positives.json",
        "codex_workspace_execution_rules.md",
    ),
    Path("docs/ops/codex_workspace_execution_rules.md"): (
        "任何 `0 tests`",
        "baseline_sha..HEAD",
        "禁止目录级、通配符或测试树整体豁免",
        "禁止直接调用 `docker compose`",
        "acceptance 凭据不得注入 dev/test project",
        "`make pr.push`",
        "以产品结果组织工作树（Hard Lock）",
        "同时活跃工作树硬上限为两个",
        "同一 PFL 内的 P0/P1 修改继续留在同一产品工作树",
        "高效分层验证红线（Hard Lock）",
        "按阶段保留证据（Hard Lock）",
        "四层完成状态（Hard Lock）",
        "受管入口的实际硬门禁保持有效",
        "不得先跑昂贵门禁再回头定位便宜层缺陷",
        "满足条件时禁止为了“更放心”机械重跑",
        "失效只向下游传播",
        "同因失败不得原样重试",
        "完整发布门禁只在冻结 delivery HEAD 上集中执行一次",
        "日志不完整或测试数未知不能判定通过",
        "本地入口分车道",
        "make ci.local.iteration",
        "逐项执行全部必需目标",
        "计划成功、零目标或未执行不得记为验证 PASS",
        "make ci.local.quick` 仅在",
        "先诊断收敛，再进入交付（Hard Lock）",
        "已知交付阻断未关闭，不进入最终交付",
        "同层独立失败先收齐，再统一修复",
        "只补诊断信息不得启动交付循环",
        "一个结果索引，原始证据只引用",
        "收敛后一次整理，冻结后不补跟踪材料",
        "一次是成功复用，不是禁止修复后重验",
    ),
    Path("docs/ops/iteration_validation_responsibility_v1.md"): (
        "deferredRemoteTargets",
        "verify.changed_tests.orm",
        "complete source fingerprint",
    ),
}

MAKE_TARGET_REQUIREMENTS = {
    Path("make/codex.mk"): (
        "workspace.worktree.create",
        "verify.agent.resume.unit",
        "pr.push",
        "verify.pr.push.unit",
    ),
    Path("make/runtime_ops.mk"): (
        "acceptance.module.upgrade",
        "acceptance.frontend.fixture",
        "acceptance.frontend.release_snapshot",
    ),
    Path("make/dev.mk"): (
        "backend.acceptance.up",
        "frontend.acceptance.up",
        "verify.changed_tests.orm",
    ),
    Path("make/ci.mk"): (
        "ci.generated_reports.guard",
    ),
}

EARLY_INTEGRATION_COMMANDS = (
    "python3 scripts/ops/local_quick_evidence.py preflight",
    "python3 scripts/verify/construction_core_extension_intent_handlers_split_guard.py",
    "python3 scripts/verify/frontend_page_contract_boundary_guard.py --check-only",
)

ITERATION_TARGET = "ci.local.iteration"
ITERATION_EXECUTE_TARGET = "ci.local.iteration.execute"
FAST_LANE_TARGETS = {
    "ci.local.backend.iteration": "--channel backend",
    "ci.local.frontend.iteration": "--channel frontend",
}
FAST_LANE_FORBIDDEN_DEPENDENCIES = {
    # Neither fast lane may require an installed frontend toolchain for a
    # change set that selects no frontend source checks. Frontend source and
    # shared-contract changes select this static gate through the planner.
    "ci.local.backend.iteration": ("verify.frontend.systemic.convergence.static",),
    "ci.local.frontend.iteration": ("verify.frontend.systemic.convergence.static",),
}
ITERATION_FORBIDDEN_DEPENDENCIES = (
    "verify.frontend.systemic.convergence.static",
)
PLANNER_ROUTED_COMMANDS = (
    "$(MAKE) --no-print-directory audit.verification.lane_coverage.check",
)
ITERATION_REQUIRED = (
    "guard.prod.forbid",
    "verify.baseline.iteration.execution.policy",
    "git diff --check",
    "frontend_dev_incremental.py --execute-worktree",
)
ITERATION_FORBIDDEN = (
    "ci.local.quick",
    "verify.contract.page_v1_zero_residue.guard",
    "security.legacy_credential_guard",
    "architecture.complexity_baseline_lock",
    "security.secrets.scan",
    "security.personal_data_scan",
    "verify.repository.clean_history",
    "verify.frontend.build",
    "verify.frontend.typecheck.strict",
    "acceptance",
    "browser",
    "frontend_dev_incremental.py --plan-worktree",
)

QUICK_TARGET = "ci.local.quick.run"
QUICK_DIRECT_REQUIRED = (
    "verify.unified_page_contract.v2",
    "verify.frontend.lint.src",
    "verify.frontend.dev.incremental.unit",
    "verify.pr.push.unit",
)
QUICK_DIRECT_FORBIDDEN = ("verify.frontend.typecheck.strict",)
QUICK_FORBIDDEN_DIRECT_COMMANDS = (
    "pnpm_exec.sh -C frontend/apps/web lint:src",
    "pnpm_exec.sh -C frontend/apps/web typecheck:strict",
)

TYPECHECK_CHAIN = (
    ("verify.unified_page_contract.v2", "verify.unified_page_contract.v2.frontend_static"),
    ("verify.unified_page_contract.v2.frontend_static", "verify.frontend.typecheck.strict"),
)
TYPECHECK_TARGET = "verify.frontend.typecheck.strict"
TYPECHECK_COMMAND = "pnpm_exec.sh -C frontend/apps/web typecheck:strict"
FRONTEND_INCREMENTAL_TEST_TARGET = "verify.frontend.dev.incremental.unit"
FRONTEND_INCREMENTAL_TEST_COMMAND = "python3 -m unittest scripts.verify.test_frontend_dev_incremental"
FRONTEND_INCREMENTAL_PLAN_TARGET = "verify.frontend.dev.incremental.plan"
FRONTEND_INCREMENTAL_EXECUTE_TARGET = "verify.frontend.dev.incremental.execute"
FREEZE_PREPARE_TARGET = "ci.delivery.freeze.prepare"
FREEZE_PREPARE_REQUIRED_ORDER = (
    "refresh.generated_evidence",
    "ci.generated_evidence.preflight",
)
PR_PUSH_TEST_TARGET = "verify.pr.push.unit"
PR_PUSH_TEST_COMMAND = "bash scripts/ops/git_safe_push.sh --self-test"


def _target_declared(text: str, target: str) -> bool:
    return bool(re.search(rf"^(?:\.PHONY:\s+.*\b{re.escape(target)}\b.*|{re.escape(target)}\s*:)", text, re.MULTILINE))


def _target_block(text: str, target: str) -> str:
    match = re.search(
        rf"^{re.escape(target)}\s*:[^\n]*(?:\n\t[^\n]*)*",
        text,
        re.MULTILINE,
    )
    return match.group(0) if match else ""


def _target_dependencies(text: str, target: str) -> tuple[str, ...]:
    match = re.search(rf"^{re.escape(target)}\s*:\s*([^\n]*)", text, re.MULTILINE)
    return tuple(match.group(1).split()) if match else ()


def validate_run_template(root: Path) -> list[str]:
    path = root / ".agent/runs/template/run.json"
    if not path.is_file():
        return [".agent/runs/template/run.json: missing run authority"]
    try:
        template = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f".agent/runs/template/run.json: unreadable: {exc}"]
    errors = []
    if template.get("schema_version") != 2:
        errors.append(".agent/runs/template/run.json: new runs must use schema_version 2")
    responsibility = template.get("verification_responsibility")
    expected = ("local_targeted", "remote_integration", "scheduled_release")
    if not isinstance(responsibility, dict) or tuple(responsibility) != expected:
        errors.append(
            ".agent/runs/template/run.json: verification_responsibility must declare "
            "local_targeted, remote_integration and scheduled_release in order"
        )
        return errors
    for lane in expected:
        declaration = responsibility[lane]
        if not isinstance(declaration, dict):
            errors.append(f".agent/runs/template/run.json: {lane} must be an object")
            continue
        if declaration.get("status") not in ("required", "excluded", "not_run"):
            errors.append(f".agent/runs/template/run.json: {lane} has an invalid status")
        if not isinstance(declaration.get("reason"), str) or not declaration["reason"].strip():
            errors.append(f".agent/runs/template/run.json: {lane} requires a reason")
        if declaration.get("status") == "required" and (
            not isinstance(declaration.get("entrypoint"), str)
            or not declaration["entrypoint"].strip()
        ):
            errors.append(f".agent/runs/template/run.json: required {lane} needs an entrypoint")
    return errors


def validate(root: Path) -> list[str]:
    errors: list[str] = []
    for relative, required_fragments in DOCUMENT_REQUIREMENTS.items():
        path = root / relative
        if not path.is_file():
            errors.append(f"{relative}: missing policy document")
            continue
        text = path.read_text(encoding="utf-8")
        if text.count(MARKER) != 1:
            errors.append(f"{relative}: policy marker must appear exactly once")
        for fragment in required_fragments:
            if fragment not in text:
                errors.append(f"{relative}: missing locked rule {fragment!r}")

    errors.extend(validate_run_template(root))

    for relative, targets in MAKE_TARGET_REQUIREMENTS.items():
        path = root / relative
        if not path.is_file():
            errors.append(f"{relative}: missing Make authority")
            continue
        text = path.read_text(encoding="utf-8")
        for target in targets:
            if not _target_declared(text, target):
                errors.append(f"{relative}: authoritative target missing: {target}")

    codex_make = root / "make/codex.mk"
    if codex_make.is_file():
        push_test_block = _target_block(
            codex_make.read_text(encoding="utf-8"),
            PR_PUSH_TEST_TARGET,
        )
        if push_test_block.count(PR_PUSH_TEST_COMMAND) != 1:
            errors.append(
                f"make/codex.mk: {PR_PUSH_TEST_TARGET} must invoke its self-test exactly once"
            )

    ci_make = root / "make/ci.mk"
    if ci_make.is_file():
        ci_text = ci_make.read_text(encoding="utf-8")
        block = _target_block(ci_text, ITERATION_TARGET)
        if not block:
            errors.append(f"make/ci.mk: authoritative target missing: {ITERATION_TARGET}")
        else:
            execute_block = _target_block(ci_text, ITERATION_EXECUTE_TARGET)
            execution_block = execute_block or block
            if execute_block and (
                "scripts/ops/local_iteration_lane.py ci.local.iteration --" not in block
            ):
                errors.append(
                    f"make/ci.mk: {ITERATION_TARGET} must record lane telemetry "
                    f"around {ITERATION_EXECUTE_TARGET}"
                )
            for fragment in ITERATION_REQUIRED:
                if fragment not in execution_block:
                    errors.append(
                        f"make/ci.mk: {ITERATION_TARGET} missing lightweight contract {fragment!r}"
                    )
            lines = execution_block.splitlines()
            boundary = "\t@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree"
            for command in EARLY_INTEGRATION_COMMANDS:
                exact = "\t@" + command
                if lines.count(exact) != 1 or boundary not in lines or lines.index(exact) >= lines.index(boundary):
                    errors.append(f"make/ci.mk: early integration check must execute once before planning without suppression: {command}")
            for fragment in ITERATION_FORBIDDEN:
                if fragment in block or fragment in execute_block:
                    errors.append(
                        f"make/ci.mk: {ITERATION_TARGET} includes forbidden broad gate {fragment!r}"
                    )
            dependencies = _target_dependencies(
                ci_text,
                ITERATION_EXECUTE_TARGET if execute_block else ITERATION_TARGET,
            )
            for fragment in ITERATION_FORBIDDEN_DEPENDENCIES:
                if fragment in dependencies:
                    errors.append(
                        f"make/ci.mk: {ITERATION_TARGET} has unconditional "
                        f"prerequisite {fragment!r}"
                    )
        for target, channel in FAST_LANE_TARGETS.items():
            block = _target_block(ci_text, target)
            if not block:
                errors.append(
                    f"make/ci.mk: authoritative target missing: {target}"
                )
            elif f"frontend_dev_incremental.py --execute-worktree {channel}" not in block:
                errors.append(
                    f"make/ci.mk: {target} must invoke the shared planner with {channel}"
                )
            dependencies = _target_dependencies(ci_text, target)
            for fragment in FAST_LANE_FORBIDDEN_DEPENDENCIES.get(
                target,
                (),
            ):
                if fragment in dependencies:
                    errors.append(
                        f"make/ci.mk: {target} has unrelated prerequisite "
                        f"{fragment!r}"
                    )
        for target in (ITERATION_TARGET, *FAST_LANE_TARGETS):
            block = _target_block(ci_text, target)
            if not block:
                continue
            for command in PLANNER_ROUTED_COMMANDS:
                if "\t@" + command in block:
                    errors.append(
                        f"make/ci.mk: {target} must route {command!r} "
                        "through the impact planner"
                    )
        quick_block = _target_block(ci_text, QUICK_TARGET)
        if not quick_block:
            errors.append(f"make/ci.mk: authoritative target missing: {QUICK_TARGET}")
        else:
            quick_dependencies = _target_dependencies(ci_text, QUICK_TARGET)
            for fragment in QUICK_DIRECT_REQUIRED:
                if fragment not in quick_dependencies:
                    errors.append(
                        f"make/ci.mk: {QUICK_TARGET} missing deduplicated prerequisite {fragment!r}"
                    )
            for fragment in QUICK_DIRECT_FORBIDDEN:
                if fragment in quick_dependencies:
                    errors.append(
                        f"make/ci.mk: {QUICK_TARGET} duplicates transitive prerequisite {fragment!r}"
                    )
            for fragment in QUICK_FORBIDDEN_DIRECT_COMMANDS:
                if fragment in quick_block:
                    errors.append(
                        f"make/ci.mk: {QUICK_TARGET} repeats prerequisite command {fragment!r}"
                    )
        freeze_prepare_block = _target_block(ci_text, FREEZE_PREPARE_TARGET)
        if not freeze_prepare_block:
            errors.append(f"make/ci.mk: authoritative target missing: {FREEZE_PREPARE_TARGET}")
        else:
            positions = []
            for fragment in FREEZE_PREPARE_REQUIRED_ORDER:
                position = freeze_prepare_block.find(fragment)
                if position < 0:
                    errors.append(
                        f"make/ci.mk: {FREEZE_PREPARE_TARGET} missing ordered step {fragment!r}"
                    )
                positions.append(position)
            if all(position >= 0 for position in positions) and positions != sorted(positions):
                errors.append(
                    f"make/ci.mk: {FREEZE_PREPARE_TARGET} generated-evidence steps are out of order"
                )
        for owner, dependency in TYPECHECK_CHAIN:
            if dependency not in _target_dependencies(ci_text, owner):
                errors.append(
                    f"make/ci.mk: strict typecheck chain broken: {owner} -> {dependency}"
                )
        frontend_make = root / "make/frontend.mk"
        if not frontend_make.is_file():
            errors.append("make/frontend.mk: missing Make authority")
        else:
            frontend_text = frontend_make.read_text(encoding="utf-8")
            typecheck_block = _target_block(frontend_text, TYPECHECK_TARGET)
            if typecheck_block.count(TYPECHECK_COMMAND) != 1:
                errors.append(
                    f"make/frontend.mk: {TYPECHECK_TARGET} must invoke strict typecheck exactly once"
                )
            incremental_test_block = _target_block(
                frontend_text,
                FRONTEND_INCREMENTAL_TEST_TARGET,
            )
            if incremental_test_block.count(FRONTEND_INCREMENTAL_TEST_COMMAND) != 1:
                errors.append(
                    "make/frontend.mk: "
                    f"{FRONTEND_INCREMENTAL_TEST_TARGET} must invoke its unit suite exactly once"
                )
            for target, mode in (
                (FRONTEND_INCREMENTAL_PLAN_TARGET, "--plan-worktree"),
                (FRONTEND_INCREMENTAL_EXECUTE_TARGET, "--execute-worktree"),
            ):
                block = _target_block(frontend_text, target)
                command = f"scripts/verify/frontend_dev_incremental.py {mode}"
                if block.count(command) != 1:
                    errors.append(
                        f"make/frontend.mk: {target} must invoke {mode} exactly once"
                    )
    return errors


def main() -> int:
    errors = validate(ROOT)
    if errors:
        print("[baseline_iteration_execution_policy_guard] FAIL", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print(
        "[baseline_iteration_execution_policy_guard] PASS "
        f"policy={MARKER} documents={len(DOCUMENT_REQUIREMENTS)} "
        f"make_authorities={sum(len(items) for items in MAKE_TARGET_REQUIREMENTS.values())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
