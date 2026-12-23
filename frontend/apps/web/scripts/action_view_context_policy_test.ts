import assert from 'node:assert';
import { useActionViewLoadRequestRuntime } from '../src/app/action_runtime/useActionViewLoadRequestRuntime';
import {
  resolveLoadContextStateApply,
  resolveLoadDomainStateApply,
  resolveLoadRequestPayloadState,
} from '../src/app/runtime/actionViewLoadDomainContextRequestRuntime';
import { contextOperationAllowed, parseOdooDictLiteral } from '../src/app/actionViewContextPolicy';

// Python dict literal
assert.strictEqual(contextOperationAllowed("{'create': False, 'edit': False, 'delete': False}", 'create'), false);
assert.strictEqual(contextOperationAllowed("{'create': True}", 'create'), true);
// JSON
assert.strictEqual(contextOperationAllowed('{"create": false}', 'create'), false);
// False / 0 / "false"
assert.strictEqual(contextOperationAllowed("{'create': 0}", 'create'), false);
assert.strictEqual(contextOperationAllowed("{'create': 'false'}", 'create'), false);
assert.strictEqual(contextOperationAllowed("{'create': 'False'}", 'create'), false);
// quoted strings with an escaped single quote: verify the parsed value, not only the boolean
const escapedQuoteContext = String.raw`{'note': 'it\'s ok', 'create': False}`;
const escapedQuoteParsed = parseOdooDictLiteral(escapedQuoteContext);
assert.strictEqual(escapedQuoteParsed?.note, "it's ok");
assert.strictEqual(escapedQuoteParsed?.create, false);
assert.strictEqual(contextOperationAllowed(escapedQuoteContext, 'create'), false);
// nested context: top-level operation flag is authoritative, nested value does not affect it
assert.strictEqual(contextOperationAllowed("{'context': {'create': False}}", 'create'), true);
// malformed context fails closed (must not render a declared read-only operation)
assert.strictEqual(contextOperationAllowed("{'create': False", 'create'), false);
assert.strictEqual(contextOperationAllowed("not a dict", 'create'), false);
// ordinary action without explicit restrictions
assert.strictEqual(contextOperationAllowed('', 'create'), true);
assert.strictEqual(contextOperationAllowed(undefined, 'create'), true);
assert.strictEqual(contextOperationAllowed("{'edit': False}", 'create'), true);

// parseOdooDictLiteral contract
assert.deepStrictEqual(parseOdooDictLiteral("{'a': True, 'b': None}"), { a: true, b: null });
assert.deepStrictEqual(parseOdooDictLiteral(''), {});
assert.strictEqual(parseOdooDictLiteral('{broken'), null);
assert.strictEqual(parseOdooDictLiteral('[]'), null);


const { executeLoadDataRequest } = useActionViewLoadRequestRuntime();
const routeContextRaw = '{"default_user_id":15}';
const sourceContextRaw = "{**({'active_test': user.active}), **({'default_user_id': 15})}";
const filterContextRaw = "{'group_by': 'role_id'}";
const filterDomainRaw = "[('state', '=', 'active')]";
const ref = <T>(value: T) => ({ value });
const noFields = () => [] as string[];
const contract = (params: Record<string, unknown>) =>
  ({ primaryDataSource: { params }, widgetsByFieldCode: new Map() } as Parameters<typeof executeLoadDataRequest>[0]['contract']);

