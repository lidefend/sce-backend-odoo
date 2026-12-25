import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from './playwright_runtime.mjs';

const target = JSON.parse(process.env.FRONTEND_COST_DOMAIN_TARGET || '{}');
const frontendUrl = process.env.FRONTEND_URL || '';
const database = process.env.DB_NAME || '';
const password = process.env.E2E_PASSWORD || '';
const outputDir = path.resolve(
  target?.kind === 'cost_code'
    ? 'artifacts/playwright/cost-code-hierarchy'
    : 'artifacts/playwright/phase10-cost-domain',
);

function check(value, message, details) {
  if (!value) throw new Error(`${message}${details === undefined ? '' : ` ${JSON.stringify(details)}`}`);
}

function findKey(value, key) {
  if (!value || typeof value !== 'object') return undefined;
  if (Object.prototype.hasOwnProperty.call(value, key)) return value[key];
  for (const child of Object.values(value)) {
    const found = findKey(child, key);
    if (found !== undefined) return found;
  }
  return undefined;
}

async function login(page, loginName) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  const inputs = page.locator('input');
  await inputs.nth(0).fill(loginName);
  await inputs.nth(1).fill(password);
  if (await inputs.nth(2).count() && !(await inputs.nth(2).isDisabled())) await inputs.nth(2).fill(database);
  await page.getByRole('button', { name: /^登录$/ }).click();
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 30000 });
}

function observe(page, evidence) {
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().includes('favicon')) evidence.errors.push(message.text());
  });
  page.on('pageerror', (error) => evidence.errors.push(error.message));
  page.on('request', (request) => {
    if (request.method() !== 'POST') return;
    let body = {};
    try { body = JSON.parse(request.postData() || '{}'); } catch {}
    const intent = String(body?.intent || '');
    const operation = String(body?.params?.op || '').toLowerCase();
    const phase = String(body?.params?.phase || '').toLowerCase();
    const method = String(body?.params?.method || body?.method || '');
    if ((intent === 'api.data' && /^(create|write|unlink|web_save)$/.test(operation))
      || (intent === 'api.data.import' && phase === 'execute')
      || /(^|\.)(create|write|unlink|execute_button|upload)(\.|$)/.test(intent)
      || /^(create|write|unlink|web_save|action_)/.test(method)) {
      evidence.mutations.push({ intent, operation, phase, method, url: request.url() });
    }
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    let requestBody = {};
    try { requestBody = JSON.parse(response.request().postData() || '{}'); } catch {}
    if (requestBody?.intent === 'ui.contract.v2') {
      try { evidence.contracts.push(await response.json()); } catch {}
    }
  });
}

