import assert from 'node:assert/strict';
import { nativeRelationColorTree } from '../src/app/presentation/nativeRelationColorTree';
import { relationReadFields, relationOptionFromRow } from '../src/pages/contractForm/relationDescriptor';
import { decodeContractV2Snapshot } from '../src/app/contracts/v2/schema';

const runtimeContract = {
  patchStrategy: 'incremental',
  cachePolicy: 'none',
  optimistic: false,
  lazyContainer: [],
  virtualization: {},
  retryPolicy: { maxRetries: 1 },
};

function snapshot(widget: Record<string, unknown>) {
  return {
    pageInfo: {
      pageId: 'contract.form',
      sceneKey: 'contract.form',
      pageName: 'Contract',
      model: 'x.contract',
      viewType: 'form',
      layoutType: 'form',
      renderMode: 'governed',
      contractVersion: '2.7.0',
      clientType: 'web_pc',
    },
    layoutContract: {
      pageId: 'contract.form',
      layoutType: 'form',
      adaptMode: 'pc',
      containerTree: [{
        containerId: 'main.form',
        containerType: 'section',
        title: 'Contract',
        span: 24,
        children: [],
        widgetList: [widget],
      }],
      layoutHints: {},
    },
    statusContract: {
      globalStatus: { pageVisible: true, pageAuth: 'edit' },
      containerStatus: [],
      widgetStatus: [],
      buttonStatus: [],
      selectorStatus: [],
    },
    actionContract: { actionRuleList: [], dependencyGraph: {} },
    dataContract: {
      mainData: { amount: 1 },
      tableRows: {},
      relationRows: {},
      dictData: {},
      pagination: {},
      dataSource: {},
      dataMeta: {},
    },
    runtimeContract,
    meta: {
      etag: 'test',
      snapshotId: 'test',
      traceId: 'test',
      requestId: 'test',
      sourceType: 'test',
      lifecycle: {
        lifecycleVersion: '1',
        stage: 'sealed',
        definition: {
          schemaId: 'v2',
          schemaVersion: '2.7.0',
          schemaSha256: 'schema',
          contractVersion: '2.7.0',
          normativeStatus: 'active',
        },
        generation: {
          generator: 'test',
          generatorVersion: '1',
          sourceType: 'test',
          sourceSha256: 'source',
        },
        runtime: {
          requestId: 'test',
          traceId: 'test',
          clientType: 'web_pc',
          traceSource: 'test',
        },
        integrity: { algorithm: 'sha256', contractSha256: 'contract' },
        authority: {},
      },
    },
  };
}

function widget(overrides: Record<string, unknown> = {}) {
  return {
    widgetId: 'field.amount',
    widgetType: 'input',
    fieldCode: 'amount',
    label: 'Amount',
    span: 12,
    semanticType: 'text',
    capabilities: [],
    componentConfig: {
      fieldType: 'char',
      widgetProvenance: {
        nativeWidget: '',
        widgetSource: 'model_metadata_derived',
        declaredWidget: 'input',
        derivedWidgetType: 'input',
        resolvedWidgetType: 'input',
        resolutionStatus: 'not_applicable',
        reasonCode: '',
      },
    },
    fieldDescriptor: {
      schemaVersion: '1.0.0',
      fieldCode: 'amount',
      label: 'Amount',
      fieldType: 'char',
      widgetType: 'input',
      semanticType: 'text',
    },
    ownerContainerId: 'main.form',
    ...overrides,
  };
}

const decoded = decodeContractV2Snapshot(snapshot(widget()));
assert.equal(
  decoded.layoutContract.containerTree[0].widgetList[0].componentConfig.widgetProvenance.widgetSource,
  'model_metadata_derived',
);

const explicit = decodeContractV2Snapshot(snapshot(widget({
  widgetType: 'date',
  semanticType: 'date',
  componentConfig: {
    fieldType: 'date',
    nativeWidget: 'daterange',
    widgetProvenance: {
      nativeWidget: 'daterange',
      widgetSource: 'native_explicit',
      declaredWidget: 'daterange',
      derivedWidgetType: '',
      resolvedWidgetType: 'date',
      resolutionStatus: 'ready',
      reasonCode: '',
    },
  },
  fieldDescriptor: {
    schemaVersion: '1.0.0',
    fieldCode: 'amount',
    label: 'Amount',
    fieldType: 'date',
    widgetType: 'date',
    semanticType: 'date',
    temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
  },
})));
assert.equal(
  explicit.layoutContract.containerTree[0].widgetList[0].componentConfig.widgetProvenance.nativeWidget,
  'daterange',
);
assert.equal(explicit.layoutContract.containerTree[0].widgetList[0].widgetType, 'date');
assert.equal(explicit.layoutContract.containerTree[0].widgetList[0].semanticType, 'date');

