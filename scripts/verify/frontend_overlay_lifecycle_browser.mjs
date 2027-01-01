import assert from 'node:assert/strict';
import { createServer } from '../../frontend/apps/web/node_modules/vite/dist/node/index.js';
import { launchChromium } from './playwright_runtime.mjs';

const scope = process.env.OVERLAY_LIFECYCLE_SCOPE || 'overlay';
if (!['overlay', 'page-renderer'].includes(scope)) throw new Error('unsupported overlay lifecycle scope');
if (scope === 'page-renderer') await runPageRendererScope();
else {
const entryId = '\0overlay-lifecycle-browser-entry';
const server = await createServer({
  root: new URL('../../frontend/apps/web', import.meta.url).pathname,
  logLevel: 'error',
  server: { host: '127.0.0.1', port: 0, hmr: false },
  plugins: [{
    name: 'overlay-lifecycle-browser-harness',
    configureServer(vite) {
      vite.middlewares.use('/__overlay_lifecycle.html', (_request, response) => {
        response.setHeader('content-type', 'text/html; charset=utf-8');
        response.end('<!doctype html><html><head><link rel="icon" href="data:,"></head><body><button id="opener">打开</button><div id="app"></div><script type="module" src="/__overlay_lifecycle.js"></script></body></html>');
      });
    },
    resolveId(id) { return id === '/__overlay_lifecycle.js' ? entryId : undefined; },
    load(id) {
      if (id !== entryId) return undefined;
      return `
        import { createApp, h, reactive } from 'vue';
        import { provideRuntimeTimeZone } from '/src/app/runtimeTimeZone';
        import { relationSearchColumnsFromContract } from '/src/pages/contractForm/relationDescriptor';
        import { createPinia } from 'pinia';
        import GlobalMessagePanel from '/src/components/GlobalMessagePanel.vue';
        import ScButton from '/src/components/design-system/ScButton.vue';
        import Dialog from '/src/components/design-system/ScDialog.vue';
        import IntentConfirmationDialog from '/src/components/business/IntentConfirmationDialog.vue';
        import ManyToMany from '/src/components/professional-fields/ProfessionalManyToManySelect.vue';
        import Many2one from '/src/components/professional-fields/ProfessionalMany2oneFieldControl.vue';
        import RelationSearchDialog from '/src/pages/contractForm/RelationSearchDialog.vue';
        import '/src/styles/product-patterns.css';
        import Drawer from '/src/components/design-system/ScDrawer.vue';
        import '/src/styles/design-system.css';
        const state = reactive({ dialog: false, drawer: false, locked: false, empty: false, closes: 0, structuredDisabled: false, structuredLoading: false, structuredActivations: 0 });
        window.overlayState = state;
        document.querySelector('#opener').addEventListener('click', () => { state.dialog = true; });
        window.readCandidateColumns = columns => relationSearchColumnsFromContract({ columns });
        createApp({ setup() { provideRuntimeTimeZone(() => 'Asia/Shanghai'); }, render() { return h('div', [
          h(Many2one, {
            controlId: 'relation-opener', placeholder: '选择关联记录',
            field: { type: 'many2one', many2oneSearchToken: '__search_more__', many2oneSearchLabel: '搜索更多' },
            onSelect: () => { state.relation = state.candidates; },
          }),
          h('input', { id: 'after-relation' }),
          state.showMessages && h(GlobalMessagePanel),
          h(IntentConfirmationDialog, { ref: dialog => { window.confirmDialog = dialog; } }),
          state.members && h(ManyToMany, {
            field: { name: 'user_ids', key: 'user_ids', label: '授权人员', readonly: state.members.readonly },
            adapter: {
              relationIds: () => state.members.ids,
              selectedRelationOptions: () => state.members.options.filter(row => state.members.ids.includes(row.id)),
              relationOptionsForField: () => state.members.options,
              setRelationIds: (_, ids) => { state.members.ids = ids; },
              relationCandidateStatus: () => state.members.status,
              relationKeyword: () => state.members.keyword || '',
              setRelationKeyword(_, keyword) {
                if (state.members.status === 'failed' && keyword === state.members.keyword) state.members.status = 'empty';
                state.members.keyword = keyword;
              },
              closeRelationCandidatePanel() {},
            },
          }),
          state.relation && h(RelationSearchDialog, {
            dialog: state.relation, busy: false,
            onPage: offset => {
              const dialog = state.relation;
              dialog.selectedId = null;
              dialog.rows = window.pagingRows.slice(offset, offset + 2);
              dialog.result.page = { offset, total: 3, previous: offset ? 0 : undefined, next: offset ? undefined : 2 };
            },
            onClose: () => { state.relation = null; },
            onSelectRow: row => { state.relation.selectedId = row.id; },
            onConfirm: () => { state.confirmed = state.relation.selectedId; state.relation = null; },
          }),
          h(ScButton, {
            id: 'structured-prop-button', appearance: 'metric',
            disabled: state.structuredDisabled, loading: state.structuredLoading, loadingLabel: '组件处理中',
            onClick: () => { state.structuredActivations += 1; },
          }, () => '组件参数按钮'),
          h(Dialog, { open: state.dialog, title: '详情', description: '对话说明', size: 'wide', onClose: () => { state.dialog = false; state.closes += 1; } }, {
            default: () => [h('button', { id: 'dialog-first', 'data-dialog-primary': '' }, '第一项'), h('button', { id: 'open-drawer', onClick: () => { state.drawer = true; } }, '打开抽屉')],
          }),
          h(Drawer, { open: state.drawer, title: '抽屉', description: '抽屉说明', onClose: () => { state.drawer = false; state.closes += 1; } }, {
            default: () => h('button', { id: 'drawer-action', 'data-dialog-primary': '' }, '抽屉动作'),
          }),
          h(Dialog, { open: state.locked, title: '不可关闭', dismissible: false, onClose: () => { state.locked = false; state.closes += 1; } }, { default: () => h('p', '处理中') }),
          h(Dialog, { open: state.empty, title: '无控件', dismissible: false, onClose: () => { state.empty = false; } }, { default: () => h('p', '只读内容') }),
        ]); } }).use(createPinia()).mount('#app');
      `;
    },
  }],
});

await server.listen();
const address = server.httpServer?.address();
if (!address || typeof address === 'string') throw new Error('overlay harness did not expose a TCP port');
const browser = await launchChromium({ headless: true });
try {
  const page = await browser.newPage();
  const errors = [];
  page.on('console', (message) => { if (message.type() === 'error') errors.push(`console:${message.text()}`); });
  page.on('pageerror', (error) => errors.push(`page:${error.message}`));
  await page.goto(`http://127.0.0.1:${address.port}/__overlay_lifecycle.html`);
  await page.waitForFunction(() => typeof window.confirmDialog?.confirm === 'function');
  for (const { label, expected, width, selectedCount, choices } of [
    { label: '确认批量办理', expected: '确认批量办理', width: 1440, selectedCount: 2 },
    { label: '确认批量办理', expected: '确认批量办理', width: 390, selectedCount: 3 },
    { label: '确认授权', expected: '确认授权', width: 390 },
    { label: '离开页面', expected: '确认离开页面', width: 390, choices: { cancel: '继续编辑', confirm: '放弃修改并离开' } },
    { label: '停用角色', expected: '确认停用角色', width: 1440 },
  ]) {
    await page.setViewportSize({ width, height: 850 });
    await page.locator('#opener').focus();
    await page.evaluate(prompt => {
      window.confirmResult = window.confirmDialog.confirm(prompt);
    }, { actionLabel: label, message: '请核对本次操作。', selectedCount, choices });
    const confirmation = page.getByRole('dialog', { name: expected, exact: true });
    await confirmation.getByRole('button', { name: choices?.confirm || expected, exact: true }).waitFor();
    assert.equal(await confirmation.evaluate(el => document.getElementById(el.getAttribute('aria-describedby'))?.textContent), '请核对本次操作。');
    if (selectedCount !== undefined) {
      await confirmation.getByText(`本次勾选了 ${selectedCount} 条列表记录。`, { exact: true }).waitFor();
    } else {
      assert.doesNotMatch(await confirmation.innerText(), /本次勾选/);
    }
    const stay = confirmation.getByRole('button', { name: choices?.cancel || '取消', exact: true });
    await page.waitForFunction(label => document.activeElement?.textContent?.trim() === label, choices?.cancel || '取消');
    assert.ok(await stay.evaluate(el => el === document.activeElement));
    await page.keyboard.press(choices ? 'Enter' : 'Escape');
    assert.equal(await page.evaluate(() => window.confirmResult), false);
    await confirmation.waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.id === 'opener');
  }
  await page.locator('#opener').focus();
  await page.evaluate(() => {
    window.confirmDialog.confirm({ actionLabel: '确认授权' }).then(confirmed => {
      if (confirmed) document.querySelector('#after-relation').focus();
    });
  });
  await page.getByRole('dialog').getByRole('button', { name: '确认授权', exact: true }).click();
  // Allow every scheduled close/restore frame to run after validation moved focus.
  await page.evaluate(async () => {
    for (let frame = 0; frame < 6; frame++) await new Promise(requestAnimationFrame);
  });
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'after-relation');
  await page.evaluate(() => { window.overlayState.showMessages = true; });
  for (const [width, height] of [[1440, 900], [390, 844], [844, 390]]) {
    await page.setViewportSize({ width, height });
    await page.getByRole('button', { name: '消息', exact: true }).click();
    const messages = page.getByRole('dialog', { name: '消息', exact: true });
    await messages.getByRole('button', { name: '刷新', exact: true }).click({ trial: true, timeout: 4000 });
    await messages.getByPlaceholder('输入沟通内容').fill('草稿');
    await messages.getByRole('button', { name: '发送', exact: true }).click({ trial: true, timeout: 4000 });
    await messages.getByRole('button', { name: '关闭消息', exact: true }).click();
    await messages.waitFor({ state: 'hidden' });
  }
  await page.evaluate(() => { window.overlayState.showMessages = false; });
  const picker = page.locator('[data-semantic-component="ProfessionalManyToManySelect"]');
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 850 });
    await page.evaluate(() => {
      window.overlayState.members = { ids: [11, 12, 13, 14, 98765], readonly: false,
        options: ['陈敏', '李明', '张宁', '王芳'].map((label, index) => ({ id: 11 + index, label })) };
    });
    assert.equal(await picker.locator('.m2m-select').getByText('王芳', { exact: true }).count(), 0);
    const review = picker.locator('details');
    const toggle = review.getByText('核对全部 5 个已选项', { exact: true });
    await toggle.click({ timeout: 3500 });
    assert.ok(await review.evaluate(node => node.open));
    await review.getByText('第 5 个已选项（名称待核对）', { exact: true }).waitFor();
    assert.doesNotMatch(await picker.innerText(), /98765/);
    await toggle.focus();
    await page.keyboard.press('Enter');
    assert.equal(await review.evaluate(node => node.open), false);
    await page.keyboard.press('Enter');
    await page.evaluate(() => {
      window.overlayState.members.options.push({ id: 16, label: '周平' });
      window.overlayState.members.ids.push(16);
    });
    await review.getByRole('button', { name: '移除周平', exact: true }).focus();
    await page.keyboard.press('Enter');
    assert.ok(await review.getByRole('listitem').last().evaluate(row => row === document.activeElement),
      'Removing the last member must focus the preceding member');
    await review.getByRole('button', { name: '移除王芳', exact: true }).focus();
    await page.keyboard.press('Enter');
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 12, 13, 98765]);
    const remainingRow = review.getByRole('listitem').last();
    assert.ok(await remainingRow.evaluate(row => row === document.activeElement),
      'Removing a member must leave keyboard focus on the next member');
    await page.keyboard.press('Enter');
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 12, 13, 98765]);
    await page.evaluate(() => { window.overlayState.members.options.push({ id: 98765, label: '赵洁' }); });
    await page.keyboard.press('Tab');
    assert.ok(await review.getByRole('button', { name: '移除赵洁', exact: true }).evaluate(button => button === document.activeElement));
    await page.keyboard.press('Enter');
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 12, 13]);
    assert.equal(await review.count(), 0);
    assert.ok(await picker.locator('input').first().evaluate(input => input === document.activeElement),
      'Closing the short review must return keyboard focus to the member field');
    await page.evaluate(() => {
      window.overlayState.members = { ids: [11, 98765], options: [{ id: 11, label: '陈敏' }], readonly: false };
    });
    await picker.getByRole('status').waitFor();
    assert.doesNotMatch(await picker.innerText(), /98765/);
    assert.deepEqual(await picker.locator('[data-selected-option-id]').allTextContents(), ['陈敏', '第 2 个已选项（名称待核对）']);
    await picker.locator('[data-selected-option-id="11"]').locator('svg').click();
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [98765]);
    await picker.getByText('第 1 个已选项（名称待核对）', { exact: true }).waitFor();
    await page.evaluate(() => {
      window.overlayState.members.ids = [11, 98765];
      window.overlayState.members.readonly = true;
    });
    await picker.locator('.m2m-readonly').waitFor();
    assert.deepEqual(await picker.locator('.m2m-readonly-tag').allTextContents(), ['陈敏', '第 2 个已选项（名称待核对）']);
    await page.evaluate(() => {
      window.overlayState.members.readonly = false;
      window.overlayState.members.options.push({ id: 98765, label: '王芳' });
    });
    await picker.getByText('王芳', { exact: true }).waitFor();
    assert.deepEqual(await picker.locator('.m2m-select').innerText().then(text => text.trim().split(/\s+/)), ['陈敏', '王芳']);
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 98765]);
    await picker.locator('input').first().click();
    await page.evaluate(() => {
      window.overlayState.members.options.push({ id: 73, label: '陈敏' });
    });
    const duplicateRows = page.getByText('陈敏（同名选项）', { exact: true });
    await duplicateRows.first().waitFor({ timeout: 5000 });
    assert.equal(await duplicateRows.count(), 2);
    await picker.getByText('已选记录有同名项，仅凭名称无法区分。').waitFor();
    await duplicateRows.last().click();
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 98765, 73]);
    await page.evaluate(() => {
      window.overlayState.members.options[2].label = '陈敏（项目部）';
    });
    assert.equal(await duplicateRows.count(), 0);
    await picker.getByText('陈敏（项目部）', { exact: true }).waitFor();
    assert.equal(await picker.getByText('已选记录有同名项，仅凭名称无法区分。').count(), 0);
    await page.evaluate(() => { window.overlayState.members.ids = [11, 98765]; });
    await picker.locator('input').first().fill('王');
    await page.evaluate(() => { window.overlayState.members.status = 'failed'; });
    await page.getByRole('button', { name: '重试查询' }).click({ timeout: 4000 });
    await page.getByText('未找到匹配项，可更换关键词。', { exact: true }).waitFor({ timeout: 4000 });
    assert.equal(await page.evaluate(() => window.overlayState.members.keyword), '王');
    await page.evaluate(() => { window.overlayState.members.status = 'denied'; });
    await page.getByText('当前账号无权读取候选列表。', { exact: true }).waitFor({ timeout: 4000 });
    assert.equal(await page.getByRole('button', { name: '重试查询' }).count(), 0);
    assert.deepEqual(await page.evaluate(() => window.overlayState.members.ids), [11, 98765]);
    await page.evaluate(() => { window.overlayState.members = null; });
    await picker.waitFor({ state: 'detached' });
  }
  await page.setViewportSize({ width: 1280, height: 720 });
  const structuredButton = page.locator('#structured-prop-button');
  await structuredButton.click();
  const initialStructuredActivations = await page.evaluate(() => window.overlayState.structuredActivations);
  await page.evaluate(() => { window.overlayState.structuredDisabled = true; });
  await page.waitForFunction(() => document.querySelector('#structured-prop-button')?.hasAttribute('disabled'));
  await structuredButton.evaluate((node) => node.click());
  const disabledPropEvidence = await structuredButton.evaluate((node) => ({
    disabled: node.hasAttribute('disabled'), ariaDisabled: node.getAttribute('aria-disabled'),
    ariaBusy: node.getAttribute('aria-busy'), dataLoading: node.getAttribute('data-loading'),
  }));
  disabledPropEvidence.activationCount = await page.evaluate(() => window.overlayState.structuredActivations);
  await page.evaluate(() => {
    window.overlayState.structuredDisabled = false;
    window.overlayState.structuredLoading = true;
  });
  await page.waitForFunction(() => document.querySelector('#structured-prop-button')?.getAttribute('data-loading') === 'true');
  await structuredButton.evaluate((node) => node.click());
  const loadingPropEvidence = await structuredButton.evaluate((node) => ({
    disabled: node.hasAttribute('disabled'), ariaDisabled: node.getAttribute('aria-disabled'),
    ariaBusy: node.getAttribute('aria-busy'), dataLoading: node.getAttribute('data-loading'),
    loadingLabel: node.querySelector('.sc-visually-hidden')?.textContent?.trim() || '',
  }));
  loadingPropEvidence.activationCount = await page.evaluate(() => window.overlayState.structuredActivations);
  await page.evaluate(() => { window.overlayState.structuredLoading = false; });
  await page.waitForFunction(() => !document.querySelector('#structured-prop-button')?.hasAttribute('disabled'));
  await structuredButton.click();
  const restoredStructuredActivations = await page.evaluate(() => window.overlayState.structuredActivations);
  const visibleOverlayResidueCount = async () => page.locator('.t-drawer:visible, .t-drawer__mask:visible, .t-dialog:visible, .t-dialog__mask:visible, [data-overlay-kind]:visible').count();
  const initialOverlayResidueCount = await visibleOverlayResidueCount();
  const waitForActiveWithin = async (selector) => {
    await page.waitForFunction((target) => {
      const node = document.querySelector(target);
      return Boolean(node && document.activeElement && node.contains(document.activeElement));
    }, selector);
  };
  await page.locator('#opener').click();
  const dialog = page.locator('[data-overlay-kind="dialog"][data-state="open"]');
  try {
    await dialog.waitFor();
  } catch (error) {
    throw new Error(`overlay dialog did not open: ${JSON.stringify({ errors, body: (await page.locator('body').innerText()).slice(0, 500) })}`, { cause: error });
  }
  await waitForActiveWithin('[data-overlay-kind="dialog"][data-state="open"]');
  const initialFocus = await dialog.evaluate((node) => node.contains(document.activeElement));
  const bodyLocked = await page.evaluate(() => getComputedStyle(document.body).overflow === 'hidden');
  const labelled = await dialog.evaluate((node) => ({ labelledby: node.getAttribute('aria-labelledby'), describedby: node.getAttribute('aria-describedby') }));
  await page.locator('#open-drawer').click();
  const drawer = page.locator('[data-overlay-kind="drawer"][data-state="open"]');
  await drawer.waitFor();
  await waitForActiveWithin('[data-overlay-kind="drawer"][data-state="open"]');
  const nestedFocus = await drawer.evaluate((node) => node.contains(document.activeElement));
  await page.keyboard.press('Escape');
  await drawer.waitFor({ state: 'hidden' });
  // Public-surface equivalent: the drawer root carries [data-overlay-kind];
  // TDesign masks expose no public marker, so vendor residue is verified via
  // class inspection instead of vendor-class selector literals.
  await page.waitForFunction(() => !document.querySelector('[data-overlay-kind="drawer"]')
    && !Array.from(document.body.querySelectorAll('*')).some(node => node.classList.contains('t-drawer') || node.classList.contains('t-drawer__mask')));
  const closedDrawerResidueCount = await page.evaluate(() => (document.querySelector('[data-overlay-kind="drawer"]') ? 1 : 0)
    + Array.from(document.body.querySelectorAll('*')).filter(node => node.classList.contains('t-drawer') || node.classList.contains('t-drawer__mask')).length);
  await page.waitForFunction(() => document.activeElement?.id === 'open-drawer');
  const nestedRestore = await page.evaluate(() => document.activeElement?.id === 'open-drawer');
  const nestedBodyLocked = await page.evaluate(() => getComputedStyle(document.body).overflow === 'hidden');
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement?.id === 'opener');
  const openerRestored = await page.evaluate(() => document.activeElement?.id === 'opener');
  const bodyReleased = await page.evaluate(() => getComputedStyle(document.body).overflow !== 'hidden');

  await page.evaluate(() => { window.overlayState.locked = true; });
  const locked = page.locator('[data-overlay-kind="dialog"][data-state="open"][data-dismissible="false"]');
  await locked.waitFor();
  await page.keyboard.press('Escape');
  await locked.dispatchEvent('mousedown', { bubbles: true });
  const lockedRemains = await locked.count() === 1;
  await page.evaluate(() => { window.overlayState.locked = false; });
  await locked.waitFor({ state: 'hidden' });
  await page.evaluate(() => { window.overlayState.empty = true; });
  const emptySurface = page.locator('[data-overlay-kind="dialog"][data-state="open"]');
  await emptySurface.waitFor();
  await waitForActiveWithin('[data-overlay-kind="dialog"][data-state="open"]');
  const emptyInitialFocus = await emptySurface.evaluate((node) => node.contains(document.activeElement));
  await page.keyboard.press('Tab');
  const emptyTabContained = await emptySurface.evaluate((node) => node.contains(document.activeElement));
  await page.evaluate(() => { window.overlayState.empty = false; });

  await emptySurface.waitFor({ state: 'hidden' });
  // Start the conditional relation case without queued focus work from the other overlays.
  await page.reload();
  for (const [width, height] of [[1440, 960], [390, 844]]) {
    await page.setViewportSize({ width, height });
    for (const count of [0, 4, 40]) {
      await page.evaluate((rowCount) => {
        const columns = ['名称', '编号', '类别', '说明', '负责人', '部门'].map((label, index) => ({ label, name: 'field' + index }));
        if (rowCount === 4) {
          columns.push(
            { name: 'active', label: '启用', type: 'boolean' },
            { name: 'published', label: '发布时间', type: 'datetime', temporal: { kind: 'datetime', timezoneAuthority: 'user' } },
            { name: 'effective', label: '生效日期', type: 'date', temporal: { kind: 'date', timezoneAuthority: 'not_applicable' } },
          );
        }
        window.overlayState.confirmed = null;
        window.overlayState.candidates = {
          open: true, loading: false, error: '', scopeChanged: false, selectedId: null,
          keyword: '', title: '搜索更多', labels: {}, columns: window.readCandidateColumns(columns), createMode: 'none',
          controls: {
            filters: Array.from({ length: rowCount === 4 ? 2 : 10 }, (_, i) => ({
              id: String(i), label: '筛选条件 ' + i, available: true, periods: [], defaultPeriods: [],
            })),
            groups: [{ id: 'group', label: '分组' }], facets: [],
          },
          selection: { filters: {}, group: '', facets: {}, groupOffset: 0, rowOffsets: {} },
          rows: Array.from({ length: rowCount }, (_, i) => ({
            id: i + 1, label: '记录 ' + i,
            values: {
              ...Object.fromEntries(columns.map(({ name, label }) => [name, label + i])),
              active: [false, true, null, false][i],
              published: '2026-12-31 18:30:00',
              effective: '2026-12-31',
            },
          })),
        };
      }, count);
      const opener = page.getByPlaceholder('选择关联记录');
      await opener.click();
      await page.getByRole('button', { name: '搜索更多' }).click({ timeout: 5000 });
      const dialog = page.locator('[data-professional-relation-lifecycle="search"]');
      await dialog.waitFor();
      const search = dialog.locator('[role="search"] input');
      await page.waitForFunction(() => document.activeElement?.matches('[role="search"] input'));
      await dialog.evaluate(async node => {
        for (let el = node; el; el = el.parentElement) {
          await Promise.all(el.getAnimations().map(animation => animation.finished));
        }
      });
      const cancel = dialog.getByRole('button', { name: '取消' });
      const confirm = dialog.getByRole('button', { name: '选择' });
      const heading = dialog.getByRole('heading', { name: '搜索更多' });
      const fixedControls = [heading, cancel, confirm];
      const before = await Promise.all(fixedControls.map(control => control.boundingBox()));
      const outerOverflow = await dialog.evaluate(node => {
        for (let el = node; el && el !== document.body; el = el.parentElement) {
          if (/auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight) return true;
        }
        return false;
      });
      const evidence = { width, height, count, before, outerOverflow };
      await page.screenshot({ path: `.runtime/overlay-lifecycle/relation-${width}-${count}.png` });
      if (outerOverflow || before.some(box => !box || box.y < 0 || box.y + box.height > height || box.x < 0 || box.x + box.width > width)) {
        throw new Error('Relation dialog title or actions outside viewport');
      }
      if (!await confirm.isDisabled()) throw new Error('Unselected result can be confirmed');
      if (count) {
        const rows = dialog.locator('[data-semantic-component="RelationSearchResult"]:visible');
        if (await rows.count() !== count) throw new Error('Missing relation candidates');
        if (count === 4) {
          const text = await rows.allTextContents();
          if (!text[0].includes('2027-01-01 02:30') || !text[0].includes('2026-12-31') || text[0].includes('18:30')) {
            throw new Error('Candidate publication time or effective date was displayed incorrectly');
          }
          if (!text[0].includes('否') || !text[1].includes('是') || /[是否]/.test(text[2])) {
            throw new Error('Boolean candidate status did not distinguish false, true and missing');
          }
        }
        const last = rows.last();
        await rows.first().focus();
        await page.keyboard.press('Space');
        if (width === 390) {
          await last.locator('strong').click();
        } else {
          await page.keyboard.press('End');
          if (!await last.evaluate(row => row === document.activeElement)) throw new Error('End did not focus the last candidate');
        }
        if (await last.getAttribute('aria-selected') !== 'true') throw new Error('Keyboard selection failed');
        if (!await confirm.isEnabled()) throw new Error('Selected result cannot be confirmed');
        const scroll = await last.evaluate(row => {
          const regions = [];
          for (let el = row.parentElement; el && el.getAttribute('role') !== 'dialog'; el = el.parentElement) {
            if (/auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight) regions.push(el.scrollTop);
          }
          return regions;
        });
        evidence.scroll = scroll;
        if (scroll.length > 1 || scroll[0] === 0 || (count === 40 && !scroll.length)) throw new Error('Expected a single results scroll area');
        evidence.after = await Promise.all(fixedControls.map(control => control.boundingBox()));
        if (evidence.after.some((box, index) => !box || box.y !== before[index].y)) throw new Error('Results moved dialog controls');
        await confirm.click();
        if (await page.evaluate(() => window.overlayState.confirmed) !== count) throw new Error('Wrong relation confirmed');
      } else {
        await dialog.getByRole('heading', { name: '未找到匹配记录' }).waitFor();
        await page.evaluate(() => {
          const dialog = window.overlayState.relation;
          dialog.controls.facets = [{ id: 'company', label: '公司', available: true, select: 'multi' }];
          dialog.selection.facets = { company: [7] };
          dialog.result = { rows: [], groups: [], facets: [{ id: 'company', status: 'available',
            values: [{ id: 7, label: '甲公司', count: 12 }] }] };
        });
        const company = dialog.getByRole('checkbox', { name: '甲公司（12）' });
        await company.waitFor();
        await search.fill('未匹配');
        const selectedCompany = dialog.getByRole('checkbox', { name: '甲公司', exact: true });
        assert.equal(await company.count(), 0, 'Changed keyword retained the previous candidate count');
        assert.ok(await selectedCompany.isChecked());
        await page.evaluate(() => { window.overlayState.relation.loading = true; });
        assert.equal(await company.count(), 0);
        await page.evaluate(() => {
          const dialog = window.overlayState.relation;
          dialog.loading = false;
          dialog.error = '查询失败';
        });
        assert.equal(await company.count(), 0);
        await page.evaluate(() => {
          const dialog = window.overlayState.relation;
          dialog.error = '';
          dialog.result.facets[0].values[0].count = 0;
        });
        assert.ok(await dialog.getByRole('checkbox', { name: '甲公司（0）' }).isChecked());
        await page.keyboard.press('Tab');
        if (!await dialog.evaluate(node => node.contains(document.activeElement))) throw new Error('Focus escaped dialog');
        if (width === 390) await page.keyboard.press('Escape');
        else await cancel.click();
      }
      await dialog.waitFor({ state: 'hidden' });
      if (await page.evaluate(() => document.body.style.overflow === 'hidden')) throw new Error('Relation scroll lock retained');
      if (!count) {
        const restored = await opener.evaluate(input => document.activeElement === input);
        await page.keyboard.press('Tab');
        const continued = await page.evaluate(() => document.activeElement?.id === 'after-relation');
        console.log('[relation-dismiss]', JSON.stringify({ width, restored, continued }));
        if (!restored || !continued) throw new Error('Relation dismiss lost the originating field or the next Tab stop');
      }
      console.log('[relation-dialog]', JSON.stringify(evidence));
    }
  }

  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(() => {
      window.pagingRows = ['采购经办', '仓管', '项目经理'].map((label, index) => ({ id: index + 1, label, values: { name: label } }));
      window.overlayState.candidates = { ...window.overlayState.candidates, selectedId: null, rows: window.pagingRows.slice(0, 2),
        columns: [{ name: 'name', label: '角色' }], controls: undefined,
        result: { rows: [], groups: [], facets: [], page: { offset: 0, total: 3, next: 2 } } };
    });
    await page.getByPlaceholder('选择关联记录').click();
    await page.getByRole('button', { name: '搜索更多' }).click();
    const dialog = page.locator('[data-professional-relation-lifecycle="search"]');
    await dialog.getByText('显示第 1–2 条，共 3 条').waitFor();
    await dialog.getByRole('button', { name: '下一页' }).click();
    await dialog.getByText('显示第 3 条，共 3 条').waitFor();
    await dialog.getByRole('button', { name: '上一页' }).click();
    await dialog.getByText('显示第 1–2 条，共 3 条').waitFor();
    await dialog.getByRole('button', { name: '下一页' }).click();
    await dialog.getByRole('option', { name: /项目经理/ }).click();
    await dialog.getByRole('button', { name: '选择', exact: true }).click();
    assert.equal(await page.evaluate(() => window.overlayState.confirmed), 3);
  }

  const pass = initialOverlayResidueCount === 0 && closedDrawerResidueCount === 0
    && initialStructuredActivations === 1
    && disabledPropEvidence.disabled && disabledPropEvidence.ariaDisabled === 'true'
    && disabledPropEvidence.ariaBusy === null && disabledPropEvidence.dataLoading === null
    && disabledPropEvidence.activationCount === 1
    && loadingPropEvidence.disabled && loadingPropEvidence.ariaDisabled === 'true'
    && loadingPropEvidence.ariaBusy === 'true' && loadingPropEvidence.dataLoading === 'true'
    && loadingPropEvidence.loadingLabel === '组件处理中'
    && loadingPropEvidence.activationCount === 1
    && restoredStructuredActivations === 2
    && initialFocus && nestedFocus
    && nestedRestore && openerRestored
    && bodyLocked && nestedBodyLocked && bodyReleased && lockedRemains
    && emptyInitialFocus && emptyTabContained
    && Boolean(labelled.labelledby) && Boolean(labelled.describedby)
    && errors.length === 0;
  console.log(JSON.stringify({ pass, structuredButtonProps: { initialStructuredActivations, disabledPropEvidence, loadingPropEvidence, restoredStructuredActivations }, initialOverlayResidueCount, closedDrawerResidueCount, initialFocus, nestedFocus, nestedRestore, openerRestored, bodyLocked, nestedBodyLocked, bodyReleased, lockedRemains, emptyInitialFocus, emptyTabContained, labelled, errors }, null, 2));
  if (!pass) process.exitCode = 1;
} finally {
  await browser.close();
  await server.close();
}

}

