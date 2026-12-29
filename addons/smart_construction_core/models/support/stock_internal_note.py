from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.mail import single_email_re


_STOCK_MOVE_NOTE_SOURCE = "stock.track_move_template"
_STOCK_MOVE_NOTE_TOKEN = object()
_STOCK_MOVE_NOTE_CONTEXT_KEY = "_sc_stock_move_note_token"


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    def _log_message(self, record, move, template, vals):
        actor = self.env.user
        if (
            template == _STOCK_MOVE_NOTE_SOURCE
            and record._name == "stock.picking"
            and not self.env.su
            and not record.env.su
            and record.env.uid == self.env.uid
            and record.env.cr is self.env.cr
            and not actor.share
            and not actor.partner_id.email_formatted
            and move.picking_id == record
        ):
            record = record.with_context(**{_STOCK_MOVE_NOTE_CONTEXT_KEY: _STOCK_MOVE_NOTE_TOKEN})
        return super()._log_message(record, move, template, vals)


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def message_post_with_source(
        self, source_ref, render_values=None, message_type="notification",
        subtype_xmlid=False, subtype_id=False, **kwargs,
    ):
        if self.env.context.get(_STOCK_MOVE_NOTE_CONTEXT_KEY) is _STOCK_MOVE_NOTE_TOKEN:
            # Consume the private token before native rendering or notification.
            context = dict(self.env.context)
            context.pop(_STOCK_MOVE_NOTE_CONTEXT_KEY)
            self = self.with_context(context)
            if (
                source_ref == _STOCK_MOVE_NOTE_SOURCE
                and message_type == "notification"
                and subtype_xmlid == "mail.mt_note"
                and not subtype_id
                and not kwargs
            ):
                author = self.env.user.partner_id
                sender = (self.env["ir.config_parameter"].sudo().get_param("mail.default.from") or "").strip()
                if not single_email_re.fullmatch(sender):
                    raise UserError(_("无法保存库存操作记录，请联系管理员配置有效的系统发件邮箱。"))
                # With both values provided, native mail keeps the real author
                # and does not try to resolve the sender address to a partner.
                kwargs.update(author_id=author.id, email_from=sender)
        return super().message_post_with_source(
            source_ref, render_values=render_values, message_type=message_type,
            subtype_xmlid=subtype_xmlid, subtype_id=subtype_id, **kwargs,
        )
