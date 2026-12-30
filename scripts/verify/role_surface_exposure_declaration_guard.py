#!/usr/bin/env python3
"""Generate and verify the divergence between menu-layer capability reachability
and the published navigation surface.

``ROLE_SURFACE_OVERRIDES`` (and the frontend navigation manifest) decide what a role
actually gets on the published navigation surface.  The menu XML ``groups``
declaration decides what the same role can reach at the menu/ACL layer.  For several
roles those two authorities deliberately disagree: the capability is reachable but the
entry is intentionally not registered on the release surface.

``config/frontend/role_surface_exposure_declarations_v1.json`` is a generated
projection of those facts, not a second editable declaration.  This guard recomputes
the projection and fails closed when source facts, generated content or consumers
drift apart.

The guard compares shipped declarations only. Menu and action groups come
from installed-module XML source, while the acceptance CSV supplies entry
identities. Native XML loading, upgrade and configured access are verified
against the actual database and never inferred from this report.
"""

from __future__ import annotations

import ast
import csv
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "addons/smart_construction_core/core_extension_policy_maps.py"
UNIVERSE_PATH = ROOT / "docs/product/frontend_business_entry_acceptance_v1.csv"
DECLARATIONS_PATH = ROOT / "config/frontend/role_surface_exposure_declarations_v1.json"
PUBLICATION_PATH = ROOT / "scripts/verify/baselines/formal_business_product_menu_policy_v1.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from addons.smart_core.core.navigation_entry_target import scene_route
from scripts.audit.build_role_authority_matrix import load_menu_and_action_facts
from scripts.verify.role_capability_group_authority_guard import group_graph, manifest_group_xml_paths

GROUP_SOURCE_PATHS = tuple(manifest_group_xml_paths())

SCHEMA_VERSION = "role-surface-exposure-declarations/v1"
DELIVERY_MODES = ("declared_whitelist", "capability_discover", "denied")
DELIVERED_FIELDS = ("primary_menu_xmlids", "role_home_menu_xmlids")
DEFAULT_MODULE = "smart_construction_core."


def _qualify(xmlid: str, default_module: str = DEFAULT_MODULE) -> str:
    value = str(xmlid).strip()
    if not value:
        return ""
    return value if "." in value else f"{default_module}{value}"


def load_group_graph(paths=GROUP_SOURCE_PATHS) -> dict[str, list[str]]:
    """Use the native manifest order and shared relation-command semantics."""
    return {group: sorted(edges) for group, edges in group_graph(list(paths)).items()}


def group_closure(group: str, graph: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    stack = [group]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, []))
    return seen


def load_role_policy(path=POLICY_PATH) -> dict:
    return _load_policy_map(path, "ROLE_SURFACE_OVERRIDES")


def load_role_identity_groups(path=POLICY_PATH) -> dict:
    return _load_policy_map(path, "ROLE_GROUPS_EXPLICIT")


def _load_policy_map(path, name: str) -> dict:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, dict):
                return value
    raise ValueError(f"{name} is missing")


def load_entry_universe(path=UNIVERSE_PATH, *, facts=None) -> tuple[list[dict], dict[str, str]]:
    """Use CSV identities only. External or missing source stays unresolved."""
    if facts is None:
        platform_paths = manifest_group_xml_paths(
            ROOT / "addons/smart_core/__manifest__.py",
        )
        facts = load_menu_and_action_facts([*platform_paths, *GROUP_SOURCE_PATHS])
    menus, actions = facts
    entries: list[dict] = []
    pending: dict[str, str] = {}
    with Path(path).open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            menu_xmlid = str(row.get("menu_xmlid") or "").strip()
            if not menu_xmlid:
                continue
            action_xmlid = str(row.get("action_xmlid") or "").strip()
            action = actions.get(action_xmlid)
            chain: list[dict] = []
            node = menu_xmlid
            seen: set[str] = set()
            while node and node not in seen and node in menus:
                seen.add(node)
                menu = menus[node]
                chain.append({"menu_xmlid": node, "groups": sorted(menu["groups"])})
                node = menu["parent"]
            if not chain or node or action is None:
                pending[menu_xmlid] = f"{menu_xmlid} / {action_xmlid}: native source incomplete"
                continue
            entries.append({"menu": menu_xmlid, "chain": list(reversed(chain)), "actions": sorted(action["groups"])})
    return entries, pending


def reachable_entries(principals, closures: dict[str, set[str]], entries) -> set[str]:
    capability = set()
    for group in principals:
        capability |= closures.get(_qualify(group), set())
    reachable: set[str] = set()
    for entry in entries:
        ok = True
        for layer in entry.get("chain") or []:
            declared = {_qualify(item) for item in (layer.get("groups") or []) if str(item).strip()}
            if declared and not (declared & capability):
                ok = False
                break
        if ok:
            actions = {_qualify(item) for item in (entry.get("actions") or []) if str(item).strip()}
            if actions and not (actions & capability):
                ok = False
        if ok:
            reachable.add(entry["menu"])
    return reachable


