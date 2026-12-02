"""Tenant configuration services called only through declared intent commands."""
import uuid
from odoo import fields
from odoo.exceptions import AccessDenied
from odoo.addons.smart_core.security.platform_admin import user_is_tenant_config_admin
from .scene_template_apply_service import _apply_pack, _pack_hash


def ok(data, status=200):
    return {"ok": True, "data": data}


def fail(code, message, details=None, http_status=400):
    return {"ok": False, "error": {"code": code, "message": message, "details": details or {}}, "code": http_status}


class SceneTemplateService:
    def __init__(self, env):
        self.env = env(user=env.uid, su=False)

    def _require_admin(self):
        if not user_is_tenant_config_admin(self.env.user):
            raise AccessDenied("Tenant configuration administration required")

    def export_scenes(self, params):
        env = self.env
        user = env.user
        self._require_admin()
        code = (params.get('code') or '').strip()
        include_caps = str(params.get('include_caps') or '1').lower() in {'1', 'true', 'yes'}
        include_tests = str(params.get('include_tests') or '0').lower() in {'1', 'true', 'yes'}
        contract_version = env['ir.config_parameter'].sudo().get_param('sc.contract.version', 'v0.1')
        pack_type = (params.get('pack_type') or 'platform').strip()
        industry_code = (params.get('industry_code') or '').strip()
        vendor = (params.get('vendor') or 'local').strip()
        channel = (params.get('channel') or 'stable').strip()
        depends_on = [s.strip() for s in (params.get('depends_on') or '').split(',') if s.strip()]
        Scene = env['sc.scene']
        domain = [('code', '=', code)] if code else []
        if not include_tests:
            domain.append(('is_test', '=', False))
        scenes = Scene.search(domain, order='sequence, id')
        out_scenes = []
        cap_keys = set()
        for scene in scenes:
            tiles = []
            for tile in scene.tile_ids:
                cap = tile.capability_id
                if not cap:
                    continue
                cap_keys.add(cap.key)
                tiles.append({'capability_key': cap.key, 'title': tile.title or '', 'subtitle': tile.subtitle or '', 'icon': tile.icon or '', 'badge': tile.badge or '', 'visible': bool(tile.visible), 'span': tile.span, 'min_width': tile.min_width, 'payload_override': tile.payload_override or {}, 'sequence': tile.sequence, 'active': bool(tile.active)})
            out_scenes.append({'code': scene.code, 'name': scene.name, 'layout': scene.layout, 'is_default': bool(scene.is_default), 'is_test': bool(scene.is_test), 'version': scene.version, 'state': scene.state, 'tiles': tiles})
        out_caps = []
        if include_caps and cap_keys:
            Cap = env['sc.capability']
            domain = [('key', 'in', list(cap_keys))]
            if not include_tests:
                domain.append(('is_test', '=', False))
            caps = Cap.search(domain)
            for cap in caps:
                group_xmlids = cap.required_group_ids.get_external_id()
                out_caps.append({'key': cap.key, 'name': cap.name, 'ui_label': cap.ui_label or '', 'ui_hint': cap.ui_hint or '', 'intent': cap.intent or '', 'required_flag': cap.required_flag or '', 'default_payload': cap.default_payload or {}, 'required_groups': [group_xmlids.get(g.id) for g in cap.required_group_ids if group_xmlids.get(g.id)], 'tags': cap.tags or '', 'status': cap.status, 'version': cap.version})
        pack_id = str(uuid.uuid4())
        upgrade_policy = {'default_mode': 'merge', 'replace_confirm_required': True, 'merge_fields': {'capability': ['name', 'ui_label', 'ui_hint', 'intent', 'required_flag', 'default_payload', 'tags', 'status', 'version', 'required_groups', 'smoke_test', 'is_test'], 'scene': ['name', 'layout', 'is_default', 'is_test', 'version', 'state'], 'tile': ['title', 'subtitle', 'icon', 'badge', 'visible', 'span', 'min_width', 'payload_override', 'sequence', 'active']}}
        payload_core = {'upgrade_policy': upgrade_policy, 'capabilities': out_caps, 'scenes': out_scenes}
        payload_hash = _pack_hash(payload_core)
        payload = {'pack_meta': {'pack_id': pack_id, 'pack_version': 'v0.2', 'hash_algo': 'sha256', 'payload_hash': payload_hash, 'vendor': vendor, 'channel': channel, 'pack_type': pack_type, 'industry_code': industry_code, 'depends_on': depends_on, 'generated_at': fields.Datetime.now(), 'source_db': env.cr.dbname, 'modules': ['smart_construction_core'], 'contract_version': contract_version}, 'upgrade_policy': upgrade_policy, 'capabilities': out_caps, 'scenes': out_scenes}
        env['sc.scene.audit.log'].create({'event': 'export', 'actor_user_id': user.id, 'payload_diff': {'scene_count': len(out_scenes), 'cap_count': len(out_caps)}, 'created_at': fields.Datetime.now()})
        return ok(payload, status=200)

    def import_scenes(self, params):
        env = self.env
        user = env.user
        self._require_admin()
        body = dict(params)
        if body.get('cleanup_test'):
            cap_keys = [c.get('key') for c in body.get('capabilities') or [] if c.get('key')]
            scene_codes = [s.get('code') for s in body.get('scenes') or [] if s.get('code')]
            Cap = env['sc.capability']
            Scene = env['sc.scene']
            caps = Cap.search([('key', 'in', cap_keys), ('is_test', '=', True)])
            scenes = Scene.search([('code', 'in', scene_codes), ('is_test', '=', True)])
            cap_count = len(caps)
            scene_count = len(scenes)
            scenes.unlink()
            caps.unlink()
            return ok({'deleted_scenes': scene_count, 'deleted_capabilities': cap_count}, status=200)
        result = _apply_pack(env, user, body)
        if not result.get('ok'):
            error = result.get('error') or {}
            return fail(error.get('code') or 'BAD_REQUEST', error.get('message') or 'import failed', details=error.get('details') or {}, http_status=result.get('http_status') or 400)
        data = result.get('data') or {}
        env['sc.scene.audit.log'].create({'event': 'import', 'actor_user_id': user.id, 'payload_diff': data.get('diff_v2') or {}, 'created_at': fields.Datetime.now()})
        return ok(data, status=200)

    def audit_search(self, params):
        self._require_admin()
        env = self.env
        event = (params.get('event') or '').strip()
        domain = []
        if event:
            domain.append(('event', '=', event))
        logs = env['sc.scene.audit.log'].search(domain, order='created_at desc, id desc', limit=200)
        data = [{'event': log.event, 'actor_user_id': log.actor_user_id.id if log.actor_user_id else None, 'scene_id': log.scene_id.id if log.scene_id else None, 'version_id': log.version_id.id if log.version_id else None, 'created_at': log.created_at, 'payload_diff': log.payload_diff or {}} for log in logs]
        return ok({'items': data, 'count': len(data)}, status=200)
