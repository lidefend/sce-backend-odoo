// Render the real SFC with a Vue host renderer; click its actual button handler.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const vue = require('../../frontend/apps/web/node_modules/vue');
const compiler = require('../../frontend/apps/web/node_modules/vue/compiler-sfc');
const ts = require('../../frontend/apps/web/node_modules/typescript');
const contract = JSON.parse(fs.readFileSync(0, 'utf8'));
let declaration = contract;
const navigations = [];
const mocks = {
 'vue': vue,
 'vue-router': { useRoute:()=>({}), useRouter:()=>({push:async path=>navigations.push(path)}) },
 '../stores/session': {useSessionStore:()=>({get errorStateContract(){return declaration;}})},
 '../config/debug': {isHudEnabled:()=>false},
 '../composables/useSuggestedAction': {useSuggestedAction:()=>({canRun:vue.ref(false),label:vue.ref(''),run:()=>false})},
 './design-system/ScButton.vue': {default:vue.defineComponent({setup:(_,ctx)=>()=>vue.h('button',ctx.attrs,ctx.slots.default?.())})},
};
function evaluate(source) {
 const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const module={exports:{}};
 vm.runInNewContext('(function(require,module,exports){'+code+'\n})',{})(name=>{
   if(mocks[name])return mocks[name];
   const path=name.endsWith('contractGap')?'frontend/apps/web/src/app/contract/contractGap.ts':'frontend/apps/web/src/app/productErrorState.ts';
   return evaluate(fs.readFileSync(path,'utf8'));
 },module,module.exports);
 return module.exports;
}
const {descriptor}=compiler.parse(fs.readFileSync('frontend/apps/web/src/components/StatusPanel.vue','utf8'));
const component=evaluate(compiler.compileScript(descriptor,{id:'test-status-panel',inlineTemplate:true}).content).default;
const node=(type,text='')=>({type,text,props:{},children:[],parent:null});
const renderer=vue.createRenderer({
 createElement:type=>node(type),createText:text=>node('#text',text),createComment:text=>node('#comment',text),
 setText:(el,text)=>el.text=text,setElementText:(el,text)=>el.text=text,
 patchProp:(el,key,old,value)=>el.props[key]=value,
 insert:(el,parent)=>{el.parent=parent;parent.children.push(el);},
 remove:el=>{if(el.parent)el.parent.children=el.parent.children.filter(x=>x!==el);},
 parentNode:el=>el.parent,nextSibling:()=>null,
});
const flatten=root=>[root,...root.children.flatMap(flatten)];
const text=root=>root.text+root.children.map(text).join('');
function mount(props){const root=node('root');const app=renderer.createApp(component,{title:'',variant:'error',...props});app.mount(root);return {root,app};}
(async()=>{
 declaration=structuredClone(contract);
 const missing=declaration.states.find(row=>row.statuses.includes(404));
 missing.title='Declared title';missing.action.label='Declared action';missing.action.path='/my-work';
 let mounted=mount({errorCode:404});
 assert.ok(text(mounted.root).includes('Declared title'));
 let button=flatten(mounted.root).find(el=>el.type==='button');
 assert.equal(text(button),'Declared action');await button.props.onClick();
 assert.deepEqual(navigations,['/my-work']);mounted.app.unmount();
 let retries=0;mounted=mount({errorCode:409,onRetry:async()=>{retries++;}});
 button=flatten(mounted.root).find(el=>el.type==='button');await button.props.onClick();assert.equal(retries,1);mounted.app.unmount();
 mounted=mount({errorCode:409});assert.ok(text(mounted.root).includes('error_states.action.retry.executor'));
 assert.equal(flatten(mounted.root).filter(el=>el.type==='button').length,0);mounted.app.unmount();
 mounted=mount({errorCode:422,contractDefect:{kind:'contract_defect',
   failureClass:'contract_missing',
   missing:'scene_ready_contract.scene_internal_actions.enterprise.setup:test.action',
   requiredDeclarationLayer:'P0:smart_core:system_init_scene_runtime_surface_builder'}});
 const explicitGap=flatten(mounted.root).find(el=>el.props?.['data-contract-gap']);
 assert.equal(explicitGap.props['data-contract-gap'],'scene_ready_contract.scene_internal_actions.enterprise.setup:test.action');
 assert.equal(explicitGap.props['data-contract-gap-layer'],'P0:smart_core:system_init_scene_runtime_surface_builder');
 assert.ok(text(mounted.root).includes('业务契约声明缺失'));
 assert.ok(text(mounted.root).includes('contract_missing'));
 assert.ok(text(mounted.root).includes('P0:smart_core:system_init_scene_runtime_surface_builder'));
 assert.equal(flatten(mounted.root).filter(el=>el.type==='button').length,0);mounted.app.unmount();
 mounted=mount({errorCode:422,contractDefect:{kind:'contract_defect',
   failureClass:'consumer_error',
   missing:'beforeUnmount hook: Cannot read properties of undefined',
   requiredDeclarationLayer:'P0:frontend:ContractFormPage consumer',
   consumerContext:{errorName:'TypeError',stage:'beforeUnmount hook',
     componentTrace:['ScDialog','ContractFormPage'],stack:''}}});
 const consumerGap=flatten(mounted.root).find(el=>el.props?.['data-contract-gap']);
 assert.equal(consumerGap.props['data-consumer-error-name'],'TypeError');
 assert.equal(consumerGap.props['data-consumer-error-stage'],'beforeUnmount hook');
 assert.equal(consumerGap.props['data-consumer-component-trace'],'ScDialog > ContractFormPage');
 assert.ok(text(mounted.root).includes('前端实现异常已停机'));
 assert.ok(text(mounted.root).includes('错误类型：TypeError'));
 assert.ok(!text(mounted.root).includes('错误类型：ContractGapError'));
 assert.ok(text(mounted.root).includes('失败阶段：beforeUnmount hook'));
 assert.ok(text(mounted.root).includes('组件链：ScDialog > ContractFormPage'));
 assert.ok(text(mounted.root).includes('失败位置：beforeUnmount hook'));
 assert.equal(flatten(mounted.root).filter(el=>el.type==='button').length,0);mounted.app.unmount();
 declaration=null;mounted=mount({errorCode:404});assert.ok(text(mounted.root).includes('ContractGapError'));mounted.app.unmount();
 declaration=contract;mounted=mount({errorCode:422});assert.equal(flatten(mounted.root).filter(el=>el.type==='button').length,0);mounted.app.unmount();

 // The Scene bootstrap owns failures before either form or collection mounts.
 const route = {name:'page', params:{sceneKey:'payments.request'}, query:{}};
 const sceneKey = route.params.sceneKey;
 let sceneReads = 0;
 const SceneSurface = vue.defineComponent({setup:()=>()=>vue.h('main', {'data-paid-scene':'ready'})});
 class FixtureApiError extends Error {
   constructor() {
     super('Failed to fetch');
     this.status = 0;
     this.reasonCode = 'NETWORK_ERROR';
     this.traceId = 'fixture-network-trace';
   }
 }
 Object.assign(mocks, {
   'vue-router': {useRoute:()=>route, useRouter:()=>({push:async path=>navigations.push(path)})},
   '../stores/session': {useSessionStore:()=>({isReady:true, get errorStateContract(){return declaration;}})},
   '../app/activityPageCacheIdentity': {resolveActivityRouteKey:()=>sceneKey},
   '../app/contextEpoch': {
     currentContextEpoch:()=>0, isCurrentContextEpoch:()=>true, onContextEpochChange:()=>()=>{},
   },
   '../app/routeContextNavigation': {routeContextNavigationPending:vue.ref(false)},
   '../components/product-record/ProductFormLoadingSkeleton.vue': {default:SceneSurface},
   '../components/StatusPanel.vue': {default:component},
   '../api/client': {ApiError:FixtureApiError},
   '../app/contracts/v2/client': {loadSceneContractV2:async()=>{
     if (++sceneReads === 1) throw new FixtureApiError();
     return {snapshot:{}, store:{}, traceId:'fixture-loaded'};
   }},
   '../app/contracts/v2/pageNavigationRead': {sceneNavigationOptions:()=>({recordId:45}), takeSceneNavigationRead:()=>null},
   '../app/contracts/v2/pageRenderers': {pageRendererLoaders:{collection:async()=>SceneSurface, form:async()=>SceneSurface}},
   './contractForm/prepareSceneCreateDefaults': {prepareSceneCreateDefaults:()=>{}},
   '../app/contracts/v2/pageEntry': {
     providePageContractBootstrap:()=>{}, resolveScenePageKey:value=>value,
     resolveScenePageView:()=>({viewType:'form', renderKind:'form'}),
     sceneContractActionIdentity:()=>({actionId:17, menuId:18, model:'payment.request'}),
   },
 });
 const sceneSfc=compiler.parse(fs.readFileSync('frontend/apps/web/src/pages/ContractPageRoute.vue','utf8')).descriptor;
 const ScenePage=evaluate(compiler.compileScript(sceneSfc,{id:'test-scene-page',inlineTemplate:true}).content).default;
 const sceneRoot=node('root');
 const sceneApp=renderer.createApp(ScenePage);
 const settled=async()=>{await new Promise(resolve=>setImmediate(resolve));await vue.nextTick();};
 sceneApp.mount(sceneRoot);
 await settled();
 const network=declaration.states.find(row=>row.statuses.includes(0));
 const sceneError=flatten(sceneRoot).find(el=>el.props?.['data-error-kind']===network.kind);
 assert.ok(sceneError);
 assert.ok(text(sceneError).includes(network.title));
 assert.ok(text(sceneError).includes(network.message));
 assert.ok(!text(sceneError).includes('Failed to fetch'));
 button=flatten(sceneError).find(el=>el.props?.['data-recovery-action']===network.action.kind);
 assert.equal(text(button),network.action.label);
 await button.props.onClick();
 await settled();
 assert.equal(sceneReads,2);
 assert.ok(flatten(sceneRoot).some(el=>el.props?.['data-paid-scene']==='ready'));
 sceneApp.unmount();
 console.log('Scene bootstrap uses declared network surface and retries the same Scene PASS');
 console.log('real StatusPanel render/click/contract-gap PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
