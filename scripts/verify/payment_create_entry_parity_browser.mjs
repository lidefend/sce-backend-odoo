import fs from 'node:fs';

const TIMEOUT = 45000;
const fields = ['state', 'type', 'project_id', 'contract_id', 'settlement_id', 'amount', 'partner_id'];

function differences(left, right, path = []) {
  if (Object.is(left, right)) return [];
  if (typeof left !== typeof right || left === null || right === null || typeof left !== 'object') return [path];
  if (Array.isArray(left) !== Array.isArray(right)) return [path];
  if (Array.isArray(left) && left.length !== right.length) return [path];
  return [...new Set([...Object.keys(left), ...Object.keys(right)])].sort().flatMap((key) => (
    Object.hasOwn(left, key) && Object.hasOwn(right, key)
      ? differences(left[key], right[key], [...path, key])
      : [[...path, key]]
  ));
}

function patchSemantics(result) {
  const { meta: _meta, ...patch } = result?.unified_page_patch_v2 ?? {};
  return { data: result?.data, patch };
}

function fieldSemantics(snapshot) {
  const output = {};
  const evaluated = snapshot?.statusContract?.widgetStatus ?? [];
  const visit = (nodes) => {
    for (const node of nodes ?? []) {
      for (const widget of node.widgetList ?? []) {
        const field = widget.fieldCode;
        if (!fields.includes(field)) continue;
        const status = evaluated.find((entry) => entry.widgetId === widget.widgetId) ?? {};
        (output[field] ??= []).push({
          widgetId: widget.widgetId, type: widget.fieldDescriptor?.fieldType,
          readonly: status.readonly, visible: status.visible, required: status.required,
          disabled: status.disabled, auth: status.auth,
        });
      }
      visit(node.children);
    }
  };
  visit(snapshot?.layoutContract?.containerTree);
  return output;
}

function saveSemantics(snapshot) {
  return (snapshot?.actionContract?.actionRuleList ?? [])
    .filter((rule) => rule.actionId === 'form.save')
    .map(({ allowed, disabled, actionSemantics }) => ({ allowed, disabled, actionSemantics }));
}

async function formControls(form) {
  return form.evaluate((surface, names) => {
    const controls = [...surface.querySelectorAll('[data-field-name]')]
      .filter((field) => names.includes(field.getAttribute('data-field-name')))
      .map((field) => ({
        field: field.getAttribute('data-field-name'),
        rendered: field.getClientRects().length > 0,
        inputs: [...field.querySelectorAll('input,select,textarea')].map((input) => ({
          value: input.value, readonly: Boolean(input.readOnly), disabled: Boolean(input.disabled),
          required: Boolean(input.required), rendered: input.getClientRects().length > 0,
        })),
      }));
    return { controls, save: [...surface.querySelectorAll('[data-canonical-action-id="form.save"]')]
      .map((button) => ({ disabled: button.hasAttribute('disabled'), rendered: button.getClientRects().length > 0 })) };
  }, fields);
}

function formResponseKind(payload, scene) {
  const params = payload?.params;
  if (payload?.intent === 'ui.contract.v2' && params?.scene_key === scene && params?.render_profile === 'create') {
    return 'contract';
  }
  if (params?.model !== 'payment.request') return '';
  if (payload.intent === 'api.data' && params.op === 'default_get') return 'defaults';
  if (payload.intent === 'api.onchange' && !params.res_id && !params.child_initialization && !params.child_onchange) return 'onchange';
  return '';
}

