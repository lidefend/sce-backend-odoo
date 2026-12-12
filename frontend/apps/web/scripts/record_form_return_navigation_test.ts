import assert from 'node:assert/strict';
import { ref } from 'vue';
import { useRecordPageLifecycle } from '../src/pages/contractForm/useRecordPageLifecycle.ts';
import { resolveCreateFormActivityRedirect } from '../src/app/recordFormActivityRoute.ts';
import {
  createRecordFormReturnHandler,
  executeRecordFormReturn,
  hasInAppReturnHistory,
  resolveRecordFormReturnFallbackRoute,
  useCreatedRecordNavigationRuntime,
} from '../src/pages/contractForm/useCreatedRecordNavigationRuntime.ts';

const cases: Array<{ name: string; run: () => void | Promise<void> }> = [];
let passed = 0;

function check(name: string, run: () => void | Promise<void>) {
  cases.push({ name, run });
}

// --- create-form activity identity must preserve the navigation mode --------

check('create form gains an activity identity without forcing replace', () => {
  const redirect = resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt_create' },
    query: { render_profile: 'create' },
    hash: '',
    createActivityInstanceId: () => 'ap_abc',
  });
  assert.deepEqual(redirect, {
    name: 'page',
    params: { sceneKey: 'finance.receipt_create' },
    query: { render_profile: 'create', activity_page_id: 'ap_abc' },
    hash: '',
  });
  assert.equal(Object.prototype.hasOwnProperty.call(redirect as object, 'replace'), false);
});

check('an existing activity identity is left untouched', () => {
  assert.equal(resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt_create' },
    query: { render_profile: 'create', activity_page_id: 'ap_existing' },
    hash: '',
    createActivityInstanceId: () => 'ap_new',
  }), null);
});

check('activity identity redirect only applies to create routes', () => {
  assert.equal(resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt' },
    query: { render_profile: 'edit' },
    hash: '',
    createActivityInstanceId: () => 'ap_new',
  }), null);
  assert.equal(resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: {},
    query: { activity_page_id: 'ap_existing' },
    hash: '',
    createActivityInstanceId: () => 'ap_new',
  }), null);
});

check('only a Scene create profile is treated as a create form', () => {
  const redirect = resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt_create' },
    query: { render_profile: 'create' },
    hash: '#top',
    createActivityInstanceId: () => 'ap_record',
  });
  assert.ok(redirect);
  assert.equal(redirect?.hash, '#top');
  assert.equal(redirect?.query.activity_page_id, 'ap_record');
});

check('a saved record does not gain a draft identity', () => {
  assert.equal(resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt' },
    query: { render_profile: 'create', record_id: '39' },
    hash: '',
    createActivityInstanceId: () => 'ap_unused',
  }), null);
});

check('activity identity injection never carries a navigation mode of its own', () => {
  // The caller decides push vs replace. The redirect must expose no mode key at
  // all, so a caller that replaces keeps replacing (no extra history entry) and
  // a caller that pushes keeps pushing. Asserting the exact key set catches a
  // future `push`/`replace` flag being reintroduced.
  const redirect = resolveCreateFormActivityRedirect({
    routeName: 'page',
    routeParams: { sceneKey: 'finance.receipt_create' },
    query: { render_profile: 'create' },
    hash: '',
    createActivityInstanceId: () => 'ap_mode',
  });
  assert.ok(redirect);
  assert.deepEqual(Object.keys(redirect as object).sort(), ['hash', 'name', 'params', 'query']);
});

// --- record form return ----------------------------------------------------

check('in-app history entry is detected from router history state', () => {
  assert.equal(hasInAppReturnHistory({ back: '/p/workspace.home', current: '/p/finance.receipt_create' }), true);
  assert.equal(hasInAppReturnHistory({ back: null, current: '/p/finance.receipt_create' }), false);
  assert.equal(hasInAppReturnHistory({ back: '', current: '/p/finance.receipt_create' }), false);
  assert.equal(hasInAppReturnHistory(null), false);
  assert.equal(hasInAppReturnHistory(undefined), false);
});

