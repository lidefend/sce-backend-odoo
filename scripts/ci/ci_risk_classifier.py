#!/usr/bin/env python3
"""Classify a change set into a fail-closed CI risk lane."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Iterable

try:
    from scripts.ci import ci_path_ownership
    from scripts.ci import contract_only_scope
    from scripts.ci import native_view_label_scope
    from scripts.ci import contract_mechanism_impact, backend_test_scope
    from scripts.ci import candidate_publication_boundary, native_reuse_review
    from scripts.ci import remediation_logic_review
except ImportError:  # Direct script execution adds scripts/ci to sys.path.
    import ci_path_ownership
    import contract_only_scope
    import native_view_label_scope
    import contract_mechanism_impact
    import backend_test_scope
    import candidate_publication_boundary
    import native_reuse_review
    import remediation_logic_review


ROOT = Path(__file__).resolve().parents[2]
POLICY_ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "config/ci/risk_tiering_v1.json"


# These standalone scripts and their unit tests use only the Python standard
# library. Product configuration is not an input to this syntax/runtime check.
PYTHON310_TOOLS = (
    "production_admin_identity_baseline",
    "production_user_activation_readiness",
    "production_user_activation_predeploy",
    "production_public_signup_close",
)


@dataclass(frozen=True)
class Classification:
    lane: str
    paths: tuple[str, ...]
    reasons: tuple[str, ...]
    frontend_changed: bool
    backend_changed: bool
    control_plane_changed: bool
    backend_runtime_changed: bool
    ownership_categories: tuple[str, ...]
    frontend_full_required: bool
    orm_required: bool = True
    database_lifecycle_paths: tuple[str, ...] = ()
    contract_only_scope: str = ""
    contract_only_targets: tuple[str, ...] = ()
    contract_only_excluded_targets: tuple[str, ...] = ()
    frontend_runtime_changed: bool = False
    backend_tooling_changed: bool = False
    mechanism_impact: dict | None = None
    backend_test_paths: tuple[str, ...] = ()
    configuration_fact_scope: dict | None = None
    native_field_scope: dict | None = None
    product_fact_only: bool = False
    generation_baseline_scope: dict | None = None
    candidate_publication_blocked: bool = False

    @property
    def frontend_mode(self) -> str:
        if self.product_fact_only and self.lane != "RELEASE":
            return "skip"
        if self.lane == "RELEASE":
            return "full"
        if self.frontend_runtime_changed:
            return "standard"
        return "skip"

    @property
    def frontend_contract_diagnostic_required(self) -> bool:
        # A generic consumer edit is not evidence that a payment business
        # journey changed. Payment diagnostics remain an explicit workflow input.
        return False

    @property
    def frontend_contract_release_required(self) -> bool:
        """Full browser release qualification requires an explicit release event."""
        return self.lane == "RELEASE"

    @property
    def professional_mode(self) -> str:
        if self.generation_baseline_scope and self.lane != "RELEASE":
            return "generation_baseline"
        if self.product_fact_only and self.lane != "RELEASE":
            return "configuration"
        if self.lane in {"HIGH_RISK", "RELEASE"}:
            return "full"
        if self.lane == "STANDARD" and self.backend_runtime_changed:
            return "standard_backend"
        if self.lane == "STANDARD":
            if self.frontend_runtime_changed:
                return "standard_frontend"
            if self.backend_changed or self.control_plane_changed:
                return "governance"
        return "fast"

    @property
    def orm_scopes(self) -> tuple[str, ...]:
        if not self.orm_required:
            return ()
        if self.product_fact_only and self.lane != "RELEASE":
            return ()
        if self.lane != 'RELEASE':
            # PR plans own exact fact/changed-mechanism evidence. Filename
            # matches must not add payment, navigation or acceptance regressions.
            return ('module_suite',) if self.backend_runtime_changed or self.backend_test_paths else ()
        return ('module_suite', 'navigation_maintenance', 'payment_settlement')

    @property
    def managed_orm_required(self) -> bool:
        return self.lane == 'RELEASE'

    @property
    def python310_tools(self) -> tuple[str, ...]:
        if self.lane == "RELEASE":
            return PYTHON310_TOOLS
        return tuple(name for name in PYTHON310_TOOLS if any(
            path in {f"scripts/release/{name}.py", f"scripts/release/test_{name}.py"}
            for path in self.paths
        ))

    def outputs(self) -> dict[str, str]:
        return {
            "lane": self.lane,
            "python310_tools": " ".join(self.python310_tools),
            "generation_baseline_required": str(bool(self.generation_baseline_scope) and self.lane != "RELEASE").lower(),
            "configuration_fact_only": str(
                self.product_fact_only
                and bool(self.configuration_fact_scope)
                and self.lane != "RELEASE"
            ).lower(),
            "product_fact_only": str(
                self.product_fact_only and self.lane != "RELEASE"
            ).lower(),
            "configuration_fact_scope_json": json.dumps(self.configuration_fact_scope, separators=(",", ":")),
            "native_field_scope_json": json.dumps(self.native_field_scope, separators=(",", ":")),
            "contract_mechanism_changed": str(self.frontend_contract_release_required).lower(),
            "runtime_dispatch_changed": str((self.mechanism_impact or contract_mechanism_impact.assess(self.paths)).get("runtime_dispatch_changed", False)).lower(),
            "contract_mechanism_impact_json": json.dumps(self.mechanism_impact or contract_mechanism_impact.assess(self.paths), separators=(",", ":")),
            "frontend_mode": self.frontend_mode,
            "professional_mode": self.professional_mode,
            "frontend_changed": str(self.frontend_changed).lower(),
            "frontend_runtime_changed": str(self.frontend_runtime_changed).lower(),
            "backend_changed": str(self.backend_changed).lower(),
            "control_plane_changed": str(self.control_plane_changed).lower(),
            "backend_runtime_changed": str(self.backend_runtime_changed).lower(),
            "ownership_blocked": str(any(reason in {
                "invalid_path",
                "unknown_path_fail_closed",
                "native_model_field_projection_mapping_required",
                candidate_publication_boundary.RELEASE_BRANCH_REQUIRED,
            } for reason in self.reasons)).lower(),
            "candidate_publication_blocked": str(
                self.candidate_publication_blocked
            ).lower(),
            "backend_test_changed": str(bool(self.backend_test_paths)).lower(),
            "backend_test_paths_json": json.dumps(self.backend_test_paths, separators=(",", ":")),
            "backend_tooling_changed": str(self.backend_tooling_changed).lower(),
            "ownership_categories_json": json.dumps(
                self.ownership_categories, separators=(",", ":")
            ),
            "orm_required": str(self.orm_required).lower(),
            "orm_scopes": ",".join(self.orm_scopes),
            "managed_orm_required": str(self.managed_orm_required).lower(),
            "payment_orm_required": str("payment_settlement" in self.orm_scopes).lower(),
            "frontend_full_required": str(self.frontend_full_required).lower(),
            "frontend_contract_diagnostic_required": str(
                self.frontend_contract_diagnostic_required
            ).lower(),
            "frontend_contract_release_required": str(
                self.frontend_contract_release_required
            ).lower(),
            "changed_path_count": str(len(self.paths)),
            "changed_paths_json": json.dumps(self.paths, separators=(",", ":")),
            "reasons_json": json.dumps(self.reasons, separators=(",", ":")),
            "contract_only_scope": self.contract_only_scope,
            "contract_only_targets_json": json.dumps(
                self.contract_only_targets, separators=(",", ":")
            ),
            "contract_only_excluded_targets_json": json.dumps(
                self.contract_only_excluded_targets, separators=(",", ":")
            ),
        }


def validate_path_ownership_policy(data: dict) -> str:
    registry = data.get("path_ownership_registry")
    if (not isinstance(registry, str) or not registry
            or Path(registry).is_absolute() or ".." in Path(registry).parts
            or not (POLICY_ROOT / registry).is_file()):
        raise ValueError("path ownership registry must be an existing repository-relative file")
    return registry


def load_policy(path: Path = POLICY_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("default_lane") != "HIGH_RISK":
        raise ValueError("CI risk policy must fail closed to HIGH_RISK")
    validate_path_ownership_policy(data)
    return data


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def _normalize_paths(paths: Iterable[str]) -> tuple[str, ...]:
    normalized: set[str] = set()
    for raw in paths:
        value = raw.strip().replace("\\", "/")
        if not value:
            continue
        pure = PurePosixPath(value)
        if pure.is_absolute() or ".." in pure.parts:
            normalized.add(f"__INVALID_PATH__/{value}")
        else:
            normalized.add(pure.as_posix())
    return tuple(sorted(normalized))


def _path_exists_at(path: str, revision: str) -> bool:
    if revision in {"", "WORKTREE"}:
        return (ROOT / path).is_file()
    if not re.fullmatch(r"[0-9a-f]{40}", revision or ""):
        return False
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{revision}:{path}"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def product_path_is_unregistered(path: str, *, base: str, head: str) -> bool:
    """Reject product paths that exist in neither the base nor candidate tree.

    Broad addon/frontend ownership still needs a real product object. This
    prevents an invented or misspelled path from being classified as covered
    merely because a wildcard registry row exists.
    """
    if head != "WORKTREE" and not re.fullmatch(r"[0-9a-f]{40}", head or ""):
        return False
    parts = PurePosixPath(path).parts
    module_roots = ("addons", "demo_addons", "customer_addons")
    if len(parts) >= 3 and parts[0] in module_roots:
        known_modules = {
            item.name
            for folder in module_roots
            if (ROOT / folder).is_dir()
            for item in (ROOT / folder).iterdir()
            if (item / "__manifest__.py").is_file()
        }
        if known_modules and parts[1] not in known_modules:
            return True
        return not (
            _path_exists_at(path, head)
            or _path_exists_at(path, base)
        )
    if path.startswith("frontend/"):
        src = ROOT / "frontend/apps/web/src"
        if not src.is_dir():
            return False
        return not (
            _path_exists_at(path, head)
            or _path_exists_at(path, base)
        )
    return False


def backend_recipe_only(before: str, after: str) -> bool:
    """Recognize only literal Python recipe edits in the existing backend lock.

    Not a Make evaluator: retain every other byte, including the target's
    prerequisites, shared variables, directives, comments and echo commands.
    Dynamic expansion, shell composition and recipe continuations cannot be
    erased by this proof. The backend professional lane still runs this lock.
    """
    header = 'verify.ci.workflow.contract: guard.prod.forbid verify.ci.orm_selection.unit\n'
    command = re.compile(
        r'\t@python3 (?:scripts/(?:ci|verify)/[A-Za-z0-9_]+\.py'
        r'|-m unittest scripts\.(?:ci|verify)\.[A-Za-z0-9_]+'
        r'|-m py_compile scripts/(?:ci|verify)/[A-Za-z0-9_]+\.py)\n'
    )

    def retained(text: str) -> str | None:
        lines = text.splitlines(keepends=True)
        if lines.count(header) != 1:
            return None
        result = []
        inside = False
        for line in lines:
            if line == header:
                inside = True
            elif inside and not line.startswith('\t'):
                inside = False
            if not (inside and command.fullmatch(line)):
                result.append(line)
        return ''.join(result)

    old, new = retained(before), retained(after)
    return before != after and old is not None and old == new


LOCAL_ITERATION_TARGETS = (
    "ci.local.iteration",
    "ci.local.backend.iteration",
    "ci.local.frontend.iteration",
)


def local_iteration_recipe_only(before: str, after: str) -> bool:
    """Prove a make/ci.mk edit is confined to local iteration target blocks."""
    def retained(text: str) -> str | None:
        lines = text.splitlines(keepends=True)
        if any(
            sum(line.startswith(target + ":") for line in lines) != 1
            for target in LOCAL_ITERATION_TARGETS
        ):
            return None
        result = []
        index = 0
        while index < len(lines):
            if any(
                lines[index].startswith(target + ":")
                for target in LOCAL_ITERATION_TARGETS
            ):
                index += 1
                while index < len(lines) and lines[index].startswith("\t"):
                    index += 1
                continue
            result.append(lines[index])
            index += 1
        return "".join(result)

    old, new = retained(before), retained(after)
    return before != after and old is not None and old == new


def git_backend_recipe_only(base: str, head: str) -> bool:
    """Use the same merge base as changed_paths; never inspect dirty files."""
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha) for sha in (base, head)):
        return False
    def git(*args: str) -> str:
        # Decode bytes explicitly: text=True would normalize CRLF/CR and hide
        # changes outside the owned recipe from the equality proof.
        return subprocess.run(['git', *args], cwd=ROOT, check=True,
                              capture_output=True, timeout=15).stdout.decode('utf-8')
    try:
        ancestor = git('merge-base', base, head).strip()
        texts = []
        for sha in (ancestor, head):
            entry = git('ls-tree', sha, '--', 'make/ci.mk')
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\tmake/ci\.mk\n', entry):
                return False
            texts.append(git('show', f'{sha}:make/ci.mk'))
        return backend_recipe_only(*texts)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False


def git_local_iteration_recipe_only(base: str, head: str) -> bool:
    """Apply the local-iteration recipe proof to exact Git blobs."""
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha) for sha in (base, head)):
        return False

    def git(*args: str) -> str:
        return subprocess.run(
            ['git', *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=15,
        ).stdout.decode('utf-8')
    try:
        ancestor = git('merge-base', base, head).strip()
        texts = []
        for sha in (ancestor, head):
            entry = git('ls-tree', sha, '--', 'make/ci.mk')
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\tmake/ci\.mk\n', entry):
                return False
            texts.append(git('show', f'{sha}:make/ci.mk'))
        return local_iteration_recipe_only(*texts)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False


def scheduled_gate_recipe_only(before: str, after: str) -> bool:
    """Prove a make/ci.mk edit is confined to the scheduled-gate recipe body."""
    target = "verify.ci.scheduled_gates:"

    def retained(text: str) -> str | None:
        lines = text.splitlines(keepends=True)
        if sum(line.startswith(target) for line in lines) != 1:
            return None
        result = []
        index = 0
        while index < len(lines):
            if lines[index].startswith(target):
                index += 1
                while index < len(lines) and lines[index].startswith("\t"):
                    index += 1
                continue
            result.append(lines[index])
            index += 1
        return "".join(result)

    old, new = retained(before), retained(after)
    return before != after and old is not None and old == new


def git_scheduled_gate_recipe_only(base: str, head: str) -> bool:
    """Apply the scheduled-gate recipe proof to exact Git blobs."""
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha) for sha in (base, head)):
        return False

    def git(*args: str) -> str:
        return subprocess.run(
            ['git', *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=15,
        ).stdout.decode('utf-8')

    try:
        ancestor = git('merge-base', base, head).strip()
        texts = []
        for sha in (ancestor, head):
            entry = git('ls-tree', sha, '--', 'make/ci.mk')
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\tmake/ci\.mk\n', entry):
                return False
            texts.append(git('show', f'{sha}:make/ci.mk'))
        return scheduled_gate_recipe_only(*texts)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False



# These bounded additions only wire existing verification consumers. They do not
# change the shared local.test runner, installation recipes or suite carriers.
P4_VERIFICATION_ENTRIES = """
# Independent mechanism influence decision, consumed by existing plan/CI entries.
.PHONY: verify.contract.mechanism_impact.unit
verify.contract.mechanism_impact.unit: guard.prod.forbid
	@PYTHONPATH=. python3 scripts/ci/test_contract_mechanism_impact.py

