# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from . import ui_contract_v2_adapters as _adapters
from ..core.contract_section_result import SectionProducerResult
from ..core.unified_page_contract_v2_assembler import (
    _produce_collection_import_alignment,
    declare_container_columns,
    hydrate_final_layout_modifier_status,
)


_CONTAINER_CHILD_KEYS = ("children", "pages", "tabs", "nodes", "items")


# --- Declared container presentation ---------------------------------------
# The presentation facet (``styleToken``) carries only product-declared
# presentation: the declared layout vocabulary below and the ``sc-*`` product
# namespace.  A native form arch also decorates its containers with Bootstrap
# and Odoo markup classes (``col``, ``oi``, ``mx-3``, ``o_*``, ``btn``, ...).
# That markup is native rendering implementation, so the projection neither
# promotes it into the contract facet nor treats an unseen name as a missing
# declaration: it is dropped.  The facet therefore never grows with the arch
# vocabulary, and a native view cannot fail a page through its own decoration.
FORM_PRESENTATION_PRODUCT_PREFIX = "sc-"
FORM_PRESENTATION_LAYOUT_TOKENS = frozenset({
    # display mode (how a declared container arranges its declared children)
    "d-flex", "d-inline-flex", "flex-wrap", "flex-row", "justify-content-between",
    "justify-content-start", "justify-content-end",
    "align-items-start", "align-items-center", "gap-2",
    "row", "g-2",
    # spacing / sizing
    "mb-1", "mb-3", "mb-4", "mt-1", "mt-2", "mt8", "mt16",
    "ps-1", "pe-0", "pe-2", "px-0", "pb-2", "pb-3",
    "h-100", "w-100", "w-md-50", "w-lg-25",
    # typography
    "h3", "small", "fw-bold", "text-muted", "text-danger", "text-warning",
    # surfaces
    "card", "card-body", "content-group",
})
# Legacy Bootstrap feedback tokens remain recognized so a native form cannot
# hide them by projection.  They are not layout vocabulary: the renderer must
# reject them unless a formal node component owns purpose, source and condition.
FORM_PRESENTATION_LEGACY_FEEDBACK_TOKENS = frozenset({
    "alert", "alert-info", "alert-danger", "alert-warning", "alert-link",
})
FORM_PRESENTATION_DECLARED_TOKENS = (
    FORM_PRESENTATION_LAYOUT_TOKENS | FORM_PRESENTATION_LEGACY_FEEDBACK_TOKENS
)
# Grid *placement* classes (``col-12``/``col-md-6``/``col-lg-3``) are the arch's
# width declaration.  The projection folds every declared width into the single
# 24-unit ``span`` facet and drops the class itself with the rest of the native
# markup, so no second width dialect can reach the renderer.
# Nodes whose class facet the renderer already consumes (fields) or whose
# presentation is declared by another contract facet (actions, widgets) are not
# part of the container presentation facet.
FORM_PRESENTATION_EXEMPT_NODE_TYPES = frozenset({"field", "button", "widget"})


# --- Declared layout span ---------------------------------------------------
# The product renderer owns one 24-unit layout grid, and the only layout facet
# it may consume is the declared ``span`` on a container-tree node.  A native
# arch declares layout with its own vocabulary instead: ``col`` on a group
# means "this many field columns", and ``col-<breakpoint>-<n>`` on a row child
# means "n twelfths of the row".  The projection resolves those declarations
# into the renderer-facing unit here, so the renderer never has to guess a
# span from a CSS class name and the contract never publishes two unconnected
# layout dialects for the same tree.
LAYOUT_GRID_UNITS = 24
LAYOUT_LEAF_NODE_TYPES = frozenset({"field", "widget"})
LAYOUT_ROW_TOKENS = frozenset({"row", "d-flex", "d-inline-flex"})
_BOOTSTRAP_COLUMN_RE = re.compile(r"^col-(?:(?P<breakpoint>xs|sm|md|lg|xl|xxl)-)?(?P<units>\d{1,2})$")
_BOOTSTRAP_BREAKPOINT_ORDER = {None: 0, "xs": 1, "sm": 2, "md": 3, "lg": 4, "xl": 5, "xxl": 6}


