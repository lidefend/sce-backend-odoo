# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from typing import Any, Callable

from ..core.contract_lifecycle import seal_unified_page_contract, verify_unified_page_contract_integrity
from ..core import contract_slo_persistence as _slo_store
from ..core.contract_slo_telemetry import build_observation, emit_observation_line
from ..core.unified_page_contract_v2_delivery_requirements import (
    validate_contract_v2_delivery_requirements,
)
from ..core.view_orchestration_contract import resolve_published_version_ref

_logger = logging.getLogger(__name__)

REASON_ACTION_GROUP_ACCESS_DENIED = "ACTION_GROUP_ACCESS_DENIED"
REASON_SCENE_ACTION_BINDING_INVALID = "SCENE_ACTION_BINDING_INVALID"


def project_action_group_entitlements(env, source_contract: dict[str, Any], logger) -> None:
    """Resolve backend group constraints into final client-safe button status."""
    policies = source_contract.get("action_policies")
    if not isinstance(policies, dict):
        return
    user = getattr(env, "user", None)
    for action_key, raw_policy in policies.items():
        if not isinstance(raw_policy, dict):
            continue
        enabled_when = raw_policy.get("enabled_when")
        if not isinstance(enabled_when, dict):
            continue
        required_groups = [
            str(item or "").strip()
            for item in (enabled_when.get("required_groups") or [])
            if str(item or "").strip()
        ]
        if not required_groups:
            continue
        allowed = False
        if user is not None:
            try:
                allowed = any(bool(user.has_group(xmlid)) for xmlid in required_groups)
            except Exception:
                logger.warning(
                    "ui.contract.v2 group entitlement projection failed action=%s",
                    action_key,
                    exc_info=True,
                )
        projected_when = dict(enabled_when)
        projected_when.pop("required_groups", None)
        raw_policy["enabled_when"] = projected_when
        raw_policy["entitlement_evaluated"] = True
        raw_policy["enabled"] = bool(raw_policy.get("enabled", True)) and allowed
        if not allowed:
            raw_policy["reason_code"] = REASON_ACTION_GROUP_ACCESS_DENIED
            raw_policy["disabled_reason"] = str(
                raw_policy.get("disabled_reason") or "当前账号无权执行此操作"
            )


def _scene_target_action_id(scene: dict[str, Any]) -> int:
    target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
    candidates = [target]
    entry_target = target.get("entry_target") if isinstance(target.get("entry_target"), dict) else {}
    candidates.extend(
        row
        for row in (
            entry_target,
            entry_target.get("compatibility_refs"),
            entry_target.get("record_entry"),
            entry_target.get("list_entry"),
        )
        if isinstance(row, dict)
    )
    for row in candidates:
        try:
            action_id = int(row.get("action_id") or 0)
        except (TypeError, ValueError):
            action_id = 0
        if action_id > 0:
            return action_id
    return 0


def validate_scene_action_binding(payload: dict[str, Any], params: dict[str, Any], error_factory: Callable[[int, str], Any]):
    """Validate only concrete registry bindings; semantic scene hints are not authorities."""
    scene_key = str(params.get("scene_key") or params.get("sceneKey") or "").strip()
    if not scene_key:
        return None
    scene = next(
        (
            row
            for row in (payload.get("scenes") or [])
            if isinstance(row, dict)
            and str(row.get("code") or row.get("key") or "").strip() == scene_key
        ),
        None,
    )
    # Action-first entries also carry scene_key as a governed routing hint.
    # Only a registry row with a concrete action is an equality authority.
    if not scene:
        return None
    expected_action_id = _scene_target_action_id(scene)
    if expected_action_id <= 0:
        return None
    try:
        requested_action_id = int(params.get("action_id") or params.get("actionId") or 0)
    except (TypeError, ValueError):
        requested_action_id = 0
    if requested_action_id <= 0:
        return error_factory(409, f"{REASON_SCENE_ACTION_BINDING_INVALID}: scene request missing action_id")
    if expected_action_id != requested_action_id:
        return error_factory(
            409,
            f"{REASON_SCENE_ACTION_BINDING_INVALID}: scene={scene_key} action_id={requested_action_id}",
        )
    return None


def resolve_trace_id(context: Any, meta: Any = None) -> str:
    context_body = context if isinstance(context, dict) else {}
    meta_body = meta if isinstance(meta, dict) else {}
    return str(
        context_body.get("trace_id")
        or meta_body.get("trace_id")
        or meta_body.get("traceId")
        or ""
    ).strip()


def _log_observation(line: str) -> None:
    _logger.info(line)


