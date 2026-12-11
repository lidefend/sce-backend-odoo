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


def supports_record_version(model):
    return bool(
        model._auto and model._log_access
        and "write_date" in model._fields
    )


def read_row_version(record, scope, *, lock=False):
    """Return the row revision bound to the authorized read/write scope.

    The row transaction ID distinguishes writes within the same wall-clock
    second. Request handlers acquire the lock inside their mutation savepoint,
    and only after native authorization and scope checks.
    """
    from odoo.tools import SQL

    record.ensure_one()
    record.flush_recordset(["write_date"])
    query = (
        "SELECT xmin::text, write_date FROM %s WHERE id = %s FOR UPDATE NOWAIT"
        if lock else "SELECT xmin::text, write_date FROM %s WHERE id = %s"
    )
    record.env.cr.execute(SQL(query, SQL.identifier(record._table), record.id))
    row = record.env.cr.fetchone()
    if not row:
        return ""
    transaction_id, write_date = row
    identity = json.dumps([
        record._name, record.id, transaction_id, str(write_date),
        record.env.uid, record.env.company.id, sorted(record.env.companies.ids),
        scope.get("company_id"), scope.get("project_id"), scope.get("operation_strategy"),
    ], separators=(",", ":"))
    return TOKEN_PREFIX + sha256(identity.encode()).hexdigest()
