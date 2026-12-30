#!/usr/bin/env python3
"""Run the complete daily runtime release sequence through governed Make targets."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import daily_runtime_product_version as product_version  # noqa: E402

FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
FULL_DIGEST = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_BRANCH = re.compile(r"^(feature|fix|refactor|audit|release|codex)/.+$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
CONFIRMATION = "PUBLISH_EXACT_DAILY_RUNTIME_VERSION"
FRONTEND_HOTFIX_CONFIRMATION = "PUBLISH_EXACT_DAILY_FRONTEND_HOTFIX"
ENTRY_DECLARATION = Path("config/ops/daily_runtime_entry.v1.json")
GENERATED_ENTRY_DECLARATION = Path(
    ".runtime/final-acceptance/daily-deployed/runtime-entry.generated.json"
)
NAMESPACE_ROUTE_REPORT = Path(
    ".runtime/final-acceptance/daily-deployed/namespace-route-entry.json"
)
DUTY_DECLARATION = Path("config/ops/daily_runtime_database_duties.v1.json")
DEFAULT_REPORT_ROOT = ".runtime/final-acceptance/daily-deployed/release"
DUTY_PLAN_REPORT = ".runtime/final-acceptance/daily-deployed/database-duty-plan.json"
PUBLISHED_FACE_TARGET = "daily.runtime.published_face.converge"
PUBLISHED_FACE_UPGRADE_MODULES = "DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES"
DEPLOYMENT_ENVIRONMENT = "daily"
BUILD_IDENTITY_RECEIPT_ROOT = ".runtime/final-acceptance/daily-deployed"
FRONTEND_PRODUCT_PREFIX = "frontend/apps/web/"
HOTFIX_AUXILIARY_PREFIXES = (
    ".agent/",
    "docs/",
    "make/",
    "scripts/ops/",
    "scripts/verify/",
)
# Makefile exports every variable when an operator env file is present. That
# freezes recursively expanded argument builders at the parent make's values,
# so a child make can see a non-empty input while still receiving an empty
# ``--expect-entry-digest`` or missing duty/selection flags. Drop only the
# derived builders and let each child make re-expand them from this step.
FROZEN_RECURSIVE_MAKE_VARIABLES = (
    "DAILY_RUNTIME_CANDIDATE_SHA_FLAG",
    "DAILY_RUNTIME_DUTY_FLAG",
    "DAILY_RUNTIME_LEGACY_EXPECTED_SHA_FLAG",
    "DAILY_RUNTIME_FRONTEND_BUILD_REPORT",
    "DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG",
    "DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS",
    "DAILY_RUNTIME_ENTRY_FLAGS",
)


class ReleaseError(RuntimeError):
    pass


@dataclass(frozen=True)
class Step:
    key: str
    target: str
    variables: dict[str, str]
    environment: dict[str, str]

    def command(self) -> list[str]:
        return [
            "make",
            "--no-print-directory",
            self.target,
            *(
                f"{key}={value}" for key, value in self.variables.items()
                if value != "" or key == PUBLISHED_FACE_UPGRADE_MODULES
            ),
        ]


@dataclass(frozen=True)
class Identity:
    mode: str
    branch: str
    head: str
    expected_sha: str
    expected_old_sha: str
    expected_candidate_sha: str
    product_version: str
    frontend_hotfix_paths: tuple[str, ...] = ()


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=repository,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise ReleaseError(f"git {arguments[0]} failed: {result.stderr.strip()[:600]}")
    return result.stdout.strip()


def frontend_hotfix_paths(repository: Path, old_sha: str, new_sha: str) -> tuple[str, ...]:
    """Accept an exact frontend product delta with only governed bookkeeping around it."""
    paths = _git(
        repository,
        "diff",
        "--name-only",
        "--no-renames",
        old_sha,
        new_sha,
    ).splitlines()
    product = [
        path
        for path in paths
        if path and not path.startswith(HOTFIX_AUXILIARY_PREFIXES)
    ]
    if not product:
        raise ReleaseError("frontend hotfix contains no product frontend change")
    disallowed = sorted(
        path for path in product if not path.startswith(FRONTEND_PRODUCT_PREFIX)
    )
    if disallowed:
        raise ReleaseError(
            "frontend hotfix contains non-frontend product changes: "
            + ", ".join(disallowed)
        )
    return tuple(sorted(product))


def validate_identity(
    repository: Path,
    args: argparse.Namespace,
    *,
    require_workspace: bool = True,
) -> Identity:
    if args.mode not in {"main", "candidate", "frontend_hotfix"}:
        raise ReleaseError("mode must be main, candidate or frontend_hotfix")
    for label, value in (
        ("expected-sha", args.expected_sha),
        ("expected-old-sha", args.expected_old_sha),
    ):
        if not FULL_SHA.fullmatch(value or ""):
            raise ReleaseError(f"{label} must be a full lowercase SHA")
    if args.expected_sha == args.expected_old_sha:
        raise ReleaseError("release target must differ from the deployed old SHA")
    if not SSH_HOST.fullmatch(args.ssh_host or ""):
        raise ReleaseError("ssh-host is invalid")
    if args.mode in {"candidate", "frontend_hotfix"}:
        if not ALLOWED_BRANCH.fullmatch(args.source_branch or ""):
            raise ReleaseError("source branch is invalid")
        if args.expected_candidate_sha:
            raise ReleaseError("non-main mode does not accept expected-candidate-sha")
    elif args.expected_candidate_sha:
        if not FULL_SHA.fullmatch(args.expected_candidate_sha):
            raise ReleaseError("expected-candidate-sha must be a full lowercase SHA")
    if require_workspace:
        branch = _git(repository, "branch", "--show-current")
        head = _git(repository, "rev-parse", "HEAD")
        if _git(repository, "status", "--porcelain"):
            raise ReleaseError("release workspace must be clean")
        if args.mode == "main" and branch != "main":
            raise ReleaseError("main release requires the main branch")
        if args.mode != "main" and branch != args.source_branch:
            raise ReleaseError("release branch differs from source-branch")
        if head != args.expected_sha:
            raise ReleaseError(f"local HEAD {head} differs from expected-sha {args.expected_sha}")
    else:
        branch = "main" if args.mode == "main" else args.source_branch
        head = args.expected_sha
    hotfix_paths: tuple[str, ...] = ()
    if args.mode == "frontend_hotfix":
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", args.expected_old_sha, args.expected_sha],
            cwd=repository,
            check=False,
        )
        if result.returncode:
            raise ReleaseError("deployed old SHA is not an ancestor of the hotfix")
        hotfix_paths = frontend_hotfix_paths(
            repository,
            args.expected_old_sha,
            args.expected_sha,
        )
    try:
        version = product_version.source_version(repository, args.expected_sha)
    except product_version.ProductVersionError as exc:
        raise ReleaseError(str(exc)) from exc
    return Identity(
        product_version=version,
        mode=args.mode,
        branch=branch,
        head=head,
        expected_sha=args.expected_sha,
        expected_old_sha=args.expected_old_sha,
        expected_candidate_sha=args.expected_candidate_sha,
        frontend_hotfix_paths=hotfix_paths,
    )


def resolve_entry_path(repository: Path, args: argparse.Namespace) -> Path:
    declared = Path(
        getattr(args, "entry_declaration", "")
        or (
            GENERATED_ENTRY_DECLARATION
            if args.mode == "main"
            else ENTRY_DECLARATION
        )
    )
    return declared if declared.is_absolute() else repository / declared


def load_entry(repository: Path, path: Path | None = None) -> dict:
    path = path or (repository / ENTRY_DECLARATION)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"entry declaration is unreadable: {exc}") from exc
    public = payload.get("public_entry")
    if not isinstance(public, dict):
        raise ReleaseError("entry declaration has no public_entry")
    for key in ("port", "demo_path", "platform_admin_path"):
        if public.get(key) in ("", None):
            raise ReleaseError(f"entry declaration public_entry.{key} is missing")
    return payload


def namespace_duties(entry: dict) -> list[str]:
    rows = (entry.get("namespace_routes") or {}).get("namespaces")
    if not isinstance(rows, list) or not rows:
        raise ReleaseError("entry declaration has no namespace routes")
    duties = {
        str(row.get("duty") or "")
        for row in rows
        if isinstance(row, dict) and str(row.get("duty") or "")
    }
    if "demo" not in duties or "platform_control" not in duties:
        raise ReleaseError("entry namespace routes must include demo and platform_control")
    return [
        "demo",
        "platform_control",
        *sorted(duties - {"demo", "platform_control"}),
    ]


def load_namespace_route_digest(
    repository: Path,
    args: argparse.Namespace,
    entry_path: Path,
) -> str:
    declared = str(getattr(args, "namespace_route_report", "") or "")
    if not declared:
        if args.mode in {"main", "frontend_hotfix"}:
            raise ReleaseError(
                "generated namespace route report is required for this release mode"
            )
        return ""
    path = Path(declared)
    path = path if path.is_absolute() else repository / path
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"namespace route report is unreadable: {exc}") from exc
    digest = str(payload.get("entry_digest") or "")
    if not FULL_DIGEST.fullmatch(digest):
        raise ReleaseError("namespace route report lacks a valid entry digest")
    output = Path(str(payload.get("output") or ""))
    output = output if output.is_absolute() else repository / output
    if output.resolve() != entry_path.resolve():
        raise ReleaseError("namespace route report does not describe the configured runtime entry")
    if payload.get("status") != "PASS":
        raise ReleaseError("namespace route report is not PASS")
    return digest


def load_duty_routing(repository: Path, duties: Sequence[str]) -> dict[str, int]:
    """Resolve each duty's declared public entry port.

    A serving entry and the platform control face live on different ports. Using
    the serving entry's port for both would send platform revision readback to
    the demo namespace and could only produce a mismatched identity.
    """
    try:
        payload = json.loads(
            (repository / DUTY_DECLARATION).read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"duty declaration is unreadable: {exc}") from exc
    rows = payload.get("duties") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ReleaseError("duty declaration has no duties")
    by_name = {
        str(row.get("duty") or ""): row
        for row in rows
        if isinstance(row, dict) and str(row.get("duty") or "")
    }
    ports = {}
    for duty in duties:
        row = by_name.get(duty)
        routing = row.get("routing") if isinstance(row, dict) else None
        try:
            port = int((routing or {}).get("nginx_host_port") or 0)
        except (TypeError, ValueError):
            port = 0
        if port <= 0:
            raise ReleaseError(f"duty {duty!r} has no valid public entry port")
        ports[duty] = port
    return ports


def namespace_route_base_urls(
    repository: Path,
    entry: dict,
    duties: Sequence[str],
) -> dict[str, str]:
    """Derive one live readback URL per generated namespace duty."""
    public = entry.get("public_entry")
    namespaces = entry.get("namespace_routes")
    if not isinstance(public, dict) or not isinstance(namespaces, dict):
        raise ReleaseError("generated entry lacks public or namespace route metadata")
    try:
        public_port = int(public.get("port") or 0)
    except (TypeError, ValueError):
        public_port = 0
    tenant_prefix = str(namespaces.get("tenant_prefix") or "").strip()
    platform_path = str(public.get("platform_admin_path") or "").strip()
    if (
        public_port <= 0
        or not re.fullmatch(r"/[A-Za-z0-9._/-]+", tenant_prefix)
        or ".." in tenant_prefix
        or not platform_path.startswith("/")
    ):
        raise ReleaseError("generated entry route metadata is invalid")
    rows = namespaces.get("namespaces")
    if not isinstance(rows, list):
        raise ReleaseError("generated entry has no namespace rows")
    by_duty: dict[str, list[dict]] = {}
    for row in rows:
        if isinstance(row, dict):
            by_duty.setdefault(str(row.get("duty") or ""), []).append(row)
    urls = {}
    platform_port = load_duty_routing(repository, ("platform_control",))[
        "platform_control"
    ]
    for duty in duties:
        if duty == "platform_control":
            urls[duty] = f"http://127.0.0.1:{platform_port}{platform_path}"
            continue
        duty_rows = by_duty.get(duty, ())
        tenant = next(
            (
                row
                for row in duty_rows
                if row.get("audience") == "tenant"
            ),
            None,
        )
        if tenant is None and duty == "demo":
            # The tracked, pre-projection entry predates the explicit audience
            # field; its single demo namespace is still unambiguous.
            tenant = next(iter(duty_rows), None)
        alias = str((tenant or {}).get("alias") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", alias):
            raise ReleaseError(f"generated entry has no valid tenant route for duty {duty}")
        urls[duty] = (
            f"http://127.0.0.1:{public_port}{tenant_prefix.rstrip('/')}/{alias}"
        )
    return urls


def frontend_hotfix_steps(
    repository: Path,
    args: argparse.Namespace,
    identity: Identity,
    *,
    entry_path: Path,
    duties: Sequence[str],
) -> list[Step]:
    entry = load_entry(repository, entry_path)
    base_urls = namespace_route_base_urls(repository, entry, duties)
    root = repository / args.report_root / identity.expected_sha
    common = {"DAILY_RUNTIME_SSH_HOST": args.ssh_host}
    steps = [
        Step(
            key="sync",
            target="daily.runtime.candidate.bundle_sync",
            variables={
                **common,
                "DAILY_CANDIDATE_SOURCE_REPOSITORY": str(repository),
                "DAILY_CANDIDATE_SOURCE_BRANCH": identity.branch,
                "DAILY_CANDIDATE_EXPECTED_SHA": identity.expected_sha,
                "DAILY_CANDIDATE_EXPECTED_OLD_SHA": identity.expected_old_sha,
                "DAILY_CANDIDATE_BUNDLE_SYNC_REPORT": str(root / "bundle-sync.json"),
            },
            environment={
                "CONFIRM_DAILY_CANDIDATE_BUNDLE_SYNC":
                    "SYNC_EXACT_DAILY_CANDIDATE_SHA_WITH_BUNDLE",
            },
        ),
        Step(
            key="frontend-build",
            target="daily.runtime.frontend.build",
            variables={
                **common,
                "DAILY_RUNTIME_FRONTEND_BUILD_SHA": identity.expected_sha,
                "DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT": str(root / "frontend-build.json"),
                "DAILY_RUNTIME_FRONTEND_BUILD_REPORT": str(root / "frontend-build.json"),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_FRONTEND_BUILD":
                    "BUILD_AND_DECLARE_DAILY_RUNTIME_FRONTEND_AT_DEPLOYED_HEAD",
            },
        ),
        Step(
            key="duty-refresh",
            target="daily.runtime.database.duty.refresh",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": " ".join(duties),
                "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST":
                    args.declaration_digest,
                "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
                "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST": args.entry_digest,
                "DAILY_RUNTIME_DATABASE_DUTY_REFRESH_REPORT": str(
                    root / "duty-refresh.json"
                ),
            },
            environment={
                "SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH":
                    "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION",
            },
        ),
    ]
    steps.extend(
        Step(
            key=f"align-{duty}",
            target="daily.runtime.source_revision.align",
            variables={
                **common,
                "DAILY_RUNTIME_SOURCE_REVISION_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DUTY": duty,
                "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                "DAILY_RUNTIME_SOURCE_REVISION_BASE_URL": base_urls[duty],
                "DAILY_RUNTIME_SOURCE_REVISION_REPORT": str(
                    root / f"source-revision-{duty}.json"
                ),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_SOURCE_REVISION_ALIGN":
                    "ALIGN_DAILY_RUNTIME_SOURCE_REVISION_WITH_DEPLOYED_HEAD",
            },
        )
        for duty in duties
    )
    steps.extend([
        Step(
            key="entry-verify",
            target="daily.runtime.entry.verify",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
                "DAILY_RUNTIME_ENTRY_VERIFY_REPORT": str(root / "entry-verify.json"),
            },
            environment={},
        ),
        Step(
            key="build-identity-record",
            target="daily.runtime.build_identity.record",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                "DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT_ROOT":
                    f"{BUILD_IDENTITY_RECEIPT_ROOT}/{DEPLOYMENT_ENVIRONMENT}",
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_BUILD_IDENTITY_RECORD":
                    "RECORD_EXACT_DAILY_RUNTIME_BUILD_IDENTITY",
            },
        ),
        Step(
            key="build-identity-verify",
            target="verify.daily.runtime.build_identity",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                "DAILY_RUNTIME_BUILD_IDENTITY_REPORT": str(
                    root / "build-identity-verification.json"
                ),
            },
            environment={},
        ),
    ])
    return steps


def plan_steps(
    repository: Path,
    args: argparse.Namespace,
    identity: Identity,
    *,
    published_face_logins: dict[str, str] | None = None,
) -> list[Step]:
    entry_path = resolve_entry_path(repository, args)
    entry = load_entry(repository, entry_path)
    duties = namespace_duties(entry)
    product_face_duties = [
        duty for duty in duties if duty != "platform_control"
    ]
    if identity.mode == "frontend_hotfix":
        return frontend_hotfix_steps(
            repository,
            args,
            identity,
            entry_path=entry_path,
            duties=duties,
        )
    duty_selection = " ".join(duties)
    base_urls = namespace_route_base_urls(repository, entry, duties)
    report_root = repository / args.report_root / identity.mode / identity.expected_sha
    bundle_report = report_root / "bundle-sync.json"
    version_report = report_root / "product-version.json"
    build_report = report_root / "frontend-build.json"
    refresh_report = report_root / "duty-refresh.json"
    upgrade_report = report_root / "duty-upgrade.json"
    entry_report = report_root / "entry-verify.json"
    identity_report = report_root / "build-identity-verification.json"
    common = {"DAILY_RUNTIME_SSH_HOST": args.ssh_host}

    if identity.mode == "main":
        sync = Step(
            key="sync",
            target="daily.runtime.main.bundle_sync",
            variables={
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_EXPECTED_OLD_SHA": identity.expected_old_sha,
                "DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA": identity.expected_candidate_sha,
                "DAILY_RUNTIME_SSH_HOST": args.ssh_host,
                "DAILY_RUNTIME_BUNDLE_SYNC_REPORT": str(bundle_report),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_BUNDLE_SYNC":
                    "SYNC_EXACT_DAILY_MAIN_SHA_WITH_BUNDLE",
            },
        )
    else:
        sync = Step(
            key="sync",
            target="daily.runtime.candidate.bundle_sync",
            variables={
                "DAILY_CANDIDATE_SOURCE_REPOSITORY": str(repository),
                "DAILY_CANDIDATE_SOURCE_BRANCH": identity.branch,
                "DAILY_CANDIDATE_EXPECTED_SHA": identity.expected_sha,
                "DAILY_CANDIDATE_EXPECTED_OLD_SHA": identity.expected_old_sha,
                "DAILY_RUNTIME_SSH_HOST": args.ssh_host,
                "DAILY_CANDIDATE_BUNDLE_SYNC_REPORT": str(bundle_report),
            },
            environment={
                "CONFIRM_DAILY_CANDIDATE_BUNDLE_SYNC":
                    "SYNC_EXACT_DAILY_CANDIDATE_SHA_WITH_BUNDLE",
            },
        )
    steps = [
        sync,
        Step(
            key="version-prepare",
            target="daily.runtime.product_version.prepare",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_PRODUCT_VERSION_BASE": identity.product_version,
                "DAILY_RUNTIME_PRODUCT_VERSION_REPORT": str(version_report),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION":
                    "PREPARE_NEXT_DAILY_RUNTIME_RC",
            },
        ),
        Step(
            key="frontend-build",
            target="daily.runtime.frontend.build",
            variables={
                **common,
                "DAILY_RUNTIME_FRONTEND_BUILD_SHA": identity.expected_sha,
                "DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT": str(build_report),
                "DAILY_RUNTIME_FRONTEND_BUILD_REPORT": str(build_report),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_FRONTEND_BUILD":
                    "BUILD_AND_DECLARE_DAILY_RUNTIME_FRONTEND_AT_DEPLOYED_HEAD",
            },
        ),
        Step(
            key="duty-refresh",
            target="daily.runtime.database.duty.refresh",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": duty_selection,
                "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST": args.declaration_digest,
                "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
                "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST": args.entry_digest,
                "DAILY_RUNTIME_DATABASE_DUTY_REFRESH_REPORT": str(refresh_report),
            },
            environment={
                "SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH":
                    "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION",
            },
        ),
        Step(
            key="duty-upgrade",
            target="daily.runtime.database.duty.upgrade",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": duty_selection,
                "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST": args.declaration_digest,
                "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
                "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST": args.entry_digest,
                "DAILY_RUNTIME_DATABASE_DUTY_UPGRADE_REPORT": str(upgrade_report),
            },
            environment={
                "SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE":
                    "UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES",
            },
        ),
        *[
            Step(
                key=(
                    "align-platform"
                    if duty == "platform_control"
                    else f"align-{duty}"
                ),
                target="daily.runtime.source_revision.align",
                variables={
                    **common,
                    "DAILY_RUNTIME_SOURCE_REVISION_SHA": identity.expected_sha,
                    "DAILY_RUNTIME_DUTY": duty,
                    "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                    "DAILY_RUNTIME_SOURCE_REVISION_BASE_URL": base_urls[duty],
                    "DAILY_RUNTIME_SOURCE_REVISION_REPORT": str(
                        report_root
                        / (
                            "source-revision-platform.json"
                            if duty == "platform_control"
                            else f"source-revision-{duty}.json"
                        )
                    ),
                },
                environment={
                    "CONFIRM_DAILY_RUNTIME_SOURCE_REVISION_ALIGN":
                        "ALIGN_DAILY_RUNTIME_SOURCE_REVISION_WITH_DEPLOYED_HEAD",
                },
            )
            for duty in duties
        ],
        *[
            Step(
                key=(
                    "published-face"
                    if duty == "demo"
                    else f"published-face-{duty}"
                ),
                target=PUBLISHED_FACE_TARGET,
                variables={
                    **common,
                    "DAILY_RUNTIME_PUBLISHED_FACE_EXPECTED_SHA":
                        identity.expected_sha,
                    "DAILY_RUNTIME_DUTY": duty,
                    "DAILY_RUNTIME_PUBLISHED_FACE_LOGIN":
                        (published_face_logins or {}).get(duty, ""),
                    # The orchestrator has already upgraded every selected
                    # duty with a captured recovery point.
                    PUBLISHED_FACE_UPGRADE_MODULES: "",
                    "DAILY_RUNTIME_PUBLISHED_FACE_REPORT": str(
                        report_root
                        / (
                            "published-face.json"
                            if duty == "demo"
                            else f"published-face-{duty}.json"
                        )
                    ),
                },
                environment={
                    "CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE":
                        "REFRESH_DAILY_RUNTIME_PUBLISHED_FACE_FROM_LOCKED_CONTRACT",
                    # The converged duty declaration owns its product keys.
                    # Clearing an operator-global value keeps one tenant's
                    # edition scope from being applied to every serving duty.
                    "DAILY_RUNTIME_PUBLISHED_FACE_PRODUCT_KEYS": "",
                },
            )
            for duty in product_face_duties
        ],
        Step(
            key="entry-verify",
            target="daily.runtime.entry.verify",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
                "DAILY_RUNTIME_ENTRY_VERIFY_REPORT": str(entry_report),
            },
            environment={},
        ),
        Step(
            key="build-identity-record",
            target="daily.runtime.build_identity.record",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                "DAILY_RUNTIME_BUILD_IDENTITY_RECEIPT_ROOT": (
                    f"{BUILD_IDENTITY_RECEIPT_ROOT}/{DEPLOYMENT_ENVIRONMENT}"
                ),
            },
            environment={
                "CONFIRM_DAILY_RUNTIME_BUILD_IDENTITY_RECORD":
                    "RECORD_EXACT_DAILY_RUNTIME_BUILD_IDENTITY",
            },
        ),
        Step(
            key="build-identity-verify",
            target="verify.daily.runtime.build_identity",
            variables={
                **common,
                "DAILY_RUNTIME_EXPECTED_SHA": identity.expected_sha,
                "DAILY_RUNTIME_DEPLOY_ENV": DEPLOYMENT_ENVIRONMENT,
                "DAILY_RUNTIME_BUILD_IDENTITY_REPORT": str(identity_report),
            },
            environment={},
        ),
    ]
    return steps


def derive_digests(
    repository: Path,
    args: argparse.Namespace,
    identity: Identity,
    *,
    entry_path: Path | None = None,
    duties: Sequence[str] | None = None,
    published_face_duties: Sequence[str] = (),
    resumed_revision: str = "",
) -> tuple[str, str, dict[str, str]]:
    """Derive the reviewed declaration and entry digests from the governed plan.

    The declaration digest is over the template merged with the remote managed
    instances, so it can never be computed by hand. Run the read-only duty plan
    first, read both digests from its report, and require any operator-supplied
    value to agree. This also validates the declaration/entry/identity before
    any remote mutation happens. The duty plan asserts the *current* remote
    HEAD against ``--expected-sha``, so the read-only probe must pin the
    deployed old SHA here: the bundle sync that advances the remote tree to the
    target SHA is the first mutation and runs only after these digests exist.
    """
    plan_report = repository / DUTY_PLAN_REPORT
    command = [
        "make",
        "--no-print-directory",
        "daily.runtime.database.duty.plan",
    ]
    isolated_names = {
        "MAKEFLAGS",
        "MFLAGS",
        "MAKELEVEL",
        "MAKEOVERRIDES",
        "GNUMAKEFLAGS",
        *FROZEN_RECURSIVE_MAKE_VARIABLES,
    }
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in isolated_names
    }
    plan_sha = resumed_revision or (
        identity.expected_candidate_sha
        if identity.mode == "main" and identity.expected_candidate_sha
        else identity.expected_old_sha
    )
    resolved_entry = entry_path or resolve_entry_path(repository, args)
    resolved_duties = list(duties or namespace_duties(
        load_entry(repository, resolved_entry)
    ))
    environment.update({
        "DAILY_RUNTIME_SSH_HOST": args.ssh_host,
        "DAILY_RUNTIME_EXPECTED_SHA": plan_sha,
        "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": " ".join(resolved_duties),
        "DAILY_RUNTIME_DATABASE_DUTY_PUBLISHED_FACE_SELECTION": " ".join(published_face_duties),
        "DAILY_RUNTIME_ENTRY_DECLARATION": str(resolved_entry),
        "DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT": str(plan_report),
    })
    if args.entry_digest:
        environment["DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST"] = args.entry_digest
    result = subprocess.run(
        command,
        cwd=repository,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        output = (result.stdout + "\n" + result.stderr).strip()
        raise ReleaseError(
            "governed duty plan failed; cannot derive digests: " + output[-1200:]
        )
    try:
        payload = json.loads(plan_report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"duty plan report is unreadable: {exc}") from exc
    declaration_digest = str(payload.get("declaration_digest") or "")
    entry_digest = str(payload.get("entry_digest") or "")
    if not FULL_DIGEST.fullmatch(declaration_digest) or not FULL_DIGEST.fullmatch(entry_digest):
        raise ReleaseError("duty plan report lacks valid declaration/entry digests")
    plan = payload.get("plan") or {}
    if (
        payload.get("schema") != "daily.runtime.database_duty.v1"
        or payload.get("phase") != "plan"
        or payload.get("status") != "PASS"
        or payload.get("applied") is not False
        or payload.get("writes") is not False
        or payload.get("remote_head") != plan_sha
        or set(plan.get("selected") or ()) != set(resolved_duties)
    ):
        raise ReleaseError("the governed duty plan is not bound to the requested revision and duties")
    logins = plan.get("published_face_principals") or {}
    if (
        not isinstance(logins, dict)
        or set(logins) != set(published_face_duties)
        or any(not isinstance(value, str) or not value.strip() for value in logins.values())
    ):
        raise ReleaseError("the governed duty plan did not verify all declared published-face identities")
    return declaration_digest, entry_digest, logins


def resume_steps(steps: Sequence[Step], resume_from: str) -> list[Step]:
    """Skip every step before the named key; a miss is a fail-closed refusal."""
    keys = [step.key for step in steps]
    if resume_from not in keys:
        raise ReleaseError(f"resume-from {resume_from!r} is not a release step: {keys}")
    return [step for step in steps if keys.index(step.key) >= keys.index(resume_from)]


def resume_revision(identity: Identity, completed: Sequence[Step]) -> tuple[str, dict[str, str]]:
    """Verify the revision and build chain before omitting completed release work."""
    prepared_version = identity.product_version
    build_facts = {}
    completed_faces = {}
    for step in completed:
        if step.key == "sync":
            variable = (
                "DAILY_RUNTIME_BUNDLE_SYNC_REPORT" if identity.mode == "main"
                else "DAILY_CANDIDATE_BUNDLE_SYNC_REPORT"
            )
            expected = {
                "source_sha": identity.expected_sha,
                "old_sha": identity.expected_old_sha,
            }
        elif step.key == "version-prepare":
            variable = "DAILY_RUNTIME_PRODUCT_VERSION_REPORT"
            expected = {
                "schema": "daily.runtime.product_version.v1",
                "expected_sha": identity.expected_sha,
            }
        elif step.key == "frontend-build":
            variable = "DAILY_RUNTIME_FRONTEND_BUILD_REPORT"
            expected = {
                "expected_sha": identity.expected_sha,
                "head": identity.expected_sha,
                "deployment_environment": DEPLOYMENT_ENVIRONMENT,
                "rolled_back": False,
            }
        elif step.key in ("duty-refresh", "duty-upgrade"):
            phase = step.key.removeprefix("duty-")
            variable = f"DAILY_RUNTIME_DATABASE_DUTY_{phase.upper()}_REPORT"
            expected = {
                "expected_sha": identity.expected_sha,
                "remote_head": identity.expected_sha,
                "phase": phase,
                "applied": True,
            }
        elif step.key.startswith("align-"):
            variable = "DAILY_RUNTIME_SOURCE_REVISION_REPORT"
            expected = {
                "expected_sha": identity.expected_sha,
                "head": identity.expected_sha,
                "duty": step.variables["DAILY_RUNTIME_DUTY"],
            }
        elif step.target == PUBLISHED_FACE_TARGET:
            variable = "DAILY_RUNTIME_PUBLISHED_FACE_REPORT"
            expected = {"expected_sha": identity.expected_sha, "guard_status": "PASS"}
        else:
            continue
        try:
            receipt = json.loads(Path(step.variables[variable]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReleaseError(f"resume requires the existing {step.key} receipt") from exc
        if not isinstance(receipt, dict) or any(
            receipt.get(key) != value for key, value in {"status": "PASS", **expected}.items()
        ):
            raise ReleaseError(f"resume cannot prove {step.key} for this release")
        if step.key == "version-prepare":
            rc = prepared_version.partition("-rc.")[2]
            number = receipt.get("rc_number")
            if (step.variables["DAILY_RUNTIME_PRODUCT_VERSION_BASE"] != prepared_version
                    or receipt.get("product_version") != prepared_version
                    or (rc and (type(number) is not int or str(number) != rc))
                    or (not rc and number is not None)):
                raise ReleaseError("resume requires the exact source version for this release")
        elif step.key.startswith("align-"):
            served = receipt.get("served")
            if (not isinstance(served, dict)
                    or served.get("source_revision") != identity.expected_sha
                    or served.get("git_sha") != identity.expected_sha
                    or served.get("product_version") != prepared_version
                    or served.get("environment") != DEPLOYMENT_ENVIRONMENT
                    or receipt.get("rolled_back") is not False):
                raise ReleaseError(f"resume cannot prove served version for {step.key}")
        elif step.key == "frontend-build":
            info = receipt.get("build_info")
            fingerprint = receipt.get("fingerprint")
            entry_asset = receipt.get("entry_asset")
            if (
                not isinstance(info, dict)
                or info.get("schema") != "frontend.build_info.v1"
                or info.get("sha") != identity.expected_sha
                or info.get("environment") != DEPLOYMENT_ENVIRONMENT
                or not isinstance(info.get("version"), str)
                or not info["version"].strip()
                or info["version"] != prepared_version
                or receipt.get("served_build_info") != info
                or not isinstance(fingerprint, str)
                or not FULL_DIGEST.fullmatch(fingerprint)
                or not isinstance(entry_asset, str)
                or not entry_asset.strip()
                or receipt.get("served_entry_asset") != entry_asset
            ):
                raise ReleaseError("resume cannot prove the published frontend build for this release")
            build_facts = {
                "FRONTEND_BUILD_SHA256": fingerprint,
                "SC_PRODUCT_VERSION": info["version"],
                "SC_SOURCE_REVISION": identity.expected_sha,
            }
        elif step.key in ("duty-refresh", "duty-upgrade"):
            duties = set(step.variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"].split())
            observations = (receipt.get("observation") or {}).get("duties", [])
            refreshed = {
                row.get("duty") for row in observations
                if (row.get("runtime_identity") or {}).get("declared") == build_facts
            }
            if (not build_facts or set((receipt.get("plan") or {}).get("selected") or ()) != duties
                    or len(observations) != len(duties) or refreshed != duties):
                raise ReleaseError("resume cannot prove that every refreshed duty used the release build")
        if step.target == PUBLISHED_FACE_TARGET:
            duty = step.variables["DAILY_RUNTIME_DUTY"]
            binding = receipt.get("database_binding")
            login = receipt.get("login")
            if (
                not isinstance(binding, dict)
                or binding.get("duty") != duty
                or not isinstance(login, str)
                or not login.strip()
            ):
                raise ReleaseError(f"resume cannot prove the duty identity for {step.key}")
            completed_faces[duty] = login
        if step.key == "duty-upgrade":
            duties = set(step.variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"].split())
            verified = {
                row.get("duty") for row in (receipt.get("observation") or {}).get("duties", [])
                if (row.get("recovery_point") or {}).get("verified") is True
                and (row.get("upgrade") or {}).get("returncode") == 0
            }
            if set((receipt.get("plan") or {}).get("selected") or ()) != duties or verified != duties:
                raise ReleaseError("resume lacks verified upgrade and recovery receipts for all release duties")
    return (identity.expected_sha if completed else ""), completed_faces

Runner = Callable[[Sequence[str], Path, dict[str, str]], tuple[int, str, str]]


def subprocess_runner(
    command: Sequence[str], cwd: Path, environment: dict[str, str]
) -> tuple[int, str, str]:
    result = subprocess.run(
        list(command),
        cwd=cwd,
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def execute(
    repository: Path,
    steps: Sequence[Step],
    *,
    runner: Runner = subprocess_runner,
    report: Path | None = None,
) -> dict:
    records = []
    status = "PASS"
    for step in steps:
        started = time.monotonic()
        environment = {**os.environ, **step.environment}
        for variable in FROZEN_RECURSIVE_MAKE_VARIABLES:
            environment.pop(variable, None)
        code, stdout, stderr = runner(step.command(), repository, environment)
        record = {
            "key": step.key,
            "target": step.target,
            "status": "PASS" if code == 0 else "FAIL",
            "returncode": code,
            "duration_seconds": round(time.monotonic() - started, 3),
            "output_tail": (stdout + "\n" + stderr).strip()[-3000:],
        }
        records.append(record)
        if code:
            status = "FAIL"
            break
    payload = {
        "schema": "daily_runtime_release_orchestration.v1",
        "status": status,
        "steps": records,
    }
    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument(
        "--mode",
        choices=["main", "candidate", "frontend_hotfix"],
        required=True,
    )
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--expected-old-sha", required=True)
    parser.add_argument("--expected-candidate-sha", default="")
    parser.add_argument("--source-branch", default="")
    parser.add_argument("--ssh-host", default="sc-root")
    parser.add_argument("--declaration-digest", default="")
    parser.add_argument("--entry-digest", default="")
    parser.add_argument("--entry-declaration", default="")
    parser.add_argument("--namespace-route-report", default="")
    parser.add_argument("--published-face-login", default="", help="optional assertion of already declared duty identities")
    parser.add_argument("--report-root", default=DEFAULT_REPORT_ROOT)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--resume-from", default="")
    args = parser.parse_args(argv)
    repository = args.repo_root.resolve()
    try:
        identity = validate_identity(repository, args, require_workspace=not args.plan)
        entry_path = resolve_entry_path(repository, args)
        route_digest = load_namespace_route_digest(repository, args, entry_path)
        if route_digest:
            if args.entry_digest and args.entry_digest != route_digest:
                raise ReleaseError("operator entry digest disagrees with the namespace route report")
            args.entry_digest = route_digest
        steps = plan_steps(repository, args, identity)
        pending = resume_steps(steps, args.resume_from) if args.resume_from else steps
        resumed_revision, completed_faces = resume_revision(
            identity, steps[:len(steps) - len(pending)]
        )
        face_duties = [
            step.variables["DAILY_RUNTIME_DUTY"]
            for step in steps if step.target == PUBLISHED_FACE_TARGET
        ]
        duties = namespace_duties(load_entry(repository, entry_path))
        declaration_digest, entry_digest, face_logins = derive_digests(
            repository,
            args,
            identity,
            entry_path=entry_path,
            duties=duties,
            published_face_duties=face_duties,
            resumed_revision=resumed_revision,
        )
        if args.declaration_digest and args.declaration_digest != declaration_digest:
            raise ReleaseError("operator declaration digest disagrees with the governed plan")
        if args.entry_digest and args.entry_digest != entry_digest:
            raise ReleaseError("operator entry digest disagrees with the governed plan")
        if any(face_logins.get(duty) != login for duty, login in completed_faces.items()):
            raise ReleaseError("resume published-face receipts disagree with the verified duty principals")
        if args.published_face_login and any(
            login != args.published_face_login for login in face_logins.values()
        ):
            raise ReleaseError("operator published-face login disagrees with a verified duty principal")
        args.declaration_digest = declaration_digest
        args.entry_digest = entry_digest
        steps = plan_steps(repository, args, identity, published_face_logins=face_logins)
        if args.resume_from:
            steps = resume_steps(steps, args.resume_from)
    except ReleaseError as exc:
        print(f"[daily.runtime.release] BLOCKED {exc}")
        return 2
    if args.plan:
        print(json.dumps([
            {"key": step.key, "target": step.target, "variables": step.variables}
            for step in steps
        ], indent=2, sort_keys=True))
        return 0
    confirmation = (
        FRONTEND_HOTFIX_CONFIRMATION
        if identity.mode == "frontend_hotfix"
        else CONFIRMATION
    )
    confirmation_variable = (
        "CONFIRM_DAILY_RUNTIME_FRONTEND_HOTFIX"
        if identity.mode == "frontend_hotfix"
        else "CONFIRM_DAILY_RUNTIME_RELEASE"
    )
    if os.environ.get(confirmation_variable) != confirmation:
        print(
            f"[daily.runtime.release] BLOCKED "
            f"{confirmation_variable}={confirmation} confirmation is required"
        )
        return 2
    if identity.mode == "frontend_hotfix":
        default_report = (
            repository
            / args.report_root
            / identity.expected_sha
            / "hotfix.json"
        )
    else:
        default_report = (
            repository
            / args.report_root
            / identity.mode
            / identity.expected_sha
            / "release.json"
        )
    report = args.report or default_report
    payload = execute(repository, steps, report=report)
    print(json.dumps({
        "status": payload["status"],
        "report": str(report),
        "mode": identity.mode,
        "product_frontend_paths": list(identity.frontend_hotfix_paths),
    }, sort_keys=True))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
