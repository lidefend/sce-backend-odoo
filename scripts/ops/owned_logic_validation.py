#!/usr/bin/env python3
"""Load the single repository-owned logic validation baseline."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "config/ci/owned_logic_validation_baseline_v1.json"
RESPONSIBILITY_PATH = ROOT / "config/ci/owned_logic_responsibility_v1.json"
SCHEMA = "owned-logic-validation-baseline/v1"
TARGET = re.compile(r"^verify\.[A-Za-z0-9_.-]+$")
CHANNELS = ("backend", "frontend", "tooling")
RESPONSIBILITY_SELECTORS = {
    "backend_impact_plan",
    "ci_risk_classifier",
    "contract_mechanism_impact",
    "owned_logic_channel",
}
OWNERSHIP_FLAGS = {"backend_runtime", "frontend_runtime", "control_plane"}
EXPECTED_CATEGORIES = {
    "contract_producer",
    "industry_business_model",
    "acl_record_rule",
    "business_workflow",
    "configuration_fact",
    "native_model_field",
    "frontend_component",
    "shared_contract_runtime",
    "ci_release_tooling",
}


class BaselineError(ValueError):
    pass


def load_baseline(path: Path = DEFAULT_PATH) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA or not payload.get("id"):
        raise BaselineError("owned-logic validation baseline identity is invalid")
    channels = payload.get("channels")
    if not isinstance(channels, dict) or set(channels) != set(CHANNELS):
        raise BaselineError("owned-logic validation channels must be closed")
    seen: set[str] = set()
    for channel in CHANNELS:
        targets = channels[channel]
        if not isinstance(targets, list) or not targets:
            raise BaselineError(f"owned-logic channel has no targets: {channel}")
        for target in targets:
            if not isinstance(target, str) or not TARGET.fullmatch(target):
                raise BaselineError(f"invalid owned-logic target: {target!r}")
            if target in seen:
                raise BaselineError(f"duplicate owned-logic target: {target}")
            seen.add(target)
    contracts = payload.get("target_contracts")
    if not isinstance(contracts, dict) or set(contracts) != seen:
        raise BaselineError("owned-logic target contracts must match the target set")
    for target, contract in contracts.items():
        if (
            not isinstance(contract, dict)
            or contract.get("kind") not in {"unit", "contract", "static", "runtime"}
            or not isinstance(contract.get("assertion"), str)
            or not contract["assertion"].strip()
        ):
            raise BaselineError(f"invalid owned-logic target contract: {target}")
    return payload


def baseline_targets(channel: str | None = None, *, path: Path = DEFAULT_PATH) -> list[str]:
    payload = load_baseline(path)
    if channel is None:
        channels = CHANNELS
    elif channel in CHANNELS:
        channels = (channel,)
    else:
        raise BaselineError(f"unsupported owned-logic channel: {channel}")
    return sorted({
        target
        for name in channels
        for target in payload["channels"][name]
    })


def offline_targets(
    channel: str,
    *,
    payload: dict | None = None,
    path: Path = DEFAULT_PATH,
) -> list[str]:
    """Return the targets executed by the non-ORM owned-logic plan."""
    if channel not in CHANNELS:
        raise BaselineError(f"unsupported owned-logic channel: {channel}")
    payload = payload if payload is not None else load_baseline(path)
    targets = payload.get("channels", {}).get(channel)
    contracts = payload.get("target_contracts", {})
    if not isinstance(targets, list) or not isinstance(contracts, dict):
        raise BaselineError("owned-logic baseline is not validated")
    return sorted({
        target
        for target in targets
        if contracts.get(target, {}).get("kind") != "runtime"
    })


def load_responsibility_matrix(
    path: Path = RESPONSIBILITY_PATH,
    *,
    baseline_path: Path = DEFAULT_PATH,
) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "owned-logic-responsibility/v1":
        raise BaselineError("owned-logic responsibility schema is invalid")
    categories = payload.get("categories")
    if not isinstance(categories, dict) or set(categories) != EXPECTED_CATEGORIES:
        raise BaselineError("owned-logic responsibility categories are missing")
    selector_contracts = payload.get("impact_selector_contracts")
    if not isinstance(selector_contracts, dict) or set(selector_contracts) != RESPONSIBILITY_SELECTORS:
        raise BaselineError("responsibility impact selector contracts must be closed")
    for selector, contract in selector_contracts.items():
        if not isinstance(contract, dict):
            raise BaselineError(f"invalid responsibility selector contract: {selector}")
        entrypoint = contract.get("entrypoint")
        if (
            not isinstance(entrypoint, str)
            or Path(entrypoint).is_absolute()
            or ".." in Path(entrypoint).parts
            or not (ROOT / entrypoint).is_file()
        ):
            raise BaselineError(f"missing responsibility selector entrypoint: {selector}")
        target = contract.get("assertion_target")
        if not isinstance(target, str) or not TARGET.fullmatch(target):
            raise BaselineError(f"invalid responsibility selector assertion target: {selector}")
        flags = contract.get("ownership_flags")
        if (
            not isinstance(flags, list)
            or not flags
            or any(flag not in OWNERSHIP_FLAGS for flag in flags)
        ):
            raise BaselineError(f"invalid responsibility selector ownership flags: {selector}")
    targets = set(baseline_targets(path=baseline_path))
    categories_by_selector = {selector: [] for selector in selector_contracts}
    for name, category in categories.items():
        if not isinstance(category, dict):
            raise BaselineError(f"invalid owned-logic responsibility category: {name}")
        selected = category.get("owned_targets")
        if not isinstance(selected, list) or any(target not in targets for target in selected):
            raise BaselineError(f"unknown owned-logic responsibility target: {name}")
        if not category.get("impact_selector"):
            raise BaselineError(f"responsibility category has no impact selector: {name}")
        if category["impact_selector"] not in RESPONSIBILITY_SELECTORS:
            raise BaselineError(f"unknown responsibility selector: {name}")
        flags = category.get("ownership_flags")
        if (
            not isinstance(flags, list)
            or not flags
            or any(flag not in OWNERSHIP_FLAGS for flag in flags)
        ):
            raise BaselineError(f"invalid responsibility ownership flags: {name}")
        selector_flags = set(
            selector_contracts[category["impact_selector"]]["ownership_flags"]
        )
        if not selector_flags.intersection(flags):
            raise BaselineError(f"responsibility selector cannot reach ownership scope: {name}")
        entrypoints = category.get("execution_entrypoints")
        if not isinstance(entrypoints, list) or not entrypoints:
            raise BaselineError(f"responsibility category has no execution entrypoint: {name}")
        for relative in entrypoints:
            if (
                not isinstance(relative, str)
                or Path(relative).is_absolute()
                or ".." in Path(relative).parts
                or not (ROOT / relative).is_file()
            ):
                raise BaselineError(f"missing responsibility execution entrypoint: {relative}")
        routing = category.get("routing_fixture")
        if not isinstance(routing, dict):
            raise BaselineError(f"responsibility routing fixture is missing: {name}")
        fixture_path = routing.get("path")
        if (
            not isinstance(fixture_path, str)
            or Path(fixture_path).is_absolute()
            or ".." in Path(fixture_path).parts
            or not (ROOT / fixture_path).is_file()
            or (ROOT / fixture_path).is_symlink()
        ):
            raise BaselineError(f"responsibility routing fixture path is invalid: {name}")
        fixture_flags = routing.get("ownership_flags")
        if (
            not isinstance(fixture_flags, list)
            or not fixture_flags
            or any(flag not in OWNERSHIP_FLAGS for flag in fixture_flags)
            or not set(fixture_flags).issubset(flags)
        ):
            raise BaselineError(
                f"responsibility routing fixture flags are invalid: {name}"
            )
        obligation_target = category.get("obligation_target")
        if (
            not isinstance(obligation_target, str)
            or not TARGET.fullmatch(obligation_target)
        ):
            raise BaselineError(
                f"responsibility obligation target is invalid: {name}"
            )
        if not selected and not category.get("additional_obligation"):
            raise BaselineError(f"responsibility category has no executable obligation: {name}")
        categories_by_selector[category["impact_selector"]].append(name)
    for selector, names in categories_by_selector.items():
        if not names:
            raise BaselineError(f"responsibility selector has no owning categories: {selector}")
    covered_flags = {
        flag
        for category in categories.values()
        for flag in category["ownership_flags"]
    }
    if covered_flags != OWNERSHIP_FLAGS:
        raise BaselineError(
            "responsibility matrix does not cover every runtime ownership scope: "
            + ", ".join(sorted(OWNERSHIP_FLAGS - covered_flags))
        )
    return payload


def validate_make_targets(payload: dict, *, root: Path = ROOT) -> None:
    for target, contract in payload["target_contracts"].items():
        if contract["kind"] == "runtime":
            pass
        result = subprocess.run(
            ["make", "-n", "--no-print-directory", target],
            cwd=root,
            text=True,
            capture_output=True,
        )
        if result.returncode:
            raise BaselineError(f"owned-logic target has no Make recipe: {target}")
        if not (result.stdout.strip() or result.stderr.strip()):
            raise BaselineError(f"owned-logic target produced no recipe assertion: {target}")


def validate_responsibility_execution(payload: dict, *, root: Path = ROOT) -> None:
    """Bind responsibility declarations to ownership facts and executable checks."""
    try:
        from scripts.ci import ci_path_ownership
    except ImportError:
        from ci import ci_path_ownership
    registry = ci_path_ownership.load_registry(root / "config/ci/path_ownership_v1.json")
    by_flag = {
        flag: {
            category.id
            for category in registry.values()
            if getattr(category, flag)
        }
        for flag in OWNERSHIP_FLAGS
    }
    if any(not ids for ids in by_flag.values()):
        raise BaselineError("path ownership registry has an empty runtime scope")
    for selector, contract in payload["impact_selector_contracts"].items():
        for flag in contract["ownership_flags"]:
            if not by_flag[flag]:
                raise BaselineError(f"{selector}: no path ownership category for {flag}")
        result = subprocess.run(
            ["make", "-n", "--no-print-directory", contract["assertion_target"]],
            cwd=root,
            text=True,
            capture_output=True,
        )
        if result.returncode or not (result.stdout.strip() or result.stderr.strip()):
            raise BaselineError(
                f"responsibility selector has no assertion recipe: {selector}"
            )
    for name, category in payload["categories"].items():
        routing = category["routing_fixture"]
        path = routing["path"]
        ownership = ci_path_ownership.classify_paths([path])
        if ownership.invalid_paths or ownership.unknown_paths:
            raise BaselineError(
                f"responsibility routing fixture is not mapped: {name}:{path}"
            )
        actual_flags = {
            flag
            for flag, changed in (
                ("backend_runtime", ownership.backend_runtime_changed),
                ("frontend_runtime", ownership.frontend_runtime_changed),
                ("control_plane", ownership.control_plane_changed),
            )
            if changed
        }
        expected_flags = set(routing["ownership_flags"])
        if actual_flags != expected_flags:
            raise BaselineError(
                f"responsibility routing fixture flags drifted: {name}: "
                f"{sorted(actual_flags)} != {sorted(expected_flags)}"
            )
        selector_flags = set(
            payload["impact_selector_contracts"][category["impact_selector"]][
                "ownership_flags"
            ]
        )
        if not selector_flags.intersection(actual_flags):
            raise BaselineError(
                f"responsibility routing fixture cannot reach selector: {name}"
            )
        result = subprocess.run(
            ["make", "-n", "--no-print-directory", category["obligation_target"]],
            cwd=root,
            text=True,
            capture_output=True,
        )
        if result.returncode or not (result.stdout.strip() or result.stderr.strip()):
            raise BaselineError(
                f"responsibility obligation target has no recipe: {name}"
            )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=CHANNELS)
    parser.add_argument("--github-output")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    targets = baseline_targets(args.channel)
    payload = load_baseline()
    result = {
        "schema_version": payload["schema_version"],
        "baseline_id": payload["id"],
        "channel": args.channel or "all",
        "targets": targets,
    }
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.github_output:
        flat = json.dumps(targets, separators=(",", ":"))
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"owned_logic_targets_json={flat}\n")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
