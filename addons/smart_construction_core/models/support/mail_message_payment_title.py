"""Project payment message titles without rewriting the stored audit record."""

from odoo import _, api, models
from odoo.exceptions import AccessError
from odoo.osv import expression
from odoo.tools import SQL


_PAYMENT_MODEL = "payment.request"
_TITLE_FIELDS = frozenset({"subject", "record_name"})


class MailMessagePaymentTitle(models.Model):
    _inherit = "mail.message"

    def _sc_payment_title_amount_domain(self):
        payments = self.env[_PAYMENT_MODEL].with_context(active_test=False)
        if not payments.check_access_rights("read", raise_exception=False):
            return expression.FALSE_DOMAIN
        try:
            payments.check_field_access_rights("read", ["amount"])
        except AccessError:
            return expression.FALSE_DOMAIN
        protected = payments._sc_amount_field_groups(["amount"])
        policy = payments._sc_amount_policy(protected)
        if policy is None:
            return expression.TRUE_DOMAIN
        return payments._sc_amount_domain(policy, next(iter(protected)))

    def _sc_payment_titles_hidden(self):
        if self.env.su:
            return self.browse()
        messages = self.filtered(lambda message: message.model == _PAYMENT_MODEL)
        if not messages:
            return messages
        payments = self.env[_PAYMENT_MODEL].with_context(active_test=False)
        visible = set()
        if payments.check_access_rights("read", raise_exception=False):
            visible.update(payments.search(expression.AND([
                [("id", "in", messages.mapped("res_id"))],
                self._sc_payment_title_amount_domain(),
            ])).ids)
        return messages.filtered(lambda message: message.res_id not in visible)

    def _field_to_sql(self, alias, fname, query=None):
        value = super()._field_to_sql(alias, fname, query)
        if self.env.su or fname not in _TITLE_FIELDS or getattr(query, "_sc_fetch_payment_title_raw", False):
            return value
        # The same rule covers predicates, relational lookups and sorting.
        allowed = getattr(query, "_sc_payment_title_query", None)
        if allowed is None:
            payments = self.env[_PAYMENT_MODEL].with_context(active_test=False)
            domain = self._sc_payment_title_amount_domain()
            allowed = (
                payments._search(domain).subselect()
                if domain != expression.FALSE_DOMAIN else SQL("(SELECT NULL::integer WHERE FALSE)")
            )
            if query is not None:
                query._sc_payment_title_query = allowed
        return SQL(
            "CASE WHEN %s = %s AND COALESCE(%s, '') <> '' AND NOT COALESCE(%s IN %s, FALSE)"
            " THEN %s ELSE %s END",
            SQL.identifier(alias, "model"), _PAYMENT_MODEL, value,
            SQL.identifier(alias, "res_id"), allowed, _("付款申请"), value,
        )

    def _fetch_query(self, query, fields):
        # Do not write a projected label into the shared native field cache.
        query._sc_fetch_payment_title_raw = True
        try:
            return super()._fetch_query(query, fields)
        finally:
            query._sc_fetch_payment_title_raw = False

    def _read_format(self, fnames, load="_classic_read"):
        rows = super()._read_format(fnames, load=load)
        names = _TITLE_FIELDS.intersection(fnames)
        if names:
            hidden = set(self._sc_payment_titles_hidden().ids)
            for row in rows:
                if row["id"] in hidden:
                    for name in names:
                        if row[name]:
                            row[name] = _("付款申请")
        return rows

    @api.depends("model", "record_name")
    def _compute_display_name(self):
        super()._compute_display_name()
        # Odoo also computes related-record labels with sudo.
        for message in self.filtered(lambda row: row.model == _PAYMENT_MODEL):
            message.display_name = _("付款申请")

    @api.depends("body", "subject", "model", "res_id")
    @api.depends_context("uid", "company", "allowed_company_ids", "lang")
    def _compute_description(self):
        super()._compute_description()
        for message in self._sc_payment_titles_hidden():
            if message.subject:
                message.description = _("付款申请")

    def _message_format(self, fnames, format_reply=True):
        rows = super()._message_format(fnames, format_reply=format_reply)
        payment_ids = set(self.filtered(lambda message: message.model == _PAYMENT_MODEL).ids)
        for row in rows:
            # Odoo can broadcast a single payload to multiple recipients.
            if row["id"] in payment_ids and row.get("subject"):
                row["subject"] = row.get("default_subject") or _("付款申请")
        return rows

    def _export_rows(self, fields, *, _is_toplevel_call=True):
        if any(path and path[0] in _TITLE_FIELDS for path in fields) and self._sc_payment_titles_hidden():
            raise AccessError(_("当前权限不允许导出包含受限付款消息标题的记录。"))
        return super()._export_rows(fields, _is_toplevel_call=_is_toplevel_call)

    def write(self, vals):
        if {"model", "res_id"}.intersection(vals) and self._sc_payment_titles_hidden():
            raise AccessError(_("当前权限不允许更改受限付款消息的关联单据。"))
        return super().write(vals)

    def copy_data(self, default=None):
        rows = super().copy_data(default=default)
        hidden = set(self._sc_payment_titles_hidden().ids)
        for message, row in zip(self, rows):
            if message.id in hidden:
                for name in _TITLE_FIELDS:
                    if row.get(name):
                        row[name] = _("付款申请")
        return rows
