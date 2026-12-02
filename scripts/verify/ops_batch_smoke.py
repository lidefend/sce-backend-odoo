#!/usr/bin/env python3
import json
import os
from intent_smoke_utils import require_ok
from python_http_smoke_utils import extract_login_token, get_base_url, http_get_json, http_post_json, load_env_value_from_file
from intent_smoke_utils import invoke_intent

def main():
    base_url = get_base_url()
    db_name = os.getenv('E2E_DB') or os.getenv('DB_NAME') or ''
    if not db_name:
        env_file = os.getenv('ENV_FILE') or os.path.join(os.getcwd(), '.env')
        db_name = load_env_value_from_file(env_file, 'DB_NAME') or ''
    login = os.getenv('E2E_LOGIN') or 'admin'
    password = os.getenv('E2E_PASSWORD') or os.getenv('ADMIN_PASSWD') or 'admin'
    intent_url = f'{base_url}/api/v1/intent'
    catalog_url = intent_url
    batch_url = intent_url
    try:
        login_payload = {'intent': 'login', 'params': {'db': db_name, 'login': login, 'password': password}}
        status, login_resp = http_post_json(intent_url, login_payload, headers={'X-Anonymous-Intent': '1'})
        require_ok(status, login_resp, 'login')
        token = extract_login_token(login_resp)
        if not token:
            raise RuntimeError('login response missing token')
        auth_header = {'Authorization': f'Bearer {token}'}
        status, catalog_resp = invoke_intent(catalog_url, 'pack.catalog', {}, headers=auth_header)
        require_ok(status, catalog_resp, 'packs.catalog')
        packs = (catalog_resp.get('data') or {}).get('packs') or []
        if not packs:
            raise RuntimeError('packs.catalog returned empty')
        pack_id = packs[0].get('pack_id')
        if not pack_id:
            raise RuntimeError('pack_id missing in catalog')
        status, batch_resp = invoke_intent(batch_url, 'pack.batch_upgrade', {'pack_id': pack_id, 'dry_run': True, 'confirm': False, 'mode': 'merge'}, headers=auth_header)
        require_ok(status, batch_resp, 'ops.batch_upgrade')
        results = (batch_resp.get('data') or {}).get('results')
        if not results or any(row.get('result', {}).get('ok') is not True for row in results):
            raise RuntimeError('batch upgrade missing successful company results')
        print('[ops_batch_smoke] PASS')
    except RuntimeError as exc:
        if 'Operation not permitted' in str(exc):
            print('[ops_batch_smoke] SKIP (socket permission denied)')
            return
        raise
if __name__ == '__main__':
    main()