const unsupported = decodeContractV2Snapshot(snapshot(widget({
  semanticType: 'unsupported_native_widget',
  componentConfig: {
    fieldType: 'char',
    nativeWidget: 'future_editor',
    widgetProvenance: {
      nativeWidget: 'future_editor',
      widgetSource: 'native_explicit',
      declaredWidget: 'future_editor',
      derivedWidgetType: '',
      resolvedWidgetType: 'input',
      resolutionStatus: 'unsupported',
      reasonCode: 'NATIVE_WIDGET_UNRECOGNIZED',
    },
  },
  fieldDescriptor: {
    schemaVersion: '1.0.0',
    fieldCode: 'amount',
    label: 'Amount',
    fieldType: 'char',
    widgetType: 'input',
    semanticType: 'unsupported_native_widget',
    readonly: true,
  },
})));
assert.equal(
  unsupported.layoutContract.containerTree[0].widgetList[0].componentConfig.widgetProvenance.resolutionStatus,
  'unsupported',
);

const unsupportedDate = {
  semanticType: 'unsupported_native_widget',
  fieldDescriptor: {
    schemaVersion: '1.0.0',
    fieldCode: 'amount',
    label: 'Deadline',
    fieldType: 'date',
    widgetType: 'date',
    semanticType: 'unsupported_native_widget',
    readonly: true,
    temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
  },
};
const decodedUnsupportedDate = decodeContractV2Snapshot(snapshot(widget({
  ...unsupportedDate,
  componentConfig: {
    ...unsupported.layoutContract.containerTree[0].widgetList[0].componentConfig,
    fieldType: 'date',
    widgetProvenance: {
      ...unsupported.layoutContract.containerTree[0].widgetList[0].componentConfig.widgetProvenance,
      resolvedWidgetType: 'date',
    },
  },
})));
assert.equal(decodedUnsupportedDate.layoutContract.containerTree[0].widgetList[0].fieldDescriptor?.readonly, true);

for (const invalid of [
  widget({
    componentConfig: {
      fieldType: 'char',
      nativeWidget: 'future_editor',
      widgetProvenance: {
        nativeWidget: 'future_editor',
        widgetSource: 'native_explicit',
        declaredWidget: 'future_editor',
        derivedWidgetType: '',
        resolvedWidgetType: 'input',
        resolutionStatus: 'ready',
        reasonCode: '',
      },
    },
  }),
  widget({
    componentConfig: {
      nativeWidget: 'future_editor',
      widgetProvenance: {
        nativeWidget: 'future_editor',
        widgetSource: 'model_metadata_derived',
        declaredWidget: 'input',
        derivedWidgetType: 'input',
        resolvedWidgetType: 'input',
        resolutionStatus: 'not_applicable',
        reasonCode: '',
      },
    },
  }),
  widget({
    semanticType: 'unsupported_native_widget',
    componentConfig: {
      widgetProvenance: {
        nativeWidget: 'future_editor',
        widgetSource: 'native_explicit',
        declaredWidget: 'future_editor',
        derivedWidgetType: '',
        resolvedWidgetType: 'input',
        resolutionStatus: 'unsupported',
        reasonCode: '',
      },
    },
    fieldDescriptor: {
      schemaVersion: '1.0.0',
      fieldCode: 'amount',
      label: 'Amount',
      fieldType: 'char',
      widgetType: 'input',
      semanticType: 'unsupported_native_widget',
      readonly: true,
    },
  }),
  widget({
    componentConfig: {
      widgetProvenance: {
        nativeWidget: '',
        widgetSource: 'generated_guess',
        declaredWidget: 'input',
        derivedWidgetType: 'input',
        resolvedWidgetType: 'input',
        resolutionStatus: 'not_applicable',
        reasonCode: '',
      },
    },
  }),
]) {
  assert.throws(() => decodeContractV2Snapshot(snapshot(invalid)), /ContractV2DecodeError/);
}

console.log('native widget provenance decoder: passed');


const colorRelationDescriptor = {
  name: 'tags',
  relationEntry: { can_read: true, display_field: 'name' },
  subview: {
    readonlyColorTree: {
      colorField: 'color', colorLocator: '/form[1]/field[1]/tree[1]/field[2]',
      nameLabel: '名称', colorLabel: '颜色', colorFirst: false,
    },
  },
};
assert.equal(nativeRelationColorTree(colorRelationDescriptor)?.colorField, 'color');
assert.equal(nativeRelationColorTree({ ...colorRelationDescriptor, relationEntry: { can_read: false } }), null);
assert.ok(relationReadFields(colorRelationDescriptor).includes('color'));
assert.deepEqual(relationOptionFromRow({ id: 7, name: '子标签', display_name: '父标签 / 子标签', color: 0 },
  colorRelationDescriptor), { id: 7, label: '父标签 / 子标签', color: 0 });
