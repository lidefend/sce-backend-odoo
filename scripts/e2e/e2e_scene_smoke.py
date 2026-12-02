#!/usr/bin/env python3
import json
import os
import sys
import time
from datetime import datetime
from http.client import RemoteDisconnected
from pathlib import Path
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError
VERIFY_DIR = Path(__file__).resolve().parents[1] / 'verify'
if str(VERIFY_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFY_DIR))
from python_http_smoke_utils import extract_login_token, get_base_url as _get_base_url, http_post_json as _http_post_json
from intent_smoke_utils import invoke_intent






def _normalize_obj(obj):
    deny_keys = {'trace_id', 'elapsed_ms', 'expires_at', 'token', 'server_time', 'timestamp', 'generated_at', '__generated_at', 'created_at', 'write_date', 'session_id', 'captured_at'}
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in deny_keys:
                continue
            out[k] = _normalize_obj(v)
        return out
    if isinstance(obj, list):
        items = [_normalize_obj(v) for v in obj]
        return _sort_list(items)
    return obj

def _sort_list(items):
    if not items:
        return items
    if all((isinstance(x, (int, float, str)) for x in items)):
        try:
            return sorted(items)
        except Exception:
            return items
    if all((isinstance(x, dict) for x in items)):
        key_fields = ('id', 'menu_id', 'action_id', 'key', 'name', 'model')

        def _key(d):
            for f in key_fields:
                if f in d and d[f] is not None:
                    return str(d[f])
            return json.dumps(d, sort_keys=True, ensure_ascii=False)
        try:
            return sorted(items, key=_key)
        except Exception:
            return items
    return items

def _write_snapshot(out_dir: str, name: str, payload: dict):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path

def _cleanup_test_pack(import_url: str, headers: dict, payload: dict) -> None:
    invoke_intent(import_url, 'scene.template.import', {'cleanup_test': True, 'capabilities': payload.get('capabilities'), 'scenes': payload.get('scenes')}, headers=headers)

def main():
    base_url = _get_base_url()
    db_name = os.getenv('E2E_DB') or os.getenv('DB_NAME') or os.getenv('DB') or ''
    login = os.getenv('E2E_LOGIN') or 'admin'
    password = os.getenv('E2E_PASSWORD') or os.getenv('ADMIN_PASSWD') or 'admin'
    out_dir = os.getenv('E2E_OUT_DIR')
    if not out_dir:
        ts = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        out_dir = os.path.join('artifacts', 'e2e', f'scene_smoke_{ts}')
    intent_url = f'{base_url}/api/v1/intent'
    scenes_url = intent_url
    scenes_url_tests = intent_url
    import_url = intent_url
    login_payload = {'intent': 'login', 'params': {'db': db_name, 'login': login, 'password': password}}
    status, login_resp = _http_post_json(intent_url, login_payload, headers={'X-Anonymous-Intent': '1'})
    if status == 404:
        raise RuntimeError(f'intent endpoint not found at {intent_url} (smart_core not installed?)')
    if not login_resp.get('ok'):
        raise RuntimeError(f'login failed: {login_resp}')
    token = extract_login_token(login_resp)
    if not token:
        raise RuntimeError('login response missing token')
    auth_header = {'Authorization': f'Bearer {token}'}
    seed_payload = {'mode': 'merge', 'capabilities': [{'key': 'scene.smoke.default', 'name': 'Scene Smoke Default', 'intent': 'system.init', 'is_test': True}], 'scenes': [{'code': 'scene_smoke_default', 'name': 'Scene Smoke Default', 'layout': 'grid', 'state': 'published', 'is_test': True, 'tiles': [{'capability_key': 'scene.smoke.default', 'sequence': 10}]}]}
    created_test = False
    try:
        status, scenes_resp = invoke_intent(scenes_url, 'scene.catalog', {}, headers=auth_header)
        if status >= 400 or not scenes_resp.get('ok'):
            raise RuntimeError(f'scenes.my failed: {scenes_resp}')
        scenes_data = scenes_resp.get('data') or {}
        scenes = scenes_data.get('scenes') or []
        if not scenes:
            status, seed_resp = invoke_intent(import_url, 'scene.template.import', seed_payload, headers=auth_header)
            if status >= 400 or not seed_resp.get('ok'):
                raise RuntimeError(f'scenes.import seed failed: {seed_resp}')
            created_test = True
            status, scenes_resp = invoke_intent(scenes_url_tests, 'scene.catalog', {'include_tests': True}, headers=auth_header)
            if status >= 400 or not scenes_resp.get('ok'):
                raise RuntimeError(f'scenes.my (after seed) failed: {scenes_resp}')
            scenes_data = scenes_resp.get('data') or {}
            scenes = scenes_data.get('scenes') or []
            if not scenes:
                raise RuntimeError('scenes.my returned empty scenes list after seed')
        default_code = scenes_data.get('default_scene')
        scene = next((s for s in scenes if s.get('code') == default_code), scenes[0])
        tiles = scene.get('tiles') or []
        if not tiles:
            raise RuntimeError('scene has no tiles')
        tile = tiles[0]
        intent = tile.get('intent')
        payload = tile.get('payload') or {}
        if not intent:
            raise RuntimeError('tile missing intent')
        if db_name and 'db' not in payload:
            payload['db'] = db_name
        status, intent_resp = _http_post_json(intent_url, {'intent': intent, 'params': payload}, headers=auth_header)
        if status >= 400 or not intent_resp.get('ok'):
            raise RuntimeError(f'scene tile intent failed: {intent_resp}')
        snapshot = {'meta': {'base_url': base_url, 'db': db_name, 'login': login, 'captured_at': int(time.time())}, 'scenes': scenes_resp, 'tile_intent': {'intent': intent, 'payload': payload}, 'tile_result': intent_resp}
        raw_path = _write_snapshot(out_dir, 'snapshot.raw.json', snapshot)
        normalized = _normalize_obj(snapshot)
        norm_path = _write_snapshot(out_dir, 'snapshot.normalized.json', normalized)
        print(f'[e2e.scene] raw snapshot: {raw_path}')
        print(f'[e2e.scene] normalized snapshot: {norm_path}')
    finally:
        if created_test:
            _cleanup_test_pack(import_url, auth_header, seed_payload)
if __name__ == '__main__':
    main()
