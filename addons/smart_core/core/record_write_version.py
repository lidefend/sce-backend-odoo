"""Record version shared by the API data handler and the form contract producer."""

import json
from hashlib import sha256

TOKEN_FIELD = "_sc_record_version"
TOKEN_PREFIX = "row:"
RETURN_FIELDS_PARAM = "return_fields"
RECORD_AVAILABLE = "available"
RECORD_UNAVAILABLE = "unavailable"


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
