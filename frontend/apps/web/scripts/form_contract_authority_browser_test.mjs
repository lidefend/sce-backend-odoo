import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'vite';
import { launchChromium } from '../../../../scripts/verify/playwright_runtime.mjs';

const entry = '/__form_contract_authority.js';
const fixtureEntry = '\0form-contract-authority-entry';
const recordId = 17;
const sceneKey = 'entry.fixture.form';
const loadFixture = (relativePath) => JSON.parse(readFileSync(new URL(relativePath, import.meta.url), 'utf8'));
const publishedForm = loadFixture('../../../../docs/architecture/unified_page_contract_v2/examples/form_project.json');
const legacySave = loadFixture('./fixtures/contract_act_legacy_runtime_save.json').action;

function formContract(mode) {
  const snapshot = structuredClone(publishedForm);
  snapshot.pageInfo.sceneKey = sceneKey;
  snapshot.sceneEnvelope = {
    schemaVersion: '1.0.0',
    admission: { mode: 'scene', reasonCode: 'NATIVE_DELEGATE_VALID' },
    identity: { key: sceneKey, organization: 'atomic', definitionSha256: 'a'.repeat(64),
      sourceAuthority: 'scene_shell_final_contract_projection' },
    nativeTarget: { actionId: 0, menuId: 0, model: snapshot.pageInfo.model, viewType: 'form', route: `/s/${sceneKey}` },
    context: { companyId: 0, allowedCompanyIds: [] },
    composition: { fingerprint: 'b'.repeat(64), providerRefs: [] },
  };
  // This route exercises persistence, rather than the example's onchange projection.
  snapshot.actionContract.actionRuleList = [];
  snapshot.statusContract.buttonStatus = [];
  const global = snapshot.statusContract.globalStatus;
  const createCase = mode.startsWith('create-defaults-');
  const referenceCase = mode === 'reference' || mode === 'reference-denied';
  const collectionCase = mode === 'relation-collection';
  const manyCase = mode === 'relation-tags' || collectionCase;
  const controlsCase = mode === 'relation-controls';
  const relationCase = mode === 'relation-search' || manyCase || controlsCase;
  const onchangeCase = mode === 'onchange-authority';
  const readonly = mode === 'detail' || referenceCase;
  global.effectiveRenderProfile = createCase ? 'create' : readonly ? 'readonly' : 'edit';
  if (createCase) {
    snapshot.pageInfo.pageName = mode === 'create-defaults-early' ? '分配项目人员' : '核对办理范围';
    snapshot.dataContract.mainData = {};
    snapshot.dataContract.dataSource.primary = {
      query: 'api.data', intent: 'api.data', cachePolicy: 'none', consistency: 'strong',
      params: { op: 'default_get', model: snapshot.pageInfo.model, fields: ['id', 'name'], context: { active_test: false } },
    };
  }
  if (createCase || referenceCase || relationCase || onchangeCase) {
    const group = snapshot.layoutContract.containerTree[0];
    group.columns = 2;
    const [name, stage] = group.widgetList;
    name.fieldDescriptor = {
      schemaVersion: '1.0.0', fieldCode: 'name', label: 'Name', fieldType: 'char', widgetType: 'input', semanticType: 'text',
    };
    stage.fieldDescriptor = {
      schemaVersion: '1.0.0', fieldCode: 'stage_id', label: 'Stage', fieldType: 'many2one', widgetType: 'many2one',
      semanticType: 'relation', relation: 'project.project.stage',
    };
    if (relationCase) {
      if (manyCase) {
        stage.label = 'Tags';
        stage.semanticType = collectionCase ? 'relation_collection' : 'tag_collection';
        Object.assign(stage.fieldDescriptor, {
          label: 'Tags', fieldType: 'many2many', widgetType: collectionCase ? 'many2many' : 'many2many_tags',
          semanticType: stage.semanticType, relation: 'project.tags',
        });
      }
      stage.fieldDescriptor.relationEntry = {
        model: stage.fieldDescriptor.relation, can_read: true, options_limit: 6, options_search_limit: 12,
        ...(collectionCase ? { can_create: false, create_mode: 'disabled', inline_create: { enabled: false },
          domain: [['active', '=', true]] } : {}),
      };
      const locator = '/form[1]/field[2]';
      const nativeIdentity = {
        schemaVersion: '1.0.0', authoritative: true, kind: 'field', name: 'stage_id', model: snapshot.pageInfo.model,
        viewType: 'form', viewId: 9, viewXmlId: 'fixture.project_form', viewContentHash: 'c'.repeat(64),
        viewStructureKey: `struct.v1.${'d'.repeat(24)}`, crossEnvironmentStable: true,
        nativeLocator: locator, occurrenceIndex: 1, sourcePosition: 1, occurrenceKey: `occ.v1.${'e'.repeat(24)}`,
        sourceAuthority: { kind: 'ir.ui.view', projectionOnly: true, noBusinessFactAuthority: true },
      };
      group.widgetList = [name];
      if (collectionCase) {
        // Save validation visits native field containers, including the required name.
        snapshot.dataContract.dataMeta.sourceContext = { formViewId: 9, context: { allowed_company_ids: [7] } };
        group.widgetList = [];
        group.children.push({
          containerId: name.widgetId, containerType: 'field', type: 'field', fieldCode: name.fieldCode,
          name: name.fieldCode, widgetId: name.widgetId, span: name.span, children: [],
          widgetList: [{ ...name, ownerContainerId: name.widgetId }],
        });
      }
      stage.componentConfig = { native_locator: locator, occurrence_index: nativeIdentity.occurrenceIndex,
        source_position: nativeIdentity.sourcePosition };
      group.children.push({
        containerId: stage.widgetId, containerType: 'field', type: 'field', fieldCode: 'stage_id',
        name: 'stage_id', widgetId: stage.widgetId, span: 6, nativeIdentity, nativeLocator: locator,
        occurrenceIndex: nativeIdentity.occurrenceIndex, sourcePosition: nativeIdentity.sourcePosition, children: [],
        fieldInfo: { relationContext: { model: snapshot.pageInfo.model, record_id: recordId,
          view_id: 9, field: 'stage_id', locator } },
        widgetList: [{ ...stage, ownerContainerId: stage.widgetId, nativeIdentity }],
      });
      if (controlsCase) {
        const node = group.children[0];
        const searchDialog = { columns: [{ name: 'display_name', label: '阶段名称' }],
          read_fields: ['id', 'display_name'], limit: 12, order: '' };
        stage.fieldDescriptor.relationEntry.search_dialog = searchDialog;
        node.fieldInfo.relation_entry = { ...stage.fieldDescriptor.relationEntry, search_dialog: {
          ...searchDialog, execution: {
            available: true, intent: 'api.data', operation: 'list', parameter: 'relation_search',
            filter_combination: 'or_within_group_and_across_groups',
            scope: 'effective_relation_candidates', facets_result: 'relation_facets',
            source: { ...node.fieldInfo.relationContext, entry: null }, view_token: 'fixture-search-view',
            filters: [{ id: 'open', label: '进行中', available: true }],
            group_by: [{ id: 'priority', label: '按优先级' }],
            facets: [{ id: 'kind', label: '类别', select: 'one', available: true }],
          },
        } };
      }
      if (mode === 'relation-search') {
        const siblingId = 'field.stage_id.secondary';
        const siblingLocator = '/form[1]/field[3]';
        const siblingIdentity = {
          ...nativeIdentity, nativeLocator: siblingLocator, occurrenceIndex: 2, sourcePosition: 2,
          occurrenceKey: `occ.v1.${'f'.repeat(24)}`,
        };
        group.children.push({
          ...group.children[0], containerId: siblingId, widgetId: siblingId, nativeIdentity: siblingIdentity,
          nativeLocator: siblingLocator, occurrenceIndex: 2, sourcePosition: 2,
          fieldInfo: { relationContext: { ...group.children[0].fieldInfo.relationContext, locator: siblingLocator } },
          widgetList: [{ ...stage, label: 'Secondary stage', widgetId: siblingId, ownerContainerId: siblingId,
            nativeIdentity: siblingIdentity, componentConfig: { native_locator: siblingLocator, occurrence_index: 2, source_position: 2 } }],
        });
        snapshot.statusContract.widgetStatus.push({
          widgetId: siblingId, visible: true, readonly: false, required: false, disabled: false, auth: 'edit',
        });
      }
    }
  }
  if (onchangeCase) {
    const group = snapshot.layoutContract.containerTree[0];
    for (const [widgetId, label] of [['field.note', 'Primary note'], ['field.note.sibling', 'Sibling note']]) {
      group.widgetList.push({
        widgetId, fieldCode: 'note', label, widgetType: 'input', semanticType: 'text',
        ownerContainerId: group.containerId, span: 6, capabilities: [], componentConfig: {},
        fieldDescriptor: { schemaVersion: '1.0.0', fieldCode: 'note', label, fieldType: 'char', widgetType: 'input', semanticType: 'text' },
      });
      snapshot.statusContract.widgetStatus.push({ widgetId, visible: true, readonly: true, required: false, disabled: false, auth: 'read' });
    }
    snapshot.dataContract.dataMeta.visibleFields.fields.push('note');
    snapshot.dataContract.dataMeta.sourceContext = { formViewId: 9, context: { allowed_company_ids: [7] } };
    snapshot.actionContract.actionRuleList.push({ ...publishedForm.actionContract.actionRuleList[0],
      backendIdentity: 'onchange:field.name', targetIds: ['field.note'] });
  }
  if (referenceCase) {
    const group = snapshot.layoutContract.containerTree[0];
    group.widgetList.push({
      widgetId: 'field.source_id', widgetType: 'display', fieldCode: 'source_id', label: 'Source',
      span: 6, capabilities: [], componentConfig: {}, ownerContainerId: group.containerId, semanticType: 'reference',
      fieldDescriptor: {
        schemaVersion: '1.0.0', fieldCode: 'source_id', label: 'Source', fieldType: 'many2one_reference',
        widgetType: 'many2one', semanticType: 'reference', referenceModelField: 'source_model',
      },
    });
    snapshot.statusContract.widgetStatus.push({
      widgetId: 'field.source_id', visible: true, readonly: true, required: false, disabled: false, auth: 'read',
    });
    snapshot.dataContract.dataMeta.visibleFields.fields.push('source_id');
    snapshot.dataContract.mainData.source_model = 'stale.model';
  }
  if (mode !== 'capabilities') {
    global.effectiveRecordCapabilities = { read: true, write: !readonly && !createCase,
      create: createCase && mode !== 'create-defaults-no-grant', unlink: false, duplicate: false };
  }
  if (['semantics', 'operation', 'valid', 'relation-search', 'relation-tags', 'relation-collection', 'relation-controls', 'onchange-authority',
    'create-defaults-early', 'create-defaults-no-grant', 'create-defaults-missing-title'].includes(mode)) {
    const operation = createCase || mode === 'operation' ? 'create' : 'write';
    snapshot.actionContract.actionRuleList.push({
      ...legacySave,
      visibleProfiles: createCase ? ['create'] : legacySave.visibleProfiles,
      target: { model: snapshot.pageInfo.model, operation },
      actionSemantics: {
        kind: 'persistence', executor: mode === 'semantics' ? 'record.unlink' : 'record.save',
        purpose: 'save', operation, origin: 'platform_form_action',
      },
    });
    snapshot.statusContract.buttonStatus.push({
      btnId: 'form.save', backendIdentity: legacySave.backendIdentity, visible: true, disabled: false,
    });
  }
  if (mode === 'create-defaults-missing-title') delete snapshot.pageInfo.pageName;
  return snapshot;
}
const server = await createServer({
  root: new URL('..', import.meta.url).pathname,
  logLevel: 'error',
  server: { host: '127.0.0.1', port: 0, strictPort: false, hmr: false },
  plugins: [{
    name: 'form-contract-authority-browser-fixture',
    configureServer(vite) {
      vite.middlewares.use('/__form_contract_authority.html', (_request, response) => {
        response.setHeader('content-type', 'text/html');
        response.end(`<!doctype html><link rel="icon" href="data:,"><div id="app"></div><script type="module" src="${entry}"></script>`);
      });
    },
    resolveId(source) {
      if (source === entry) return fixtureEntry;
      return undefined;
    },
    load(id) {
      if (id !== fixtureEntry) return undefined;
      return `
        import { createApp, h } from 'vue';
        import { createPinia } from 'pinia';
        import { createRouter, createMemoryHistory, RouterView } from 'vue-router';
        import { useSessionStore } from '/src/stores/session.ts';
        import { startSceneNavigationRead } from '/src/app/contracts/v2/pageNavigationRead.ts';
        import { beginContextTransition } from '/src/app/contextEpoch.ts';
        import '/src/styles/design-system.css';

        const router = createRouter({
          routes: [{ path: '/p/:sceneKey', name: 'page', component: () => import('/src/pages/ContractPageRoute.vue') }],
          history: createMemoryHistory(),
        });
        const pinia = createPinia();
        const session = useSessionStore(pinia);
        session.isReady = true;
        session.initStatus = 'ready';
        session.token = 'form-contract-authority-fixture';
        const mode = new URL(location.href).searchParams.get('case');
        const query = mode.startsWith('create-defaults-') ? { render_profile: 'create' }
          : { record_id: '${recordId}', render_profile: 'edit' };
        if (mode === 'create-defaults-early') {
          window.mountList = async () => {
            window.headerEvents = [];
            const { default: Header } = await import('/src/components/product-list/ProductListHeader.vue');
            const { default: Sort } = await import('/src/components/product-list/CollectionColumnHeaderControl.vue');
            const { default: Table } = await import('/src/components/design-system/ScTable.vue');
            const { default: Input } = await import('/src/components/design-system/ScInput.vue');
            const host = document.createElement('section');
            host.id = 'list-fixture';
            host.dataset.detailCollectionContent = '';
            document.querySelector('[data-workspace-primary-content]').append(host);
            const rows = Array.from({ length: 65 }, (_, i) => ({ id: i + 1, note: '明细 ' + (i + 1) }));
            createApp({
              data: () => ({ descending: false }),
              render() {
                const title = () => h(Sort, {
                  label: '序号', field: 'id', sortable: true, sorted: true, reorderable: true, dragging: false,
                  sortIcon: this.descending ? 'chevron-down' : 'chevron-up', sortTitle: '排序',
                  densityClass: {}, resizeLabel: '调整', dragLabel: '移动',
                  onDragStart: () => window.headerEvents.push('drag'),
                  onResizeStart: () => window.headerEvents.push('resize'),
                  onResizeStep: value => window.headerEvents.push(value),
                  onSort: () => { window.headerEvents.push('sort'); this.descending = !this.descending; },
                });
                return h('div', [
                  h(Header, { loading: false, collectionLayout: true, showSearch: true, searchValue: '',
                    searchLabel: '查询', searchPlaceholder: '查找' }, { actions: () => h('button', '导出') }),
                  h(Input, { type: 'password', modelValue: 'private-fixture' }),
                  h(Table, { label: '明细', tableContentWidth: '1800px',
                    data: this.descending ? rows.slice().reverse() : rows,
                    columns: [{ colKey: 'id', title, fixed: 'left', width: 150 },
                      { colKey: 'note', title: '内容', width: 1650 }] }),
                ]);
              },
            }).mount(host);
          };
        }
        if (mode === 'section-navigation') {
          const { default: SectionNavigation } = await import('/src/pages/contractForm/FormSectionNavigation.vue');
          const items = [
            { key: 'first', label: 'First section', selector: '#first-section' },
            { key: 'second', label: 'Second section', selector: '#second-section' },
          ];
          createApp({ render: () => h('main', { id: 'section-root', style: 'height: 420px; overflow-y: auto;' }, [
            h(SectionNavigation, { items, rootSelector: '#section-root' }),
            ...items.map(item => h('section', { id: item.selector.slice(1), style: 'height: 450px;' }, item.label)),
          ]) }).mount('#app');
        } else {
          if (mode === 'preview') query.preview_token = 'fixture-preview';
          if (mode.startsWith('early-read')) router.beforeEach(to => { startSceneNavigationRead(to); });
          await router.push({ name: 'page', params: { sceneKey: '${sceneKey}' }, query });
          if (mode === 'early-read-context-changed') beginContextTransition();
          createApp({ render: () => h(RouterView) }).use(pinia).use(router).mount('#app');
        }
      `;
    },
  }],
});

