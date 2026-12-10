import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

import {
  permitsContractV2SnapshotReuse,
  requiresContractV2EtagRevalidation,
  supportsContractV2CollectionEtagRevalidation,
} from '../src/app/contracts/v2/runtime';
import { createContractV2Store, resolveContractV2RuntimePolicy } from '../src/app/contracts/v2/store';
import { projectContractV2PageRendererView } from '../src/app/contracts/v2/pageRendererProjection';
import type { ContractV2RuntimeContract } from '../src/app/contracts/v2/types';
import { resolveContractFormReadContext } from '../src/pages/contractForm/contractRuntimeVm';

function runtime(cachePolicy: ContractV2RuntimeContract['cachePolicy']): ContractV2RuntimeContract {
  return {
    patchStrategy: 'incremental',
    cachePolicy,
    optimistic: false,
    lazyContainer: [],
    virtualization: {},
    retryPolicy: { maxRetries: 1 },
  };
}

assert.equal(permitsContractV2SnapshotReuse(runtime('snapshot')), true);
assert.equal(permitsContractV2SnapshotReuse(runtime('etag')), false);
assert.equal(permitsContractV2SnapshotReuse(runtime('none')), false);
assert.equal(requiresContractV2EtagRevalidation(runtime('snapshot')), false);
assert.equal(requiresContractV2EtagRevalidation(runtime('etag')), true);
assert.equal(requiresContractV2EtagRevalidation(runtime('none')), false);
const collectionSnapshot = {
  runtimeContract: runtime('etag'),
  meta: { etag: 'upc-v2-sha256-collection' },
  pageInfo: { viewType: 'list', model: 'x.project' },
  nativeActionContract: {
    identity: { actionType: 'ir.actions.act_window', actionId: 31, model: 'x.project' },
    viewSet: {
      activeViewType: 'tree',
      orderedViews: [{
        viewType: 'tree',
        viewId: 41,
        surfaceRole: 'collection',
        projectionStatus: 'ready',
        rendererStatus: 'ready',
        selectable: true,
      }],
    },
  },
} as never;
assert.equal(
  supportsContractV2CollectionEtagRevalidation(collectionSnapshot, {
    actionId: 31,
    viewType: 'list',
    viewId: 41,
    hasConfigurationPreview: false,
  }),
  true,
);
assert.equal(
  supportsContractV2CollectionEtagRevalidation(collectionSnapshot, {
    actionId: 31,
    viewType: 'list',
    hasConfigurationPreview: true,
  }),
  false,
  'preview context never enters local collection reuse',
);
const clientSource = fs.readFileSync(
  path.resolve('frontend/apps/web/src/app/contracts/v2/client.ts'),
  'utf8',
);
assert.match(clientSource, /permitsContractV2SnapshotReuse/);
assert.match(clientSource, /requiresContractV2EtagRevalidation/);
assert.match(clientSource, /supportsContractV2CollectionEtagRevalidation/);
assert.match(clientSource, /permitsContractV2SnapshotReuse\(result\.snapshot\.runtimeContract\)/);
assert.match(clientSource, /requiresContractV2EtagRevalidation\(result\.snapshot\.runtimeContract\)/);
assert.match(clientSource, /headers: \{ 'If-None-Match': ifNoneMatch \}/);
assert.match(clientSource, /kind: 'notModified', traceId: response\.traceId/);
assert.doesNotMatch(clientSource, /cachePolicy === 'etag'/);

