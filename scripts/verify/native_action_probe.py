"""Current native-action contract consumption for governed HTTP probes."""
import os


def payment_entry():
    """Explicit fixture entry identity; never guess a menu or bypass its scope."""
    entry = {name: int(os.environ.get(variable, '0')) for name, variable in (
        ('action_id', 'PAYMENT_REQUEST_ACTION_ID'), ('menu_id', 'PAYMENT_REQUEST_MENU_ID'),
    )}
    if any(value <= 0 for value in entry.values()):
        raise RuntimeError('PAYMENT_REQUEST_ACTION_ID and PAYMENT_REQUEST_MENU_ID must identify the governed fixture entry')
    return entry


def action_rules(request, model, record_id, entry):
    response = request('ui.contract.v2', {
        'op': 'model', 'model': model, 'record_id': record_id, 'view_type': 'form',
        'render_profile': 'edit', 'client_type': 'web_pc', 'accepted_contract_versions': ['2.7.x'],
        **entry,
    })
    status, body = response[:2]
    if status >= 400 or body.get('ok') is not True:
        return []
    return body['data']['actionContract']['actionRuleList']


def execute_action(request, model, record_id, method, entry, params=None):
    rules = action_rules(request, model, record_id, entry)
    matches = [r for r in rules if r.get('button', {}).get('name') == method
               and r.get('allowed') is True and r.get('enabled') is True and r.get('disabled') is False]
    if len(matches) != 1:
        raise RuntimeError('Native action is not uniquely authorized: ' + method)
    rule = matches[0]
    return request('execute_button', {'model': model, 'res_id': record_id,
        'button': {'name': method, 'type': 'object', 'action_id': rule['actionId'],
                   'backend_identity': rule['backendIdentity'], 'source_widget_id': rule['sourceWidgetId']},
        'action_params': params or {}}, meta=entry)