async function runPageRendererScope() {
  const entryId = '\0page-renderer-browser-entry';
  const server = await createServer({
    root: new URL('../../frontend/apps/web', import.meta.url).pathname,
    logLevel: 'error', server: { host: '127.0.0.1', port: 0, hmr: false },
    plugins: [{
      name: 'page-renderer-browser-harness',
      configureServer(vite) {
        vite.middlewares.use('/__page_renderer.html', (_request, response) => {
          response.setHeader('content-type', 'text/html; charset=utf-8');
          response.end('<!doctype html><html><head><link rel="icon" href="data:,"></head><body><div id="app"></div><script type="module" src="/__page_renderer.js"></script></body></html>');
        });
      },
      resolveId(id) { return id === '/__page_renderer.js' ? entryId : undefined; },
      load(id) {
        if (id !== entryId) return undefined;
        return `
          import { createApp, h, reactive, nextTick } from 'vue';
          import { createPinia } from 'pinia';
          import { createMemoryHistory, createRouter, RouterView } from 'vue-router';
          import PageRenderer from '/src/components/page/PageRenderer.vue';
          import WorkbenchView from '/src/views/WorkbenchView.vue';
          import LoginView from '/src/views/LoginView.vue';
          import AccountActivationView from '/src/views/AccountActivationView.vue';
          import PasswordRecoveryView from '/src/views/PasswordRecoveryView.vue';
          import { useSessionStore } from '/src/stores/session';
          import '/src/styles/design-system.css';
          const types = ['metric_row','todo_list','alert_panel','entry_grid','record_summary','record_table','progress_summary','activity_feed','accordion_group','boq_import_preview','chart_dataset','rich_text_overview'];
          const blocks = types.map((type, index) => ({key:type, block_type:type, title:'Title '+type, data_source:type, priority:12-index,
            ...(type==='todo_list' ? {actions:[{key:'header_probe',label:'Header action'}]} : {})}));
          blocks.push({key:'unknown',block_type:'unregistered_fixture',title:'Unknown'});
          const probe = reactive({
            contract: {page:{title:'Renderer fixture',subtitle:'Declared subtitle',global_actions:[{key:'global_probe',label:'Global probe',intent:'declared.intent',target:{model:'x.fixture',id:7}}]},
              zones:[{key:'secondary',title:'Second zone',priority:0,display_mode:'grid',blocks:[]},
                {key:'today_focus',title:'Declared zone',priority:10,zone_type:'primary',display_mode:'stack',blocks}]},
            datasets: {
              metric_row:[{key:'metric',label:'Metric label',value:42,action_key:'metric_probe'}],
              todo_list:[{id:1,title:'Todo label',description:'Todo body',action_key:'todo_probe'}],
              alert_panel:[{id:2,title:'Alert label',description:'Alert body',action_key:'alert_probe'}],
              entry_grid:[{id:'entry',title:'Entry label',hint:'Entry hint',action_key:'entry_probe'},{id:'readonly',title:'Readonly entry',hint:'No action'}],
              record_summary:[{key:'summary',label:'Summary label',value:'Summary value'}],
              record_table:{columns:['name'],column_labels:{name:'Declared column'},rows:[{name:'First row'},{name:'Second row'}]},
              progress_summary:[{key:'rate',label:'Progress label',value:42,unit:'%'}],
              activity_feed:[{id:3,title:'Activity label',description:'Activity body',action_key:'activity_probe'}],
              accordion_group:[{id:4,title:'Disclosure row',description:'Disclosure body'}],
              boq_import_preview:{data:{empty_message_no_context:'BOQ no context'}},
              chart_dataset:{data:{empty_message_no_context:'Chart no context'}},
              rich_text_overview:{data:{project_id:7,content:'<p>Rich content</p>',overview_digest:'digest',can_edit:false}},
            }, events:[],
          });
          window.sceneProbe=probe;
          window.updateSceneProbe=async () => {probe.datasets.record_table={columns:['name'],column_labels:{name:'Updated column'},rows:[],empty_message:'Declared empty table'};probe.datasets.metric_row=[];probe.contract.page.title='Updated renderer';await nextTick();};
          const pinia = createPinia();
          const router = createRouter({history:createMemoryHistory(),routes:[
            {path:'/workbench',name:'workbench',component:WorkbenchView},
            {path:'/p/:sceneKey',name:'page',component:{render:()=>null}},
            {path:'/my-work',component:{render:()=>null}},
            {path:'/published-login',component:LoginView},
            {path:'/published-activation',component:AccountActivationView},
            {path:'/published-recovery',component:PasswordRecoveryView},
          ]});
          const session = useSessionStore(pinia);
          window.showWorkbench = async (unified) => {
            session.scenes = [{
              key:'diagnostic.fixture',tiles:[
                {key:'allowed',title:'Published tile',payload:{scene_key:'projects.workspace'},allowed:true},
                {key:'denied',title:'Denied tile',payload:{scene_key:'projects.edit'},allowed:false,reason:'入口权限未开放'},
              ],
            }];
            session.pageContracts = unified ? {workbench:{page_orchestration:{
              contract_version:'2.0.0',schema_version:'2.0.0',
              page:{title:'Workbench fixture',global_actions:[{key:'open_list',label:'Published header',target:{path:'/ignored'}}]},
              zones:[{key:'navigation',blocks:[
                {key:'workbench.tiles',block_type:'entry_grid',data_source:'ds_section_tiles'},
              ]}],
              action_schema:{actions:{open_list:{intent:'ui.contract',target:{kind:'route.path',path:'/my-work'}}}},
            }}} : {};
            await router.push({name:'workbench',query:{reason:'CAPABILITY_MISSING',scene:'diagnostic.fixture',preset:'fixture'}});
            probe.workbench = true;
            await nextTick();
          };
          window.showAuth = async (path, recoveryTarget = {kind:'route.path',path:'/published-login'}) => {
            const authContract = (entries) => ({page_orchestration:{
              contract_version:'2.0.0',schema_version:'2.0.0',
              page:{global_actions:entries.map(([key,label]) => ({key,label,intent:'ui.contract'}))},
              action_schema:{actions:Object.fromEntries(entries.map(([key,,target]) => [key,{target}]))},
            }});
            session.pageContracts = {
              login: authContract([
                ['open_account_activation','Published activation',{kind:'route.path',path:'/published-activation'}],
                ['open_password_recovery','Published recovery',{kind:'route.path',path:'/published-recovery'}],
              ]),
              account_activation: authContract([['open_login','Published sign in',{kind:'route.path',path:'/published-login'}]]),
              password_recovery: authContract([['open_login','Published sign in',recoveryTarget]]),
            };
            probe.auth = true;
            await router.push(path);
            await nextTick();
          };
          window.workbenchDestination = () => router.currentRoute.value.fullPath;
          createApp({render:()=>probe.auth ? h(RouterView) : probe.workbench
            ? h(WorkbenchView)
            : h(PageRenderer,{contract:probe.contract,datasets:probe.datasets,primaryHeading:true,onAction:event=>probe.events.push(event)})
          }).use(pinia).use(router).mount('#app');
        `;
      },
    }],
  });
  let browser;
  let checks = 0;
  const check = (condition, label) => { if (!condition) throw new Error(label); checks += 1; };
  try {
    await server.listen();
    const address = server.httpServer?.address();
    if (!address || typeof address === 'string') throw new Error('page renderer host needs loopback TCP address');
    const origin = `http://127.0.0.1:${address.port}`;
    browser = await launchChromium({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [], forbiddenRequests = [];
    page.on('console', message => { if (message.type() === 'error') errors.push(`console:${message.text()}`); });
    page.on('pageerror', error => errors.push(`page:${error.message}`));
    await page.route('**/*', async route => {
      const request = route.request(), url = new URL(request.url());
      if (request.method() === 'GET' && url.pathname === '/api/v1/auth/password-recovery/status') {
        return route.fulfill({ json: { ok: true, self_service_enabled: false, message: 'Published recovery status' } });
      }
      if (url.origin !== origin || request.method() !== 'GET' || url.pathname.startsWith('/api/')) {
        forbiddenRequests.push(`${request.method()} ${url.origin}${url.pathname}`); await route.abort();
      } else await route.continue();
    });
    await page.goto(`${origin}/__page_renderer.html`);
    await page.locator('.block-rich-text-overview').waitFor();
    check(await page.locator('.block-renderer').count() === 12, 'all twelve registered block families render');
    for (const type of ['metric_row','todo_list','alert_panel','entry_grid','record_summary','record_table','progress_summary','activity_feed','accordion_group','boq_import_preview','chart_dataset','rich_text_overview']) {
      const host = page.locator(`[data-block-type="${type}"]`);
      check(await host.locator('[data-semantic-component="ScCard"]').count() === 1, `${type}: one official Card owner`);
      // The semantic marker sits on the card element itself, so real-TDesign
      // and borderless assertions run via class inspection on that node.
      check(await host.locator('[data-semantic-component="ScCard"]').evaluate(node => node.classList.contains('t-card')), `${type}: real TDesign Card`);
      check(await host.locator('[data-semantic-component="ScCard"]').evaluate(node => !node.classList.contains('t-card--bordered')), `${type}: borderless Card`);
      check(await host.locator(':scope > article').evaluate(node => {
        const style = getComputedStyle(node); return style.borderTopWidth === '0px' && style.paddingTop === '0px' && style.boxShadow === 'none' && style.backgroundColor === 'rgba(0, 0, 0, 0)';
      }), `${type}: transparent semantic host`);
    }
    check(await page.locator('.block-fallback').count() === 1, 'unknown block fails soft beside known blocks');
    check(await page.locator('.zone-renderer').first().locator('h3').textContent() === 'Declared zone', 'zone priority retained');
    check(await page.locator('.block-renderer').first().getAttribute('data-block-type') === 'metric_row', 'block priority retained');
    for (const selector of ['.page-renderer-header','.zone-renderer']) check(await page.locator(selector).first().evaluate(node => {
      const style=getComputedStyle(node);return style.borderTopWidth==='0px' && style.boxShadow==='none' && style.backgroundColor==='rgba(0, 0, 0, 0)';
    }), `${selector}: no extra card shell`);
    check(await page.locator('.zone-renderer-body.display-stack').count() === 1 && await page.locator('.zone-renderer-body.display-grid').count() === 1, 'declared stack and grid retained');
    const table = page.locator('[data-block-type="record_table"]');
    check(await table.locator('.t-table tbody tr').count() === 2, 'actual table renders two rows');
    check((await table.innerText()).includes('Declared column') && (await table.innerText()).includes('First row') && (await table.innerText()).includes('Second row'), 'declared table label and values retained');
    await page.getByRole('button', { name: 'Global probe', exact: true }).click();
    check(await page.evaluate(() => JSON.stringify(window.sceneProbe.events[0]) === JSON.stringify({actionKey:'global_probe',blockKey:'',zoneKey:'',item:{},intent:'declared.intent',target:{model:'x.fixture',id:7}})), 'global intent/target event preserved');
    const headerAction = page.getByRole('button', {name:'Header action',exact:true});
    check(await headerAction.evaluate(node => node.classList.contains('t-button')), 'block header action uses actual official button');
    await headerAction.click();
    check(await page.evaluate(() => {const e=window.sceneProbe.events.at(-1);return e.actionKey==='header_probe'&&e.blockKey==='todo_list'&&e.zoneKey==='today_focus';}), 'card action reaches PageRenderer');
    const entry = page.locator('.entry-item').filter({hasText:'Entry label'});
    check(await entry.getAttribute('data-primitive-driver') === 'browser-structured', 'entry tile uses registered structured button extension');
    await entry.click();
    check(await page.evaluate(() => {const e=window.sceneProbe.events.at(-1);return e.actionKey==='entry_probe'&&e.blockKey==='entry_grid'&&e.item.id==='entry';}), 'entry structured action bubbles without payload loss');
    const readonly = page.locator('.entry-item--readonly');
    check(await readonly.evaluate(node=>node.tagName==='ARTICLE'&&!node.hasAttribute('data-primitive-driver')), 'readonly tile remains non-button');
    const eventsBefore = await page.evaluate(()=>window.sceneProbe.events.length); await readonly.click();
    check(await page.evaluate(()=>window.sceneProbe.events.length) === eventsBefore, 'readonly tile emits no action');
    const disclosure=page.locator('[data-block-type="accordion_group"]');
    check(await disclosure.locator('.t-card__title').count() === 0, 'disclosure has no duplicate card title');
    const trigger=disclosure.locator('[data-disclosure-trigger]');
    check(await trigger.getAttribute('aria-expanded')==='true', 'disclosure initially open');
    await trigger.click(); check(await trigger.getAttribute('aria-expanded')==='false','disclosure collapses');
    await trigger.click(); check(await trigger.getAttribute('aria-expanded')==='true','disclosure reopens');
    check((await page.locator('.block-rich-text-overview').innerText()).includes('Rich content') && await page.locator('[data-action="begin-edit"]').count()===0, 'readonly rich content retains permission gate');
    check((await page.locator('.block-chart-dataset').innerText()).includes('Chart no context') && (await page.locator('.block-boq-import-preview').innerText()).includes('BOQ no context'),'declared missing-context states retained');
    await page.evaluate(()=>window.updateSceneProbe());
    check(await page.locator('h1').textContent()==='Updated renderer','contract updates propagate through actual tree');
    check((await table.innerText()).includes('Declared empty table') && await table.locator('tbody tr').count()===0,'table update reaches empty state');
    check((await page.locator('[data-block-type="metric_row"]').innerText()).includes('暂无指标'),'metric update reaches empty state');
    check(await page.locator('[data-semantic-component="ScCard"]').count()===12,'updates retain exactly twelve Card owners');
    await page.evaluate(() => window.showWorkbench(true));
    const unifiedDenied = page.locator('.entry-item--readonly').filter({hasText:'Denied tile'});
    check((await unifiedDenied.innerText()).includes('入口权限未开放'), 'unified workbench displays the published denial');
    await unifiedDenied.click();
    check((await page.evaluate(() => window.workbenchDestination())).startsWith('/workbench?'), 'unified denied tile keeps the current route');
    await page.getByRole('button', {name:'Published tile'}).click();
    await page.waitForFunction(() => window.workbenchDestination() === '/p/projects.workspace?preset=fixture');
    checks += 1;
    await page.evaluate(() => window.showWorkbench(true));
    await page.getByRole('button', {name:'Published header'}).click();
    await page.waitForFunction(() => window.workbenchDestination() === '/my-work?preset=fixture');
    checks += 1;
    await page.evaluate(() => window.showWorkbench(false));
    const fallbackDenied = page.getByRole('button', {name:/Denied tile/});
    check(await fallbackDenied.isDisabled() && (await fallbackDenied.innerText()).includes('入口权限未开放'), 'fallback workbench disables the denied tile with the same reason');
    await page.getByRole('button', {name:'Published tile'}).click();
    await page.waitForFunction(() => window.workbenchDestination() === '/p/projects.workspace?preset=fixture');
    checks += 1;
    await page.evaluate(() => window.showAuth('/published-login'));
    await page.getByRole('button', {name:'Published activation'}).click();
    await page.locator('#activation-code').waitFor();
    check(await page.evaluate(() => window.workbenchDestination()) === '/published-activation', 'login opens the published activation route');
    await page.getByRole('button', {name:'Published sign in'}).click();
    await page.getByRole('button', {name:'Published recovery'}).click();
    await page.getByText('Published recovery status').waitFor();
    check(await page.evaluate(() => window.workbenchDestination()) === '/published-recovery', 'login opens the published recovery route');
    await page.getByRole('button', {name:'Published sign in'}).click();
    await page.getByRole('button', {name:'Published activation'}).waitFor();
    check(await page.evaluate(() => window.workbenchDestination()) === '/published-login', 'recovery returns through the published action');
    await page.evaluate(() => window.showAuth('/published-recovery', {}));
    await page.locator('[data-contract-gap]').waitFor();
    check(await page.getByRole('button', {name:'Published sign in'}).count() === 0, 'unusable public return action displays a contract defect');
    check(errors.length===0, `zero browser errors: ${JSON.stringify(errors)}`);
    check(forbiddenRequests.length===0, `no business or external requests: ${JSON.stringify(forbiddenRequests)}`);
    console.log(JSON.stringify({pass:true,scope:'page-renderer',checks,real_chain:'PageRenderer/ZoneRenderer/registry/Sc/TDesign',entry_driver:'browser-structured',transport:'not_exercised',backend_acceptance:false,errors,forbiddenRequests}));
  } finally { try { await browser?.close(); } finally { await server.close(); } }
}