const validCollaboration = {
  user_search_intent: 'collaboration.users.search',
  chatter: {
    enabled: true,
    label: '协作日志',
    fields: ['message_follower_ids', 'activity_ids', 'message_ids'],
    features: { message: true, note: true, activity: true, follower: true },
    actions: [
      {
        key: 'chatter_log_note',
        label: '记录备注',
        kind: 'chatter',
        level: 'chatter',
        selection: 'none',
        intent: 'note',
        payload: { mode: 'note', execute_intent: 'chatter.post' },
      },
      {
        key: 'chatter_schedule_activity',
        label: '活动',
        kind: 'chatter',
        level: 'chatter',
        selection: 'none',
        intent: 'activity',
        payload: {
          mode: 'activity',
          execute_intent: 'chatter.activity.schedule',
          activity_type_xmlid: 'mail.mail_activity_data_todo',
          fields: [
            { name: 'summary', label: '摘要', type: 'char', required: true },
            { name: 'date_deadline', label: '截止日期', type: 'date', required: false },
            { name: 'note', label: '备注', type: 'text', required: false },
          ],
        },
      },
    ],
  },
  attachments: {
    enabled: true,
    label: '附件',
    field: 'attachment_ids',
    upload: { intent: 'file.upload', enabled: true, max_bytes: 5242880, accepted_types: [] },
    download: { intent: 'file.download', enabled: true },
    ui_labels: { label: '附件', upload: '上传附件', download: '下载' },
  },
  followers: {
    enabled: true,
    label: '关注者',
    list_intent: 'chatter.followers.list',
    update_intent: 'chatter.followers.update',
    actions: {
      follow: { label: '关注', enabled: true },
      unfollow: { label: '取消关注', enabled: true },
    },
  },
  timeline: {
    enabled: true,
    intent: 'chatter.timeline',
    include_audit: true,
    page_size: 40,
    scopes: ['activity', 'todo', 'attachments', 'audit'],
    default_scope: 'activity',
  },
  events: {
    enabled: true,
    mode: 'poll',
    intent: 'chatter.events.poll',
    interval_ms: 15000,
    initial_cursor: 0,
    pause_when_hidden: true,
    signal_kind: 'timeline_refresh',
  },
  sourceAuthority: {
    kind: 'ui_contract_v2_collaboration_projection',
    authorities: ['mail.thread', 'mail.followers', 'mail.activity', 'ir.attachment', 'ir.rule', 'bus.bus', 'extension_hook'],
    projection_only: true,
    rebuildable: true,
    no_business_fact_authority: true,
    runtime_carrier: 'ui.contract.v2.collaboration',
  },
} as const;

const runtimePayload = {
  ...runtime('snapshot'),
  renderStrategy: 'incremental',
  hydration: { mode: 'eager' },
  patchOperations: ['replace'],
  tracePolicy: { level: 'full' },
  complexityBudget: { fields: 100 },
  aiEnvelope: { mode: 'suggestion', executable: false, allowed: false, capabilities: [] },
  interactionMode: 'form',
  actionTarget: 'record',
  collaboration: validCollaboration,
  businessWorkspace: { enabled: true },
  businessActions: [{ action: 'submit' }],
  deliveryProfile: 'full',
  intakeAutosave: { enabled: true },
  fieldSemantics: { amount: { semanticType: 'money' } },
  validationRules: [{ field: 'amount', required: true }],
  governance: { owner: 'platform' },
  recordVersionPolicy: { mode: 'etag' },
};
const fakeStore = { snapshot: { runtimeContract: runtimePayload } } as never;
const projected = resolveContractV2RuntimePolicy(fakeStore);
for (const [key, value] of Object.entries(runtimePayload)) {
  assert.deepEqual(projected[key], value, `runtime policy field ${key} must survive store projection`);
}

const inactiveActionStore = {
  snapshot: {
    dataContract: {
      dataMeta: {
        sourceContext: {
          context: { active_test: false, sc_runtime_user_management: true },
        },
      },
    },
  },
} as never;
assert.deepEqual(
  resolveContractFormReadContext(inactiveActionStore),
  { active_test: false, sc_runtime_user_management: true },
  'an explicit false from the server-projected action context reaches record reads',
);
assert.deepEqual(
  resolveContractFormReadContext({ snapshot: { dataContract: { dataMeta: {} } } } as never),
  {},
  'an action without active_test keeps the api.data default filtering behavior',
);

console.log('contract v2 runtime policy: PASS cases=6 fields=23');

// A preview has no published contract row. Its explicit provenance must survive
// decoding without granting the same zero-ID exception to published sources.
const { decodeContractV2Snapshot } = await import('../src/app/contracts/v2/schema');
const { CONTRACT_V2_CLIENT_CAPABILITIES } = await import('../src/app/contracts/v2/clientCapabilities');
assert.deepEqual(
  CONTRACT_V2_CLIENT_CAPABILITIES.filter((item) => item.startsWith('view.')),
  [
    'view.tree.v1',
    'view.kanban.v1',
    'view.form.v1',
    'view.pivot.v1',
    'view.graph.v1',
    'view.calendar.v1',
    'view.gantt.v1',
    'view.hierarchy.v1',
    'view.activity.v1',
    'view.dashboard.v1',
  ],
  'the client declares every registered action-surface renderer it can execute or fall back',
);
console.log('[contract_v2_runtime_policy_test] native action view capabilities cases=1 passed');

