"""P1 declarations for model-owned operations; no public intent dispatch."""
from odoo.exceptions import AccessError
from .payment_settlement_operations import SettlementPreview, IntroduceSettlementLines

def native_business_action_rows(env, model, record_id):
    declarations = {
        "payment.request": (
            ("settlement_search", "搜索结算单", "action_search_settlement_sources", "query", "read"),
            ("settlement_preview", "预览结算明细", "action_preview_settlement_source", "settlement_id", "read"),
            ("settlement_introduce", "引入结算明细", "action_introduce_settlement_lines", "selection", "write"),
        ),
        "project.boq.line": (
            ("boq_quantity", "修改工程量", "action_patch_quantity", "patch", "write"),
        ),
    }.get(model, ())
    if not declarations or not record_id:
        return []
    record = env[model].browse(int(record_id)).exists()
    if not record:
        return []
    rows = []
    for key, label, method, parameter, mode in declarations:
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
            "key": key, "label": label, "kind": "object", "name": method, "payload": {"method": method, "type": "object"}, "level": "field",
            "source_widget_id": "field.outflow_line_ids" if model == "payment.request" else "field.quantity",
            "method": method, "intent": "execute_button", "required_params": [parameter],
            "allowed": bool(allowed and editable), "enabled": bool(allowed and editable),
            "authorization_allowed": allowed, "business_available": bool(editable),
            "visible": allowed,
        })
    return rows