check('fallback entry comes from the declared contract route only', () => {
  assert.equal(resolveRecordFormReturnFallbackRoute('/p/finance.receipt'), '/p/finance.receipt');
  assert.equal(resolveRecordFormReturnFallbackRoute('  /p/finance.receipt '), '/p/finance.receipt');
  assert.equal(resolveRecordFormReturnFallbackRoute(''), '');
  assert.equal(resolveRecordFormReturnFallbackRoute(undefined), '');
  assert.equal(resolveRecordFormReturnFallbackRoute('sc.receipt.income'), '');
});

check('direct create link returns to the contract entry route', async () => {
  const calls: string[] = [];
  const mode = await executeRecordFormReturn({
    query: { menu_id: '338' },
    relationModel: 'sc.receipt.income',
    embedded: false,
    postCancel: () => calls.push('cancel'),
    navigateBack: () => calls.push('back'),
    hasInAppHistoryEntry: () => false,
    fallbackRoute: () => '/p/finance.receipt',
    navigateFallback: (route) => calls.push(`fallback:${route}`),
  });
  assert.equal(mode, 'fallback');
  assert.deepEqual(calls, ['fallback:/p/finance.receipt']);
});

check('in-app create returns through browser history', async () => {
  const calls: string[] = [];
  const mode = await executeRecordFormReturn({
    query: { menu_id: '338' },
    relationModel: 'sc.receipt.income',
    embedded: false,
    postCancel: () => calls.push('cancel'),
    navigateBack: () => calls.push('back'),
    hasInAppHistoryEntry: () => true,
    fallbackRoute: () => '/p/finance.receipt',
    navigateFallback: (route) => calls.push(`fallback:${route}`),
  });
  assert.equal(mode, 'history');
  assert.deepEqual(calls, ['back']);
});

check('embedded relation dialog still cancels without navigating', async () => {
  const calls: string[] = [];
  const mode = await executeRecordFormReturn({
    query: {
      relation_create_mode: 'dialog',
      relation_dialog_nonce: 'dialog-nonce-0001',
      relation_return_field: 'partner_id',
      relation_return_model: 'res.partner',
      activity_page_id: 'ap_1',
    },
    relationModel: 'res.partner',
    embedded: true,
    postCancel: (message) => calls.push(`cancel:${String((message as { type?: string }).type || '')}`),
    navigateBack: () => calls.push('back'),
    hasInAppHistoryEntry: () => false,
    fallbackRoute: () => '/p/finance.receipt',
    navigateFallback: (route) => calls.push(`fallback:${route}`),
  });
  assert.equal(mode, 'dialog_cancel');
  assert.deepEqual(calls, ['cancel:sc.relation_record_cancelled.v1']);
});

check('no contract entry route keeps the plain history return', async () => {
  const calls: string[] = [];
  const mode = await executeRecordFormReturn({
    query: {},
    relationModel: 'sc.receipt.income',
    embedded: false,
    postCancel: () => calls.push('cancel'),
    navigateBack: () => calls.push('back'),
    hasInAppHistoryEntry: () => false,
    fallbackRoute: () => '',
    navigateFallback: (route) => calls.push(`fallback:${route}`),
  });
  assert.equal(mode, 'history');
  assert.deepEqual(calls, ['back']);
});

check('fallback is not used when no fallback handler is supplied', async () => {
  const calls: string[] = [];
  const mode = await executeRecordFormReturn({
    query: {},
    relationModel: 'sc.receipt.income',
    embedded: false,
    postCancel: () => calls.push('cancel'),
    navigateBack: () => calls.push('back'),
    hasInAppHistoryEntry: () => false,
    fallbackRoute: () => '/p/finance.receipt',
  });
  assert.equal(mode, 'history');
  assert.deepEqual(calls, ['back']);
});