def delivered_surface(role_policy: dict, universe: set[str]) -> set[str]:
    declared = {
        str(item).strip()
        for field in DELIVERED_FIELDS
        for item in (role_policy.get(field) or [])
        if str(item).strip()
    }
    denied = {str(item).strip() for item in (role_policy.get("denied_menu_xmlids") or [])}
    return (declared - denied) & universe


def delivery_mode(role_policy: dict) -> str:
    if role_policy.get("deny_all_navigation"):
        return "denied"
    if role_policy.get("discover_installed_capabilities"):
        return "capability_discover"
    return "declared_whitelist"


def _qualified_groups(groups) -> list[str]:
    return sorted({
        _qualify(group)
        for group in (groups or ())
        if str(group).strip()
    })


def _delivery_rationale(mode: str) -> str:
    if mode == "capability_discover":
        return "能力发现模式：发布入口由角色能力闭包和发布策略共同裁决。"
    if mode == "denied":
        return "角色策略禁止全部导航：组可达的验收入口登记为未交付。"
    return "显式白名单模式：发布入口与角色能力可达面的差异由事实生成。"


def build_declarations(
    policy: dict,
    role_groups: dict,
    entries,
    pending,
    closures,
    scene_targets,
) -> dict:
    """Project role visibility from the current source facts."""
    universe = {entry["menu"] for entry in entries}
    roles: dict[str, dict] = {}
    excluded_roles: dict[str, str] = {}
    role_reach: dict[str, set[str]] = {}
    reachability_roles: list[str] = []

    for role, role_policy in policy.items():
        groups = _qualified_groups(role_groups.get(role))
        if not groups:
            raise ValueError(f"{role}: a product role identity group is required")
        unknown = [group for group in groups if group not in closures]
        if len(unknown) == len(groups):
            excluded_roles[role] = (
                "角色身份组不在仓库可静态解析的组图中，不参与能力-交付分歧计算："
                + ", ".join(unknown)
            )
            continue

        mode = delivery_mode(role_policy)
        reachable = reachable_entries(groups, closures, entries)
        delivered = delivered_surface(role_policy, universe)
        if mode == "capability_discover":
            narrowed = set()
        elif mode == "denied":
            narrowed = reachable
        else:
            narrowed = reachable - delivered
        beyond = delivered - reachable

        roles[role] = {
            "label": str(role_policy.get("label") or role),
            "delivery_mode": mode,
            "identity_groups": groups,
            "identity_evidence": (
                "由产品角色身份绑定与角色组 XML 的 implied_ids 关系生成："
                + ", ".join(groups)
            ),
            "rationale": _delivery_rationale(mode),
            "capability_reachable_not_delivered": sorted(narrowed),
            "delivered_without_declared_capability": sorted(beyond),
            "delivered_without_declared_capability_reason": (
                "发布策略声明了角色能力闭包之外的入口，需回到角色授权事实处理。"
                if beyond else ""
            ),
        }
        role_reach[role] = reachable
        reachability_roles.append(role)

    reachable_by_any_role: set[str] = set()
    for role in reachability_roles:
        reachable_by_any_role |= role_reach[role]
    reachable_by_no_role = sorted(universe - reachable_by_any_role)

    action_menus = set(universe) | set(pending)
    non_action_entries = {}
    for menu in sorted(scene_targets):
        if menu in action_menus:
            continue
        target = scene_targets.get(menu) or {}
        scene_key = str(target.get("scene_key") or "").strip()
        route = str(target.get("route") or "").strip()
        if not scene_key or not route:
            raise ValueError(f"{menu}: scene target requires scene_key and route")
        non_action_entries[menu] = {
            "scene_key": scene_key,
            "route": route,
            "entry_target_type": "scene",
            "delivery_bucket": "released_product_policy",
            "reason": (
                "发布导航将该菜单声明为 scene 交付；该菜单没有动作验收行，"
                "因此作为正式场景入口交付。"
            ),
            "evidence": (
                "formal_business_product_menu_policy_v1.json#products.construction.standard; "
                f"action_rows={len(entries)}; "
                f"scene_rows={len(non_action_entries)}"
            ),
        }

    role_group_sources = [
        str(Path(path).relative_to(ROOT))
        for path in GROUP_SOURCE_PATHS
    ]
    declarations = {
        "schema_version": SCHEMA_VERSION,
        "generated_by": "make contract.product_menu.generate",
        "authority": {
            "entry_universe": str(UNIVERSE_PATH.relative_to(ROOT)),
            "role_policy": str(POLICY_PATH.relative_to(ROOT)),
            "role_identity_groups": str(POLICY_PATH.relative_to(ROOT)) + "#ROLE_GROUPS_EXPLICIT",
            "role_group_sources": role_group_sources,
            "surface_manifest": str(PUBLICATION_PATH.relative_to(ROOT)),
        },
        "policy": (
            "角色可见面由角色策略、原生组闭包、动作验收清单和发布导航事实生成。"
            "禁止手工维护角色名单、身份组、交付模式或窄化入口。"
        ),
        "excluded_roles": excluded_roles,
        "roles": roles,
        "capability_reachable_by_no_role": reachable_by_no_role,
        "capability_reachable_by_no_role_reason": (
            "当前全部动作验收入口均至少可由一个仓库内角色身份组到达。"
            if not reachable_by_no_role
            else "以下动作验收入口无法由任何仓库内角色身份组到达："
            + ", ".join(reachable_by_no_role)
        ),
        "authority_pending_entries": dict(sorted(pending.items())),
        "authority_pending_reason": (
            "当前动作验收入口的角色授权均已解析。"
            if not pending
            else f"{len(pending)} 个动作验收入口缺少可解析的角色授权。"
        ),
        "non_action_delivery_entries": non_action_entries,
        "non_action_delivery_reason": (
            "非动作交付入口由正式发布策略中的场景目标 "
            "与动作验收入口清单的差集生成。"
        ),
    }
    return declarations


