#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(ROOT, 'frontend/apps/web/src/app/navigationContext.ts');
const cache = new Map();

function loadRuntime(sourcePath = SOURCE) {
  if (cache.has(sourcePath)) return cache.get(sourcePath);
  const source = fs.readFileSync(sourcePath, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  cache.set(sourcePath, module.exports);
  const localRequire = (request) => {
    if (request.startsWith('.')) {
      const unresolved = path.resolve(path.dirname(sourcePath), request);
      const target = unresolved.endsWith('.ts') ? unresolved : `${unresolved}.ts`;
      return loadRuntime(target);
    }
    return require(request);
  };
  vm.runInNewContext(transpiled, { module, exports: module.exports, require: localRequire }, { filename: sourcePath });
  return module.exports;
}

function assertDeepEqual(actual, expected, label) {
  const stable = (value) => {
    if (Array.isArray(value)) return value.map(stable);
    if (!value || typeof value !== 'object') return value;
    return Object.keys(value).sort().reduce((out, key) => {
      out[key] = stable(value[key]);
      return out;
    }, {});
  };
  const actualJson = JSON.stringify(stable(actual));
  const expectedJson = JSON.stringify(stable(expected));
  if (actualJson !== expectedJson) {
    throw new Error(`${label}: expected ${expectedJson}, got ${actualJson}`);
  }
}

function main() {
  const runtime = loadRuntime();
  const taxonomy = loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/routeStateTaxonomy.ts'));
  assertDeepEqual(
    runtime.pickContractNavQuery({
      scene: 'projects.ledger',
      scene_key: 'projects.ledger',
      scene_label: '项目台账',
      menu_id: '12',
      action_id: '34',
      domain_raw: '[]',
      context_raw: '{}',
      return_url: '/s/projects.ledger',
    }),
    {
      menu_id: '12',
      action_id: '34',
      scene_key: 'projects.ledger',
      domain_raw: '[]',
      context_raw: '{}',
      return_url: '/s/projects.ledger',
    },
    'native navigation carries scene identity while execution context is preserved',
  );
  assertDeepEqual(
    runtime.pickContractNavQuery({
      search: 'risk',
      group_by: 'state',
      group_offset: '8',
      group_fp: 'fingerprint',
      list_offset: '40',
      record_id: '17',
      render_profile: 'readonly',
      company_id: '9',
      focus_step: '2',
      open_list_search: '1',
      unknown_parameter: 'drop',
    }),
    { search: 'risk', group_by: 'state' },
    'cross-scene navigation keeps model query intent but excludes page position, identity, authorization, transient and unknown keys',
  );
  assertDeepEqual(
    runtime.pickCurrentPageContractNavQuery({
      search: 'risk',
      record_id: '17',
      render_profile: 'readonly',
      view_id: '31',
      group_offset: '8',
      group_fp: 'fingerprint',
      list_offset: '40',
      company_id: '9',
      focus_step: '2',
    }, { render_profile: 'edit' }),
    {
      search: 'risk',
      record_id: '17',
      render_profile: 'edit',
      view_id: '31',
      group_offset: '8',
      group_fp: 'fingerprint',
      list_offset: '40',
    },
    'same-page patches preserve declared page identity without restoring authorization facts',
  );
  assertDeepEqual(
    runtime.contractActionCarryQuery({
      hud: '1',
      search: 'risk',
      record_id: '17',
      company_id: '9',
    }, { currentModel: 'project.project', targetModel: 'project.task' }),
    { hud: '1' },
    'cross-model navigation carries only the declared shell state',
  );

  assertDeepEqual(taxonomy.routeStateDefinition('search'), {
    category: 'user_query',
    activitySnapshot: true,
    carry: 'same_model',
  }, 'query state has one declared persistence and carry policy');
  assertDeepEqual(taxonomy.routeStateDefinition('group_wid'), {
    category: 'internal_window_validation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  }, 'grouped-window identity is classified as internal state cleared on context changes');
  assertDeepEqual(taxonomy.routeStateDefinition('company_id'), undefined,
    'company authorization facts are not URL state');
  assertDeepEqual(taxonomy.routeStateDefinition('focus_step'), undefined,
    'temporary focus state is not URL state');
  assertDeepEqual(taxonomy.routeStateDefinition('open_list_search'), undefined,
    'temporary panel expansion is not URL state');

  console.log('[navigation_context_smoke] PASS');
}

main();