const previewSnapshot = {
  pageInfo: { pageId: 'preview.form', sceneKey: 'preview.form', pageName: 'Preview', model: 'x.preview',
    viewType: 'form', layoutType: 'form', renderMode: 'governed', contractVersion: '2.7.0', clientType: 'web_pc' },
  sceneEnvelope: {
    schemaVersion: '1.0.0',
    admission: { mode: 'scene', reasonCode: 'SCENE_DECLARATION_VALID' },
    identity: {
      key: 'entry.test.preview',
      organization: 'atomic',
      definitionSha256: 'a'.repeat(64),
      sourceAuthority: 'effective_scene_declaration',
    },
    nativeTarget: {
      actionId: 796,
      menuId: 379,
      model: 'x.preview',
      viewType: 'form',
      route: '/s/entry.test.preview',
    },
    context: { companyId: 10, allowedCompanyIds: [10] },
    composition: { fingerprint: 'b'.repeat(64), providerRefs: [] },
  },
  layoutContract: { pageId: 'preview.form', layoutType: 'form', adaptMode: 'pc', containerTree: [], layoutHints: {} },
  statusContract: { globalStatus: { pageVisible: true, pageAuth: 'read' }, containerStatus: [], widgetStatus: [], buttonStatus: [], selectorStatus: [] },
  actionContract: { actionRuleList: [], dependencyGraph: {} },
  dataContract: { mainData: {}, tableRows: {}, relationRows: {}, dictData: {}, pagination: {}, dataSource: {}, dataMeta: {} },
  runtimeContract: runtime('none'),
  meta: { etag: 'test', snapshotId: 'test', traceId: 'test', requestId: 'test', sourceType: 'test',
    lifecycle: {
      lifecycleVersion: '1', stage: 'sealed',
      definition: { schemaId: 'v2', schemaVersion: '2.7.0', schemaSha256: 'schema', contractVersion: '2.7.0', normativeStatus: 'active' },
      generation: { generator: 'test', generatorVersion: '1', sourceType: 'test', sourceSha256: 'source' },
      runtime: { requestId: 'test', traceId: 'test', clientType: 'web_pc', traceSource: 'test' },
      integrity: { algorithm: 'sha256', contractSha256: 'contract' }, authority: {},
    } },
  formStructureContract: {
    source: 'ui.contract.v2.form_structure_contract', structureVersion: '1.1', model: 'x.preview', viewType: 'form',
    mode: 'native_structured_form', presentationMode: 'task',
    structureSource: 'native_view', structureAuthority: 'container_tree',
    objectProfile: { model: 'x.preview', kind: 'business_form', factAuthority: 'business_object_model_and_view' },
    navigation: { title: 'Preview' }, slots: [], fieldRoles: {},
    sourceAuthority: { kind: 'unified_page_contract_v2', runtime_carrier: 'ui.contract.v2.form_structure_contract',
      projection_only: true, no_business_fact_authority: true, governed_form_structure: true,
      governance_source: { source: 'business_view_orchestration', formStructureAuthority: 'native_authority',
        businessConfigContracts: [{ id: 0, name: 'preview:test', source_kind: 'change_set_preview' }] } },
  },
};

const decodedSceneEnvelope = decodeContractV2Snapshot(previewSnapshot).sceneEnvelope;
assert.deepEqual(
  decodedSceneEnvelope?.identity,
  previewSnapshot.sceneEnvelope.identity,
  'the Scene envelope identity must survive the Contract V2 decoder',
);
assert.deepEqual(
  decodedSceneEnvelope?.nativeTarget,
  previewSnapshot.sceneEnvelope.nativeTarget,
  'the Scene native target must remain distinct from pageInfo identity',
);
assert.equal(
  decodedSceneEnvelope?.admission.mode,
  'scene',
  'the decoder must preserve backend Scene admission',
);
const previewWithoutSceneEnvelope = { ...previewSnapshot };
delete previewWithoutSceneEnvelope.sceneEnvelope;
assert.equal(
  decodeContractV2Snapshot(previewWithoutSceneEnvelope).sceneEnvelope,
  undefined,
  'the decoder must not infer a Scene envelope when the backend omits it',
);
console.log('[contract_v2_runtime_policy_test] scene envelope cases=4 passed');