async function runCostCodeJourney() {
  const browser = await launchChromium({ headless: true });
  const evidence = { errors: [], mutations: [], contracts: [] };
  const report = {
    schemaVersion: 'frontend_cost_code_hierarchy_browser.v1',
    head: process.env.CANDIDATE_HEAD || '',
    database,
    target,
    checks: [],
    errors: evidence.errors,
    mutations: evidence.mutations,
    pass: false,
  };
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'zh-CN' });
    const page = await context.newPage();
    page.setDefaultTimeout(30000);
    observe(page, evidence);

    await login(page, target.user.login);
    await page.locator('.layout-shell').waitFor({ timeout: 45000 });

    const navigation = page.locator('.nav-shell[data-navigation-state="ready"]:visible').first();
    await navigation.waitFor({ timeout: 45000 });
    await navigation.getByRole('searchbox', { name: '搜索菜单', exact: true }).fill('成本科目');
    const navigationEntry = navigation.locator(
      `[data-navigation-node="canonical"][data-navigation-menu-id="${target.menu.id}"]`
        + `[data-navigation-action-id="${target.action.id}"]:visible`,
    ).first();
    await navigationEntry.waitFor({ timeout: 30000 });
    check(
      (await navigationEntry.getAttribute('data-navigation-label')) === '成本科目',
      'sidebar menu still uses the wrong cost-code label',
      await navigationEntry.getAttribute('data-navigation-label'),
    );
    await navigationEntry.click();
    await page.waitForURL((url) => (
      url.pathname.includes(target.menu.xmlid)
        || url.pathname === `/m/${target.menu.id}`
        || url.searchParams.get('menu_id') === String(target.menu.id)
    ), { timeout: 45000 });
    const landed = new URL(page.url());
    check(
      landed.pathname.includes(target.menu.xmlid)
        || landed.pathname === `/m/${target.menu.id}`
        || landed.searchParams.get('menu_id') === String(target.menu.id),
      'sidebar entry did not navigate through the released cost-code menu',
      landed.href,
    );
    const actionRoute = `${frontendUrl}/m/${target.menu.id}?action_id=${target.action.id}`;
    const planner = page.locator('[data-semantic-component="HierarchyPlanner"]:visible').first();
    await planner.locator('.planner-grid').waitFor({ timeout: 45000 });
    report.checks.push('menu_action_identity');
    const title = await page.title();
    check(title.includes('成本科目'), 'browser document title does not identify cost code', { title });
    check((await page.locator('body').innerText()).includes('成本科目'), 'page does not identify the cost-code surface');
    const pageHeadings = page.locator('h1:visible');
    check(await pageHeadings.count() === 1, 'page title is not unique');
    const pageHeading = (await pageHeadings.first().innerText()).trim();
    check(pageHeading === '成本科目', 'page title does not exactly identify cost code', { pageHeading });
    report.checks.push('browser_title', 'page_title');

    const headers = (await planner.locator('thead th:visible').allInnerTexts())
      .map((value) => value.trim())
      .filter(Boolean);
    check(
      JSON.stringify(headers) === JSON.stringify(['编码', '名称', '成本类别', '有效']),
      'visible hierarchy columns differ from the declared default columns',
      headers,
    );
    report.checks.push('default_columns');

    const childRow = planner.locator('tbody tr').filter({ hasText: '零星用工' }).first();
    const machineRow = planner.locator('tbody tr').filter({ hasText: '机械台班' }).first();
    await childRow.waitFor({ state: 'visible', timeout: 30000 });
    await machineRow.waitFor({ state: 'visible', timeout: 30000 });
    const labToggle = planner.getByRole('button', { name: '人工成本', exact: true }).first();
    await labToggle.click();
    await childRow.waitFor({ state: 'hidden', timeout: 30000 });
    await labToggle.click();
    await childRow.waitFor({ state: 'visible', timeout: 30000 });
    report.checks.push('hierarchy_expand_collapse');

    const search = page.locator('input[type="search"][placeholder="请输入关键词"]:visible').first();
    await search.click();
    await search.pressSequentially('LAB-02', { delay: 50 });
    await page.waitForFunction(() => {
      const visiblePlanner = [...document.querySelectorAll('[data-semantic-component="HierarchyPlanner"]')]
        .find((element) => {
          const rect = element.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        });
      const rows = [...(visiblePlanner?.querySelectorAll('.planner-grid tbody tr') || [])];
      return rows.some((row) => row.textContent?.includes('零星用工'))
        && !rows.some((row) => row.textContent?.includes('机械台班'));
    }, null, { timeout: 30000 });
    await search.fill('');
    await machineRow.waitFor({ state: 'visible', timeout: 30000 });
    report.checks.push('hierarchy_search');

    await page.getByRole('button', { name: '新增成本科目', exact: true }).click();
    await page.locator('[data-product-page-mode="form"]:visible').first().waitFor({ timeout: 30000 });
    await page.goto(actionRoute, { waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.locator('[data-semantic-component="HierarchyPlanner"]:visible .planner-grid').waitFor({ timeout: 45000 });
    report.checks.push('create_entry');

    const parentRow = page.locator('.planner-grid tbody tr').filter({ hasText: '人工成本' }).first();
    await parentRow.dblclick();
    await page.locator('[data-product-page-mode="form"]:visible').first().waitFor({ timeout: 30000 });
    check(await page.locator('[data-action-ref="form.save"][data-action-enabled="true"]:visible').count() === 1,
      'cost-code edit form does not preserve its save action');
    await page.goto(actionRoute, { waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.locator('[data-semantic-component="HierarchyPlanner"]:visible .planner-grid').waitFor({ timeout: 45000 });
    report.checks.push('edit_entry');

    const importButton = page.getByRole('button', { name: '批量导入', exact: true }).first();
    await importButton.waitFor({ timeout: 30000 });
    check(!(await importButton.isDisabled()), 'batch import is disabled on the hierarchy view');
    await importButton.click();
    await page.locator('[data-dialog-purpose="native-import"]:visible').first().waitFor({ timeout: 30000 });
    await page.keyboard.press('Escape');
    await page.locator('[data-dialog-purpose="native-import"]:visible').waitFor({ state: 'hidden', timeout: 30000 });
    report.checks.push('batch_import');

    await page.reload({ waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.locator('[data-semantic-component="HierarchyPlanner"]:visible .planner-grid').waitFor({ timeout: 45000 });
    await page.locator('.planner-grid tbody tr').filter({ hasText: '零星用工' }).first().waitFor({ state: 'visible', timeout: 30000 });
    check((await page.title()).includes('成本科目'), 'cost-code title was not restored after refresh');
    report.checks.push('refresh_restore');

    const boundaryTotal = 5001;
    const boundaryRequests = [];
    await page.route('**/api/v1/intent', async (route) => {
      let requestBody = {};
      try { requestBody = JSON.parse(route.request().postData() || '{}'); } catch {}
      const params = requestBody?.params || {};
      if (
        requestBody?.intent !== 'api.data'
        || params?.op !== 'list'
        || params?.model !== 'project.cost.code'
      ) {
        await route.continue();
        return;
      }
      const offset = Number(params.offset || 0);
      const limit = Number(params.limit || 0);
      const count = Math.max(0, Math.min(limit, boundaryTotal - offset));
      boundaryRequests.push({ offset, limit, fields: params.fields || [] });
      const records = Array.from({ length: count }, (_unused, index) => {
        const ordinal = offset + index + 1;
        return {
          id: 900000000 + ordinal,
          code: `BND-${String(ordinal).padStart(4, '0')}`,
          name: ordinal === boundaryTotal ? '边界末项' : `边界科目 ${ordinal}`,
          type: 'labor',
          active: true,
          parent_id: false,
        };
      });
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          ok: true,
          data: {
            records,
            total: boundaryTotal,
            next_offset: offset + records.length < boundaryTotal ? offset + records.length : null,
          },
          meta: { trace_id: 'cost-code-pagination-boundary' },
        }),
      });
    });
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.locator('[data-semantic-component="HierarchyPlanner"]:visible .planner-grid').waitFor({ timeout: 45000 });
    await page.waitForFunction(() => {
      const visiblePlanner = [...document.querySelectorAll('[data-semantic-component="HierarchyPlanner"]')]
        .find((element) => {
          const rect = element.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        });
      const rows = [...(visiblePlanner?.querySelectorAll('.planner-grid tbody tr') || [])];
      return rows.length === 5001;
    }, null, { timeout: 45000 });
    check(
      boundaryRequests.some((request) => request.offset === 5000 && request.limit === 5000),
      'planner did not load the second hierarchy page',
      boundaryRequests,
    );
    const boundarySearch = page.locator('input[type="search"][placeholder="请输入关键词"]:visible').first();
    await boundarySearch.fill('BND-5001');
    await page.locator('.planner-grid tbody tr').filter({ hasText: '边界末项' }).first()
      .waitFor({ state: 'visible', timeout: 30000 });
    report.checks.push('hierarchy_pagination_boundary');
    await page.unroute('**/api/v1/intent');
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.locator('[data-semantic-component="HierarchyPlanner"]:visible .planner-grid').waitFor({ timeout: 45000 });
    await page.locator('.planner-grid tbody tr').filter({ hasText: '零星用工' }).first().waitFor({ state: 'visible', timeout: 30000 });

    check(evidence.errors.length === 0, 'cost-code hierarchy browser emitted errors', evidence.errors);
    check(evidence.mutations.length === 0, 'cost-code hierarchy browser performed a business mutation', evidence.mutations);
    await page.screenshot({ path: path.join(outputDir, 'cost-code-hierarchy.png'), fullPage: true });
    report.pass = true;
    await context.close();
  } finally {
    fs.writeFileSync(path.join(outputDir, 'summary.json'), `${JSON.stringify(report, null, 2)}\n`);
    await browser.close();
  }
  console.log(JSON.stringify({
    pass: report.pass,
    checks: report.checks,
    errors: report.errors,
    mutations: report.mutations,
  }));
  return 0;
}

