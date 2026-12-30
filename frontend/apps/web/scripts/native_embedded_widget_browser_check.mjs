import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { createRequire } from 'node:module';
import { build } from 'esbuild';
import { compileScript, parse } from 'vue/compiler-sfc';
import { launchChromium } from '../../../../scripts/verify/playwright_runtime.mjs';

const require = createRequire(import.meta.url);
const root = process.cwd();
const fixturePath = path.join(
  root,
  'frontend/apps/web/scripts/fixtures/native_embedded_widget_contract_v2.json',
);
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
const harness = `
import { createApp, h, ref } from 'vue';
import ProfessionalManyToManySelect from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/professional-fields/ProfessionalManyToManySelect.vue'))};
import ProfessionalBaseFieldControl from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/professional-fields/ProfessionalBaseFieldControl.vue'))};
import One2ManyCellEditor from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/template/One2ManyCellEditor.vue'))};
import { buildOne2manyCommandValue } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/pages/contractForm/one2manyUtils.ts'))};
import { runOne2manyTagAutosave } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/pages/contractForm/useOne2manyRuntime.ts'))};
import NativeFormTreeRenderer from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/template/NativeFormTreeRenderer.vue'))};
import CanonicalFormNodeRenderer from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/pages/contractForm/CanonicalFormNodeRenderer.vue'))};
import { buildCanonicalNativeFormBridge } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/pages/contractForm/canonicalNativeFormBridge.ts'))};
import { decodeContractV2Snapshot } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/app/contracts/v2/schema.ts'))};
import { createContractV2Store, toContractV2FormFieldDescriptor } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/app/contracts/v2/store.ts'))};
import { presentContractV2Form } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/app/presentation/contractFormPresenter.ts'))};

import FormSection from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/template/FormSection.vue'))};
import { buildFormSectionFieldSchemas } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/components/template/formSection.mapper.ts'))};
import { relationCreateMode, relationInlineCreate } from ${JSON.stringify(path.join(root, 'frontend/apps/web/src/pages/contractForm/relationDescriptor.ts'))};

const producer = ${JSON.stringify(fixture)};
const supported = structuredClone(producer);
supported.layoutContract.containerTree = supported.layoutContract.containerTree.slice(0, 2);
supported.statusContract.containerStatus = supported.statusContract.containerStatus.slice(0, 2);

document.documentElement.dataset.stage = 'native';
const bridge = buildCanonicalNativeFormBridge(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(supported)), 'readonly'),
);
createApp({
  render: () => h(NativeFormTreeRenderer, {
    nodes: bridge.primaryNodes,
    fieldSchemasForNodes: bridge.fieldSchemasForNodes,
    isNodeVisible: bridge.nodeVisible,
  }),
}).mount('#native');

document.documentElement.dataset.stage = 'canonical';
const store = createContractV2Store(decodeContractV2Snapshot(supported));
const model = presentContractV2Form(store, 'readonly');
createApp({
  render: () => h(CanonicalFormNodeRenderer, {
    node: model.zones.primary[0],
    preferReadonlyFacts: true,
  }),
}).mount('#canonical');

document.documentElement.dataset.stage = 'hidden';
const hidden = structuredClone(supported);
hidden.statusContract.containerStatus[0].visible = false;
const hiddenStore = createContractV2Store(decodeContractV2Snapshot(hidden));
const hiddenModel = presentContractV2Form(hiddenStore, 'readonly');
createApp({
  render: () => h(CanonicalFormNodeRenderer, {
    node: hiddenModel.zones.primary[0],
    preferReadonlyFacts: true,
  }),
}).mount('#hidden');

document.documentElement.dataset.stage = 'hidden-native';
const hiddenNative = structuredClone(supported);
hiddenNative.statusContract.containerStatus[0].visible = false;
const hiddenNativeBridge = buildCanonicalNativeFormBridge(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(hiddenNative)), 'readonly'),
);
createApp({
  render: () => h(NativeFormTreeRenderer, {
    nodes: hiddenNativeBridge.primaryNodes,
    fieldSchemasForNodes: hiddenNativeBridge.fieldSchemasForNodes,
    isNodeVisible: hiddenNativeBridge.nodeVisible,
  }),
}).mount('#hidden-native');

document.documentElement.dataset.stage = 'parent-hidden';
const parentHidden = structuredClone(supported);
const hiddenWidget = parentHidden.layoutContract.containerTree[0];
parentHidden.layoutContract.containerTree = [{
  containerId: 'hidden-parent',
  containerType: 'group',
  type: 'group',
  title: 'Hidden parent',
  span: 24,
  columns: 1,
  children: [hiddenWidget],
  widgetList: [],
}];
parentHidden.statusContract.containerStatus = [
  { containerId: 'hidden-parent', visible: false, disabled: false },
  ...parentHidden.statusContract.containerStatus,
];
const parentHiddenBridge = buildCanonicalNativeFormBridge(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(parentHidden)), 'readonly'),
);
createApp({
  render: () => h(NativeFormTreeRenderer, {
    nodes: parentHiddenBridge.primaryNodes,
    fieldSchemasForNodes: parentHiddenBridge.fieldSchemasForNodes,
    isNodeVisible: parentHiddenBridge.nodeVisible,
  }),
}).mount('#parent-hidden');

document.documentElement.dataset.stage = 'native-color';
const color = ref(3);
const colorField = { name: 'color', label: '颜色', type: 'integer', widget: 'color_picker' };
createApp({
  render: () => h('div', [
    h(ProfessionalBaseFieldControl, {
      controlId: 'native-color-field', placeholder: '',
      field: { ...colorField, inputValue: color.value },
      'onUpdate:value': (value) => {
        document.documentElement.dataset.colorValueType = typeof value;
        color.value = value;
      },
    }),
    h(ProfessionalBaseFieldControl, {
      controlId: 'native-color-summary', placeholder: '',
      field: { ...colorField, value: color.value, readonly: true },
    }),
  ]),
}).mount('#native-color');

createApp({
  render: () => h(ProfessionalManyToManySelect, {
    field: {
      key: 'category', name: 'tags', label: '分类', type: 'many2many', readonly: true,
      descriptor: {
        relationEntry: { can_read: true },
        subview: {
          readonlyColorTree: {
            colorField: 'color', colorLocator: '/form[1]/field[1]/tree[1]/field[2]',
            nameLabel: '名称', colorLabel: '颜色', colorFirst: false,
          },
        },
      },
    },
    adapter: {
      busy: false,
      selectedRelationOptions: () => [{ id: 7, label: '分类 A', color: 0 }, { id: 8, label: '分类 B', color: 10 }],
      relationIds: () => [7, 8],
    },
  }),
}).mount('#native-color-relation');

const multiselectHost = document.createElement('div');
document.body.appendChild(multiselectHost);
const collectionFields = [
  ['members', 'x.person', 'relation_collection'],
  ['sites', 'x.site', 'relation_collection'],
  ['labels', 'x.label', 'tag_collection', false, true],
  ['locked', 'x.site', 'relation_collection', true],
  ['files', 'ir.attachment', 'relation_collection', true],
].map(([name, relation, semanticType, readonly = false, create = false]) => {
  const descriptor = toContractV2FormFieldDescriptor({
    fieldCode: name, label: name, fieldType: 'many2many', semanticType, relation, readonly,
    relationEntry: {
      model: relation, can_read: true, can_create: create, create_mode: create ? 'quick' : 'disabled',
      inline_create: create ? { enabled: true, name_field: 'name', match: 'exact_then_single_contains' } : { enabled: false },
    },
  });
  return { name, key: 'field.' + name, label: name, descriptor, readonly };
});
const schemas = buildFormSectionFieldSchemas(collectionFields, {
  resolveFieldType: field => field.type, resolveRequired: () => false, resolveSpan: () => 24,
  resolveRawValue: () => [7], resolveInputValue: () => '', resolveInputPlaceholder: () => '',
  resolveSelectionOptions: () => [], resolveRelationOptions: () => [],
  resolveRelationCreateMode: (_, field) => relationCreateMode(field),
  resolveRelationInlineCreate: (_, field) => relationInlineCreate(field),
});
const choices = [{ id: 7, label: '原选择' }, { id: 8, label: '第二项' }];
const selected = ref(Object.fromEntries(schemas.map(field => [field.name, [7]])));
const keywords = ref({});
const collectionAdapter = {
  busy: false, relationIds: name => selected.value[name],
  selectedRelationOptions: name => choices.filter(item => selected.value[name].includes(item.id)),
  relationOptionsForField: () => choices,
  setRelationIds: (name, ids) => { selected.value[name] = ids; },
  relationKeyword: name => keywords.value[name],
  setRelationKeyword: (name, value) => { keywords.value[name] = value; },
  closeRelationCandidatePanel: name => { keywords.value[name] = ''; },
  canInlineCreateRelation: (_, key) => schemas.find(field => field.key === key)?.relationInlineCreate?.enabled,
  quickCreateRelationMany: (name, value, key) => { window.created = [name, value, key]; },
};
window.selected = () => selected.value;
createApp({ render: () => h(FormSection, {
  title: '', columns: 1, fields: schemas, relationAdapter: collectionAdapter,
}) }).mount(multiselectHost);

const sectionAdapter = {
  busy: false,
  one2manyCanInlineEdit: () => true,
  one2manyColumnInputValue: (_column, value) => value,
  one2manyColumnInputType: () => 'text',
  one2manyColumnDisplayValue: (_column, value) => value,
};
createApp({
  render: () => h('div', ['line_section', 'line_note', 'product'].map(kind => h(One2ManyCellEditor, {
    key: kind,
    fieldName: 'lines',
    rowKey: kind,
    rowDisplayType: kind,
    controlId: kind,
    errorId: kind + '-error',
    validationTarget: kind,
    adapter: sectionAdapter,
    column: { name: 'name', label: kind, ttype: 'text', widget: 'section_and_note_text' },
    value: 'Initial',
    onUpdate: (value) => { document.documentElement.dataset.sectionUpdate = kind + ':' + value; },
  }))),
}).mount('#native-section-text');

const barcodeValue = ref(null);
const barcodeOptions = ref([]);
createApp({
  render: () => h(One2ManyCellEditor, {
    fieldName: 'lines', rowKey: 'barcode', controlId: 'barcode', errorId: 'barcode-error',
    validationTarget: 'barcode', adapter: sectionAdapter,
    column: { name: 'product', label: '商品', ttype: 'many2one', widget: 'many2one_barcode' },
    value: barcodeValue.value, relationOptions: barcodeOptions.value,
    onSearch: (value) => {
      document.documentElement.dataset.scanned = value;
      barcodeOptions.value = value === 'A' ? [{ value: 19, label: 'Sample product' }] : [];
    },
    onUpdate: (value) => {
      barcodeValue.value = value;
      document.documentElement.dataset.barcodeSelection = String(value);
    },
  }),
}).mount('#native-barcode');

const taxTags = ref([[4, 'Existing tag']]);
const taxColumn = { name: 'tags', label: '税项', ttype: 'many2many', widget: 'autosave_many2many_tags' };
const tagSavePending = ref(false);
let saveAttempts = 0;
createApp({
  render: () => h(One2ManyCellEditor, {
    fieldName: 'lines', rowKey: 'tax', controlId: 'tax', errorId: 'tax-error',
    validationTarget: 'tax', adapter: { ...sectionAdapter, busy: tagSavePending.value },
    column: taxColumn, value: taxTags.value, relationOptions: [{ value: 8, label: 'Additional tag' }],
    onUpdate: async (next) => {
      const before = taxTags.value;
      tagSavePending.value = true;
      try {
        await runOne2manyTagAutosave({
          update: async () => { taxTags.value = next; },
          ownsDraft: () => true,
          needsSave: () => true,
          save: async () => {
            const commands = buildOne2manyCommandValue([41], [{
              key: 'tax', id: 41, dirty: true, dirtyFields: ['tags'], values: { tags: taxTags.value },
            }], 'write', [taxColumn]);
            document.documentElement.dataset.tagCommands = JSON.stringify(commands);
            saveAttempts += 1;
            return saveAttempts > 1;
          },
          restore: async () => { taxTags.value = before; },
          onError: () => { throw new Error('Unexpected autosave error'); },
        });
      } finally {
        tagSavePending.value = false;
        document.documentElement.dataset.tagSaves = String(saveAttempts);
      }
    },
  }),
}).mount('#native-autosave-tags');

document.documentElement.dataset.stage = 'unsupported';
let unsupported = '';
try {
  decodeContractV2Snapshot(producer);
} catch (error) {
  unsupported = String(error?.message || error);
}
document.documentElement.dataset.unsupported = unsupported;
document.documentElement.dataset.ready = 'true';
`;