const compositeContractSnapshot = {
  ...previewSnapshot,
  pageInfo: {
    ...previewSnapshot.pageInfo,
    pageId: 'fixture.composite',
    sceneKey: 'fixture.composite',
    pageName: 'Fixture composite',
    viewType: 'dashboard',
    layoutType: 'dashboard',
  },
  layoutContract: {
    ...previewSnapshot.layoutContract,
    layoutType: 'dashboard',
    containerTree: [{
      containerId: 'zone.primary',
      containerType: 'section',
      title: '',
      zone: 'primary',
      styleToken: 'stack',
      span: 24,
      children: [],
      widgetList: [{
        widgetId: 'block.summary',
        widgetType: 'display',
        fieldCode: 'summary',
        label: 'Fixture block',
        span: 12,
        semanticType: 'display',
        capabilities: [],
        componentConfig: { blockType: 'progress_summary', dataSource: 'summary' },
      }],
    }],
  },
  dataContract: {
    ...previewSnapshot.dataContract,
    dataSource: {
      summary: { declared_value: 4 },
    },
  },
  actionContract: {
    actionRuleList: [{
      actionId: 'action.open',
      actionKey: 'open',
      label: 'Open',
      intent: 'ui.contract',
      sourceWidgetId: 'block.summary',
      target: { kind: 'route.path', path: '/a/41' },
      triggerType: 'click',
      targetIds: [],
      dispatchMode: 'server',
      targetScope: 'widget',
      refreshMode: 'partial',
    }, {
      actionId: 'action.refresh',
      actionKey: 'refresh',
      label: 'Refresh',
      intent: 'refresh',
      sourceWidgetId: 'page.root',
      target: { kind: 'page.refresh' },
      triggerType: 'click',
      targetIds: [],
      dispatchMode: 'server',
      targetScope: 'page',
      refreshMode: 'partial',
    }],
    dependencyGraph: {},
  },
} as never;
const projectedComposite = projectContractV2PageRendererView(compositeContractSnapshot);
assert.equal(projectedComposite.contract.zones?.[0]?.blocks?.[0]?.block_type, 'progress_summary');
assert.deepEqual(projectedComposite.datasets.summary, { declared_value: 4 });
assert.deepEqual(
  projectedComposite.contract.zones?.[0]?.blocks?.[0]?.actions,
  [{ key: 'open', label: 'Open', intent: 'ui.contract', target: { kind: 'route.path', path: '/a/41' } }],
  'widget actions retain their declared identity, intent, and target',
);
assert.deepEqual(
  projectedComposite.contract.page?.global_actions,
  [{ key: 'refresh', label: 'Refresh', intent: 'refresh', target: { kind: 'page.refresh' } }],
  'page actions retain their declared identity, intent, and target',
);
assert.throws(
  () => projectContractV2PageRendererView({
    ...compositeContractSnapshot as Record<string, unknown>,
    layoutContract: {
      ...((compositeContractSnapshot as Record<string, unknown>).layoutContract as Record<string, unknown>),
      containerTree: [{
        ...(((compositeContractSnapshot as Record<string, unknown>).layoutContract as Record<string, unknown>).containerTree as Array<Record<string, unknown>>)[0],
        widgetList: [{
          widgetId: 'block.invalid',
          widgetType: 'display',
          fieldCode: 'invalid',
          label: 'Invalid',
          span: 12,
          semanticType: 'display',
          capabilities: [],
          componentConfig: { dataSource: 'summary' },
        }],
      }],
    },
    actionContract: { actionRuleList: [], dependencyGraph: {} },
  } as never),
  /componentConfig\.blockType/,
);
assert.throws(
  () => projectContractV2PageRendererView({
    ...compositeContractSnapshot as Record<string, unknown>,
    sceneEnvelope: undefined,
  } as never),
  /sceneEnvelope\.identity\.key/,
);
assert.throws(
  () => projectContractV2PageRendererView({
    ...compositeContractSnapshot as Record<string, unknown>,
    dataContract: {
      ...((compositeContractSnapshot as Record<string, unknown>).dataContract as Record<string, unknown>),
      dataSource: undefined,
    },
  } as never),
  /dataContract\.dataSource/,
);
const undecorated = JSON.parse(JSON.stringify(compositeContractSnapshot));
undecorated.layoutContract.containerTree[0].widgetList[0].fieldCode = '';
undecorated.actionContract.actionRuleList = [];
assert.throws(
  () => projectContractV2PageRendererView(undecorated as never),
  /fieldCode/,
);
const unknownActionWidget = JSON.parse(JSON.stringify(compositeContractSnapshot));
unknownActionWidget.actionContract.actionRuleList[0].sourceWidgetId = 'block.missing';
assert.throws(
  () => projectContractV2PageRendererView(unknownActionWidget as never),
  /undeclared widget/,
  'an action cannot be silently detached from its declared widget',
);
console.log('[contract_v2_runtime_policy_test] composite page renderer projection cases=8 passed');

