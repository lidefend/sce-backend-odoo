# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Dict, List

from odoo.addons.smart_core.core.navigation_entry_target import build_scene_entry_target
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first

# The platform owns one landing surface that is always authorized for an
# authenticated principal.  A role policy may declare a richer ordered candidate
# list, but the platform-safe landing stays the guaranteed terminal candidate so
# the first hop can never be sent to a scene the published route authority does
# not grant.
PLATFORM_SAFE_LANDING_SCENE = "workspace.home"

ROLE_SURFACE_MAP = {
    "restricted": {
        "label": "Restricted User",
        "landing_scene_candidates": ["workspace.home"],
        "menu_xmlids": [],
        "deny_all_navigation": True,
    },
    "system_admin": {
        "label": "Platform Administrator",
        "exclusive_surface": True,
        "landing_scene_candidates": ["workspace.home"],
        "discover_installed_capabilities": True,
        "system_configuration_visible": True,
        "deny_all_navigation": False,
        "menu_xmlids": [],
        "primary_menu_xmlids": [],
        "role_home_menu_xmlids": [],
        "contextual_menu_xmlids": [],
        "admin_menu_xmlids": [],
        "denied_menu_xmlids": [],
    },
    "owner": {
        "label": "Owner",
        "landing_scene_candidates": ["workspace.home", "portal.dashboard"],
        "menu_xmlids": [],
    },
    "pm": {
        "label": "Project Manager",
        "landing_scene_candidates": ["workspace.home", "portal.dashboard"],
        "menu_xmlids": [],
        "menu_blocklist_xmlids": [],
    },
    "finance": {
        "label": "Finance",
        "landing_scene_candidates": ["workspace.home", "portal.dashboard"],
        "menu_xmlids": [],
    },
    "executive": {
        "label": "Executive",
        "landing_scene_candidates": ["workspace.home", "portal.dashboard"],
        "menu_xmlids": [],
    },
}

# Bootstrap defaults only.  The released runtime always supplies the role
# catalog through the ``smart_core_identity_profile`` extension hook, which
# projects the versioned product contract (``role_catalog``).  These literals
# exist so a standalone kernel install still resolves fail-closed instead of
# raising; they are never the delivered product role policy and they are
# asserted against the contract by the role-catalog alignment guard.
ROLE_GROUPS_EXPLICIT = {
    "system_admin": {"smart_core.group_smart_core_admin"},
    "executive": set(),
    "pm": set(),
    "finance": set(),
}

ROLE_GROUPS_CAPABILITY_FALLBACK = {
    "pm": set(),
    "finance": set(),
}

ROLE_PRECEDENCE = ("system_admin", "executive", "pm", "finance")
# Roles that are not part of the ordering but still grant a first-class
# capability surface; roles that only act as a capability fallback; and the
# synthetic role used when real groups match no declared role.
BOOTSTRAP_CAPABILITY_ROLE_CODES: tuple = ()
BOOTSTRAP_CAPABILITY_FALLBACK_ORDER: tuple = ()
BOOTSTRAP_SYNTHETIC_ROLE_CODES: tuple = ("restricted",)
SOURCE_KIND = "role_identity_surface_projection"
SOURCE_AUTHORITIES = ("res.groups", "smart_core_identity_profile", "nav_scene_candidates")
NO_BUSINESS_FACT_AUTHORITY = True