async function captureCollectionRequest(params: Record<string, unknown>, filterRaw: string) {
  let payload: Record<string, unknown> | undefined;
  await executeLoadDataRequest({
    contract: contract(params),
    viewMode: 'tree',
    listProfile: {},
    resolvedModel: 'sc.user.role.assignment',
    actionId: 1,
    searchTerm: '',
    sortLabel: '',
    activeGroupByField: '',
    listOffset: 0,
    groupWindowOffset: 0,
    groupSampleLimit: 3,
    contractLimit: 40,
    groupPageOffsets: {},
    routeContextRaw,
    resolveEffectiveFilterDomainRaw: () => filterDomainRaw,
    resolveEffectiveFilterDomain: () => [['role_id', '=', 2]],
    resolveEffectiveRequestContext: () => ({ filter_marker: true }),
    resolveEffectiveRequestContextRaw: () => filterRaw,
    mergeSceneDomain: (base, extra) => [...(base ?? []), ...(extra ?? [])],
    mergeActiveFilterDomain: (base) => base ?? [],
    mergeContext: (base, extra) => ({ ...base, ...extra }),
    metaDomainRaw: [['user_id', '=', 15]],
    sceneFiltersRaw: [],
    metaContextRaw: {},
    extractColumnsFromContract: () => ['id'],
    convergeColumnsForSurface: (fields) => fields,
    extractKanbanFields: noFields,
    extractKanbanProfile: () => ({}),
    extractAdvancedViewFields: noFields,
    resolveRequestedFields: (fields) => fields,
    uniqueFields: (fields) => [...new Set(fields)],
    resolveLoadKanbanFieldApplyState: () => ({
      advancedFields: [], kanbanFields: [], kanbanTitleFieldHint: '', kanbanPrimaryFields: [],
      kanbanSecondaryFields: [], kanbanStatusFields: [], kanbanMetricFields: [], kanbanQuickActionCount: 0,
    }),
    resolveLoadPreflightFieldFlags: () => ({ hasActiveField: false, hasAssigneeField: false }),
    loadAssigneeOptions: async () => {},
    resolveLoadRequestedFieldsApplyState: () => ({ requestedFields: ['id'] }),
    resolveLoadMissingTreeColumnsErrorState: () => ({}),
    resolveLoadMissingColumnsApplyState: () => ({
      shouldBlock: false, message: '', statusInput: { error: '', recordsLength: 0 },
    }),
    resolveLoadDomainStateApply: (input) => resolveLoadDomainStateApply(input as Parameters<typeof resolveLoadDomainStateApply>[0]),
    resolveLoadContextStateApply: (input) => resolveLoadContextStateApply(input as Parameters<typeof resolveLoadContextStateApply>[0]),
    resolveLoadRequestPayloadState: (input) => resolveLoadRequestPayloadState(input as Parameters<typeof resolveLoadRequestPayloadState>[0]),
    listRecordsRaw: async (request) => { payload = request; return {}; },
    currentErrorMessage: () => '',
    warn: () => {},
    advancedFieldsRef: ref([]),
    kanbanFieldsRef: ref([]),
    kanbanTitleFieldHintRef: ref(''),
    kanbanPrimaryFieldsRef: ref([]),
    kanbanSecondaryFieldsRef: ref([]),
    kanbanStatusFieldsRef: ref([]),
    kanbanMetricFieldsRef: ref([]),
    kanbanQuickActionCountRef: ref(0),
    hasActiveFieldRef: ref(false),
    hasAssigneeFieldRef: ref(false),
  });
  assert.ok(payload);
  return payload;
}

const structuredContext = { default_user_id: 15 };
const dynamicRequest = await captureCollectionRequest({ context: structuredContext, context_raw: sourceContextRaw }, filterContextRaw);
assert.deepEqual(dynamicRequest.context, { default_user_id: 15, filter_marker: true });
assert.equal(dynamicRequest.context_raw, sourceContextRaw);
assert.equal(dynamicRequest.filter_context_raw, filterContextRaw);
assert.deepEqual(dynamicRequest.domain, [['user_id', '=', 15], ['role_id', '=', 2]]);
assert.equal(dynamicRequest.domain_raw, filterDomainRaw);

const deduplicatedRequest = await captureCollectionRequest({ context: structuredContext, context_raw: '' }, '');
assert.deepEqual(deduplicatedRequest.context, { default_user_id: 15, filter_marker: true });
assert.equal(deduplicatedRequest.context_raw, undefined);
assert.equal(deduplicatedRequest.filter_context_raw, undefined);
assert.equal((await captureCollectionRequest({ context_raw: '' }, filterContextRaw)).context_raw, filterContextRaw);

console.log('action_view_context_policy_test PASS');
