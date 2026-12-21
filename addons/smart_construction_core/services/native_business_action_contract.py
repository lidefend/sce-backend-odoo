"""P1 declarations for model-owned operations; no public intent dispatch."""
from odoo.exceptions import AccessError
from odoo.addons.smart_core.core.native_action_permission import model_action_authority

from .payment_settlement_operations import SettlementPreview, IntroduceSettlementLines

def native_business_action_rows(env, model, record_id):
    if not record_id:
        return []
    authority = model_action_authority(env[model])
    if not authority.business_actions:
        return []
    record = env[model].browse(int(record_id)).exists()
    if not record:
        return []
    rows = []
    for action in authority.business_actions.values():
        method, key = action.method, action.key
        mode = authority.access_mode(method)
        allowed = False
        try:
            record.check_access_rights(mode)
            record.check_access_rule(mode)
            operation = {"settlement_preview": SettlementPreview,
                         "settlement_introduce": IntroduceSettlementLines}.get(key)
            if operation:
                operation(env)._assert_access()
            allowed = True
        except AccessError:
            allowed = False
        editable = mode == "read" or (
            record.state in ("draft", "rejected", "cancel") if model == "payment.request"
            else record.version_id.state in ("draft", "validated") and not record.project_id.is_boq_frozen()
        )
        rows.append({
            "key": key, "label": action.label, "kind": "object", "name": method, "payload": {"method": method, "type": "object"}, "level": "field",
            "source_widget_id": "field.outflow_line_ids" if model == "payment.request" else "field.quantity",
            "method": method, "intent": "execute_button", "required_params": [action.parameter],
            "allowed": bool(allowed and editable), "enabled": bool(allowed and editable),
            "authorization_allowed": allowed, "business_available": bool(editable),
            "visible": allowed,
        })
    return rows
