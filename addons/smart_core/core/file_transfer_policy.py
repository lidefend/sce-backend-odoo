# -*- coding: utf-8 -*-
"""Shared file-transfer policy consumed by contracts and write handlers."""

from __future__ import annotations

from typing import Any, Iterable

from ..utils.extension_hooks import call_extension_hook_first
from .record_write_version import supports_record_version


DEFAULT_FILE_UPLOAD_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_FILE_UPLOAD_ACCEPTED_TYPES: tuple[str, ...] = ()


def allowed_file_upload_models(env) -> set[str]:
    try:
        payload = call_extension_hook_first(
            env,
            "smart_core_file_upload_allowed_models",
            env,
        )
    except Exception:
        return set()
    if not isinstance(payload, (list, tuple, set)):
        return set()
    return {
        str(item or "").strip()
        for item in payload
        if str(item or "").strip()
    }


def normalize_mimetype(value: Any) -> str:
    return str(value or "").split(";", 1)[0].strip().lower()


def normalize_accepted_types(values: Iterable[Any] | None) -> list[str]:
    out: list[str] = []
    for value in values or ():
        normalized = normalize_mimetype(value)
        if normalized and normalized not in out:
            out.append(normalized)
    return out


def mimetype_is_accepted(mimetype: Any, accepted_types: Iterable[Any] | None) -> bool:
    accepted = normalize_accepted_types(accepted_types)
    if not accepted:
        return True
    candidate = normalize_mimetype(mimetype)
    for rule in accepted:
        if rule == candidate:
            return True
        if rule.endswith("/*") and candidate.startswith(rule[:-1]):
            return True
    return False


def resolve_file_upload_policy(env, model_name: str) -> dict[str, Any]:
    model = str(model_name or "").strip()
    return {
        "intent": "file.upload",
        "enabled": bool(model and model in allowed_file_upload_models(env)),
        "max_bytes": DEFAULT_FILE_UPLOAD_MAX_BYTES,
        "accepted_types": list(DEFAULT_FILE_UPLOAD_ACCEPTED_TYPES),
    }


def _attachment_parent_write_policy(model, intent) -> dict[str, Any]:
    field = model._fields.get("attachment_ids")
    policy = {"intent": intent, "effect": "attachment_only", "receipt_field": "parent_record"}
    if field and field.type == "many2many" and field.comodel_name == "ir.attachment":
        policy.update(effect="parent_link", field="attachment_ids")
        if supports_record_version(model):
            policy.update(effect="versioned_parent_link", version_policy="recordVersionPolicy")
    return policy


def attachment_upload_parent_write_policy(model) -> dict[str, Any]:
    return _attachment_parent_write_policy(model, "file.upload")


def attachment_delete_parent_write_policy(model) -> dict[str, Any]:
    return _attachment_parent_write_policy(model, "chatter.attachment.delete")