def validate(declarations: dict, policy: dict, entries, pending, closures) -> list[str]:
    errors: list[str] = []

    if not isinstance(declarations, dict):
        return ["declaration file must be a JSON object"]
    version = declarations.get("schema_version")
    if version != SCHEMA_VERSION:
        errors.append(f"schema_version={version!r} expected={SCHEMA_VERSION!r}")

    roles = declarations.get("roles")
    excluded = declarations.get("excluded_roles") or {}
    if not isinstance(roles, dict):
        return errors + ["declarations.roles must be an object"]
    if not isinstance(excluded, dict):
        return errors + ["declarations.excluded_roles must be an object"]

    covered = set(roles) | set(excluded)
    missing = sorted(set(policy) - covered)
    unknown = sorted(covered - set(policy))
    if missing:
        errors.append(f"policy roles missing from declarations={missing}")
    if unknown:
        errors.append(f"declared roles not present in policy={unknown}")

    universe = {entry["menu"] for entry in entries}
    if len(entries) != len(universe):
        errors.append("acceptance universe contains duplicate menu_xmlid rows")

    declared_pending = declarations.get("authority_pending_entries")
    if not isinstance(declared_pending, dict):
        errors.append("authority_pending_entries must be an object")
        declared_pending = {}
    if set(declared_pending) != set(pending):
        errors.append(
            "authority_pending_entries drift "
            f"missing={sorted(set(pending) - set(declared_pending))} "
            f"unexpected={sorted(set(declared_pending) - set(pending))}"
        )
    if set(declared_pending) & universe:
        errors.append("authority_pending_entries overlaps the resolved entry universe")

    reachability_roles: list[str] = []
    role_reach: dict[str, set[str]] = {}
    for role in sorted(roles):
        row = roles[role] or {}
        if not isinstance(row, dict):
            errors.append(f"{role}: role declaration must be an object")
            continue
        reason = str(row.get("rationale") or "").strip()
        if not reason:
            errors.append(f"{role}: rationale is required")
        identity = row.get("identity_groups") or []
        if not identity:
            errors.append(f"{role}: identity_groups is required")
            continue
        unknown_groups = [group for group in identity if _qualify(group) not in closures]
        if unknown_groups:
            errors.append(f"{role}: identity groups unresolvable={unknown_groups}")
            continue

        mode = row.get("delivery_mode")
        if mode not in DELIVERY_MODES:
            errors.append(f"{role}: delivery_mode={mode!r} not in {list(DELIVERY_MODES)}")
            continue
        role_policy = policy.get(role) or {}
        discover = bool(role_policy.get("discover_installed_capabilities"))
        deny_all = bool(role_policy.get("deny_all_navigation"))
        if mode == "capability_discover" and not discover:
            errors.append(f"{role}: capability_discover but discover_installed_capabilities is false")
        if mode != "capability_discover" and discover:
            errors.append(f"{role}: discover_installed_capabilities is true but delivery_mode={mode}")
        if mode == "denied" and not deny_all:
            errors.append(f"{role}: denied but deny_all_navigation is false")
        if mode != "denied" and deny_all:
            errors.append(f"{role}: deny_all_navigation is true but delivery_mode={mode}")

        reachable = reachable_entries(identity, closures, entries)
        delivered = delivered_surface(role_policy, universe)
        role_reach[role] = reachable
        reachability_roles.append(role)

        declared_narrowed = {str(item).strip() for item in row.get("capability_reachable_not_delivered") or []}
        declared_beyond = {str(item).strip() for item in row.get("delivered_without_declared_capability") or []}
        for label, values in (("capability_reachable_not_delivered", declared_narrowed), ("delivered_without_declared_capability", declared_beyond)):
            outside = sorted(value for value in values if value not in universe)
            if outside:
                errors.append(f"{role}: {label} outside the acceptance universe={outside}")
        if declared_narrowed & delivered:
            errors.append(f"{role}: narrowed/delivered overlap={sorted(declared_narrowed & delivered)}")

        if mode == "capability_discover":
            expected_narrowed: set[str] = set()
            if not delivered <= reachable:
                errors.append(f"{role}: delivered surface outside capability reach={sorted(delivered - reachable)}")
        elif mode == "denied":
            expected_narrowed = reachable
            if delivered:
                errors.append(f"{role}: denied role still delivers={sorted(delivered)}")
        else:
            expected_narrowed = reachable - delivered
        if declared_narrowed != expected_narrowed:
            errors.append(
                f"{role}: capability_reachable_not_delivered drift "
                f"undeclared={sorted(expected_narrowed - declared_narrowed)} "
                f"stale={sorted(declared_narrowed - expected_narrowed)}"
            )
        expected_beyond = delivered - reachable
        if declared_beyond != expected_beyond:
            errors.append(
                f"{role}: delivered_without_declared_capability drift "
                f"undeclared={sorted(expected_beyond - declared_beyond)} "
                f"stale={sorted(declared_beyond - expected_beyond)}"
            )

    union: set[str] = set()
    for role in reachability_roles:
        union |= role_reach[role]
    declared_no_role = {str(item).strip() for item in declarations.get("capability_reachable_by_no_role") or []}
    expected_no_role = universe - union
    if declared_no_role != expected_no_role:
        errors.append(
            "capability_reachable_by_no_role drift "
            f"undeclared={sorted(expected_no_role - declared_no_role)} "
            f"stale={sorted(declared_no_role - expected_no_role)}"
        )
    return errors


