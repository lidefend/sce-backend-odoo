#!/usr/bin/env python3
"""Mandatory execution-pitfall reading and evidence-bound incident recording."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path


SCHEMA = "sce.agent.execution_pitfalls.v1"
SOURCE = ".agent/EXECUTION_PITFALLS.md"
RECEIPT_ROOT = ".runtime/agent-pitfalls"
ENTRY_RE = re.compile(
    r"^### (?P<id>PIT-\d{3}) — (?P<title>\S.*)$",
    re.MULTILINE,
)
REQUIRED_LABELS = ("现象", "根因", "必须", "验证", "来源")
SAFE_FIELD = re.compile(r"^[^\x00]+$")


class PitfallError(ValueError):
    pass


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise PitfallError(
            f"git {args[0]} failed: {result.stderr.strip()}"
        )
    return result.stdout.rstrip("\n")


def source_path(root: Path) -> Path:
    path = root / SOURCE
    if not path.is_file() or path.is_symlink():
        raise PitfallError(f"execution pitfall source is missing: {SOURCE}")
    return path


def source_digest(root: Path) -> str:
    return hashlib.sha256(source_path(root).read_bytes()).hexdigest()


def branch_key(branch: str) -> str:
    return hashlib.sha256(branch.encode("utf-8")).hexdigest()[:20]


def receipt_path(root: Path, branch: str) -> Path:
    return root / RECEIPT_ROOT / f"{branch_key(branch)}.json"


def parse_entries(text: str) -> list[dict[str, str]]:
    if f"- Schema: `{SCHEMA}`" not in text:
        raise PitfallError(f"execution pitfall schema must be {SCHEMA}")
    if "make agent.pitfalls.read" not in text:
        raise PitfallError("execution pitfalls must name the reading entry")
    matches = list(ENTRY_RE.finditer(text))
    if not matches:
        raise PitfallError("execution pitfalls require at least one PIT entry")
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, match in enumerate(matches):
        entry_id = match.group("id")
        if entry_id in seen:
            raise PitfallError(f"duplicate execution pitfall id: {entry_id}")
        seen.add(entry_id)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[match.end():end]
        for label in REQUIRED_LABELS:
            if not re.search(rf"^- {re.escape(label)}：\S", block, re.MULTILINE):
                raise PitfallError(
                    f"{entry_id} requires a non-empty '{label}' field"
                )
        entries.append({
            "id": entry_id,
            "title": match.group("title").strip(),
            "block": block,
        })
    return entries


def validate_source_references(
    root: Path,
    entries: list[dict[str, str]],
) -> None:
    for entry in entries:
        source_line = re.search(
            r"^- 来源：(.+)$",
            entry["block"],
            re.MULTILINE,
        )
        if source_line is None:
            raise PitfallError(f"{entry['id']} requires a source reference")
        for relative in re.findall(r"`([^`]+)`", source_line.group(1)):
            if not re.search(
                r"\.(?:md|py|json|ya?ml|csv|xml)$|/",
                relative,
            ):
                continue
            path = root / relative
            if not path.exists() or path.is_symlink():
                raise PitfallError(
                    f"{entry['id']} source does not exist: {relative}"
                )


def validate_document(root: Path) -> tuple[str, list[dict[str, str]]]:
    text = source_path(root).read_text(encoding="utf-8")
    entries = parse_entries(text)
    validate_source_references(root, entries)
    return text, entries


def write_receipt(root: Path, branch: str, *, action: str) -> dict:
    text, entries = validate_document(root)
    head = git(root, "rev-parse", "HEAD")
    payload = {
        "schema": SCHEMA,
        "source": SOURCE,
        "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "entry_count": len(entries),
        "last_entry": entries[-1]["id"],
        "branch": branch,
        "head": head,
        "read_at_unix": round(time.time(), 6),
        "action": action,
        "authority": "executor acknowledgement; not a CI or delivery receipt",
    }
    path = receipt_path(root, branch)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    os.replace(temporary, path)
    return payload


def require_acknowledged(root: Path) -> dict:
    branch = git(root, "branch", "--show-current")
    if not branch:
        raise PitfallError("execution pitfalls require a named branch")
    path = receipt_path(root, branch)
    if not path.is_file() or path.is_symlink():
        raise PitfallError(
            "EXECUTION_PITFALLS_NOT_READ: run make agent.pitfalls.read "
            "before modifying code"
        )
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PitfallError(f"unreadable execution pitfall receipt: {exc}") from exc
    if receipt.get("schema") != SCHEMA or receipt.get("branch") != branch:
        raise PitfallError(
            "EXECUTION_PITFALLS_RECEIPT_IDENTITY_INVALID: "
            "run make agent.pitfalls.read"
        )
    current_digest = source_digest(root)
    if receipt.get("source_sha256") != current_digest:
        raise PitfallError(
            "EXECUTION_PITFALLS_CHANGED: the list changed after the last read; "
            "run make agent.pitfalls.read"
        )
    receipt_head = str(receipt.get("head") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", receipt_head):
        raise PitfallError(
            "EXECUTION_PITFALLS_RECEIPT_HEAD_INVALID: "
            "run make agent.pitfalls.read"
        )
    if subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor",
         receipt_head, "HEAD"],
        capture_output=True,
    ).returncode:
        raise PitfallError(
            "EXECUTION_PITFALLS_RECEIPT_STALE: receipt head is not in the "
            "current history; run make agent.pitfalls.read"
        )
    return receipt


def _required_argument(name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text or not SAFE_FIELD.fullmatch(text):
        raise PitfallError(f"{name} is required")
    return text


def record_entry(
    root: Path,
    *,
    title: str,
    symptom: str,
    root_cause: str,
    rule: str,
    verification: str,
    source: str,
) -> dict:
    require_acknowledged(root)
    text, entries = validate_document(root)
    values = {
        "title": _required_argument("title", title),
        "symptom": _required_argument("symptom", symptom),
        "root_cause": _required_argument("root_cause", root_cause),
        "rule": _required_argument("rule", rule),
        "verification": _required_argument("verification", verification),
        "source": _required_argument("source", source),
    }
    if values["root_cause"].lower().startswith("pending"):
        raise PitfallError("root_cause cannot be a pending placeholder")
    next_number = max(int(entry["id"].split("-")[1]) for entry in entries) + 1
    entry_id = f"PIT-{next_number:03d}"
    section = (
        f"\n### {entry_id} — {values['title']}\n"
        f"\n- 现象：{values['symptom']}\n"
        f"- 根因：{values['root_cause']}\n"
        f"- 必须：{values['rule']}\n"
        f"- 验证：{values['verification']}\n"
        f"- 来源：{values['source']}\n"
    )
    updated = text.rstrip() + "\n" + section
    path = source_path(root)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(updated, encoding="utf-8")
    os.replace(temporary, path)
    validate_source_references(root, parse_entries(updated))
    receipt = write_receipt(
        root,
        git(root, "branch", "--show-current"),
        action=f"record:{entry_id}",
    )
    return {
        "status": "recorded",
        "entry_id": entry_id,
        "source": SOURCE,
        "source_sha256": receipt["source_sha256"],
        "receipt": str(receipt_path(root, receipt["branch"]).relative_to(root)),
    }


def existing_entry(root: Path, entry_id: str) -> dict:
    require_acknowledged(root)
    normalized = str(entry_id or "").strip()
    if not re.fullmatch(r"PIT-\d{3}", normalized):
        raise PitfallError("pitfall_id must use PIT-NNN form")
    _, entries = validate_document(root)
    for entry in entries:
        if entry["id"] == normalized:
            return {
                "status": "referenced",
                "entry_id": normalized,
                "title": entry["title"],
            }
    raise PitfallError(f"unknown execution pitfall: {normalized}")


def ensure_failure_recorded(
    root: Path,
    *,
    check: str,
    pitfall_id: str,
    title: str,
    symptom: str,
    root_cause: str,
    rule: str,
    verification: str,
    source: str,
) -> dict:
    if str(pitfall_id or "").strip():
        result = existing_entry(root, pitfall_id)
    else:
        result = record_entry(
            root,
            title=title,
            symptom=symptom,
            root_cause=root_cause,
            rule=rule,
            verification=verification,
            source=source,
        )
    result["check"] = str(check or "").strip()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("read")
    subparsers.add_parser("guard")
    record = subparsers.add_parser("record")
    record.add_argument("--title", required=True)
    record.add_argument("--symptom", required=True)
    record.add_argument("--root-cause", required=True)
    record.add_argument("--rule", required=True)
    record.add_argument("--verification", required=True)
    record.add_argument("--source", required=True)
    reference = subparsers.add_parser("reference")
    reference.add_argument("--id", required=True)
    ensure = subparsers.add_parser("ensure-failure")
    ensure.add_argument("--check", required=True)
    ensure.add_argument("--pitfall-id", default="")
    ensure.add_argument("--title", default="")
    ensure.add_argument("--symptom", default="")
    ensure.add_argument("--root-cause", default="")
    ensure.add_argument("--rule", default="")
    ensure.add_argument("--verification", default="")
    ensure.add_argument("--source", default="")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.command == "read":
            text, entries = validate_document(root)
            receipt = write_receipt(
                root,
                git(root, "branch", "--show-current"),
                action="read",
            )
            print(text)
            print(
                json.dumps(
                    {
                        "status": "read",
                        "entry_count": len(entries),
                        "source_sha256": receipt["source_sha256"],
                        "receipt": str(
                            receipt_path(root, receipt["branch"]).relative_to(root)
                        ),
                    },
                    ensure_ascii=False,
                )
            )
        elif args.command == "guard":
            receipt = require_acknowledged(root)
            print(
                json.dumps(
                    {
                        "status": "acknowledged",
                        "source_sha256": receipt["source_sha256"],
                        "entry_count": receipt["entry_count"],
                        "last_entry": receipt["last_entry"],
                    },
                    ensure_ascii=False,
                )
            )
        elif args.command == "record":
            print(
                json.dumps(
                    record_entry(
                        root,
                        title=args.title,
                        symptom=args.symptom,
                        root_cause=args.root_cause,
                        rule=args.rule,
                        verification=args.verification,
                        source=args.source,
                    ),
                    ensure_ascii=False,
                )
            )
        elif args.command == "ensure-failure":
            print(
                json.dumps(
                    ensure_failure_recorded(
                        root,
                        check=args.check,
                        pitfall_id=args.pitfall_id,
                        title=args.title,
                        symptom=args.symptom,
                        root_cause=args.root_cause,
                        rule=args.rule,
                        verification=args.verification,
                        source=args.source,
                    ),
                    ensure_ascii=False,
                )
            )
        else:
            print(json.dumps(existing_entry(root, args.id), ensure_ascii=False))
        return 0
    except PitfallError as exc:
        print(
            json.dumps(
                {"status": "blocked", "reason": str(exc)},
                ensure_ascii=False,
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
