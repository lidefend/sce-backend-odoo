import assert from 'node:assert/strict';
import test from 'node:test';
import { permitsInventoryRequest as allow } from './bootstrap_inventory_policy.mjs';
test('activation journey permits only the exact captured company and scenario', () => {
  const scope = { company_id: 7, scene_key: 'project.management' };
  const params = { ...scope, enablement_scope: 'business.v1', enabled: true };
  const request = value => ({ intent: 'scenario.activation.set', params: value });
  assert.equal(allow('POST', '/api/v1/intent', request(params), true), false);
  for (const enabled of [true, false]) assert.equal(allow('POST', '/api/v1/intent', request({ ...params, enabled }), true, scope), true);
  for (const delta of [{ company_id: 8 }, { scene_key: 'other' }, { enablement_scope: 'scene_entry.v1' }, { enabled: 'false' }]) {
    assert.equal(allow('POST', '/api/v1/intent', request({ ...params, ...delta }), true, scope), false);
  }
});
test('known startup and read intents permitted', () => {
  for (const intent of ['login', 'system.init', 'ui.contract.v2', 'my.work.summary', 'user.view.preference.get', 'ui.business_config.coverage.scan']) assert.equal(allow('POST', '/api/v1/intent', { intent }), true);
});
test('registered non-mutating data operations permitted', () => {
  for (const op of ['read', 'list', 'default_get']) assert.equal(allow('POST', '/api/v1/intent', { intent: 'api.data', params: { op } }), true);
  for (const op of ['create', 'write', 'unlink', 'execute', undefined]) assert.equal(allow('POST', '/api/v1/intent', { intent: 'api.data', params: { op } }), false);
});
test('unknown and configuration intents fail closed', () => {
  for (const intent of ['ui.business_config.change_set.stage', 'ui.business_config.change_set.discard', 'ui.business_config.change_set.open', 'ui.business_config.change_set.validate', 'ui.business_config.coverage.bootstrap_missing', 'ui.business_config.coverage.bootstrap_list_search', 'bootstrap', 'new.intent']) assert.equal(allow('POST', '/api/v1/intent', { intent }), false);
});
test('non-intent API and wrong HTTP methods denied', () => {
  assert.equal(allow('POST', '/api/write', { intent: 'system.init' }), false);
  assert.equal(allow('GET', '/api/v1/intent', { intent: 'system.init' }), false);
});
test('wrapped envelope is checked by the same policy', () => {
  assert.equal(allow('POST', '/api/v1/intent', { params: { intent: 'system.init' } }), true);
  assert.equal(allow('POST', '/api/v1/intent', { params: { intent: 'api.data', params: { op: 'write' } } }), false);
});

test('navigation telemetry requires the explicit candidate journey mode', () => {
  assert.equal(allow('POST', '/api/v1/intent', { intent: 'usage.track' }), false);
  assert.equal(allow('POST', '/api/v1/intent', { intent: 'usage.track' }, true), true);
  assert.equal(allow('POST', '/api/v1/intent', { intent: 'api.data', params: { op: 'write' } }, true), false);
});

test('anonymous contract GET is the only additional public API read', () => {
  assert.equal(allow('GET', '/api/v1/auth/page-contracts', null), true);
  assert.equal(allow('POST', '/api/v1/auth/page-contracts', {}), false);
  assert.equal(allow('GET', '/api/v1/auth/activation/start', null), false);
});

test('configuration resume may read but cannot create a fresh draft', () => {
  const request = params => ({ intent: 'ui.business_config.change_set.open', params });
  assert.equal(allow('POST', '/api/v1/intent', request({resume_only:true})), true);
  for (const params of [{}, {resume_only:false}, {resume_only:'true'}, {resume_only:true,fresh:true}]) assert.equal(allow('POST', '/api/v1/intent', request(params)), false);
});

test('menu panel read does not allow menu writes', () => {
  assert.equal(allow('POST', '/api/v1/intent', {intent:'ui.menu_config.panel.get'}), true);
  for (const intent of ['ui.menu_config.panel.set','ui.menu_config.entry.create','ui.menu_config.entry.delete','ui.menu_config.rollback']) assert.equal(allow('POST','/api/v1/intent',{intent}),false);
});

test('menu versions read never authorizes rollback', () => {
  assert.equal(allow('POST','/api/v1/intent',{intent:'ui.menu_config.versions'}),true);
  for (const key of ['allow_bootstrap','allowBootstrap','bootstrap']) assert.equal(allow('POST','/api/v1/intent',{intent:'ui.menu_config.versions',params:{[key]:true}}),false);
  for (const intent of ['ui.menu_config.rollback','ui.menu_config.menu.create','ui.menu_config.menu.delete']) assert.equal(allow('POST','/api/v1/intent',{intent}),false);
});

test('capability catalog read does not permit sibling mutations or alternate transports', () => {
  const intent = 'product.configuration.capability.catalog';
  for (const body of [{ intent }, { params: { intent } }]) {
    assert.equal(allow('POST', '/api/v1/intent', body), true);
    assert.equal(allow('GET', '/api/v1/intent', body), false);
    assert.equal(allow('POST', '/api/write', body), false);
  }
  for (const intent of ['product.configuration.capability.write', 'product.configuration.capability.catalog.update', 'ui.menu_config.save']) {
    assert.equal(allow('POST', '/api/v1/intent', { intent }), false);
    assert.equal(allow('POST', '/api/v1/intent', { params: { intent } }), false);
  }
});

test('initialization observation reads catalogs without enabling scenes', () => {
  for (const intent of ['scenario.activation.catalog.get', 'enterprise.initialization.catalog.get', 'enterprise.initialization.domain.get', 'workspace.scenario.projection.get']) assert.equal(allow('POST', '/api/v1/intent', { intent }), true);
  for (const intent of ['scenario.activation.set', 'enterprise.readiness.diagnosis.get', 'enterprise.readiness.diagnosis.set']) assert.equal(allow('POST', '/api/v1/intent', { intent }), false);
});


test('company form timeline read never permits collaboration mutations', () => {
  for (const intent of ['chatter.timeline', 'chatter.events.poll', 'chatter.followers.list']) assert.equal(allow('POST', '/api/v1/intent', { intent }), true);
  for (const intent of ['chatter.post', 'chatter.unlink', 'chatter.message.delete', 'chatter.activity.create', 'chatter.followers.update']) {
    assert.equal(allow('POST', '/api/v1/intent', { intent }), false);
  }
});