def generated_declarations(publication=None) -> dict:
    policy = load_role_policy()
    role_groups = load_role_identity_groups()
    entries, pending = load_entry_universe()
    graph = load_group_graph()
    closures = {group: group_closure(group, graph) for group in graph}
    if publication is None:
        publication = json.loads(PUBLICATION_PATH.read_text(encoding="utf-8"))
    for row in publication.get("role_catalog", {}).get("default_roles", []):
        role_groups.setdefault(row["role_code"], row.get("group_xmlids") or ())
    product, = (
        entry for entry in publication["products"]
        if entry.get("product_key") == "construction.standard"
    )
    scene_targets = {
        entry["menu_xmlid"]: {
            "scene_key": entry["target_scene_key"],
            "route": scene_route(entry["target_scene_key"]),
        }
        for group in product["menu_groups"]
        for entry in group["menus"]
        if entry.get("enabled") and entry.get("release_state") in {"released", "preview"}
        and entry.get("entry_target_policy") == "scene_entry"
    }
    declarations = build_declarations(
        policy,
        role_groups,
        entries,
        pending,
        closures,
        scene_targets,
    )
    errors = validate(declarations, policy, entries, pending, closures)
    if errors:
        raise ValueError("role surface facts do not produce a valid projection: " + "; ".join(errors))
    return declarations


def main() -> int:
    declarations = json.loads(DECLARATIONS_PATH.read_text(encoding="utf-8"))
    policy = load_role_policy()
    entries, pending = load_entry_universe()
    graph = load_group_graph()
    closures = {group: group_closure(group, graph) for group in graph}
    errors = validate(declarations, policy, entries, pending, closures)
    expected = generated_declarations()
    if declarations != expected:
        errors.append(
            "generated role surface projection drift; "
            "run make contract.product_menu.generate"
        )
    if errors:
        print("[role_surface_exposure_declaration_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 2
    narrowed = sum(
        len((row or {}).get("capability_reachable_not_delivered") or [])
        for row in (declarations.get("roles") or {}).values()
    )
    print(
        "[role_surface_exposure_declaration_guard] PASS "
        f"roles={len(declarations.get('roles') or {})} "
        f"excluded={len(declarations.get('excluded_roles') or {})} "
        f"universe={len(entries)} pending={len(pending)} "
        f"narrowed={narrowed} no_role={len(declarations.get('capability_reachable_by_no_role') or [])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
