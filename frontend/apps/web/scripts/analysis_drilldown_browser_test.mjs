import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { launchChromium } from '../../../../scripts/verify/playwright_runtime.mjs';

// Bind the real analysis components to isolated aggregate responses, with no tenant.
const entry = '/__analysis_drilldown.js';
const server = await createServer({
  root: new URL('..', import.meta.url).pathname, logLevel: 'error',
  server: { host: '127.0.0.1', port: 0, hmr: false },
  plugins: [{
    name: 'analysis-drilldown-fixture',
    configureServer(vite) {
      vite.middlewares.use('/__analysis.html', (_, res) => {
        res.setHeader('content-type', 'text/html; charset=utf-8');
        res.end('<!doctype html><div id="app"></div><script type="module" src="' + entry + '"></script>');
      });
    },
    resolveId(id) { if (id === entry) return '\0analysis-fixture'; },
    load(id) {
      if (id !== '\0analysis-fixture') return;
      return `
        import { createApp, h, ref } from 'vue';
        import AnalysisPage from '/src/pages/AnalysisPage.vue';
        import { resolveAnalysisSurfaceModel } from '/src/app/contracts/actionViewAnalysisContract.ts';
        import '/src/styles/design-system.css';
        const mode = ref('pivot');
        const detail = ref(null);
        const events = [];
        window.events = events;
        const revision = 'a'.repeat(64);
        const dimensions = [{name:'project_id',label:'项目',fieldType:'many2one'}];
        const measures = [{name:'amount',label:'金额',fieldType:'monetary'}];
        function build(view, disableLinking) {
          const pivot = view === 'pivot';
          const profile = {
            dimensions, measures, queryRevision: revision, typeDefault:'bar',
            defaults: {rowGroupBy:['project_id'], columnGroupBy:[], groupBy:['project_id'],
              measures:['amount'], disableLinking, cumulated:false, stacked:false},
            sourceAuthority:{kind:'native_'+view+'_view_projection',
              authorities:['ir.ui.view','ir.model.fields','ir.actions.act_window'],
              projection_only:true,no_business_fact_authority:true,
              runtime_carrier:'ui.contract.v2.layoutContract.'+view+'Profile'},
          };
          const contract = {pageInfo:{viewType:view,contractVersion:'2.7.0',pageId:'report',clientType:'web_pc'},
            layoutContract:{[view+'Profile']:profile,containerTree:[]},actionContract:{actionRuleList:[]}};
          const request = {view_type:view,scene_key:'entry.test',query_revision:revision,context:{},
            dimensions:['project_id'], measures:['amount'],
            ...(pivot ? {pivot_axes:{row:['project_id'],column:[]}} : {})};
          return resolveAnalysisSurfaceModel(contract,request,{
            scope:'filtered_dataset',dimensions,measures,nextOffset:null,
            groups:[{key:view+'-a',values:[[7,'项目甲']],measures:{amount:51},
              ...(pivot ? {axisKeys:{row:'a',column:'all'}} : {})}],
            totals:{measures:{amount:51},recordCount:1},
            ...(pivot ? {pivotMargins:{row:[{key:'a',measures:{amount:51}}],column:[{key:'all',measures:{amount:51}}]}} : {}),
          });
        }
        const models = {pivot:build('pivot',false),graph:build('graph',false),
          lockedPivot:build('pivot',true), lockedGraph:build('graph',true)};
        window.select = key => { detail.value=null; mode.value=key; };
        const labels = new Proxy({close:'关闭',record:'记录',intervalLabels:{}},{get:(t,k)=>t[k]??String(k)});
        createApp({render() {
          const model = models[mode.value];
          return h(AnalysisPage,{model,viewType:model.viewType,labels,title:'账表',
            expandedDateFilter:'',searchPanelOpen:false,error:'',offset:0,previousOffset:0,drilling:false,
            drilldown:detail.value,drilldownError:'',recordEntryAvailable:true,branches:[],
            pivotLimits:{row:1,column:1},pivotCustomized:false,exporting:false,exportError:'',
            onDrilldown:key=>{events.push(key);detail.value={recordCount:1,recordIds:[87],recordLabels:{87:"一季度销项税申报"},previousOffset:null,nextOffset:null};},
            onCloseDrilldown:()=>{detail.value=null;},onOpenRecord:id=>events.push(id)});
        }}).mount('#app');
      `;
    },
  }],
});
let browser;
try {
  await server.listen();
  browser = await launchChromium({ headless: true });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', err => { errors.push(err.message); console.error(err.message); });
  page.setDefaultTimeout(12000);
  await page.goto(server.resolvedUrls.local[0] + '__analysis.html');
  const cell = page.locator('tbody td button').filter({hasText:'51'});
  const canvas = page.locator('[data-chart-canvas] canvas').first();
  const panel = page.locator('[data-analysis-drilldown]');
  async function clickBar() {
    await canvas.waitFor();
    await page.waitForFunction(() => {
      const node = document.querySelector('[data-chart-canvas] canvas');
      return node && node.width > 0 && node.height > 0;
    });
    const box = await canvas.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  }
  for (const view of ['pivot', 'graph']) {
    await page.evaluate(key => window.select(key), view);
    if (view === 'pivot') await cell.click();
    else { await cell.waitFor({state:'hidden'}); await clickBar(); }
    await panel.waitFor();
    assert.equal(await panel.evaluate(el => el === document.activeElement), true);
    assert.doesNotMatch(await panel.innerText(), /87/);
    await panel.getByRole('button', {name:'一季度销项税申报',exact:true}).click();
    assert.deepEqual(await page.evaluate(() => window.events.slice(-2)), [view+'-a',87]);
    if (view === 'pivot') await page.keyboard.press('Escape');
    else await panel.getByText('关闭').click();
    await panel.waitFor({state:'hidden'});
    if (view === 'pivot') assert.ok(await cell.evaluate(el => el === document.activeElement));
    console.log('[analysis] PASS', view, 'render, drilldown, record and close');
  }
  await page.evaluate(() => window.select('lockedPivot'));
  await page.locator('tbody td').filter({hasText:'51'}).first().waitFor();
  assert.equal(await cell.count(),0);
  await page.evaluate(() => window.select('lockedGraph'));
  await clickBar();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.equal(await panel.count(),0);
  assert.deepEqual(await page.evaluate(() => window.events), ['pivot-a',87,'graph-a',87]);
  assert.deepEqual(errors,[]);
  console.log('[analysis] PASS disabled drilldown for both modes');
} finally {
  await browser?.close();
  await server.close();
}