const collaborationSnapshot = (collaboration: unknown) => ({
  ...previewSnapshot,
  runtimeContract: {
    ...previewSnapshot.runtimeContract,
    collaboration,
  },
});

const decodedCollaboration = decodeContractV2Snapshot(
  collaborationSnapshot(validCollaboration),
).runtimeContract.collaboration;
assert.deepEqual(decodedCollaboration, validCollaboration);
assert.deepEqual(
  createContractV2Store(decodeContractV2Snapshot(collaborationSnapshot(validCollaboration)))
    .snapshot.runtimeContract.collaboration,
  validCollaboration,
  'every accepted collaboration field survives the normalized store',
);

for (const [label, malformed, expected] of [
  ['unknown root key', { ...validCollaboration, enabled: true }, /enabled is not allowed/],
  [
    'unknown nested key',
    { ...validCollaboration, chatter: { ...validCollaboration.chatter, features: {
      ...validCollaboration.chatter.features,
      email: true,
    } } },
    /features\.email is not allowed/,
  ],
  [
    'missing chatter query',
    { ...validCollaboration, user_search_intent: undefined },
    /user_search_intent is required when chatter is enabled/,
  ],
  [
    'wrong upload intent',
    { ...validCollaboration, attachments: {
      ...validCollaboration.attachments,
      enabled: false,
      upload: { ...validCollaboration.attachments.upload, intent: 'file.download' },
    } },
    /upload\.intent must equal file\.upload/,
  ],
  [
    'disabled follower query still requires its declared intent',
    { ...validCollaboration, followers: {
      ...validCollaboration.followers,
      enabled: false,
      list_intent: 'chatter.feed',
    } },
    /followers\.list_intent must equal chatter\.followers\.list/,
  ],
  [
    'disabled attachment labels still require declared text',
    { ...validCollaboration, attachments: {
      ...validCollaboration.attachments,
      enabled: false,
      ui_labels: { label: '' },
    } },
    /ui_labels\.label must map non-empty string keys/,
  ],
  [
    'wrong timeline intent',
    { ...validCollaboration, timeline: { ...validCollaboration.timeline, intent: 'chatter.feed' } },
    /timeline\.intent must equal chatter\.timeline/,
  ],
  [
    'attachment scope requires attachment contract',
    {
      ...validCollaboration,
      attachments: undefined,
      timeline: {
        ...validCollaboration.timeline,
        scopes: ['activity', 'todo', 'attachments', 'audit'],
      },
    },
    /must not include attachments without an enabled attachments contract/,
  ],
  [
    'default scope must be declared',
    { ...validCollaboration, timeline: { ...validCollaboration.timeline, default_scope: 'audit', scopes: ['activity'] } },
    /timeline\.default_scope must be included in scopes/,
  ],
] as const) {
  assert.throws(() => decodeContractV2Snapshot(collaborationSnapshot(malformed)), expected, label);
}
console.log('[contract_v2_runtime_policy_test] collaboration contract cases=10 passed');
assert.equal(decodeContractV2Snapshot(previewSnapshot).formStructureContract?.sourceAuthority.governance_source.businessConfigContracts?.[0].source_kind, 'change_set_preview');
previewSnapshot.formStructureContract.sourceAuthority.governance_source.businessConfigContracts[0].source_kind = 'published';
assert.throws(() => decodeContractV2Snapshot(previewSnapshot), /positive published ID/);
previewSnapshot.formStructureContract.sourceAuthority.governance_source.businessConfigContracts[0].source_kind = 'change_set_preview';
previewSnapshot.formStructureContract.sourceAuthority.governance_source.businessConfigContracts[0].status = 'published';
assert.equal(
  decodeContractV2Snapshot(previewSnapshot).formStructureContract?.sourceAuthority.governance_source.businessConfigContracts?.[0].status,
  'published',
);
previewSnapshot.formStructureContract.sourceAuthority.governance_source.businessConfigContracts[0].status = 'superseded';
assert.throws(() => decodeContractV2Snapshot(previewSnapshot), /status must be draft, published, or preview/);
previewSnapshot.formStructureContract.sourceAuthority.governance_source.businessConfigContracts[0].status = 'preview';
console.log('[contract_v2_runtime_policy_test] preview provenance cases=4 passed');