def _layout_span_value(value: Any) -> int | None:
    """Return a declared span only when it is a real 1..24 grid unit."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 1 <= value <= LAYOUT_GRID_UNITS else None


def declared_layout_columns(node: dict[str, Any]) -> int | None:
    """Return the field-column count a container declares, if any.

    ``col``/``cols``/``columns`` is the arch's field-column declaration; it is
    accepted up to the grid width so a governance column count is not silently
    degraded by a renderer-side enum.
    """
    value = node.get("columns")
    if value is None:
        return None
    from ..core.form_structure_authority import validated_field_grid_columns
    return validated_field_grid_columns(value)


def declared_bootstrap_span(node: dict[str, Any]) -> int | None:
    """Resolve a declared ``col-*`` layout token into the 24-unit grid.

    The widest declared breakpoint wins, because the projection publishes one
    layout span for the desktop face instead of shipping responsive class
    names for the renderer to interpret.
    """
    resolved: tuple[int, int] | None = None
    for token in _declared_node_classes(node):
        match = _BOOTSTRAP_COLUMN_RE.match(token)
        if not match:
            continue
        units = int(match.group("units"))
        if not 1 <= units <= 12:
            continue
        rank = _BOOTSTRAP_BREAKPOINT_ORDER.get(match.group("breakpoint"), 0)
        span = max(1, min(LAYOUT_GRID_UNITS, round(units * LAYOUT_GRID_UNITS / 12)))
        if resolved is None or rank >= resolved[0]:
            resolved = (rank, span)
    return resolved[1] if resolved else None


# The low-code form contract declares a field's width as a size token
# (``field_size`` / the ``field--*`` class it persists).  It is a declared
# layout facet like the arch's ``col``, so the projection resolves it into the
# same 24-unit span instead of leaving the renderer a second width table.
LAYOUT_FIELD_SIZE_UNITS = {
    "field--compact": 8,
    "field--normal": 12,
    "field--half": 12,
    "field--wide": 16,
    "field--full": 24,
    "field--large": 24,
}


def declared_field_size_span(node: dict[str, Any]) -> int | None:
    declared_size = str(node.get("field_size") or node.get("fieldSize") or "").strip().lower()
    if declared_size:
        span = LAYOUT_FIELD_SIZE_UNITS.get(f"field--{declared_size}")
        if span:
            return span
    for token in _declared_node_classes(node):
        span = LAYOUT_FIELD_SIZE_UNITS.get(token)
        if span:
            return span
    return None


def descendant_field_column_span(columns: int | None) -> int | None:
    """Return the span a leaf takes inside a container declaring ``columns``."""
    if not columns:
        return None
    from ..core.form_structure_authority import validated_field_grid_columns
    return LAYOUT_GRID_UNITS // validated_field_grid_columns(columns)


def _declared_node_classes(node: dict[str, Any]) -> list[str]:
    attributes = node.get("attributes") if isinstance(node.get("attributes"), dict) else {}
    declared: list[str] = []
    for value in (
        attributes.get("class"),
        attributes.get("className"),
        node.get("class"),
        node.get("className"),
    ):
        if not isinstance(value, str):
            continue
        for token in value.split():
            if token and token not in declared:
                declared.append(token)
    return declared


def _node_type(node: dict[str, Any]) -> str:
    return str(node.get("containerType") or node.get("type") or "section").strip().lower() or "section"


def declared_presentation_tokens(node: dict[str, Any], container_id: str) -> list[str]:
    """Return the renderer-neutral presentation tokens a node declares.

    ``styleToken`` is the declared presentation facet consumed by the renderer.
    Pre-existing tokens are product declarations and are preserved; beyond them
    only the declared layout vocabulary and the ``sc-*`` product namespace are
    published.  Every other container class is native arch markup (Bootstrap
    grid/spacing, Odoo structural and icon decoration) and is dropped, so a
    native view can never fail a page through its own rendering markup.
    """
    tokens: list[str] = []
    existing = node.get("styleToken")
    if isinstance(existing, str):
        tokens.extend(token for token in existing.split() if token)
    if _node_type(node) in FORM_PRESENTATION_EXEMPT_NODE_TYPES:
        return tokens
    for token in _declared_node_classes(node):
        if not (
            token.startswith(FORM_PRESENTATION_PRODUCT_PREFIX)
            or token in FORM_PRESENTATION_DECLARED_TOKENS
        ):
            continue
        if token not in tokens:
            tokens.append(token)
    return tokens


def form_structure_presentation_mode(authority: Any, declared_mode: Any = "") -> str:
    """Resolve presentation without allowing the renderer to infer authority."""
    if str(declared_mode or "").strip() == "task":
        return "task"
    return "task" if str(authority or "").strip() == "entry_semantic_surface" else "workspace"


def has_selected_form_structure_authority(governance: dict[str, Any]) -> bool:
    """Keep category policy from publishing a second selected section tree."""
    authority = str(governance.get("form_structure_authority") or "").strip()
    return authority in {"native_authority", "entry_semantic_surface"}


def ensure_business_policy_layout_fields_visible(
    source_contract: dict[str, Any],
    business_policy_groups: list[dict[str, Any]],
) -> None:
    """Project policy visibility while preserving explicit field declarations."""
    business_policy = source_contract.get("business_form_policy")
    business_policy = business_policy if isinstance(business_policy, dict) else {}
    field_policies = source_contract.get("field_policies")
    field_policies = field_policies if isinstance(field_policies, dict) else {}
    explicit_visibility_fields: set[str] = set()
    rows = business_policy.get("fields") if isinstance(business_policy.get("fields"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or row.get("field") or "").strip()
        if not name:
            continue
        policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
        for key in ("visible_profiles", "readonly_profiles", "required_profiles"):
            if isinstance(row.get(key), list):
                policy[key] = list(row.get(key) or [])
        if policy:
            field_policies[name] = policy
        if isinstance(row.get("visible_profiles"), list):
            explicit_visibility_fields.add(name)
    for group in business_policy_groups:
        if not isinstance(group, dict):
            continue
        group_fields = group.get("fields") if isinstance(group.get("fields"), list) else []
        for raw_name in group_fields:
            name = str(raw_name or "").strip()
            if not name or name in explicit_visibility_fields:
                continue
            policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
            policy["visible_profiles"] = ["create", "edit", "readonly"]
            field_policies[name] = policy
    source_contract["field_policies"] = field_policies


def _stable_container_id(value: Any, fallback: str) -> str:
    """Return a formal container identity (``$defs.id``).

    The V2 identity grammar is ASCII (``^[a-zA-Z][a-zA-Z0-9_.:-]*$``), so a
    localized label that reaches this boundary is display copy and must be
    replaced by the caller-provided structural identifier.
    """
    raw = str(value or fallback or "container").strip()
    normalized = "".join(
        char if char.isascii() and (char.isalnum() or char in "_.:-") else "." if char in " /" else ""
        for char in raw
    ).strip(".") or fallback or "container"
    return normalized if normalized[0].isascii() and normalized[0].isalpha() else f"id.{normalized}"


def _produce_normalized_projected_container_tree(
    container_tree_snapshot: list[Any],
) -> SectionProducerResult:
    """Restore the formal V2 container invariant after late projections.

    The assembler owns the original normalized tree.  A late projection may
    move those nodes or add presentation-only containers, but it must not emit
    a second, weaker container dialect after assembly.  Existing identities
    and status verdicts are preserved; only missing structural facts are
    completed deterministically.
    """
    container_tree = deepcopy(container_tree_snapshot)
    seen_ids: set[str] = set()

    def normalize(nodes: list[Any], parent_id: str, inherited_leaf_span: int | None = None) -> list[Any]:
        out: list[Any] = []
        for index, raw_node in enumerate(nodes, start=1):
            if not isinstance(raw_node, dict):
                out.append(raw_node)
                continue
            node = raw_node
            for producer_key, canonical_key in (
                ("native_locator", "nativeLocator"),
                ("occurrence_index", "occurrenceIndex"),
                ("source_position", "sourcePosition"),
            ):
                if producer_key not in node:
                    continue
                if canonical_key in node and node.get(canonical_key) != node.get(producer_key):
                    raise ValueError(
                        f"layout node {parent_id or '<root>'} has conflicting {producer_key}/{canonical_key}"
                    )
                node[canonical_key] = deepcopy(node.get(producer_key))
                node.pop(producer_key, None)
            node_type = str(node.get("containerType") or node.get("type") or "section").strip().lower() or "section"
            formal_type = "section" if node_type == "sheet" else node_type
            fallback = f"{parent_id}.{formal_type}.{index}" if parent_id else f"{formal_type}.{index}"
            container_id = _stable_container_id(
                node.get("containerId") or node.get("container_id") or node.get("name"),
                fallback,
            )
            if container_id in seen_ids:
                container_id = _stable_container_id(fallback, fallback)
                suffix = 2
                while container_id in seen_ids:
                    container_id = _stable_container_id(f"{fallback}.{suffix}", fallback)
                    suffix += 1
            seen_ids.add(container_id)
            node["containerId"] = container_id
            node["containerType"] = formal_type
            node.setdefault("type", node_type)
            label = next(
                (
                    value.strip()
                    for value in (
                        node.get("title"),
                        node.get("string"),
                        node.get("label"),
                    )
                    if isinstance(value, str) and value.strip()
                ),
                "",
            )
            node["title"] = label
            node["styleToken"] = " ".join(declared_presentation_tokens(node, container_id))
            # One declared layout unit reaches the renderer.  Precedence: an
            # explicit span on the node, then a declared col-* row token, then
            # the field-column count its container declares, then the grid
            # width (full row).
            leaf_span = inherited_leaf_span if node_type in LAYOUT_LEAF_NODE_TYPES else None
            if "span" in node and _layout_span_value(node["span"]) is None:
                raise ValueError("invalid declared layout span: %s" % container_id)
            node["span"] = (
                _layout_span_value(node.get("span"))
                or declared_field_size_span(node)
                or declared_bootstrap_span(node)
                or leaf_span
                or LAYOUT_GRID_UNITS
            )
            if "widgetList" in node and not isinstance(node.get("widgetList"), list):
                raise ValueError(f"layout node {container_id} widgetList must be an array")
            node.setdefault("widgetList", [])
            child_carriers: list[tuple[str, list[Any]]] = []
            for key in _CONTAINER_CHILD_KEYS:
                if key in node and not isinstance(node.get(key), list):
                    raise ValueError(f"layout node {container_id} {key} must be an array")
                rows = node.get(key) if isinstance(node.get(key), list) else []
                if rows:
                    child_carriers.append((key, rows))
            if len(child_carriers) > 1:
                carriers = ",".join(key for key, _rows in child_carriers)
                raise ValueError(
                    f"layout node {container_id} has ambiguous parallel child carriers: {carriers}"
                )
            canonical_children = child_carriers[0][1] if child_carriers else []
            # Declare before descending so an omitted native col gets the same
            # producer default as an explicit col, including child placement.
            node["children"] = canonical_children
            declare_container_columns(node)
            node["children"] = normalize(
                canonical_children,
                container_id,
                descendant_field_column_span(declared_layout_columns(node)),
            )
            # A late projection may append a grid-owning container after the
            # assembler already declared its layout facets (for example the P1
            # project responsibility group).  The boundary completes the same
            # declaration here through the one rule the assembler owns, so no
            # renderer has to fall back to a component default of its own.
            declare_container_columns(node)
            for key in _CONTAINER_CHILD_KEYS[1:]:
                node.pop(key, None)

            direct_field_owners: dict[str, list[dict[str, Any]]] = {}
            for child in node["children"]:
                if not isinstance(child, dict):
                    continue
                child_type = str(child.get("containerType") or child.get("type") or "").strip().lower()
                child_widget_id = str(child.get("widgetId") or "").strip()
                if child_type == "field" and child_widget_id:
                    direct_field_owners.setdefault(child_widget_id, []).append(child)
            normalized_widgets: list[dict[str, Any]] = []
            for widget_index, raw_widget in enumerate(node["widgetList"]):
                if not isinstance(raw_widget, dict):
                    raise ValueError(
                        f"layout node {container_id} widgetList[{widget_index}] must be an object"
                    )
                widget = raw_widget
                widget_id = str(widget.get("widgetId") or "").strip()
                if not widget_id:
                    raise ValueError(
                        f"layout node {container_id} widgetList[{widget_index}].widgetId is required"
                    )
                owner_matches = direct_field_owners.get(widget_id, [])
                if len(owner_matches) > 1:
                    raise ValueError(f"widget {widget_id} has ambiguous direct field owners")
                owner = owner_matches[0] if owner_matches else node
                owner_id = str(owner.get("containerId") or "").strip()
                existing_owner = str(widget.get("ownerContainerId") or "").strip()
                if existing_owner and existing_owner != owner_id:
                    raise ValueError(
                        f"widget {widget_id} owner conflicts: {existing_owner} != {owner_id}"
                    )
                widget["ownerContainerId"] = owner_id
                # This widget projects this exact field occurrence in its
                # parent's coordinates; ownerContainerId is identity, not a new grid.
                if str(owner.get("containerType") or owner.get("type") or "").lower() == "field":
                    widget["span"] = owner["span"]
                for source_key, widget_key in (
                    ("nativeLocator", "nativeLocator"),
                    ("occurrenceIndex", "occurrenceIndex"),
                    ("sourcePosition", "sourcePosition"),
                    ("formStructureRole", "formStructureRole"),
                ):
                    if source_key in owner and widget_key not in widget:
                        widget[widget_key] = deepcopy(owner.get(source_key))
                normalized_widgets.append(widget)
            node["widgetList"] = normalized_widgets
            out.append(node)
        return out

    normalized = normalize(container_tree, "")
    widget_owners: dict[str, str] = {}

    def validate_widget_owners(nodes: list[Any]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            for widget in node.get("widgetList") if isinstance(node.get("widgetList"), list) else []:
                widget_id = str(widget.get("widgetId") or "").strip() if isinstance(widget, dict) else ""
                owner_id = str(widget.get("ownerContainerId") or "").strip() if isinstance(widget, dict) else ""
                if widget_id in widget_owners:
                    raise ValueError(f"duplicate layout widgetId: {widget_id}")
                widget_owners[widget_id] = owner_id
            validate_widget_owners(node.get("children") if isinstance(node.get("children"), list) else [])

    validate_widget_owners(normalized)
    return {
        "owner": "C1",
        "paths": ("layoutContract/containerTree",),
        "patches": {"layoutContract": {"containerTree": normalized}},
    }


def _produce_reconciled_container_status(
    status_snapshot: dict[str, Any],
    layout_tree_snapshot: list[Any],
) -> SectionProducerResult:
    """Reconcile container status against a C1-normalized layout tree."""
    status_contract = status_snapshot if isinstance(status_snapshot, dict) else {}
    container_status = (
        status_contract.get("containerStatus")
        if isinstance(status_contract.get("containerStatus"), list)
        else []
    )
    reconciled_status: list[Any] = []
    status_ids: set[str] = set()
    for row in container_status:
        if not isinstance(row, dict):
            continue
        raw_id = str(row.get("containerId") or "").strip()
        if not raw_id:
            continue
        container_id = _stable_container_id(raw_id, "container")
        if container_id in status_ids:
            continue
        normalized_row = dict(row)
        normalized_row["containerId"] = container_id
        status_ids.add(container_id)
        reconciled_status.append(normalized_row)

    def append_missing_statuses(nodes: list[Any]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            children = node.get("children")
            if isinstance(children, list):
                append_missing_statuses(children)
            container_id = str(node.get("containerId") or "").strip()
            if container_id and container_id not in status_ids:
                reconciled_status.append({
                    "containerId": container_id,
                    "visible": True,
                    "disabled": False,
                })
                status_ids.add(container_id)

    layout_tree = layout_tree_snapshot if isinstance(layout_tree_snapshot, list) else []
    append_missing_statuses(layout_tree)
    return {
        "owner": "R1",
        "paths": ("statusContract/containerStatus",),
        "patches": {
            "statusContract": {"containerStatus": reconciled_status},
        },
    }


def _sync_projected_container_value(current_value: Any, computed_value: Any) -> Any:
    """Apply detached producer results without replacing existing node identities."""
    if isinstance(current_value, dict) and isinstance(computed_value, dict):
        for key in list(current_value):
            if key not in computed_value:
                current_value.pop(key)
        for key, value in computed_value.items():
            if key in current_value:
                current_value[key] = _sync_projected_container_value(
                    current_value[key],
                    value,
                )
            else:
                current_value[key] = value
        return current_value
    if isinstance(current_value, list) and isinstance(computed_value, list):
        common_length = min(len(current_value), len(computed_value))
        for index in range(common_length):
            current_value[index] = _sync_projected_container_value(
                current_value[index],
                computed_value[index],
            )
        if len(current_value) > len(computed_value):
            del current_value[common_length:]
        elif len(computed_value) > len(current_value):
            current_value.extend(computed_value[common_length:])
        return current_value
    return computed_value


def normalize_post_projected_container_tree(
    contract: dict[str, Any],
    container_tree: list[Any],
) -> list[Any]:
    """Apply C1 layout normalization, then reconcile only R1 container status."""
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        status_contract = {}
    layout_result = _produce_normalized_projected_container_tree(container_tree)
    normalized_tree = layout_result["patches"]["layoutContract"]["containerTree"]
    status_result = _produce_reconciled_container_status(
        status_contract,
        normalized_tree,
    )
    applied_tree = (
        _sync_projected_container_value(container_tree, normalized_tree)
        if isinstance(container_tree, list)
        else normalized_tree
    )
    status_contract["containerStatus"] = _sync_projected_container_value(
        status_contract.get("containerStatus"),
        status_result["patches"]["statusContract"]["containerStatus"],
    )
    if contract.get("statusContract") is not status_contract:
        contract["statusContract"] = status_contract
    return applied_tree


# How a component renders is a frontend concern.  The contract declares the
# component identity and its version; a framework component name, a per-client
# adapter or a rendering fallback would give the product a second, driftable
# component vocabulary, so they are removed at the projection boundary.
CONTRACT_FORBIDDEN_COMPONENT_RENDER_KEYS = (
    "adapter",
    "selectedAdapter",
    "selected_adapter",
    "fallback",
)


def _produce_normalized_component_registry(
    layout: dict[str, Any],
) -> SectionProducerResult:
    normalized = dict(layout or {})
    normalized.pop("componentRegistry", None)
    return {
        "owner": "C1",
        "paths": ("layoutContract",),
        "patches": {"layoutContract": normalized},
    }


def normalize_component_registry_entries(contract: dict[str, Any]) -> None:
    """Retired V2.7 compatibility hook; component registry is a frontend fact."""
    if not isinstance(contract, dict):
        return
    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    result = _produce_normalized_component_registry(layout)
    layout.clear()
    layout.update(result["patches"]["layoutContract"])
    contract["layoutContract"] = layout


# Layout hints state what a terminal is delivered (density, collapse, visible
# budget).  They must not carry the renderer's layout/render implementation
# (a column count, a CSS width, a render schedule), which belongs to the front
# end and the runtime layer rather than the delivery contract.
CONTRACT_FORBIDDEN_LAYOUT_HINT_RENDER_KEYS = (
    "columns",
    "gridColumns",
    "cssWidth",
    "renderStrategy",
    "virtualization",
)


def _produce_normalized_layout_hints(
    layout: dict[str, Any],
) -> SectionProducerResult:
    normalized = dict(layout or {})
    hints = (
        normalized.get("layoutHints")
        if isinstance(normalized.get("layoutHints"), dict)
        else {}
    )
    for forbidden in CONTRACT_FORBIDDEN_LAYOUT_HINT_RENDER_KEYS:
        hints.pop(forbidden, None)
    normalized["layoutHints"] = hints
    return {
        "owner": "C1",
        "paths": ("layoutContract/layoutHints",),
        "patches": {"layoutContract": normalized},
    }


def normalize_layout_hints_entries(contract: dict[str, Any]) -> None:
    """Strip renderer-layout implementation from the delivered layout hints."""
    if not isinstance(contract, dict):
        return
    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    result = _produce_normalized_layout_hints(layout)
    layout.clear()
    layout.update(result["patches"]["layoutContract"])
    contract["layoutContract"] = layout


def normalize_final_layout_contract(contract: dict[str, Any]) -> None:
    """Normalize and persist the final layout through the projection boundary."""
    if not isinstance(contract, dict):
        return
    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    container_tree = layout.get("containerTree") if isinstance(layout.get("containerTree"), list) else []
    set_v2_container_tree(contract, normalize_post_projected_container_tree(contract, container_tree))
    normalize_component_registry_entries(contract)
    normalize_layout_hints_entries(contract)


def _produce_v2_container_tree(
    layout: dict[str, Any],
    container_tree: list[Any],
) -> SectionProducerResult:
    normalized = dict(layout or {})
    normalized["containerTree"] = container_tree
    return {
        "owner": "C1",
        "paths": ("layoutContract/containerTree",),
        "patches": {"layoutContract": normalized},
    }


def set_v2_container_tree(contract: dict[str, Any], container_tree: list[Any]) -> None:
    if not isinstance(contract, dict):
        return
    layout_contract = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    result = _produce_v2_container_tree(layout_contract, container_tree)
    layout_contract.clear()
    layout_contract.update(result["patches"]["layoutContract"])
    contract["layoutContract"] = layout_contract


def _produce_v2_widget_status(
    status: dict[str, Any],
    widget_status: list[dict[str, Any]],
) -> SectionProducerResult:
    normalized = dict(status or {})
    normalized["widgetStatus"] = widget_status
    return {
        "owner": "R1",
        "paths": ("statusContract/widgetStatus",),
        "patches": {"statusContract": normalized},
    }


def set_v2_widget_status(contract: dict[str, Any], widget_status: list[dict[str, Any]]) -> None:
    if not isinstance(contract, dict):
        return
    status_contract = (
        contract.get("statusContract")
        if isinstance(contract.get("statusContract"), dict)
        else {}
    )
    result = _produce_v2_widget_status(status_contract, widget_status)
    status_contract["widgetStatus"] = _sync_projected_container_value(
        status_contract.get("widgetStatus"),
        result["patches"]["statusContract"]["widgetStatus"],
    )
    if contract.get("statusContract") is not status_contract:
        contract["statusContract"] = status_contract


def set_v2_data_meta(contract: dict[str, Any], patch: dict[str, Any]) -> None:
    if not isinstance(contract, dict) or not isinstance(patch, dict):
        return
    data_contract = contract.get("dataContract") if isinstance(contract.get("dataContract"), dict) else {}
    data_meta = data_contract.get("dataMeta") if isinstance(data_contract.get("dataMeta"), dict) else {}
    data_meta.update(patch)
    data_contract["dataMeta"] = data_meta
    contract["dataContract"] = data_contract


def replace_v2_contract_content(contract: dict[str, Any], replacement: dict[str, Any]) -> None:
    if not isinstance(contract, dict) or not isinstance(replacement, dict):
        return
    contract.clear()
    contract.update(replacement)


def set_v2_governance_patch(contract: dict[str, Any], key: str, patch: dict[str, Any]) -> None:
    if not isinstance(contract, dict) or not key or not isinstance(patch, dict):
        return
    governance = contract.get("governance") if isinstance(contract.get("governance"), dict) else {}
    governance[key] = patch
    contract["governance"] = governance


def project_v2_collaboration_policies(contract: dict[str, Any], env: Any, *, model: str) -> None:
    """Project attachment action metadata from the effective collaboration surface."""
    collaboration = (contract.get("runtimeContract") or {}).get("collaboration") or {}
    timeline = collaboration.get("timeline") or {}
    uploads = (collaboration.get("attachments") or {}).get("upload") or {}
    is_form = (contract.get("pageInfo") or {}).get("viewType") == "form"
    policies = {}
    if timeline.get("enabled") is True and "attachments" in (timeline.get("scopes") or []):
        from .chatter_timeline import attachment_timeline_paging_policy
        from ..core.file_transfer_policy import attachment_delete_parent_write_policy

        policies["attachment_timeline_paging"] = attachment_timeline_paging_policy()
        policies["attachment_delete_parent_write"] = attachment_delete_parent_write_policy(env[model])
    if is_form and uploads.get("enabled") is True:
        from ..core.file_transfer_policy import attachment_upload_parent_write_policy

        policies["attachment_upload_parent_write"] = attachment_upload_parent_write_policy(env[model])
    if policies:
        contract["actionContract"]["surfacePolicies"].update(policies)


def _produce_layout_list_profile_source_policy(
    layout_snapshot: dict[str, Any],
    source_contract: dict[str, Any],
    *,
    source_kind: str,
    no_business_fact_authority: bool,
) -> SectionProducerResult:
    patches: dict[str, dict[str, Any]] = {}
    if isinstance(source_contract.get("list_profile"), dict):
        list_profile = deepcopy(source_contract.get("list_profile") or {})
        layout_contract = layout_snapshot if isinstance(layout_snapshot, dict) else {}
        existing_profile = (
            deepcopy(layout_contract.get("listProfile"))
            if isinstance(layout_contract.get("listProfile"), dict)
            else {}
        )
        projected_profile = _adapters.v2_policy_projection(
            list_profile,
            source_kind=source_kind,
            no_business_fact_authority=no_business_fact_authority,
            runtime_carrier="ui.contract.v2.layoutContract.listProfile",
            source_key="list_profile",
        )
        # The list policy is authoritative for the keys it projects, but it must
        # not erase independent native-view semantics already assembled into the
        # same profile (for example collection_presentation).
        existing_profile.update(projected_profile)
        patches = {
            "layoutContract": {"listProfile": existing_profile},
        }
    return {
        "owner": "C1",
        "paths": ("layoutContract/listProfile",),
        "patches": patches,
    }


def _produce_action_source_policy(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    source_contract: dict[str, Any],
    *,
    source_kind: str,
    no_business_fact_authority: bool,
) -> SectionProducerResult:
    action_contract = dict(action_snapshot) if isinstance(action_snapshot, dict) else {}
    patches: dict[str, dict[str, Any]] = {}
    if isinstance(source_contract.get("delete_policy"), dict):
        delete_policy = dict(source_contract.get("delete_policy") or {})
        projected_delete = _adapters.v2_policy_projection(
            delete_policy,
            source_kind=source_kind,
            no_business_fact_authority=no_business_fact_authority,
            runtime_carrier="ui.contract.v2.actionContract.deletePolicy",
            source_key="delete_policy",
        )
        action_contract["deletePolicy"] = projected_delete
        patches["deletePolicy"] = projected_delete
    if isinstance(source_contract.get("surface_policies"), dict):
        surface_policies = deepcopy(source_contract.get("surface_policies") or {})
        projected_surface = _adapters.v2_policy_projection(
            surface_policies,
            source_kind=source_kind,
            no_business_fact_authority=no_business_fact_authority,
            runtime_carrier="ui.contract.v2.actionContract.surfacePolicies",
            source_key="surface_policies",
        )
        action_contract["surfacePolicies"] = projected_surface
        status_contract = status_snapshot if isinstance(status_snapshot, dict) else {}
        global_status = status_contract.get("globalStatus")
        global_status = global_status if isinstance(global_status, dict) else {}
        effective_rights = global_status.get("effectiveRecordCapabilities")
        effective_rights = (
            effective_rights if isinstance(effective_rights, dict) else {}
        )
        alignment = _produce_collection_import_alignment(
            action_contract,
            effective_rights,
        )
        aligned_action = alignment["patches"].get("actionContract")
        if aligned_action:
            action_contract["surfacePolicies"] = aligned_action["surfacePolicies"]
        patches["surfacePolicies"] = action_contract["surfacePolicies"]
    return {
        "owner": "R2",
        "paths": (
            "actionContract/deletePolicy",
            "actionContract/surfacePolicies",
        ),
        "patches": (
            {"actionContract": patches}
            if patches
            else {}
        ),
    }


def _apply_action_source_policy(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = (
        contract.get("actionContract")
        if isinstance(contract.get("actionContract"), dict)
        else {}
    )
    for key, value in patch.items():
        action_contract[key] = _sync_projected_container_value(
            action_contract.get(key),
            value,
        )
    contract["actionContract"] = action_contract


def _apply_layout_list_profile_source_policy(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("layoutContract")
    if not patch:
        return
    layout_contract = (
        contract.get("layoutContract")
        if isinstance(contract.get("layoutContract"), dict)
        else {}
    )
    layout_contract["listProfile"] = _sync_projected_container_value(
        layout_contract.get("listProfile"),
        patch["listProfile"],
    )
    contract["layoutContract"] = layout_contract


def project_v2_source_policies(
    contract: dict[str, Any],
    source_contract: dict[str, Any],
    *,
    source_kind: str,
    no_business_fact_authority: bool,
) -> None:
    if not isinstance(contract, dict) or not isinstance(source_contract, dict):
        return
    action_snapshot = contract.get("actionContract")
    action_snapshot = action_snapshot if isinstance(action_snapshot, dict) else {}
    status_snapshot = contract.get("statusContract")
    status_snapshot = status_snapshot if isinstance(status_snapshot, dict) else {}
    layout_snapshot = contract.get("layoutContract")
    layout_snapshot = layout_snapshot if isinstance(layout_snapshot, dict) else {}
    page_info_snapshot = contract.get("pageInfo")
    page_info_snapshot = page_info_snapshot if isinstance(page_info_snapshot, dict) else {}
    action_result = _produce_action_source_policy(
        action_snapshot,
        status_snapshot,
        source_contract,
        source_kind=source_kind,
        no_business_fact_authority=no_business_fact_authority,
    )
    layout_result = _produce_layout_list_profile_source_policy(
        layout_snapshot,
        source_contract,
        source_kind=source_kind,
        no_business_fact_authority=no_business_fact_authority,
    )
    status_result = None
    layout_patch = layout_result["patches"].get("layoutContract")
    if layout_patch:
        projected_layout = dict(layout_snapshot)
        projected_layout["listProfile"] = layout_patch["listProfile"]
        status_result = _produce_list_widget_status_from_profile(
            page_info_snapshot,
            projected_layout,
            status_snapshot,
            source_contract,
        )

    _apply_action_source_policy(contract, action_result)
    _apply_layout_list_profile_source_policy(contract, layout_result)
    if status_result is not None:
        _apply_list_widget_status_projection(contract, status_result)


def _produce_list_widget_status_from_profile(
    page_info_snapshot: dict[str, Any],
    layout_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    source_contract: dict[str, Any],
) -> SectionProducerResult:
    """Align table status without widening an unproven field.

    The recovery list is computed before assembly while the full native and
    policy provenance is still available.  Missing or otherwise unexplained
    status rows remain fail-closed. Native optional columns keep their
    existing authorization while the list profile sets their default visibility.
    """
    page_info = page_info_snapshot if isinstance(page_info_snapshot, dict) else {}
    layout = layout_snapshot if isinstance(layout_snapshot, dict) else {}
    status_contract = status_snapshot if isinstance(status_snapshot, dict) else {}
    source = source_contract if isinstance(source_contract, dict) else {}
    profile = source.get("list_profile") if isinstance(source.get("list_profile"), dict) else {}
    recoverable_fields = {
        str(name or "").strip()
        for name in (
            source.get("_canonical_list_visible_status_fields")
            if isinstance(source.get("_canonical_list_visible_status_fields"), list)
            else []
        )
        if str(name or "").strip()
    }
    hidden_fields = {
        str(name or "").strip()
        for name in (
            profile.get("hidden_columns")
            if isinstance(profile.get("hidden_columns"), list)
            else []
        )
        if str(name or "").strip()
    }
    hidden_fields.difference_update(source.get("_native_optional_list_fields") or [])
    is_list = (
        str(page_info.get("viewType") or page_info.get("view_type") or "").strip().lower()
        in {"tree", "list"}
    )
    containers = layout.get("containerTree") if isinstance(layout.get("containerTree"), list) else []
    table_widgets: dict[str, str] = {}

    def visit(rows: list[Any]) -> None:
        for row in rows:
            if not isinstance(row, dict):
                continue
            for widget in row.get("widgetList") if isinstance(row.get("widgetList"), list) else []:
                if not isinstance(widget, dict):
                    continue
                field_code = str(widget.get("fieldCode") or "").strip()
                widget_id = str(widget.get("widgetId") or "").strip()
                widget_type = str(widget.get("widgetType") or "").strip().lower()
                semantic_type = str(widget.get("semanticType") or "").strip().lower()
                if (
                    field_code in recoverable_fields | hidden_fields
                    and widget_id
                    and (
                        widget_type == "table"
                        or semantic_type in {"detail_table", "detail_collection"}
                    )
                ):
                    table_widgets[widget_id] = field_code
            for key in ("children", "pages", "tabs", "nodes", "items"):
                children = row.get(key)
                if isinstance(children, list):
                    visit(children)

    if is_list and (recoverable_fields or hidden_fields):
        visit(containers)
    patches: dict[str, dict[str, Any]] = {}
    if table_widgets:
        widget_status = [
            dict(row) if isinstance(row, dict) else row
            for row in (
                status_contract.get("widgetStatus")
                if isinstance(status_contract.get("widgetStatus"), list)
                else []
            )
        ]
        for row in widget_status:
            if not isinstance(row, dict):
                continue
            widget_id = str(row.get("widgetId") or "").strip()
            field_code = table_widgets.get(widget_id)
            if not field_code:
                continue
            if field_code in hidden_fields:
                row["visible"] = False
                row["auth"] = "none"
            elif field_code in recoverable_fields and row.get("visible") is False:
                row["visible"] = True
                if row.get("auth") == "none":
                    row["auth"] = "read"
        patches = {"statusContract": {"widgetStatus": widget_status}}
    return {
        "owner": "R1",
        "paths": ("statusContract/widgetStatus",),
        "patches": patches,
    }


def _apply_list_widget_status_projection(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("statusContract")
    if not patch:
        return
    status_contract = (
        contract.get("statusContract")
        if isinstance(contract.get("statusContract"), dict)
        else {}
    )
    status_contract["widgetStatus"] = _sync_projected_container_value(
        status_contract.get("widgetStatus"),
        patch["widgetStatus"],
    )
    contract["statusContract"] = status_contract


def sync_v2_list_widget_status_from_profile(
    contract: dict[str, Any],
    source_contract: dict[str, Any],
) -> None:
    """Evaluate and apply the list widget status R1 projection."""
    result = _produce_list_widget_status_from_profile(
        contract.get("pageInfo") if isinstance(contract.get("pageInfo"), dict) else {},
        contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {},
        contract.get("statusContract") if isinstance(contract.get("statusContract"), dict) else {},
        source_contract,
    )
    _apply_list_widget_status_projection(contract, result)


def apply_create_initialization(contract, source_contract, initialization):
    """Project initial dynamic state onto the authorized create delivery."""
    values = {**contract["dataContract"]["mainData"], **initialization["values"]}
    contract["statusContract"] = evaluate_form_draft_status(contract, source_contract, values)
    contract["createInitialization"] = initialization


def evaluate_form_draft_status(contract, source_contract, values):
    source_status = contract.get("statusContract") or {}
    layout = contract.get("layoutContract") or {}
    data = contract.get("dataContract") or {}
    projection = {
        "layoutContract": layout,
        "statusContract": deepcopy(source_status),
        "dataContract": {**data, "mainData": values},
    }
    hydrate_final_layout_modifier_status(projection)
    apply_field_policies_to_v2_status(projection, source_contract, tighten_only=True)
    return projection["statusContract"]


def _native_cleared_relation_predicates(model, contract, original, admitted):
    """Read native modifier booleans after an admitted empty relation snapshot."""
    if model is None:
        return {}
    fields = model._fields
    cleared = {
        name for name, value in admitted.items()
        if fields[name].type in {"one2many", "many2many"}
        and value in ([[6, 0, []]], [(6, 0, [])]) and original.get(name) != value
    }
    if not cleared:
        return {}

    from ..core.unified_page_contract_v2_modifier_dependencies import collect_modifier_dependency_fields

    names = collect_modifier_dependency_fields(contract.get("layoutContract"), known_fields=fields)
    readable = set(model.check_field_access_rights("read", None))
    computed = set()
    inputs = set()
    for name in set(names) & readable:
        field = fields[name]
        if (field.type != "boolean" or not field.readonly or not field.compute
                or field.store or field.inverse or field.related or field.compute_sudo):
            continue
        depends, _ = field.get_depends(model)
        roots = {path.partition(".")[0] for path in depends}
        if not roots <= readable or any(root not in fields for root in roots):
            continue
        relations = {root for root in roots if fields[root].type in {"one2many", "many2many"}}
        if not relations or not relations <= cleared:
            continue
        computed.add(name)
        inputs.update(roots)
    if not computed:
        return {}

    effective = {**original, **admitted}
    values = {name: effective[name] for name in cleared & inputs}
    for name in inputs - cleared:
        value = effective.get(name)
        if fields[name].type == "many2one" and isinstance(value, (tuple, list)):
            value = value[0] if value else False
        if type(value) in {bool, int, float, str}:
            values[name] = value
    draft = model.new(values)
    return {name: bool(draft[name]) for name in sorted(computed)}


def _resolve_form_draft_facts(contract, source_contract, draft_values, write_fields, *, create_model=None):
    source_status = contract.get("statusContract") or {}
    layout = contract.get("layoutContract") or {}
    widgets_by_id = {row["widgetId"]: row for row in source_status.get("widgetStatus") or []}
    occurrences = {}

    def visit(nodes, ancestors=()):
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            path = (*ancestors, node.get("containerId"))
            if node.get("type") == "field" or node.get("containerType") == "field":
                name, widget_id = node.get("fieldCode") or node.get("name"), node.get("widgetId")
                if name and widget_id in widgets_by_id:
                    occurrences.setdefault(name, {})[widget_id] = path
            for key in _CONTAINER_CHILD_KEYS:
                visit(node.get(key), path)

    visit(layout.get("containerTree"))
    data = contract.get("dataContract") or {}
    values = dict(data.get("mainData") or {})

    origin = values
    status = source_status

    def permitted_fields(names):
        projected = {row["widgetId"]: row for row in status.get("widgetStatus") or []}
        blocked = {
            row["containerId"] for row in status.get("containerStatus") or []
            if row.get("visible") is False or row.get("disabled") is True or row.get("readonly") is True
        }
        return {
            name for name in names
            if any(
                not blocked.intersection(path)
                and projected[widget_id].get("auth") in {"edit", "admin"}
                and projected[widget_id].get("visible") is True
                and projected[widget_id].get("readonly") is False
                and projected[widget_id].get("disabled") is not True
                for widget_id, path in occurrences[name].items() if widget_id in projected
            )
        }

    def draft_status(names):
        admitted = {name: draft_values[name] for name in names}
        native = _native_cleared_relation_predicates(create_model, contract, origin, admitted)
        effective = {**origin, **admitted, **native}
        different = any(
            name not in origin or type(origin[name]) is not type(effective[name])
            or origin[name] != effective[name] for name in admitted.keys() | native.keys()
        )
        return effective, (
            evaluate_form_draft_status(contract, source_contract, effective)
            if different else source_status
        )

    pending = draft_values.keys() & write_fields & occurrences.keys()
    accepted = set()
    while permitted := permitted_fields(pending):
        pending -= permitted
        accepted |= permitted
        values, status = draft_status(accepted)

    # An accepted controller may revoke a peer or invalidate a dependency.
    # Retractions are monotonic, so mutually dependent inputs cannot oscillate
    # or re-enter the request after they have lost their qualification.
    while (remaining := permitted_fields(accepted)) != accepted:
        accepted = remaining
        values, status = draft_status(accepted)
    return occurrences, values, status, accepted


def resolve_form_draft_facts(contract, source_contract, draft_values, write_fields, *, create_model=None):
    """Return once-per-request facts and the subset of client input admitted by them."""
    facts = _resolve_form_draft_facts(
        contract, source_contract, draft_values, write_fields, create_model=create_model,
    )
    return facts, {name: value for name, value in draft_values.items() if name in facts[3]}


def project_onchange_widget_status(
    contract, source_contract, field_names, draft_values, write_fields, native_values=None, *, draft_facts=None,
):
    """Project widget state from admitted client input and authoritative native output."""
    if draft_facts is None:
        draft_facts = _resolve_form_draft_facts(contract, source_contract, draft_values, write_fields)
    occurrences, values, status, accepted = draft_facts
    if native_values and any(
        name not in values or type(values[name]) is not type(value) or values[name] != value
        for name, value in native_values.items()
    ):
        status = evaluate_form_draft_status(contract, source_contract, {**values, **native_values})
    projected = {row["widgetId"]: row for row in status.get("widgetStatus") or []}
    selected = {}
    for name in sorted(field_names):
        rows = []
        for widget_id in occurrences.get(name, ()):
            if widget_id not in projected:
                continue
            row = {**projected[widget_id]}
            if name not in write_fields and row.get("auth") in {"edit", "admin"}:
                row.update(auth="read", readonly=True)
            rows.append({**row, "reasonCode": row.get("reasonCode") or ""})
        selected[name] = rows
    return selected, accepted


def apply_field_policies_to_v2_status(
    contract_v2: dict[str, Any],
    source_contract: dict[str, Any],
    *,
    tighten_only: bool = False,
) -> None:
    field_policies = source_contract.get("field_policies") if isinstance(source_contract.get("field_policies"), dict) else {}
    if not field_policies:
        return
    business_policy = source_contract.get("business_form_policy") if isinstance(source_contract.get("business_form_policy"), dict) else {}
    layout_contract = contract_v2.get("layoutContract") if isinstance(contract_v2.get("layoutContract"), dict) else {}
    native_form = str(layout_contract.get("layoutType") or "").strip().lower() == "form"
    declared_profile = str(
        source_contract.get("render_profile")
        or business_policy.get("render_profile")
        or ""
    ).strip().lower()
    if declared_profile in {"read", "view"}:
        declared_profile = "readonly"
    if declared_profile not in {"create", "edit", "readonly"}:
        declared_profile = ""
    # visible_profiles/readonly_profiles/required_profiles are form render-profile
    # semantics. Only a native form owns an implicit default render profile; a
    # list/tree column status is owned by layoutContract.listProfile and the native
    # tree (optional/column_invisible). Synthesizing an "edit" profile for it would
    # apply a form-only rule to a column the list authority already resolved, so an
    # undeclared profile stays undeclared for a non-form contract while the absolute
    # policy keys (visible/readonly/required/disabled) remain authoritative.
    if declared_profile:
        render_profile: str | None = declared_profile
    elif native_form:
        render_profile = "edit"
    else:
        render_profile = None
    status_contract = contract_v2.get("statusContract") if isinstance(contract_v2.get("statusContract"), dict) else {}
    widget_status = status_contract.get("widgetStatus") if isinstance(status_contract.get("widgetStatus"), list) else []
    form_widgets_by_field: dict[str, list[str]] = {}

    def collect_form_widgets(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                collect_form_widgets(item)
            return
        if not isinstance(value, dict):
            return
        node_type = str(value.get("containerType") or value.get("type") or "").strip().lower()
        if node_type == "field":
            field_code = str(value.get("fieldCode") or value.get("name") or value.get("field") or "").strip()
            widget_id = str(value.get("widgetId") or value.get("containerId") or "").strip()
            if field_code and widget_id:
                form_widgets_by_field.setdefault(field_code, []).append(widget_id)
        for key in ("children", "pages", "tabs", "nodes", "items"):
            collect_form_widgets(value.get(key))

    if native_form:
        collect_form_widgets(layout_contract.get("containerTree"))
        owned_widget_ids = {
            widget_id
            for widget_ids in form_widgets_by_field.values()
            for widget_id in widget_ids
        }
        widget_status = [
            row
            for row in widget_status
            if isinstance(row, dict) and str(row.get("widgetId") or "").strip() in owned_widget_ids
        ]
    by_widget: dict[str, list[dict[str, Any]]] = {}
    for row in widget_status:
        if not isinstance(row, dict):
            continue
        widget_id = str(row.get("widgetId") or "").strip()
        if widget_id:
            by_widget.setdefault(widget_id, []).append(row)

    # A native form's delivered layout is the structural authority for field
    # visibility.  A form-render-profile policy may tighten readonly/required
    # semantics, but it must not deliver a field hidden in the profile where
    # the delivered native status declares that field required: that pair is
    # unsatisfiable and would hand structure back to a second owner.  Field and
    # record permissions are carried by the permission surfaces
    # (globalStatus/auth), never by these render-profile policies, so this
    # guard cannot widen access or resurrect a natively hidden field: it only
    # refuses to *newly* hide a required, natively visible occurrence.
    native_required_widget_ids = (
        {
            str(row.get("widgetId") or "").strip()
            for row in widget_status
            if isinstance(row, dict) and row.get("required") is True
        }
        if native_form
        else set()
    )

    def apply_policy(row: dict[str, Any], policy: dict[str, Any]) -> None:
        keep_visible = str(row.get("widgetId") or "").strip() in native_required_widget_ids

        def merge_flag(key: str, value: bool) -> None:
            if key == "visible" and value is False and keep_visible:
                return
            if not tighten_only:
                row[key] = value
            elif key in {"readonly", "required"} and value:
                row[key] = True
            elif key == "visible" and not value:
                row[key] = False

        visible_profiles = policy.get("visible_profiles")
        if render_profile is not None and isinstance(visible_profiles, list) and visible_profiles:
            visible = render_profile in {str(item) for item in visible_profiles}
            if not tighten_only or not visible:
                merge_flag("visible", visible)
        readonly_profiles = policy.get("readonly_profiles")
        if render_profile is not None and isinstance(readonly_profiles, list) and readonly_profiles:
            merge_flag("readonly", render_profile in {str(item) for item in readonly_profiles})
        required_profiles = policy.get("required_profiles")
        if render_profile is not None and isinstance(required_profiles, list) and required_profiles:
            merge_flag("required", render_profile in {str(item) for item in required_profiles})
        for key in ("visible", "readonly", "required", "disabled"):
            value = policy.get(key)
            if isinstance(value, bool) and (
                not tighten_only
                or key in {"readonly", "required"}
                or (key == "visible" and value is False)
            ):
                merge_flag(key, value)
        row["auth"] = "none" if row.get("visible") is False else "read" if row.get("readonly") or row.get("disabled") else "edit"

    for field_name, policy in field_policies.items():
        if not isinstance(policy, dict):
            continue
        field_code = str(field_name or "").strip()
        if not field_code:
            continue
        widget_id = f"field.{field_code}"
        if native_form:
            rows = [
                row
                for occurrence_widget_id in form_widgets_by_field.get(field_code, [])
                for row in by_widget.get(occurrence_widget_id, [])
            ]
        else:
            rows = by_widget.get(widget_id)
        if not rows:
            if native_form:
                continue
            row = {
                "widgetId": widget_id,
                "visible": True,
                "readonly": False,
                "required": False,
                "disabled": False,
                "auth": "edit",
            }
            widget_status.append(row)
            rows = [row]
        for row in rows:
            apply_policy(row, policy)
    set_v2_widget_status(contract_v2, widget_status)


def snapshot_business_form_policy(source_contract: dict[str, Any]) -> tuple[dict[str, Any], list[Any], dict[str, Any]]:
    policy = source_contract.get("business_form_policy")
    if not isinstance(policy, dict):
        return {}, [], {}
    groups = source_contract.get("field_groups")
    field_policies = source_contract.get("field_policies")
    return (
        deepcopy(policy),
        deepcopy(groups) if isinstance(groups, list) else [],
        deepcopy(field_policies) if isinstance(field_policies, dict) else {},
    )


def restore_business_form_policy(
    source_contract: dict[str, Any],
    policy: dict[str, Any],
    field_policies: dict[str, Any],
) -> None:
    if policy:
        source_contract["business_form_policy"] = policy
    if field_policies:
        governed = source_contract.get("field_policies")
        source_contract["field_policies"] = {
            **(governed if isinstance(governed, dict) else {}),
            **field_policies,
        }


def ensure_native_layout_widget_status_visible(contract_v2: dict[str, Any]) -> None:
    layout_contract = contract_v2.get("layoutContract") if isinstance(contract_v2.get("layoutContract"), dict) else {}
    container_tree = layout_contract.get("containerTree") if isinstance(layout_contract.get("containerTree"), list) else []
    if not container_tree:
        return

    def modifier_true(value: Any) -> bool:
        if value is True or value == 1:
            return True
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes"}
        return False

    def node_invisible(node: dict[str, Any]) -> bool:
        if modifier_true(node.get("invisible")):
            return True
        attributes = node.get("attributes") if isinstance(node.get("attributes"), dict) else {}
        modifiers = node.get("modifiers") if isinstance(node.get("modifiers"), dict) else {}
        attribute_modifiers = attributes.get("modifiers") if isinstance(attributes.get("modifiers"), dict) else {}
        return any(
            modifier_true(value)
            for value in (
                attributes.get("invisible"),
                modifiers.get("invisible"),
                attribute_modifiers.get("invisible"),
            )
        )

    widget_visibility: dict[str, bool] = {}

    def walk(rows: list[Any]) -> None:
        for row in rows:
            if not isinstance(row, dict):
                continue
            node_type = str(row.get("type") or row.get("containerType") or "").strip().lower()
            if node_type == "field":
                widget_id = str(row.get("widgetId") or "").strip()
                if not widget_id:
                    field_name = str(row.get("name") or row.get("field") or "").strip()
                    widget_id = f"field.{field_name}" if field_name else ""
                if widget_id:
                    widget_visibility[widget_id] = not node_invisible(row)
            for key in ("children", "pages", "tabs", "nodes", "items"):
                children = row.get(key)
                if isinstance(children, list):
                    walk(children)

    walk(container_tree)
    if not widget_visibility:
        return
    status_contract = contract_v2.get("statusContract") if isinstance(contract_v2.get("statusContract"), dict) else {}
    widget_status = status_contract.get("widgetStatus") if isinstance(status_contract.get("widgetStatus"), list) else []
    seen: set[str] = set()
    for row in widget_status:
        if not isinstance(row, dict):
            continue
        widget_id = str(row.get("widgetId") or "").strip()
        if widget_id not in widget_visibility:
            continue
        seen.add(widget_id)
        if not widget_visibility[widget_id]:
            row["visible"] = False
            row["auth"] = "none"
        else:
            row["visible"] = True
        if widget_visibility[widget_id] and row.get("readonly") is True:
            row["auth"] = "read"
        elif widget_visibility[widget_id] and row.get("disabled") is not True:
            row["auth"] = "edit"
    for widget_id in sorted(set(widget_visibility) - seen):
        visible = widget_visibility[widget_id]
        widget_status.append({
            "widgetId": widget_id,
            "visible": visible,
            "readonly": False,
            "required": False,
            "disabled": False,
            "auth": "edit" if visible else "none",
        })
    set_v2_widget_status(contract_v2, widget_status)


def form_layout_governance(source_contract: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(source_contract, dict):
        return {}
    profile = source_contract.get("business_operation_profile")
    if not isinstance(profile, dict):
        return {}
    governance = profile.get("form_structure_governance")
    return governance if isinstance(governance, dict) else {}


def form_layout_governance_columns(source_contract: dict[str, Any] | None, title: str = "") -> int:
    governance = form_layout_governance(source_contract)
    return form_layout_columns_from_governance(governance, title)


def form_layout_columns_from_governance(governance: dict[str, Any] | None, title: str = "") -> int:
    if not isinstance(governance, dict):
        return 0
    group_columns = governance.get("group_columns") if isinstance(governance.get("group_columns"), dict) else {}
    columns = 0
    key = str(title or "").strip()
    if key:
        try:
            columns = int(group_columns.get(key) or 0)
        except (TypeError, ValueError):
            columns = 0
    if columns <= 0:
        try:
            columns = int(governance.get("form_columns") or 0)
        except (TypeError, ValueError):
            columns = 0
    return columns if columns > 0 else 0


def form_layout_group_visible_from_governance(governance: dict[str, Any] | None, title: str = "") -> bool:
    if not isinstance(governance, dict):
        return True
    group_visibility = governance.get("group_visibility") if isinstance(governance.get("group_visibility"), dict) else {}
    key = str(title or "").strip()
    if not key or key not in group_visibility:
        return True
    return bool(group_visibility.get(key))


def apply_form_layout_governance_to_group(
    node: dict[str, Any],
    title: str = "",
    *,
    source_contract: dict[str, Any] | None = None,
) -> None:
    if not isinstance(node, dict):
        return
    resolved_title = str(
        title
        or node.get("string")
        or node.get("label")
        or node.get("title")
        or node.get("name")
        or ""
    ).strip()
    columns = form_layout_governance_columns(source_contract, resolved_title)
    if columns <= 0:
        return
    node["cols"] = columns
    node["columns"] = columns
    attrs = node.get("attributes") if isinstance(node.get("attributes"), dict) else {}
    attrs["col"] = str(columns)
    node["attributes"] = attrs


def apply_business_config_form_groups(
    contract: dict[str, Any],
    governance: dict[str, Any],
    *,
    source_contract: dict[str, Any] | None = None,
) -> None:
    layout_contract = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    container_tree = layout_contract.get("containerTree") if isinstance(layout_contract.get("containerTree"), list) else []
    if not container_tree:
        return
    structure = contract.get("formStructureContract") if isinstance(contract.get("formStructureContract"), dict) else {}
    contract_field_roles = (
        structure.get("fieldRoles")
        if isinstance(structure.get("fieldRoles"), dict)
        else {}
    )
    field_semantic_roles = {
        str(name): str(role).strip().lower()
        for name, role in (
            governance.get("field_semantic_roles")
            if isinstance(governance.get("field_semantic_roles"), dict)
            else {}
        ).items()
        if str(name).strip() and str(role).strip()
    }
    def node_field_name(node: Any) -> str:
        if not isinstance(node, dict):
            return ""
        return str(node.get("name") or node.get("field") or node.get("fieldCode") or "").strip()

    def apply_product_field_roles(nodes: Any, parent_id: str = "native") -> None:
        for node in nodes if isinstance(nodes, list) else []:
            if not isinstance(node, dict):
                continue
            name = node_field_name(node)
            role = field_semantic_roles.get(name)
            existing_role = (
                node.get("formStructureRole")
                if isinstance(node.get("formStructureRole"), dict)
                else {}
            )
            authority_role = (
                contract_field_roles.get(name)
                if isinstance(contract_field_roles.get(name), dict)
                else {}
            )
            if role and structure.get("structureAuthority") == "container_tree":
                # Membership is derived from the existing tree occurrence.
                node["formStructureRole"] = {"role": role, "slot": parent_id, "group": parent_id}
            elif role and authority_role:
                # Slot/group remain the normalized structure authority, while
                # the governed semantic anchor owns the canonical product
                # role. Persist their merge in both carriers so the final wire
                # never exposes a node/fieldRoles split authority.
                merged_role = {**authority_role, "role": role}
                contract_field_roles[name] = deepcopy(merged_role)
                if existing_role:
                    node["formStructureRole"] = deepcopy(merged_role)
            for key in (*_CONTAINER_CHILD_KEYS, "widgetList"):
                apply_product_field_roles(node.get(key), str(node.get("containerId") or parent_id))

    apply_product_field_roles(container_tree)
    # Product intent may annotate native nodes, but it must not use field lists
    # to move them, manufacture groups, infer relation regions, or normalize
    # the tree a second time.  The effective parsed Odoo view is the structural
    # authority and has already been normalized by the assembler.
    return
