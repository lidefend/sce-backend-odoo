import assert from 'node:assert/strict';
import { createServer } from '../node_modules/vite/dist/node/index.js';
import { launchChromium } from '../../../../scripts/verify/playwright_runtime.mjs';

const controls = {
  ScInput: { modelValue: '' },
  ScTextarea: { modelValue: '' },
  ScSelect: { modelValue: '', options: [{ value: '1', label: '示例' }] },
  ScAutoComplete: { modelValue: '', options: ['示例'] },
  ScNumberInput: { modelValue: 1 },
  ScDateField: { modelValue: '' },
  ScDatePicker: { modelValue: '' },
  ScTimePicker: { modelValue: '' },
  ScRelationField: { modelValue: '', options: [{ value: '1', label: '示例' }] },
  ScCheckbox: { label: '示例' },
  ScRadio: { value: '1' },
  ScRadioGroup: { modelValue: '1', options: [{ value: '1', label: '示例' }] },
  ScSwitch: { modelValue: false },
  ScFileField: { chooseLabel: '选择文件' },
  ScUpload: { files: [] },
  ScNativeSelect: {},
};
const inputTypes = ['text', 'search', 'number', 'url', 'tel', 'password', 'email', 'date', 'datetime-local', 'time', 'color'];
const keyboardCases = [...inputTypes, 'ScTextarea', 'ScSceneInput', 'ScSceneTextarea', 'ScDateField', 'ScSelect'];
const sceneKinds = ['text', 'amount', 'textarea', 'date', 'select'];
const popupControls = ['ScAutoComplete', 'ScSelect', 'ScDateField', 'ScDatePicker', 'ScTimePicker'];
const professionalOptionLabel = '焦点测试成员';
const entry = '\0sce-input-focus-harness';
const server = await createServer({
  root: new URL('..', import.meta.url).pathname,
  logLevel: 'error',
  server: { host: '127.0.0.1', port: 0, hmr: false },
  plugins: [{
    name: 'sce-input-focus-harness',
    configureServer(vite) {
      vite.middlewares.use('/__input_focus.html', (_request, response) => {
        response.setHeader('content-type', 'text/html');
        response.end('<!doctype html><html lang="zh"><div id="app"></div><script type="module" src="/__input_focus.js"></script></html>');
      });
    },
    resolveId(id) { return id === '/__input_focus.js' ? entry : undefined; },
    load(id) {
      if (id !== entry) return undefined;
      return `
        import { createApp, h } from 'vue';
        import { SceneUiProvider, SceneFieldControl } from '@sc/ui/form';
        import ProfessionalManyToManySelect from '/src/components/professional-fields/ProfessionalManyToManySelect.vue';
        import '/src/styles/design-system.css';
        import '/src/styles/accessibility.css';
        ${Object.keys(controls).map(name => `import ${name} from '/src/components/design-system/${name}.vue';`).join('\n')}
        import ScSceneInput from '/src/components/design-system/scene-adapter/ScSceneInput.vue';
        import ScSceneTextarea from '/src/components/design-system/scene-adapter/ScSceneTextarea.vue';
        import { createPrimitiveKeyboardHandler } from '/src/components/design-system/primitiveAdapter.ts';
        const delivered = [];
        const forward = createPrimitiveKeyboardHandler((type, event) => delivered.push([type, event]));
        const enter = new KeyboardEvent('keydown', { key: 'Enter' });
        forward('', { e: enter });
        forward({ e: enter });
        forward(enter);
        window.singleDelivery = delivered.length === 1 && delivered[0][0] === 'keydown' && delivered[0][1] === enter;
        window.keys = [];
        window.submits = 0;
        const keyboardCase = name => {
          const component = { ScTextarea, ScSceneInput, ScSceneTextarea, ScDateField, ScSelect }[name] || ScInput;
          const record = payload => {
            const e = payload.nativeEvent || payload;
            if (e.key !== 'Enter' && e.key !== 'ArrowLeft') return;
            if (e.key === 'Enter' && (!name.endsWith('Textarea') || e.ctrlKey || e.metaKey)) e.preventDefault();
            window.keys.push([e.type, e.key, e.code, e.ctrlKey, e.metaKey, e instanceof KeyboardEvent, e.target === document.activeElement]);
          };
          return h('form', { 'data-keys': name, onSubmit: e => { e.preventDefault(); window.submits++; } }, [
            h(component, {
              ...(controls[name]?.[1] || { modelValue: '' }),
              ...(component === ScInput ? { type: name } : {}),
              onKeydown: record, onKeyup: record,
            }),
            h('button', { type: 'submit' }, '提交'),
          ]);
        };
        const controls = { ${Object.keys(controls).map(name => `${name}: [${name}, ${JSON.stringify(controls[name])}]`).join(',')} };
        controls.ScRadio[1].value = '1';
        controls.ScRadioGroup[1].options = ['示例'];
        for (const name of ${JSON.stringify(popupControls)}) {
          controls[name][1].popupProps = { overlayClassName: 'focus-test-popup-' + name };
        }
        controls.ScRelationField[1].panelClass = 'focus-test-popup-ScRelationField';
        const adapter = {
          relationIds: () => [],
          selectedRelationOptions: () => [],
          relationOptionsForField: () => [{ id: 1, label: ${JSON.stringify(professionalOptionLabel)} }],
          onRelationSearch: () => {},
          clearM2mInlineCreateFailure: () => {},
          setM2mDropdownOpen: () => {},
        };
        const render = (name, control) => h('section', { 'data-control': name }, [
          h('button', { 'data-focus-before': '' }, '之前'),
          h('div', { 'data-focus-control': '' }, [control]),
          h('button', { 'data-focus-after': '' }, '之后'),
        ]);
        createApp({
          render: () => h(SceneUiProvider, { kit: 'sc-native' }, {
            default: () => [
              ...${JSON.stringify(keyboardCases)}.map(keyboardCase),
              ...Object.entries(controls).map(([name, [component, props]]) => render(name,
                h(component, props, name === 'ScNativeSelect' ? () => [h('option', { value: '1' }, '示例')] : undefined))),
              render('ScInputPassword', h(ScInput, { type: 'password', modelValue: '' })),
              render('ScInputEmail', h(ScInput, { type: 'email', modelValue: '' })),
              render('ProfessionalManyToManySelect', h(ProfessionalManyToManySelect, {
                field: { name: 'members', key: 'members', label: '成员' }, adapter,
              })),
              ...${JSON.stringify(sceneKinds)}.map(kind => render('native-' + kind, h(SceneFieldControl, {
                field: { id: 'native-' + kind, kind, options: [{ key: '1', label: '示例' }] }, modelValue: '',
              }))),
            ],
          }),
        }).mount('#app');
      `;
    },
  }],
});