def _default_delivery_sink(env):
    """Log the canonical line, then persist it when the observation store is on.

    The persisted payload is the same canonical line the log sink writes, so the
    store consumes exactly the emission format a reader would; persistence is
    itself fail-open, so an unavailable or disabled store never affects the log
    line or the delivery.
    """

    def _sink(line: str) -> bool:
        _log_observation(line)
        _slo_store.persist_line(env, line)
        return True

    return _sink


def emit_delivery_observation(
    sealed: Any,
    *,
    request_id: str,
    client_type: str,
    sink: Callable[[str], Any] | None = None,
    latency_ms: Any = None,
    env: Any = None,
) -> bool:
    """Emit the contract SLO observation for one sealed runtime delivery.

    The seal is re-verified here, so ``integrityFailureRate`` reports a real
    re-verification result instead of an assumed success; a delivery whose seal
    cannot be re-verified is never reported as a healthy success. The default
    sink is the module logger's structured line, and a caller may supply another
    one.

    Emission is fail-open: telemetry is secondary to the delivery it measures,
    so every failure path returns ``False`` and nothing is raised into the
    delivery. An unreadable lifecycle means there is no identity to aggregate
    under, so nothing is emitted rather than something guessed.
    """
    try:
        meta = sealed.get("meta") if isinstance(sealed, dict) else None
        lifecycle = meta.get("lifecycle") if isinstance(meta, dict) else None
        integrity_ok, _reason = verify_unified_page_contract_integrity(sealed)
        observation = build_observation(
            integrity_ok=integrity_ok,
            lifecycle=lifecycle,
            latency_ms=latency_ms,
            client_type=client_type,
            request_id=request_id,
        )
        if sink is None:
            sink = _default_delivery_sink(env) if env is not None else _log_observation
        return emit_observation_line(observation, sink=sink)
    except Exception:
        return False


def _delivered_view_type(contract: dict[str, Any], source_payload: dict[str, Any]) -> str:
    """Resolve the view type the sealed delivery is addressed at."""
    page_info = contract.get("pageInfo") if isinstance(contract.get("pageInfo"), dict) else {}
    body = source_payload if isinstance(source_payload, dict) else {}
    return str(
        page_info.get("viewType")
        or body.get("view_type")
        or body.get("viewType")
        or ""
    ).strip()


def _published_version_ref(contract: dict[str, Any], source_payload: dict[str, Any]) -> str:
    """Name the published business-config versions that governed this delivery.

    The source payload is the authority the view orchestrator wrote the applied
    contracts onto; the assembled contract mirrors the same summary, so it is
    only consulted when the source declares none. Both are read through the
    declared carrier helper, never by guessing a field path here.
    """
    view_type = _delivered_view_type(contract, source_payload)
    return resolve_published_version_ref(source_payload, view_type) or resolve_published_version_ref(
        contract, view_type
    )


def seal_runtime_contract(
    owner,
    contract: dict[str, Any],
    source_payload: dict[str, Any],
    source_type: str,
    request_id: str,
    trace_id: str,
    client_type: str,
    action_id: int | None = None,
    sink: Callable[[str], Any] | None = None,
    reuse_digests: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Structural decoding cannot prove that cross-field producer obligations
    # are complete.  Every fresh, cached and scene delivery crosses this single
    # runtime boundary, so reject an incomplete final contract here instead of
    # waiting for the first user click to discover the missing declaration.
    validate_contract_v2_delivery_requirements(contract)
    # The cached page is structural authority, not a snapshot of user favorites.
    # Both source-cache and assembled-cache paths pass through this boundary.
    search = contract.get("searchContract")
    model = str(source_payload.get("model") or "").strip()
    if source_type != "scene_contract" and isinstance(search, dict) and model:
        owner.env["app.search.config"].refresh_saved_search_runtime(search, model, action_id=action_id)
    sealed = seal_unified_page_contract(
        contract,
        source_payload=source_payload,
        source_type=source_type,
        request_id=request_id,
        trace_id=trace_id,
        client_type=client_type,
        stage="runtime_delivery",
        generator=owner.SOURCE_KIND,
        generator_version=owner.VERSION,
        source_authority=owner.source_authority_contract(),
        published_version_ref=_published_version_ref(contract, source_payload),
        reuse_digests=reuse_digests,
    )
    # Every runtime delivery passes through here, so this is the one place that
    # observes the sealed result. The call is fail-open and returns a bool the
    # delivery never depends on.
    emit_delivery_observation(
        sealed,
        request_id=request_id,
        client_type=client_type,
        sink=sink,
        env=getattr(owner, "env", None),
    )
    return sealed