check('return handler consumes live authority only after unsaved confirmation', async () => {
  const previousWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  const view = { parent: null as unknown, location: { origin: 'http://localhost' } };
  view.parent = view;
  Object.defineProperty(globalThis, 'window', { configurable: true, value: view });
  try {
    let allow = false;
    let authority = '/m/one';
    const visits: string[] = [];
    const params = {
      route: { query: {} },
      router: { options: { history: { state: {} } }, back: () => { visits.push('back'); },
        replace: async (target: string) => { visits.push(target); } },
      model: () => 'x.document', authorityRoute: () => authority,
      navigateAfterConfirm: async (navigate: () => Promise<void>) => {
        if (!allow) return false;
        await navigate();
        return true;
      },
    };
    const navigate = createRecordFormReturnHandler(params as unknown as Parameters<typeof createRecordFormReturnHandler>[0]);
    await navigate();
    assert.deepEqual(visits, [], 'rejected confirmation must not navigate');
    allow = true;
    authority = '/m/two';
    await navigate();
    assert.deepEqual(visits, ['/m/two'], 'use current authority, not factory-time authority');
  } finally {
    if (previousWindow) Object.defineProperty(globalThis, 'window', previousWindow);
    else Reflect.deleteProperty(globalThis, 'window');
  }
});

check('action contract errors retain their authority without a model fallback', async () => {
  for (const status of [403, 404, 409, 500, 0]) {
    const failure = Object.assign(new Error('authoritative failure'), { status });
    let fallbackCalls = 0;
    const lifecycle = useRecordPageLifecycle({
      contract: ref(null), v2ContractStore: ref(null), v2ContractDecodeError: ref(''),
      renderProfile: ref('readonly'), model: ref('x.document'), actionId: ref(8),
      recordId: ref(99), menuId: ref(7), route: { query: {} },
      requestedSurface: ref('user'), requestedSourceMode: ref('backend_internal'),
      buildRouteContractContext: () => ({}), toPositiveInt: () => 0,
      loadActionContractV2: async () => { throw failure; },
      loadModelContractV2: async () => { fallbackCalls += 1; throw new Error('wrong authority'); },
    });
    await assert.rejects(lifecycle.loadContract(), error => error === failure);
    assert.equal(fallbackCalls, 0);
  }
});

check('a canonical form repeats its Scene read without switching to Action or Model contracts', async () => {
  const canonical = (revision: string) => ({
    snapshot: { pageInfo: { viewType: 'form', model: 'x.document' }, meta: { revision } },
    store: { revision },
  });
  const first = canonical('initial'), second = canonical('refreshed');
  const denied = new Error('Scene admission denied');
  const reads = [first, second, null, denied];
  const contract = ref(null);
  const store = ref(null);
  const lifecycle = useRecordPageLifecycle({
    route: { name: 'page' },
    model: ref('x.document'), recordId: ref(99), actionId: ref(8),
    contract, v2ContractStore: store, v2ContractDecodeError: ref(''), contractMeta: ref({}),
    contractAccessPolicy: ref({ mode: 'allow' }), coreFieldNames: ref([]), advancedExpanded: ref(false),
    renderProfile: ref('readonly'),
    readScenePageContract: async () => {
      const response = reads.shift();
      if (response instanceof Error) throw response;
      return response;
    },
    loadActionContractV2: () => assert.fail('a Scene form cannot load by Action'),
    loadModelContractV2: () => assert.fail('a Scene form cannot load by Model'),
  });
  assert.equal(await lifecycle.loadContract(), true);
  assert.deepEqual(store.value, first.store);
  assert.equal(await lifecycle.loadContract(), true);
  assert.deepEqual(store.value, second.store);
  assert.equal(await lifecycle.loadContract(), false, 'a detached read cannot start record hydration');
  assert.equal(store.value, null);
  await assert.rejects(lifecycle.loadContract(), error => error === denied);
});

check('a completed Scene contract cannot commit after the form loses its load lease', async () => {
  let complete!: (value: object) => void;
  const result = new Promise<object>(resolve => { complete = resolve; });
  let active = true;
  const contract = ref(null);
  const store = ref(null);
  const lifecycle = useRecordPageLifecycle({
    route: { name: 'page' }, model: ref('x.document'),
    contract, v2ContractStore: store, v2ContractDecodeError: ref(''),
    readScenePageContract: () => result,
  });
  const operation = lifecycle.loadContract(() => active);
  active = false;
  complete({
    snapshot: { pageInfo: { viewType: 'form', model: 'x.document' }, meta: {} },
    store: { revision: 'late' },
  });
  assert.equal(await operation, false);
  assert.deepEqual([contract.value, store.value], [null, null]);
});

