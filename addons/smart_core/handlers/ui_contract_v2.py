# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import ast
import hashlib
import json
import time
from copy import deepcopy
from typing import Any, Dict, Optional
from lxml import etree

from ..core.form_configuration_compiler import FormConfigurationError, NativeCapabilityGap
from ..core.contract_content_extensions import apply_contract_content, requested_content_slots
from ..core.contract_lifecycle import source_meta_for_identity
from ..core.contract_version_negotiation import (
    ContractNegotiationError,
    negotiate_client_contract,
)
from ..core.contract_source_extensions import apply_source_content
from ..core.base_handler import BaseIntentHandler
from ..core.intent_execution_result import IntentExecutionResult
from ..core.native_action_permission import apply_native_action_permission_verdicts
from ..core.unified_page_contract_v2_assembler import (
    CONTRACT_VERSION,
    assemble_unified_page_contract_v2,
    hydrate_final_action_modifier_status,
    hydrate_final_layout_modifier_status,
    project_runtime_business_actions,
    reconcile_form_persistence_action,
    rebind_native_occurrence_identities,
    requested_view_renderer_supported,
    requested_view_type_matches,
)
from ..core.unified_page_contract_v2_client import (
    resolve_client_type,
    resolve_delivery_profile,
    trim_unified_page_contract_v2,
)
from ..core.unified_page_contract_v2_modifier_dependencies import (
    collect_initial_record_snapshot_fields,
    hydrate_final_field_contexts,
    hydrate_final_modifier_dependencies,
)
from ..core.scene_provider import load_scenes_from_db_or_fallback
from ..core.ui_base_contract_asset_repository import (
    get_runtime_source_asset,
    upsert_runtime_source_asset,
)
from ..core.request_params import (
    BUSINESS_CONFIG_COMPILE_AUTHORITY,
    BUSINESS_CONFIG_COMPILE_CONTEXT,
    is_synthetic_navigation_menu_id,
    parse_non_negative_int,
    parse_positive_int,
)
from ..delivery import runtime_route_authority as _runtime_route_authority
from ..delivery.runtime_route_authority import menu_publication_decision, published_route_authority
from ..delivery.scene_identity import (
    native_delegate_reference_from_scene_key,
    native_delegate_scene_key,
)
from ..utils.contract_governance import (
    _apply_form_view_capabilities, _mark_record_dependent_native_buttons_hidden_on_create,
    apply_contract_governance, apply_native_authority_domain_overrides,
    resolve_contract_mode,
    resolve_contract_surface,
)
from ..utils.extension_hooks import call_extension_hook_first, call_extension_hook_first_compatible
from ..utils.load_contract_response_cache import (
    CONTRACT_PROJECTION_HOT_CACHE,
    assembled_snapshot_gate_matches,
    build_projection_cache_key,
    build_projection_source_token,
    projection_base_params,
    projection_role_code,
)
from ..identity.identity_resolver import IdentityResolver
from . import ui_contract_v2_adapters as _adapters
from . import ui_contract_v2_authority as _authority
from .ui_contract_v2_constants import (
    BUSINESS_FORM_STRUCTURE_ALLOWED_LEGACY_FIELDS,
    BUSINESS_FORM_STRUCTURE_INTERNAL_FIELDS,
    BUSINESS_FORM_STRUCTURE_INTERNAL_PREFIXES,
    BUSINESS_FORM_STRUCTURE_INTERNAL_SUFFIXES,
    BUSINESS_FORM_STRUCTURE_INTERNAL_TOKENS,
    BUSINESS_OPERATION_FIELD_PRIORITY,
    BUSINESS_OPERATION_TECHNICAL_FIELDS,
    BUSINESS_OPERATION_TECHNICAL_PREFIXES,
    LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL,
    STANDARD_LOWCODE_COLUMN_LABELS,
)
from . import ui_contract_v2_projection as _projection
from . import ui_contract_v2_form_structure as _form_structure
from ..core.form_structure_authority import TECHNICAL_FIELD_CODES, resolve_form_structure_governance
from ..core.file_transfer_policy import resolve_file_upload_policy
from ..core.native_view_projection import build_native_form_structure_contract, project_native_view
from ..core.native_view_parsed_cache import RequestScopedCarrier
from ..core import native_projection_shadow as _shadow
from ..app_config_engine.services.dispatchers.action_dispatcher import ActionDispatcher
from ..app_config_engine.services.resolvers.action_resolver import ActionResolver
from .ui_contract_preview import (
    PreviewAccessDenied,
    authenticated_projection_locale,
    build_projection_environments,
)
_logger = logging.getLogger(__name__)

REASON_STANDARD_SUBMIT_ACTION = "STANDARD_SUBMIT_ACTION"
REASON_SCENE_CONTRACT_READY = "SCENE_CONTRACT_READY"
REASON_SCENE_TARGET_NOT_AUTHORIZED = "SCENE_NATIVE_TARGET_NOT_AUTHORIZED"
REASON_ACTION_GROUP_ACCESS_DENIED = _authority.REASON_ACTION_GROUP_ACCESS_DENIED
REASON_SCENE_ACTION_BINDING_INVALID = _authority.REASON_SCENE_ACTION_BINDING_INVALID
# Identity of the assembled contract this handler may serve from cache.  It is
# deliberately NOT derived from the request: an assembled contract is code
# output, so serving one produced by older assembly code silently keeps a stale
# contract on the delivery face.  Every change to the assembly inputs must
# re-pin this literal, and scripts/verify/unified_page_contract_v2_assembler_guard.py
# fails closed on a drift instead of letting the cache hide the change.
ASSEMBLED_CONTRACT_CACHE_VERSION = "ui-contract-v2-demand-driven-snapshot-v373"


def _create_defaults_fingerprint(env, model_name, params, ui_params):
    """Identify the live create-default facts that shape a create contract."""
    model = str(model_name or "").strip()
    if not model or model not in env:
        return ""
    raw_context = (
        ui_params.get("context")
        or params.get("context")
        or {}
    )
    context_raw = (
        params.get("context_raw")
        or params.get("contextRaw")
        or ui_params.get("context_raw")
        or ui_params.get("contextRaw")
    )
    context = _merge_route_default_context(raw_context, context_raw)
    try:
        Model = env[model].with_context(**(context if isinstance(context, dict) else {}))
        fields_map = Model.fields_get(attributes=["type", "relation"])
        field_names = [name for name in fields_map if name not in {"id", "display_name"}]
        defaults = Model.default_get(field_names) if field_names else {}
        normalized = {}
        for name, value in (defaults or {}).items():
            meta = fields_map.get(name) or {}
            if meta.get("type") == "many2one" and value:
                relation = str(meta.get("relation") or "").strip()
                relation_model = env[relation] if relation and relation in env else None
                record = relation_model.browse(int(value)).exists() if relation_model else None
                normalized[name] = {
                    "id": int(value),
                    "display_name": str(record.display_name or "") if record else "",
                    "write_date": str(record.write_date or "") if record and "write_date" in record._fields else "",
                }
            else:
                normalized[name] = value
        payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    except Exception:
        _logger.debug("create defaults fingerprint unavailable model=%s", model, exc_info=True)
        return ""


def _node_validation_snapshot_ready(source):
    snapshot = source.get("_assembled_v2") if isinstance(source, dict) else None
    return (isinstance(snapshot, dict)
            and isinstance(snapshot.get("node_validation_contract"), dict)
            and isinstance(snapshot.get("node_validation_native_tree"), list))


def _node_snapshot_requires_assembly(source):
    if not _node_validation_snapshot_ready(source):
        return False
    from odoo.addons.smart_core.core.node_component_validation import has_components
    snapshot = source["_assembled_v2"]
    return has_components(snapshot["node_validation_contract"]) or has_components(snapshot["contract"])


def _source_view_id(source):
    """Read the already-resolved native form view identity for create validation."""
    if not isinstance(source, dict):
        return 0
    identity = source.get("projection_identity") if isinstance(source.get("projection_identity"), dict) else {}
    for value in (source.get("view_id"), source.get("viewId"), identity.get("source_view_id")):
        try:
            view_id = int(value or 0)
        except (TypeError, ValueError):
            continue
        if view_id > 0:
            return view_id
    return 0

# The assembled entry carries the semantic digests its own seal produced, keyed
# by the entry identity the hit path already validates (cache_version,
# client_type, delivery_profile, limit_params). They are a memo of a pure
# function of that stored, never-handed-out graph, so a hit reuses them instead
# of re-walking the whole payload; a missing or malformed value is refused and
# the seal recomputes, and ``emit_delivery_observation`` still recomputes from
# the delivered contract on every request.
ASSEMBLED_SEMANTIC_DIGESTS_KEY = "assembled_semantic_digests"


# --- Declared form surfaces -------------------------------------------------
# A surface is a declared page region that is not an Odoo view element (for
# example the collaboration region and its role-gated audit sub-region).  The
# generic mechanism lives here: smart_core normalizes and composes whatever the
# product layer declares and never names a product capability key itself.
# Boundary: docs/architecture/form_structure_surface_contract_boundary_v1.md
FORM_STRUCTURE_SURFACE_POLICY_HOOK = "smart_core_form_structure_surface_policy"
FORM_STRUCTURE_SURFACE_CONTENT_KINDS = ("collaboration-panel", "audit-timeline")
FORM_STRUCTURE_SURFACE_AUTHORIZATION_STATES = ("allow", "deny", "pending", "coming_soon")