await server.listen();
await server.transformRequest('/src/pages/ContractFormPage.vue');
const address = server.httpServer?.address();
if (!address || typeof address === 'string') throw new Error('Vite fixture did not bind a local port');
let browser;
try {
  browser = await launchChromium({ headless: true });
  const base = `http://127.0.0.1:${address.port}`;
  const cases = [
    ['create-defaults-early'], ['create-defaults-missing-title'], ['relation-collection'],
    ['capabilities', 'statusContract.globalStatus.effectiveRecordCapabilities', '页面有效操作能力未声明'],
    ['missing', 'actionContract.actionRuleList[actionId=form.save]', '可编辑表单未声明保存动作'],
    ['semantics', 'actionContract.actionRuleList[actionId=form.save].actionSemantics', '保存动作语义声明非法'],
    ['operation', 'actionContract.actionRuleList[actionId=form.save].actionSemantics', '保存动作语义声明非法'],
    ['create-defaults-missing-save', 'actionContract.actionRuleList[actionId=form.save]', '可编辑表单未声明保存动作'],
    ['create-defaults-no-grant'],
    ['detail'], ['preview'], ['valid'], ['delayed-read'], ['early-read'], ['early-read-context-changed'], ['reference'], ['reference-denied'], ['relation-search'], ['relation-tags'], ['relation-controls'], ['onchange-authority'],
  ];
  for (const [mode, gap, reason] of cases) {
    const collectionCase = mode === 'relation-collection';
    const manyCase = mode === 'relation-tags' || collectionCase;
    const createCase = mode.startsWith('create-defaults-');
    const page = await browser.newPage();
    let declaredCreateTitle;
    const errors = [];
    const calls = [];
    const renderers = [];
    page.on('request', (request) => {
      if (/\/(ActionView|ContractFormPage)\.vue(?:\?|$)/.test(request.url())) renderers.push(request.url());
    });
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()); });
    let releasePageModule;
    if (mode.startsWith('early-read')) {
      const moduleGate = new Promise(resolve => { releasePageModule = resolve; });
      await page.route('**/src/pages/ContractPageRoute.vue', async (route) => {
        await moduleGate;
        await route.continue();
      });
    }
    let releaseRecordRead;
    const recordGate = mode === 'delayed-read' || mode === 'create-defaults-early'
      ? new Promise(resolve => { releaseRecordRead = resolve; })
      : null;
    let releaseFormModule;
    if (mode === 'create-defaults-early' || mode === 'create-defaults-no-grant') {
      const moduleGate = new Promise(resolve => { releaseFormModule = resolve; });
      await page.route('**/src/pages/ContractFormPage.vue*', async (route) => {
        await moduleGate;
        await route.continue();
      });
    }
    await page.route('**/api/v1/intent*', async (route) => {
      const { intent, params } = route.request().postDataJSON();
      calls.push({ intent, op: params?.op || params?.operation, fields: params?.fields, domain: params?.domain, vals: params?.vals,
        model: params?.model, search: params?.search_term, limit: params?.limit, relationContext: params?.relation_context,
        relationSearch: params?.relation_search, rowOffsets: params?.group_page_offsets, includeV2: params?.include_v2_patch, viewId: params?.view_id, context: params?.context });
      if (mode === 'onchange-authority' && intent === 'api.onchange') {
        const editable = params.values.name === 'Unlock';
        const main = params.values.name === 'Partial' ? { widgetId: 'field.note', readonly: false } : {
          widgetId: 'field.note', auth: editable ? 'edit' : 'read', readonly: !editable,
          visible: true, required: false, disabled: false, reasonCode: '',
        };
        await route.fulfill({ json: { ok: true, data: { patch: {}, modifiers_patch: { note: { readonly: false } } },
          unified_page_patch_v2: { statusPatch: { widgetStatus: [main, { ...main, widgetId: 'unrelated' }] } } } });
        return;
      }
      const row = { id: recordId, display_name: '表单契约测试记录', name: '表单契约测试记录', stage_id: 1 };
      if (mode === 'reference' || mode === 'reference-denied') {
        row.source_id = 24;
        row.stage_id = [1, 'Stage'];
      }
      if (mode === 'reference') row.source_model = 'project.project';
      if (mode === 'relation-search' || mode === 'relation-controls') row.stage_id = false;
      if (collectionCase && params?.op === 'write') {
        await route.fulfill({ json: { ok: true, data: { ids: [recordId] } } });
        return;
      }
      if (manyCase) row.stage_id = [20];
      if (mode === 'onchange-authority') { row.note = 'Originally readonly'; row.stage_id = [1, 'Stage']; }
      let records = [row];
      if (mode === 'relation-search' && params?.op === 'list') {
        records = params.search_term === 'REF-700'
          ? Array.from({ length: 10 }, (_, index) => ({ id: index + 30, display_name: `阶段 ${index + 1}` }))
          : [];
      }
      if (manyCase && params?.model === 'project.tags') {
        // The target would accept creation. This occurrence only permits selecting existing records.
        if (['create', 'relation_quick_create'].includes(params.op)) {
          await route.fulfill({ json: { ok: true, data: { id: 42, display_name: 'remote' } } });
          return;
        }
        records = params.op === 'read' ? [{ id: 20, display_name: '已有标签' }]
          : params.search_term === 'remote' ? [{ id: 32, display_name: '搜索结果标签' }]
          : [{ id: 21, display_name: '默认候选标签' }];
      }
      if (mode === 'relation-controls' && params?.op === 'list' && params?.relation_search) {
        const paged = Boolean(params.group_page_offsets?.high);
        const data = {
          records: [{ id: 50, display_name: '默认范围记录' }],
          relation_facets: [{ id: 'kind', status: 'available', values: [{ id: 7, label: '常规', count: 3 }] }],
          group_paging: { has_more: false, prev_group_offset: null },
          grouped_rows: [{ group_key: 'high', label: '高优先级', page_offset: paged ? 12 : 0, page_size: 12,
            page_has_next: !paged, page_has_prev: paged,
            sample_rows: [{ id: paged ? 52 : 51, display_name: paged ? '第二页阶段' : '第一页阶段' }] }],
        };
        await route.fulfill({ json: { ok: true, data } });
        return;
      }
      if (params?.op === 'default_get') {
        if (recordGate) await recordGate;
        await route.fulfill({ json: { ok: true, data: { record: { name: '契约初始化默认值' } } } });
        return;
      }
      if (params?.op === 'read' && recordGate) await recordGate;
      const formMode = mode.startsWith('early-read') || mode === 'delayed-read' ? 'valid' : mode;
      const data = intent === 'ui.contract.v2' ? formContract(formMode) : { records };
      if (createCase && intent === 'ui.contract.v2') declaredCreateTitle = data.pageInfo.pageName;
      await route.fulfill({ json: { ok: true, data } });
      if (intent === 'ui.contract.v2') releasePageModule?.();
    });
    try {
      const pendingRecordRead = recordGate ? page.waitForRequest((request) => {
        if (!request.url().includes('/api/v1/intent')) return false;
        const { intent, params } = request.postDataJSON();
        return intent === 'api.data' && params?.op === (createCase ? 'default_get' : 'read');
      }, { timeout: 20000 }) : null;
      await page.goto(`${base}/__form_contract_authority.html?case=${mode}`, { waitUntil: 'commit' });
      const form = page.locator('[data-semantic-component="ContractFormPage"]');
      if (mode === 'create-defaults-missing-title') {
        await page.getByRole('alert').first().waitFor({ timeout: 20000 });
        assert.equal(await form.count(), 0, 'a missing required title must block the form before editing');
        assert.deepEqual(calls.map(({ intent }) => intent), ['ui.contract.v2']);
        console.log('[form_contract_authority_browser] create-defaults-missing-title PASS');
        continue;
      }
      if (mode === 'create-defaults-no-grant') {
        await page.waitForSelector('[data-state="loading"]');
        if (!renderers.some(url => url.includes('/ContractFormPage.vue'))) {
          await page.waitForRequest(request => request.url().includes('/src/pages/ContractFormPage.vue'), { timeout: 12000 });
        }
        assert.equal(calls.some(({ op }) => op === 'default_get'), false);
        releaseFormModule();
      }
      if (pendingRecordRead) {
        await pendingRecordRead;
        if (mode === 'create-defaults-early') releaseFormModule();
        await form.and(page.locator('[data-state="loading"]')).waitFor({ timeout: 20000 });
        assert.equal(await form.locator('[data-workspace-primary-content]').count(), 0,
          'a cold form must not mount the editable tree before its record read finishes');
        releaseRecordRead();
      }
      if (gap) {
        const status = form.locator(`[data-contract-gap=${JSON.stringify(gap)}][role="alert"]`);
        await status.waitFor({ timeout: 20000 });
        assert.match(await status.innerText(), new RegExp(reason));
        assert.match(await status.getAttribute('data-contract-gap-layer') || '', /^P0:smart_core:/);
        assert.equal(await form.locator('[data-workspace-primary-content]').count(), 0);
        assert.equal(await form.getByRole('button', { name: /保存|提交/ }).count(), 0);
        assert.deepEqual(calls.map(({ intent }) => intent), ['ui.contract.v2']);
      } else {
        await page.locator(`[data-form-record="${createCase ? 'new' : '17'}"][data-state="ok"]`).waitFor({ timeout: 20000 });
        assert.equal(await form.locator('[data-contract-gap]').count(), 0);
        await form.locator('[data-workspace-primary-content]').waitFor();
        if (!createCase && !['valid', 'delayed-read', 'early-read', 'early-read-context-changed', 'relation-search', 'relation-tags', 'relation-collection', 'relation-controls', 'onchange-authority'].includes(mode)) {
          assert.equal(await form.getByRole('button', { name: /保存|提交/ }).count(), 0);
        }
        if (createCase) {
          assert.ok(declaredCreateTitle, 'the supplied create contract must declare its page title');
          const heading = form.getByRole('heading', { level: 1 });
          assert.equal(await heading.innerText(), declaredCreateTitle,
            'the visible form heading must match the title returned by the contract');
          const defaults = calls.filter(({ intent, op }) => intent === 'api.data' && op === 'default_get');
          assert.equal(defaults.length, 1, 'the create form consumes one defaults request');
          assert.deepEqual(defaults[0].fields, ['name']);
          assert.equal(defaults[0].context.active_test, false);
          assert.equal(await form.locator('[data-field-name="name"] input').inputValue(), '契约初始化默认值');
        } else {
          assert.ok(calls.some(({ intent, op }) => intent === 'api.data' && op === 'read'), JSON.stringify(calls));
        }
        assert.ok(calls.every(({ intent, op }) => intent !== 'execute_button' && !['create', 'write', 'unlink'].includes(op)));
      }
      if (mode === 'early-read') {
        assert.equal(calls.filter(({ intent }) => intent === 'ui.contract.v2').length, 1,
          'the committed route consumes the contract read completed while its code was loading');
      }
      if (mode === 'early-read-context-changed') {
        assert.equal(calls.filter(({ intent }) => intent === 'ui.contract.v2').length, 2,
          'the new context must read its own contract after discarding the early reply');
      }
      assert.ok(renderers.some(url => url.includes('/ContractFormPage.vue')));
      assert.ok(!renderers.some(url => url.includes('/ActionView.vue')));
      if (mode === 'create-defaults-early') {
        await page.evaluate(() => window.mountList());
        const list = page.locator('#list-fixture');
        const tools = list.getByRole('group', { name: '列表操作' });
        const searchBox = await tools.getByRole('search').boundingBox();
        const actionBox = await tools.getByText('导出').boundingBox();
        assert.ok(searchBox.width > 0 && actionBox.width > 0 && searchBox.x + searchBox.width <= actionBox.x);
        const scroll = list.locator('[data-table-scroll-region]');
        await scroll.waitFor({ timeout: 5000 });
        const first = scroll.locator('tbody tr td').first();
        assert.equal((await first.innerText()).trim(), '1');
        const header = list.locator('[data-column="id"].cell-sortable').first();
        await header.hover();
        const metrics = await header.evaluate(node => {
          const sort = node.querySelector('.column-sort-btn');
          const css = getComputedStyle(sort);
          const drag = node.querySelector('.column-drag-handle').getBoundingClientRect();
          const resize = node.querySelector('.column-resize-handle').getBoundingClientRect();
          return {
            token: Number(css.getPropertyValue('--sc-component-table-cell-padding-x')),
            padding: parseFloat(css.paddingInlineStart),
            labelRight: sort.querySelector('.column-sort-label').getBoundingClientRect().right,
            dragLeft: drag.left, dragRight: drag.right, resizeLeft: resize.left, resizeRight: resize.right,
          };
        });
        assert.ok(metrics.token > 0 && metrics.padding === metrics.token, JSON.stringify(metrics));
        assert.ok(metrics.labelRight <= metrics.dragLeft && metrics.dragLeft < metrics.dragRight
          && metrics.dragRight <= metrics.resizeLeft && metrics.resizeLeft < metrics.resizeRight, JSON.stringify(metrics));
        const drag = header.locator('.column-drag-handle');
        const resize = header.locator('.column-resize-handle');
        await drag.click({ timeout: 4000 });
        await drag.dispatchEvent('dragstart', { dataTransfer: await page.evaluateHandle(() => new DataTransfer()) });
        await drag.dispatchEvent('dragend');
        await resize.click({ timeout: 4000 });
        await resize.press('ArrowLeft');
        await resize.press('Shift+ArrowRight');
        assert.deepEqual(await page.evaluate(() => window.headerEvents), ['drag', 'resize', -10, 40]);
        console.log('[header-controls] PASS', metrics);
        await list.locator('[data-column="id"] .column-sort-btn').first().click();
        assert.equal((await first.innerText()).trim(), '65');
        assert.deepEqual(await page.evaluate(() => window.headerEvents), ['drag', 'resize', -10, 40, 'sort']);
        const x = (await first.boundingBox()).x;
        await scroll.evaluate(node => { node.scrollLeft = 240; });
        await page.waitForFunction(() => document.querySelector('[data-table-scroll-region]')?.scrollLeft > 0);
        assert.ok(Math.abs((await first.boundingBox()).x - x) < 2, 'first column must remain fixed');
        const name = form.locator('[data-field-name="name"] input').first();
        const original = await name.inputValue();
        await name.fill('尚未保存的打印输入');
        const password = list.locator('input[type="password"]');
        await password.evaluate(input => { input.type = 'text'; });
        await page.evaluate(() => window.dispatchEvent(new Event('beforeprint')));
        await page.emulateMedia({ media: 'print' });
        assert.equal(await form.locator('[data-print-value="尚未保存的打印输入"]').count(), 1);
        assert.equal(await form.locator('[data-print-value="private-fixture"]').count(), 0);
        assert.equal(await list.locator('[data-sensitive="true"]').first().isVisible(), false);
        assert.equal(await list.locator('tbody tr').count(), 65);
        assert.ok(await list.locator('thead .column-sort-label').first().isVisible());
        assert.equal(await tools.isVisible(), false);
        const geometry = await list.locator('table').first().evaluate(table => ({
          width: table.offsetWidth, sheet: document.documentElement.clientWidth,
          header: getComputedStyle(table.tHead).display,
        }));
        assert.equal(geometry.header, 'table-header-group');
        assert.ok(geometry.width > 0 && geometry.width <= geometry.sheet, JSON.stringify(geometry));
        await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
        assert.equal(await form.locator('[data-print-value]').count(), 0);
        const pdf = await page.pdf({ format: 'A4', path: '.runtime/fe-std-01b-03/current-form.pdf' });
        const pages = pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)?.length || 0;
        assert.ok(pdf.subarray(0, 5).equals(Buffer.from('%PDF-')) && pages > 1);
        await page.emulateMedia({ media: 'screen' });
        assert.equal(await form.locator('[data-print-value]').count(), 0);
        assert.equal(await name.inputValue(), '尚未保存的打印输入');
        await name.fill(original);
        console.log('[list-print] PASS layout sort fixed scroll sensitive cleanup rows=65 pages=' + pages);
      }
      if (mode === 'reference' || mode === 'reference-denied') {
        const display = mode === 'reference' ? 'project.project #24' : '#24（缺少目标模型）';
        await form.getByText(display, { exact: true }).waitFor();
        assert.equal(await form.getByText('stale.model #24', { exact: true }).count(), 0);
        const read = calls.find(call => call.intent === 'api.data' && call.op === 'read');
        assert.ok(read.fields.includes('source_id'));
        assert.ok(!read.fields.includes('source_model'));
      }
      if (mode === 'relation-search') {
        const controls = form.locator('[data-semantic-component="ScRelationField"] input');
        const control = controls.first();
        const sibling = controls.last();
        assert.equal(await controls.count(), 2);
        await control.click();
        await control.fill('REF-700');
        await page.getByRole('option', { name: '阶段 10', exact: true }).waitFor({ timeout: 8000 });
        const searches = calls.filter(call => call.op === 'list' && call.search === 'REF-700');
        assert.equal(searches.length, 1);
        assert.equal(searches[0].model, 'project.project.stage');
        assert.equal(searches[0].limit, 12);
        assert.deepEqual(searches[0].relationContext, { model: 'project.project', record_id: recordId,
          view_id: 9, field: 'stage_id', locator: '/form[1]/field[2]' });
        assert.equal(await sibling.inputValue(), '', 'typing in one position must not populate its sibling');
        await sibling.click();
        await Promise.all([
          page.waitForResponse(response => response.request().postDataJSON()?.params?.search_term === 'REF-701'),
          sibling.fill('REF-701'),
        ]);
        const siblingSearch = calls.find(call => call.search === 'REF-701');
        assert.equal(siblingSearch.relationContext.locator, '/form[1]/field[3]');
        await control.click();
        await control.fill('REF-700');
        await page.getByRole('option', { name: '阶段 10', exact: true }).click();
        await page.waitForFunction(() => document.querySelector('[data-semantic-component="ScRelationField"] input')?.value === '阶段 10');
        await form.getByText('有未保存修改（1 项）', { exact: true }).waitFor();
        assert.ok(!calls.some(({ op }) => op === 'write' || op === 'create'));
      }
      if (manyCase) {
        const tags = form.locator('[data-semantic-component="ProfessionalManyToManySelect"]');
        const control = tags.locator('input');
        const field = form.locator('[data-field-name="stage_id"][data-component-key]');
        assert.equal(await field.getAttribute('data-component-key', { timeout: 5000 }),
          collectionCase ? 'sc.relation.many2many' : 'sc.select.tags');
        const candidateCalls = () => calls.filter(call => call.model === 'project.tags' && call.op === 'list');
        const defaultOption = page.getByText('默认候选标签', { exact: true });
        const name = form.getByRole('textbox', { name: /^Name/ });
        const selectedTag = tags.getByText('已有标签', { exact: true });
        await selectedTag.waitFor();
        await page.waitForTimeout(400);
        assert.equal(candidateCalls().length, 0, 'mount hydrates selected labels without a candidate request');
        await selectedTag.click();
        await defaultOption.waitFor({ timeout: 8000 });
        assert.equal(candidateCalls().length, 1);
        assert.equal(candidateCalls()[0].limit, 6);
        assert.equal(candidateCalls()[0].relationContext.locator, '/form[1]/field[2]');
        await name.click();
        await defaultOption.waitFor({ state: 'hidden' });
        await selectedTag.click();
        await defaultOption.waitFor({ timeout: 8000 });
        await page.waitForTimeout(400);
        assert.equal(candidateCalls().length, 1, 'reopen reuses the current empty-keyword candidates');
        await control.fill('remote');
        const searched = page.getByText('搜索结果标签', { exact: true });
        await searched.waitFor();
        assert.equal(await page.getByText('创建「remote」', { exact: true }).count(), 0);
        await form.getByText('尚未修改', { exact: true }).waitFor();
        await searched.click();
        await name.click();
        await tags.getByText('搜索结果标签', { exact: true }).waitFor();
        await form.getByText('有未保存修改（1 项）', { exact: true }).waitFor();
        await page.waitForTimeout(400);
        assert.deepEqual(candidateCalls().map(call => call.search), [undefined, 'remote']);
        assert.ok(!calls.some(({ op }) => op === 'write' || op === 'create'));
        if (collectionCase) {
          for (const call of candidateCalls()) {
            assert.deepEqual(call.context.allowed_company_ids, [7]);
            assert.deepEqual(call.domain, [['active', '=', true]]);
            assert.deepEqual(call.relationContext, { model: 'project.project', record_id: recordId,
              view_id: 9, field: 'stage_id', locator: '/form[1]/field[2]' });
          }
          await Promise.all([
            page.waitForResponse(response => response.url().includes('/api/v1/intent')
              && response.request().postDataJSON()?.params?.op === 'write', { timeout: 8000 }),
            form.getByRole('button', { name: legacySave.label, exact: true }).click({ timeout: 5000 }),
          ]);
          assert.deepEqual(calls.filter(call => call.op === 'write').map(call => [call.model, call.vals]),
            [['project.project', { stage_id: [[4, 32]] }]]);
          assert.ok(!calls.some(call => ['create', 'relation_quick_create'].includes(call.op)));
        }
      }
      if (mode === 'relation-controls') {
        await form.locator('[data-semantic-component="ScRelationField"]').click();
        await page.getByRole('button', { name: 'search_more', exact: true }).click();
        const dialog = page.getByRole('dialog');
        await dialog.getByText('默认范围记录', { exact: true }).first().waitFor({ timeout: 8000 });
        await dialog.getByText('常规（3）', { exact: true }).waitFor();
        await dialog.getByText('进行中', { exact: true }).click();
        assert.equal(await dialog.getByText('常规（3）', { exact: true }).count(), 0,
          'changing the filter must hide the previous result count until the next search');
        await dialog.getByText('常规', { exact: true }).click();
        await dialog.getByLabel('分组方式', { exact: true }).click();
        await page.getByText('按优先级', { exact: true }).click();
        await dialog.getByRole('button', { name: '搜索', exact: true }).click();
        await dialog.getByText('第一页阶段', { exact: true }).first().waitFor({ timeout: 8000 });
        await dialog.getByRole('button', { name: '分组下一页', exact: true }).click();
        await dialog.getByText('第二页阶段', { exact: true }).first().waitFor({ timeout: 8000 });
        const searches = calls.filter(call => call.relationSearch);
        assert.equal(searches.length, 3);
        assert.deepEqual(searches[1].relationSearch, {
          source: { model: 'project.project', record_id: recordId, view_id: 9, field: 'stage_id', locator: '/form[1]/field[2]', entry: null },
          view_token: 'fixture-search-view', filters: [{ id: 'open' }], group_by: 'priority',
          facets: ['kind'], facet_values: { kind: [7] },
        });
        assert.deepEqual(searches[2].rowOffsets, { high: 12 });
        assert.ok(searches.every(call => !call.relationContext));
        const query = dialog.getByRole('searchbox');
        await query.fill('阶段甲');
        await dialog.getByText('按回车或点击“搜索”查看结果').waitFor();
        assert.doesNotMatch(await dialog.innerText(), /暂无数据|未找到匹配记录/);
        await query.evaluate(el => el.dispatchEvent(new KeyboardEvent('keydown', {
          key:'Enter', code:'Enter', bubbles:true, isComposing:true,
        })));
        assert.equal(calls.filter(call => call.relationSearch).length, 3);
        await query.press('Enter');
        await dialog.getByText('第一页阶段', {exact:true}).first().waitFor({timeout:8000});
        const keyboard = calls.filter(call => call.relationSearch && call.search === '阶段甲');
        assert.equal(keyboard.length, 1);
        assert.deepEqual(keyboard[0].relationSearch, searches[1].relationSearch);
        await dialog.getByRole('button', { name: '搜索', exact: true }).click();
        await dialog.getByText('第一页阶段', {exact:true}).first().waitFor({timeout:8000});
        const repeated = calls.filter(call => call.relationSearch && call.search === '阶段甲');
        assert.equal(repeated.length, 2);
        assert.deepEqual(repeated[0], repeated[1]);
      }
      if (mode === 'onchange-authority') {
        const name = form.getByRole('textbox', { name: /^Name/ });
        const note = form.getByRole('textbox', { name: 'Primary note', exact: true });
        const sibling = form.getByRole('textbox', { name: 'Sibling note', exact: true });
        await note.waitFor({ state: 'hidden' });
        await Promise.all([
          page.waitForResponse(response => response.request().postDataJSON()?.params?.values?.name === 'Partial', { timeout: 8000 }),
          name.fill('Partial', { timeout: 8000 }),
        ]);
        await name.fill('Unlock');
        await note.waitFor({ timeout: 8000 });
        await sibling.waitFor({ state: 'hidden' });
        await note.fill('Edit after release');
        await name.fill('Lock');
        await note.waitFor({ state: 'hidden', timeout: 8000 });
        const requests = calls.filter(call => call.intent === 'api.onchange');
        assert.equal(requests.length, 3);
        for (const request of requests) {
          assert.equal(request.includeV2, true);
          assert.equal(request.viewId, 9);
          assert.deepEqual(request.context.allowed_company_ids, [7]);
        }
      }
      assert.deepEqual(errors, []);
      console.log(`[form_contract_authority_browser] ${mode} PASS`);
    } catch (error) {
      throw new Error(`${mode}: ${error.message}\npage errors=${JSON.stringify(errors)}\ncalls=${JSON.stringify(calls)}\nDOM=${(await page.locator('body').innerText()).slice(0, 1300)}`, { cause: error });
    } finally {
      releasePageModule?.();
      releaseRecordRead?.();
      releaseFormModule?.();
      await page.close();
    }
  }
  const sectionPage = await browser.newPage();
  try {
    await sectionPage.goto(`${base}/__form_contract_authority.html?case=section-navigation`);
    await sectionPage.locator('[data-section-link="first"][aria-current="location"]').waitFor();
    await sectionPage.getByRole('button', { name: 'Second section', exact: true }).click();
    await sectionPage.locator('[data-section-link="second"][aria-current="location"]').waitFor();
    await sectionPage.waitForFunction(() => document.activeElement?.id === 'second-section');
    console.log('[form_contract_authority_browser] section-navigation PASS');
  } finally {
    await sectionPage.close();
  }
  console.log(`[form_contract_authority_browser] PASS cases=${cases.length} actual_scene_route=true fixture_contract=true`);
} finally {
  await browser?.close();
  await server.close();
}