check(frontendUrl && database && password, 'cost domain browser identity is incomplete');
if (target?.kind === 'cost_code') {
  check(target?.user?.login && target?.menu?.xmlid && target?.action?.xmlid, 'cost-code target identity is incomplete', target);
  check(Number(target?.action?.id) > 0 && Number(target?.menu?.id) > 0, 'cost-code entry is missing', target);
  check(target?.records?.LAB && target?.records?.['LAB-02'] && target?.records?.MACH && target?.records?.MAT,
    'cost-code hierarchy records are incomplete', target);
  fs.mkdirSync(outputDir, { recursive: true });
  process.exit(await runCostCodeJourney());
} else {
  check(target?.user?.login && target?.security_user?.login, 'cost domain users are missing', target);
  check(Number(target?.action?.id) > 0 && Number(target?.menu?.id) > 0, 'cost domain entry is missing', target);
  check(Number(target?.record?.id) > 0, 'cost domain record is missing', target);
}
fs.mkdirSync(outputDir, { recursive: true });

const browser = await launchChromium({ headless: true });
const report = {
  schemaVersion: 'frontend_cost_domain_browser.v1',
  head: process.env.CANDIDATE_HEAD || '',
  target: { user: target.user, securityUser: target.security_user, action: target.action, menu: target.menu, record: target.record },
  primary: { errors: [], mutations: [], contracts: [] },
  security: { errors: [], mutations: [], contracts: [] },
  pass: false,
};

