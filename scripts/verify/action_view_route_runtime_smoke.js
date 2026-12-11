#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(
  ROOT,
  'frontend/apps/web/src/app/runtime/actionViewRouteRuntime.ts',
);

function loadRuntime(sourcePath = SOURCE) {
  const source = fs.readFileSync(sourcePath, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  const sandbox = {
    module,
    URLSearchParams,
    exports: module.exports,
    require: (name) => {
      if (name.endsWith('navigationContext')) {
        return { pickContractNavQuery: (_current, patch) => ({ ...patch }) };
      }
      if (name.endsWith('workspaceContext')) {
        return { stripWorkspaceContext: (query) => ({ ...(query || {}) }) };
      }
      if (name.endsWith('actionViewGroupWindowRuntime')) {
        return { serializeGroupPageOffsets: () => '' };
      }
      if (name.endsWith('contracts/v2/pageEntry')) {
        return {
          buildPageRouteTarget: (sceneKey, query = {}) => ({
            name: 'page',
            params: { sceneKey },
            query,
          }),
        };
      }
      throw new Error(`unexpected require: ${name}`);
    },
  };
  vm.runInNewContext(transpiled, sandbox, { filename: sourcePath });
  return module.exports;
}

function assertDeepEqual(actual, expected, label) {
  const actualJson = JSON.stringify(actual);
  const expectedJson = JSON.stringify(expected);
  if (actualJson !== expectedJson) {
    throw new Error(`${label}: expected ${expectedJson}, got ${actualJson}`);
  }
}

function main() {
  const runtime = loadRuntime();
  const activityQuery = loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/activityRuntimeQuery.ts'));
  const normalize = activityQuery.normalizeActivityRuntimeRouteQuery;
  if (typeof normalize !== 'function') {
    throw new Error('normalizeActivityRuntimeRouteQuery must be exported');
  }

  assertDeepEqual(
    normalize({
      search: '  abc  ',
      active_filter: 'active',
      saved_filter: 'mine',
      group_by: 'project_id',
      group_sort: 'DESC',
      group_page: ['  a:1 ', '', 'b:2'],
      ignored: 'drop',
    }),
    {
      search: 'abc',
      active_filter: 'active',
      saved_filter: 'mine',
      group_by: 'project_id',
      group_sort: 'DESC',
      group_page: ['a:1', 'b:2'],
    },
    'whitelist and trim route query',
  );

  assertDeepEqual(
    normalize({
      q: '  free text ',
      active_filter: 'deleted',
      group_sort: 'sideways',
      group_offset: 5,
      group_fp: ' fp ',
    }),
    {
      q: 'free text',
      group_offset: '5',
      group_fp: 'fp',
    },
    'drop invalid active filter and group sort',
  );

  assertDeepEqual(
    normalize({
      search: '',
      group_collapsed: [' ', 'group-a'],
      group_wid: null,
      group_wdg: undefined,
      group_wik: ' key ',
    }),
    {
      group_collapsed: ['group-a'],
      group_wik: 'key',
    },
    'drop empty scalar and array values',
  );

  const query = normalize({
    field_filter: '{"field":"name","value":"北区"}',
    order: 'name asc',
    list_offset: 40,
    group_by_cleared: true,
    preset_filter: 'ready',
    context_raw: '{"company_id":9}',
    menu_id: 12,
    record_id: 99,
    preview_token: 'not-retained',
    q: { not: 'a scalar' },
  });
  assertDeepEqual(query, {
    order: 'name asc',
    field_filter: '{"field":"name","value":"北区"}',
    preset_filter: 'ready',
    list_offset: '40',
    group_by_cleared: 'true',
  }, 'keep route presentation state and exclude route identity and authority');
  assertDeepEqual(activityQuery.readActivityListOffset(['40', '20']), 40, 'restore the active page offset');
  assertDeepEqual(activityQuery.readActivityListOffset('invalid'), 0, 'malformed pagination never sends a non-finite offset');
  const restored = activityQuery.mergeActivityRuntimeRouteQuery(
    '/p/project.list?record_id=17&order=id+desc#notes#part',
    { ...query, record_id: '99', preview_token: 'not-retained' },
  );
  assertDeepEqual(restored,
    '/p/project.list?record_id=17&order=name+asc&field_filter=%7B%22field%22%3A%22name%22%2C%22value%22%3A%22%E5%8C%97%E5%8C%BA%22%7D&preset_filter=ready&list_offset=40&group_by_cleared=true#notes#part',
    'restore only runtime fields while preserving record identity and the complete fragment');
  assertDeepEqual(normalize({ view_mode: 'form', group_sort: 'invalid' }), undefined, 'a query without runtime state produces no snapshot');

  assertDeepEqual(
    runtime.buildScenePageRouteTarget({
      sceneKey: 'portal.user_admin',
      query: { record_id: '16', render_profile: 'edit' },
    }),
    {
      name: 'page',
      params: { sceneKey: 'portal.user_admin' },
      query: { record_id: '16', render_profile: 'edit' },
    },
    'continue processing keeps the effective Scene identity and record context',
  );

  console.log('[action_view_route_runtime_smoke] PASS');
}

main();
