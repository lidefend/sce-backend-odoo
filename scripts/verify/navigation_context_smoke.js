#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(ROOT, 'frontend/apps/web/src/app/navigationContext.ts');

function loadRuntime() {
  const source = fs.readFileSync(SOURCE, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(transpiled, { module, exports: module.exports }, { filename: SOURCE });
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

  console.log('[navigation_context_smoke] PASS');
}

main();