const unnamedTree = decodeContractV2Snapshot({ ...previewSnapshot, layoutContract: {
  ...previewSnapshot.layoutContract, containerTree: [{ containerId: 'native.group', containerType: 'group', type: 'group',
    name: '', title: 'Group', span: 24,
    nativeLocator: '/form/group[2]', occurrenceIndex: 2,
    nativeIdentity: {
      schemaVersion: '1.0.0',
      model: 'x.preview',
      viewType: 'form',
      viewId: 1001,
      viewXmlId: 'demo.preview_form',
      viewContentHash: 'a'.repeat(64),
      viewStructureKey: `struct.v1.${'b'.repeat(24)}`,
      crossEnvironmentStable: true,
      kind: 'container',
      name: 'native.group',
      nativeLocator: '/form/group[2]',
      occurrenceIndex: 2,
      sourcePosition: 2,
      occurrenceKey: `occ.v1.${'c'.repeat(24)}`,
      authoritative: true,
      sourceAuthority: { kind: 'ir.ui.view', projectionOnly: true, noBusinessFactAuthority: true },
    },
    children: [], widgetList: [] }],
} }).layoutContract.containerTree;
const { bindNode } = await import('../src/pages/contractForm/boundFormConfiguration');
assert.equal(bindNode(unnamedTree[0]).expected.name, '', 'decode -> designer must preserve the unnamed native occurrence');
console.log('[contract_v2_runtime_policy_test] unnamed node binding cases=1 passed');

const definitionWithVersion = {
  ...previewSnapshot.meta.lifecycle.definition,
  publishedVersionRef: 'ui.business.config.contract:22@2',
};
const attributedSnapshot = decodeContractV2Snapshot({
  ...previewSnapshot,
  meta: {
    ...previewSnapshot.meta,
    lifecycle: { ...previewSnapshot.meta.lifecycle, definition: definitionWithVersion },
  },
});
assert.equal(
  attributedSnapshot.meta.lifecycle.definition.publishedVersionRef,
  'ui.business.config.contract:22@2',
  'a sealed delivery that names its published version must decode it',
);
const unattributedSnapshot = decodeContractV2Snapshot(previewSnapshot);
assert.equal(
  'publishedVersionRef' in unattributedSnapshot.meta.lifecycle.definition,
  false,
  'an unattributed delivery must not gain a published version ref from the decoder',
);
assert.throws(
  () => decodeContractV2Snapshot({
    ...previewSnapshot,
    meta: {
      ...previewSnapshot.meta,
      lifecycle: {
        ...previewSnapshot.meta.lifecycle,
        definition: { ...definitionWithVersion, undeclaredDefinitionField: 'x' },
      },
    },
  }),
  /is not allowed/,
  'an undeclared lifecycle definition field must still fail closed',
);
console.log('[contract_v2_runtime_policy_test] published version ref cases=3 passed');

