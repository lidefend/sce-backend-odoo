import assert from 'node:assert';
import { useActionViewRequestContextRuntime } from '../src/app/action_runtime/useActionViewRequestContextRuntime';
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
const presetDomainRaw = "[('state', '=', 'active')]";
const savedDomainRaw = "[('role_id', 'in', active_ids)]";
const routeDomainRaw = "[('user_id', '=', 15)]";
const ref = <T>(value: T) => ({ value });
const noFields = () => [] as string[];
const contract = (params: Record<string, unknown>) =>
  ({ primaryDataSource: { params }, widgetsByFieldCode: new Map() } as Parameters<typeof executeLoadDataRequest>[0]['contract']);

const filterChip = (key: string, context: Record<string, unknown>, contextRaw: string, domainRaw = '') =>
  ({ key, context, contextRaw, domain: [], domainRaw });

function buildRequestContext(
  preset = filterChip('preset', {}, ''),
  saved = filterChip('saved', {}, ''),
  group?: { field: string; context: Record<string, unknown>; contextRaw: string },
) {
  return useActionViewRequestContextRuntime({
    routeContext: () => ({ route_marker: true }),
    menuId: ref(null),
    activeField: ref(''),
    filterValue: ref('all'),
    contractFilterChips: ref([preset]),
    activeContractFilterKey: ref(preset.key),
    contractSavedFilterChips: ref([saved]),
    activeSavedFilterKey: ref(saved.key),
    activeCustomFilterDomain: ref([]),
    activeGroupSummaryDomain: ref([]),
    contractGroupByChips: ref(group ? [group] : []),
    activeGroupByField: ref(group?.field ?? ''),
  });
}

async function captureCollectionRequest(
  params: Record<string, unknown>,
  contextRuntime = buildRequestContext(),
  routeDomain?: string,
) {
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
    routeDomainRaw: routeDomain,
    resolveFilterDomainExpressions: contextRuntime.resolveFilterDomainExpressions,
    resolveEffectiveFilterDomain: () => [['role_id', '=', 2]],
    resolveRouteRequestContext: contextRuntime.resolveRouteRequestContext,
    resolveFilterContextLayers: contextRuntime.resolveFilterContextLayers,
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
const activePreset = filterChip('preset', { preset_only: 7, winner: 'preset' }, "{'active_test': False}", presetDomainRaw);
const emptyFavorite = filterChip('saved', {}, '{}');
const combinedRequest = await captureCollectionRequest(
  { context: structuredContext, context_raw: sourceContextRaw },
  buildRequestContext(activePreset, emptyFavorite),
);
assert.deepEqual(combinedRequest.filter_context, [
  { preset_only: 7, winner: 'preset' },
  "{'active_test': False}",
]);

const savedFavorite = filterChip('saved', { saved_only: 8, winner: 'saved' }, "{'saved_uid': uid}", savedDomainRaw);
const group = { field: 'role_id', context: { grouping_only: 9 }, contextRaw: "{'winner': 'group', 'group_uid': uid}" };
const dynamicRequest = await captureCollectionRequest(
  { context: structuredContext, context_raw: sourceContextRaw },
  buildRequestContext(activePreset, savedFavorite, group),
  routeDomainRaw,
);
assert.deepEqual(dynamicRequest.context, { default_user_id: 15, route_marker: true });
assert.equal(dynamicRequest.context_raw, sourceContextRaw);
assert.deepEqual(dynamicRequest.filter_context, [
  { preset_only: 7, winner: 'preset' },
  "{'active_test': False}",
  { saved_only: 8, winner: 'saved' },
  "{'saved_uid': uid}",
  { grouping_only: 9, group_by: 'role_id' },
  "{'winner': 'group', 'group_uid': uid}",
]);
assert.deepEqual(dynamicRequest.domain, [['user_id', '=', 15], ['role_id', '=', 2]]);
assert.equal(dynamicRequest.domain_raw, routeDomainRaw);
assert.deepEqual(dynamicRequest.filter_domain_raw, [presetDomainRaw, savedDomainRaw]);

const contractDomainRequest = await captureCollectionRequest(
  { domain_raw: presetDomainRaw },
  buildRequestContext(activePreset, savedFavorite),
);
assert.equal(contractDomainRequest.domain_raw, presetDomainRaw);
assert.deepEqual(contractDomainRequest.filter_domain_raw, [savedDomainRaw]);

const duplicateFilterRequest = await captureCollectionRequest(
  {},
  buildRequestContext(activePreset, filterChip('saved', {}, '', presetDomainRaw)),
);
assert.deepEqual(duplicateFilterRequest.filter_domain_raw, [presetDomainRaw]);

const deduplicatedRequest = await captureCollectionRequest({ context: structuredContext, context_raw: '' });
assert.deepEqual(deduplicatedRequest.context, { default_user_id: 15, route_marker: true });
assert.equal(deduplicatedRequest.context_raw, undefined);
assert.equal(deduplicatedRequest.filter_context, undefined);
const filterOnly = await captureCollectionRequest(
  { context_raw: '' },
  buildRequestContext(filterChip('preset', {}, filterContextRaw)),
);
assert.equal(filterOnly.context_raw, undefined);
assert.deepEqual(filterOnly.filter_context, [filterContextRaw]);
const fallbackRequest = await captureCollectionRequest({}, buildRequestContext(activePreset, savedFavorite));
assert.equal(fallbackRequest.context_raw, routeContextRaw);
assert.ok(Array.isArray(fallbackRequest.filter_context));

console.log('action_view_context_policy_test PASS');
