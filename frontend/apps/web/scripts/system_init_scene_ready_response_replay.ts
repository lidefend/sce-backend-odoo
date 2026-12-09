import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { decodeSystemInitResponse } from '../src/app/systemInitContract.ts';

const inputPath = String(process.env.SYSTEM_INIT_REPLAY_INPUT || '').trim();
const summaryPath = String(process.env.SYSTEM_INIT_REPLAY_SUMMARY || '').trim();
assert(inputPath, 'SYSTEM_INIT_REPLAY_INPUT is required');

const captured = JSON.parse(readFileSync(inputPath, 'utf8')) as {
  schema?: string;
  database?: string;
  roles?: Array<{
    role_key?: string;
    user_xmlid?: string;
    user_id?: number;
    company_id?: number;
    data?: unknown;
  }>;
};
assert.equal(captured.schema, 'system-init-scene-ready-runtime-replay/v1');
assert(
  /^sc_test_[a-f0-9]{12}_[a-f0-9]{12}$/.test(String(captured.database || '')),
  'runtime replay must use the registered disposable local.test database',
);
assert(Array.isArray(captured.roles), 'captured roles must be an array');

const expectedRoles = [
  'administrator',
  'project_manager',
  'restricted_project_user',
];
assert.deepEqual(
  captured.roles?.map((row) => row.role_key),
  expectedRoles,
  'runtime replay must cover the declared role set',
);

const summary = captured.roles!.map((capture) => {
  const decoded = decodeSystemInitResponse(capture.data);
  const ready = decoded.scene_ready_contract as {
    active_scene_key?: string;
    scenes?: Array<{ scene?: { key?: string }; page?: { scene_key?: string } }>;
    meta?: { scene_count?: number };
  };
  const scenes = Array.isArray(ready?.scenes) ? ready.scenes : [];
  const sceneKeys = scenes.map((row) => String(row.scene?.key || row.page?.scene_key || '').trim());
  assert(sceneKeys.every(Boolean), `${capture.role_key}: every Scene row must retain identity`);
  assert.equal(new Set(sceneKeys).size, sceneKeys.length, `${capture.role_key}: duplicate Scene identity`);
  assert.equal(
    ready.meta?.scene_count,
    scenes.length,
    `${capture.role_key}: scene_count must equal delivered Scene rows`,
  );
  const activeSceneKey = String(ready.active_scene_key || '').trim();
  assert(
    !activeSceneKey || sceneKeys.includes(activeSceneKey),
    `${capture.role_key}: active_scene_key must reference a delivered Scene`,
  );
  assert.equal(decoded.user?.id, capture.user_id, `${capture.role_key}: decoded user identity drift`);
  assert.equal(
    decoded.navigation.route_authority.principal_scope.user_id,
    capture.user_id,
    `${capture.role_key}: route authority principal drift`,
  );
  assert.equal(
    decoded.navigation.route_authority.principal_scope.company_id,
    capture.company_id,
    `${capture.role_key}: route authority company drift`,
  );
  return {
    role_key: capture.role_key,
    user_xmlid: capture.user_xmlid,
    user_id: capture.user_id,
    company_id: capture.company_id,
    scene_count: scenes.length,
    active_scene_key: activeSceneKey,
  };
});

if (summaryPath) {
  writeFileSync(summaryPath, `${JSON.stringify({
    schema: 'system-init-scene-ready-decoder-replay/v1',
    status: 'pass',
    roles: summary,
  }, null, 2)}\n`);
}
console.log(`[system_init_scene_ready_response_replay] PASS roles=${summary.length}`);