def _surface_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_surface_authorization(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    capability = _surface_text(raw.get("capability"))
    if not capability:
        return None
    state = _surface_text(raw.get("state")).lower()
    if state not in FORM_STRUCTURE_SURFACE_AUTHORIZATION_STATES:
        state = "deny"
    authorization = {
        "capability": capability,
        "state": state,
        "reasonCode": _surface_text(raw.get("reason_code") or raw.get("reasonCode")),
        "reason": _surface_text(raw.get("reason")),
    }
    roles = [
        _surface_text(item)
        for item in (raw.get("required_roles") or raw.get("requiredRoles") or [])
        if _surface_text(item)
    ]
    groups = [
        _surface_text(item)
        for item in (raw.get("required_groups") or raw.get("requiredGroups") or [])
        if _surface_text(item)
    ]
    if roles:
        authorization["requiredRoles"] = roles
    if groups:
        authorization["requiredGroups"] = groups
    return authorization


def _normalize_form_structure_surface(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    surface = _surface_text(raw.get("surface") or raw.get("key"))
    title = _surface_text(raw.get("title"))
    content_kind = _surface_text(raw.get("contentKind") or raw.get("content_kind"))
    source_identity = _surface_text(raw.get("sourceIdentity") or raw.get("source_identity"))
    if not (surface and title and source_identity):
        return None
    if content_kind not in FORM_STRUCTURE_SURFACE_CONTENT_KINDS:
        return None
    out: dict[str, Any] = {
        "surface": surface,
        "title": title,
        "role": _surface_text(raw.get("role")) or surface,
        "contentKind": content_kind,
        "sourceIdentity": source_identity,
    }
    audit = raw.get("audit")
    if isinstance(audit, dict):
        authorization = _normalize_surface_authorization(audit.get("authorization"))
        audit_kind = _surface_text(audit.get("contentKind") or audit.get("content_kind")) or "audit-timeline"
        if authorization and audit_kind in FORM_STRUCTURE_SURFACE_CONTENT_KINDS:
            out["audit"] = {
                "title": _surface_text(audit.get("title")) or "历史审计",
                "contentKind": audit_kind,
                "sourceIdentity": (
                    _surface_text(audit.get("sourceIdentity") or audit.get("source_identity"))
                    or "professional-audit-timeline"
                ),
                "authorization": authorization,
            }
    return out


def project_form_structure_surfaces(payload: Any) -> list[dict[str, Any]]:
    """Project the declared form surfaces for ``formStructureContract``.

    ``payload`` is the product declaration.  A region label is product
    wording, so the generic mechanism declares nothing when the product layer
    declares nothing: an absent (or non-list) payload yields an empty surface
    list instead of a platform-invented collaboration surface.
    """
    if not isinstance(payload, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in payload:
        surface = _normalize_form_structure_surface(row)
        if not surface or surface["surface"] in seen:
            continue
        seen.add(surface["surface"])
        out.append(surface)
    return out


def _digest_pair(contract: Any) -> dict[str, str]:
    """The two 64-hex semantic digests a container carries, or ``{}``.

    Membership is decided by shape alone, so both the sealed contract's
    lifecycle and the assembled entry's binding are read the same way: an
    absent, blank or malformed value yields ``{}`` and the caller recomputes
    instead of reusing it.
    """
    if not isinstance(contract, dict):
        return {}
    contract_digest = str(contract.get("contractSha256") or "").strip()
    source_digest = str(contract.get("sourceSha256") or "").strip()
    if not _is_sha256_hex(contract_digest) or not _is_sha256_hex(source_digest):
        return {}
    return {"contractSha256": contract_digest, "sourceSha256": source_digest}


def _is_sha256_hex(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def sealed_semantic_digests(contract: Any) -> dict[str, str]:
    """The two semantic digests a sealed contract carries in its lifecycle.

    The seal already computes them; reading them back is how one delivery hands
    the next one the request-invariant part of its own work. An unreadable
    lifecycle returns ``{}`` so the caller recomputes instead of reusing a
    missing or malformed value.
    """
    meta = contract.get("meta") if isinstance(contract, dict) else None
    lifecycle = meta.get("lifecycle") if isinstance(meta, dict) else None
    if not isinstance(lifecycle, dict):
        return {}
    integrity = lifecycle.get("integrity") if isinstance(lifecycle.get("integrity"), dict) else {}
    generation = lifecycle.get("generation") if isinstance(lifecycle.get("generation"), dict) else {}
    return _digest_pair({"contractSha256": integrity.get("contractSha256"),
                         "sourceSha256": generation.get("sourceSha256")})


def _reusable_assembled_digests(assembled_cached: Any) -> dict[str, str]:
    """Digests bound to one assembled cache entry, or ``{}`` when unbound."""
    if not isinstance(assembled_cached, dict):
        return {}
    return _digest_pair(assembled_cached.get(ASSEMBLED_SEMANTIC_DIGESTS_KEY))


def authoritative_form_role_key(env: Any) -> str:
    """Resolve the current server session's formal role surface for form selection.

    Form orchestration contracts are server-owned policy. The selector must not
    receive a role from request/query/source payloads, which are transport data
    rather than authenticated role authority.
    """
    try:
        resolver = IdentityResolver(env)
        user = env.user
        return str(resolver.resolve_role_code(resolver.user_group_xmlids(user)) or "").strip()
    except Exception:
        # Test/preview contexts without an authenticated Odoo session must not
        # select a role-bound task surface. They safely fall back to workspace.
        _logger.debug("authenticated role surface unavailable for form selection", exc_info=True)
        return ""
class UiContractV2Handler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "ui.contract.v2"
    DESCRIPTION = "统一页面契约 v2 入口；以 ui.contract 为事实来源，按终端类型裁剪 v2 契约"
    VERSION = CONTRACT_VERSION
    SOURCE_KIND = "unified_page_contract_v2"
    SOURCE_AUTHORITIES = (
        "ui.contract",
        "ir.ui.view",
        "ir.actions.act_window",
        "ir.ui.menu",
        "ir.model.fields",
        "ir.model.access",
        "ir.rule",
    )
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls) -> dict:
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def _project_action_group_entitlements(self, source_contract: dict[str, Any]) -> None:
        _authority.project_action_group_entitlements(self.env, source_contract, _logger)

    def _scene_declarations(self, scene_key: str) -> list[dict[str, Any]]:
        """Load the effective Scene declarations once for admission."""
        declaration_env = getattr(self, "su_env", None) or self.env
        declarations = call_extension_hook_first_compatible(
            declaration_env,
            "smart_core_delivery_scene_declarations",
            declaration_env,
            optional_kwargs={"scene_key": scene_key},
        )
        if isinstance(declarations, dict) and isinstance(declarations.get("declarations"), list):
            return declarations["declarations"]
        if isinstance(declarations, list) and declarations:
            return declarations
        return list(
            (
                load_scenes_from_db_or_fallback(
                    declaration_env,
                    drift=None,
                    logger=None,
                )
                or {}
            ).get(
                "scenes"
            )
            or []
        )

    def _scene_declaration(self, scene_key: str, timings: dict[str, float]) -> dict[str, Any]:
        key = str(scene_key or "").strip()
        if not key:
            return {}
        started_at = time.monotonic()
        declaration = next(
            (
                row
                for row in self._scene_declarations(scene_key)
                if isinstance(row, dict)
                and str(row.get("code") or row.get("key") or row.get("scene_key") or "").strip()
                == key
            ),
            {},
        )
        registry_ready_at = time.monotonic()
        timings["declaration_registry"] = round((registry_ready_at - started_at) * 1000, 3)
        if declaration:
            return declaration
        declaration = self._native_delegate_scene_declaration(key, timings)
        timings["native_delegate_resolution"] = round((time.monotonic() - registry_ready_at) * 1000, 3)
        return declaration

    def _native_delegate_scene_declaration(self, scene_key: str, timings: dict[str, float]) -> dict[str, Any]:
        """Resolve a synthetic entry Scene from the effective route authority.

        Native-delegate Scenes are generated from native menu/action identities;
        they intentionally have no second declaration record. The published
        route authority already contains the authorized pair and generated Scene
        key, so a Scene-only request can recover the exact native target without
        accepting client-supplied action/menu IDs or guessing from a model name.
        """
        key = str(scene_key or "").strip()
        if not key.startswith("entry."):
            return {}

        def invalid_declaration():
            return {"code": key, "scene_type": "atomic", "target": {}}

        authority_started_at = time.monotonic()
        try:
            candidates = _runtime_route_authority.published_scene_targets(self.env, key)
        except RuntimeError:
            return {**invalid_declaration(), "_route_error": "SCENE_PUBLICATION_UNAVAILABLE"}
        timings["published_route_authority"] = round((time.monotonic() - authority_started_at) * 1000, 3)
        if len(candidates) == 1:
            return {"code": key, "scene_type": "atomic", "target": dict(candidates[0])}
        if len(candidates) > 1:
            return {**invalid_declaration(), "_route_error": "SCENE_NATIVE_TARGET_AMBIGUOUS"}
        reference = native_delegate_reference_from_scene_key(key)
        if not reference:
            return invalid_declaration()
        action_xmlid = str(reference.get("xmlid") or reference.get("action_xmlid") or "").strip()
        action_id = int(reference.get("action_id") or 0)
        menu_id = int(reference.get("menu_id") or 0)
        if action_xmlid:
            module, separator, name = action_xmlid.partition(".")
            if not separator or not module or not name:
                return invalid_declaration()
            external_id = self.env["ir.model.data"].sudo().search([
                ("module", "=", module),
                ("name", "=", name),
            ], limit=2)
            if len(external_id) != 1:
                return invalid_declaration()
            if external_id.model == "ir.ui.menu" and reference.get("xmlid"):
                # Metadata only. A menu can never grant a route absent from publication.
                menu = self.env["ir.ui.menu"].sudo().browse(external_id.res_id).exists()
                bound = menu.action if menu and menu.active else False
                if (not bound or bound._name != "ir.actions.act_window" or not bound.exists()
                        or bound.res_model not in self.env
                        or native_delegate_scene_key(menu_xmlid=action_xmlid) != key):
                    return invalid_declaration()
                return {}
            if external_id.model != "ir.actions.act_window":
                return invalid_declaration()
            action = self.env["ir.actions.act_window"].sudo().browse(
                external_id.res_id
            ).exists()
        elif action_id > 0:
            action = self.env["ir.actions.act_window"].sudo().browse(
                action_id
            ).exists()
        else:
            return invalid_declaration()
        if not action:
            return invalid_declaration()
        if action_id and action.id != action_id:
            return invalid_declaration()
        if native_delegate_scene_key(
            menu_id=menu_id,
            action_id=action.id,
            action_xmlid=action_xmlid,
        ) != key:
            return invalid_declaration()
        return {
            "code": key,
            "scene_type": "atomic",
            "target": {
                "menu_id": menu_id,
                "action_id": action.id,
                "menu_xmlid": "",
                "action_xmlid": action_xmlid,
                "model": str(action.res_model or "").strip(),
            },
        }

    def _resolve_scene_delivery_envelope(
        self,
        params: dict[str, Any],
        *,
        declarations: list[dict[str, Any]] | None = None,
        action_id: int = 0,
        menu_id: int = 0,
        model: str = "",
        view_type: str = "",
        allow_declared_native_target: bool = False,
    ):
        scene_key = str(params.get("scene_key") or params.get("sceneKey") or "").strip()
        declarations = (
            declarations
            if declarations is not None
            else self._scene_declarations(scene_key) if scene_key else []
        )
        return _authority.resolve_scene_delivery_envelope(
            self.env,
            declarations,
            params,
            self._err,
            action_id=action_id,
            menu_id=menu_id,
            model=model,
            view_type=view_type,
            allow_declared_native_target=allow_declared_native_target,
        )

    def _validate_scene_action_binding(self, params: dict[str, Any]):
        """Compatibility entry for diagnostics; page delivery uses the envelope."""
        try:
            action_id = int(params.get("action_id") or params.get("actionId") or 0)
        except (TypeError, ValueError):
            action_id = 0
        try:
            menu_id = int(params.get("menu_id") or params.get("menuId") or 0)
        except (TypeError, ValueError):
            menu_id = 0
        _envelope, error = self._resolve_scene_delivery_envelope(
            params,
            action_id=action_id,
            menu_id=menu_id,
            model=str(params.get("model") or "").strip(),
            view_type=str(params.get("view_type") or params.get("viewType") or "").strip(),
        )
        return error

    def _set_v2_container_tree(self, contract: dict[str, Any], container_tree: list[Any]) -> None:
        _projection.set_v2_container_tree(contract, container_tree)

    def _set_v2_widget_status(self, contract: dict[str, Any], widget_status: list[dict[str, Any]]) -> None:
        _projection.set_v2_widget_status(contract, widget_status)

    def _set_v2_data_meta(self, contract: dict[str, Any], patch: dict[str, Any]) -> None:
        _projection.set_v2_data_meta(contract, patch)

    def _replace_v2_contract_content(self, contract: dict[str, Any], replacement: dict[str, Any]) -> None:
        _projection.replace_v2_contract_content(contract, replacement)

    def _set_v2_governance_patch(self, contract: dict[str, Any], key: str, patch: dict[str, Any]) -> None:
        _projection.set_v2_governance_patch(contract, key, patch)

    def _v2_policy_projection_source_authority(self, *, runtime_carrier: str, source_key: str) -> dict[str, Any]:
        return _adapters.v2_policy_projection_source_authority(
            source_kind=self.SOURCE_KIND,
            no_business_fact_authority=self.NO_BUSINESS_FACT_AUTHORITY,
            runtime_carrier=runtime_carrier,
            source_key=source_key,
        )

    def _legacy_visible_business_label(
        self,
        model_name: str,
        field_name: str,
        current_label: str = "",
    ) -> str:
        field_name = str(field_name or "").strip()
        model_key = str(model_name or "").strip()
        label = str(current_label or "").strip()
        if field_name in STANDARD_LOWCODE_COLUMN_LABELS:
            return label if label and label != field_name else STANDARD_LOWCODE_COLUMN_LABELS[field_name]
        label_maps = call_extension_hook_first(
            self.env,
            "smart_core_legacy_visible_business_column_labels",
            self.env,
        )
        if not isinstance(label_maps, dict):
            label_maps = LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL
        label_map = label_maps.get(model_key, {}) if isinstance(label_maps.get(model_key), dict) else {}
        business_label = label_map.get(field_name)
        model_field_labels: set[str] = set()
        if business_label:
            try:
                model_recordset = self.env[model_key] if model_key in self.env else None
                model_field = model_recordset._fields.get(field_name) if model_recordset else None
            except Exception:
                model_recordset = None
                model_field = None
            raw_model_field_label = str(getattr(model_field, "string", "") or "").strip()
            if raw_model_field_label:
                model_field_labels.add(raw_model_field_label)
            if model_recordset is not None and label and label not in model_field_labels:
                try:
                    translated_field = model_recordset.fields_get([field_name]).get(field_name, {})
                except Exception:
                    translated_field = {}
                translated_label = str(translated_field.get("string") or "").strip()
                if translated_label:
                    model_field_labels.add(translated_label)
        if not business_label:
            try:
                has_model = bool(model_key in self.env)
            except Exception:
                has_model = False
            if has_model and (
                field_name.startswith("legacy_visible_")
            ):
                try:
                    field = self.env[model_key]._fields.get(field_name)
                except Exception:
                    field = None
                field_label = str(getattr(field, "string", "") or "").strip()
                if field_label and field_label != field_name and (not label or label == field_name):
                    return field_label
            return label
        if (
            not label
            or label == field_name
            or label.startswith("历史验收可见字段")
            or label in model_field_labels
        ):
            return business_label
        return label

    def _apply_legacy_visible_business_labels(
        self,
        source_contract: dict[str, Any],
        columns: list[str],
        labels: dict[str, str] | None = None,
    ) -> dict[str, str]:
        labels = dict(labels or {})
        model_name = self._source_model_name(source_contract)
        for name in columns:
            normalized = str(name or "").strip()
            label = self._legacy_visible_business_label(model_name, normalized, labels.get(normalized, ""))
            if label:
                labels[normalized] = label
        return labels

    def _form_field_aliases(self, model: str, source_contract: dict[str, Any] | None = None) -> dict[str, str]:
        payload = call_extension_hook_first(
            self.env,
            "smart_core_form_field_aliases",
            self.env,
            {
                "model": str(model or "").strip(),
                "source_contract": source_contract if isinstance(source_contract, dict) else {},
            },
        )
        if not isinstance(payload, dict):
            return {}
        return {
            str(key or "").strip(): str(value or "").strip()
            for key, value in payload.items()
            if str(key or "").strip() and str(value or "").strip()
        }

    def _resolve_form_field_alias(self, name: str, aliases: dict[str, str]) -> str:
        normalized = str(name or "").strip()
        return aliases.get(normalized, normalized)

    def _v2_policy_projection(self, value: dict[str, Any], *, runtime_carrier: str, source_key: str) -> dict[str, Any]:
        return _adapters.v2_policy_projection(
            value,
            source_kind=self.SOURCE_KIND,
            no_business_fact_authority=self.NO_BUSINESS_FACT_AUTHORITY,
            runtime_carrier=runtime_carrier,
            source_key=source_key,
        )

    def _project_v2_source_policies(self, contract: dict[str, Any], source_contract: dict[str, Any]) -> None:
        _projection.project_v2_source_policies(
            contract,
            source_contract,
            source_kind=self.SOURCE_KIND,
            no_business_fact_authority=self.NO_BUSINESS_FACT_AUTHORITY,
        )

    def _enforce_business_list_config_projection(self, contract: dict[str, Any], source_contract: dict[str, Any]) -> None:
        if not isinstance(contract, dict) or not isinstance(source_contract, dict):
            return
        profile = source_contract.get("list_profile") if isinstance(source_contract.get("list_profile"), dict) else {}
        policy = profile.get("column_policy") if isinstance(profile.get("column_policy"), dict) else {}
        if str(policy.get("reason") or "").strip() != "business_list_config_contract_authoritative":
            return
        columns = [
            str(name or "").strip()
            for name in (profile.get("columns") if isinstance(profile.get("columns"), list) else [])
            if str(name or "").strip()
        ]
        fact_columns = [
            str(name or "").strip()
            for name in (profile.get("fact_columns") if isinstance(profile.get("fact_columns"), list) else [])
            if str(name or "").strip()
        ]
        if fact_columns and any(name not in columns for name in fact_columns):
            columns = list(fact_columns)
        if not columns:
            return
        locked_profile = deepcopy(profile)
        profile_labels = locked_profile.get("column_labels") if isinstance(locked_profile.get("column_labels"), dict) else {}
        locked_profile["column_labels"] = self._apply_legacy_visible_business_labels(
            source_contract,
            columns,
            profile_labels,
        )
        locked_profile["columns"] = columns
        locked_profile["fact_columns"] = list(fact_columns or columns)
        locked_profile["hidden_columns"] = [
            str(name or "").strip()
            for name in (locked_profile.get("hidden_columns") if isinstance(locked_profile.get("hidden_columns"), list) else [])
            if str(name or "").strip() in set(columns)
        ]
        pref = locked_profile.get("preference_policy") if isinstance(locked_profile.get("preference_policy"), dict) else {}
        locked_profile["preference_policy"] = {
            **(pref or {
                "scope": "business_config_contract",
                "allow_visibility": True,
                "allow_order": True,
                "allow_width": True,
                "locked_columns": [],
            }),
            "must_request_columns": list(locked_profile.get("fact_columns") or columns),
        }
        self._project_v2_source_policies(contract, {
            "list_profile": locked_profile,
            "_canonical_list_visible_status_fields": list(
                source_contract.get("_canonical_list_visible_status_fields") or []
            ),
            "_native_optional_list_fields": list(source_contract.get("_native_optional_list_fields") or []),
        })
        profile_projection = ((contract.get("layoutContract") or {}).get("listProfile") or {})
        source_authority = profile_projection.get("sourceAuthority") if isinstance(profile_projection, dict) else {}
        if isinstance(source_authority, dict):
            source_authority["source_key"] = "list_profile.business_config_contract_authoritative"

    def read_release_form_widget_layout(self):
        """Read the native readonly layout for publication, without a record/action payload."""
        params = self._params(None)
        if (params.get("view_type") != "form" or params.get("render_profile") != "readonly"
                or params.get("record_id") or params.get("recordId")):
            raise ValueError("RELEASE_WIDGET_LAYOUT_REQUEST_INVALID")
        self._release_form_widget_layout = True
        try:
            return self._handle_contract(None, None)
        finally:
            self._release_form_widget_layout = False

    def handle(self, payload: Optional[Dict[str, Any]] = None, ctx: Optional[Dict[str, Any]] = None):
        try:
            result = self._handle_contract(payload, ctx)
            if getattr(self, "_onchange_authorization_request", None):
                return result
            if result.ok and result.code != 304:
                delivered_etag = str((result.data.get("meta") or {}).get("etag") or "").strip()
                if (
                    "createInitialization" not in result.data
                    and delivered_etag and self._client_contract_etag() == delivered_etag
                ):
                    return IntentExecutionResult(
                        ok=True,
                        data=None,
                        code=304,
                        meta={**result.meta, "etag": delivered_etag},
                    )
                from ..core.node_component_capabilities import validate_component_capabilities
                validate_component_capabilities(result.data, self._params(payload))
            return result
        except NativeCapabilityGap as exc:
            _logger.warning("ui.contract.v2 native capability gap: %s", exc)
            result = self._err(501, "页面暂不支持该原生功能，请联系管理员处理")
            result.error.update(exc.public_details())
            return result
        except FormConfigurationError as exc:
            _logger.warning("ui.contract.v2 configuration rejected: %s", exc)
            result = self._err(409, "页面配置无法应用，请联系配置管理员处理")
            result.error.update(exc.public_details())
            return result
        finally:
            carrier = getattr(self, "_request_carrier", None)
            if carrier is not None:
                carrier.close()
                self._request_carrier = None
            self._native_form_view_projection = None

    def project_onchange_authorization(self, params, record):
        """Re-enter ordinary contract authorization and capture its status for onchange."""
        from odoo.exceptions import AccessError

        self._onchange_authorization_result = None
        self._onchange_authorization_request = (record, params["view_id"])
        # Resolve an action-bound form by its native view set. The supplied
        # view identifies the expected result and cannot override the action.
        projection_params = dict(params)
        if projection_params.get("action_id"):
            projection_params.pop("view_id")
        try:
            result = self.run(payload={"params": projection_params})
            if getattr(result, "ok", False) is not True or self._onchange_authorization_result is None:
                raise AccessError("ONCHANGE_FORM_AUTHORITY_UNAVAILABLE")
            return self._onchange_authorization_result
        finally:
            self._onchange_authorization_request = None
            self._onchange_authorization_result = None

    def _capture_onchange_authorization(self, contract, source_contract):
        record, view_id = self._onchange_authorization_request
        self._onchange_authorization_result = None
        write_fields = _authority.resolve_form_write_fields(record, view_id, contract)
        if write_fields is not None:
            self._onchange_authorization_result = contract, source_contract, write_fields

    def _validate_form_record(self, model, params):
        view_type = str(params.get("view_type") or params.get("viewType") or "form").lower()
        record_id, _error = parse_positive_int(
            params.get("record_id") or params.get("recordId") or params.get("res_id") or params.get("resId"),
            allow_empty=True,
        )
        if view_type != "form" or not record_id:
            return None
        op = str(params.get("op") or params.get("subject") or "model").strip().lower()
        if op in {"action", "action_open", "menu"}:
            resolver = ActionResolver(self.env)
            resolved = resolver.resolve_action(
                params.get("action_id") or params.get("id"),
                params.get("action_xmlid") or params.get("action_xml_id"),
                params.get("menu_id"),
            )
            info = resolver.drill_down_action(resolved) or {}
            model = info.get("res_model") if info.get("type") == "ir.actions.act_window" else None
            if model and params.get("model") and params["model"] != model:
                return self._err(400, "请求模型与动作模型不一致")
        if not model or model not in self.env:
            return None
        Model = self.env[model]
        # Do not reveal existence before model access has been established.
        # AccessError propagates to the intent dispatcher's existing 403 mapping.
        Model.check_access_rights("read")
        record = Model.browse(record_id).exists()
        if not record:
            result = self._err(404, "记录不存在")
            result.error.update(reason_code="RECORD_NOT_FOUND")
            return result
        record.check_access_rule("read")
        return None

    def _handle_contract(
        self,
        payload: Optional[Dict[str, Any]] = None,
        ctx: Optional[Dict[str, Any]] = None,
        *,
        scene_native_request: bool = False,
    ):
        started_at = time.monotonic()
        assembler_stages: dict[str, int] = {}
        params = self._params(payload)
        client_type = resolve_client_type(self._headers(), params)
        delivery_profile = resolve_delivery_profile(client_type, params)
        raw_client_type = (
            self._headers().get("X-SC-Client-Type")
            or self._headers().get("x-sc-client-type")
            or params.get("client_type")
            or params.get("clientType")
        )
        try:
            negotiation = negotiate_client_contract(
                client_type=raw_client_type,
                accepted_contract_versions=(
                    params.get("accepted_contract_versions")
                    or params.get("acceptedContractVersions")
                ),
                client_contract_capabilities=(
                    params.get("client_contract_capabilities")
                    or params.get("clientContractCapabilities")
                ),
            )
        except ContractNegotiationError as exc:
            result = self._err(409, str(exc))
            result.error.update(reason_code=exc.reason_code)
            return result
        source_type = str(params.get("source_type") or params.get("sourceType") or "ui.contract").strip()
        initialize_create = params.get("create_initialization", False)
        if type(initialize_create) is not bool:
            return self._err(400, "创建表单初始化标记无效")
        if initialize_create and not scene_native_request and source_type != "scene_contract":
            return self._err(400, "创建表单初始化需要场景入口")
        if source_type == "scene_contract" and not scene_native_request:
            return self._handle_scene_contract(
                params,
                client_type=client_type,
                delivery_profile=delivery_profile,
            )
        if source_type != "ui.contract":
            return self._err(400, f"unsupported v2 source_type: {source_type}")
        if not scene_native_request:
            menu_id, menu_error = parse_non_negative_int(
                params.get("menu_id") or params.get("menuId"), allow_empty=True,
            )
            if menu_error:
                return self._err(400, "无效的菜单入口")
            compile_authorized = (
                getattr(self.env, "context", {}).get(BUSINESS_CONFIG_COMPILE_CONTEXT) is BUSINESS_CONFIG_COMPILE_AUTHORITY
            )
            if menu_id and not compile_authorized and (
                not is_synthetic_navigation_menu_id(menu_id)
                or self.env["ir.ui.menu"].sudo().browse(menu_id).exists()
            ):
                menu_params = dict(params)
                if not (params.get("scene_key") or params.get("sceneKey")):
                    # Menu-only callers can recover the entry from live
                    # publication. Multiple Scene meanings require a key.
                    authority = _runtime_route_authority.index_published_scene_targets(published_route_authority(self.env))
                    scene_keys = [
                        key for key, targets in authority.items()
                        if any(target["menu_id"] == menu_id and target["action_id"] for target in targets)
                    ]
                    if len(scene_keys) != 1:
                        denied = self._err(403, "无法确定已发布的菜单入口")
                        denied.error.update(reason_code=REASON_SCENE_TARGET_NOT_AUTHORIZED)
                        return denied
                    menu_params["scene_key"] = scene_keys[0]
                return self._handle_scene_contract(
                    menu_params, client_type=client_type, delivery_profile=delivery_profile,
                    bound_menu_id=menu_id,
                )
        limit_params, limit_error = self._trim_limit_params(params)
        if limit_error:
            return self._err(400, f"{limit_error} 无效")
        ui_params = self._ui_contract_params(params)
        entry_action_id, _ = parse_positive_int(
            params.get("action_id") or params.get("actionId") or ui_params.get("action_id"),
            allow_empty=True,
        )
        native_form_source = (
            self._uses_native_form_source(ui_params)
            or self._native_action_defaults_to_form(ui_params)
        )
        runtime_source_type = (
            "native_form_projection"
            if native_form_source
            else "native_surface_projection"
        )
        actor = self.env
        projection_context = dict(getattr(actor, "context", {}) or {})
        projection_context.pop(BUSINESS_CONFIG_COMPILE_CONTEXT, None)
        if initialize_create:
            from .create_initialization import create_initialization_scene_allowed

            projection_context = {
                key: value for key, value in projection_context.items() if not key.startswith("default_")
            }
            scene_key = str(params.get("scene_key") or "").strip()
            if not create_initialization_scene_allowed(scene_key):
                return self._err(403, "当前场景未启用创建表单初始化")
            if (
                client_type != "web_pc" or delivery_profile != "full" or not native_form_source
                or any(params.get(key) for key in ("preview_token", "previewToken", "preview_role_key", "previewRoleKey"))
                or projection_context.get("business_config_preview_token")
                or getattr(self, "_onchange_authorization_request", None)
            ):
                return self._err(400, "该请求无法初始化创建表单")
        projection_context["contract_projection_readonly"] = True
        if entry_action_id:
            projection_context["contract_action_id"] = entry_action_id
        projection_context.update(authenticated_projection_locale(self.env, params))
        try:
            projection_env, projection_su_env = build_projection_environments(self.env, self.su_env, params, projection_context)
        except PreviewAccessDenied:
            return self._err(403, "草稿预览仅对授权配置管理员开放")
        # Keep the verified preview context on every downstream projection path,
        # including entry-contract re-resolution and orchestration overlays.
        self.env = projection_env
        self.su_env = projection_su_env
        self._request_carrier = RequestScopedCarrier(self.env)
        cache_model = str(params.get("model") or ui_params.get("model") or "").strip()
        action_id, _action_error = parse_positive_int(
            params.get("action_id") or params.get("actionId") or ui_params.get("action_id"),
            allow_empty=True,
        )
        menu_id, _menu_error = parse_positive_int(
            params.get("menu_id") or params.get("menuId") or ui_params.get("menu_id"),
            allow_empty=True,
        )
        if not cache_model and action_id:
            action_record = self.env["ir.actions.act_window"].sudo().browse(action_id)
            if action_record.exists():
                cache_model = str(action_record.res_model or "").strip()
        delivery_binding_started_at = time.monotonic()
        if scene_native_request and (menu_id or action_id):
            authority = published_route_authority(self.env)
            if not _authority.scene_native_target_admitted(
                authority, self.env.company.id, menu_id, action_id,
            ):
                denied = self._err(403, "当前公司的交付范围不包含此场景入口")
                denied.error.update(reason_code=REASON_SCENE_TARGET_NOT_AUTHORIZED)
                return denied
        scene_envelope, scene_binding_error = self._resolve_scene_delivery_envelope(
            params,
            action_id=action_id,
            menu_id=menu_id,
            model=cache_model,
            view_type=str(
                params.get("view_type")
                or params.get("viewType")
                or ui_params.get("view_type")
                or ui_params.get("viewType")
                or ""
            ).strip(),
        )
        if scene_binding_error is not None:
            return scene_binding_error
        assembler_stages["scene_delivery_binding"] = round((time.monotonic() - delivery_binding_started_at) * 1000, 3)
        # Record identity is checked before source caching/projection. Missing
        # records must not reach action guidance as an empty configuration.
        record_error = self._validate_form_record(cache_model, ui_params)
        if record_error is not None:
            return record_error
        onchange_authorization = getattr(self, "_onchange_authorization_request", None)
        # Record-bound sources mutate the assembled source graph, so they must
        # never take the shared assembled read. Create requests may share only
        # when the live-default fingerprint makes the entry exact; their returned
        # contract is still an independent copy.
        runtime_record_id, _record_id_error = parse_positive_int(
            params.get("record_id")
            or params.get("recordId")
            or ui_params.get("record_id")
            or ui_params.get("recordId"),
            allow_empty=True,
        )
        requested_render_profile = str(
            params.get("render_profile")
            or params.get("renderProfile")
            or ui_params.get("render_profile")
            or ui_params.get("renderProfile")
            or ""
        ).strip().lower()
        requested_view_type = str(
            params.get("view_type")
            or params.get("viewType")
            or ui_params.get("view_type")
            or ui_params.get("viewType")
            or ""
        ).strip()
        requested_record_id = str(
            params.get("record_id")
            or params.get("recordId")
            or ui_params.get("record_id")
            or ui_params.get("recordId")
            or ""
        ).strip().lower()
        action_view_type = ""
        if action_id and not requested_view_type:
            action = self.env["ir.actions.act_window"].sudo().browse(action_id).exists()
            if action:
                action_view_type = str(
                    getattr(action, "view_mode", "") or ""
                ).split(",", 1)[0].strip().lower()
        if not requested_view_type:
            if runtime_record_id or requested_render_profile in {"create", "edit", "readonly"}:
                requested_view_type = "form"
            elif action_view_type:
                requested_view_type = action_view_type
            if requested_view_type:
                params["view_type"] = requested_view_type
                ui_params["view_type"] = requested_view_type
        if not requested_render_profile and not runtime_record_id and requested_record_id != "new":
            context = params.get("context") if isinstance(params.get("context"), dict) else {}
            context_active_id = parse_positive_int(context.get("active_id"), allow_empty=True)[0]
            if requested_view_type == "form" and not context_active_id:
                requested_render_profile = "create"
                params["render_profile"] = "create"
                ui_params["render_profile"] = "create"
        is_create_request = requested_render_profile == "create" or requested_record_id == "new"
        base_ui_params = projection_base_params(ui_params)
        if initialize_create:
            record_markers = (
                values.get(key) for values in (params, ui_params)
                for key in ("record_id", "recordId", "res_id", "resId")
            )
            if (
                not is_create_request or runtime_record_id or requested_view_type != "form"
                or requested_render_profile not in {"", "create"}
                or any(str(value or "").strip().lower() not in {"", "new"} for value in record_markers)
            ):
                return self._err(400, "该请求与创建表单身份不一致")
            base_params = None
        elif is_create_request and requested_record_id != "new":
            defaults_fingerprint = _create_defaults_fingerprint(
                self.env,
                cache_model,
                params,
                ui_params,
            )
            base_params = projection_base_params({
                **params,
                "_create_defaults_fingerprint": defaults_fingerprint,
            }) if defaults_fingerprint else None
        else:
            base_params = projection_base_params(params)
        cache_key = ""
        source_token = ""
        source_asset_role = None
        cached_source = None
        # True only while ``cached_source`` aliases the cache entry's own source
        # graphs. The assembled branch below reads them and seals its own copy of
        # the contract, so sharing is safe there AND ONLY there; the guard after
        # the lookup degrades every other outcome to the fully isolated ``get``.
        shared_source = False
        projection_cache_status = "bypass"
        projection_cache_reason = "dynamic_request"
        projection_cache_persisted = False
        if (
            cache_model
            and not getattr(self, "_release_form_widget_layout", False)
            and base_params is not None
            and (base_ui_params is not None or is_create_request)
            and getattr(self.env, "company", None) is not None
        ):
            projection_cache_status = "miss"
            projection_cache_reason = "asset_not_found"
            cache_view_types = (
                base_params.get("view_type")
                or base_params.get("viewType")
                or ""
            )
            if not cache_view_types and action_id and "ir.actions.act_window" in self.env:
                action = self.env["ir.actions.act_window"].sudo().browse(action_id).exists()
                if action and str(action.res_model or "").strip() == str(cache_model or "").strip():
                    cache_view_types = str(action.view_mode or "").strip()
            cache_key = build_projection_cache_key(
                self.env,
                namespace=(
                    "ui.contract.v2.native_form_projection.v1"
                    if native_form_source
                    else "ui.contract.v2.native_surface_projection.v1"
                ),
                params=base_params,
                model_name=cache_model,
                view_types=cache_view_types or "form",
                context=dict(getattr(self.env, "context", {}) or {}),
            )
            source_token = build_projection_source_token(
                self.env,
                model_name=cache_model,
                menu_id=menu_id,
                action_id=action_id,
            )
            # Preserve the inherited direct-create shortcut. Scene opens and
            # lists compare ETags after validating and sealing runtime facts.
            client_contract_etag = self._client_contract_etag()
            cached_runtime_etag = CONTRACT_PROJECTION_HOT_CACHE.get_assembled_runtime_etag(
                cache_key,
                source_token,
                source_type=runtime_source_type,
                cache_version=ASSEMBLED_CONTRACT_CACHE_VERSION,
                client_type=client_type,
                delivery_profile=delivery_profile,
                limit_params=limit_params,
            ) if (
                is_create_request
                and not scene_native_request
                and not runtime_record_id
                and not onchange_authorization
                and cache_key
                and source_token
                and client_contract_etag
            ) else ""
            if cached_runtime_etag and cached_runtime_etag == client_contract_etag:
                return IntentExecutionResult(
                    ok=True,
                    data=None,
                    code=304,
                    meta={
                        "intent": self.INTENT_TYPE,
                        "version": self.VERSION,
                        "contract_version": negotiation["contractVersion"],
                        "client_type": client_type,
                        "delivery_profile": delivery_profile,
                        "contract_negotiation": negotiation,
                        "source_type": runtime_source_type,
                        "etag": cached_runtime_etag,
                    },
                )
            if cache_key and source_token:
                cached_source = None
                if not runtime_record_id and not onchange_authorization and (
                    not is_create_request
                    or bool(str((base_params or {}).get("_create_defaults_fingerprint") or "").strip())
                ):
                    # An assembled hit only READS the shared source payload while
                    # seal mutates the contract, so a gate-matching assembled read
                    # can share the source graph instead of re-copying it. Any
                    # doubt (missing/gate-mismatched entry) returns None and falls
                    # back to the fully isolated ``get`` below.
                    cached_source = CONTRACT_PROJECTION_HOT_CACHE.get_assembled(
                        cache_key,
                        source_token,
                        cache_version=ASSEMBLED_CONTRACT_CACHE_VERSION,
                        client_type=client_type,
                        delivery_profile=delivery_profile,
                        limit_params=limit_params,
                        digests_key=ASSEMBLED_SEMANTIC_DIGESTS_KEY,
                    )
                    shared_source = cached_source is not None
                if cached_source is None:
                    cached_source = CONTRACT_PROJECTION_HOT_CACHE.get(cache_key, source_token)
                if cached_source is not None:
                    projection_cache_status = "hot"
                    projection_cache_reason = "hot_cache_hit"
                if cached_source is None:
                    source_asset_role = projection_role_code(self.env)
                    cached_source = get_runtime_source_asset(
                        self.env,
                        cache_key=f"ui.contract.v2:{cache_key}",
                        source_token=source_token,
                        role_code=source_asset_role,
                        company_id=self.env.company.id,
                    ) or None
                    if cached_source is not None:
                        projection_cache_status = "persisted"
                        projection_cache_reason = "runtime_source_asset_hit"
                        CONTRACT_PROJECTION_HOT_CACHE.put(cache_key, source_token, cached_source)
            else:
                projection_cache_status = "bypass"
                projection_cache_reason = (
                    "cache_identity_unavailable" if not cache_key else "source_token_unavailable"
                )
        if (
            cached_source is not None
            and cached_source.get("source_type") != runtime_source_type
        ):
            cached_source = None
            projection_cache_status = "miss"
            projection_cache_reason = "native_source_type_mismatch"
        if shared_source and cached_source is not None and (not _node_validation_snapshot_ready(cached_source) or (not is_create_request and _node_snapshot_requires_assembly(cached_source)) or not assembled_snapshot_gate_matches(
            cached_source,
            cache_version=ASSEMBLED_CONTRACT_CACHE_VERSION,
            client_type=client_type,
            delivery_profile=delivery_profile,
            limit_params=limit_params,
        )):
            # Fail-safe, not a normal branch: the shared read may only be
            # consumed by the assembled branch (same gate tuple). If that ever
            # drifts, replace it with the fully isolated read instead of handing
            # a by-reference source graph to a path that mutates it. No entry is
            # lost: this only runs when the accessor already returned one.
            cached_source = CONTRACT_PROJECTION_HOT_CACHE.get(cache_key, source_token)
            shared_source = False
        cache_lookup_ready_at = time.monotonic()
        if cached_source is not None:
            # Ownership depends on which accessor produced it, and nothing below
            # may assume more than it has:
            #   * ``get_assembled`` (the shared read) returns ``ui_data`` /
            #     ``source_contract`` ON LOAN. They are read-only for the whole
            #     request; the assembled branch seals its own copy of the
            #     contract, and the guard above sends anything else to ``get``.
            #   * ``get`` deep-copies on read and ``get_runtime_source_asset``
            #     rebuilds the payload with ``json.loads``; those graphs are
            #     exclusively owned, which is what the assembly path needs when
            #     it writes into them.
            ui_data = cached_source.get("ui_data") or {}
            ui_meta = source_meta_for_identity(cached_source.get("ui_meta"))
        else:
            try:
                dispatch_started_at = time.monotonic()
                ui_data, ui_meta = self._dispatch_native_surface_source(
                    projection_env,
                    projection_su_env,
                    base_ui_params or ui_params,
                    carrier=self._request_carrier,
                    requested_form_only=initialize_create,
                )
                dispatch_ready_at = time.monotonic()
                assembler_stages["source_native_dispatch"] = int((dispatch_ready_at - dispatch_started_at) * 1000)
                if str(ui_data.get("view_type") or "").strip().lower() == "form":
                    self._enrich_native_form_composition(
                        ui_data,
                        projection_su_env,
                        action_id=int((base_ui_params or ui_params).get("action_id") or 0),
                    )
                    assembler_stages["source_form_composition"] = int((time.monotonic() - dispatch_ready_at) * 1000)
            except FormConfigurationError:
                raise
            except (KeyError, ValueError) as exc:
                return self._err(400, str(exc) or "native form projection failed")
            except Exception as exc:
                try:
                    from odoo.exceptions import AccessError
                except ImportError:
                    AccessError = ()
                if AccessError and isinstance(exc, AccessError):
                    raise
                _logger.exception("native projection failed")
                return self._err(500, "native projection failed")
            ui_meta = source_meta_for_identity(ui_meta)
            if cache_key and source_token and not onchange_authorization:
                if source_asset_role is None:
                    source_asset_role = projection_role_code(self.env)
                # The hot cache copies on put and the repository serializes
                # synchronously. Both consumers finish before source assembly
                # resumes, so the caller need not create another source copy.
                cached_payload = {
                    "source_type": runtime_source_type,
                    "ui_data": ui_data,
                    "ui_meta": ui_meta,
                }
                CONTRACT_PROJECTION_HOT_CACHE.put(cache_key, source_token, cached_payload)
                persisted_asset = upsert_runtime_source_asset(
                    self.env,
                    cache_key=f"ui.contract.v2:{cache_key}",
                    source_token=source_token,
                    payload=cached_payload,
                    role_code=source_asset_role,
                    company_id=self.env.company.id,
                    source_ref=f"ui.contract.v2:{cache_model}",
                )
                projection_cache_persisted = bool(persisted_asset)
                if not projection_cache_persisted:
                    projection_cache_reason = "runtime_source_asset_write_failed"
        source_ready_at = time.monotonic()
        model = params.get("model") or ui_data.get("model") or ui_meta.get("model") or ""
        view_type = params.get("view_type") or params.get("viewType") or ui_data.get("view_type") or ui_meta.get("view_type") or "form"
        if runtime_record_id:
            try:
                from ..app_config_engine.services.assemblers.page_assembler import PageAssembler

                PageAssembler(self.env, self.su_env).apply_runtime_record_overlay(
                    ui_data,
                    model_name=str(model or "").strip(),
                    record_id=runtime_record_id,
                    render_profile=(
                        params.get("render_profile")
                        or params.get("renderProfile")
                        or ui_params.get("render_profile")
                        or ui_params.get("renderProfile")
                    ),
                )
            except Exception:
                _logger.warning("ui.contract.v2 record overlay failed", exc_info=True)
                return self._err(500, "record-bound contract overlay failed")
        record_overlay_ready_at = time.monotonic()
        trace_id = _authority.resolve_trace_id(self.context, ui_meta)
        request_id = (
            params.get("request_id")
            or params.get("requestId")
            or trace_id
            or f"ui.contract.v2.{model or 'unknown'}.{view_type or 'form'}"
        )
        draft_feedback_proof = None

        def controlled_draft_proof(source):
            if (runtime_record_id or str(view_type or "").strip().lower() != "form"
                    or not cache_model):
                return None
            source_view_id = _source_view_id(source)
            if not source_view_id:
                return None
            try:
                model = self.env[cache_model]
            except KeyError:
                return None
            from ..core.draft_feedback import ControlledDraftProof
            return ControlledDraftProof(model, source_view_id)

        assembled_cached = (
            cached_source.get("_assembled_v2")
            if not runtime_record_id and isinstance(cached_source, dict) and not onchange_authorization
            else None
        )
        if isinstance(assembled_cached, dict) and _node_validation_snapshot_ready(cached_source):
            from odoo.addons.smart_core.core.node_component_validation import validate_final_nodes
            cached_ui_data = cached_source.get("ui_data") if isinstance(cached_source, dict) else None
            cached_draft_proof = controlled_draft_proof(cached_ui_data)
            cached_model = str((cached_ui_data or {}).get("model") or "").strip() if isinstance(cached_ui_data, dict) else ""
            cached_view_id = _source_view_id(cached_ui_data)
            cached_parsed_view = (
                self._request_carrier.fetch(self.env, cached_model, "form", cached_view_id)
                if cached_model and cached_view_id
                else None
            )
            validate_final_nodes(self.env, assembled_cached["node_validation_contract"],
                                 assembled_cached["node_validation_native_tree"], apply_visibility=False,
                                 draft_feedback=cached_draft_proof, parsed_view=cached_parsed_view)
            from ..core.node_component_capabilities import validate_component_capabilities
            validate_component_capabilities(assembled_cached["node_validation_contract"], params)
        # The gate tuple is read through the same helper the shared accessor and
        # the post-lookup guard use, so this branch and ``get_assembled`` cannot
        # drift apart: drift would let a by-reference source graph reach the
        # assembly path below, which writes into the graph it is handed.
        if (
            isinstance(assembled_cached, dict)
            and _node_validation_snapshot_ready(cached_source)
            and (
                is_create_request
                or not _node_snapshot_requires_assembly(cached_source)
            )
            and isinstance(assembled_cached.get("contract"), dict)
            and assembled_cached["contract"].get("sceneEnvelope") == scene_envelope
            and assembled_snapshot_gate_matches(
                cached_source,
                cache_version=ASSEMBLED_CONTRACT_CACHE_VERSION,
                client_type=client_type,
                delivery_profile=delivery_profile,
                limit_params=limit_params,
            )
        ):
            projection_cache_status = "hot"
            projection_cache_reason = "assembled_v2_hot_cache_hit"
            # This branch READS ``ui_data`` / ``source_contract`` and returns
            # before the assembly path below ever runs. ``contract_v2`` here is
            # this request's own copy: record-free edit/list requests use the
            # shared accessor's copy, while create requests use the isolated
            # deep-copy read because create assembly may mutate the graph. A
            # create hit has already validated its cached final nodes and
            # component capabilities against the current request, so component
            # presence does not force a full reassembly.
            source_contract = assembled_cached["source_contract"]
            contract_v2 = assembled_cached["contract"]
            if not requested_view_type_matches(contract_v2, requested_view_type):
                raise FormConfigurationError("REQUESTED_VIEW_TYPE_MISMATCH", "pageInfo.viewType")
            if not requested_view_renderer_supported(contract_v2):
                raise FormConfigurationError("REQUESTED_VIEW_RENDERER_UNSUPPORTED", "nativeActionContract.viewSet")
            reusable_digests = _reusable_assembled_digests(assembled_cached)
            contract_v2 = _authority.project_runtime_contract_state(
                self,
                contract_v2,
                source_contract,
                runtime_source_type,
                action_id=action_id,
            )
            contract_v2 = _authority.seal_runtime_contract(
                self,
                contract_v2,
                source_contract,
                runtime_source_type,
                str(request_id),
                trace_id,
                client_type,
                action_id=action_id,
                # Saved filters and other action-scoped runtime facts are
                # refreshed before this seal. Their previous contract digest is
                # therefore not reusable even while the structural source is.
                reuse_digests=(
                    {"sourceSha256": reusable_digests["sourceSha256"]}
                    if reusable_digests.get("sourceSha256")
                    else None
                ),
            )
            runtime_etag_slot = assembled_cached.get("runtime_etag")
            if isinstance(runtime_etag_slot, dict):
                runtime_etag_slot["value"] = str((contract_v2.get("meta") or {}).get("etag") or "")
            return IntentExecutionResult(
                ok=True,
                data=contract_v2,
                meta={
                    "intent": self.INTENT_TYPE,
                    "version": self.VERSION,
                    "contract_version": negotiation["contractVersion"],
                    "client_type": client_type,
                    "delivery_profile": delivery_profile,
                    "contract_negotiation": negotiation,
                    "source_type": runtime_source_type,
                    "source_intent": ui_meta.get("intent") or "ui.contract",
                    "source_kind": self.SOURCE_KIND,
                    "source_authorities": list(self.SOURCE_AUTHORITIES),
                    "source_authority": self.source_authority_contract(),
                    "projection_cache": {
                        "status": projection_cache_status,
                        "reason": projection_cache_reason,
                        "contract_kind": "runtime_source",
                        "record_overlay": False,
                        "identity_ready": bool(cache_key),
                        "source_token_ready": bool(source_token),
                        "identity_ref": cache_key[:12] if cache_key else "",
                        "source_ref": source_token[:12] if source_token else "",
                        "asset_write_succeeded": projection_cache_persisted,
                        "stages_ms": {
                            "authority_and_cache_lookup": int((cache_lookup_ready_at - started_at) * 1000),
                            "source_projection": int((source_ready_at - cache_lookup_ready_at) * 1000),
                            "record_overlay": int((record_overlay_ready_at - source_ready_at) * 1000),
                            "v2_projection_and_seal": int((time.monotonic() - record_overlay_ready_at) * 1000),
                            **assembler_stages,
                        },
                    },
                    "elapsed_ms": int((time.monotonic() - started_at) * 1000),
                },
            )

        source_contract = dict(ui_data) if isinstance(ui_data, dict) else {}
        nested_ui_contract = source_contract.pop("ui_contract", {})
        if isinstance(nested_ui_contract, dict):
            source_contract.update(nested_ui_contract)
        source_contract["scene_envelope"] = deepcopy(scene_envelope)
        nested_data = ui_data.get("data") if isinstance(ui_data.get("data"), dict) else {}
        source_record = (
            ui_data.get("record")
            if isinstance(ui_data.get("record"), dict)
            else nested_data.get("record")
            if isinstance(nested_data.get("record"), dict)
            else {}
        )
        request_context_raw = (
            params.get("context_raw")
            or params.get("contextRaw")
            or ui_params.get("context_raw")
            or ui_params.get("contextRaw")
        )
        source_context = (
            ui_data.get("context")
            or ((ui_data.get("head") or {}).get("context") if isinstance(ui_data.get("head"), dict) else {})
            or ui_params.get("context")
            or params.get("context")
            or {}
        )
        source_context = _merge_route_default_context(source_context, request_context_raw)
        source_contract.update({
            "model": model,
            "view_type": view_type,
            "record_id": params.get("record_id") or params.get("recordId") or ui_params.get("record_id") or ui_params.get("recordId"),
            "render_profile": params.get("render_profile") or params.get("renderProfile") or ui_params.get("render_profile") or ui_params.get("renderProfile"),
            "domain_raw": params.get("domain_raw") or params.get("domainRaw") or ui_params.get("domain_raw") or ui_params.get("domainRaw"),
            "context_raw": request_context_raw,
            "context": source_context,
            "record": source_record,
            "source_meta": ui_meta,
        })
        from ..app_config_engine.services.assemblers.page_assembler import PageAssembler
        view_ids_by_type = source_contract.get("view_ids_by_type") or {}
        native_view_type = (
            str(view_type or "").strip().lower()
        )
        native_view_id = (
            view_ids_by_type.get("tree" if native_view_type in {"tree", "list"} else native_view_type)
            or source_contract.get("view_id")
        )
        native_view_identity = PageAssembler(
            self.env,
            self.su_env,
        ).ensure_native_view_identity(
            source_contract,
            model=str(model or "").strip(),
            view_type=native_view_type,
            view_id=native_view_id,
            carrier=self._request_carrier,
        )
        route_source_ready_at = time.monotonic()
        try:
            from ..app_config_engine.services.assemblers.page_assembler import PageAssembler

            PageAssembler(self.env, self.su_env)._inject_native_collection_presentation(
                source_contract,
                source_context if isinstance(source_context, dict) else {},
            )
        except Exception:
            _logger.debug("ui.contract.v2 route collection presentation refresh skipped", exc_info=True)
        collection_presentation_at = time.monotonic()
        self._inject_action_window_contract(
            source_contract,
            params=params,
            ui_params=ui_params,
        )
        action_window_at = time.monotonic()
        self._inject_collection_create_entry_action(
            source_contract,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
        )
        self._inject_current_form_settings_action(
            source_contract,
            params=params,
            ui_params=ui_params,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
        )
        form_settings_action_at = time.monotonic()
        self._inject_form_contract_context(
            source_contract,
            params=params,
            ui_params=ui_params,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
            stage_timings=assembler_stages,
            relation_cache_key=(
                f"{cache_key}:{source_token}"
                if cache_key and source_token
                else ""
            ),
        )
        form_context_at = time.monotonic()
        self._inject_business_operation_contract(
            source_contract,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
        )
        business_operation_at = time.monotonic()
        self._inject_standard_submit_header_button(
            source_contract,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
            render_profile=str(params.get("render_profile") or params.get("renderProfile") or params.get("profile") or "").strip().lower(),
            record_id=params.get("record_id") or params.get("recordId"),
        )
        submit_header_button_at = time.monotonic()
        self._inject_collaboration_contract(
            source_contract,
            model=str(model or "").strip(),
            view_type=str(view_type or "").strip().lower(),
        )
        collaboration_contract_at = time.monotonic()
        self._inject_native_group_layout_columns(
            source_contract,
            view_type=str(view_type or "").strip().lower(),
        )
        native_group_layout_at = time.monotonic()
        hydrated_record, record_fact_record = self._hydrate_record_snapshot(
            model=str(model or "").strip(),
            record_id=params.get("record_id") or params.get("recordId") or ui_params.get("record_id") or ui_params.get("recordId"),
            source_contract=source_contract,
            current_record=source_record,
            view_type=str(view_type or "").strip().lower(),
        )
        record_snapshot_hydrated_at = time.monotonic()
        if hydrated_record:
            source_contract["record"] = hydrated_record
            identity_field = str(getattr(record_fact_record, "_rec_name", "") or "").strip()
            if identity_field and identity_field in hydrated_record:
                source_contract["record_identity"] = {
                    "source": "native_model_rec_name", "titleField": identity_field,
                }
        source_hook_started = time.monotonic()
        hook_payload = call_extension_hook_first(
            self.env,
            "smart_core_source_content",
            self.env,
            source_contract,
            {
                "view_type": str(view_type or "").strip().lower(),
                "subject": "ui.contract.v2",
                "versions": {},
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "client_type": client_type,
                    "delivery_profile": delivery_profile,
                    "params": dict(params),
                    "ui_params": dict(ui_params),
                },
            },
            isolated_contract_source=True,
        )
        assembler_stages["source_extension_hook"] = int((time.monotonic() - source_hook_started) * 1000)
        if hook_payload is not None:
            source_contract = apply_source_content(self.env, source_contract, hook_payload)
        projected_contract_hook_at = time.monotonic()
        projected_contract_normalizers_at = time.monotonic()
        self._project_action_group_entitlements(source_contract)
        action_entitlements_at = time.monotonic()
        if native_form_source:
            self._refresh_native_form_projection(source_contract)
        draft_feedback_proof = controlled_draft_proof(source_contract)
        node_validation_proof = {}
        runtime_source_digest = {} if initialize_create else None
        contract_v2 = assemble_unified_page_contract_v2(
            source_contract,
            node_actor_env=self.env,
            draft_feedback=draft_feedback_proof,
            carrier=getattr(self, "_request_carrier", None),
            node_validation_proof=node_validation_proof,
            scene_envelope=scene_envelope,
            source_type=runtime_source_type,
            client_type=client_type,
            request_id=str(request_id),
            trace_id=trace_id,
            stage_timings=assembler_stages,
            contract_version=negotiation["contractVersion"],
            **({"runtime_source_digest": runtime_source_digest} if initialize_create else {}),
        )
        if not requested_view_type_matches(contract_v2, requested_view_type):
            raise FormConfigurationError("REQUESTED_VIEW_TYPE_MISMATCH", "pageInfo.viewType")
        if not requested_view_renderer_supported(contract_v2):
            raise FormConfigurationError("REQUESTED_VIEW_RENDERER_UNSUPPORTED", "nativeActionContract.viewSet")
        post_assembler_at = time.monotonic()
        node_validation_native_tree = deepcopy(contract_v2.get("layoutContract", {}).get("containerTree", []))
        self._apply_field_policies_to_v2_status(contract_v2, source_contract)
        self._ensure_native_layout_widget_status_visible(contract_v2)
        self._apply_legacy_visible_list_layout(contract_v2, source_contract)
        self._project_v2_source_policies(contract_v2, source_contract)
        policies_projected_at = time.monotonic()
        extensions_normalized_at = time.monotonic()
        self._apply_business_config_form_groups_to_v2(contract_v2, source_contract=source_contract)
        self._enforce_business_list_config_projection(contract_v2, source_contract)
        business_config_projected_at = time.monotonic()
        contract_hook_started = time.monotonic()
        hook_payload = call_extension_hook_first(
            self.env,
            "smart_core_contract_content",
            self.env,
            source_contract,
            {
                "requested_slots": requested_content_slots(contract_v2),
                "view_type": str(view_type or "").strip().lower(),
                "subject": "ui.contract.v2",
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "client_type": client_type,
                    "delivery_profile": delivery_profile,
                    "params": dict(params),
                    "ui_params": dict(ui_params),
                },
            },
            isolated_contract_source=True,
        )
        assembler_stages["contract_extension_hook"] = int((time.monotonic() - contract_hook_started) * 1000)
        if hook_payload is not None:
            try:
                contract_v2 = apply_contract_content(contract_v2, hook_payload)
            except ValueError as exc:
                raise FormConfigurationError("CONTRACT_CONTENT_INVALID", "industry_content") from exc
        _authority.apply_form_record_save_authority(contract_v2, record_fact_record)
        self._normalize_final_layout_contract(contract_v2)
        # Extension finalizers may append native form occurrences after the
        # assembler's initial status pass. Reconcile the final tree before
        # modifier hydration so every delivered occurrence has one status.
        self._ensure_native_layout_widget_status_visible(contract_v2)
        finalize_hook_at = time.monotonic()
        work_item_origin = params.get("work_item_origin")
        if work_item_origin is not None:
            from ..core.work_item_action_authority import validate_work_item_action_origin

            try:
                validate_work_item_action_origin(
                    work_item_origin, model=model, record_id=runtime_record_id, method_name=None,
                    authorize=lambda origin, **target: call_extension_hook_first(
                        self.env, "smart_core_authorize_work_item_origin", self.env, origin, **target,
                    ),
                )
            except ValueError as exc:
                return self._err(403, str(exc))
        contract_v2 = project_runtime_business_actions(contract_v2, work_item=work_item_origin is not None)
        contract_v2 = reconcile_form_persistence_action(contract_v2)
        runtime_actions_projected_at = time.monotonic()
        hydrate_final_modifier_dependencies(
            self.env,
            contract_v2,
            model=str(model or "").strip(),
            record_id=params.get("record_id") or params.get("recordId") or ui_params.get("record_id") or ui_params.get("recordId"),
            view_type=str(view_type or "").strip().lower(),
            logger=_logger,
            record=record_fact_record,
            create_defaults_carrier=self._request_carrier if initialize_create else None,
        )
        modifier_dependencies_at = time.monotonic()
        model_fields = {}
        if model:
            try:
                model_fields = getattr(self.env[model], "_fields", {})
            except (AttributeError, KeyError, TypeError):
                model_fields = {}
        hydrate_final_layout_modifier_status(contract_v2)
        _projection.apply_field_policies_to_v2_status(contract_v2, source_contract, tighten_only=True)
        apply_native_action_permission_verdicts(
            self.env,
            contract_v2,
            model=str(model or "").strip(),
            record_id=(
                params.get("record_id")
                or params.get("recordId")
                or ui_params.get("record_id")
                or ui_params.get("recordId")
            ),
        )
        hydrate_final_action_modifier_status(contract_v2, record_id=runtime_record_id)
        if getattr(self, "_release_form_widget_layout", False):
            return IntentExecutionResult(ok=True, data={
                "pageInfo": {"viewType": contract_v2["pageInfo"]["viewType"]},
                "layoutContract": {"containerTree": contract_v2["layoutContract"]["containerTree"]},
            })
        from odoo.addons.smart_core.core.action_guidance import project_native_action_guidance
        def read_action_fact(field_name):
            from odoo.addons.smart_core.core.form_configuration_compiler import FormConfigurationError
            fact_model = self.env[contract_v2["pageInfo"]["model"]]
            field = fact_model._fields.get(field_name)
            if field is None or field.type != "json" or not field.compute:
                raise FormConfigurationError("NATIVE_ACTION_GUIDANCE_INVALID", field_name)
            fact_model.check_field_access_rights("read", [field_name])
            fact_id = contract_v2["dataContract"]["mainData"]["id"]
            return fact_model.browse(fact_id).read([field_name])[0][field_name]
        project_native_action_guidance(contract_v2, read_action_fact, creating=is_create_request)
        rebind_native_occurrence_identities(
            contract_v2,
            source_contract,
            view_identity=native_view_identity,
        )
        hydrate_final_field_contexts(
            contract_v2,
            record_id=params.get("record_id") or params.get("recordId") or ui_params.get("record_id") or ui_params.get("recordId"),
            record=record_fact_record,
            model_fields=model_fields,
            relation_parent=self.env[model] if is_create_request and model in self.env else None,
        )
        relation_projection_started_at = time.monotonic()
        relation_search_projected = self._project_form_relation_actions(
            contract_v2, model=model, action_id=action_id, menu_id=menu_id,
            record_id=runtime_record_id, record=record_fact_record, is_create=is_create_request,
        )
        assembler_stages["post_relation_action_projection"] = int((time.monotonic() - relation_projection_started_at) * 1000)
        _projection.project_v2_collaboration_policies(contract_v2, self.env, model=model)
        modifier_status_at = time.monotonic()
        from odoo.addons.smart_core.core.node_component_validation import validate_final_nodes, validate_delivered_references
        node_validation_contract = (
            deepcopy(contract_v2)
            if not runtime_record_id and not is_create_request and cache_key and source_token
            else None
        )
        parsed_form_view = None
        validation_model = str(
            contract_v2.get("pageInfo", {}).get("model") or ""
        ).strip()
        validation_source_context = (
            contract_v2.get("dataContract", {})
            .get("dataMeta", {})
            .get("sourceContext", {})
        )
        try:
            validation_view_id = int(
                validation_source_context.get("formViewId") or 0
            )
        except (TypeError, ValueError):
            validation_view_id = 0
        if validation_model and validation_view_id:
            parsed_form_view = self._request_carrier.fetch(
                self.env,
                validation_model,
                "form",
                validation_view_id,
            )
        validate_final_nodes(
            self.env,
            contract_v2,
            node_validation_native_tree,
            draft_feedback=draft_feedback_proof,
            parsed_view=parsed_form_view,
            validation_proof=locals().get("node_validation_proof") or {},
        )
        from ..core.node_component_capabilities import validate_component_capabilities
        validate_component_capabilities(contract_v2, params)
        for action_rule in contract_v2.get("actionContract", {}).get("actionRuleList", []):
            presentation = action_rule.get("presentation")
            if isinstance(presentation, dict):
                presentation.pop("action_guidance", None)
        contract_v2 = trim_unified_page_contract_v2(
            contract_v2,
            client_type=client_type,
            delivery_profile=delivery_profile,
            **({"reuse_request_layout": True} if initialize_create else {}),
            **limit_params,
        )
        contract_trimmed_at = time.monotonic()
        validate_delivered_references(contract_v2)
        from ..core.unified_page_contract_v2_delivery_requirements import (
            validate_contract_v2_delivery_requirements,
        )
        # The backend owns the promise that the final wire contract is complete.
        # This runs after trimming and before the assembled cache write; the
        # frontend decoder remains a defensive second check, not the authority.
        validate_contract_v2_delivery_requirements(contract_v2)
        delivery_validated_at = time.monotonic()
        if onchange_authorization:
            self._capture_onchange_authorization(contract_v2, source_contract)
            # The caller consumes the captured authorization in this request.
            # It never delivers a contract, so sealing and cache writes have no consumer.
            return IntentExecutionResult(ok=True, data=contract_v2)
        if initialize_create:
            from .create_initialization import initialize_created_form

            route_defaults = _merge_route_default_context(params.get("context"), request_context_raw)
            initialization = initialize_created_form(
                actor, contract_v2, route_defaults, principal=getattr(self, "_execution_principal", None),
                stages_ms=assembler_stages,
            )
            _projection.apply_create_initialization(contract_v2, source_contract, initialization)
        cache_store_started_at = time.monotonic()
        # Filled from the seal result below. The stored entry references this
        # exact dict, so the next hit carries the digests this request paid for
        # without a second walk over the payload.
        assembled_digest_slot: dict[str, str] = {}
        runtime_etag_slot: dict[str, str] = {}
        # Target Search Views can change independently of the parent source token.
        if not runtime_record_id and cache_key and source_token and not relation_search_projected:
            # ``source_contract`` is the assembly-time shallow copy of ``ui_data``,
            # so the two object graphs still share every subtree the normalizers
            # did not replace. Deep-copying them under one shared memo stores each
            # shared subtree once; ``get`` clones with one memo too, so the cached
            # read stops paying for a second copy of the source graph and the
            # process-wide allocation volume falls with it. ``contract`` keeps its
            # own memo on purpose: sealing mutates it, and it must stay disjoint
            # from the source payload whose digest is computed from it.
            source_snapshot_memo: dict[int, object] = {}
            CONTRACT_PROJECTION_HOT_CACHE.put_generated(
                cache_key,
                source_token,
                lambda: {
                    "source_type": runtime_source_type,
                    "ui_data": deepcopy(ui_data, source_snapshot_memo),
                    # ``ui_meta`` reached here through ``source_meta_for_identity``.
                    "ui_meta": deepcopy(ui_meta),
                    "_assembled_v2": {
                        "cache_version": ASSEMBLED_CONTRACT_CACHE_VERSION,
                        "client_type": client_type,
                        "delivery_profile": delivery_profile,
                        "limit_params": deepcopy(limit_params),
                        "contract": deepcopy(contract_v2),
                        "node_validation_contract": node_validation_contract,
                        "node_validation_native_tree": node_validation_native_tree,
                        "source_contract": deepcopy(source_contract, source_snapshot_memo),
                        ASSEMBLED_SEMANTIC_DIGESTS_KEY: assembled_digest_slot,
                        "runtime_etag": runtime_etag_slot,
                    },
                },
            )
        assembled_cache_stored_at = time.monotonic()
        # The assembly-stage seal already hashed this exact source graph.  The
        # runtime seal must recompute the contract digest because post-processing
        # changed the contract, but the source payload is unchanged.  Reusing
        # only ``sourceSha256`` avoids a second full walk without reusing any
        # digest whose payload moved.
        assembly_lifecycle = (
            (contract_v2.get("meta") or {}).get("lifecycle")
            if isinstance(contract_v2.get("meta"), dict)
            else None
        )
        assembly_source_digest = (
            (assembly_lifecycle.get("generation") or {}).get("sourceSha256")
            if isinstance(assembly_lifecycle, dict)
            else ""
        )
        contract_v2 = _authority.project_runtime_contract_state(
            self,
            contract_v2,
            source_contract,
            runtime_source_type,
            action_id=action_id,
        )
        contract_v2 = _authority.seal_runtime_contract(
            self,
            contract_v2,
            source_contract,
            runtime_source_type,
            str(request_id),
            trace_id,
            client_type,
            action_id=action_id,
            reuse_digests=runtime_source_digest or (
                {"sourceSha256": assembly_source_digest}
                if isinstance(assembly_source_digest, str) and assembly_source_digest
                else None
            ),
        )
        runtime_etag_slot["value"] = str((contract_v2.get("meta") or {}).get("etag") or "")
        assembled_digest_slot.update(sealed_semantic_digests(contract_v2))
        runtime_sealed_at = time.monotonic()
        assembler_stages.update({
            "route_collection_presentation": int((collection_presentation_at - route_source_ready_at) * 1000),
            "route_action_window": int((action_window_at - collection_presentation_at) * 1000),
            "route_form_settings_action": int((form_settings_action_at - action_window_at) * 1000),
            "route_form_contract_context": int((form_context_at - form_settings_action_at) * 1000),
            "route_business_operation": int((business_operation_at - form_context_at) * 1000),
            "route_submit_header_button": int((submit_header_button_at - business_operation_at) * 1000),
            "route_collaboration_contract": int((collaboration_contract_at - submit_header_button_at) * 1000),
            "route_native_group_layout": int((native_group_layout_at - collaboration_contract_at) * 1000),
            "route_record_snapshot": int((record_snapshot_hydrated_at - native_group_layout_at) * 1000),
            "route_projected_contract_hook": int((projected_contract_hook_at - record_snapshot_hydrated_at) * 1000),
            "route_projected_normalizers": int((projected_contract_normalizers_at - projected_contract_hook_at) * 1000),
            "route_action_entitlements": int((action_entitlements_at - projected_contract_normalizers_at) * 1000),
            "post_field_source_policies": int((policies_projected_at - post_assembler_at) * 1000),
            "post_extension_normalizers": int((extensions_normalized_at - policies_projected_at) * 1000),
            "post_business_config": int((business_config_projected_at - extensions_normalized_at) * 1000),
            "post_finalize_hook": int((finalize_hook_at - business_config_projected_at) * 1000),
            "post_runtime_actions": int((runtime_actions_projected_at - finalize_hook_at) * 1000),
            "post_modifier_dependencies": int((modifier_dependencies_at - runtime_actions_projected_at) * 1000),
            "post_modifier_status": int((modifier_status_at - modifier_dependencies_at) * 1000),
            "post_trim": int((contract_trimmed_at - modifier_status_at) * 1000),
            "post_delivery_validation": int((delivery_validated_at - contract_trimmed_at) * 1000),
            "post_create_initialization": int((cache_store_started_at - delivery_validated_at) * 1000),
            "post_cache_store": int((assembled_cache_stored_at - cache_store_started_at) * 1000),
            "post_runtime_seal": int((runtime_sealed_at - assembled_cache_stored_at) * 1000),
        })

        return IntentExecutionResult(
            ok=True,
            data=contract_v2,
            meta={
                "intent": self.INTENT_TYPE,
                "version": self.VERSION,
                "contract_version": negotiation["contractVersion"],
                "client_type": client_type,
                "delivery_profile": delivery_profile,
                "contract_negotiation": negotiation,
                "source_type": runtime_source_type,
                "source_intent": ui_meta.get("intent") or "ui.contract",
                "source_kind": self.SOURCE_KIND,
                "source_authorities": list(self.SOURCE_AUTHORITIES),
                "source_authority": self.source_authority_contract(),
                "projection_cache": {
                    "status": projection_cache_status,
                    "reason": projection_cache_reason,
                    "contract_kind": "runtime_source",
                    "record_overlay": bool(runtime_record_id),
                    "identity_ready": bool(cache_key),
                    "source_token_ready": bool(source_token),
                    "identity_ref": cache_key[:12] if cache_key else "",
                    "source_ref": source_token[:12] if source_token else "",
                    "asset_write_succeeded": projection_cache_persisted,
                    "stages_ms": {
                        "authority_and_cache_lookup": int((cache_lookup_ready_at - started_at) * 1000),
                        "source_projection": int((source_ready_at - cache_lookup_ready_at) * 1000),
                        "record_overlay": int((record_overlay_ready_at - source_ready_at) * 1000),
                        "v2_projection_and_seal": int((time.monotonic() - record_overlay_ready_at) * 1000),
                        **assembler_stages,
                    },
                },
                "elapsed_ms": int((time.monotonic() - started_at) * 1000),
            },
        )

    def _project_form_relation_actions(
        self, contract, *, model, action_id, menu_id, record_id, record, is_create,
    ):
        if (contract.get("pageInfo") or {}).get("viewType") != "form" or not (record_id or is_create):
            return False
        parent = record if record_id else self.env[model]
        if parent is None:
            return False

        # All three projections run under this exact Environment. Reuse the
        # published authority once without sharing it across requests or actors.
        entries = tuple(_runtime_route_authority.iter_published_entries(
            published_route_authority(self.env)
        )) if action_id or (record_id and record) else ()
        route = {"action_id": action_id or 0, "menu_id": menu_id or 0}
        if record_id and record:
            from odoo.exceptions import AccessError
            from ..core.relation_action_authority import project_relation_origins

            try:
                project_relation_origins(contract, parent=parent, published_entries=entries, **route)
            except AccessError:
                pass
        if action_id:
            from odoo.exceptions import AccessError
            from ..core.relation_quick_create import project_quick_create

            try:
                project_quick_create(contract, parent=parent, published_entries=entries, **route)
            except AccessError:
                pass
        capabilities = ((contract.get("statusContract") or {}).get("globalStatus") or {}).get(
            "effectiveRecordCapabilities"
        ) or {}
        if capabilities.get("read" if record_id else "create") is not True:
            return False
        from ..core.native_relation_search import project_relation_search

        return project_relation_search(
            contract, parent, published_entries=entries if action_id else (), **route,
        )

    def _apply_business_config_form_groups_to_v2(
        self,
        contract: dict[str, Any],
        *,
        source_contract: dict[str, Any] | None = None,
    ) -> None:
        if not isinstance(contract, dict):
            return
        view_type = str(
            contract.get("viewType")
            or ((contract.get("pageInfo") or {}).get("viewType") if isinstance(contract.get("pageInfo"), dict) else "")
            or (source_contract or {}).get("view_type")
            or ""
        ).strip().lower()
        if view_type != "form":
            return
        governance = self._form_layout_governance(source_contract)
        model = str(
            (source_contract or {}).get("model")
            or ((contract.get("pageInfo") or {}).get("model") if isinstance(contract.get("pageInfo"), dict) else "")
            or ""
        ).strip()
        runtime_governance = self._form_structure_governance(
            source_contract or {},
            model=model,
            view_type=view_type,
        )
        if runtime_governance:
            governance = {**governance, **runtime_governance}
        if str(governance.get("form_structure_authority") or "").strip() == "entry_semantic_surface":
            governance = dict(governance)
            # A published semantic entry surface owns the only root section
            # structure.  Its field groups must still be projected after all
            # extensions have run; the projection layer replaces competing
            # category roots while retaining native subordinate capabilities.
            governance["semantic_surface_authority"] = True
        _projection.apply_business_config_form_groups(
            contract,
            governance,
            source_contract=source_contract,
        )

    def _form_layout_governance(self, source_contract: dict[str, Any] | None) -> dict[str, Any]:
        return _projection.form_layout_governance(source_contract)

    def _form_layout_governance_columns(self, source_contract: dict[str, Any] | None, title: str = "") -> int:
        return _projection.form_layout_governance_columns(source_contract, title)

    def _form_layout_columns_from_governance(self, governance: dict[str, Any] | None, title: str = "") -> int:
        return _projection.form_layout_columns_from_governance(governance, title)

    def _form_layout_group_visible_from_governance(self, governance: dict[str, Any] | None, title: str = "") -> bool:
        return _projection.form_layout_group_visible_from_governance(governance, title)

    def _apply_form_layout_governance_to_group(
        self,
        node: dict[str, Any],
        title: str = "",
        *,
        source_contract: dict[str, Any] | None = None,
    ) -> None:
        _projection.apply_form_layout_governance_to_group(
            node,
            title,
            source_contract=source_contract,
        )

    def _apply_legacy_visible_list_layout(self, contract_v2: dict[str, Any], source_contract: dict[str, Any]) -> None:
        profile = source_contract.get("list_profile") if isinstance(source_contract.get("list_profile"), dict) else {}
        columns = [
            str(name or "").strip()
            for name in (profile.get("columns") if isinstance(profile.get("columns"), list) else [])
            if str(name or "").strip()
        ]
        if not columns or not all(name.startswith("legacy_visible_") for name in columns):
            return
        model_name = str(
            source_contract.get("model")
            or ((source_contract.get("pageInfo") or {}).get("model") if isinstance(source_contract.get("pageInfo"), dict) else "")
            or ((source_contract.get("head") or {}).get("model") if isinstance(source_contract.get("head"), dict) else "")
            or ""
        ).strip()
        direct_order: list[str] = []
        if model_name and "ui.business.config.contract" in self.env:
            try:
                view_ids = source_contract.get("view_ids_by_type") if isinstance(source_contract.get("view_ids_by_type"), dict) else {}
                configs = self.env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                    model_name,
                    view_type="form",
                    action_id=self._source_action_id(source_contract),
                    view_id=view_ids.get("form"),
                )
            except Exception:
                configs = []
            for config in configs:
                payload = config.contract_json if isinstance(config.contract_json, dict) else {}
                orchestration = payload.get("view_orchestration") if isinstance(payload.get("view_orchestration"), dict) else {}
                views = orchestration.get("views") if isinstance(orchestration.get("views"), dict) else {}
                form_spec = views.get("form") if isinstance(views.get("form"), dict) else {}
                rows = form_spec.get("fields") if isinstance(form_spec.get("fields"), list) else []
                normalized_rows: list[tuple[int, str, bool]] = []
                for row in rows:
                    if isinstance(row, str):
                        normalized_rows.append((100, str(row or "").strip(), True))
                        continue
                    if not isinstance(row, dict):
                        continue
                    try:
                        sequence = int(row.get("sequence") or row.get("order") or 100)
                    except Exception:
                        sequence = 100
                    normalized_rows.append((
                        sequence,
                        str(row.get("name") or row.get("field") or row.get("field_name") or "").strip(),
                        row.get("visible") is not False,
                    ))
                for _sequence, name, visible in sorted(normalized_rows, key=lambda item: (item[0], item[1])):
                    if not name or not visible:
                        continue
                    if name.startswith("legacy_visible_") and name in columns and name not in direct_order:
                        direct_order.append(name)
        if direct_order:
            ordered = list(direct_order)
            ordered.extend([name for name in columns if name not in set(ordered)])
            columns = ordered
        labels = profile.get("column_labels") if isinstance(profile.get("column_labels"), dict) else {}
        labels = self._apply_legacy_visible_business_labels(source_contract, columns, labels)
        field_map = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}

        def widget_for(name: str) -> dict[str, Any]:
            field = field_map.get(name) if isinstance(field_map.get(name), dict) else {}
            field_type = str(field.get("type") or field.get("ttype") or "char").strip() or "char"
            label = str(labels.get(name) or field.get("string") or field.get("label") or name).strip()
            label = self._legacy_visible_business_label(model_name, name, label)
            return {
                "widgetId": f"field.{name}",
                "widgetType": "table",
                "fieldCode": name,
                "label": label,
                "span": 12,
                "semanticType": "detail_table",
                "capabilities": ["sortable", "filterable"],
                "componentConfig": {
                    "readonly": True,
                    "required": False,
                    "fieldType": field_type,
                },
            }

        widgets = [widget_for(name) for name in columns]
        layout = contract_v2.get("layoutContract") if isinstance(contract_v2.get("layoutContract"), dict) else {}
        containers = layout.get("containerTree") if isinstance(layout.get("containerTree"), list) else []
        changed = False
        for container in containers:
            if not isinstance(container, dict):
                continue
            existing = container.get("widgetList")
            if isinstance(existing, list):
                container["widgetList"] = deepcopy(widgets)
                container["children"] = []
                changed = True
                break
        if not changed and containers:
            container = containers[0]
            if isinstance(container, dict):
                container["widgetList"] = deepcopy(widgets)
                container["children"] = []
                changed = True
        if changed:
            self._set_v2_data_meta(contract_v2, {"fieldCount": len(columns)})

    def _apply_field_policies_to_v2_status(self, contract_v2: dict[str, Any], source_contract: dict[str, Any]) -> None:
        _projection.apply_field_policies_to_v2_status(contract_v2, source_contract)

    def _ensure_native_layout_widget_status_visible(self, contract_v2: dict[str, Any]) -> None:
        _projection.ensure_native_layout_widget_status_visible(contract_v2)

    def _normalize_final_layout_contract(self, contract_v2: dict[str, Any]) -> None:
        """Restore canonical container facts after every late extension hook."""
        _projection.normalize_final_layout_contract(contract_v2)

    def _inject_action_window_contract(
        self,
        source_contract: dict[str, Any],
        *,
        params: dict[str, Any],
        ui_params: dict[str, Any],
    ) -> None:
        head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
        raw_action_id = (
            params.get("action_id")
            or params.get("actionId")
            or ui_params.get("action_id")
            or ui_params.get("actionId")
            or source_contract.get("action_id")
            or source_contract.get("actionId")
            or head.get("action_id")
        )
        action_id, action_error = parse_positive_int(raw_action_id, allow_empty=True)
        if action_error or not action_id:
            return
        try:
            Action = self.env["ir.actions.act_window"].sudo()
            action = Action.browse(action_id)
        except Exception:
            _logger.debug("ui.contract.v2 action metadata lookup skipped", exc_info=True)
            return
        try:
            if not action.exists():
                return
        except Exception:
            return

        action_name = str(getattr(action, "name", "") or "").strip()
        action_model = str(getattr(action, "res_model", "") or "").strip()
        action_domain_raw = getattr(action, "domain", None)
        action_context_raw = getattr(action, "context", None)
        action_domain = _safe_eval_action_value(action_domain_raw, [])
        action_context = _safe_eval_action_value(action_context_raw, {})

        source_contract["action_id"] = action_id
        if action_model:
            source_contract["model"] = action_model
        if action_name:
            source_contract["title"] = action_name
            head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
            head = dict(head)
            head["title"] = action_name
            head["action_id"] = action_id
            source_contract["head"] = head

        if isinstance(action_domain, list):
            if not source_contract.get("domain"):
                source_contract["domain"] = deepcopy(action_domain)
            head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
            head = dict(head)
            head.setdefault("domain", deepcopy(action_domain))
            source_contract["head"] = head
        if isinstance(action_domain_raw, str) and action_domain_raw.strip():
            if not source_contract.get("domain_raw"):
                source_contract["domain_raw"] = action_domain_raw

        if isinstance(action_context, dict):
            current_context = source_contract.get("context") if isinstance(source_contract.get("context"), dict) else {}
            merged_context = dict(action_context)
            merged_context.update(current_context)
            source_contract["context"] = merged_context
            head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
            head = dict(head)
            head.setdefault("context", deepcopy(merged_context))
            source_contract["head"] = head
        if isinstance(action_context_raw, str) and action_context_raw.strip():
            source_contract["native_action_context_raw"] = action_context_raw
            if not source_contract.get("context_raw"):
                source_contract["context_raw"] = action_context_raw

    def _inject_collection_create_entry_action(
        self,
        source_contract: dict[str, Any],
        *,
        model: str,
        view_type: str,
    ) -> None:
        """Declare the authorized 新建 action for a collection entry.

        A collection's ``entryCapabilities.create`` only says whether the entry
        allows *direct* record creation.  What a list toolbar actually needs is
        the full target (which creation action to run) plus an authorization
        verdict for the current user.  This method resolves that target with
        the same authority the producer already owns:

        * default: the entry's own standard create form for ``model``;
        * override: an entry action whose context declares
          ``sc_create_entry_action_xmlid`` (for example the project ledger
          resolving 新建 to 项目立项).

        Delegated targets are fail-closed against the target's own
        availability: model ACL create, action group membership and the
        published ``(menu_id, action_id)`` route authority.  Direct targets
        declare the target only; the assembler applies the collection's
        effective create capability so default and native-view denials share
        one verdict.
        """
        if not model:
            return
        active_view_type = str(view_type or "").split(",")[0].strip().lower()
        if active_view_type == "list":
            active_view_type = "tree"
        if active_view_type not in {"tree", "kanban"}:
            return

        entry_context = source_contract.get("context") if isinstance(source_contract.get("context"), dict) else {}
        override_xmlid = _surface_text(entry_context.get("sc_create_entry_action_xmlid"))
        override_menu_xmlid = _surface_text(entry_context.get("sc_create_entry_menu_xmlid"))

        target_model = model
        target_action_id = 0
        target_label = ""
        required_groups: list[str] = []
        target_menu_id = 0
        kind = "record_create"

        if override_xmlid:
            override_action = self.env.ref(override_xmlid, raise_if_not_found=False)
            if not override_action:
                source_contract["collectionCreateEntry"] = {
                    "kind": "action",
                    "action_xmlid": override_xmlid,
                    "authorizationAllowed": False,
                    "entitlementEvaluated": False,
                    "reasonCode": "CREATE_ENTRY_ACTION_UNRESOLVED",
                }
                return
            target_action_id = int(override_action.id or 0)
            target_model = _surface_text(override_action.res_model) or target_model
            target_label = _surface_text(override_action.name) or "新建"
            kind = "action"
            for group in override_action.groups_id:
                xmlid = group.get_external_id().get(group.id)
                if xmlid:
                    required_groups.append(xmlid)
            if override_menu_xmlid:
                override_menu = self.env.ref(override_menu_xmlid, raise_if_not_found=False)
                if override_menu:
                    target_menu_id = int(override_menu.id or 0)

        if kind != "action":
            # Default direct create: the producer resolves the target only.  The
            # assembler authorizes it with the collection's effective create
            # capability (model ACL x entry context x native view can_create),
            # so there is exactly one verdict source for direct creation.
            source_contract["collectionCreateEntry"] = {
                "kind": "record_create",
                "model": target_model,
                "label": "新建",
            }
            return

        # Delegated target: model ACL, action groups and published route.
        model_create_allowed = False
        try:
            if target_model in self.env:
                model_create_allowed = self.env[target_model].check_access_rights(
                    "create", raise_exception=False
                )
        except Exception:
            _logger.debug("ui.contract.v2 collection create entry ACL lookup skipped", exc_info=True)
            model_create_allowed = False

        user_group_ids = set(self.env.user.groups_id.ids)
        group_allowed = not override_action.groups_id.ids or bool(
            set(override_action.groups_id.ids) & user_group_ids
        )

        publication_decision = menu_publication_decision(
            published_route_authority(self.env), target_menu_id, target_action_id
        )
        authorization_allowed = bool(
            model_create_allowed
            and group_allowed
            and publication_decision is True
        )
        entitlement_evaluated = True

        entry = {
            "kind": "action",
            "model": target_model,
            "label": target_label or "新建",
            "authorizationAllowed": authorization_allowed,
            "entitlementEvaluated": entitlement_evaluated,
        }
        if kind == "action":
            entry["action_xmlid"] = override_xmlid
            entry["action_id"] = target_action_id
            entry["menu_xmlid"] = override_menu_xmlid
            entry["menu_id"] = target_menu_id
            if required_groups:
                entry["requiredGroups"] = required_groups
        if not authorization_allowed:
            entry["reasonCode"] = "CREATE_ENTRY_NOT_AUTHORIZED"
        source_contract["collectionCreateEntry"] = entry

    def _inject_current_form_settings_action(
        self,
        source_contract: dict[str, Any],
        *,
        params: dict[str, Any],
        ui_params: dict[str, Any],
        model: str,
        view_type: str,
    ) -> None:
        if view_type != "form" or not model:
            return
        action_id = (
            params.get("action_id")
            or params.get("actionId")
            or ui_params.get("action_id")
            or ui_params.get("actionId")
            or source_contract.get("action_id")
            or source_contract.get("actionId")
        )
        view_id = (
            params.get("view_id")
            or params.get("viewId")
            or ui_params.get("view_id")
            or ui_params.get("viewId")
        )
        if not view_id:
            view_ids = source_contract.get("view_ids_by_type")
            if isinstance(view_ids, dict):
                view_id = view_ids.get("form")
        render_profile = (
            source_contract.get("render_profile")
            or params.get("render_profile")
            or params.get("renderProfile")
            or ui_params.get("render_profile")
            or ui_params.get("renderProfile")
            or "edit"
        )
        try:
            from ..app_config_engine.services.assemblers.page_assembler import PageAssembler

            assembler = PageAssembler(self.env, self.su_env)
            assembler._inject_current_form_settings_action(
                source_contract,
                model_name=model,
                action_id=action_id,
                view_id=view_id,
                render_profile=render_profile,
            )
        except Exception:
            _logger.debug("ui.contract.v2 current form settings action injection skipped", exc_info=True)

    def _inject_form_contract_context(
        self,
        source_contract: dict[str, Any],
        *,
        params: dict[str, Any],
        ui_params: dict[str, Any],
        model: str,
        view_type: str,
        stage_timings: dict[str, int] | None = None,
        relation_cache_key: str = "",
    ) -> None:
        if view_type != "form" or not model:
            return
        deferred_relations = source_contract.pop("_create_relations_deferred", False)
        started_at = time.monotonic()
        try:
            from ..app_config_engine.services.assemblers.page_assembler import PageAssembler

            request_context: dict[str, Any] = {}
            action_id, _action_id_error = parse_positive_int(
                params.get("action_id") or ui_params.get("action_id"),
                allow_empty=True,
            )
            if action_id:
                action = self.env["ir.actions.act_window"].sudo().browse(action_id)
                if action.exists() and action.res_model == model:
                    raw_action_context = action.context or "{}"
                    try:
                        action_context = (
                            dict(raw_action_context)
                            if isinstance(raw_action_context, dict)
                            else ast.literal_eval(raw_action_context)
                        )
                    except Exception:
                        action_context = {}
                    if isinstance(action_context, dict):
                        request_context.update(action_context)
            menu_id, _menu_id_error = parse_positive_int(
                params.get("menu_id") or ui_params.get("menu_id"),
                allow_empty=True,
            )
            if menu_id:
                menu = self.env["ir.ui.menu"].sudo().browse(menu_id)
                if menu.exists():
                    menu_xmlid = menu.get_external_id().get(menu.id, "")
                    if menu_xmlid:
                        source_contract["menu_xmlid"] = menu_xmlid
                        head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
                        source_contract["head"] = {**head, "menu_xmlid": menu_xmlid}
            for raw_context in (params.get("context"), ui_params.get("context")):
                if isinstance(raw_context, dict):
                    request_context.update(raw_context)

            for key in (
                "default_type",
                "default_subject",
            ):
                if params.get(key) not in (None, ""):
                    request_context[key] = params.get(key)
                elif ui_params.get(key) not in (None, ""):
                    request_context[key] = ui_params.get(key)
            if request_context:
                current_context = source_contract.get("context") if isinstance(source_contract.get("context"), dict) else {}
                merged_context = PageAssembler._merge_entry_context(current_context, request_context)
                source_contract["context"] = merged_context
                head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
                head = dict(head)
                head["context"] = merged_context
                source_contract["head"] = head
            else:
                merged_context = source_contract.get("context") if isinstance(source_contract.get("context"), dict) else {}
            render_profile = (
                params.get("render_profile")
                or params.get("renderProfile")
                or ui_params.get("render_profile")
                or ui_params.get("renderProfile")
                or source_contract.get("render_profile")
                or "edit"
            )
            normalized_render_profile = str(render_profile or "").strip().lower()
            requested_record_id = str(
                params.get("record_id")
                or params.get("recordId")
                or ui_params.get("record_id")
                or ui_params.get("recordId")
                or ""
            ).strip().lower()
            if requested_record_id == "new":
                normalized_render_profile = "create"
            if normalized_render_profile in {"read", "view"}:
                normalized_render_profile = "readonly"
            if normalized_render_profile not in {"create", "edit", "readonly"}:
                normalized_render_profile = "edit"
            source_contract["render_profile"] = normalized_render_profile
            context_ready_at = time.monotonic()
            assembler = PageAssembler(self.env, self.su_env)
            assembler._inject_relation_entry_contract(
                source_contract,
                model,
                stage_timings=stage_timings,
                relation_cache_key=relation_cache_key,
                carrier=getattr(self, "_request_carrier", None),
            )
            if deferred_relations:
                assembler.finalize_page_access_policy(source_contract, model_name=model)
            relation_contract_at = time.monotonic()
            _apply_form_view_capabilities(source_contract)
            normalized_render_profile = str(
                source_contract.get("effective_render_profile")
                or normalized_render_profile
            ).strip().lower()
            source_record_id = str(source_contract.get("record_id") or "").strip().lower()
            if (
                normalized_render_profile != "create"
                and source_record_id != "new"
            ):
                if stage_timings is not None:
                    stage_timings.update({
                        "form_context_merge": int((context_ready_at - started_at) * 1000),
                        "form_relation_contract": int((relation_contract_at - context_ready_at) * 1000),
                    })
                # The record surface still carries the entry's declared form
                # semantics. A dispatch context declares what saving means and
                # that the transient context is not kept, and that declaration
                # holds after the row is written. It is not structure, so it is
                # applied without turning the structural governance pass back on.
                apply_native_authority_domain_overrides(source_contract, resolve_contract_mode(params))
                return
            contract_mode = resolve_contract_mode(params)
            contract_surface = resolve_contract_surface(params, contract_mode)
            structure_governance = self._form_structure_governance(
                source_contract, model=model, view_type=view_type,
            )
            native_structure = structure_governance.get("form_structure_authority") == "native_authority"
            # The resolved native view already owns field placement and visibility.
            # Generic governance derives core/advanced groups and create visibility,
            # so running it here would silently introduce a second structure owner.
            # Native structure and relation capabilities are retained below.
            if native_structure:
                _mark_record_dependent_native_buttons_hidden_on_create(source_contract)
                # A resolved native view owns the form structure, so the generic
                # governance pass stays off. The overrides that only declare
                # semantics (e.g. a transient dispatch entry's create-flow label)
                # are still applied, otherwise an entry moved onto the native
                # authority would silently lose its declared form governance.
                apply_native_authority_domain_overrides(source_contract, contract_mode)
            governed = None if native_structure else apply_contract_governance(
                source_contract,
                contract_mode,
                contract_surface=contract_surface,
                source_mode="ui.contract.v2",
                inject_contract_mode=False,
            )
            if isinstance(governed, dict):
                source_contract.clear()
                source_contract.update(governed)
                source_contract["render_profile"] = normalized_render_profile
                if merged_context:
                    source_contract["context"] = dict(merged_context)
                    head = source_contract.get("head") if isinstance(source_contract.get("head"), dict) else {}
                    head = dict(head)
                    head["context"] = dict(merged_context)
                    source_contract["head"] = head
            governed_at = time.monotonic()
            self._inject_relation_entry_policies(source_contract, model=model)
            relation_policies_at = time.monotonic()
            self._sync_contract_original_contract_relation_to_v2_nodes(source_contract)
            nodes_synced_at = time.monotonic()
            if stage_timings is not None:
                stage_timings.update({
                    "form_context_merge": int((context_ready_at - started_at) * 1000),
                    "form_relation_contract": int((relation_contract_at - context_ready_at) * 1000),
                    "form_contract_governance": int((governed_at - relation_contract_at) * 1000),
                    "form_relation_policies": int((relation_policies_at - governed_at) * 1000),
                    "form_node_sync": int((nodes_synced_at - relation_policies_at) * 1000),
                })
        except Exception:
            if deferred_relations:
                raise
            _logger.debug("ui.contract.v2 form contract context injection skipped", exc_info=True)

    def _inject_relation_entry_policies(self, source_contract: dict[str, Any], *, model: str) -> None:
        fields = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        context = source_contract.get("context") if isinstance(source_contract.get("context"), dict) else {}
        record = source_contract.get("record") if isinstance(source_contract.get("record"), dict) else {}
        for field_name, descriptor in list(fields.items()):
            if not isinstance(descriptor, dict):
                continue
            policy = call_extension_hook_first(
                self.env,
                "smart_core_relation_entry_policy",
                self.env,
                {
                    "model": model,
                    "field_name": field_name,
                    "relation": str(descriptor.get("relation") or "").strip(),
                    "descriptor": descriptor,
                    "context": context,
                    "record": record,
                },
            )
            if not isinstance(policy, dict):
                continue
            relation_entry = descriptor.get("relation_entry") if isinstance(descriptor.get("relation_entry"), dict) else {}
            relation_entry = dict(relation_entry)
            if isinstance(policy.get("domain"), list):
                relation_entry["domain"] = list(policy.get("domain") or [])
            if "can_create" in policy:
                relation_entry["can_create"] = bool(policy.get("can_create"))
            if "can_open" in policy:
                relation_entry["can_open"] = bool(policy.get("can_open"))
            if str(policy.get("create_mode") or "").strip():
                relation_entry["create_mode"] = str(policy.get("create_mode") or "").strip()
            if str(policy.get("order") or "").strip():
                relation_entry["order"] = str(policy.get("order") or "").strip()
            if str(policy.get("display_field") or "").strip():
                relation_entry["display_field"] = str(policy.get("display_field") or "").strip()
            if isinstance(policy.get("ui_labels"), dict):
                ui_labels = relation_entry.get("ui_labels") if isinstance(relation_entry.get("ui_labels"), dict) else {}
                relation_entry["ui_labels"] = {**ui_labels, **(policy.get("ui_labels") or {})}
            descriptor["relation_entry"] = relation_entry
        source_contract["fields"] = fields

    def _sync_contract_original_contract_relation_to_v2_nodes(self, source_contract: dict[str, Any]) -> None:
        fields = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        descriptor = fields.get("original_contract_id") if isinstance(fields.get("original_contract_id"), dict) else {}
        relation_entry = descriptor.get("relation_entry") if isinstance(descriptor.get("relation_entry"), dict) else {}
        if not relation_entry:
            return
        v2 = source_contract.get("contract_v2") if isinstance(source_contract.get("contract_v2"), dict) else {}
        if not v2:
            v2 = source_contract.get("unifiedPageContractV2") if isinstance(source_contract.get("unifiedPageContractV2"), dict) else {}
        layout = v2.get("layoutContract") if isinstance(v2.get("layoutContract"), dict) else {}
        roots = layout.get("containerTree") if isinstance(layout.get("containerTree"), list) else []
        if not roots:
            return

        def is_original_node(node: dict[str, Any]) -> bool:
            return str(
                node.get("name")
                or node.get("field")
                or node.get("fieldCode")
                or node.get("widgetId")
                or ""
            ).strip() in {"original_contract_id", "field.original_contract_id"}

        def apply(node: dict[str, Any]) -> None:
            field_info = node.get("fieldInfo") if isinstance(node.get("fieldInfo"), dict) else {}
            field_info = {**field_info, "relation_entry": deepcopy(relation_entry)}
            node["fieldInfo"] = field_info
            node["field_info"] = field_info
            component_config = node.get("componentConfig") if isinstance(node.get("componentConfig"), dict) else {}
            component_config = {**component_config, "relationEntry": deepcopy(relation_entry)}
            node["componentConfig"] = component_config

        def walk(items: list[Any]) -> None:
            for item in items:
                if not isinstance(item, dict):
                    continue
                if is_original_node(item):
                    apply(item)
                for key in ("children", "tabs", "pages", "groups", "fields", "widgetList", "nodes", "items"):
                    child = item.get(key)
                    if isinstance(child, list):
                        walk(child)

        walk(roots)

    def _inject_business_operation_contract(self, source_contract: dict[str, Any], *, model: str, view_type: str) -> None:
        try:
            has_model = bool(model and model in self.env)
        except Exception:
            return
        if not has_model:
            return
        try:
            model_obj = self.env[model]
            model_fields = getattr(model_obj, "_fields", {}) or {}
            if not model_fields:
                return
        except Exception:
            _logger.debug("ui.contract.v2 business operation projection skipped: model inspect failed", exc_info=True)
            return

        fields_contract = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        # ``_fields`` is the registry's complete field set, not the set this
        # request is authorized to expose.  Hydrate the authority through the
        # current user's environment; never use sudo or infer Contract fields
        # from registry metadata alone.
        try:
            carrier = getattr(self, "_request_carrier", None)
            authorized_field_descriptors = carrier.take_actor_fields(model_obj.env, model) if carrier is not None else None
            if authorized_field_descriptors is None:
                authorized_field_descriptors = model_obj.fields_get(list(model_fields)) or {}
        except Exception:
            _logger.debug(
                "ui.contract.v2 permission-aware field hydration failed for model=%s",
                model,
                exc_info=True,
            )
            authorized_field_descriptors = {}
        authorized_field_descriptors = {
            str(name): dict(descriptor)
            for name, descriptor in authorized_field_descriptors.items()
            if str(name) in model_fields and isinstance(descriptor, dict)
        }
        descriptor_cache: dict[str, dict[str, Any]] = {}

        def descriptor(name: str) -> dict[str, Any]:
            if name in descriptor_cache:
                return descriptor_cache[name]
            if name not in authorized_field_descriptors:
                descriptor_cache[name] = {}
                return descriptor_cache[name]
            current = fields_contract.get(name) if isinstance(fields_contract.get(name), dict) else {}
            fetched = authorized_field_descriptors.get(name) or {}
            descriptor_cache[name] = dict(current or fetched)
            if not current and fetched:
                fields_contract[name] = dict(fetched)
                source_contract["fields"] = fields_contract
            return descriptor_cache[name]

        def has_field(name: str) -> bool:
            return bool(name and name in authorized_field_descriptors)

        def field_type(name: str) -> str:
            meta = descriptor(name)
            return str(meta.get("type") or "").strip()

        def field_relation(name: str) -> str:
            meta = descriptor(name)
            return str(meta.get("relation") or "").strip()

        form_structure_field_labels: dict[str, str] = {}

        def field_label(name: str) -> str:
            field_name = str(name or "").strip()
            override = form_structure_field_labels.get(field_name)
            if override:
                return override
            meta = descriptor(field_name)
            label = str(meta.get("string") or field_name).strip()
            if field_name == "source_created_by":
                return "录入人"
            if field_name == "source_created_at":
                return "录入时间"
            label = self._legacy_visible_business_label(model, field_name, label)
            return label or field_name

        def is_technical(name: str) -> bool:
            return (
                name in BUSINESS_OPERATION_TECHNICAL_FIELDS
                or any(name.startswith(prefix) for prefix in BUSINESS_OPERATION_TECHNICAL_PREFIXES)
            )

        form_structure_governed_field_names: set[str] = set()

        def is_form_structure_internal(name: str) -> bool:
            if not name or name in BUSINESS_FORM_STRUCTURE_ALLOWED_LEGACY_FIELDS:
                return False
            if name in form_structure_governed_field_names:
                return False
            return (
                is_technical(name)
                or name in BUSINESS_FORM_STRUCTURE_INTERNAL_FIELDS
                or any(name.startswith(prefix) for prefix in BUSINESS_FORM_STRUCTURE_INTERNAL_PREFIXES)
                or any(token in name for token in BUSINESS_FORM_STRUCTURE_INTERNAL_TOKENS)
                or any(name.endswith(suffix) for suffix in BUSINESS_FORM_STRUCTURE_INTERNAL_SUFFIXES)
            )

        def unique(items: list[str]) -> list[str]:
            out: list[str] = []
            seen: set[str] = set()
            for item in items:
                value = str(item or "").strip()
                if value and value not in seen and has_field(value):
                    seen.add(value)
                    out.append(value)
            return out

        def field_names_from_layout(rows: Any) -> list[str]:
            out: list[str] = []

            def visit(node: Any) -> None:
                if isinstance(node, list):
                    for child in node:
                        visit(child)
                    return
                if not isinstance(node, dict):
                    return
                node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
                node_name = str(node.get("name") or node.get("field") or "").strip()
                if node_type == "field" and node_name:
                    out.append(node_name)
                for key in ("children", "tabs", "pages", "groups", "fields", "widgetList"):
                    visit(node.get(key))

            visit(rows)
            return out

        def section_titles_from_layout(rows: Any) -> list[str]:
            out: list[str] = []
            seen: set[str] = set()

            def add(raw: Any) -> None:
                title = str(raw or "").strip()
                if title and title not in seen:
                    seen.add(title)
                    out.append(title)

            def visit(node: Any) -> None:
                if isinstance(node, list):
                    for child in node:
                        visit(child)
                    return
                if not isinstance(node, dict):
                    return
                node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
                if node_type != "field":
                    add(node.get("title") or node.get("string") or node.get("label"))
                for key in ("children", "tabs", "pages", "groups", "fields", "widgetList"):
                    visit(node.get(key))

            visit(rows)
            return out

        def source_form_field_candidates() -> list[str]:
            governed_field_names = form_structure_governance.get("field_names")
            if isinstance(governed_field_names, list) and (
                governed_field_names
                or form_structure_governance.get("field_groups")
                or form_structure_governance.get("hidden_field_names")
            ):
                return unique([str(item or "").strip() for item in governed_field_names])
            field_groups = source_contract.get("field_groups") if isinstance(source_contract.get("field_groups"), list) else []
            group_fields: list[str] = []
            for group in field_groups:
                if isinstance(group, dict) and isinstance(group.get("fields"), list):
                    group_fields.extend(str(item or "").strip() for item in group.get("fields") or [])
            views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
            form_view = views.get("form") if isinstance(views.get("form"), dict) else {}
            layout_fields = field_names_from_layout(form_view.get("layout"))
            explicit_fields = source_contract.get("visible_fields") if isinstance(source_contract.get("visible_fields"), list) else []
            governed_fields = layout_fields + group_fields
            if governed_fields:
                return unique(governed_fields)
            return unique([str(item or "").strip() for item in explicit_fields])

        form_structure_governance = self._form_structure_governance(
            source_contract,
            model=model,
            view_type=view_type,
        )
        form_structure_field_labels.update(
            {
                str(key or "").strip(): str(value or "").strip()
                for key, value in (form_structure_governance.get("field_labels") or {}).items()
                if str(key or "").strip() and str(value or "").strip()
            }
        )
        # Inject view-level field string overrides.  fields_get() returns
        # model-level labels only; explicit <field string="..."/> in the
        # form view must win so per-action labels (e.g. 主体类型 vs 客户类型)
        # are respected downstream by authoritativeFieldLabels.
        if view_type == "form":
            _views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
            _form_view = _views.get("form") if isinstance(_views.get("form"), dict) else {}
            _view_layout = _form_view.get("layout")
            if _view_layout:
                def _collect_view_field_labels(rows: Any) -> dict[str, str]:
                    labels: dict[str, str] = {}
                    def visit(node: Any) -> None:
                        if isinstance(node, list):
                            for child in node:
                                visit(child)
                            return
                        if not isinstance(node, dict):
                            return
                        node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
                        node_name = str(node.get("name") or node.get("field") or "").strip()
                        node_string = str(node.get("string") or node.get("label") or "").strip()
                        if node_type == "field" and node_name and node_string:
                            labels[node_name] = node_string
                        for key in ("children", "tabs", "pages", "groups", "fields", "widgetList"):
                            visit(node.get(key))
                    visit(rows)
                    return labels
                _view_field_labels = _collect_view_field_labels(_view_layout)
                if _view_field_labels:
                    form_structure_field_labels.update(_view_field_labels)
        form_structure_governed_field_names.update(
            str(item or "").strip()
            for item in (form_structure_governance.get("field_names") or [])
            if str(item or "").strip()
        )
        hidden_form_fields = {
            str(item or "").strip()
            for item in (form_structure_governance.get("hidden_field_names") or [])
            if str(item or "").strip()
        }
        form_field_candidates = source_form_field_candidates() if form_structure_governance else []
        source_section_titles: list[str] = []
        if form_structure_governance:
            views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
            form_view = views.get("form") if isinstance(views.get("form"), dict) else {}
            source_section_titles = section_titles_from_layout(form_view.get("layout"))
            for title in form_structure_governance.get("section_titles") or []:
                value = str(title or "").strip()
                if value and value not in source_section_titles:
                    source_section_titles.append(value)
        note_field = next((name for name in ("note", "remark", "remarks", "description", "memo") if has_field(name)), "")
        attachment_field = next(
            (
                name
                for name in model_fields
                if (
                    name == "attachment_ids"
                    or (field_type(name) == "many2many" and field_relation(name) == "ir.attachment")
                )
            ),
            "",
        )
        detail_fields = unique([
            name
            for name in model_fields
            if field_type(name) == "one2many" and not is_technical(name)
        ])
        priority_fields = unique([
            name
            for name in BUSINESS_OPERATION_FIELD_PRIORITY
            if has_field(name)
            and name not in hidden_form_fields
            and field_type(name) not in {"one2many", "many2many"}
        ])
        source_common_fields = (
            [
                name
                for name in form_field_candidates
                if not is_form_structure_internal(name) and field_type(name) not in {"one2many", "many2many"}
            ]
            if view_type == "form"
            else []
        )
        source_detail_fields = (
            [
                name
                for name in form_field_candidates
                if not is_form_structure_internal(name) and field_type(name) in {"one2many", "many2many"}
            ]
            if view_type == "form"
            else []
        )
        common_fields = unique(priority_fields + source_common_fields)
        if note_field and note_field not in hidden_form_fields and note_field not in common_fields:
            common_fields.append(note_field)
        field_aliases = self._form_field_aliases(model, source_contract)
        if field_aliases:
            common_fields = unique([self._resolve_form_field_alias(name, field_aliases) for name in common_fields])
        common_fields = [name for name in common_fields if name not in hidden_form_fields]

        amount_fields = [
            name
            for name in common_fields
            if field_type(name) in {"float", "integer", "monetary"} or "amount" in name
        ]
        alias_targets = [target for target in field_aliases.values() if has_field(target)]
        if alias_targets:
            amount_fields = unique([self._resolve_form_field_alias(name, field_aliases) for name in amount_fields] + alias_targets)
        date_fields = [
            name
            for name in common_fields
            if field_type(name) in {"date", "datetime"} or name.startswith("date_") or name.endswith("_time")
        ]
        status_field = next((name for name in ("state", "document_status", "status", "lifecycle_state") if has_field(name)), "")

        profile = source_contract.get("business_operation_profile") if isinstance(source_contract.get("business_operation_profile"), dict) else {}
        profile.update({
            "source": "ui.contract.v2.business_operation_projection",
            "model": model,
            "view_type": view_type,
            "common_fields": common_fields,
            "amount_fields": amount_fields,
            "date_fields": date_fields,
            "status_field": status_field,
            "note_field": note_field,
            "attachment_field": attachment_field,
            "detail_fields": detail_fields,
            "form_structure_common_fields": source_common_fields,
            "form_structure_detail_fields": source_detail_fields,
            "field_labels": {name: field_label(name) for name in unique(common_fields + detail_fields + [attachment_field])},
            "capabilities": {
                "remarks": bool(note_field),
                "attachments": bool(attachment_field),
                "details": bool(detail_fields),
                "collaboration": any(has_field(name) for name in ("message_ids", "activity_ids")),
            },
        })
        if form_structure_governance:
            profile["form_structure_governance"] = form_structure_governance
            profile["source_section_titles"] = source_section_titles
        source_contract["business_operation_profile"] = profile

        if view_type in {"tree", "list"}:
            self._merge_business_list_profile(
                source_contract,
                common_fields=common_fields,
                amount_fields=amount_fields,
                note_field=note_field,
                status_field=status_field,
                label_for=field_label,
                type_for=field_type,
            )
        elif view_type == "kanban":
            self._merge_business_kanban_profile(
                source_contract,
                label_for=field_label,
                type_for=field_type,
            )

        if form_structure_governance:
            if _projection.has_selected_form_structure_authority(form_structure_governance):
                form_structure = self._build_form_structure_contract(
                    model=model,
                    profile=profile,
                    field_type=field_type,
                    unique=unique,
                    field_label=field_label,
                    governance=form_structure_governance,
                    navigation_title=str(source_contract.get("title") or "").strip(),
                )
            else:
                action_id = self._source_action_id(source_contract)
                form_view_ids = source_contract.get("view_ids_by_type") if isinstance(source_contract.get("view_ids_by_type"), dict) else {}
                try:
                    form_view_id = int(source_contract.get("view_id") or form_view_ids.get("form") or 0)
                except (TypeError, ValueError):
                    form_view_id = 0
                identity_fields = [
                    str(name).strip()
                    for name in (
                        form_structure_governance.get("identity_fields")
                        if isinstance(form_structure_governance.get("identity_fields"), list)
                        else []
                    )
                    if str(name).strip()
                ]
                try:
                    native_view = self._project_native_form_view(model, action_id=action_id, view_id=form_view_id)
                    form_structure = build_native_form_structure_contract(
                        native_view,
                        model=model,
                        identity_fields=identity_fields,
                        field_labels={name: field_label(name) for name in profile.get("common_fields") or []},
                        navigation_title=str(source_contract.get("title") or "").strip(),
                    )
                    form_structure["surfaces"] = self._form_structure_surfaces(model=model)
                    _shadow.record_native_success(model, action_id, form_view_id, "native_form_slots")
                except Exception as native_exc:
                    _logger.warning("native form structure build failed in business operation path; falling back to minimal structure model=%s", model, exc_info=True)
                    _shadow.record_native_failure(model, action_id, form_view_id, type(native_exc).__name__)
                    form_structure = self._build_form_structure_contract(
                        model=model,
                        profile=profile,
                        field_type=field_type,
                        unique=unique,
                        field_label=field_label,
                        governance=form_structure_governance,
                        navigation_title=str(source_contract.get("title") or "").strip(),
                    )
                    if isinstance(form_structure, dict) and any(
                        str(item.get("slot")) == "primary_facts"
                        for item in (form_structure.get("slots") or [])
                        if isinstance(item, dict)
                    ):
                        _shadow.record_default_fallback(model, action_id, form_view_id)
            source_contract["form_structure_contract"] = form_structure
            form_structure = source_contract.get("form_structure_contract")
            if isinstance(form_structure, dict) and isinstance(form_structure.get("fieldOwnership"), dict):
                source_contract["field_ownership"] = form_structure["fieldOwnership"]
            if attachment_field:
                collaboration = source_contract.get("collaboration") if isinstance(source_contract.get("collaboration"), dict) else {}
                attachments = collaboration.get("attachments") if isinstance(collaboration.get("attachments"), dict) else {}
                attachments.update({
                    "enabled": True,
                    "field": attachment_field,
                    "label": attachments.get("label") or "附件",
                    "ui_labels": attachments.get("ui_labels") if isinstance(attachments.get("ui_labels"), dict) else {
                        "label": "附件",
                        "upload": "上传附件",
                        "uploading": "上传中...",
                        "download": "下载",
                        "upload_failed": "附件上传失败",
                        "download_failed": "附件下载失败",
                        "size_exceeded": "文件过大",
                    },
                })
                collaboration["attachments"] = attachments
                source_contract["collaboration"] = collaboration

    def _merge_business_kanban_profile(
        self,
        source_contract: dict[str, Any],
        *,
        label_for,
        type_for,
    ) -> None:
        views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
        kanban = views.get("kanban") if isinstance(views.get("kanban"), dict) else {}
        raw_rows = kanban.get("fields") if isinstance(kanban.get("fields"), list) else []
        model_name = str(
            source_contract.get("model")
            or ((source_contract.get("pageInfo") or {}).get("model") if isinstance(source_contract.get("pageInfo"), dict) else "")
            or ((source_contract.get("head") or {}).get("model") if isinstance(source_contract.get("head"), dict) else "")
            or ""
        ).strip()
        try:
            model_fields = getattr(self.env[model_name], "_fields", {}) if model_name and model_name in self.env else {}
        except Exception:
            model_fields = {}

        def normalize_row(row: Any) -> tuple[int, str, str, bool]:
            if isinstance(row, str):
                return 100, str(row or "").strip(), "", True
            if not isinstance(row, dict):
                return 100, "", "", True
            try:
                sequence = int(row.get("sequence") or row.get("order") or 100)
            except Exception:
                sequence = 100
            name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            label = str(row.get("label") or row.get("string") or row.get("display_label") or "").strip()
            return sequence, name, label, row.get("visible") is not False

        direct_rows: list[tuple[int, str, str, bool]] = []
        if model_name and "ui.business.config.contract" in self.env:
            try:
                configs = self.env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                    model_name,
                    view_type="kanban",
                    action_id=self._source_action_id(source_contract),
                )
            except Exception:
                configs = []
            for config in configs:
                payload = config.contract_json if isinstance(config.contract_json, dict) else {}
                orchestration = payload.get("view_orchestration") if isinstance(payload.get("view_orchestration"), dict) else {}
                cfg_views = orchestration.get("views") if isinstance(orchestration.get("views"), dict) else {}
                spec = cfg_views.get("kanban") if isinstance(cfg_views.get("kanban"), dict) else {}
                rows = spec.get("fields") if isinstance(spec.get("fields"), list) else []
                direct_rows.extend(normalize_row(row) for row in rows)

        rows = direct_rows or [normalize_row(row) for row in raw_rows]
        if not rows:
            return
        hidden: set[str] = set()
        fields: list[str] = []
        labels: dict[str, str] = {}
        for _sequence, name, label, visible in sorted(rows, key=lambda item: (item[0], item[1])):
            if not name or (model_fields and name not in model_fields):
                continue
            if not visible:
                hidden.add(name)
                fields = [item for item in fields if item != name]
                labels.pop(name, None)
                continue
            if name in hidden:
                hidden.remove(name)
            if name not in fields:
                fields.append(name)
            if label:
                labels[name] = label
        if not fields and not labels:
            return

        existing_fields = []
        for row in raw_rows:
            _sequence, name, _label, visible = normalize_row(row)
            if name and visible and name not in hidden and name not in fields and (not model_fields or name in model_fields):
                existing_fields.append(name)
        fields.extend(existing_fields)
        labels = {name: labels.get(name) or label_for(name) for name in fields}

        fields_map = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        fields_map = dict(fields_map)
        for name in fields:
            descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
            descriptor = dict(descriptor)
            descriptor["name"] = descriptor.get("name") or name
            descriptor["string"] = labels.get(name) or label_for(name)
            descriptor["label"] = labels.get(name) or label_for(name)
            descriptor["type"] = descriptor.get("type") or type_for(name) or "char"
            fields_map[name] = descriptor
        source_contract["fields"] = fields_map

        kanban.update({
            "fields": [
                {
                    "name": name,
                    "label": labels.get(name) or label_for(name),
                    "string": labels.get(name) or label_for(name),
                    "type": type_for(name) or "char",
                }
                for name in fields
            ],
            "field_labels": labels,
        })
        views["kanban"] = kanban
        source_contract["views"] = views

        profile = source_contract.get("list_profile") if isinstance(source_contract.get("list_profile"), dict) else {}
        profile_labels = profile.get("column_labels") if isinstance(profile.get("column_labels"), dict) else {}
        profile["column_labels"] = {**profile_labels, **labels}
        source_contract["list_profile"] = profile

    def _form_structure_governance(self, source_contract: dict[str, Any], *, model: str, view_type: str) -> dict[str, Any]:
        """Consume the resolved view, without a second configuration lookup."""
        if view_type != "form":
            return {}
        views = source_contract.get("views") or {}
        form_view = views.get("form") or {}
        for carrier in (form_view, source_contract):
            governance = carrier.get("governance") or {}
            orchestration = governance.get("view_orchestration") or {}
            resolved = orchestration.get("form_structure_projection")
            if isinstance(resolved, dict):
                return deepcopy(resolved)
        # Older cached native snapshots have no config-resolution carrier. Their
        # existing parsed layout remains authoritative; never re-read config.
        if isinstance(form_view.get("layout"), list) and form_view["layout"]:
            return {
                "source": "native_form_layout", "owner_layer": "native_form_layout",
                "form_structure_authority": "native_authority",
                "form_presentation_mode": "workspace",
            }
        return {}

    def _form_structure_surfaces(
        self,
        *,
        model: str,
        capabilities: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Compose the declared form surfaces for the current identity.

        The product layer declares the surfaces and resolves each role gate; this
        method only normalizes the declaration and falls back to the model
        capability when no policy is registered.
        """
        caps = capabilities if isinstance(capabilities, dict) else self._model_surface_capabilities(model)
        try:
            payload = call_extension_hook_first(
                self.env,
                FORM_STRUCTURE_SURFACE_POLICY_HOOK,
                self.env,
                model,
                dict(caps),
            )
        except Exception:
            _logger.debug("form structure surface policy hook failed", exc_info=True)
            payload = None
        return project_form_structure_surfaces(payload)

    def _surface_capability_model(self, model: str):
        """Resolve the model whose real field names drive the surface probe.

        Only "this environment has no such model" may answer nothing.  Reading
        the field API stays outside the guard on purpose: the retired version
        called ``fields_get`` with a keyword this Odoo build does not accept, the
        swallowed ``TypeError`` became an empty capability set, and every
        contract then declared ``surfaces: []`` — a wrong default that silently
        removed a real product region from every form while the pure-unittest
        boundary tests (which inject ``capabilities``) kept passing.
        """
        try:
            model_obj = self.env[model]
        except (KeyError, TypeError):
            # KeyError: the registry has no such model.  TypeError: the caller
            # supplied an env double that cannot resolve models at all.
            return None
        sudo = getattr(model_obj, "sudo", None)
        if not callable(sudo):
            # An env double without the ORM surface cannot answer a field
            # registry question, so it must not fabricate capabilities either.
            return None
        return sudo()

    def _model_surface_capabilities(self, model: str) -> dict[str, bool]:
        """Return the declared-surface capability of a model, from its real fields."""
        names: set[str] = set()
        if model:
            model_obj = self._surface_capability_model(model)
            if model_obj is not None:
                names = set(model_obj.fields_get(["message_ids", "activity_ids", "attachment_ids"]) or {})
        return {
            "collaboration": bool({"message_ids", "activity_ids"} & names),
            "remarks": "message_ids" in names,
            "attachments": "attachment_ids" in names,
        }

    def _build_form_structure_contract(
        self,
        *,
        model: str,
        profile: dict[str, Any],
        field_type,
        unique,
        field_label,
        governance: dict[str, Any] | None = None,
        navigation_title: str = "",
    ) -> dict[str, Any]:
        return _form_structure.build_form_structure_contract(
            self,
            model=model,
            profile=profile,
            field_type=field_type,
            unique=unique,
            field_label=field_label,
            governance=governance,
            navigation_title=navigation_title,
        )

    def _merge_business_list_profile(
        self,
        source_contract: dict[str, Any],
        *,
        common_fields: list[str],
        amount_fields: list[str],
        note_field: str,
        status_field: str,
        label_for,
        type_for,
    ) -> None:
        views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
        tree = views.get("tree") if isinstance(views.get("tree"), dict) else views.get("list") if isinstance(views.get("list"), dict) else {}
        raw_columns = tree.get("columns") if isinstance(tree.get("columns"), list) else []
        tree_schema_rows = tree.get("columns_schema") if isinstance(tree.get("columns_schema"), list) else []
        native_default_hidden = {
            str(row.get("name") or "").strip()
            for row in [*raw_columns, *tree_schema_rows]
            if isinstance(row, dict)
            and str(row.get("name") or "").strip()
            and str(row.get("optional") or "").strip().lower() == "hide"
        }
        direct_orchestration_columns: list[str] = []
        direct_orchestration_labels: dict[str, str] = {}
        direct_orchestration_visibility: dict[str, bool] = {}
        model_name = str(
            source_contract.get("model")
            or ((source_contract.get("pageInfo") or {}).get("model") if isinstance(source_contract.get("pageInfo"), dict) else "")
            or ((source_contract.get("head") or {}).get("model") if isinstance(source_contract.get("head"), dict) else "")
            or ""
        ).strip()
        visibility_maps = call_extension_hook_first(
            self.env,
            "smart_core_business_list_default_visibility",
            self.env,
        )
        visibility_policy = (
            visibility_maps.get(model_name)
            if isinstance(visibility_maps, dict) and isinstance(visibility_maps.get(model_name), dict)
            else {}
        )
        policy_default_visible = [
            str(name or "").strip()
            for name in visibility_policy.get("visible", [])
            if str(name or "").strip()
        ]
        policy_default_hidden = {
            str(name or "").strip()
            for name in visibility_policy.get("hidden", [])
            if str(name or "").strip()
        }
        policy_cross_device_critical = [
            str(name or "").strip()
            for name in visibility_policy.get("critical", [])
            if str(name or "").strip()
        ]
        allowed_cell_roles = {
            "actions",
            "date",
            "description",
            "favorite",
            "identity",
            "money",
            "relation",
            "status",
            "text",
        }
        policy_cell_roles = {
            str(name or "").strip(): str(role or "").strip().lower()
            for name, role in (
                visibility_policy.get("roles", {}).items()
                if isinstance(visibility_policy.get("roles"), dict)
                else []
            )
            if str(name or "").strip()
            and str(role or "").strip().lower() in allowed_cell_roles
        }
        if model_name and "ui.business.config.contract" in self.env:
            try:
                direct_configs = self.env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                    model_name,
                    view_type="tree",
                    action_id=self._source_action_id(source_contract),
                )
            except Exception:
                direct_configs = []
            for config in direct_configs:
                payload = config.contract_json if isinstance(config.contract_json, dict) else {}
                orchestration = payload.get("view_orchestration") if isinstance(payload.get("view_orchestration"), dict) else {}
                cfg_views = orchestration.get("views") if isinstance(orchestration.get("views"), dict) else {}
                spec = cfg_views.get("tree") if isinstance(cfg_views.get("tree"), dict) else cfg_views.get("list")
                if not isinstance(spec, dict):
                    continue
                rows = spec.get("columns") if isinstance(spec.get("columns"), list) else spec.get("fields")
                if not isinstance(rows, list):
                    continue
                normalized_rows = []
                for index, row in enumerate(rows):
                    if isinstance(row, str):
                        name = str(row or "").strip()
                        label = ""
                        visible = True
                        sequence = 100
                    elif isinstance(row, dict):
                        name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
                        label = str(row.get("label") or row.get("string") or row.get("display_label") or "").strip()
                        visible = row.get("visible") is not False
                        if "visible" in row and isinstance(row.get("visible"), bool):
                            direct_orchestration_visibility[name] = bool(row.get("visible"))
                        try:
                            sequence = int(row.get("sequence") or row.get("order") or 100)
                        except Exception:
                            sequence = 100
                    else:
                        continue
                    if not name:
                        continue
                    normalized_rows.append((sequence, index, name, label, visible))
                for _sequence, _index, name, label, visible in sorted(normalized_rows, key=lambda item: (item[0], item[1])):
                    if not visible:
                        direct_orchestration_columns = [item for item in direct_orchestration_columns if item != name]
                        continue
                    if name not in direct_orchestration_columns:
                        direct_orchestration_columns.append(name)
                    if label:
                        direct_orchestration_labels[name] = label
        action_view_override = None
        action_view_columns = list(action_view_override.get("columns") or []) if action_view_override else []
        action_view_labels = dict(action_view_override.get("column_labels") or {}) if action_view_override else {}
        legacy_view_columns = []
        for row in [*raw_columns, *tree_schema_rows]:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if name.startswith("legacy_visible_") and name not in legacy_view_columns:
                legacy_view_columns.append(name)
        legacy_override = None
        columns: list[str] = []
        explicit_view_columns: list[str] = []
        has_explicit_view_columns = False
        for row in raw_columns:
            name = str(row.get("name") if isinstance(row, dict) else row or "").strip()
            if name and name not in columns:
                columns.append(name)
                explicit_view_columns.append(name)
                has_explicit_view_columns = True
        if direct_orchestration_columns:
            columns = list(direct_orchestration_columns)
            explicit_view_columns = list(direct_orchestration_columns)
            has_explicit_view_columns = True
        if policy_default_visible:
            available_names = {
                str(row.get("name") if isinstance(row, dict) else row or "").strip()
                for row in [*raw_columns, *tree_schema_rows]
            }
            fields_map = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
            available_names.update(str(name or "").strip() for name in fields_map)
            preferred = [name for name in policy_default_visible if name in available_names or name in columns]
            columns = [*preferred, *[name for name in columns if name not in preferred]]
            explicit_view_columns = list(columns)
        profile = source_contract.get("list_profile") if isinstance(source_contract.get("list_profile"), dict) else {}
        if not direct_orchestration_columns:
            for name in profile.get("columns") if isinstance(profile.get("columns"), list) else []:
                normalized = str(name or "").strip()
                if normalized and normalized not in columns:
                    columns.append(normalized)
        column_policy = profile.get("column_policy") if isinstance(profile.get("column_policy"), dict) else {}
        column_policy_mode = str(column_policy.get("mode") or "").strip().lower()
        strict_columns = column_policy_mode == "strict" or (has_explicit_view_columns and column_policy_mode != "extend")
        override_labels = {}
        if legacy_override:
            columns = list(legacy_override.get("columns") or [])
            override_labels = dict(legacy_override.get("column_labels") or {})
            strict_columns = True
        elif action_view_columns:
            columns = action_view_columns
            override_labels = dict(action_view_labels)
            strict_columns = True
        elif (
            legacy_view_columns
            and explicit_view_columns
            and all(name.startswith("legacy_visible_") for name in explicit_view_columns)
        ):
            columns = legacy_view_columns
            strict_columns = True
        if not strict_columns:
            for name in common_fields:
                if name and name not in columns:
                    columns.append(name)
            if note_field and note_field not in columns:
                columns.append(note_field)
        max_visible_columns = 24
        if not strict_columns and len(columns) > max_visible_columns:
            selected = columns[:max_visible_columns]
            list_visibility_fields = [
                "operation_strategy",
                "entry_user_text",
                "entry_time",
                "contract_duration_text",
                "contract_payment_method_text",
                "attachment_text",
            ]
            protected = [
                name
                for name in amount_fields + [note_field] + list_visibility_fields
                if name and name in columns and name not in selected
            ]
            protected_names = set(amount_fields + [note_field] + list_visibility_fields)
            for name in protected:
                replace_index = len(selected) - 1
                while replace_index >= 0 and selected[replace_index] in protected_names:
                    replace_index -= 1
                if replace_index < 0:
                    break
                selected[replace_index] = name
                protected_names.add(name)
            columns = selected
        if not columns:
            return

        # Configured columns are the declared order only. The stored personal
        # preference is applied exactly once, by the frontend consumer, against
        # the declared preference_policy below; the server never reorders the
        # declared contract with a user choice.
        labels = profile.get("column_labels") if isinstance(profile.get("column_labels"), dict) else {}
        view_column_labels = {}
        for row in [*raw_columns, *tree_schema_rows]:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if not name:
                continue
            label = str(row.get("label") or row.get("string") or "").strip()
            if label:
                view_column_labels[name] = label
        labels = {**{name: label_for(name) for name in columns}, **labels, **view_column_labels, **direct_orchestration_labels, **override_labels}
        labels = self._apply_legacy_visible_business_labels(source_contract, columns, labels)
        deduped_columns: list[str] = []
        preserve_duplicate_labels = bool(direct_orchestration_columns) or (
            bool(columns) and all(str(name or "").startswith("legacy_visible_") for name in columns)
        )
        seen_keys: set[str] = set()
        for name in columns:
            label = str(labels.get(name) or label_for(name) or name).strip()
            dedupe_key = name if preserve_duplicate_labels else (label or name)
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            deduped_columns.append(name)
        columns = deduped_columns
        labels = {name: labels.get(name) or label_for(name) for name in columns}
        fields_map = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        if fields_map:
            fields_map = dict(fields_map)
            for name, label in labels.items():
                field = fields_map.get(name)
                if not isinstance(field, dict):
                    continue
                descriptor = dict(field)
                descriptor["string"] = label
                descriptor["label"] = label
                fields_map[name] = descriptor
            source_contract["fields"] = fields_map
        derived_status_field = str(profile.get("status_field") or status_field or "").strip()
        if not derived_status_field:
            derived_status_field = next(
                (name for name in columns if policy_cell_roles.get(name) == "status"),
                "",
            )
        if not derived_status_field:
            derived_status_field = next(
                (
                    name
                    for name in columns
                    if any(token in str(name or "").lower() for token in ("state", "status"))
                ),
                "",
            )
        default_primary = "name" if "name" in columns else next((name for name in columns if name != derived_status_field), columns[0])
        row_primary = str(profile.get("row_primary") or default_primary or "").strip()
        row_secondary = str(profile.get("row_secondary") or "").strip()
        if not row_secondary and row_primary != derived_status_field and "project_id" in columns:
            row_secondary = "project_id"
        prior_profile_hidden = {
            str(name or "").strip()
            for name in (
                profile.get("hidden_columns")
                if isinstance(profile.get("hidden_columns"), list)
                else []
            )
            if str(name or "").strip()
        }
        policy_default_visible_set = set(policy_default_visible)
        canonical_column_visibility: dict[str, bool] = {}
        for name in columns:
            if name in direct_orchestration_visibility:
                canonical_column_visibility[name] = direct_orchestration_visibility[name]
            elif name in policy_default_visible_set:
                canonical_column_visibility[name] = True
            elif name in policy_default_hidden:
                canonical_column_visibility[name] = False
            elif name in native_default_hidden or name in prior_profile_hidden:
                canonical_column_visibility[name] = False
            else:
                canonical_column_visibility[name] = True
        field_policies = source_contract.get("field_policies") if isinstance(source_contract.get("field_policies"), dict) else {}
        fields_map = source_contract.get("fields") if isinstance(source_contract.get("fields"), dict) else {}
        meta_fields = source_contract.get("meta_fields") if isinstance(source_contract.get("meta_fields"), list) else []
        source_modifiers = source_contract.get("modifiers") if isinstance(source_contract.get("modifiers"), dict) else {}
        modifier_patches = source_contract.get("modifiers_patch") if isinstance(source_contract.get("modifiers_patch"), dict) else {}
        visibility_constrained_fields: set[str] = set()
        for name in columns:
            policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
            descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
            if (
                isinstance(policy.get("visible"), bool)
                or any(key in descriptor for key in ("visible", "invisible", "column_invisible", "modifiers", "attrs"))
                or isinstance(source_modifiers.get(name), dict)
                or isinstance(modifier_patches.get(name), dict)
            ):
                visibility_constrained_fields.add(name)
        for descriptor in meta_fields:
            if not isinstance(descriptor, dict):
                continue
            name = str(descriptor.get("name") or descriptor.get("field") or descriptor.get("fieldCode") or "").strip()
            if name and any(
                key in descriptor
                for key in ("visible", "invisible", "column_invisible", "modifiers", "attrs")
            ):
                visibility_constrained_fields.add(name)
        for descriptor in [*raw_columns, *tree_schema_rows]:
            if not isinstance(descriptor, dict):
                continue
            name = str(descriptor.get("name") or descriptor.get("field") or "").strip()
            if name and any(
                key in descriptor
                for key in ("visible", "invisible", "column_invisible", "modifiers", "attrs")
            ):
                visibility_constrained_fields.add(name)
        source_contract["_canonical_list_visible_status_fields"] = [
            name
            for name in columns
            if canonical_column_visibility.get(name) is True and name not in visibility_constrained_fields
        ]
        source_contract["_native_optional_list_fields"] = [
            name for name in columns
            if name in native_default_hidden
            and name not in policy_default_hidden
            and direct_orchestration_visibility.get(name) is not False
        ]
        profile.update({
            "source": "ui.contract.v2.legacy_55_legacy_visible_projection" if legacy_override else "ui.contract.v2.business_operation_projection",
            "columns": columns,
            "fact_columns": columns,
            "hidden_columns": [
                name
                for name in columns
                if canonical_column_visibility.get(name) is False
            ],
            "column_labels": labels,
            "show_row_number": False if legacy_override else profile.get("show_row_number", True),
            "row_primary": row_primary,
            "primary_field": row_primary,
            "row_secondary": row_secondary,
            "status_field": derived_status_field,
            "cross_device_critical_columns": [
                name for name in policy_cross_device_critical if name in columns
            ],
            "preference_policy": {
                "scope": "ui_only",
                "allow_visibility": True,
                "allow_order": True,
                "allow_width": True,
                "locked_columns": [],
                **(profile.get("preference_policy") if isinstance(profile.get("preference_policy"), dict) else {}),
                "must_request_columns": columns,
            },
            "selection_policy": {
                "enabled": True,
                "mode": "multiple",
                "scope": "current_page",
                "requires_batch_action": False,
                "action_source": "batch_policy.available_actions",
            },
        })
        if direct_orchestration_columns:
            profile["column_policy"] = {
                "mode": "strict",
                "reason": "business_list_config_contract_authoritative",
                "owner_layer": "ui.business.config.contract.view_orchestration",
            }
        source_contract["list_profile"] = profile

        if tree:
            schema_rows = tree.get("columns_schema") if isinstance(tree.get("columns_schema"), list) else []
            schema_by_name = {
                str(row.get("name") or "").strip(): dict(row)
                for row in schema_rows
                if isinstance(row, dict) and str(row.get("name") or "").strip()
            }
            tree["columns"] = columns
            tree["columns_schema"] = [
                {
                    **schema_by_name.get(name, {}),
                    "name": name,
                    "label": labels.get(name) or label_for(name),
                    "string": labels.get(name) or label_for(name),
                    "type": schema_by_name.get(name, {}).get("type") or type_for(name) or "char",
                    "widget": schema_by_name.get(name, {}).get("widget") or type_for(name) or "char",
                    **(
                        {"cell_role": policy_cell_roles[name]}
                        if name in policy_cell_roles
                        else {}
                    ),
                    "optional": "show" if canonical_column_visibility.get(name, True) else "hide",
                }
                for name in columns
            ]
            if "tree" in views:
                views["tree"] = tree
            elif "list" in views:
                views["list"] = tree
            source_contract["views"] = views

    def _source_action_id(self, source_contract: dict[str, Any]) -> int:
        for raw in (
            source_contract.get("action_id"),
            source_contract.get("actionId"),
            (source_contract.get("head") or {}).get("action_id") if isinstance(source_contract.get("head"), dict) else None,
            (source_contract.get("head") or {}).get("actionId") if isinstance(source_contract.get("head"), dict) else None,
            (source_contract.get("source_meta") or {}).get("action_id") if isinstance(source_contract.get("source_meta"), dict) else None,
        ):
            try:
                action_id = int(raw or 0)
            except Exception:
                action_id = 0
            if action_id > 0:
                return action_id
        return 0

    def _source_model_name(self, source_contract: dict[str, Any]) -> str:
        for raw in (
            source_contract.get("model"),
            source_contract.get("res_model"),
            (source_contract.get("head") or {}).get("model") if isinstance(source_contract.get("head"), dict) else None,
            (source_contract.get("head") or {}).get("res_model") if isinstance(source_contract.get("head"), dict) else None,
            (source_contract.get("source_meta") or {}).get("model") if isinstance(source_contract.get("source_meta"), dict) else None,
            (source_contract.get("source_meta") or {}).get("res_model") if isinstance(source_contract.get("source_meta"), dict) else None,
        ):
            model_name = str(raw or "").strip()
            if model_name:
                return model_name
        action_id = self._source_action_id(source_contract)
        if action_id > 0 and "ir.actions.act_window" in self.env:
            try:
                action = self.env["ir.actions.act_window"].sudo().browse(action_id).exists()
                return str(getattr(action, "res_model", "") or "").strip()
            except Exception:
                _logger.debug("ui.contract.v2 source model lookup skipped", exc_info=True)
        return ""

    def _inject_collaboration_contract(self, source_contract: dict[str, Any], *, model: str, view_type: str) -> None:
        try:
            has_model = bool(model and model in self.env)
        except Exception:
            return
        if not has_model:
            return
        kanban = (source_contract.get("views") or {}).get("kanban") or {}
        activity_card = view_type == "kanban" and any(
            row.get("widget") == "kanban_activity"
            for row in (kanban.get("kanban") or kanban).get("columns_schema") or []
            if isinstance(row, dict)
        )
        if view_type != "form" and not activity_card:
            return
        try:
            model_obj = self.env[model]
            if getattr(model_obj, "_transient", False):
                return
            model_fields = getattr(model_obj, "_fields", {}) or {}
        except Exception:
            _logger.debug("ui.contract.v2 collaboration injection skipped: model inspect failed", exc_info=True)
            return

        collaboration = source_contract.get("collaboration") if isinstance(source_contract.get("collaboration"), dict) else {}
        chatter = collaboration.get("chatter") if isinstance(collaboration.get("chatter"), dict) else {}
        attachments = collaboration.get("attachments") if isinstance(collaboration.get("attachments"), dict) else {}
        followers = collaboration.get("followers") if isinstance(collaboration.get("followers"), dict) else {}
        upload_policy = resolve_file_upload_policy(self.env, model)
        upload_allowed = upload_policy["enabled"] is True
        download_allowed = model in _allowed_models_from_hook(self.env, "smart_core_file_download_allowed_models")
        chatter_fields = [
            field_name
            for field_name in ("message_follower_ids", "activity_ids", "message_ids", "website_message_ids")
            if field_name in model_fields
        ]
        message_capable = "message_ids" in model_fields or hasattr(model_obj, "message_post")
        activity_capable = "activity_ids" in model_fields
        follower_capable = "message_follower_ids" in model_fields
        chatter_enabled = bool(chatter.get("enabled") or message_capable or activity_capable)
        attachment_enabled = bool(attachments.get("enabled") or upload_allowed or download_allowed)
        if not chatter_enabled and not attachment_enabled:
            return

        if chatter_enabled:
            collaboration["user_search_intent"] = "collaboration.users.search"
            chatter = {
                **chatter,
                "enabled": True,
                "label": chatter.get("label") or "协作日志",
                "fields": chatter.get("fields") if isinstance(chatter.get("fields"), list) else chatter_fields,
                "features": chatter.get("features") if isinstance(chatter.get("features"), dict) else {
                    "message": bool(message_capable),
                    "note": bool(message_capable),
                    "activity": bool(activity_capable),
                    "follower": bool(follower_capable),
                },
                "actions": chatter.get("actions") if isinstance(chatter.get("actions"), list) else _standard_chatter_actions(
                    message_capable=bool(message_capable),
                    activity_capable=bool(activity_capable),
                ),
            }
            collaboration["chatter"] = deepcopy(chatter)
        if follower_capable:
            collaboration["followers"] = {
                **followers,
                "enabled": True,
                "label": followers.get("label") or "关注者",
                "list_intent": "chatter.followers.list",
                "update_intent": "chatter.followers.update",
                "actions": {
                    "follow": {"label": "关注", "enabled": True},
                    "unfollow": {"label": "取消关注", "enabled": True},
                },
            }
        if attachment_enabled:
            download_contract = attachments.get("download") if isinstance(attachments.get("download"), dict) else {}
            attachments = {
                **attachments,
                "enabled": True,
                "label": attachments.get("label") or "附件",
                "upload": deepcopy(upload_policy),
                "download": {
                    "intent": "file.download",
                    "enabled": bool(download_allowed),
                },
                "ui_labels": attachments.get("ui_labels") if isinstance(attachments.get("ui_labels"), dict) else {
                    "label": "附件",
                    "upload": "上传附件",
                    "uploading": "上传中...",
                    "download": "下载",
                    "upload_failed": "附件上传失败",
                    "download_failed": "附件下载失败",
                    "size_exceeded": "文件过大",
                    "type_not_allowed": "文件类型不允许",
                },
            }
            attachments["download"].update(download_contract)
            attachments["download"]["enabled"] = bool(download_allowed)
            collaboration["attachments"] = deepcopy(attachments)
        collaboration["timeline"] = {
            "enabled": True,
            "intent": "chatter.timeline",
            "include_audit": True,
            "page_size": 40,
            "scopes": self._collaboration_timeline_scopes(
                attachment_enabled=attachment_enabled,
            ),
            "default_scope": "activity",
        }
        collaboration["events"] = {
            "enabled": True,
            "mode": "poll",
            "intent": "chatter.events.poll",
            "interval_ms": 15000,
            "initial_cursor": 0,
            "pause_when_hidden": True,
            "signal_kind": "timeline_refresh",
        }
        collaboration["sourceAuthority"] = {
            "kind": "ui_contract_v2_collaboration_projection",
            "authorities": ["mail.thread", "mail.followers", "mail.activity", "ir.attachment", "ir.rule", "bus.bus", "extension_hook"],
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": True,
            "runtime_carrier": "ui.contract.v2.collaboration",
        }
        source_contract["collaboration"] = collaboration

    @staticmethod
    def _collaboration_timeline_scopes(*, attachment_enabled: bool) -> list[str]:
        """Publish only collaboration scopes backed by their contracts."""
        scopes = ["activity", "todo"]
        if attachment_enabled:
            scopes.append("attachments")
        scopes.append("audit")
        return scopes

    def _inject_standard_submit_header_button(self, source_contract: dict[str, Any], *, model: str, view_type: str, render_profile: str = "", record_id: Any = None) -> None:
        try:
            has_model = bool(model and model in self.env)
        except Exception:
            return
        if view_type != "form" or not has_model:
            return
        profile = str(render_profile or source_contract.get("render_profile") or "").strip().lower()
        if profile in {"read", "view"}:
            profile = "readonly"
        record_id_int, _record_id_error = parse_positive_int(record_id, allow_empty=True)
        if profile == "create" and not record_id_int:
            return
        try:
            model_obj = self.env[model]
            if getattr(model_obj, "_transient", False):
                return
        except Exception:
            _logger.debug("ui.contract.v2 submit header injection skipped: model inspect failed", exc_info=True)
            return
        method = next(
            (
                name
                for name in ("action_submit", "action_submit_progress", "action_confirm", "button_confirm")
                if hasattr(model_obj, name)
            ),
            "",
        )
        if not method:
            return
        header_buttons = source_contract.get("header_buttons") if isinstance(source_contract.get("header_buttons"), list) else []
        for button in header_buttons:
            if not isinstance(button, dict):
                continue
            payload = button.get("payload") if isinstance(button.get("payload"), dict) else {}
            existing_method = str(button.get("name") or payload.get("method") or "").strip()
            if existing_method == method:
                source_contract["header_buttons"] = header_buttons
                return
        header_buttons.append({
            "name": method,
            "label": "提交",
            "kind": "object",
            "level": "header",
            "selection": "none",
            "visible_profiles": ["edit", "readonly"],
            "intent": "execute",
            "action_safety": {
                "classification": "danger",
                "requires_confirm": False,
                "confirm_message": "确认提交？",
                "reason_code": REASON_STANDARD_SUBMIT_ACTION,
            },
            "payload": {
                "method": method,
                "type": "object",
                "url": "",
                "confirm": "",
                "groups_xmlids": [],
            },
            "source_authority": {
                "kind": "ui_contract_v2_standard_submit_projection",
                "authorities": ["odoo.model.method", "ir.model"],
                "projection_only": True,
                "rebuildable": True,
                "no_business_fact_authority": True,
                "runtime_carrier": "ui.contract.v2.standard_submit",
            },
        })
        source_contract["header_buttons"] = header_buttons

    def _hydrate_record_snapshot(
        self,
        *,
        model: str,
        record_id: Any,
        source_contract: dict[str, Any],
        current_record: dict[str, Any],
        view_type: str,
    ) -> tuple[dict[str, Any], Any | None]:
        if view_type != "form" or not model:
            return (dict(current_record or {}) if isinstance(current_record, dict) else {}, None)
        record_id_int, _record_id_error = parse_positive_int(record_id, allow_empty=True)
        record_id_int = int(record_id_int or 0)
        if record_id_int <= 0:
            merged = dict(current_record or {}) if isinstance(current_record, dict) else {}
            if (
                view_type == "form"
                and str(source_contract.get("render_profile") or "").strip().lower() == "create"
            ):
                self._hydrate_virtual_create_snapshot(model, source_contract, merged)
            return merged, None
        model_fields = getattr(self.env[model], "_fields", {}) if model in self.env else {}
        field_names = collect_initial_record_snapshot_fields(source_contract, model_fields)
        if not field_names:
            return (dict(current_record or {}) if isinstance(current_record, dict) else {}, None)
        merged = deepcopy(current_record) if isinstance(current_record, dict) else {}
        record = None
        try:
            record = self.env[model].browse(record_id_int).exists()
            if not record:
                return merged, None
            rows = record.read(field_names)
            if rows and isinstance(rows[0], dict):
                merged.update(rows[0])
                self._hydrate_attachment_display_values(record, field_names, merged)
        except Exception:
            _logger.debug("ui.contract.v2 bulk record hydration skipped; falling back to per-field read", exc_info=True)
            try:
                record = self.env[model].browse(record_id_int).exists()
            except Exception:
                record = None
            if record:
                for name in field_names:
                    try:
                        rows = record.read([name])
                        if rows and isinstance(rows[0], dict) and name in rows[0]:
                            merged[name] = rows[0].get(name)
                            self._hydrate_attachment_display_values(record, [name], merged)
                    except Exception:
                        _logger.debug("ui.contract.v2 field hydration skipped: %s.%s", model, name, exc_info=True)
        return merged, record

    def _hydrate_virtual_create_snapshot(
        self,
        model: str,
        source_contract: dict[str, Any],
        values: dict[str, Any],
    ) -> None:
        """Expose the native new-record defaults needed by the assembled form.

        Odoo's ``default_get`` reports explicit defaults only. A new form also
        depends on values resolved by the model's default/compute/related
        machinery (for example company, currency and journal). Resolve the
        bounded initial field set on an in-memory record under the current
        authorized context and publish only readable, JSON-safe values that
        were not already supplied by the source contract.
        """
        if not model or model not in self.env:
            return
        try:
            model_obj = self.env[model]
            model_fields = getattr(model_obj, "_fields", {}) or {}
            field_names = collect_initial_record_snapshot_fields(source_contract, model_fields)
            if not field_names:
                return
            context = source_contract.get("context")
            context = context if isinstance(context, dict) else {}
            model_with_context = model_obj.with_context(**context)
            allowed_types = {
                "many2one", "char", "text", "selection", "boolean",
                "integer", "float", "monetary", "date", "datetime",
            }
            seed: dict[str, Any] = {}
            for name, raw in values.items():
                field = model_fields.get(name)
                if not field or field.type not in allowed_types:
                    continue
                if field.type == "many2one":
                    if isinstance(raw, (list, tuple)) and raw and isinstance(raw[0], int) and not isinstance(raw[0], bool):
                        seed[name] = raw[0]
                    elif isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                        seed[name] = raw
                    continue
                seed[name] = raw
            draft = model_with_context.new(seed)
        except Exception:
            _logger.debug("ui.contract.v2 virtual create snapshot skipped", exc_info=True)
            return
        for name in field_names:
            if name in {"id", "display_name"} or name in values:
                continue
            field = model_fields.get(name)
            if not field or field.type not in allowed_types:
                continue
            try:
                model_with_context.check_field_access_rights("read", [name])
                raw = draft[name]
            except Exception:
                continue
            if field.type == "many2one":
                record = raw.exists() if raw else False
                if not record:
                    continue
                record_id = record.id
                if not isinstance(record_id, int):
                    record_id = getattr(getattr(record, "_origin", None), "id", None)
                if isinstance(record_id, int) and not isinstance(record_id, bool) and record_id > 0:
                    values[name] = record_id
            elif field.type in {"date", "datetime"}:
                if raw in (None, False):
                    continue
                if hasattr(raw, "isoformat"):
                    values[name] = (
                        raw.isoformat(sep=" ")
                        if field.type == "datetime"
                        else raw.isoformat()
                    )
                else:
                    values[name] = str(raw)
            elif field.type == "boolean":
                values[name] = bool(raw)
            elif field.type in {"float", "monetary"}:
                if raw in (None, False) or isinstance(raw, bool):
                    continue
                try:
                    values[name] = float(raw)
                except (TypeError, ValueError):
                    continue
            elif field.type == "integer":
                if raw in (None, False) or isinstance(raw, bool):
                    continue
                try:
                    values[name] = int(raw)
                except (TypeError, ValueError):
                    continue
            elif raw not in (None, False, "", []):
                values[name] = raw

    def _hydrate_attachment_display_values(self, record, field_names: list[str], values: dict[str, Any]) -> None:
        for name in field_names:
            field = record._fields.get(name)
            if not field or field.type != "many2many" or field.comodel_name != "ir.attachment":
                continue
            raw_value = values.get(name)
            if not isinstance(raw_value, list):
                continue
            attachment_ids = [int(item) for item in raw_value if isinstance(item, int) or str(item).isdigit()]
            if not attachment_ids:
                continue
            attachments = self.env["ir.attachment"].sudo().browse(attachment_ids).exists()
            display_values = []
            for attachment in attachments:
                label = str(attachment.name or attachment.display_name or attachment.id)
                url = attachment.url or f"/web/content/{attachment.id}?download=true"
                label = f"{label} | {url}"
                display_values.append(label)
            values[name] = display_values

    def _inject_native_group_layout_columns(self, source_contract: dict[str, Any], *, view_type: str) -> None:
        if view_type != "form" or not isinstance(source_contract, dict):
            return
        views = source_contract.get("views") if isinstance(source_contract.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        layout = form.get("layout") if isinstance(form.get("layout"), list) else []
        if not layout:
            return
        meta = form.get("meta") if isinstance(form.get("meta"), dict) else {}
        projection = meta.get("projection_identity") if isinstance(meta.get("projection_identity"), dict) else {}
        trace = form.get("source_trace") if isinstance(form.get("source_trace"), dict) else {}
        orchestration = trace.get("view_orchestration") if isinstance(trace.get("view_orchestration"), dict) else {}
        raw_view_id = projection.get("source_view_id") or projection.get("view_id") or orchestration.get("view_id")
        try:
            view_id = int(raw_view_id or 0)
        except (TypeError, ValueError):
            view_id = 0
        if not view_id:
            return
        view = self.env["ir.ui.view"].sudo().browse(view_id).exists()
        if not view:
            return
        arch = str(view.arch_db or "")
        if not arch:
            return
        try:
            root = etree.fromstring(arch.encode("utf-8"))
        except Exception:
            _logger.debug("ui.contract.v2 native group column extraction skipped: invalid arch", exc_info=True)
            return

        def normalize_columns(value: Any) -> int | None:
            try:
                columns = int(value)
            except (TypeError, ValueError):
                return None
            return columns if columns > 0 else None

        def field_names(el: etree._Element) -> list[str]:
            names: list[str] = []
            for field in el.xpath(".//field[@name]"):
                name = str(field.get("name") or "").strip()
                if name and name not in names:
                    names.append(name)
            return names

        group_rows: list[dict[str, Any]] = []
        for group in root.xpath(".//group[@col]"):
            columns = normalize_columns(group.get("col"))
            if not columns:
                continue
            group_rows.append({
                "label": str(group.get("string") or group.get("name") or "").strip(),
                "fields": field_names(group),
                "cols": columns,
            })
        if not group_rows:
            return

        def dominant_group_columns() -> int | None:
            counts: dict[int, int] = {}
            for row in group_rows:
                columns = normalize_columns(row.get("cols"))
                if columns:
                    counts[columns] = counts.get(columns, 0) + 1
            if not counts:
                return None
            return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

        def node_fields(node: dict[str, Any]) -> list[str]:
            names: list[str] = []

            def collect(value: Any) -> None:
                if isinstance(value, list):
                    for item in value:
                        collect(item)
                    return
                if not isinstance(value, dict):
                    return
                if str(value.get("type") or value.get("kind") or "").strip().lower() == "field":
                    name = str(value.get("name") or value.get("field") or "").strip()
                    if name and name not in names:
                        names.append(name)
                for key in ("children", "pages", "tabs", "nodes", "items", "groups", "fields"):
                    collect(value.get(key))

            collect(node.get("children"))
            return names

        def apply_columns(node: dict[str, Any]) -> None:
            node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
            if node_type == "group" and not normalize_columns(node.get("cols")):
                label = str(node.get("string") or node.get("label") or node.get("title") or "").strip()
                fields = node_fields(node)
                match = next((row for row in group_rows if row.get("label") and row.get("label") == label), None)
                if not match and fields:
                    field_set = set(fields)
                    match = next((row for row in group_rows if row.get("fields") and set(row.get("fields") or []) == field_set), None)
                columns = match.get("cols") if match else dominant_group_columns()
                if columns:
                    node["cols"] = columns
                    node["columns"] = columns
                    attrs = node.get("attributes") if isinstance(node.get("attributes"), dict) else {}
                    attrs["col"] = str(columns)
                    node["attributes"] = attrs
            for key in ("children", "pages", "tabs", "nodes", "items"):
                child_rows = node.get(key)
                if isinstance(child_rows, list):
                    for child in child_rows:
                        if isinstance(child, dict):
                            apply_columns(child)

        for row in layout:
            if isinstance(row, dict):
                apply_columns(row)

    def _handle_scene_contract(
        self, params: dict[str, Any], *, client_type: str, delivery_profile: str, bound_menu_id: int = 0,
    ):
        scene_key = str(params.get("scene_key") or params.get("sceneKey") or "").strip()
        if not scene_key:
            return self._err(400, "missing scene_key for scene_contract")
        _limit_params, limit_error = self._trim_limit_params(params)
        if limit_error:
            return self._err(400, f"{limit_error} 无效")
        entry_timings: dict[str, float] = {}
        declaration = self._scene_declaration(scene_key, entry_timings)
        if not declaration:
            denied = self._err(403, "当前发布范围未授权该场景")
            denied.error.update(reason_code=REASON_SCENE_TARGET_NOT_AUTHORIZED)
            return denied
        route_error = declaration.get("_route_error")
        if route_error:
            unavailable = route_error == "SCENE_PUBLICATION_UNAVAILABLE"
            failure = self._err(503 if unavailable else 409, "场景发布信息暂不可用" if unavailable
                                else "SCENE_NATIVE_TARGET_INVALID: 场景存在多个发布目标")
            failure.error.update(reason_code=route_error)
            return failure
        declaration_ready_at = time.monotonic()
        native_params, target_error = self._resolve_scene_native_request(
            declaration,
            params,
        )
        if target_error is not None:
            return target_error
        if bound_menu_id:
            if native_params["menu_id"] != bound_menu_id:
                denied = self._err(403, "请求菜单与场景入口不一致")
                denied.error.update(reason_code=REASON_SCENE_TARGET_NOT_AUTHORIZED)
                return denied
            if str(params.get("op") or params.get("subject") or "").strip().lower() == "model":
                native_params.update(op="model", subject="model")
        # Re-entry consumes a normalized native request. The original wrapper
        # still contains the caller's scene_contract params; if retained,
        # params_from_payload() merges those stale values back over the native
        # ids and source_type.
        native_params.pop("intent", None)
        native_params.pop("params", None)
        native_params["client_type"] = client_type
        native_params["delivery_profile"] = delivery_profile
        native_params["source_type"] = "ui.contract"
        native_params.pop("sourceType", None)
        if native_params.get("create_initialization"):
            from .create_initialization import (
                create_initialization_scene_allowed,
                verified_create_relation_defaults,
            )

            if not create_initialization_scene_allowed(scene_key):
                return self._err(403, "当前场景未启用创建表单初始化")
            context = _merge_route_default_context(
                native_params.get("context"),
                native_params.get("context_raw") or native_params.get("contextRaw"),
            )
            model = self.env[native_params["model"]]
            defaults = verified_create_relation_defaults(model, context, model._fields)
            native_params["context"] = {
                key: value for key, value in context.items() if not key.startswith("default_")
            } | defaults
            native_params.pop("context_raw", None)
            native_params.pop("contextRaw", None)
        binding_ready_at = time.monotonic()
        result = self._handle_contract(native_params, scene_native_request=True)
        if result.ok and result.code != 304:
            entry_timings["native_target_binding"] = round((binding_ready_at - declaration_ready_at) * 1000, 3)
            result.meta["scene_entry_timing_ms"] = entry_timings
        return result

    def _resolve_scene_native_request(
        self,
        declaration: dict[str, Any],
        params: dict[str, Any],
    ):
        return _authority.resolve_scene_native_request(
            self.env,
            declaration,
            params,
            self._err,
        )

    def _params(self, payload: Optional[Dict[str, Any]]) -> dict[str, Any]:
        return _adapters.params_from_payload(payload, self.params)

    def _headers(self) -> dict[str, Any]:
        return _adapters.headers_from_request(self.request, _logger)

    def _client_contract_etag(self) -> str:
        for key, value in self._headers().items():
            if str(key or "").strip().lower() != "if-none-match":
                continue
            etag = str(value or "").strip()
            if len(etag) >= 2 and etag.startswith('"') and etag.endswith('"'):
                etag = etag[1:-1]
            return etag
        return ""

    def _trim_limit_params(self, params: dict[str, Any]) -> tuple[dict[str, Optional[int]], Optional[str]]:
        return _adapters.trim_limit_params(params)

    def _ui_contract_params(self, params: dict[str, Any]) -> dict[str, Any]:
        return _adapters.ui_contract_params(params)

    @staticmethod
    def _uses_native_form_source(ui_params: dict[str, Any]) -> bool:
        view_type = str(ui_params.get("view_type") or ui_params.get("viewType") or "").strip().lower()
        if view_type == "list":
            view_type = "tree"
        if view_type == "form":
            return True
        render_profile = str(
            ui_params.get("render_profile") or ui_params.get("renderProfile") or ""
        ).strip().lower()
        record_id = (
            ui_params.get("record_id")
            or ui_params.get("recordId")
            or ui_params.get("res_id")
            or ui_params.get("resId")
        )
        return not view_type and bool(record_id or render_profile in {"create", "edit", "readonly"})

    def _native_action_defaults_to_form(self, ui_params: dict[str, Any]) -> bool:
        raw_action_id = ui_params.get("action_id") or ui_params.get("actionId")
        try:
            action_id = int(raw_action_id or 0)
        except (TypeError, ValueError):
            action_id = 0
        if action_id <= 0:
            return False
        try:
            action_model = self.env["ir.actions.act_window"]
        except (KeyError, TypeError, AttributeError):
            return False
        action = action_model.sudo().browse(action_id)
        if not action.exists():
            return False
        first_view_type = str(
            getattr(action, "view_mode", "") or ""
        ).split(",", 1)[0].strip().lower()
        return first_view_type == "form"

    def _project_native_form_view(self, model: str, *, action_id: int, view_id: int):
        carrier = getattr(self, "_request_carrier", None)
        key = (model, action_id, view_id)
        cached = getattr(self, "_native_form_view_projection", None)
        # Both form structure consumers only read the native tree. Each still
        # applies its own field labels and policy to the emitted structure.
        if carrier is not None and cached and cached[0] is carrier and cached[1] is self.env and cached[2] == key:
            return cached[3]
        projection = project_native_view(self.env, model, action_id=action_id, view_id=view_id,
                                         view_type="form", carrier=carrier)
        if carrier is not None:
            self._native_form_view_projection = (carrier, self.env, key, projection)
        return projection

    def _enrich_native_form_composition(
        self,
        ui_data: dict[str, Any],
        su_env,
        *,
        action_id: int = 0,
    ) -> None:
        if not isinstance(ui_data, dict):
            return
        model = str(ui_data.get("model") or "").strip()
        if not model:
            return
        view_ids = ui_data.get("view_ids_by_type") if isinstance(ui_data.get("view_ids_by_type"), dict) else {}
        try:
            view_id = int(ui_data.get("view_id") or view_ids.get("form") or 0)
        except (TypeError, ValueError):
            view_id = 0
        fields = ui_data.get("fields") if isinstance(ui_data.get("fields"), dict) else {}
        if not fields:
            return
        try:
            configs = su_env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                model, view_type="form", action_id=action_id, view_id=view_id,
            )
        except Exception:
            _logger.debug("native form composition enrichment skipped (config lookup) model=%s", model, exc_info=True)
            return
        if not configs:
            return
        source_contract = {
            "views": {
                "form": (ui_data.get("views") or {}).get("form")
                if isinstance(ui_data.get("views"), dict)
                else {}
            },
            "governance": ui_data.get("governance") if isinstance(ui_data.get("governance"), dict) else {},
            "source_trace": ui_data.get("source_trace") if isinstance(ui_data.get("source_trace"), dict) else {},
        }
        try:
            governance = resolve_form_structure_governance(source_contract, configs, view_type="form")
        except Exception:
            _logger.debug("native form composition enrichment skipped (governance) model=%s", model, exc_info=True)
            return
        if not isinstance(governance, dict) or not governance:
            return
        if _projection.has_selected_form_structure_authority(governance):
            return

        def field_type(name):
            row = fields.get(name)
            if isinstance(row, dict):
                return str(row.get("type") or row.get("ttype") or "").strip()
            return ""

        def field_label(name):
            row = fields.get(name)
            if isinstance(row, dict):
                return str(row.get("string") or row.get("label") or name).strip()
            return str(name or "").strip()

        common_fields = [name for name in fields.keys() if isinstance(name, str) and name.strip()]
        form_view_spec = (ui_data.get("views") or {}).get("form") if isinstance(ui_data.get("views"), dict) else {}
        raw_view_fields = []
        for row in (form_view_spec.get("fields") if isinstance(form_view_spec.get("fields"), list) else []):
            if isinstance(row, dict):
                name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            else:
                name = str(row or "").strip()
            if name and name not in TECHNICAL_FIELD_CODES and name not in raw_view_fields:
                raw_view_fields.append(name)

        def collect_layout_field_names(nodes: Any) -> list[str]:
            collected: list[str] = []
            for node in nodes if isinstance(nodes, list) else []:
                if not isinstance(node, dict):
                    continue
                name = str(node.get("name") or node.get("field") or node.get("field_name") or "").strip()
                if name and name not in TECHNICAL_FIELD_CODES and name not in collected:
                    collected.append(name)
                for child_key in ("children", "fields", "widgetList"):
                    collected.extend(collect_layout_field_names(node.get(child_key)))
            return collected

        raw_layout_fields = collect_layout_field_names(form_view_spec.get("layout"))
        common_fields = list(dict.fromkeys(common_fields + raw_view_fields + raw_layout_fields))
        profile = {
            "common_fields": common_fields,
            "detail_fields": [],
            "amount_fields": [],
            "date_fields": [],
            "status_field": "",
            "note_field": "",
            "attachment_field": "",
            "field_labels": {name: field_label(name) for name in common_fields},
        }
        navigation_title = str(ui_data.get("title") or "").strip()
        identity_fields = [str(name).strip() for name in (governance.get("identity_fields") if isinstance(governance.get("identity_fields"), list) else []) if str(name).strip()]
        try:
            native_view = self._project_native_form_view(model, action_id=action_id, view_id=view_id)
            form_structure = build_native_form_structure_contract(
                native_view,
                model=model,
                identity_fields=identity_fields,
                field_labels=profile["field_labels"],
                navigation_title=navigation_title,
            )
            form_structure["surfaces"] = self._form_structure_surfaces(model=model)
            _shadow.record_native_success(model, action_id, view_id, "native_form_slots")
        except Exception as native_exc:
            _logger.warning("native form structure build failed; falling back to minimal structure model=%s", model, exc_info=True)
            _shadow.record_native_failure(model, action_id, view_id, type(native_exc).__name__)
            form_structure = _form_structure.build_form_structure_contract(
                self,
                model=model,
                profile=profile,
                field_type=field_type,
                unique=lambda items: list(dict.fromkeys(items)),
                field_label=field_label,
                governance=governance,
                navigation_title=navigation_title,
            )
            if isinstance(form_structure, dict) and any(
                str(item.get("slot")) == "primary_facts"
                for item in (form_structure.get("slots") or [])
                if isinstance(item, dict)
            ):
                _shadow.record_default_fallback(model, action_id, view_id)
        ui_data["form_structure_contract"] = form_structure
        ownership = form_structure.get("fieldOwnership")
        if isinstance(ownership, dict):
            ui_data["field_ownership"] = ownership

    @staticmethod
    def _dispatch_native_surface_source(
        env,
        su_env,
        ui_params: dict[str, Any],
        *,
        carrier: Any | None = None,
        requested_form_only: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        direct_params = dict(ui_params)
        op = str(direct_params.pop("op", "") or direct_params.get("subject") or "").strip().lower()
        if op == "model":
            direct_params["subject"] = "model"
        elif op in {"action", "action_open", "menu"}:
            direct_params["subject"] = "action"
        else:
            raise ValueError("native surface projection requires model, action, or menu authority")
        requested_view_type = str(
            ui_params.get("view_type")
            or ui_params.get("viewType")
            or ""
        ).strip().lower()
        if requested_view_type == "list":
            requested_view_type = "tree"
        if requested_view_type:
            direct_params["view_type"] = requested_view_type
            direct_params["view_types"] = [requested_view_type]
        if carrier is not None:
            direct_params["_request_carrier"] = carrier
        if requested_form_only and requested_view_type != "form":
            raise ValueError("create source requires an explicit form view")
        dispatcher = ActionDispatcher(env, su_env, requested_form_only=requested_form_only)
        result = dispatcher.dispatch(direct_params)
        if not isinstance(result, tuple) or len(result) != 2:
            raise ValueError("native surface projection returned an invalid source payload")
        data, versions = result
        if not isinstance(data, dict):
            raise ValueError("native surface projection data must be an object")
        model = str(data.get("model") or direct_params.get("model") or "").strip()
        fields = data.get("fields")
        views = data.get("views")
        resolved_view_type = str(
            data.get("view_type")
            or requested_view_type
            or ""
        ).strip().lower()
        if resolved_view_type == "list":
            resolved_view_type = "tree"
        if not resolved_view_type:
            head = data.get("head") if isinstance(data.get("head"), dict) else {}
            resolved_view_type = str(head.get("view_type") or "").split(",")[0].strip().lower()
            if resolved_view_type == "list":
                resolved_view_type = "tree"
        if not resolved_view_type:
            view_ids = data.get("view_ids_by_type") if isinstance(data.get("view_ids_by_type"), dict) else {}
            resolved_view_type = next(
                (
                    "tree" if key in {"tree", "list"} else str(key)
                    for key in ("tree", "list", "kanban", "form")
                    if view_ids.get(key)
                ),
                "",
            )
        view_payload = (
            (views.get("tree") or views.get("list"))
            if resolved_view_type in {"tree", "list"}
            else views.get(resolved_view_type)
            if isinstance(views, dict)
            else None
        )
        if not model:
            raise ValueError("native surface projection requires a model authority")
        if not isinstance(fields, dict):
            raise ValueError("native surface projection requires field descriptors")
        if not isinstance(view_payload, dict):
            raise ValueError("native surface projection requires a resolved native view")
        if resolved_view_type == "form" and (
            not isinstance(view_payload, dict)
            or not isinstance(view_payload.get("layout"), list)
            or not view_payload.get("layout")
        ):
            raise ValueError("native form projection requires a resolved native form layout")
        data["model"] = model
        data["view_type"] = resolved_view_type
        view_field_requirements = (
            (data.get("view_field_requirements") or {}).get(resolved_view_type)
            if isinstance(data.get("view_field_requirements"), dict)
            else {}
        )
        data["field_requirements"] = deepcopy(
            view_field_requirements if isinstance(view_field_requirements, dict) else {}
        )
        model_fields = {}
        try:
            model_fields = getattr(env[model], "_fields", {})
        except Exception:
            model_fields = {}
        if isinstance(model_fields, dict) and model_fields:
            interaction_dependencies = [
                name
                for name, field in model_fields.items()
                if str(getattr(field, "sc_ui_usage", "") or "").strip().lower()
                == "interaction"
            ]
        else:
            interaction_dependencies = [
                name
                for name, descriptor in fields.items()
                if isinstance(descriptor, dict)
                and str(descriptor.get("sc_ui_usage") or "").strip().lower()
                == "interaction"
            ]
        data["record_snapshot_dependency_fields"] = sorted(interaction_dependencies)
        # Preserve the action's resolved form view identity through the native
        # source carrier.  Form orchestration contracts are scoped by
        # action/view; dropping this identity makes a correctly scoped task
        # contract look like an ungoverned native form.
        resolved_view_id = 0
        try:
            resolved_view_ids = data.get("view_ids_by_type") if isinstance(data.get("view_ids_by_type"), dict) else {}
            resolved_view_id = int(
                data.get("view_id")
                or resolved_view_ids.get("form")
                or direct_params.get("view_id")
                or 0
            )
        except (TypeError, ValueError):
            resolved_view_id = 0
        if not resolved_view_id:
            action_id = int(direct_params.get("action_id") or 0)
            if action_id and "ir.actions.act_window" in env:
                action = env["ir.actions.act_window"].sudo().browse(action_id)
                if action.exists():
                    resolved_view_id = int(action.view_id.id or 0)
        if resolved_view_id:
            data["view_id"] = resolved_view_id
            data["view_ids_by_type"] = {"form": resolved_view_id}
        if resolved_view_type == "form":
            data["onchange_fields"] = sorted(
                set(UiContractV2Handler._native_form_onchange_fields(view_payload["layout"])) & fields.keys()
            )
            data["nativeFormProjection"] = {
                "schemaVersion": "2.0",
                "model": model,
                "viewType": "form",
                "fieldDescriptors": deepcopy(fields),
                "fieldRequirements": deepcopy(data["field_requirements"]),
                "layout": deepcopy(view_payload["layout"]),
                "capabilities": deepcopy(
                    view_payload.get("capabilities") if isinstance(view_payload.get("capabilities"), dict) else {}
                ),
                "subviews": deepcopy(
                    view_payload.get("subviews") if isinstance(view_payload.get("subviews"), dict) else {}
                ),
                "headerButtons": deepcopy(
                    view_payload.get("header_buttons") if isinstance(view_payload.get("header_buttons"), list) else []
                ),
                "sourceAuthority": {
                    "kind": "native_form_projection",
                    "authorities": [
                        "ir.ui.view",
                        "ir.model.fields",
                        "ir.model.access",
                        "ir.rule",
                    ],
                    "projectionOnly": True,
                    "noBusinessFactAuthority": True,
                    "runtimeCarrier": "app_config_engine.page_assembler.form",
                },
            }
        version_map = versions if isinstance(versions, dict) else {}
        return data, {
            "intent": "ui.contract.v2",
            "source_type": (
                "native_form_projection"
                if resolved_view_type == "form"
                else "native_surface_projection"
            ),
            "source_kind": "app_config_page_assembler",
            "versions": deepcopy(version_map),
        }

    @staticmethod
    def _native_form_onchange_fields(nodes):
        """Read on_change from the effective native view, including computed dependencies."""
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if node.get("type") == "field":
                attributes = node.get("attributes") or {}
                if attributes.get("on_change") in ("1", 1, True) and node.get("name"):
                    yield node["name"]
                continue  # Relational children use their own form model and event scope.
            for key in ("children", "tabs", "pages"):
                yield from UiContractV2Handler._native_form_onchange_fields(node.get(key) or [])

    @staticmethod
    def _refresh_native_form_projection(source: dict[str, Any]) -> None:
        marker = source.get("nativeFormProjection")
        if not isinstance(marker, dict):
            raise ValueError("native form projection marker is missing")
        views = source.get("views") if isinstance(source.get("views"), dict) else {}
        form_view = views.get("form") if isinstance(views.get("form"), dict) else {}
        fields = source.get("fields")
        layout = form_view.get("layout")
        stat_buttons = (
            form_view.get("stat_buttons")
            if isinstance(form_view.get("stat_buttons"), list)
            else []
        )
        if not isinstance(fields, dict) or not isinstance(layout, list) or not layout:
            raise ValueError("native form projection final carrier is incomplete")
        # Native slots describe structure; resolved orchestration supplies the
        # configuration provenance. Preserve both on the final P0 carrier even
        # when no industry provider contributes a form structure override.
        structure = source.get("formStructureContract") or source.get("form_structure_contract")
        orchestration = (form_view.get("governance") or {}).get("view_orchestration") or {}
        applied = orchestration.get("business_config_contracts")
        if isinstance(structure, dict) and isinstance(applied, list):
            authority = structure.setdefault("sourceAuthority", {})
            authority.setdefault("governance_source", {})["businessConfigContracts"] = deepcopy(applied)
        marker.update({
            "model": str(source.get("model") or marker.get("model") or "").strip(),
            "viewType": "form",
            "fieldDescriptors": deepcopy(fields),
            "fieldRequirements": deepcopy(
                source.get("field_requirements")
                if isinstance(source.get("field_requirements"), dict)
                else marker.get("fieldRequirements") or {}
            ),
            "layout": deepcopy(layout),
            "capabilities": deepcopy(
                form_view.get("capabilities") if isinstance(form_view.get("capabilities"), dict) else {}
            ),
            "subviews": deepcopy(
                form_view.get("subviews") if isinstance(form_view.get("subviews"), dict) else {}
            ),
            "headerButtons": deepcopy(
                form_view.get("header_buttons") if isinstance(form_view.get("header_buttons"), list) else []
            ),
            "page": {
                "title": deepcopy(source.get("title")),
                "head": deepcopy(source.get("head") if isinstance(source.get("head"), dict) else {}),
                "formViewId": deepcopy((source.get("view_ids_by_type") or {}).get("form")),
                "actionIdentity": deepcopy(
                    source.get("action_identity")
                    if isinstance(source.get("action_identity"), dict)
                    else {}
                ),
                "actionViewSet": deepcopy(
                    source.get("action_view_set")
                    if isinstance(source.get("action_view_set"), dict)
                    else {}
                ),
                "actionEntryRefs": deepcopy(
                    source.get("action_entry_refs")
                    if isinstance(source.get("action_entry_refs"), list)
                    else []
                ),
                "recordId": deepcopy(source.get("record_id") or source.get("recordId")),
                "renderProfile": deepcopy(source.get("render_profile") or source.get("renderProfile")),
                "domain": deepcopy(source.get("domain") if isinstance(source.get("domain"), list) else []),
                "domainRaw": deepcopy(source.get("domain_raw") or source.get("domainRaw")),
                "context": deepcopy(source.get("context") if isinstance(source.get("context"), dict) else {}),
                "contextRaw": deepcopy(source.get("context_raw") or source.get("contextRaw")),
                "order": deepcopy(source.get("order")),
                "limit": deepcopy(source.get("limit")),
            },
            "record": deepcopy(source.get("record") if isinstance(source.get("record"), dict) else {}),
            "search": deepcopy(source.get("search") if isinstance(source.get("search"), dict) else {}),
            "permissions": deepcopy(
                source.get("permissions") if isinstance(source.get("permissions"), dict) else {}
            ),
            "actions": {
                "onchangeFields": deepcopy(source.get("onchange_fields") or []),
                "buttons": deepcopy(source.get("buttons") if isinstance(source.get("buttons"), list) else []),
                "statButtons": deepcopy(stat_buttons),
                "businessActions": deepcopy(
                    source.get("business_actions") if isinstance(source.get("business_actions"), list) else []
                ),
                "toolbar": deepcopy(source.get("toolbar") if isinstance(source.get("toolbar"), dict) else {}),
                "actionGroups": deepcopy(
                    source.get("action_groups") if isinstance(source.get("action_groups"), list) else []
                ),
                "actionPolicies": deepcopy(
                    source.get("action_policies") if isinstance(source.get("action_policies"), dict) else {}
                ),
                "actionSchema": deepcopy(
                    source.get("action_schema") if isinstance(source.get("action_schema"), dict) else {}
                ),
            },
            "runtime": {
                "collaboration": deepcopy(
                    source.get("collaboration") if isinstance(source.get("collaboration"), dict) else {}
                ),
                "recordIdentity": deepcopy(source.get("record_identity") or {}),
                "recordVersion": deepcopy(
                    source.get("record_version") if isinstance(source.get("record_version"), dict) else {}
                ),
                "dataSources": deepcopy(
                    source.get("data_sources") if isinstance(source.get("data_sources"), dict) else {}
                ),
                "businessOperationProfile": deepcopy(
                    source.get("business_operation_profile")
                    if isinstance(source.get("business_operation_profile"), dict)
                    else {}
                ),
                "visibleFields": deepcopy(
                    source.get("visible_fields") if isinstance(source.get("visible_fields"), list) else []
                ),
                "fieldGroups": deepcopy(
                    source.get("field_groups") if isinstance(source.get("field_groups"), list) else []
                ),
                "formStructureContract": deepcopy(
                    source.get("formStructureContract")
                    if isinstance(source.get("formStructureContract"), dict)
                    else source.get("form_structure_contract")
                    if isinstance(source.get("form_structure_contract"), dict)
                    else {}
                ),
                "intakeAutosave": deepcopy(
                    form_view.get("autosave") if isinstance(form_view.get("autosave"), dict) else {}
                ),
                "fieldSemantics": deepcopy(
                    source.get("field_semantics") if isinstance(source.get("field_semantics"), dict) else {}
                ),
                "validationRules": deepcopy(
                    source.get("validation_rules") if isinstance(source.get("validation_rules"), list) else []
                ),
                "governance": deepcopy(
                    source.get("governance") if isinstance(source.get("governance"), dict) else {}
                ),
            },
        })

    def _err(self, code: int, message: str) -> IntentExecutionResult:
        return _adapters.error_result(
            code=code,
            message=message,
            intent_type=self.INTENT_TYPE,
            version=self.VERSION,
            contract_version=CONTRACT_VERSION,
            source_authority=self.source_authority_contract(),
        )


def _safe_eval_action_value(value: Any, default: Any) -> Any:
    return _adapters.safe_eval_action_value(value, default)


def _merge_route_default_context(context: Any, context_raw: Any) -> dict[str, Any]:
    """Project create defaults and denial modifiers from a route literal into
    trusted context.

    A route (business action) may publish ``context_raw`` carrying ``default_*``
    create defaults plus operation denials such as ``create: False`` or
    ``no_create``.  Defaults and denials are safe to trust: a denial can only
    reduce the effective capability, never grant it.  A positive operation
    value is deliberately not projected because it cannot add authority that
    the model ACL already decides.
    """
    merged = dict(context) if isinstance(context, dict) else {}
    parsed = _safe_eval_action_value(context_raw, {})
    if (not isinstance(parsed, dict) or not parsed) and isinstance(context_raw, str) and context_raw.strip():
        # _safe_eval_action_value evaluates Python literal context.  A JSON
        # literal such as {"create": false} is not a Python literal and is
        # silently dropped; retry as JSON so an operation denial is never lost.
        try:
            json_parsed = json.loads(context_raw)
        except (TypeError, ValueError):
            json_parsed = None
        if isinstance(json_parsed, dict):
            parsed = json_parsed
    if not isinstance(parsed, dict):
        # A non-object route literal (for example '[]' or '1') carries no
        # operation facts; reject it by returning the trusted context unchanged
        # instead of failing on `.items()`.
        return merged
    operation_keys = ("create", "edit", "write", "delete", "unlink", "duplicate")
    for key, value in parsed.items():
        normalized_key = str(key or "").strip()
        if normalized_key.startswith("default_"):
            merged[normalized_key] = value
            continue
        if normalized_key.startswith("no_") and normalized_key[3:] in operation_keys:
            if _route_context_truthy(value):
                # Normalize the denial to the boolean the assembler's
                # `_modifier_true` recognizes; a string such as 'on' must never
                # overwrite the entry's boolean denial with a weaker literal.
                merged[normalized_key] = True
            continue
        if normalized_key in operation_keys and not _route_context_truthy(value):
            # An explicitly false operation value is a denial; project the
            # normalized boolean so no route literal can loosen an existing
            # prohibition into an allow.
            merged[normalized_key] = False
    return merged


def _route_context_truthy(value: Any) -> bool:
    """Match the assembler's ``_modifier_true`` vocabulary exactly."""
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def _allowed_models_from_hook(env, hook_name: str) -> set[str]:
    return _adapters.allowed_models_from_hook(env, hook_name)


def _standard_chatter_actions(*, message_capable: bool, activity_capable: bool) -> list[dict[str, Any]]:
    return _adapters.standard_chatter_actions(
        message_capable=message_capable,
        activity_capable=activity_capable,
    )
