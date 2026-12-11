"""Private, expiring snapshots of submitted batch failures."""

from odoo import api, fields, models

from ..core.batch_result_protocol import BATCH_RESULT_MODEL, BATCH_RETENTION_SECONDS


class ApiDataBatchResult(models.Model):
    _name = BATCH_RESULT_MODEL
    _description = "Batch Failure Result Snapshot"

    batch_id = fields.Char(required=True, index=True)
    cursor_secret = fields.Char(required=True)
    actor_uid = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")
    subject_model = fields.Char(required=True)
    action = fields.Char(required=True)
    scope = fields.Json(required=True)
    failures = fields.Json()
    expires_at = fields.Datetime(required=True, index=True)

    _sql_constraints = [
        ("batch_id_unique", "UNIQUE(batch_id)", "The batch identity must be unique."),
    ]

    @api.model
    def _store_snapshot(self, *, batch_id, cursor_secret, model, scope, action, failures, succeeded, trace_id):
        expires_at = fields.Datetime.add(fields.Datetime.now(), seconds=BATCH_RETENTION_SECONDS)
        summary = {
            "batch_id": batch_id, "expires_at": expires_at.isoformat(timespec="seconds") + "Z",
            "model": model, "action": action, "succeeded": succeeded, "failed": len(failures),
            "trace_id": trace_id,
        }
        snapshot = self.sudo().create({
            "batch_id": batch_id,
            "cursor_secret": cursor_secret,
            "actor_uid": self.env.uid,
            "company_id": scope["company_id"],
            "subject_model": model,
            "action": action,
            "scope": {"binding": scope, "receipt": summary},
            "failures": failures,
            "expires_at": expires_at,
        })
        return snapshot.id, summary

    @api.model
    def _find_for_scope(self, domain, *, model, scope):
        snapshot = self.sudo().search(domain + [
            ("actor_uid", "=", self.env.uid),
            ("company_id", "=", scope["company_id"]),
            ("subject_model", "=", model),
        ], limit=1)
        return snapshot if snapshot and snapshot.scope.get("binding") == scope else self.browse()

    @api.model
    def _open_snapshot(self, *, batch_id, model, scope):
        return self._find_for_scope([
            ("batch_id", "=", batch_id),
            ("expires_at", ">", fields.Datetime.now()),
        ], model=model, scope=scope)

    @api.model
    def _replay_receipt(self, *, receipt_id, model, scope):
        if type(receipt_id) is not int or receipt_id <= 0:
            return None
        snapshot = self._find_for_scope([("id", "=", receipt_id)], model=model, scope=scope)
        return snapshot.scope["receipt"] if snapshot else None

    @api.autovacuum
    def _purge_expired_batch_details(self):
        expired = self.sudo().search([
            ("expires_at", "<=", fields.Datetime.now()), ("failures", "!=", False),
        ], order="expires_at, id", limit=1000)
        expired.write({"failures": False})
