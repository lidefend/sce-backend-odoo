"""Record version shared by the API data handler and contract producers."""

import json
from hashlib import sha256

TOKEN_FIELD = "_sc_record_version"
TOKEN_PREFIX = "row:"
RETURN_FIELDS_PARAM = "return_fields"
RECORD_AVAILABLE = "available"
RECORD_UNAVAILABLE = "unavailable"
FIELD_RESULTS = "field_results"
FIELD_OMITTED = "omitted"
FIELD_NOT_PROJECTED = "not_projected"


def record_version_policy():
    return {
        "enabled": True,
        "strategy": "row_version_if_match",
        "token_field": TOKEN_FIELD,
        "request_param": "if_match",
        "request_required": True,
        "scope": "same_as_record_read",
        "write_intent": "api.data",
        "write_operation": "write",
        "atomic_compare_and_write": True,
        "receipt": {
            "version_field": "record_version",
            "version_required": True,
            "fields_param": RETURN_FIELDS_PARAM,
            "fields_required": True,
            "record_field": "record",
            "status_field": "record_status",
            "available_status": RECORD_AVAILABLE,
            "unavailable_status": RECORD_UNAVAILABLE,
            "field_results": {
                "response_field": FIELD_RESULTS,
                "mapping": "return_fields_order",
                "included_when_record_status": RECORD_AVAILABLE,
                "status_field": "status",
                "available_status": RECORD_AVAILABLE,
                "omitted_status": FIELD_OMITTED,
                "reason_field": "reason",
                "reasons": {
                    RECORD_UNAVAILABLE: "field_identity_or_read_access_unavailable",
                    FIELD_NOT_PROJECTED: "readable_field_missing_from_projection",
                },
            },
        },
        "conflict_reason_code": "RECORD_VERSION_CONFLICT",
        "conflict_message": "数据已被其他操作更新，请重新加载后再保存。",
        "reload_action": "reload_record",
    }


def _version_storage(model, ancestors=()):
    """Return the version-readable native storage plan, or None."""
    if not model._auto or (model._log_access and "write_date" not in model._fields):
        return None
    delegated = []
    for parent_name, link_name in sorted(model._inherits.items()):
        link = model._fields.get(link_name)
        if (
            not link or not link.store or link.type != "many2one"
            or link.comodel_name != parent_name or parent_name in ancestors
        ):
            return None
        try:
            parent = model.env[parent_name]
        except KeyError:
            return None
        storage = _version_storage(parent, (*ancestors, parent_name))
        if storage is None:
            return None
        delegated.append((parent_name, link_name, storage))
    return delegated


def _record_version_storage(model):
    # The subject's audited row is the public scope and receipt authority.
    if not model._log_access:
        return None
    return _version_storage(model, (model._name,))


def supports_record_version(model):
    return _record_version_storage(model) is not None


def _read_native_row_revisions(record, delegated, *, lock):
    from odoo.tools import SQL

    links = [link for _, link, _ in delegated]
    record.flush_recordset((["write_date"] if record._log_access else []) + links)
    columns = SQL(", ").join([
        SQL("xmin::text"),
        SQL("write_date") if record._log_access else SQL("NULL"),
        *(SQL.identifier(field) for field in links),
    ])
    statement = SQL(
        "SELECT %s FROM %s WHERE id = %s", columns, SQL.identifier(record._table), record.id,
    )
    if lock:
        statement = SQL("%s FOR UPDATE NOWAIT", statement)
    record.env.cr.execute(statement)
    row = record.env.cr.fetchone()
    if not row:
        return []

    transaction_id, write_date, *parent_ids = row
    revisions = [[record._name, record.id, transaction_id, str(write_date)]]
    for (model, _field, storage), parent_id in zip(delegated, parent_ids):
        if not parent_id:
            return []
        parent = record.env[model].browse(parent_id)
        parent_revisions = _read_native_row_revisions(parent, storage, lock=lock)
        if not parent_revisions:
            return []
        revisions.extend(parent_revisions)
    return revisions


def read_row_version(record, scope, *, lock=False):
    """Bind the record and its native delegated storage to the authorized scope.

    The transaction ID distinguishes writes within the same wall-clock second.
    The handler acquires the locks inside its mutation savepoint after native
    record authorization and scope checks.
    """
    record.ensure_one()
    storage = _record_version_storage(record)
    if storage is None:
        return ""
    revisions = _read_native_row_revisions(record, storage, lock=lock)
    if not revisions:
        return ""
    identity = [
        *revisions[0],
        record.env.uid, record.env.company.id, sorted(record.env.companies.ids),
        scope.get("company_id"), scope.get("project_id"), scope.get("operation_strategy"),
    ]
    if len(revisions) > 1:
        identity.append(revisions[1:])
    return TOKEN_PREFIX + sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
