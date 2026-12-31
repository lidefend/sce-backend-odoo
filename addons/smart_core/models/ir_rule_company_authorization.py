"""Keep native company-rule evaluation inside the platform licensing bound."""
from odoo import models
from odoo.exceptions import AccessError


class IrRule(models.Model):
    _inherit = 'ir.rule'

    def _compute_domain_context_values(self):
        yield from super()._compute_domain_context_values()
        # Native domains may cache the result of user._sc_data_company_ids().
        # Both the licensed upper bound and the current data-purpose company
        # facts participate in domain evaluation.  A license expiry or an
        # out-of-band identity/registration change need not trigger a registry
        # cache signal, so resolve both current facts in the native cache key.
        # Native sudo bypasses record rules. Resolving licensing in its cache
        # key would recurse while fetching the very metadata licensing needs.
        yield () if self.env.su else tuple(self.env.user._sc_authorized_company_ids())
        yield () if self.env.su else tuple(self.env.user._sc_data_company_ids())

    def _eval_context(self):
        context = super()._eval_context()
        if self.env.su:
            return context
        allowed = set(self.env.user._sc_authorized_company_ids())
        if context['company_id'] not in allowed:
            raise AccessError('PLATFORM_COMPANY_NOT_AUTHORIZED')
        context['company_ids'] = sorted(set(context['company_ids']) & allowed)
        return context
