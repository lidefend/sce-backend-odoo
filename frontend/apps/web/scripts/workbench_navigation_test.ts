import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  projectWorkbenchTiles,
  resolveWorkbenchBlockAction,
  WORKBENCH_TILE_ACTION,
  WORKBENCH_TILES_SOURCE,
} from '../src/app/action_runtime/workbenchNavigation';
import type { PageBlockActionEvent, PageOrchestrationContract } from '../src/app/pageOrchestration';

const query = { preset: 'published-filter' };
const scope = { available: ['projects.read'], catalog: {}, query, unavailableLabel: '入口不可用' };
const event = {
  actionKey: WORKBENCH_TILE_ACTION,
  zoneKey: 'primary',
  blockKey: 'workbench.tiles',
  item: { tile_key: 'projects', scene_key: 'other', route: '/other', query: { preset: 'event-filter' } },
};
const contract: PageOrchestrationContract = {
  page: { global_actions: [{ key: 'refresh_page' }] },
  zones: [{
    key: 'primary',
    blocks: [{
      key: 'workbench.tiles',
      block_type: 'entry_grid',
      data_source: WORKBENCH_TILES_SOURCE,
    }, {
      key: 'workbench.header',
      block_type: 'record_summary',
      actions: [{ key: 'open_menu' }],
    }],
  }],
};

test('tile events carry identity and resolve only the published target and workspace query', () => {
  const { targets } = projectWorkbenchTiles([{ key: 'projects', payload: { scene_key: 'projects.workspace' } }], scope);
  const selected = resolveWorkbenchBlockAction(contract, event);
  assert.deepEqual(selected, { kind: 'tile', key: 'projects' });
  assert.deepEqual(targets.get(selected!.key), {
    name: 'page',
    params: { sceneKey: 'projects.workspace' },
    query,
  });
  assert.equal(targets.has('unknown'), false);
});

test('entry grid row dispatch requires the published zone, block, data source, action and tile key', () => {
  const invalidEvents: Partial<PageBlockActionEvent>[] = [
    { zoneKey: 'unknown' },
    { blockKey: 'unknown' },
    { blockKey: 'workbench.header' },
    { actionKey: 'refresh_page' },
    { item: { key: 'projects', scene_key: 'projects.workspace' } },
  ];
  for (const changes of invalidEvents) {
    assert.equal(resolveWorkbenchBlockAction(contract, { ...event, ...changes }), null);
  }
  const altered = structuredClone(contract);
  const tileBlock = altered.zones![0].blocks![0];
  tileBlock.data_source = 'other';
  assert.equal(resolveWorkbenchBlockAction(altered, event), null);
  tileBlock.data_source = WORKBENCH_TILES_SOURCE;
  tileBlock.payload = { enabled: false };
  assert.equal(resolveWorkbenchBlockAction(altered, event), null);
});

test('global and block header actions use their own published declarations', () => {
  const global = { actionKey: 'refresh_page', zoneKey: '', blockKey: '', target: { path: '/other' } };
  const block = { actionKey: 'open_menu', zoneKey: 'primary', blockKey: 'workbench.header', item: {} };
  assert.deepEqual(resolveWorkbenchBlockAction(contract, global), { kind: 'action', key: 'refresh_page' });
  assert.deepEqual(resolveWorkbenchBlockAction(contract, block), { kind: 'action', key: 'open_menu' });
  assert.equal(resolveWorkbenchBlockAction(contract, { ...global, actionKey: 'open_menu' }), null);
  assert.equal(resolveWorkbenchBlockAction(contract, { ...block, actionKey: 'refresh_page' }), null);
  assert.equal(resolveWorkbenchBlockAction({}, global), null);
});

test('ungranted and explicitly denied tiles remain read only even with declared targets', () => {
  const { rows, targets } = projectWorkbenchTiles([
    { key: 'ungranted', payload: { scene_key: 'projects.workspace' }, required_capabilities: ['projects.edit'] },
    { key: 'denied', payload: { scene_key: 'projects.workspace' }, allowed: false, reason: '当前账号不可打开' },
    { key: 'granted', route: '/my-work', required_capabilities: ['projects.read'], allowed: true },
  ], scope);
  assert.deepEqual(rows.map((row) => row.actionable), [false, false, true]);
  assert.match(rows[0].hint, /projects.edit/);
  assert.equal(rows[1].hint, '当前账号不可打开');
  assert.deepEqual([...targets], [['granted', { path: '/my-work', query }]]);
});

test('missing or duplicate identities and unavailable destinations stay out of the target index', () => {
  const { rows, targets } = projectWorkbenchTiles([
    { key: 'duplicate', route: '/my-work' },
    { key: 'duplicate', route: '/overview' },
    { route: '/my-work' },
    { key: 'absent', payload: { action_id: 12 } },
    { key: 'external', route: '//example.com' },
    { key: 'invalid-scene', payload: { scene_key: '/p/' } },
  ], scope);
  assert.equal(targets.size, 0);
  assert.equal(new Set(rows.map((row) => row.id)).size, rows.length);
  assert.ok(rows.every((row) => !row.actionable && row.hint === scope.unavailableLabel));
});

test('an explicit record entry keeps the published record identity and read-only intent', () => {
  const { targets } = projectWorkbenchTiles([{
    key: 'record',
    payload: {
      scene_key: 'projects.workspace',
      record_entry: { model: 'project.project', record_id: 21, entry_intent: 'explicit_readonly' },
    },
  }], scope);
  assert.deepEqual(targets.get('record'), {
    name: 'page',
    params: { sceneKey: 'projects.workspace' },
    query: { ...query, record_id: 21, render_profile: 'readonly' },
  });
});