try {
  const primaryContext = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'zh-CN' });
  const primaryPage = await primaryContext.newPage();
  observe(primaryPage, report.primary);
  await login(primaryPage, target.user.login);
  const actionId = Number(target.action.id);
  const menuId = Number(target.menu.id);
  const recordId = Number(target.record.id);
  await primaryPage.goto(`${frontendUrl}/a/${actionId}?menu_id=${menuId}`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  const list = primaryPage.locator('[data-product-page-mode="list"]:visible').first();
  await list.waitFor({ timeout: 45000 });
  const row = list.locator('tbody tr').filter({ hasText: String(target.record.name || '') }).first();
  await row.waitFor({ timeout: 45000 });
  const navigationSequence = [];
  primaryPage.on('framenavigated', (frame) => {
    if (frame === primaryPage.mainFrame()) navigationSequence.push(frame.url());
  });
  await row.click();
  await primaryPage.waitForURL((url) => (
    url.pathname === `/f/project.cost.plan/${recordId}`
      && url.searchParams.get('action_id') === String(actionId)
      && url.searchParams.get('menu_id') === String(menuId)
  ), { timeout: 45000 });
  const form = primaryPage.locator('[data-product-page-mode="form"]:visible').first();
  const driver = form.locator('[data-contract-form-driver]:visible').first();
  await driver.waitFor({ timeout: 45000 });
  const listContract = report.primary.contracts.filter((body) => findKey(body, 'viewType') === 'list').at(-1);
  const formContract = report.primary.contracts.filter((body) => findKey(body, 'viewType') === 'form').at(-1);
  const editableFields = await form.locator(
    '[data-field-state]:not([data-field-state="readonly"]) input:not([type="hidden"]):not(:disabled), '
      + '[data-field-state]:not([data-field-state="readonly"]) textarea:not(:disabled), '
      + '[data-field-state]:not([data-field-state="readonly"]) select:not(:disabled)',
  ).count();
  const saveActions = await primaryPage.locator('[data-action-ref="form.save"][data-action-enabled="true"]:visible').count();
  const editTransitions = await form.locator('[data-form-mode-action="edit"]:visible').count();
  const h1 = await form.locator('h1:visible').count();
  const headers = await form.locator('[data-product-page-header]:visible').count();
  const businessNavigationSequence = navigationSequence.filter((value) => {
    const pathname = new URL(value).pathname;
    return pathname.startsWith('/r/project.cost.plan/') || pathname.startsWith('/f/project.cost.plan/');
  });
  report.primary.result = {
    firstUrl: primaryPage.url(), businessNavigationSequence,
    modelRights: findKey(listContract, 'modelRights'),
    effectiveRecordCapabilities: findKey(formContract, 'effectiveRecordCapabilities'),
    effectiveRenderProfile: findKey(formContract, 'effectiveRenderProfile'),
    presentationMode: findKey(formContract, 'presentationMode'),
    editableFields, saveActions, editTransitions, h1, headers,
  };
  check(listContract && formContract, 'cost list/form contract pair was not observed');
  check(findKey(listContract, 'modelRights')?.write === true, 'cost list model write authority is not true', report.primary.result);
  check(findKey(formContract, 'effectiveRecordCapabilities')?.write === true, 'cost record is not writable', report.primary.result);
  check(findKey(formContract, 'effectiveRenderProfile') === 'edit', 'cost form did not resolve edit profile', report.primary.result);
  check(findKey(formContract, 'presentationMode') === 'workspace', 'cost plan did not resolve workspace presentation', report.primary.result);
  check(businessNavigationSequence.length > 0
    && new URL(businessNavigationSequence[0]).pathname === `/f/project.cost.plan/${recordId}`,
  'cost plan did not use /f as its first business route', report.primary.result);
  check(!businessNavigationSequence.some((value) => new URL(value).pathname.startsWith('/r/project.cost.plan/')),
    'cost plan passed through a readonly business route', report.primary.result);
  check(editableFields > 0, 'cost form has no editable business fields', report.primary.result);
  check(saveActions === 1, 'cost form must expose exactly one save action', report.primary.result);
  check(editTransitions === 0, 'cost form exposed a readonly-to-edit transition', report.primary.result);
  check(h1 === 1 && headers === 1, 'cost form page identity is not unique', report.primary.result);
  check(report.primary.errors.length === 0, 'cost primary journey has browser errors', report.primary.errors);
  check(report.primary.mutations.length === 0, 'cost primary journey mutated business data', report.primary.mutations);
  await primaryPage.screenshot({ path: path.join(outputDir, 'cost-plan-first-edit.png'), fullPage: true });
  await primaryContext.close();

  const securityContext = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'zh-CN' });
  const securityPage = await securityContext.newPage();
  observe(securityPage, report.security);
  await login(securityPage, target.security_user.login);
  await securityPage.goto(`${frontendUrl}/a/${actionId}?menu_id=${menuId}`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await securityPage.waitForURL((url) => url.pathname === '/access-denied', { timeout: 45000 });
  const denial = securityPage.locator('[data-semantic-component="ScErrorState"][role="alert"]:visible').first();
  await denial.waitFor({ timeout: 45000 });
  report.security.result = {
    url: securityPage.url(), denialVisible: (await denial.innerText()).includes('访问受限'),
    businessForms: await securityPage.locator('[data-product-page-mode="form"]').count(),
    saveActions: await securityPage.locator('[data-action-ref="form.save"]').count(),
  };
  check(report.security.result.denialVisible, 'unauthorized cost entry did not fail closed', report.security.result);
  check(report.security.result.businessForms === 0 && report.security.result.saveActions === 0,
    'unauthorized cost entry exposed business form controls', report.security.result);
  check(report.security.errors.length === 0, 'cost security journey has browser errors', report.security.errors);
  check(report.security.mutations.length === 0, 'cost security journey mutated business data', report.security.mutations);
  await securityPage.screenshot({ path: path.join(outputDir, 'cost-entry-project-role-denied.png'), fullPage: true });
  await securityContext.close();
  report.pass = true;
} finally {
  fs.writeFileSync(path.join(outputDir, 'summary.json'), `${JSON.stringify(report, null, 2)}\n`);
  await browser.close();
}

console.log(JSON.stringify({ pass: report.pass, primary: report.primary.result, security: report.security.result }));