await server.listen();
const browser = await launchChromium({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(6000);
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__input_focus.html`);
  const failures = [];
  for (const name of keyboardCases) {
    const input = page.locator(`[data-keys="${name}"] input:visible, [data-keys="${name}"] textarea`).first();
    await input.focus();
    for (const code of ['Enter', 'NumpadEnter', 'ArrowLeft']) {
      await page.keyboard.press(code);
      const events = await page.evaluate(() => window.keys.splice(0));
      const expected = ['keydown', 'keyup'].map(type =>
        [type, code === 'ArrowLeft' ? code : 'Enter', code, false, false, true, true]);
      if (JSON.stringify(events) !== JSON.stringify(expected)) failures.push({ name, code, events });
    }
    await input.evaluate(element => {
      for (const flags of [{ isComposing: true }, { keyCode: 229 }]) {
        element.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, ...flags }));
        element.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', bubbles: true }));
      }
    });
    assert.deepEqual(await page.evaluate(() => window.keys.splice(0)), [], name + ' IME confirmation');
    if (name.endsWith('Textarea')) {
      assert.ok((await input.inputValue()).includes('\n'), name + ' plain Enter inserts a newline');
      for (const modifier of ['Control', 'Meta']) {
        const before = await input.inputValue();
        await page.keyboard.press(modifier + '+Enter');
        assert.equal(await input.inputValue(), before);
        assert.deepEqual(await page.evaluate(() => window.keys.splice(0)), ['keydown', 'keyup'].map(type =>
          [type, 'Enter', 'Enter', modifier === 'Control', modifier === 'Meta', true, true]));
      }
    } else {
      await page.keyboard.down('Enter');
      await page.keyboard.down('Enter');
      await page.keyboard.up('Enter');
      assert.deepEqual(await page.evaluate(() => window.keys.splice(0).map(e => e[0])),
        ['keydown', 'keyup'], name + ' held Enter');
    }
    await page.keyboard.press('Escape');
  }
  assert.equal(await page.evaluate(() => window.singleDelivery), true);
  assert.deepEqual(failures, []);
  assert.equal(await page.evaluate(() => window.submits), 0);
  const focusCases = [...Object.keys(controls), 'ScInputPassword', 'ScInputEmail', 'ProfessionalManyToManySelect', ...sceneKinds.map(kind => 'native-' + kind)];
  const popupCases = new Map(
    [...popupControls, 'ScRelationField'].map(name => [name, page.locator(`.focus-test-popup-${name}`)]),
  );
  popupCases.set('ProfessionalManyToManySelect', page.getByText(professionalOptionLabel, { exact: true }));
  const passed = [];
  for (const name of focusCases) {
    const region = page.locator(`[data-control="${name}"]`);
    const host = region.locator('[data-focus-control]');
    const before = region.locator('[data-focus-before]');
    const styles = () => host.evaluate(async element => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const controls = [...element.querySelectorAll('*')].filter(node => node.getClientRects().length);
      const active = document.activeElement;
      const own = active?.closest('[data-focus-ring-owner]')?.getAttribute('data-focus-ring-owner') || '';
      const chrome = controls.map(node => {
        const computed = getComputedStyle(node);
        return [computed.outlineStyle, computed.outlineWidth, computed.borderTopColor, computed.boxShadow];
      });
      return { inside: element.contains(active), keyboard: active?.matches(':focus-visible'), own, chrome,
        outline: getComputedStyle(active).outlineStyle, tag: active?.tagName };
    });
    await page.mouse.click(2, 2);
    await before.focus();
    const idle = await styles();
    await page.keyboard.press('Tab');
    let tab = await styles();
    assert.ok(tab.inside && tab.keyboard, `${name}: Tab focuses the control ${JSON.stringify(tab)}`);
    assert.notDeepEqual(tab.chrome, idle.chrome, `${name}: keyboard focus must change visible control chrome`);
    if (name === 'ScNumberInput' && tab.tag === 'BUTTON') {
      assert.equal(tab.outline, 'solid', 'the stepper button keeps independent keyboard focus');
      await page.keyboard.press('Tab');
      tab = await styles();
      assert.equal(tab.tag, 'INPUT', 'the stepper input is reachable via Tab');
      assert.notDeepEqual(tab.chrome, idle.chrome, 'the number input has its own visible focus');
    }
    if (tab.own === 'component' && name !== 'ScCheckbox' && !name.startsWith('ScRadio') && !name.startsWith('native-')) {
      assert.equal(tab.outline, 'none', `${name}: inner TDesign input must have no second outline`);
    }
    await page.mouse.click(2, 2);
    const clickable = host.locator('input:not([type="hidden"]):visible, textarea:visible, select:visible, button:visible, [tabindex="0"]:visible').first();
    if (name === 'ScFileField' || name === 'ScUpload') {
      const chooser = page.waitForEvent('filechooser', { timeout: 3000 }).catch(() => null);
      await clickable.click();
      assert.ok(await chooser, `${name}: pointer opens the file chooser`);
    } else {
      await clickable.click();
      assert.ok((await styles()).inside, `${name}: pointer leaves focus inside the control`);
    }
    const popup = popupCases.get(name);
    if (name === 'ScAutoComplete') await clickable.fill('示');
    if (popup) {
      await popup.waitFor({ timeout: 3000 });
      await page.mouse.click(2, 2);
      await popup.waitFor({ state: 'hidden', timeout: 3000 });
    }
    passed.push(name);
    console.log('focus', name);
  }
  console.log(JSON.stringify({ keyboardCases, controls: passed, pointer: true, keyboard: true, openClose: [...popupCases.keys()] }));
} finally {
  await browser.close();
  await server.close();
}