const bundled = await build({
  stdin: {
    contents: harness,
    resolveDir: path.join(root, 'frontend/apps/web'),
    loader: 'js',
  },
  bundle: true,
  write: false,
  platform: 'browser',
  format: 'esm',
  define: {
    'import.meta.env': '{}',
    'process.env.NODE_ENV': '"production"',
  },
  resolveExtensions: ['.tsx', '.ts', '.jsx', '.js', '.css', '.json', '.mjs', '.vue'],
  loader: { '.css': 'empty' },
  alias: {
    vue: path.join(root, 'frontend/apps/web/node_modules/vue/dist/vue.runtime.esm-bundler.js'),
  },
  plugins: [{
    name: 'native-widget-browser-vue',
    setup(builder) {
      builder.onLoad({ filter: /\.vue$/ }, (args) => {
        const { descriptor } = parse(fs.readFileSync(args.path, 'utf8'), { filename: args.path });
        const compiled = compileScript(descriptor, { id: args.path, inlineTemplate: true });
        return {
          contents: compiled.content,
          loader: 'ts',
          resolveDir: path.dirname(args.path),
        };
      });
    },
  }],
  logLevel: 'error',
});
const bundle = bundled.outputFiles[0].text;
if (process.env.SCE_NATIVE_WIDGET_BUNDLE_OUT) {
  fs.writeFileSync(process.env.SCE_NATIVE_WIDGET_BUNDLE_OUT, bundle);
}
const server = http.createServer((request, response) => {
  if (request.url === '/app.mjs') {
    response.writeHead(200, { 'content-type': 'text/javascript; charset=utf-8' });
    response.end(bundle);
    return;
  }
  response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
  response.end('<!doctype html><html><body><div id="native"></div><div id="canonical"></div><div id="hidden"></div><div id="hidden-native"></div><div id="parent-hidden"></div><div id="native-color"></div><div id="native-color-relation"></div><div id="native-section-text"></div><div id="native-barcode"></div><div id="native-autosave-tags"></div><script type="module" src="/app.mjs"></script></body></html>');
});
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const address = server.address();
const browser = await launchChromium({ headless: true });
try {
  const page = await browser.newPage();
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const canvas = document.createElement('canvas');
      canvas.width = 450;
      canvas.height = 120;
      const paint = canvas.getContext('2d');
      const frame = () => {
        paint.fillStyle = 'white';
        paint.fillRect(0, 0, canvas.width, canvas.height);
        paint.fillStyle = 'black';
        let x = 55;
        // Code 39 start, A, stop, with quiet zones and inter-character gaps.
        for (const pattern of [0x094, 0x109, 0x094]) {
          for (let index = 0; index < 9; index += 1) {
            const width = pattern & (1 << (8 - index)) ? 15 : 5;
            if (index % 2 === 0) paint.fillRect(x, 10, width, 100);
            x += width;
          }
          x += 5;
        }
      };
      frame();
      const stream = canvas.captureStream(15);
      const refresh = setInterval(() => {
        if (stream.getVideoTracks()[0].readyState === 'ended') {
          clearInterval(refresh);
          document.documentElement.dataset.cameraStopped = 'true';
        } else {
          frame();
        }
      }, 70);
      return stream;
    };
  });
  const businessRequests = [];
  const pageErrors = [];
  const consoleErrors = [];
  page.on('pageerror', (error) => pageErrors.push(String(error?.stack || error)));
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('request', (request) => {
    if (!['document', 'script'].includes(request.resourceType())) {
      businessRequests.push(request.url());
    }
  });
  await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil: 'networkidle' });
  try {
    await page.waitForFunction(() => document.documentElement.dataset.ready === 'true');
  } catch (error) {
    const stage = await page.evaluate(() => document.documentElement.dataset.stage || '');
    console.error(JSON.stringify({ stage, pageErrors, consoleErrors }, null, 2));
    throw error;
  }

  for (const name of ['members', 'sites', 'locked', 'labels', 'files']) {
    const field = page.locator('[data-field-key="field.' + name + '"]');
    const tag = name === 'labels';
    assert.equal(await field.getAttribute('data-component-key'), tag ? 'sc.select.tags' : 'sc.relation.many2many', name);
    assert.equal(await field.getAttribute('data-widget-type'), null, 'do not synthesize an Odoo widget');
    if (name === 'files') {
      assert.equal(await field.locator('[data-semantic-component="RelationAttachmentEditor"]').count(), 1);
      assert.equal(await field.locator('.professional-m2m-select').count(), 0);
      continue;
    }
    const select = field.locator('[data-semantic-component="ProfessionalManyToManySelect"]');
    assert.equal(await select.count(), 1);
    if (name === 'locked') {
      assert.equal(await select.locator('input').count(), 0);
      assert.match(await select.innerText(), /原选择/);
      continue;
    }
    const input = select.locator('input');
    await input.click();
    await input.fill('新名称');
    const create = page.getByText('创建「新名称」', { exact: true });
    if (tag) {
      await create.click();
      assert.deepEqual(await page.evaluate(() => window.created), ['labels', '新名称', 'field.labels']);
    } else {
      assert.equal(await create.count(), 0);
      await input.fill('');
      await page.getByText('第二项', { exact: true }).filter({ visible: true }).last().click();
      assert.deepEqual(await page.evaluate(key => window.selected()[key], name), [7, 8]);
      await input.press('Backspace');
      await input.press('Backspace');
      assert.deepEqual(await page.evaluate(key => window.selected()[key], name), []);
      assert.equal(await page.evaluate(() => window.created), undefined);
    }
    await input.press('Escape');
  }

  const nativeRibbons = page.locator('#native [data-native-widget="web_ribbon"]');
  assert.equal(await nativeRibbons.count(), 2);
  assert.deepEqual(await nativeRibbons.allInnerTexts(), ['Paid', 'Draft']);
  const canonicalRibbons = page.locator('#canonical [data-native-widget="web_ribbon"]');
  assert.equal(await canonicalRibbons.count(), 1);
  assert.equal((await canonicalRibbons.innerText()).trim(), 'Paid');
  assert.equal(await canonicalRibbons.getAttribute('class'), 'native-ribbon text-bg-success');
  assert.equal(await page.locator('#hidden [data-native-widget="web_ribbon"]').count(), 0);
  assert.equal(await page.locator('#hidden-native [data-native-widget="web_ribbon"]').count(), 1);
  assert.equal(
    await page.locator('#hidden-native [data-contract-container-id="web_ribbon..form1.widget1.1"]').count(),
    0,
  );
  assert.equal(await page.locator('#parent-hidden [data-native-widget="web_ribbon"]').count(), 0);
  const unsupported = await page.evaluate(() => document.documentElement.dataset.unsupported || '');
  assert.match(unsupported, /NATIVE_VIEW_WIDGET_UNSUPPORTED/);
  const palette = page.getByRole('group', { name: '颜色' });
  assert.equal(await palette.getByRole('button').count(), 12);
  assert.equal(await palette.getByRole('button', { name: '黄色' }).getAttribute('aria-pressed'), 'true');
  const clearColor = palette.getByRole('button', { name: '无颜色' });
  await clearColor.focus();
  await clearColor.press('Enter');
  assert.equal(await clearColor.getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('#native-color .native-color-picker__value').innerText(), '无颜色');
  assert.equal(await page.locator('html').getAttribute('data-color-value-type'), 'number');
  const relation = page.locator('#native-color-relation');
  assert.deepEqual(await relation.getByRole('columnheader').allTextContents(), ['名称', '颜色']);
  assert.deepEqual(await relation.locator('.native-color-picker__value').allInnerTexts(), ['无颜色', '绿色']);
  assert.equal(await relation.getByRole('button', { name: '无颜色' }).count(), 0);
  assert.equal(await page.locator('input#line_section').inputValue(), 'Initial');
  assert.equal(await page.locator('textarea#line_note').inputValue(), 'Initial');
  assert.equal(await page.locator('textarea#product').inputValue(), 'Initial');
  await page.locator('textarea#line_note').fill('Two lines');
  assert.equal(await page.locator('html').getAttribute('data-section-update'), 'line_note:Two lines');
  await page.getByRole('button', { name: '扫描条码' }).click();
  await page.waitForFunction(() => document.documentElement.dataset.scanned === 'A');
  await page.getByText('Sample product', { exact: true }).click();
  assert.equal(await page.locator('html').getAttribute('data-barcode-selection'), '19');
  await page.waitForFunction(() => document.documentElement.dataset.cameraStopped === 'true');
  const originalTag = page.getByRole('button', { name: '移除 Existing tag' });
  await originalTag.click();
  await page.waitForFunction(() => document.documentElement.dataset.tagSaves === '1');
  assert.equal(await originalTag.count(), 1);
  assert.deepEqual(JSON.parse(await page.locator('html').getAttribute('data-tag-commands')), [[1, 41, { tags: [[6, 0, []]] }]]);
  await page.locator('#native-autosave-tags input').click();
  await page.getByText('Additional tag', { exact: true }).click();
  await page.waitForFunction(() => document.documentElement.dataset.tagSaves === '2');
  assert.equal(await page.getByRole('button', { name: '移除 Additional tag' }).count(), 1);
  assert.deepEqual(JSON.parse(await page.locator('html').getAttribute('data-tag-commands')), [[1, 41, { tags: [[6, 0, [4, 8]]] }]]);
  assert.deepEqual(businessRequests, []);
  console.log('[native-embedded-widget-browser] PASS paths=2 occurrences=2 canonical=1 self_hidden=0 parent_hidden=0 unsupported=fail_closed business_requests=0');
} finally {
  await browser.close();
  await new Promise((resolve) => server.close(resolve));
}