check('late record 403 cannot navigate after the page loses ownership', async () => {
  for (const activeAtFailure of [false, true]) {
    let rejectLoad!: (error: unknown) => void;
    const pending = new Promise<never>((_resolve, reject) => { rejectLoad = reject; });
    let replaceCalls = 0;
    const active = ref(true);
    class ApiDenied extends Error {
      status = 403;
      reasonCode = 'PERMISSION_DENIED';
      traceId = 'late-denied';
    }
    const lifecycle = useRecordPageLifecycle({
      ApiError: ApiDenied,
      ContractAccessPolicyError: class extends Error {},
      ErrorCodes: { CAPABILITY_MISSING: 'CAPABILITY_MISSING' },
      actionId: ref(0), recordId: ref(1), menuId: ref(0), model: ref('x.document'),
      contract: ref(null), v2ContractStore: ref(null), v2ContractDecodeError: ref(''),
      contractAccessPolicy: ref({ mode: 'allow' }), coreFieldNames: ref([]), advancedExpanded: ref(false),
      renderProfile: ref('edit'), route: { query: {}, fullPath: '/p/document.record' },
      router: { replace: async () => { replaceCalls += 1; }, push: async () => {} },
      buildRouteContractContext: () => ({}), toPositiveInt: (value: unknown) => Number(value || 0),
      loadActionContractV2: async () => { throw new Error('unexpected action contract read'); },
      loadModelContractV2: () => pending,
      requestedSurface: ref(''), requestedSourceMode: ref(''),
      applyPageStatusEvent: () => {}, validationErrors: ref([]), validationFieldErrors: ref({}),
      showOne2manyErrors: ref(false), recordMissing: ref(false), loadError: {},
      renderErrorMessage: ref(''), isComponentActive: active,
      formRouteIdentity: () => 'x.document:1', clearRelationRuntime: () => {},
    });
    const reload = lifecycle.reload();
    active.value = activeAtFailure;
    rejectLoad(new ApiDenied('record access was revoked'));
    await reload;
    assert.equal(replaceCalls, activeAtFailure ? 1 : 0,
      activeAtFailure
        ? 'the active record still navigates on its current 403'
        : 'a deactivated record cannot navigate on its late 403');
  }
});

check('ordinary create success uses managed SPA replacement', async () => {
  const replacements: unknown[] = [];
  let resolved: unknown = null;
  const runtime = useCreatedRecordNavigationRuntime({
    applyProjectionRefreshPolicy: async () => {},
    currentQuery: () => ({ menu_id: '7', action_id: '9' }),
    sceneKey: () => 'document.record',
    isQuickIntakeMode: () => false,
    isStandardIntakeMode: () => false,
    modelName: () => 'x.document',
    resolveWorkspaceContextQuery: () => ({}),
    returnToIntakeList: async () => false,
    router: {
      resolve: (target: unknown) => {
        resolved = target;
        return target;
      },
      replace: async (target: unknown) => { replacements.push(target); },
    } as never,
  });
  assert.equal(await runtime.navigateCreatedRecord({
    createdId: 88,
    createdLabel: 'Document',
  }), true);
  assert.deepEqual(resolved, {
    name: 'page',
    params: { sceneKey: 'document.record' },
    query: { record_id: '88' },
  }, 'created record handoff stays inside the Scene page ingress');
  assert.deepEqual(replacements, [resolved], 'created record handoff stays inside the SPA');
});

for (const testCase of cases) {
  await testCase.run();
  passed += 1;
  console.log(`ok ${passed} - ${testCase.name}`);
}
assert.ok(passed >= 11, `expected at least 11 cases, ran ${passed}`);
console.log(`record_form_return_navigation_test cases=${passed}`);
console.log(`PASS record_form_return_navigation_test cases=${passed}`);