async function capturePayment(page, target, navigate) {
  const pending = [];
  const observe = (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    let request;
    try { request = response.request().postDataJSON(); } catch { return; }
    const kind = formResponseKind(request, target.scene_key);
    if (kind) pending.push(response.json().catch(() => ({})).then((body) => ({
      kind, request, status: response.status(), body,
    })));
  };
  const form = page.locator('[data-product-page-mode="form"][data-form-model="payment.request"]'
    + `[data-form-record="new"][data-form-action-id="${target.action_id}"][data-state="ok"]:visible`);
  page.on('response', observe);
  try {
    const navigation = await navigate();
    if (navigation?.status === 'skipped_create_disabled') return { failure: 'CREATE_DISABLED', responses: [] };
    await form.waitFor({ state: 'visible', timeout: TIMEOUT });
    const browser = await formControls(form);
    const results = await Promise.all(pending);
    const of = (kind) => results.filter((row) => row.kind === kind);
    return { browser, contract: of('contract').at(-1), defaults: of('defaults').at(-1),
      onchange: of('onchange').at(-1), counts: [of('contract').length, of('defaults').length, of('onchange').length] };
  } catch (error) {
    const results = await Promise.all(pending);
    return {
      failure: error.name, responses: results.map(({ kind, status, body }) => ({
        kind, status, reason: body.error?.reason_code ?? body.error?.code ?? null,
      })),
    };
  } finally {
    page.off('response', observe);
  }
}

function normalizedRelation(value) {
  return Array.isArray(value) ? value[0] : value;
}

function reportPair(name, expectedDefaults, legacy, optimized) {
  if (legacy.failure || optimized.failure) return { name, result: 'FAIL',
    legacy_failure: legacy.failure ? legacy : undefined, optimized_failure: optimized.failure ? optimized : undefined };
  const left = legacy.contract?.body.data;
  const right = optimized.contract?.body.data;
  const init = right?.createInitialization;
  const baselineOnchange = legacy.onchange?.body;
  const requestedDefaults = Object.keys(expectedDefaults);
  const actualLegacy = legacy.onchange?.request.params?.values ?? {};
  const relations = Object.fromEntries(requestedDefaults.map((field) => [field, {
    legacy: differences(expectedDefaults[field], actualLegacy[field]).length === 0,
    optimized: differences(expectedDefaults[field], normalizedRelation(init?.values?.[field])).length === 0,
    legacy_type: typeof actualLegacy[field], optimized_type: typeof normalizedRelation(init?.values?.[field]),
  }]));
  const semantic = {
    initial_native_patch: differences(patchSemantics(baselineOnchange), patchSemantics(init?.onchange)),
    source_context: differences(left?.dataContract?.dataMeta?.sourceContext, right?.dataContract?.dataMeta?.sourceContext),
    form_controls: differences(legacy.browser, optimized.browser),
    field_authority: differences(fieldSemantics(left), fieldSemantics(right)),
    save_authority: differences(saveSemantics(left), saveSemantics(right)),
    changed_fields: differences(legacy.onchange?.request.params?.changed_fields, init?.changedFields),
    readonly_state: differences(actualLegacy.state, init?.values?.state),
  };
  const stateRows = fieldSemantics(right).state ?? [];
  const readonlyState = stateRows.length > 0 && stateRows.every((row) => row.readonly === true || row.auth === 'read');
  const protocol = legacy.counts[0] === 1 && legacy.counts[1] === 1 && legacy.counts[2] === 1
    && optimized.counts[0] === 1 && optimized.counts[1] === 0 && optimized.counts[2] === 0
    && optimized.contract.status === 200 && init?.status === 'complete' && baselineOnchange?.ok === true;
  const routePrecedence = Object.values(relations).every((row) => row.optimized && row.legacy);
  return { name, result: protocol && readonlyState && routePrecedence && Object.values(semantic).every((diff) => !diff.length)
    ? 'PASS' : 'FAIL', protocol, legacy_requests: legacy.counts, optimized_requests: optimized.counts,
    relation_defaults: relations, readonly_state: readonlyState,
    warning_count: baselineOnchange?.data?.warnings?.length ?? null,
    line_patch_count: baselineOnchange?.data?.line_patches?.length ?? null,
    difference_paths: semantic };
}