// The page-level access verdict must be a projection of the contract's own
// statusContract.globalStatus.  A form page is never allowed to discard the
// declared denial and fall back to an unauthorized empty form.
const { resolveContractPageAccessPolicy } = await import('../src/pages/contractForm/accessPolicy');
const forbiddenCreateStore = {
  snapshot: {
    statusContract: {
      globalStatus: { pageVisible: false, pageAuth: 'none', reasonCode: 'FORM_CREATE_NOT_ALLOWED' },
    },
  },
} as never;
const forbiddenPolicy = resolveContractPageAccessPolicy(forbiddenCreateStore);
assert.equal(forbiddenPolicy.mode, 'block', 'a contract-declared page denial must block the form page');
assert.equal(forbiddenPolicy.reasonCode, 'FORM_CREATE_NOT_ALLOWED', 'the contract reason code must survive projection');
assert.equal(forbiddenPolicy.message, '', 'the page must not invent its own denial message');
assert.equal(resolveContractPageAccessPolicy(null).mode, 'allow', 'an absent contract keeps the page unblocked');
assert.equal(
  resolveContractPageAccessPolicy({
    snapshot: { statusContract: { globalStatus: { pageVisible: true, pageAuth: 'none' } } },
  } as never).mode,
  'block',
  'pageAuth:none blocks the page even when pageVisible is not declared false',
);
const authorizedStore = {
  snapshot: { statusContract: { globalStatus: { pageVisible: true, pageAuth: 'edit' } } },
} as never;
const authorizedPolicy = resolveContractPageAccessPolicy(authorizedStore);
assert.equal(authorizedPolicy.mode, 'allow', 'an authorized page keeps rendering');
assert.equal(authorizedPolicy.reasonCode, '', 'an authorized page carries no denial reason');
console.log('[contract_v2_runtime_policy_test] page access policy cases=6 passed');

// Backend-owned page composition declares field ownership and a composition
// class at the snapshot top level.  The runtime decoder must carry both
// without rejecting the snapshot, while their absence must stay non-blocking.
const composedSnapshot = decodeContractV2Snapshot({
  ...previewSnapshot,
  fieldOwnership: { 'field.name': { ownerSlotRef: 'slot:identity', ownerGroupRef: 'group:identity' } },
  pageComposition: { class: 'formal', diagnostics: [], schemaVersion: '2.7.0', permissionSemanticsPreserved: true },
});
assert.deepEqual(
  composedSnapshot.fieldOwnership,
  { 'field.name': { ownerSlotRef: 'slot:identity', ownerGroupRef: 'group:identity' } },
  'field ownership must survive snapshot decoding',
);
assert.equal(composedSnapshot.pageComposition?.class, 'formal', 'page composition class must survive snapshot decoding');
assert.equal(composedSnapshot.pageComposition?.permissionSemanticsPreserved, true, 'permission semantics flag must survive snapshot decoding');
assert.equal(
  decodeContractV2Snapshot(previewSnapshot).fieldOwnership,
  undefined,
  'a snapshot without field ownership must still decode',
);
assert.equal(
  decodeContractV2Snapshot(previewSnapshot).pageComposition,
  undefined,
  'a snapshot without page composition must still decode',
);
console.log('[contract_v2_runtime_policy_test] page composition field ownership cases=3 passed');

// fieldOwnership is also carried inside formStructureContract by the native
// form composition enrichment.  It must decode without the decoder rejecting
// the enclosing structure as an unknown-key snapshot.
const composedFormSnapshot = decodeContractV2Snapshot({
  ...previewSnapshot,
  formStructureContract: {
    ...previewSnapshot.formStructureContract,
    fieldOwnership: { 'field.name': { ownerSlotRef: 'slot:identity' } },
  },
});
assert.deepEqual(
  composedFormSnapshot.formStructureContract?.fieldOwnership,
  { 'field.name': { ownerSlotRef: 'slot:identity' } },
  'formStructureContract field ownership must survive snapshot decoding',
);
assert.equal(
  decodeContractV2Snapshot(previewSnapshot).formStructureContract?.fieldOwnership,
  undefined,
  'formStructureContract without field ownership must still decode',
);
console.log('[contract_v2_runtime_policy_test] form structure field ownership cases=2 passed');