verify.ci.orm_selection.unit: verify.contract.mechanism_impact.unit
"""
P4_ARTIFACT_DECLARATION = (
    '# CI checks the real CI output root; local tool verification uses its own writable worktree output.\n'
    'CI_HOST_ARTIFACT_ROOT ?= $(if $(filter true,$(GITHUB_ACTIONS)),artifacts,.runtime/ci-host-artifacts)\n'
)
P4_ARTIFACT_COMMAND = '\t@python3 scripts/verify/ci_artifact_host_write_guard.py'


def verification_recipe_only(before: str, after: str) -> bool:
    """Compose declared P4 fragments; every remaining byte must be identical.

    No generic target/variable exemption: fixed new entries, existing local tool
    bodies, and literal workflow test invocations are the only erased content.
    Headers of existing targets are retained, including their prerequisites.
    """
    def retained(text: str) -> str | None:
        if text.count(P4_VERIFICATION_ENTRIES) > 1:
            return None
        text = text.replace(P4_VERIFICATION_ENTRIES, '')
        artifact_call = P4_ARTIFACT_COMMAND + ' --artifacts "$(CI_HOST_ARTIFACT_ROOT)"\n'
        if 'CI_HOST_ARTIFACT_ROOT' in text:
            if text.count(P4_ARTIFACT_DECLARATION) != 1 or text.count(artifact_call) != 1:
                return None
            text = text.replace(P4_ARTIFACT_DECLARATION, '')
            text = text.replace(artifact_call, P4_ARTIFACT_COMMAND + '\n')
            if 'CI_HOST_ARTIFACT_ROOT' in text:
                return None  # shared/unknown references or assignments
        lines = text.splitlines(keepends=True)
        headers = (*LOCAL_ITERATION_TARGETS, 'verify.ci.scheduled_gates', 'verify.ci.workflow.contract')
        if any(sum(line.startswith(target + ':') for line in lines) > 1 for target in headers):
            return None
        result, target = [], ''
        literal_python = re.compile(
            r'\t@python3 (?:scripts/(?:ci|verify)/[A-Za-z0-9_]+\.py'
            r'|-m unittest scripts\.(?:ci|verify)\.[A-Za-z0-9_]+'
            r'|-m py_compile scripts/(?:ci|verify)/[A-Za-z0-9_]+\.py)\n')
        for line in lines:
            if not line.startswith('\t'):
                target = next((name for name in headers if line.startswith(name + ':')), '')
            elif target:
                if re.search(r'\$[({]\s*(?:eval|shell|file)\b', line) or line.rstrip().endswith('\\'):
                    return None
                if target != 'verify.ci.workflow.contract' or literal_python.fullmatch(line):
                    continue
            result.append(line)
        return ''.join(result)

    old, new = retained(before), retained(after)
    return before != after and old is not None and old == new


def git_verification_recipe_only(base: str, head: str) -> bool:
    """Bind the combined proof to regular, exact merge-base/candidate blobs."""
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha) for sha in (base, head)):
        return False

    def git(*args):
        return subprocess.run(['git', *args], cwd=ROOT, check=True,
                              capture_output=True, timeout=15).stdout.decode('utf-8')
    try:
        ancestor = git('merge-base', base, head).strip()
        texts = []
        for sha in (ancestor, head):
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\tmake/ci\.mk\n',
                                git('ls-tree', sha, '--', 'make/ci.mk')):
                return False
            texts.append(git('show', f'{sha}:make/ci.mk'))
        return verification_recipe_only(*texts)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False


def classify(paths: Iterable[str], **kwargs) -> Classification:
    paths = tuple(paths)
    candidate_requested = kwargs.pop("candidate_requested", False) is True
    result = _classify_paths(paths, **kwargs)
    impact = contract_mechanism_impact.assess(
        paths, root=ROOT, base=kwargs.get("base", ""), head=kwargs.get("head", ""),
    )
    test_paths = ()
    if kwargs.get('event_name') == 'pull_request' and result.lane != 'RELEASE':
        test_paths = backend_test_scope.proven_test_paths(
            paths, root=ROOT, base=kwargs.get('base', ''), head=kwargs.get('head', ''))
        if test_paths:
            policy = kwargs.get('policy') or load_policy()
            remaining = ci_path_ownership.classify_paths(
                [path for path in paths if path not in test_paths],
                registry_path=POLICY_ROOT / validate_path_ownership_policy(policy))
            if not remaining.invalid_paths and not remaining.unknown_paths:
                result = replace(result, backend_runtime_changed=remaining.backend_runtime_changed,
                                 reasons=(*result.reasons, 'proven_backend_test_inputs'))
    product_closure = None
    configuration = None
    field_scope = None
    product_fact_only = False
    if kwargs.get("event_name") == "pull_request" and result.lane != "RELEASE":
        product_closure = contract_mechanism_impact.product_fact_closure_scope(
            paths,
            root=ROOT,
            base=kwargs.get("base", ""),
            head=kwargs.get("head", ""),
        )
        if product_closure:
            configuration = product_closure.get("configuration_fact_scope")
            field_scope = product_closure.get("native_field_scope")
            product_fact_only = (
                (
                    product_closure.get("product_fact_only") is True
                    or (
                        result.lane == "FAST"
                        and "native_view_string_labels_only"
                        in result.reasons
                        and configuration is not None
                    )
                )
                and not result.frontend_runtime_changed
                and not result.backend_test_paths
                and not product_closure.get("test_paths")
            )
            if product_fact_only:
                fact_reasons = [
                    reason
                    for reason, present in (
                        (
                            "native_configuration_fact_only",
                            configuration is not None,
                        ),
                        (
                            "native_model_field_declaration_only",
                            field_scope is not None
                            and field_scope.get("mapping_status") == "ready",
                        ),
                    )
                    if present
                ]
                if (
                    result.lane == "FAST"
                    and "native_view_string_labels_only"
                    in result.reasons
                ):
                    fact_reasons = []
                    fact_only_reason = ()
                else:
                    fact_only_reason = ("product_fact_only",)
                result = replace(
                    result,
                    orm_required=False,
                    frontend_full_required=False,
                    backend_changed=True,
                    backend_runtime_changed=False,
                    product_fact_only=True,
                    reasons=(
                        *result.reasons,
                        *fact_reasons,
                        *fact_only_reason,
                    ),
                )
            else:
                result = replace(
                    result,
                    product_fact_only=False,
                    reasons=(
                        *result.reasons,
                        "product_fact_closure_with_residual_runtime",
                    ),
                )
            if field_scope and field_scope.get("mapping_status") != "ready":
                result = replace(
                    result,
                    product_fact_only=False,
                    reasons=(
                        *result.reasons,
                        "native_model_field_projection_mapping_required",
                    ),
                )
    baseline = contract_mechanism_impact.reviewed_generation_baseline(
        root=ROOT, base=kwargs.get("base", ""), head=kwargs.get("head", "")) if kwargs.get("event_name") == "pull_request" else None
    candidate_publication_blocked = False
    try:
        candidate_publication_boundary.assess_candidate_publication(
            event_name=kwargs.get("event_name", ""),
            ref=kwargs.get("ref", ""),
            head_ref=kwargs.get("head_ref", ""),
            candidate_requested=candidate_requested,
        )
    except candidate_publication_boundary.CandidatePublicationBoundaryError:
        candidate_publication_blocked = True
        result = replace(
            result,
            reasons=(
                *result.reasons,
                candidate_publication_boundary.RELEASE_BRANCH_REQUIRED,
            ),
        )
    return replace(
        result,
        mechanism_impact=impact,
        backend_test_paths=test_paths,
        configuration_fact_scope=configuration,
        native_field_scope=field_scope,
        product_fact_only=product_fact_only,
        generation_baseline_scope=baseline,
        candidate_publication_blocked=candidate_publication_blocked,
    )


def _classify_paths(
    paths: Iterable[str],
    *,
    event_name: str,
    ref: str = "",
    head_ref: str = "",
    policy: dict | None = None,
    base: str = '',
    head: str = '',
) -> Classification:
    policy = policy or load_policy()
    ownership_registry = validate_path_ownership_policy(policy)
    orm_paths = policy.get("orm_runtime_paths")
    context_paths = policy.get("orm_non_runtime_context_paths", [])
    if (not isinstance(orm_paths, list) or not orm_paths
            or not all(isinstance(path, str) and path for path in orm_paths)
            or not isinstance(context_paths, list)
            or not all(isinstance(path, str) and path for path in context_paths)):
        raise ValueError("ORM dependency policy requires bounded string lists")
    changed = _normalize_paths(paths)
    matched_scope = (
        contract_only_scope.match_scope(
            changed,
            branch=head_ref,
            base_sha=base,
        )
        if event_name == "pull_request"
        else None
    )
    ownership = ci_path_ownership.classify_paths(
        changed,
        registry_path=POLICY_ROOT / ownership_registry,
    )
    if event_name == "schedule":
        # A scheduled run has no PR base and no push `before` SHA, so the
        # change set is deliberately empty. It is still an owner-authorized
        # full audit of main, not an unclassified mutation: classify it as a
        # release-lane full audit instead of failing closed on the empty set.
        return Classification(
            "RELEASE",
            changed,
            ("schedule_full_audit",),
            True,
            True,
            True,
            True,
            tuple(sorted(set(ownership.assignments.values()))),
            True,
            frontend_runtime_changed=True,
        )
    if event_name == "workflow_dispatch" or _matches(ref, policy["release_refs"]):
        return Classification(
            "RELEASE",
            changed,
            ("release_event",),
            True,
            True,
            True,
            True,
            tuple(sorted(set(ownership.assignments.values()))),
            True,
            frontend_runtime_changed=True,
        )
    if not changed:
        result = Classification(
            "HIGH_RISK",
            changed,
            ("empty_change_set_fail_closed",),
            True,
            True,
            True,
            True,
            (),
            True,
            frontend_runtime_changed=True,
        )
        return _apply_contract_scope(result, matched_scope)

    frontend = ownership.frontend_changed
    frontend_runtime = ownership.frontend_runtime_changed
    backend = ownership.backend_changed
    control_plane = ownership.control_plane_changed
    backend_runtime = ownership.backend_runtime_changed
    ownership_categories = tuple(sorted(set(ownership.assignments.values())))
    backend_tooling = "backend_ci_harness" in ownership_categories
    database_lifecycle_paths = ownership.paths_for("database_lifecycle_tooling")
    high_risk_override = tuple(
        path for path in changed
        if _matches(path, policy.get("high_risk_override_paths", ()))
    )
    high = tuple(
        path for path in changed
        if _matches(path, policy["high_risk_paths"])
        and path not in high_risk_override
    )
    high = high or tuple(
        path for path in changed
        if ownership.category_for(path) and ownership.category_for(path).risk == "high"
        and path not in high_risk_override
    )
    invalid = ownership.invalid_paths
    frontend_full = bool(ownership.frontend_full_required) or any(
        _matches(path, policy["frontend_full_paths"]) for path in changed
    )
    recipe_scoped = 'make/ci.mk' in changed and git_backend_recipe_only(base, head)
    local_iteration_scoped = (
        'make/ci.mk' in changed
        and git_local_iteration_recipe_only(base, head)
    )
    scheduled_gate_scoped = (
        'make/ci.mk' in changed
        and git_scheduled_gate_recipe_only(base, head)
    )
    verification_scoped = 'make/ci.mk' in changed and git_verification_recipe_only(base, head)
    native_labels = native_view_label_scope.qualify_change(
        ROOT,
        base=base,
        head=head,
        paths=changed,
    ) if base and head else native_view_label_scope.LabelScope(
        False,
        (),
        (),
        "base_and_head_required",
    )
    if recipe_scoped or local_iteration_scoped or scheduled_gate_scoped or verification_scoped:
        frontend_full = any(
            _matches(path, policy["frontend_full_paths"]) for path in changed
            if path != "make/ci.mk"
        )
    semantic_unknown = tuple(
        path for path in changed
        if product_path_is_unregistered(path, base=base, head=head)
    )
    unknown = tuple(sorted(set(ownership.unknown_paths) | set(semantic_unknown)))
    orm_required = bool(invalid or unknown or any(
        _matches(path, policy["orm_runtime_paths"]) for path in changed
    ))

    if native_labels.qualified:
        return Classification(
            "FAST",
            changed,
            ("native_view_string_labels_only",),
            False,
            False,
            False,
            False,
            ownership_categories,
            False,
            False,
            (),
            frontend_runtime_changed=False,
            backend_tooling_changed=False,
        )
    if high or invalid or unknown:
        reasons = []
        if high:
            reasons.append("high_risk_path")
        if invalid:
            reasons.append("invalid_path")
        if unknown:
            reasons.append("unknown_path_fail_closed")
        if verification_scoped:
            reasons.append('make_ci_verification_only_exact_git_scope')
        if recipe_scoped:
            reasons.append('make_ci_backend_recipe_only_exact_git_scope')
        if local_iteration_scoped:
            reasons.append('make_ci_local_iteration_only_exact_git_scope')
        if scheduled_gate_scoped:
            reasons.append('make_ci_scheduled_gate_recipe_only_exact_git_scope')
        result = Classification(
            "HIGH_RISK",
            changed,
            tuple(reasons),
            frontend,
            backend,
            control_plane,
            backend_runtime,
            ownership_categories,
            frontend_full,
            orm_required,
            database_lifecycle_paths,
            frontend_runtime_changed=frontend_runtime,
            backend_tooling_changed=backend_tooling,
        )
        return _apply_contract_scope(result, matched_scope)
    if frontend or backend or any(
        ownership.category_for(path) and ownership.category_for(path).risk == "standard"
        for path in changed
    ):
        result = Classification(
            "STANDARD",
            changed,
            ("standard_runtime_change",),
            frontend,
            backend,
            control_plane,
            backend_runtime,
            ownership_categories,
            frontend_full,
            orm_required,
            database_lifecycle_paths,
            frontend_runtime_changed=frontend_runtime,
            backend_tooling_changed=backend_tooling,
        )
        return _apply_contract_scope(result, matched_scope)
    return Classification(
        "FAST",
        changed,
        ("non_runtime_change",),
        frontend,
        backend,
        control_plane,
        backend_runtime,
        ownership_categories,
        frontend_full,
        False,
        database_lifecycle_paths,
        frontend_runtime_changed=frontend_runtime,
        backend_tooling_changed=backend_tooling,
    )


def _apply_contract_scope(
    result: Classification,
    scope: dict | None,
) -> Classification:
    if not scope:
        return result
    return replace(
        result,
        orm_required=False,
        database_lifecycle_paths=(),
        contract_only_scope=str(scope.get("id") or ""),
        contract_only_targets=tuple(scope.get("targets") or ()),
        contract_only_excluded_targets=tuple(
            scope.get("excluded_targets") or ()
        ),
    )


def changed_paths(base: str, head: str) -> tuple[str, ...]:
    if not base or not head:
        raise ValueError("base and head SHA are required")
    command = ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}", "--"]
    result = subprocess.run(command, cwd=ROOT, check=True, text=True, capture_output=True)
    return tuple(result.stdout.splitlines())


def write_github_output(path: Path, values: dict[str, str]) -> None:
    with path.open("a", encoding="utf-8") as stream:
        for key, value in values.items():
            if "\n" in value:
                raise ValueError(f"multiline GitHub output is forbidden: {key}")
            stream.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--event", required=True)
    parser.add_argument("--ref", default="")
    parser.add_argument("--head-ref", default="")
    parser.add_argument(
        "--candidate-requested",
        choices=("true", "false"),
        default="false",
    )
    parser.add_argument("--path", action="append", dest="paths")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    paths = tuple(args.paths or ())
    if not paths and args.event != "workflow_dispatch":
        paths = changed_paths(args.base or "", args.head or "")
    result = classify(paths, event_name=args.event, ref=args.ref,
                      head_ref=args.head_ref,
                      candidate_requested=args.candidate_requested == "true",
                      base=args.base or '',
                      head=args.head or '')
    outputs = result.outputs()
    report = {
        "schema_version": "ci-risk-classification/v1",
        **outputs,
        "changed_paths": list(result.paths),
        "reasons": list(result.reasons),
    }
    if args.event == "pull_request" and args.base and args.head:
        native_review = native_reuse_review.assess(ROOT, args.base, args.head, args.head_ref, paths)
        remediation_review = remediation_logic_review.assess(
            ROOT,
            args.base,
            args.head,
            args.head_ref,
            paths,
        )
        report["native_reuse_review"] = native_review
        outputs["native_reuse_review_status"] = native_review["status"]
        report["remediation_logic_review"] = remediation_review
        outputs["remediation_logic_review_status"] = remediation_review["status"]
    print(json.dumps(report, indent=2, sort_keys=True))
    output_path = args.github_output or (
        Path(os.environ["GITHUB_OUTPUT"]) if os.environ.get("GITHUB_OUTPUT") else None
    )
    if output_path:
        write_github_output(output_path, outputs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
