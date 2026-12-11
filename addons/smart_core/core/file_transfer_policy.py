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


def attachment_parent_relation_fields(model):
    return {
        name: field for name, field in model._fields.items()
        if field.type == "many2many" and field.comodel_name == "ir.attachment" and field.store
    }


def attachment_delete_parent_write_policy(model) -> dict[str, Any]:
    from .record_write_version import record_version_policy

    policy = {
        "intent": "chatter.attachment.delete", "effect": "attachment_only", "receipt_field": "parent_record",
        "reference_conflict_reason_code": "ATTACHMENT_IN_USE",
    }
    if attachment_parent_relation_fields(model):
        policy.update(effect="parent_link", relation_scope="native_parent_attachment_relations")
        if supports_record_version(model):
            version = record_version_policy()
            policy.update(effect="versioned_parent_link", version_check={
                "token_field": version["token_field"], "request_param": version["request_param"],
                "scope": version["scope"], "conflict_reason_code": version["conflict_reason_code"],
                "receipt": version["receipt"],
            })
    return policy


def attachment_parent_links(record, attachment_ids):
    """Read physical links even when a field domain hides related records."""
    from odoo.tools import SQL

    if not attachment_ids:
        return {}
    parts = [
        SQL("SELECT %s, %s FROM %s WHERE %s = %s AND %s = ANY(%s)",
            name, SQL.identifier(field.column2), SQL.identifier(field.relation),
            SQL.identifier(field.column1), record.id, SQL.identifier(field.column2), list(attachment_ids))
        for name, field in attachment_parent_relation_fields(record).items()
    ]
    if not parts:
        return {}
    record.env.cr.execute(SQL(" UNION ALL ").join(parts))
    linked = {}
    for name, attachment_id in sorted(record.env.cr.fetchall()):
        linked.setdefault(attachment_id, []).append(name)
    return linked


def attachment_parent_fields_writable(record, field_names, attachment_id):
    record.check_access_rights("write")
    record.check_access_rule("write")
    if not field_names:
        return True
    record.check_field_access_rights("read", field_names)
    record.check_field_access_rights("write", field_names)
    if not all(attachment_id in record[field].ids for field in field_names):
        return False
    allows_write = getattr(record, "_sc_attachment_parent_write_allowed", None)
    return allows_write(field_names) is True if callable(allows_write) else True


def attachments_with_external_references(record, attachment_ids, *, include_parent_links=False):
    """Find native references the current parent deletion cannot remove."""
    from odoo.tools import SQL

    if not attachment_ids:
        return set()
    cr = record.env.cr
    cr.execute("""
        SELECT namespace.nspname, source.relname, field.attname, namespace.nspname = current_schema()
          FROM pg_constraint AS key
          JOIN pg_class AS source ON source.oid = key.conrelid
          JOIN pg_namespace AS namespace ON namespace.oid = source.relnamespace
          JOIN pg_attribute AS field ON field.attrelid = source.oid AND field.attnum = key.conkey[1]
          JOIN pg_attribute AS target ON target.attrelid = key.confrelid AND target.attnum = key.confkey[1]
         WHERE target.attname = 'id' AND key.contype = 'f' AND key.confrelid = to_regclass('ir_attachment')
           AND cardinality(key.conkey) = 1
    """)
    refs = cr.fetchall()
    permitted = {} if include_parent_links else {
        (field.relation, field.column2): field.column1
        for field in attachment_parent_relation_fields(record).values()
    }
    messages = record.env["mail.message"]
    message_links = messages._fields["attachment_ids"]
    parts = []
    for schema, table, name, local in refs:
        column = SQL.identifier(name)
        outside = SQL("")
        owner = permitted.get((table, name)) if local else None
        if owner:
            outside = SQL("AND %s IS DISTINCT FROM %s", SQL.identifier(owner), record.id)
        elif local and (table, name) == (message_links.relation, message_links.column2):
            outside = SQL("AND %s NOT IN (SELECT id FROM %s WHERE model = %s AND res_id = %s)",
                          SQL.identifier(message_links.column1), SQL.identifier(messages._table),
                          record._name, record.id)
        parts.append(SQL("SELECT %s FROM %s WHERE %s = ANY(%s) %s", column,
                         SQL.identifier(schema, table), column, list(attachment_ids), outside))
    if not parts:
        return set()
    cr.execute(SQL(" UNION ALL ").join(parts))
    return {value for value, in cr.fetchall()}