async function selectProjectScope(page, project) {
  const switcher = page.locator('[data-semantic-component="WorkspaceContextIndicator"]')
    .getByRole('button', { name: /^切换项目：/ });
  if (await switcher.count() !== 1) return false;
  await switcher.click();
  const panel = page.locator('[aria-labelledby="record-context-space-title"]');
  await panel.waitFor({ state: 'visible', timeout: TIMEOUT });
  const search = panel.getByRole('searchbox');
  const identity = project.project_code || project.display_name;
  await search.fill(identity);
  const option = panel.getByRole('button').filter({
    has: page.getByText(identity, { exact: true }),
  });
  if (!(await option.isVisible())) {
    await option.waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
  }
  if (await option.count() !== 1) return false;
  await option.click();
  await panel.waitFor({ state: 'hidden', timeout: TIMEOUT });
  return true;
}

async function projectFinanceJourney(page, project, openPaymentCreateFromList) {
  const projectForm = page.locator('[data-product-page-mode="form"][data-form-model="project.project"]'
    + `[data-form-record="${project.record_id}"][data-form-action-id="${project.action_id}"][data-state="ok"]:visible`);
  const button = projectForm.getByRole('button', { name: '结算/财务', exact: true });
  if (await button.count() !== 1 || !await button.isEnabled()) return { result: 'NOT_RENDERED_OR_DISABLED' };
  const [response] = await Promise.all([
    page.waitForResponse(async (candidate) => {
      if (!candidate.url().includes('/api/v1/intent') || !candidate.ok()) return false;
      const body = candidate.request().postDataJSON();
      if (body?.intent !== 'ui.contract.v2' || body?.params?.render_profile === 'create') return false;
      const data = (await candidate.json().catch(() => ({}))).data;
      return data?.pageInfo?.model === 'payment.request' && ['list', 'tree'].includes(data.pageInfo.viewType);
    }, { timeout: 15000 }),
    button.click(),
  ]);
  const contract = (await response.json()).data;
  const target = contract.sceneEnvelope?.nativeTarget;
  const scene = contract.sceneEnvelope?.identity?.key;
  if (!target?.actionId || !scene) return { result: 'PAYMENT_LIST_WITHOUT_SCENE_BINDING' };
  const result = await capturePayment(page, { scene_key: scene, action_id: target.actionId },
    () => openPaymentCreateFromList(page, { action_id: target.actionId }, 'project_finance_entry'));
  if (result.failure) return { result: 'CREATE_UNEXERCISED', failure: result.failure, responses: result.responses };
  const init = result.contract?.body.data?.createInitialization;
  const initialProject = init?.values?.project_id ?? result.onchange?.request.params?.values?.project_id;
  return { result: 'PAYMENT_CREATE_REACHED', scene, initialization_requested: result.contract?.request.params?.create_initialization === true,
    request_counts: result.counts, project_default_preserved: normalizedRelation(initialProject) === project.record_id };
}