class IdentityResolver:
    SOURCE_KIND = SOURCE_KIND
    SOURCE_AUTHORITIES = SOURCE_AUTHORITIES
    NO_BUSINESS_FACT_AUTHORITY = NO_BUSINESS_FACT_AUTHORITY

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": "identity_resolver",
        }

    def __init__(self, env=None):
        self._env = env
        self._role_surface_map = ROLE_SURFACE_MAP
        self._role_groups_explicit = ROLE_GROUPS_EXPLICIT
        self._role_groups_capability_fallback = ROLE_GROUPS_CAPABILITY_FALLBACK
        self._role_precedence = ROLE_PRECEDENCE
        self._capability_fallback_order = BOOTSTRAP_CAPABILITY_FALLBACK_ORDER
        self._capability_role_codes = BOOTSTRAP_CAPABILITY_ROLE_CODES
        self._synthetic_role_codes = BOOTSTRAP_SYNTHETIC_ROLE_CODES
        self._role_meta = {}
        self._principal_role_codes = ()
        self._principal_primary_menu_xmlids = ()
        profile = self._load_extension_identity_profile()
        if not isinstance(profile, dict):
            return
        role_surface_map = profile.get("role_surface_map")
        if isinstance(role_surface_map, dict) and role_surface_map:
            self._role_surface_map = role_surface_map
        principal_menus = profile.get("principal_primary_menu_xmlids")
        if isinstance(principal_menus, (tuple, list)):
            self._principal_primary_menu_xmlids = tuple(
                item.strip() for item in principal_menus if isinstance(item, str) and item.strip()
            )
        role_groups_explicit = profile.get("role_groups_explicit")
        if isinstance(role_groups_explicit, dict):
            self._role_groups_explicit = {
                str(role): {str(group) for group in (groups or []) if str(group).strip()}
                for role, groups in role_groups_explicit.items()
                if str(role).strip()
            }
        role_groups_capability_fallback = profile.get("role_groups_capability_fallback")
        if isinstance(role_groups_capability_fallback, dict):
            self._role_groups_capability_fallback = {
                str(role): {str(group) for group in (groups or []) if str(group).strip()}
                for role, groups in role_groups_capability_fallback.items()
                if str(role).strip()
            }
        role_precedence = profile.get("role_precedence")
        if isinstance(role_precedence, (tuple, list)) and role_precedence:
            normalized = tuple(str(item).strip() for item in role_precedence if str(item).strip())
            if normalized:
                self._role_precedence = normalized
        # The capability order, capability roles and synthetic fallback role
        # are contract data too.  They default to whatever the provider
        # declared, so the resolver never hard-codes a product role name or a
        # role count: a runtime that extends the catalog is picked up here
        # without a code change.
        self._capability_fallback_order = tuple(self._role_groups_capability_fallback)
        capability_fallback_order = profile.get("capability_fallback_order")
        if isinstance(capability_fallback_order, (tuple, list)):
            normalized_order = tuple(str(item).strip() for item in capability_fallback_order if str(item).strip())
            if normalized_order:
                self._capability_fallback_order = normalized_order
        self._capability_role_codes = tuple(
            role for role in self._role_groups_explicit if role not in self._role_precedence
        )
        capability_role_codes = profile.get("capability_role_codes")
        if isinstance(capability_role_codes, (tuple, list)):
            self._capability_role_codes = tuple(
                str(item).strip() for item in capability_role_codes if str(item).strip()
            )
        self._synthetic_role_codes = BOOTSTRAP_SYNTHETIC_ROLE_CODES
        synthetic_role_codes = profile.get("synthetic_role_codes")
        if isinstance(synthetic_role_codes, (tuple, list)):
            normalized_synthetic = tuple(str(item).strip() for item in synthetic_role_codes if str(item).strip())
            if normalized_synthetic:
                self._synthetic_role_codes = normalized_synthetic
        role_meta = profile.get("role_meta")
        self._role_meta = (
            {str(role): dict(meta) for role, meta in role_meta.items() if isinstance(meta, dict)}
            if isinstance(role_meta, dict)
            else {}
        )
        principal_role_codes = profile.get("principal_role_codes")
        if isinstance(principal_role_codes, (tuple, list)):
            self._principal_role_codes = tuple(
                str(role).strip()
                for role in principal_role_codes
                if str(role).strip()
            )

    def _load_extension_identity_profile(self):
        if self._env is None:
            return None
        return call_extension_hook_first(self._env, "smart_core_identity_profile", self._env)

    def user_group_xmlids(self, user) -> set:
        ext_map = user.groups_id.sudo().get_external_id()
        return {xml for xml in ext_map.values() if xml}

    def assigned_role_codes(self, user_xmlids: set) -> List[str]:
        """All actual declared memberships, before exclusive display selection.

        Capability consumers need membership facts, not the primary display role.
        No role hierarchy, name inference or synthetic fallback grants membership.
        """
        order = dict.fromkeys((*self._role_precedence, *self._role_groups_explicit,
                               *self._role_groups_capability_fallback))
        return [role for role in order if (
            set(self._role_groups_explicit.get(role) or ())
            | set(self._role_groups_capability_fallback.get(role) or ())
        ) & user_xmlids]

    def resolve_role_code_with_evidence(self, user_xmlids: set) -> tuple[str, dict]:
        role_codes, evidence = self.resolve_role_codes_with_evidence(user_xmlids)
        return role_codes[0], evidence

    def resolve_role_codes_with_evidence(self, user_xmlids: set) -> tuple[List[str], dict]:
        explicit_hits: Dict[str, List[str]] = {}
        for role in self._role_precedence:
            hits = sorted((self._role_groups_explicit.get(role) or set()) & user_xmlids)
            if hits:
                explicit_hits[role] = hits
        if explicit_hits:
            surface_roles = [role for role in self._role_precedence if role in explicit_hits]
            dominant_role = next(
                (role for role in surface_roles if self._role_is_exclusive_surface(role)),
                "",
            )
            if dominant_role:
                surface_roles = [dominant_role]
            role_codes = [
                role
                for role in self._role_precedence
                if role in explicit_hits and self._role_is_identity_role(role)
            ] or surface_roles
            return role_codes, {
                "source": "explicit",
                "primary_role": role_codes[0],
                "effective_roles": role_codes,
                "surface_roles": surface_roles,
                "matched_groups": explicit_hits[role_codes[0]],
                "matched_groups_by_role": explicit_hits,
            }

        for capability_role in self._capability_role_codes:
            capability_hits = sorted(
                (self._role_groups_explicit.get(capability_role) or set()) & user_xmlids
            )
            if capability_hits:
                return [capability_role], {
                    "source": "capability_role",
                    "primary_role": capability_role,
                    "effective_roles": [capability_role],
                    "matched_groups": capability_hits,
                    "matched_groups_by_role": {capability_role: capability_hits},
                }

        capability_fallback_hits: Dict[str, List[str]] = {}
        for role in self._capability_fallback_order:
            hits = sorted((self._role_groups_capability_fallback.get(role) or set()) & user_xmlids)
            if hits:
                capability_fallback_hits[role] = hits
        if capability_fallback_hits:
            surface_roles = [role for role in self._capability_fallback_order if role in capability_fallback_hits]
            role_codes = [role for role in surface_roles if self._role_is_identity_role(role)] or surface_roles
            return role_codes, {
                "source": "capability_fallback",
                "primary_role": role_codes[0],
                "effective_roles": role_codes,
                "surface_roles": surface_roles,
                "matched_groups": capability_fallback_hits[role_codes[0]],
                "matched_groups_by_role": capability_fallback_hits,
            }

        terminal_role = self._synthetic_role_codes[0] if self._synthetic_role_codes else "restricted"
        return [terminal_role], {
            "source": "no_authoritative_role",
            "primary_role": terminal_role,
            "effective_roles": [terminal_role],
            "matched_groups": [],
            "matched_groups_by_role": {},
        }

    def resolve_role_code(self, user_xmlids: set) -> str:
        role_code, _ = self.resolve_role_code_with_evidence(user_xmlids)
        return role_code

    def _pick_landing_scene(
        self,
        scene_candidates: List[str],
        scene_keys: set,
        prefer_platform_safe: bool = False,
    ) -> str:
        candidates = [
            str(candidate or "").strip()
            for candidate in (scene_candidates or [])
            if str(candidate or "").strip()
        ]
        # The workbench is the stable landing whenever it is available. Other
        # declared candidates may win only when the workbench was not delivered
        # (for example, while the user is still inside enterprise setup).
        if prefer_platform_safe:
            return PLATFORM_SAFE_LANDING_SCENE
        if PLATFORM_SAFE_LANDING_SCENE not in candidates:
            candidates.append(PLATFORM_SAFE_LANDING_SCENE)
        for candidate in candidates:
            if candidate in scene_keys:
                return candidate
        return PLATFORM_SAFE_LANDING_SCENE

    def _role_is_exclusive_surface(self, role_code: str) -> bool:
        """True when the role owns the surface to the exclusion of the others.

        Declared by the contract role catalog when present, otherwise by the
        provider's role surface declaration.  This is presentation ordering
        only; it never widens or narrows real group visibility.
        """
        meta = self._role_meta.get(role_code)
        if isinstance(meta, dict) and "exclusive_surface" in meta:
            return meta.get("exclusive_surface") is True
        return bool((self._role_surface_map.get(role_code) or {}).get("exclusive_surface"))

    def _role_is_identity_role(self, role_code: str) -> bool:
        """True when the role may be reported as the principal's identity."""
        meta = self._role_meta.get(role_code)
        if isinstance(meta, dict) and "identity_role" in meta:
            return meta.get("identity_role") is not False
        return (self._role_surface_map.get(role_code) or {}).get("identity_role", True) is not False

    def _principal_identity_role_codes(self) -> list[str]:
        """Return the declared active assignments in product priority order.

        Product extensions may expose only the current principal's active
        business-role assignments here.  They own the assignment facts; this
        kernel consumes them for display identity and never treats them as a
        replacement for effective group permissions.
        """
        configured = set(self._principal_role_codes)
        if not configured:
            return []
        known = (
            set(self._role_surface_map)
            | set(self._role_groups_explicit)
            | set(self._role_meta)
        )
        ordered = [
            role for role in self._role_precedence
            if role in configured and role in known
        ]
        ordered.extend(
            role for role in sorted(configured & known)
            if role not in ordered
        )
        return ordered

    @property
    def terminal_role_code(self) -> str:
        """The declared synthetic role a principal without a role resolves to."""
        return self._synthetic_role_codes[0] if self._synthetic_role_codes else "restricted"

    def _merge_role_meta(self, role_code: str, role_meta: dict, role_surface_overrides: dict | None) -> dict:
        merged = dict(self._role_meta.get(role_code) or {})
        merged.update(role_meta or {})
        if not isinstance(role_surface_overrides, dict):
            return merged
        role_override = role_surface_overrides.get(role_code)
        if not isinstance(role_override, dict):
            return merged
        for field in (
            "landing_scene_candidates",
            "menu_xmlids",
            "primary_menu_xmlids",
            "role_home_menu_xmlids",
            "contextual_menu_xmlids",
            "admin_menu_xmlids",
            "denied_menu_xmlids",
            "contextual_action_authorities",
            "admin_action_authorities",
            "denied_action_authorities",
            "menu_blocklist_xmlids",
            "action_blocklist_xmlids",
            "model_blocklist",
            "model_prefix_blocklist",
            "group_key_blocklist",
        ):
            value = role_override.get(field)
            if isinstance(value, list):
                merged[field] = value
        label = role_override.get("label")
        if isinstance(label, str) and label.strip():
            merged["label"] = label.strip()
        if isinstance(role_override.get("deny_all_navigation"), bool):
            merged["deny_all_navigation"] = role_override["deny_all_navigation"]
        for field in (
            "discover_installed_capabilities",
            "system_configuration_visible",
        ):
            if isinstance(role_override.get(field), bool):
                merged[field] = role_override[field]
        return merged

    @staticmethod
    def _ordered_union(role_metas: List[dict], field: str) -> list:
        merged = []
        for role_meta in role_metas:
            for item in role_meta.get(field) or []:
                if item not in merged:
                    merged.append(item)
        return merged

    @staticmethod
    def _ordered_intersection(role_metas: List[dict], field: str) -> list:
        if not role_metas:
            return []
        common = list(role_metas[0].get(field) or [])
        for role_meta in role_metas[1:]:
            values = role_meta.get(field) or []
            common = [item for item in common if item in values]
        return common

    def _merge_effective_role_metas(
        self,
        surface_role_codes: List[str],
        role_surface_overrides: dict | None,
        identity_role_codes: List[str] | None = None,
        primary_role_code: str = "",
    ) -> dict:
        role_metas = []
        restricted_meta = self._role_surface_map.get(self.terminal_role_code) or {}
        for role_code in surface_role_codes:
            base = self._role_surface_map.get(role_code) or restricted_meta
            role_metas.append(self._merge_role_meta(role_code, base, role_surface_overrides))

        allow_fields = (
            "landing_scene_candidates",
            "menu_xmlids",
            "primary_menu_xmlids",
            "role_home_menu_xmlids",
            "contextual_menu_xmlids",
            "admin_menu_xmlids",
            "contextual_action_authorities",
            "admin_action_authorities",
        )
        deny_fields = (
            "denied_menu_xmlids",
            "denied_action_authorities",
            "menu_blocklist_xmlids",
            "action_blocklist_xmlids",
            "model_blocklist",
            "model_prefix_blocklist",
            "group_key_blocklist",
        )
        merged = {field: self._ordered_union(role_metas, field) for field in allow_fields}
        merged.update({field: self._ordered_intersection(role_metas, field) for field in deny_fields})
        identity_role_codes = identity_role_codes or surface_role_codes
        labels = []
        labels_by_role = {}
        for role_code in identity_role_codes:
            base = self._role_surface_map.get(role_code) or restricted_meta
            identity_meta = self._merge_role_meta(role_code, base, role_surface_overrides)
            label = str(identity_meta.get("label") or role_code).strip()
            labels.append(label)
            labels_by_role[role_code] = label
        resolved_primary = (
            primary_role_code
            if primary_role_code in labels_by_role
            else identity_role_codes[0] if identity_role_codes else ""
        )
        merged["label"] = labels_by_role.get(resolved_primary, "")
        merged["role_labels"] = labels
        merged["deny_all_navigation"] = bool(role_metas) and all(
            bool(role_meta.get("deny_all_navigation")) for role_meta in role_metas
        )
        merged["discover_installed_capabilities"] = any(
            bool(role_meta.get("discover_installed_capabilities")) for role_meta in role_metas
        )
        merged["system_configuration_visible"] = any(
            bool(role_meta.get("system_configuration_visible")) for role_meta in role_metas
        )
        return merged

    def _walk_nav_nodes(self, nodes):
        for node in nodes or []:
            if isinstance(node, dict):
                yield node
                children = node.get("children")
                if isinstance(children, list):
                    for child in self._walk_nav_nodes(children):
                        yield child

    def _index_nav_by_xmlid(self, nodes) -> Dict[str, dict]:
        indexed = {}
        for node in self._walk_nav_nodes(nodes):
            xmlid = node.get("xmlid") or (node.get("meta") or {}).get("menu_xmlid")
            if xmlid and xmlid not in indexed:
                indexed[xmlid] = node
        return indexed

    def _extract_scene_key_from_route(self, route: str) -> str:
        normalized_route = str(route or "").strip()
        if not normalized_route.startswith("/s/"):
            return ""
        candidate = normalized_route.split("?", 1)[0].strip()
        return candidate.replace("/s/", "", 1).strip()

    def _collect_nav_scene_candidates(self, nodes, scene_keys: set) -> List[str]:
        available_scene_keys = {str(item or "").strip() for item in (scene_keys or set()) if str(item or "").strip()}
        collected: List[str] = []
        seen = set()

        def _push(scene_key: str):
            normalized = str(scene_key or "").strip()
            if not normalized or normalized in seen:
                return
            if available_scene_keys and normalized not in available_scene_keys:
                return
            seen.add(normalized)
            collected.append(normalized)

        for node in self._walk_nav_nodes(nodes):
            meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
            target = node.get("target") if isinstance(node.get("target"), dict) else {}
            entry_target = node.get("entry_target") if isinstance(node.get("entry_target"), dict) else {}
            for candidate in (
                meta.get("scene_key"),
                target.get("scene_key"),
                entry_target.get("scene_key"),
                self._extract_scene_key_from_route(meta.get("route") or ""),
                self._extract_scene_key_from_route(target.get("route") or ""),
                self._extract_scene_key_from_route(entry_target.get("route") or ""),
            ):
                _push(candidate)
        return collected

    def _merge_scene_candidates(self, base_candidates: List[str], nav_tree: list, scene_keys: set) -> List[str]:
        merged: List[str] = []
        seen = set()

        def _push(scene_key: str):
            normalized = str(scene_key or "").strip()
            if not normalized or normalized in seen:
                return
            seen.add(normalized)
            merged.append(normalized)

        available_scene_keys = sorted({str(item or "").strip() for item in (scene_keys or set()) if str(item or "").strip()})
        for scene_key in base_candidates or []:
            _push(scene_key)
        for scene_key in self._collect_nav_scene_candidates(nav_tree, scene_keys):
            _push(scene_key)
        for scene_key in available_scene_keys:
            _push(scene_key)
        return merged

    def build_role_surface(
        self,
        user_xmlids: set,
        nav_tree: list,
        scene_keys: set,
        role_surface_overrides: dict | None = None,
    ) -> dict:
        role_codes, role_evidence = self.resolve_role_codes_with_evidence(user_xmlids)
        assigned_identity_roles = self._principal_identity_role_codes()
        identity_role_codes = assigned_identity_roles or role_codes
        role_code = identity_role_codes[0]
        role_evidence["primary_role"] = role_code
        if assigned_identity_roles:
            role_evidence["assigned_role_codes"] = list(assigned_identity_roles)
        surface_role_codes = list(role_evidence.get("surface_roles") or role_codes)
        role_meta = self._merge_effective_role_metas(
            surface_role_codes,
            role_surface_overrides,
            identity_role_codes=identity_role_codes,
            primary_role_code=role_code,
        )
        scene_candidates = self._merge_scene_candidates(
            list(role_meta.get("landing_scene_candidates") or []),
            nav_tree,
            scene_keys,
        )
        menu_candidates = list(role_meta.get("menu_xmlids") or [])
        primary_menu_xmlids = list(role_meta.get("primary_menu_xmlids") or [])
        role_home_menu_xmlids = list(role_meta.get("role_home_menu_xmlids") or [])
        contextual_menu_xmlids = list(role_meta.get("contextual_menu_xmlids") or [])
        admin_menu_xmlids = list(role_meta.get("admin_menu_xmlids") or [])
        denied_menu_xmlids = list(role_meta.get("denied_menu_xmlids") or [])
        contextual_action_authorities = list(role_meta.get("contextual_action_authorities") or [])
        admin_action_authorities = list(role_meta.get("admin_action_authorities") or [])
        denied_action_authorities = list(role_meta.get("denied_action_authorities") or [])
        menu_blocklist_xmlids = list(role_meta.get("menu_blocklist_xmlids") or [])
        action_blocklist_xmlids = list(role_meta.get("action_blocklist_xmlids") or [])
        model_blocklist = list(role_meta.get("model_blocklist") or [])
        model_prefix_blocklist = list(role_meta.get("model_prefix_blocklist") or [])
        group_key_blocklist = list(role_meta.get("group_key_blocklist") or [])
        landing_scene_key = self._pick_landing_scene(
            scene_candidates,
            scene_keys,
            prefer_platform_safe=True,
        )
        nav_index = self._index_nav_by_xmlid(nav_tree)
        landing_menu_xmlid = ""
        landing_menu_id = None
        for xmlid in menu_candidates:
            node = nav_index.get(xmlid)
            if not node:
                continue
            landing_menu_xmlid = xmlid
            landing_menu_id = node.get("menu_id") or node.get("id")
            break
        landing_path = f"/s/{landing_scene_key}"
        role_surface = {
            "role_code": role_code,
            "primary_role_code": role_code,
            "role_codes": role_codes,
            "surface_role_codes": surface_role_codes,
            "role_label": role_meta.get("label") or role_code,
            "role_labels": list(role_meta.get("role_labels") or []),
            "multi_role": len(role_codes) > 1,
            "role_evidence": role_evidence,
            "landing_scene_key": landing_scene_key,
            "landing_menu_xmlid": landing_menu_xmlid,
            "landing_menu_id": landing_menu_id,
            "landing_path": landing_path,
            "scene_candidates": scene_candidates,
            "menu_xmlids": menu_candidates,
            "primary_menu_xmlids": primary_menu_xmlids,
            "role_home_menu_xmlids": role_home_menu_xmlids,
            "contextual_menu_xmlids": contextual_menu_xmlids,
            "admin_menu_xmlids": admin_menu_xmlids,
            "denied_menu_xmlids": denied_menu_xmlids,
            "contextual_action_authorities": contextual_action_authorities,
            "admin_action_authorities": admin_action_authorities,
            "denied_action_authorities": denied_action_authorities,
            "exposure_policy_declared": any(
                field in role_meta
                for field in (
                    "primary_menu_xmlids",
                    "role_home_menu_xmlids",
                    "contextual_menu_xmlids",
                    "admin_menu_xmlids",
                    "denied_menu_xmlids",
                    "contextual_action_authorities",
                    "admin_action_authorities",
                    "denied_action_authorities",
                )
            ),
            "menu_blocklist_xmlids": menu_blocklist_xmlids,
            "action_blocklist_xmlids": action_blocklist_xmlids,
            "model_blocklist": model_blocklist,
            "model_prefix_blocklist": model_prefix_blocklist,
            "group_key_blocklist": group_key_blocklist,
            "deny_all_navigation": bool(role_meta.get("deny_all_navigation")),
            "discover_installed_capabilities": bool(role_meta.get("discover_installed_capabilities")),
            "system_configuration_visible": bool(role_meta.get("system_configuration_visible")),
        }
        blocked_menus = set(denied_menu_xmlids) | set(menu_blocklist_xmlids)
        principal_menus = [xmlid for xmlid in self._principal_primary_menu_xmlids if xmlid not in blocked_menus]
        if principal_menus:
            if role_surface["deny_all_navigation"]:
                # A qualified principal entry opens only its own route. It
                # does not turn on the identity's general menu discovery.
                for field in (
                    "menu_xmlids", "primary_menu_xmlids", "role_home_menu_xmlids",
                    "contextual_menu_xmlids", "admin_menu_xmlids",
                    "contextual_action_authorities", "admin_action_authorities",
                ):
                    role_surface[field] = []
                role_surface["discover_installed_capabilities"] = False
                role_surface["deny_all_navigation"] = False
            role_surface["primary_menu_xmlids"] = list(dict.fromkeys([
                *role_surface["primary_menu_xmlids"], *principal_menus,
            ]))
        landing_entry_target = build_scene_entry_target(
            scene_key=landing_scene_key,
            route=landing_path,
            menu_id=landing_menu_id if isinstance(landing_menu_id, int) else None,
        )
        if landing_entry_target:
            role_surface["landing_entry_target"] = landing_entry_target
        return role_surface

    def build_role_surface_map_payload(self) -> Dict[str, dict]:
        payload = {}
        for role_code, role_meta in self._role_surface_map.items():
            merged_meta = self._merge_role_meta(role_code, role_meta, None)
            payload[role_code] = {
                "role_code": role_code,
                "role_label": merged_meta.get("label") or role_code,
                "scene_candidates": list(role_meta.get("landing_scene_candidates") or []),
                "menu_xmlids": list(role_meta.get("menu_xmlids") or []),
                "primary_menu_xmlids": list(role_meta.get("primary_menu_xmlids") or []),
                "role_home_menu_xmlids": list(role_meta.get("role_home_menu_xmlids") or []),
                "contextual_menu_xmlids": list(role_meta.get("contextual_menu_xmlids") or []),
                "admin_menu_xmlids": list(role_meta.get("admin_menu_xmlids") or []),
                "denied_menu_xmlids": list(role_meta.get("denied_menu_xmlids") or []),
                "contextual_action_authorities": list(role_meta.get("contextual_action_authorities") or []),
                "admin_action_authorities": list(role_meta.get("admin_action_authorities") or []),
                "denied_action_authorities": list(role_meta.get("denied_action_authorities") or []),
                "discover_installed_capabilities": bool(role_meta.get("discover_installed_capabilities")),
                "system_configuration_visible": bool(role_meta.get("system_configuration_visible")),
                "exposure_policy_declared": any(
                    field in role_meta
                    for field in (
                        "primary_menu_xmlids",
                        "role_home_menu_xmlids",
                        "contextual_menu_xmlids",
                        "admin_menu_xmlids",
                        "denied_menu_xmlids",
                        "contextual_action_authorities",
                        "admin_action_authorities",
                        "denied_action_authorities",
                    )
                ),
                "menu_blocklist_xmlids": list(role_meta.get("menu_blocklist_xmlids") or []),
                "action_blocklist_xmlids": list(role_meta.get("action_blocklist_xmlids") or []),
                "model_blocklist": list(role_meta.get("model_blocklist") or []),
                "model_prefix_blocklist": list(role_meta.get("model_prefix_blocklist") or []),
                "group_key_blocklist": list(role_meta.get("group_key_blocklist") or []),
                "deny_all_navigation": bool(role_meta.get("deny_all_navigation")),
            }
        return payload

    def _node_xmlid(self, node: dict) -> str:
        if not isinstance(node, dict):
            return ""
        xmlid = node.get("xmlid")
        if isinstance(xmlid, str) and xmlid:
            return xmlid
        meta = node.get("meta") or {}
        meta_xmlid = meta.get("menu_xmlid")
        if isinstance(meta_xmlid, str) and meta_xmlid:
            return meta_xmlid
        return ""

    def _node_has_nav_target(self, node: dict) -> bool:
        if not isinstance(node, dict):
            return False
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return bool(
            node.get("route")
            or node.get("scene_key")
            or node.get("action_id")
            or node.get("model")
            or meta.get("route")
            or meta.get("scene_key")
            or meta.get("action_id")
            or meta.get("model")
        )

    def filter_nav_for_role_surface(self, nav_tree: list, role_surface: dict) -> list:
        if not isinstance(nav_tree, list) or not isinstance(role_surface, dict):
            return nav_tree if isinstance(nav_tree, list) else []
        if role_surface.get("deny_all_navigation"):
            return []

        allow_xmlids = {x for x in (role_surface.get("menu_xmlids") or []) if isinstance(x, str) and x}
        block_xmlids = {x for x in (role_surface.get("menu_blocklist_xmlids") or []) if isinstance(x, str) and x}
        block_action_xmlids = {x for x in (role_surface.get("action_blocklist_xmlids") or []) if isinstance(x, str) and x}
        block_models = {x for x in (role_surface.get("model_blocklist") or []) if isinstance(x, str) and x}
        block_model_prefixes = tuple(x for x in (role_surface.get("model_prefix_blocklist") or []) if isinstance(x, str) and x)
        block_group_keys = {x for x in (role_surface.get("group_key_blocklist") or []) if isinstance(x, str) and x}

        def walk(node: dict, in_allowed_branch: bool):
            if not isinstance(node, dict):
                return None, False
            xmlid = self._node_xmlid(node)
            if xmlid and xmlid in block_xmlids:
                return None, False
            meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
            group_key = str(meta.get("group_key") or node.get("group_key") or node.get("key") or "").removeprefix("group:").strip()
            if group_key in block_group_keys:
                return None, False
            action_xmlid = str(meta.get("action_xmlid") or node.get("action_xmlid") or "").strip()
            model = str(meta.get("model") or node.get("model") or "").strip()
            if action_xmlid in block_action_xmlids or model in block_models or (model and model.startswith(block_model_prefixes)):
                return None, False

            current_allowed = in_allowed_branch or (bool(xmlid) and xmlid in allow_xmlids)
            has_explicit_allow = bool(xmlid) and xmlid in allow_xmlids
            kept_children = []
            has_allowed_descendant = False
            for child in node.get("children") or []:
                kept, child_allowed = walk(child, current_allowed)
                if kept:
                    kept_children.append(kept)
                has_allowed_descendant = has_allowed_descendant or child_allowed

            keep_node = True
            if allow_xmlids:
                keep_node = current_allowed or has_allowed_descendant
            if not keep_node:
                return None, has_allowed_descendant or has_explicit_allow

            out = dict(node)
            out["children"] = kept_children
            if not kept_children and not self._node_has_nav_target(out):
                return None, (has_explicit_allow or has_allowed_descendant or current_allowed)
            return out, (has_explicit_allow or has_allowed_descendant or current_allowed)

        filtered = []
        for node in nav_tree:
            kept, _ = walk(node, False)
            if kept:
                filtered.append(kept)
        return filtered

    def infer_default_route_from_nav(self, nav_tree: list) -> dict:
        if not isinstance(nav_tree, list):
            return {"menu_id": None, "scene_key": None, "route": "/workbench", "reason": "menu_fallback"}

        def dfs(nodes):
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                children = node.get("children") or []
                if children:
                    found = dfs(children)
                    if found:
                        return found
                menu_id = node.get("menu_id") or node.get("id")
                if menu_id:
                    scene_key = ""
                    model = ""
                    record_id = None
                    action_id = None
                    if isinstance(node.get("meta"), dict):
                        meta = node.get("meta") or {}
                        scene_key = str(meta.get("scene_key") or "").strip()
                        model = str(meta.get("model") or "").strip()
                        record_id = meta.get("record_id") if isinstance(meta.get("record_id"), int) else None
                        action_id = meta.get("action_id") if isinstance(meta.get("action_id"), int) else None
                    if not scene_key:
                        scene_key = str(node.get("scene_key") or "").strip()
                    route = f"/s/{scene_key}" if scene_key else "/workbench"
                    default_route = {
                        "menu_id": menu_id,
                        "scene_key": scene_key or None,
                        "route": route,
                        "reason": "menu_fallback",
                    }
                    entry_target = build_scene_entry_target(
                        scene_key=scene_key,
                        route=route,
                        menu_id=menu_id if isinstance(menu_id, int) else None,
                        action_id=action_id,
                        model=model,
                        record_id=record_id,
                    )
                    if entry_target:
                        default_route["entry_target"] = entry_target
                    return default_route
            return None

        default_route = dfs(nav_tree)
        if isinstance(default_route, dict):
            return default_route
        return {"menu_id": default_route, "scene_key": None, "route": "/workbench", "reason": "menu_fallback"}

    def resolve(self, env):
        user = env.user
        groups = self.user_group_xmlids(user)
        role_codes, role_evidence = self.resolve_role_codes_with_evidence(groups)
        identity_role_codes = self._principal_identity_role_codes() or role_codes
        primary_role_code = identity_role_codes[0]
        role_evidence["primary_role"] = primary_role_code
        if self._principal_identity_role_codes():
            role_evidence["assigned_role_codes"] = list(identity_role_codes)
        return {
            "user_id": user.id,
            "groups_xmlids": sorted(groups),
            "role_code": primary_role_code,
            "primary_role_code": primary_role_code,
            "role_codes": role_codes,
            "role_evidence": role_evidence,
        }
