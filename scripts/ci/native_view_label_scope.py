#!/usr/bin/env python3
"""Prove that a change set only updates native XML presentation labels."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from typing import Iterable
from xml.etree import ElementTree


PRESENTATION_ATTRIBUTES = frozenset({"string"})
NATIVE_VIEW_PATH = re.compile(r"^addons/[^/]+/views/.+\.xml$")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
BOOKKEEPING_PATHS = (
    ".agent/active-runs.json",
    ".agent/goals/",
    ".agent/runs/",
    "docs/ops/iterations/",
)


@dataclass(frozen=True)
class LabelScope:
    qualified: bool
    xml_paths: tuple[str, ...]
    bookkeeping_paths: tuple[str, ...]
    reason: str


def _normalize(paths: Iterable[str]) -> tuple[str, ...]:
    normalized = set()
    for value in paths:
        path = str(value or "").strip()
        if not path:
            continue
        parsed = PurePosixPath(path)
        if parsed.is_absolute() or ".." in parsed.parts or "\\" in path:
            raise ValueError(f"unsafe changed path: {path!r}")
        normalized.add(parsed.as_posix())
    return tuple(sorted(normalized))


def _bookkeeping(path: str) -> bool:
    return any(
        path.startswith(item) if item.endswith("/") else path == item
        for item in BOOKKEEPING_PATHS
    )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _inside_view(element: ElementTree.Element, inside: bool) -> bool:
    if inside:
        return True
    return (
        _local_name(element.tag) == "template"
        or (
            _local_name(element.tag) == "record"
            and element.attrib.get("model") == "ir.ui.view"
        )
    )


def _attribute_label(element: ElementTree.Element) -> bool:
    return (
        _local_name(element.tag) == "attribute"
        and element.attrib.get("name") == "string"
    )


def _shape(element: ElementTree.Element, inside_view: bool = False):
    inside_view = _inside_view(element, inside_view)
    attributes = tuple(
        sorted(
            (name, value)
            for name, value in element.attrib.items()
            if name not in PRESENTATION_ATTRIBUTES
        )
    )
    text = None if _attribute_label(element) else str(element.text or "")
    return (
        element.tag,
        attributes,
        text,
        str(element.tail or ""),
        tuple(_shape(child, inside_view) for child in list(element)),
    )


def _labels(element: ElementTree.Element, inside_view: bool = False):
    inside_view = _inside_view(element, inside_view)
    labels = []
    attributes = element.attrib
    labels.append(
        ("string_attribute", inside_view, attributes.get("string"))
    )
    if _attribute_label(element):
        labels.append(
            ("string_attribute_text", inside_view, str(element.text or ""))
        )
    for child in element:
        labels.extend(_labels(child, inside_view))
    return tuple(labels)


def is_label_only_xml(old: str, new: str) -> bool:
    try:
        old_root = ElementTree.fromstring(old)
        new_root = ElementTree.fromstring(new)
    except (ElementTree.ParseError, TypeError):
        return False
    if _shape(old_root) != _shape(new_root):
        return False
    old_labels = _labels(old_root)
    new_labels = _labels(new_root)
    if len(old_labels) != len(new_labels):
        return False
    changed = False
    for old_label, new_label in zip(old_labels, new_labels):
        old_kind, old_inside_view, old_value = old_label
        new_kind, new_inside_view, new_value = new_label
        if (
            old_kind != new_kind
            or old_inside_view != new_inside_view
        ):
            return False
        if old_value != new_value:
            if not old_inside_view or not new_inside_view:
                return False
            changed = True
    return changed


def _git_show(repository: Path, revision: str, path: str) -> str:
    result = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=repository,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            f"cannot read {path} at {revision}: {result.stderr.strip()[:300]}"
        )
    return result.stdout


def qualify_change(
    repository: Path | str,
    *,
    base: str,
    head: str,
    paths: Iterable[str],
) -> LabelScope:
    repository = Path(repository)
    try:
        changed = _normalize(paths)
    except ValueError as error:
        return LabelScope(False, (), (), str(error))
    if not base or not head:
        return LabelScope(False, (), (), "base_and_head_required")
    if not FULL_SHA.fullmatch(base) or not FULL_SHA.fullmatch(head):
        return LabelScope(False, (), (), "invalid_base_or_head_identity")
    product = tuple(path for path in changed if not _bookkeeping(path))
    bookkeeping = tuple(path for path in changed if _bookkeeping(path))
    if not product:
        return LabelScope(False, (), bookkeeping, "no_product_paths")
    if any(not NATIVE_VIEW_PATH.fullmatch(path) for path in product):
        return LabelScope(False, (), bookkeeping, "non_view_product_path")
    for path in product:
        try:
            old = _git_show(repository, base, path)
            new = _git_show(repository, head, path)
        except ValueError as error:
            return LabelScope(False, product, bookkeeping, str(error))
        if not is_label_only_xml(old, new):
            return LabelScope(False, product, bookkeeping, f"non_label_change:{path}")
    return LabelScope(
        True,
        product,
        bookkeeping,
        "native_view_string_labels_only",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--path", action="append", default=[])
    args = parser.parse_args()
    result = qualify_change(
        args.repository,
        base=args.base,
        head=args.head,
        paths=args.path,
    )
    print(json.dumps(asdict(result), indent=2, sort_keys=True))
    return 0 if result.qualified else 1


if __name__ == "__main__":
    raise SystemExit(main())