export async function runPaymentEntryParity(runtime) {
  const { browser, baseUrl, legacyIndex, targets, finance, manager, contractOperator, login, open,
    pageRoute, recordRoute, readyRecordSelector, waitForRecordContractResponse, releasedNavigationTargetFor,
    openPaymentCreateFromList, output } = runtime;
  const target = targets.payment_request;
  const observed = [];
  const cases = [];
  const createPage = async (enabled, role) => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
    if (!enabled) {
      await context.route((url) => url.origin === new URL(baseUrl).origin, async (route) => {
        if (route.request().resourceType() === 'document') {
          await route.fulfill({ contentType: 'text/html', path: legacyIndex });
        } else await route.continue();
      });
    }
    const page = await context.newPage();
    await login(page, role);
    return { context, page };
  };
  for (const [name, entry, role] of [
    ['project_manager', targets.project, manager], ['project_finance', targets.project, finance],
    ['general_contract', targets.contract, contractOperator],
    ['expense_contract', targets.construction_contract_expense, contractOperator], ['settlement', targets.settlement, manager],
  ]) {
    const { context, page } = await createPage(true, role);
    try {
      const released = await releasedNavigationTargetFor(page, entry.menu_xmlid);
      if (!released) {
        observed.push({ entry: name, result: 'NOT_RELEASED_FOR_ROLE' });
        continue;
      }
      const publishedEntry = { ...entry, scene_key: released.scene_key, action_id: released.action_id };
      const [response] = await Promise.all([
        waitForRecordContractResponse(page, publishedEntry), open(page, recordRoute(publishedEntry)),
      ]);
      const snapshot = (await response.json()).data;
      if (!response.ok() || !snapshot) {
        observed.push({ entry: name, result: 'UNAVAILABLE', http: response.status() });
        continue;
      }
      await page.locator(readyRecordSelector(publishedEntry)).waitFor({ state: 'visible', timeout: TIMEOUT });
      const declarations = (snapshot.actionContract?.actionRuleList ?? []).filter((rule) => (
        /action_open_payment_requests|action_payment_request|payment\.request|付款|查看财务|结算\/财务/.test(JSON.stringify(rule))
      ));
      const row = { entry: name, result: 'OBSERVED', actions: declarations.map((rule) => ({
        actionId: rule.actionId, name: rule.button?.name, label: rule.label ?? rule.button?.label,
        visible: rule.visible, allowed: rule.allowed,
      })) };
      if (entry === targets.project) {
        row.payment_journey = await projectFinanceJourney(page, publishedEntry, openPaymentCreateFromList)
          .catch((error) => ({ result: 'PAYMENT_LIST_NOT_OBSERVED', error_type: error.name }));
      }
      observed.push(row);
    } catch (error) {
      observed.push({ entry: name, result: 'UNEXERCISED', error_type: error.name });
    } finally {
      await context.close();
    }
  }

  const project = { project_id: targets.project.record_id };
  const contract = { ...project, contract_id: targets.construction_contract_expense.base_record_id };
  const settlement = { ...contract, settlement_id: targets.settlement.record_id };
  const query = (defaults) => Object.fromEntries(Object.entries(defaults).map(([field, value]) => [`default_${field}`, value]));
  const originCases = [
    ['released_list', {}, undefined],
    ['project_query', project, query(project)],
    ['contract_query', contract, query(contract)],
    ['settlement_query', settlement, query(settlement)],
    ['settlement_context_raw', settlement, { context_raw: JSON.stringify(query(settlement)) }],
  ];
  const left = await createPage(false, finance);
  const right = await createPage(true, finance);
  try {
    for (const [name, defaults, routeQuery] of originCases) {
      const capture = async (page) => {
        if (!routeQuery) await open(page, pageRoute(target));
        return capturePayment(page, target, () => routeQuery
          ? open(page, pageRoute(target, { render_profile: 'create', view_mode: 'form', ...routeQuery }))
          : openPaymentCreateFromList(page, target, name));
      };
      cases.push(reportPair(name, defaults, await capture(left.page), await capture(right.page)));
    }
    await open(left.page, pageRoute(target));
    await open(right.page, pageRoute(target));
    const leftScope = await selectProjectScope(left.page, targets.project).catch(() => false);
    const rightScope = await selectProjectScope(right.page, targets.project).catch(() => false);
    const scopedName = 'released_list_with_project_scope';
    if (leftScope && rightScope) {
      const capture = (page) => capturePayment(page, target, () => openPaymentCreateFromList(page, target, scopedName));
      cases.push(reportPair(scopedName, project, await capture(left.page), await capture(right.page)));
    } else {
      cases.push({ name: scopedName, result: 'UNEXERCISED', legacy_project_selected: leftScope, optimized_project_selected: rightScope });
    }
  } finally {
    await left.context.close();
    await right.context.close();
  }
  const result = cases.every((row) => row.result === 'PASS') ? 'PASS' : 'FAIL';
  fs.writeFileSync(output, `${JSON.stringify({
    schema_version: 'payment-create-entry-parity/v1', source_sha: process.env.GIT_SHA,
    product_baseline: '945e42772b005d315aa78deb538864d9f421b747', result,
    released_entrance_observations: observed, paired_create_cases: cases,
  }, null, 2)}\n`);
  return result;
}
