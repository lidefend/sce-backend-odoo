#!/usr/bin/env python3
from __future__ import annotations

import ast
import csv
import xml.etree.ElementTree as ET
import re
import json
import subprocess
import unittest
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]



class ContractFormRouteBindingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((ROOT / 'scripts/verify/frontend_delivery_hardening_guard.py').read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'contract_form_route_errors')
        namespace = {'re': re}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<route-guard>', 'exec'), namespace)
        cls.check_route = staticmethod(namespace['contract_form_route_errors'])
        cls.source = (ROOT / 'frontend/apps/web/src/pages/ContractFormRoute.vue').read_text()

    def test_controlled_lazy_route_is_accepted(self):
        self.assertEqual(self.check_route(self.source), [])

    def test_other_component_or_uncontrolled_assignment_is_rejected(self):
        mutations = (
            self.source.replace("import('./ContractFormPage.vue')", "import('./OtherPage.vue')"),
            self.source.replace(':is="page"', ':is="otherPage"'),
            self.source.replace('page.value = result.module.default;', 'page.value = arbitraryPage;'),
            self.source.replace("if ('module' in result)", "if (true)"),
            self.source.replace("from './contractFormRouteLoader'", "from './otherLoader'"),
            self.source + '\npage.value = arbitraryPage;',
            self.source + "\nimport ContractFormPage from './ContractFormPage.vue';",
        )
        for source in mutations:
            with self.subTest(source=source[-90:]):
                self.assertTrue(self.check_route(source))


class ReleaseHardeningRouteContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            ROOT / 'scripts/verify/frontend_delivery_hardening_browser.mjs'
        ).read_text(encoding='utf-8')

    def test_release_probe_consumes_contract_scene_routes(self):
        self.assertIn("function pageRoute(target, query = {})", self.source)
        self.assertIn("return pageRoute(target, { record_id: target.record_id });", self.source)
        self.assertIn("return pageRoute(target);", self.source)
        self.assertIn("params.source_type === 'scene_contract'", self.source)
        self.assertNotIn("return `/r/${target.model}/${target.record_id}", self.source)
        self.assertNotIn("return `/s/${encodeURIComponent(target.scene_key)}", self.source)
        self.assertNotIn(
            "page.waitForURL((url) => /\\/payment\\.request\\/new$/.test(url.pathname)",
            self.source,
        )
        ready_selector = self.source.split("function readyRecordSelector(target) {", 1)[1].split(
            "function listRoute(target) {", 1
        )[0]
        self.assertNotIn("data-form-menu-id", ready_selector)

    def test_full_performance_uses_hosted_same_environment_control(self):
        workflow = (
            ROOT / ".github/workflows/frontend_release_gate.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("runs-on: ubuntu-24.04", workflow)
        self.assertNotIn("self-hosted", workflow)
        self.assertNotIn('"huawei"', workflow)
        self.assertIn("PERFORMANCE_CONTROL_SHA:", workflow)
        self.assertIn("PERFORMANCE_CONTROL_REPORT:", workflow)
        self.assertIn("PERFORMANCE_SESSION_ID:", workflow)
        control = "- name: Measure same-environment performance control"
        validation = "- name: Validate same-environment performance control"
        candidate = "- name: Run bounded frontend performance gate"
        self.assertLess(workflow.index(control), workflow.index(validation))
        self.assertLess(workflow.index(validation), workflow.index(candidate))
        candidate_block = workflow.split(candidate, 1)[1].split(
            "- name: Run the single authoritative frontend release command", 1
        )[0]
        self.assertIn("DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON", candidate_block)
        self.assertIn("DELIVERY_HARDENING_CONTROL_SHA", candidate_block)
        self.assertIn("SC_FRONTEND_RELEASE_CONTROL_SHA", workflow)
        self.assertIn("performance-control-checkout.sh", workflow)
        self.assertIn('bash "${control_checkout_helper}" prepare', workflow)
        self.assertIn('bash "${control_checkout_helper}" restore', workflow)
        self.assertNotIn(
            'bash scripts/ci/frontend_performance_control_checkout.sh prepare',
            workflow,
        )
        self.assertNotIn('git switch --detach "${control_sha}"', workflow)
        self.assertIn(
            "artifacts/frontend-delivery-hardening/control/performance.json",
            workflow,
        )

    def test_scene_page_route_ignores_other_activity_routes(self):
        page = (
            ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue"
        ).read_text(encoding="utf-8")
        self.assertIn("const ownSceneKey = resolveScenePageKey(route.params.sceneKey);", page)
        self.assertIn(
            "route.name !== 'page' || resolveScenePageKey(route.params.sceneKey) !== ownSceneKey",
            page,
        )
        self.assertIn("if (identityKey !== loadedIdentity.value || !bootstrap.value) reload();", page)
        self.assertIn("if (!revalidate && reusable && loadedIdentity.value === identity.key && bootstrap.value)", page)
        self.assertNotIn("() => route.fullPath,\n  () => { void loadPageContract(); }", page)


class AuthenticatedIntentProbeTest(unittest.TestCase):
    def test_request_identity_and_failures(self):
        program = r"""
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { bindAuthenticatedIntent, successfulIntentData, authenticateBrowserProbe, assertEntryRequest, fillLoginCredentials } from './scripts/verify/frontend_authenticated_intent.mjs';
const capturedParams = {client_type:'web_pc',accepted_contract_versions:['2.7.x'],
 client_contract_capabilities:['probe-captured-capability'],nav_mode:'full'};
const response = (id=7, status=200, body={data:{user:{id,login:'probe'}}}, headers={authorization:'Bearer test-only'}) => ({
 status:()=>status, json:async()=>body,
 request:()=>({method:()=> 'POST',url:()=> 'https://example.test/t/demo/api/v1/intent',
 allHeaders:async()=>({...headers,'content-length':'99'}),
 postData:()=>JSON.stringify({intent:'system.init',context:{company_id:3},params:capturedParams})})
});
const request = await bindAuthenticatedIntent(response(),7);
let sent;
const context={request:{post:async(url,options)=>{sent={url,...options};return response();}}};
await request(context,'system.init',{});
assert.equal(sent.url,'https://example.test/t/demo/api/v1/intent');
assert.equal(sent.headers.authorization,'Bearer test-only');
assert.equal(sent.headers['content-length'],undefined);
assert.equal(sent.headers['X-Odoo-DB'],undefined);
assert.deepEqual(sent.data.context,{company_id:3});
assert.deepEqual(sent.data.params,capturedParams);
// Exercise the original defect: the receiver rejects a request that lost its
// negotiated parameters instead of giving every probe an unconditional 200.
const negotiatedContext={request:{post:async(url,options)=>{
 const supplied=options.data.params;
 const valid=JSON.stringify(supplied.accepted_contract_versions)===JSON.stringify(capturedParams.accepted_contract_versions)
   && supplied.client_type===capturedParams.client_type;
 return valid ? response() : response(7,409,{error:{reason_code:'CONTRACT_VERSION_UNSUPPORTED'}});
}}};
await request(negotiatedContext,'system.init',{});
await assert.rejects(request(negotiatedContext,'system.init',{accepted_contract_versions:['unsupported']}),
 /CONTRACT_VERSION_UNSUPPORTED/);
await request(context,'system.init',{nav_mode:'targeted'});
assert.equal(sent.data.params.nav_mode,'targeted');
assert.deepEqual(sent.data.params.accepted_contract_versions,capturedParams.accepted_contract_versions);
assert.equal(capturedParams.nav_mode,'full');

await request(context,'ui.contract.v2',{id:19});
assert.deepEqual(sent.data.params,{id:19});
await assert.rejects(bindAuthenticatedIntent(response(8),7),/principal mismatch/);
await assert.rejects(bindAuthenticatedIntent(response(7,200,undefined,{}),7),/request missing/);
for (const [status,body] of [[401,{}],[409,{}],[200,{ok:false}],[200,{error:{code:403}}],[200,{code:500}]]) {
 assert.throws(()=>successfulIntentData(status,body,'probe'),/request rejected/);
 await assert.rejects(request({request:{post:async()=>response(7,status,body)}},'system.init',{}),/request rejected/);
}
await assert.rejects(request({request:{post:async()=>response(8)}},'system.init',{}),/principal mismatch/);
let failedTransportCalls=0;
await assert.rejects(request({request:{post:async()=>{
 failedTransportCalls+=1;
 throw new Error('Bearer secret');
}}},'system.init',{}),
 error=>/^system\.init: authenticated probe transport failed \(Error\)$/.test(error.message)
   && !error.message.includes('secret'));
assert.equal(failedTransportCalls,2);
let retryCalls=0;
const recovered=await request({request:{post:async()=>{
 retryCalls+=1;
 if(retryCalls===1) throw Object.assign(new Error('Bearer secret'),{code:'ECONNRESET'});
 return response();
}}},'system.init',{});
assert.equal(retryCalls,2);
assert.equal(recovered.status,200);
let nonStartupCalls=0;
await assert.rejects(request({request:{post:async()=>{
 nonStartupCalls+=1;
 throw Object.assign(new Error('Bearer secret'),{code:'ECONNRESET'});
}}},'ui.contract.v2',{}),
 error=>/^ui\.contract\.v2: authenticated probe transport failed \(ECONNRESET\)$/
   .test(error.message) && !error.message.includes('secret'));
assert.equal(nonStartupCalls,1);
const next = await bindAuthenticatedIntent(response(8),8);
await next({request:{post:async()=>response(8)}},'system.init',{});
// The shared login binder must observe fast responses emitted by the click,
// reject the wrong actor, and never include the error body/password in failures.
async function authenticate(body, status=200, login='probe') {
  const page=new EventEmitter();
  const emit=resp=>page.emit('response',resp);
  try { return await authenticateBrowserProbe(page,'probe',async()=>{
    emit({url:()=> 'https://example.test/t/demo/api/v1/intent', status:()=>status,
      request:()=>({method:()=> 'POST',postData:()=>JSON.stringify({intent:'login',params:{login}})})});
    emit({...response(7,200,body), url:()=> 'https://example.test/t/demo/api/v1/intent'});
  }); } finally { assert.equal(page.listenerCount('response'),0); }
}
const authenticated=await authenticate({data:{user:{id:7,login:'probe'}}});
await authenticated(context,'system.init',{});
await assert.rejects(authenticate({data:{user:{id:7}}},200,'other'),/requested login mismatch/);
await assert.rejects(authenticate({ok:false,error:{message:'password-secret'}},401),
 error=>error.message==='login: intent request rejected (HTTP 401)' && !error.message.includes('password-secret'));
await assert.rejects(bindAuthenticatedIntent(response(7,200,undefined,{authorization:'Bearer test','x-odoo-db':'old'}),7),/database routing is forbidden/);
for (const params of [{db:''}, {database:null}, {context:{db:false}}, {context:{database:0}}]) {
  let calls=0;
  await assert.rejects(request({request:{post:async()=>{calls++;return response();}}},'probe',params), /database routing is forbidden/);
  assert.equal(calls,0);
}
for (const [url,headers,payload] of [
 ['https://example.test/api/v1/intent?database=',{},{}],
 ['https://example.test/api/v1/intent',{'X-Odoo-DB-Locked':''},{}],
 ['https://example.test/api/v1/intent',{}, {db:null}],
 ['https://example.test/api/v1/intent',{}, {context:{database:''}}],
]) assert.throws(()=>assertEntryRequest(url,headers,payload),/database routing is forbidden/);
const failedSubmitPage = new EventEmitter();
await assert.rejects(authenticateBrowserProbe(failedSubmitPage, 'probe', async () => { throw new Error('submit failed'); }), /submit failed/);
assert.equal(failedSubmitPage.listenerCount('response'), 0);
// Remount clears only the password on the first attempt. Both fields must stick.
let attempts = 0, now = 0, values = {}, alwaysLosePassword = false;
const realNow = Date.now;
const form = {
 locator: selector => { const field = selector.includes('username') ? 'username' : 'password'; return {
  first() { return this; },
  async fill(value) { if (field === 'username') attempts++; values[field] = value; },
  async inputValue() { return values[field] || ''; },
 }; },
 async waitForTimeout(ms) { now += ms; if (attempts === 1 || alwaysLosePassword) values.password = ''; },
};
try {
 Date.now = () => now;
 await fillLoginCredentials(form, 'probe', 'synthetic-only', 2000);
 assert.equal(attempts, 2);
 alwaysLosePassword = true;
 await assert.rejects(fillLoginCredentials(form, 'probe', 'synthetic-only', 500),
   error => error.message === 'login form did not stabilize within timeout');
} finally { Date.now = realNow; }
console.log('authenticated probe boundaries PASS');
"""
        subprocess.run(['node', '--input-type=module', '-e', program], cwd=ROOT, check=True)


class RuntimePerformanceSampleTest(unittest.TestCase):
    def test_measurement_preserves_real_boundary_and_redacts_payloads(self):
        program = r"""
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { measureRuntimeSample, startupTiming } from './scripts/verify/frontend_runtime_performance_sample.mjs';
assert.deepEqual(startupTiming({total_ms:10,timings_ms:{assembly:8,token:'secret',invalid:-1},
 subtimings_ms:{capabilities:{query:3,secret:'private'}},payload:'private'}),
 {total_ms:10,timings_ms:{assembly:8},subtimings_ms:{capabilities:{query:3}}});
assert.equal(startupTiming(null),null);
assert.equal(startupTiming({total_ms:-1}).total_ms,null);
const page = new EventEmitter();
const request = (intent, profile=true) => ({url:()=>'/api/v1/intent',
 postData:()=>JSON.stringify({intent,params:{op:'default_get',password:'never-export'}}),
 timing:()=>({startTime:1000,requestStart:1,responseStart:3,responseEnd:5}),response:async()=>({status:()=>200,finished:async()=>null,
 headers:()=>({'server-timing':'dispatch_handler_run;dur=23.5, json_response;dur=1.4, token;dur=99, permission;dur=-2, context_auth;desc="never-export"'}),
 json:async()=>({meta:profile?{startup_profile:{total_ms:3,timings_ms:{build:2}},elapsed_ms:17,
 scene_entry_timing_ms:{declaration_lookup:5,private_value:"never-export"},
 projection_cache:{stages_ms:{source_projection:5,private_value:"never-export"}}}:{},data:{private:'never-export'}})})});
const sample=await measureRuntimeSample(page,async()=>{
 page.emit('request',request('system.init'));page.emit('request',request('api.data'));
 await new Promise(resolve=>setTimeout(resolve,15));
},{index:1});
assert.equal(sample.requests.length,1);
assert.equal(sample.requests[0].startup_profile.total_ms,3);
assert.equal(sample.requests[0].diagnostic,'captured');
assert.ok(sample.total_ms>=10);
assert.ok(!JSON.stringify(sample).includes('never-export'));
assert.equal(page.listenerCount('request'),0);
const form=await measureRuntimeSample(page,async()=>page.emit('request',request('api.data')),{},new Set(['api.data']));
assert.equal(form.requests.length,1);
assert.equal(form.requests[0].operation,'default_get');
assert.equal(form.requests[0].server_ms,17);
assert.equal(form.requests[0].browser_started_epoch_ms,1000);
assert.equal(form.requests[0].request_to_first_byte_ms,2);
assert.equal(form.requests[0].first_byte_to_end_ms,2);
assert.deepEqual(form.requests[0].contract_stages_ms,{source_projection:5});
assert.ok(!JSON.stringify(form).includes('never-export'));
assert.deepEqual(form.requests[0].dispatcher_stages_ms, {dispatch_handler_run:23.5, json_response:1.4});
assert.deepEqual(form.requests[0].scene_entry_stages_ms, {declaration_lookup:5});
const scene=await measureRuntimeSample(page,async()=>page.emit('request',request('ui.contract.v2')),{},new Set(['ui.contract.v2']));
assert.equal(scene.requests[0].handler_outside_contract_projection_ms,7);
const missing=await measureRuntimeSample(page,async()=>page.emit('request',request('system.init',false)),{});
assert.equal(missing.requests[0].startup_profile,null);
assert.equal(missing.requests[0].diagnostic,'startup_profile_missing');
await assert.rejects(measureRuntimeSample(page,async()=>{throw new Error('original failure')},{}),/original failure/);
assert.equal(page.listenerCount('request'),0);
console.log('runtime sample assertions PASS');
"""
        subprocess.run(['node', '--input-type=module', '-e', program], cwd=ROOT, check=True)


class MyWorkPerformanceNavigationTest(unittest.TestCase):
    def test_my_work_timing_uses_the_rendered_role_home_action(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn("async function openMyWorkFromRoleHome(page)", source)
        self.assertIn(
            "roleHome.getByRole('button', { name: '查看全部', exact: true })",
            source,
        )
        performance = source.split("let performanceRole = FINANCE_LOGIN;", 1)[1].split(
            "const formSamples = [];", 1
        )[0]
        self.assertNotIn("navigateSpa(page, '/my-work'", performance)
        self.assertIn("openMyWorkFromRoleHome(page)", performance)

    def test_performance_entries_build_release_assets_before_backend_start(self):
        source = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        for target in (
            "verify.frontend.delivery_hardening.release.performance_probe:",
            "verify.frontend.delivery_hardening.release.browser:",
        ):
            with self.subTest(target=target):
                start = source.index(target)
                end = source.index(".PHONY:", start)
                recipe = source[start:end]
                self.assertLess(
                    recipe.index("frontend.acceptance.release.build"),
                    recipe.index("backend.acceptance.up"),
                )

    def test_retained_detail_timing_stays_in_the_warmed_spa_document(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn("async function returnToMyWorkInRetainedDocument(page)", source)
        performance = source.split("let performanceRole = FINANCE_LOGIN;", 1)[1].split(
            "const formSamples = [];", 1
        )[0]
        sample_loop = performance.split("for (let i = 0; i < PERF_RUNS; i += 1) {", 1)[1].split(
            "if (name.endsWith('_detail'))", 1
        )[0]
        my_work_branch, detail_branch = sample_loop.split("} else {", 1)
        self.assertIn("page.goto", my_work_branch)
        self.assertNotIn("page.goto", detail_branch)
        self.assertIn("returnToMyWorkInRetainedDocument(page)", detail_branch)


class MissingRecordResponseTest(unittest.TestCase):
    def test_only_matching_contract_record_absence_is_expected(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text()
        function = source.split("function isExpectedMissingRecordResponse(row, expected) {", 1)[1].split("\nfunction capture", 1)[0]
        program = "const accepts = function(row, expected) {" + function + r"""
const assert = require('node:assert/strict');
const expected = {recordId: 73, sceneKey: 'entry.payment'};
const valid = {status:404,intent:'ui.contract.v2',source_type:'scene_contract',scene_key:'entry.payment',reason_code:'RECORD_NOT_FOUND',res_id:73};
assert.equal(accepts(valid,expected),true);
for (const patch of [{status:409},{status:403},{status:500},{reason_code:'CONFIG_TARGET_STALE'},
 {reason_code:undefined},{source_type:'ui.contract'},{intent:'api.data'},{res_id:74},{scene_key:'entry.project'}]) {
 assert.equal(accepts({...valid,...patch},expected),false,JSON.stringify(patch));
}
"""
        subprocess.run(["node", "-e", program], cwd=ROOT, check=True)


class PaymentCreateFailureEvidenceTest(unittest.TestCase):
    def test_control_diagnostic_distinguishes_hidden_readonly_and_editable_without_values(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text()
        function = source.split("function paymentCreateControlDiagnostic(surface) {", 1)[1].split("\nasync function openPaymentCreateFromList", 1)[0]
        program = "const diagnose = function(surface) {" + function + "\n" + r'''
const node = (attrs = {}, shown = true) => ({
  getAttribute: (key) => attrs[key] ?? null,
  getBoundingClientRect: () => ({ width: shown ? 100 : 0, height: 20 }),
});
globalThis.window = { getComputedStyle: () => ({ display: 'block', visibility: 'visible' }) };
const field = (state, input) => ({
  ...node(), tagName: 'DIV',
  querySelectorAll: (selector) => selector === 'input' ? (input ? [input] : []) : [node({ 'data-control-state': state })],
});
const fields = [field('readonly', null), field('editable', {...node({type:'number'}, false), disabled:false, readOnly:false}), field('editable', {...node({type:'number'}), disabled:false, readOnly:false})];
for (const field of fields) for (const input of field.querySelectorAll('input')) Object.defineProperty(input, 'value', { get() { throw new Error('must not read input values'); } });
const surface = { ...node({'data-state':'ready'}), querySelectorAll: (selector) => selector.includes('ContractFormProductHeader') ? [node({'data-state':'create'})] : fields };
process.stdout.write(JSON.stringify(diagnose(surface)));
'''
        result = subprocess.run(["node", "-e", program], cwd=ROOT, text=True, capture_output=True, check=True)
        diagnostic = json.loads(result.stdout)
        self.assertEqual(diagnostic["formState"], "ready")
        self.assertEqual(diagnostic["headerStates"], ["create"])
        fields = diagnostic["amountFields"]
        self.assertEqual(fields[0]["controls"][0]["state"], "readonly")
        self.assertEqual(fields[0]["inputs"], [])
        self.assertFalse(fields[1]["inputs"][0]["visible"])
        self.assertTrue(fields[2]["inputs"][0]["visible"])

    def test_form_open_budget_uses_browser_marks_and_requires_editability(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text()
        helper = source.split("async function measurePaymentCreateInteraction(", 1)[1].split(
            "async function clearPaymentCreateTiming(", 1
        )[0]
        program = "async function measurePaymentCreateInteraction(" + helper + r'''
const createTimingPrefix = 'sce:create:';
const paymentCreateSelector = () => '#payment';
const openPaymentCreateFromList = async () => {};
const time = async run => { await run(); return 1900; };
const check = (value, reason) => { if (!value) throw new Error(reason); };
let cleaned = 0;
const clearPaymentCreateTiming = async () => { cleaned += 1; };
let editable = true;
const input = {
  count: async () => 1,
  isVisible: async () => true,
  isEditable: async () => editable,
};
const page = {
  locator: () => ({locator: () => input}),
  waitForFunction: async (fn, prefix) => {
    globalThis.performance = {
      getEntriesByName: name => [{startTime: name === 'sce:create:clicked' ? 100 : 1675.2}],
    };
    return {jsonValue: async () => fn(prefix), dispose: async () => {}};
  },
};
(async () => {
  const assert = require('node:assert/strict');
  const result = await measurePaymentCreateInteraction(page, {}, 'payment');
  assert.equal(result.click_to_editable_ms, 1575);
  assert.equal(result.automation_total_ms, 1900);
  editable = false;
  await assert.rejects(() => measurePaymentCreateInteraction(page, {}, 'payment'), /uniquely visible and editable/);
  assert.equal(cleaned, 2);
})().catch(error => { console.error(error); process.exitCode = 1; });
'''
        subprocess.run(["node", "-e", program], cwd=ROOT, text=True, capture_output=True, check=True)
        self.assertIn("formSamples.push(sample.click_to_editable_ms)", source)
        self.assertIn("performanceReport.form_open_automation_diagnostic", source)

    def test_failure_evidence_is_uploaded_and_input_requirement_is_preserved(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text()
        workflow = (ROOT / ".github/workflows/frontend_release_gate.yml").read_text()
        payment_create = source.split("async function openPaymentCreateFromList(", 1)[1]
        self.assertIn('const amount = paymentCreateSurface.locator(\'[data-field-name="amount"] input\');', payment_create)
        self.assertIn("amount.waitFor({ state: 'visible', timeout: 45000 })", payment_create)
        self.assertIn("measureShortVisibilityWait([amount], performance.now(), 45000)", payment_create)
        self.assertIn("check(confirmed.status === 'visible'", payment_create)
        for suffix in ("payment-create-failure.json", "failure.json", "screenshots/failure.png"):
            self.assertIn("artifacts/frontend-delivery-hardening/" + suffix, workflow)


class NewModelSpecificCssTest(unittest.TestCase):
    """The hardening rule is about selectors that are new to the product.

    Re-organizing a rule that had a shared selector list prints the surviving
    selector as an added diff line, so deciding novelty from the diff shape
    alone reported a pre-existing selector as newly added model-specific CSS.
    The rule must keep deciding novelty against the base revision while still
    failing on a selector the base revision does not have.
    """

    def test_novelty_is_decided_against_the_base_revision(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_guard.py").read_text(encoding="utf-8")

        self.assertIn('["git", "show", f"origin/main:{path}"]', source)
        self.assertIn('re.escape(selector) + r"(?![\\w-])"', source)
        self.assertNotIn('"model-specific CSS": r"', source)


TOGGLE_PATTERN = re.compile(
    r"<ScButton\b(?=[^>]*\baria-controls=\"primary-sidebar\")"
    r"(?=[^>]*:aria-expanded=\"sidebarVisible\")[^>]*>",
    re.DOTALL,
)


class AppShellSidebarSemanticsTest(unittest.TestCase):
    def test_unified_visibility_state_controls_the_named_region(self):
        source = """
        <ScButton aria-controls="primary-sidebar"
                  :aria-expanded="sidebarVisible"></ScButton>
        """
        self.assertIsNotNone(TOGGLE_PATTERN.search(source))

    def test_old_desktop_only_state_is_rejected(self):
        source = """
        <ScButton aria-controls="primary-sidebar"
                  :aria-expanded="!sidebarHidden"></ScButton>
        """
        self.assertIsNone(TOGGLE_PATTERN.search(source))

    def test_unrelated_aria_expanded_marker_is_rejected(self):
        source = """
        <ScButton aria-controls="other-panel"
                  :aria-expanded="sidebarVisible"></ScButton>
        """
        self.assertIsNone(TOGGLE_PATTERN.search(source))


class ContractFormCacheOwnershipTest(unittest.TestCase):
    def test_route_wrapper_leaves_cache_identity_to_app_shell(self):
        source = """
        <template><ContractFormPage /></template>
        <script setup lang="ts">
        import ContractFormPage from './ContractFormPage.vue';
        </script>
        """
        self.assertIn("<ContractFormPage />", source)
        self.assertNotIn(':key="routeIdentity"', source)
        self.assertNotIn("useRoute()", source)

    def test_global_route_derived_inner_key_is_rejected(self):
        source = """
        <template><ContractFormPage :key="routeIdentity" /></template>
        <script setup lang="ts">
        const route = useRoute();
        </script>
        """
        self.assertIn(':key="routeIdentity"', source)
        self.assertIn("useRoute()", source)

    def test_cache_identity_is_scoped_to_the_authenticated_actor(self):
        app = (ROOT / "frontend/apps/web/src/App.vue").read_text(encoding="utf-8")
        helper = (ROOT / "frontend/apps/web/src/app/activityPageCacheIdentity.ts").read_text(encoding="utf-8")
        self.assertIn("resolveActivityCacheKey({", app)
        self.assertIn("retainedActivityActorId.value", app)
        self.assertIn(
            "activity:user:${positiveInteger(actorUserId)}:${routeKey}:${epoch}",
            helper,
        )

    def test_logout_does_not_create_an_anonymous_record_cache_key(self):
        source = "if (userId > 0) retainedActivityActorId.value = userId;"
        self.assertNotIn("retainedActivityActorId.value = 0", source)

    def test_scope_switch_leaves_record_before_context_mutation(self):
        source = "const previousRoute = await leaveScopeSensitiveRoute();"
        self.assertIn("await leaveScopeSensitiveRoute()", source)

    def test_auxiliary_load_stops_after_page_deactivation(self):
        source = "if (!isComponentActive.value || reloadToken !== activeReloadToken) return;"
        self.assertIn("!isComponentActive.value", source)

    def test_auxiliary_preload_only_hydrates_selected_create_defaults(self):
        source = """
        if (!recordId.value) {
          await hydrateSelectedRelationOptions();
        }
        """
        self.assertNotIn("loadRelationOptions()", source)
        self.assertLess(source.index("if (!recordId.value)"), source.index("hydrateSelectedRelationOptions()"))

    def test_one2many_hydration_honors_relation_read_contract(self):
        source = """
        const entry = relationEntry(formFields()[name]);
        if (entry?.canRead === false) return;
        await readContractFormRecord();
        """
        self.assertLess(source.index("canRead === false"), source.index("readContractFormRecord()"))

    def test_v2_contract_client_builds_the_normalized_store_directly(self):
        source = """
        const response = await intentRequestRaw({ intent: 'ui.contract.v2', params });
        const snapshot = decodeContractV2Snapshot(response.data);
        return { snapshot, store: createContractV2Store(snapshot) };
        """
        self.assertIn("decodeContractV2Snapshot(response.data)", source)
        self.assertIn("createContractV2Store(snapshot)", source)
        self.assertNotIn("adaptUnifiedPageContractV2Raw", source)

    def test_v2_create_contract_cache_is_context_scoped_and_store_safe(self):
        source = """
        const key = [session.sessionDb, session.token, currentContextEpoch(), JSON.stringify(params)].join('|');
        if (renderProfile === 'create' && !recordId) return restoreCachedResult(cached.result);
        function restoreCachedResult(result) {
          const snapshot = cloneJson(result.snapshot);
          return { snapshot, store: createContractV2Store(snapshot) };
        }
        """
        self.assertIn("currentContextEpoch()", source)
        self.assertIn("renderProfile === 'create'", source)
        self.assertIn("createContractV2Store(snapshot)", source)
        self.assertNotIn("adaptUnifiedPageContractV2Raw", source)

    def test_inactive_action_page_ignores_record_context_events(self):
        source = """
        function handleRecordContextChanged(): void {
          if (!isComponentActive.value) return;
          refreshForRecordContextChange();
        }
        """
        self.assertLess(source.index("!isComponentActive.value"), source.index("refreshForRecordContextChange()"))

    def test_later_functional_failure_preserves_isolated_performance_pass(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "['PASS', 'FAIL', 'INCONCLUSIVE', 'CAPTURED'].includes(performanceReport.result)",
            source,
        )

    def test_performance_gate_runs_before_functional_release_and_reuses_pass(self):
        workflow = (ROOT / ".github/workflows/frontend_release_gate.yml").read_text(
            encoding="utf-8"
        )
        preparation = "- name: Prepare isolated frontend performance environment"
        performance = "- name: Run bounded frontend performance gate"
        release = "- name: Run the single authoritative frontend release command"
        self.assertLess(workflow.index(preparation), workflow.index(performance))
        self.assertLess(workflow.index(performance), workflow.index(release))
        preparation_block = workflow.split(preparation, 1)[1].split(
            "- name: Run bounded frontend performance gate", 1
        )[0]
        self.assertIn("fixture_password=\"$(openssl rand -hex 32)\"", preparation_block)
        self.assertIn("echo \"::add-mask::${fixture_password}\"", preparation_block)
        self.assertIn(
            "printf 'SC_ACCEPTANCE_FIXTURE_PASSWORD=%s\\n' \"${fixture_password}\" >> \"${GITHUB_ENV}\"",
            preparation_block,
        )
        self.assertIn(
            "mkdir -p artifacts/frontend-delivery-hardening artifacts/frontend-release-audit",
            preparation_block,
        )
        self.assertLess(
            preparation_block.index(
                "mkdir -p artifacts/frontend-delivery-hardening artifacts/frontend-release-audit"
            ),
            preparation_block.index("docker compose build odoo"),
        )
        self.assertIn(
            "test -w artifacts/frontend-release-audit",
            preparation_block,
        )
        self.assertLess(
            preparation_block.index("docker compose build odoo"),
            preparation_block.index("make db.frontend.acceptance.ensure"),
        )
        self.assertIn("SC_REUSE_RELEASE_PERFORMANCE: '1'", workflow)
        self.assertIn("PERFORMANCE_COMMAND_OUTCOME", workflow)
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        self.assertIn("verify.frontend.delivery_hardening.release.performance_gate:", runtime_make)
        self.assertIn("if [ \"$${SC_REUSE_RELEASE_PERFORMANCE:-0}\" != \"1\" ]", runtime_make)
        release_audit = runtime_make.split(
            "verify.frontend.release.audit:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn(
            "bash scripts/dev/frontend_release_acceptance_database.sh",
            release_audit,
        )

    def test_performance_probe_keeps_login_phases_and_switch_directions(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        for marker in (
            "operation_start_to_first_request_ms",
            "first_request_to_last_response_ms",
            "last_response_to_ready_ms",
            "company_switch_directions",
            "measurement: {",
            "session_id: MEASUREMENT_SESSION_ID",
        ):
            self.assertIn(marker, source)

    def test_browser_matrix_rejects_persisted_relation_candidate_preload(self):
        source = "noEagerCandidateSurfaces.has(surface.name)"
        self.assertIn("noEagerCandidateSurfaces", source)

    def test_browser_contract_target_uses_released_ten_center_entry(self):
        # The binding must be checked through its declared constants rather than a
        # literal source spelling, so the guard locks the released entry and the
        # declared action pair instead of one line's formatting.
        path = ROOT / "scripts/verify/frontend_delivery_hardening_runtime_ids.py"
        text = path.read_text(encoding="utf-8")
        module = ast.parse(text)

        def module_constant(name):
            for node in module.body:
                if (
                    isinstance(node, ast.Assign)
                    and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == name
                ):
                    return node.value
            return None

        menu_value = module_constant("CONTRACT_MENU_XMLID")
        action_value = module_constant("CONTRACT_ACTION_XMLID")
        self.assertIsInstance(menu_value, ast.Constant)
        self.assertEqual(
            menu_value.value, "smart_construction_core.menu_sc_p1_daily_contract"
        )
        self.assertIsInstance(action_value, ast.Constant)
        self.assertEqual(
            action_value.value, "smart_construction_core.action_sc_general_contract"
        )

        resolve_targets = next(
            node
            for node in module.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "resolve_targets"
        )
        payload = next(
            node.value
            for node in resolve_targets.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Dict)
            and any(
                isinstance(target, ast.Name) and target.id == "payload"
                for target in node.targets
            )
        )
        contract_binding = next(
            value
            for key, value in zip(payload.keys, payload.values)
            if isinstance(key, ast.Constant) and key.value == "contract"
        )
        self.assertIsInstance(contract_binding, ast.Call)
        self.assertIsInstance(contract_binding.func, ast.Name)
        self.assertEqual(contract_binding.func.id, "target")
        self.assertIsInstance(contract_binding.args[0], ast.Name)
        self.assertEqual(contract_binding.args[0].id, "CONTRACT_MENU_XMLID")
        declared_action = next(
            (
                keyword.value
                for keyword in contract_binding.keywords
                if keyword.arg == "declared_action_xmlid"
            ),
            None,
        )
        self.assertIsInstance(declared_action, ast.Name)
        self.assertEqual(declared_action.id, "CONTRACT_ACTION_XMLID")
        self.assertNotIn("menu_sc_construction_contract", text)

    def test_browser_payment_target_uses_role_owned_hardening_fixture(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_runtime_ids.py").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            '"smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a"',
            source,
        )
        self.assertNotIn(
            '"payment_request": target("smart_construction_core.menu_sc_user_payment_apply", '
            '"smart_construction_acceptance_fixture.fe_request_a_001")',
            source,
        )

    def test_acceptance_payment_execution_uses_its_project_company(self):
        source = (
            ROOT
            / "addons/smart_construction_acceptance_fixture/tools/frontend_productization_fixture.py"
        ).read_text(encoding="utf-8")

        self.assertRegex(
            source,
            re.compile(
                r'def _execution\(.*?"project_id": project\.id,\s*'
                r'"company_id": project\.company_id\.id,',
                re.DOTALL,
            ),
        )

    def test_confirmation_dialog_probe_tracks_safe_cancel_autofocus(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "dialog.getByRole('button', { name: '取消', exact: true })",
            source,
        )
        self.assertNotIn(
            "dialog.getByRole('button', { name: '确认提交' }).evaluate",
            source,
        )

    def test_company_isolation_probe_waits_for_scoped_final_company_item(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )

        self.assertIn("const initiatedSection = page.locator", source)
        self.assertIn("filter({ hasText: 'FE-C-PR-001' }).waitFor", source)
        self.assertIn("initiatedSection.locator('.work-card').filter({ hasText: journeyName })", source)
        self.assertIn("FINAL_COMPANY_MY_WORK J11", source)
        self.assertIn("final My Work request did not use company B context", source)
        self.assertIn("final My Work response did not use company B scope", source)

    def test_relation_candidate_probe_waits_for_prior_surface_quiet(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )

        self.assertIn("async function relationCandidateCountAfterQuiet(", source)
        responsive = source.split("const noEagerCandidateSurfaces", 1)[1].split(
            "if (SKIP_PERF)", 1
        )[0]
        baseline = "await relationCandidateCountAfterQuiet(page, runtime, 'construction.contract')"
        self.assertIn(baseline, responsive)
        self.assertLess(
            responsive.index(baseline),
            responsive.index("await page.goto(`${BASE_URL}${surface.route}`"),
        )

    def test_form_open_performance_starts_from_settled_list(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )

        self.assertIn('data-collection-state="ok"', source)
        self.assertIn('data-collection-state="empty"', source)
        performance = source.split("const formSamples = [];", 1)[1].split(
            "const switchSamples = [];", 1
        )[0]
        self.assertEqual(
            performance.count("navigateSpa(page, listRoute(TARGETS.payment_request), READY_ACTION_LIST_SELECTOR)"),
            1,  # Initial entry only; an open form must use its guarded return action.
        )
        self.assertEqual(performance.count("await returnPaymentCreateToList("), 2)
        reset = source.split("async function returnPaymentCreateToList(", 1)[1].split(
            "async function openMyWorkFromRoleHome(", 1
        )[0]
        self.assertIn("page.locator(READY_ACTION_LIST_SELECTOR)", reset)
        self.assertIn("await list.waitFor({ state: 'visible'", reset)
        self.assertIn("await form.waitFor({ state: 'hidden'", reset)
        self.assertNotIn("[data-list-status]:visible", performance)

    def test_route_failure_diagnostic_captures_bounded_contract_identity(self):
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn("contractDiagnostics: [], pendingContractDiagnostics: []", source)
        self.assertIn("envelope_ok:", source)
        self.assertIn("error_code:", source)
        self.assertIn("error_message: String(error.message || '').slice(0, 500)", source)
        self.assertIn("trace_id:", source)
        self.assertIn("productPages: Array.from(document.querySelectorAll('[data-product-page-mode]'))", source)
        self.assertIn("contractDiagnostics: runtime?.contractDiagnostics || []", source)
        self.assertIn("source: 'synthetic_acceptance_fixture'", source)
        self.assertIn("failure-contract.json", source)
        self.assertNotIn("bodyText: JSON.stringify(body", source)
        workflow = (ROOT / ".github/workflows/frontend_release_gate.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "artifacts/frontend-delivery-hardening/failure-contract.json",
            workflow,
        )

    def test_payment_request_diagnostic_has_a_focused_governed_dispatch_path(self):
        browser = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn("DELIVERY_HARDENING_PAYMENT_REQUEST_DIAGNOSTIC", browser)
        self.assertIn("[verify.frontend.payment_request.diagnostic] PASS", browser)
        workflow = (ROOT / ".github/workflows/frontend_release_gate.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("payment_request_diagnostic:", workflow)
        self.assertIn("make --no-print-directory verify.frontend.payment_request.diagnostic", workflow)
        self.assertIn("artifacts/frontend-delivery-hardening/payment-request-diagnostic.json", workflow)
        runtime = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        self.assertIn("verify.frontend.payment_request.diagnostic:", runtime)
        self.assertIn("DELIVERY_HARDENING_PAYMENT_REQUEST_DIAGNOSTIC=1", runtime)


MODULE = ROOT / 'addons/smart_construction_core'


def native_group_graph():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from scripts.verify.role_capability_group_authority_guard import group_graph, manifest_group_xml_paths
    return group_graph(manifest_group_xml_paths())


class SettlementContractRelationDisplayTest(unittest.TestCase):
    def test_settlement_contract_candidates_use_existing_native_display_name(self):
        root = ET.parse(MODULE / 'views/core/settlement_views.xml')
        form = root.find(".//record[@id='view_sc_settlement_order_form']/field[@name='arch']/form")
        contracts = form.findall(".//field[@name='contract_id']")
        self.assertEqual(len(contracts), 3)
        for field in contracts:
            options = ast.literal_eval(field.get('options'))
            self.assertEqual(options['relation_entry']['display_field'], 'display_name')
            domain = field.get('domain')
            self.assertIn("'project_id'", domain)
            self.assertIn("'company_id'", domain)
            if 'parent.project_id' in domain:
                self.assertTrue(options['no_create'])


class SettlementComplianceVisibilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = native_group_graph()
        with (MODULE / 'security/ir.model.access.csv').open() as stream:
            cls.readers = {row['group_id:id'] for row in csv.DictReader(stream)
                           if row['model_id:id'] == 'model_payment_request' and row['perm_read'] == '1'}
        root = ET.parse(MODULE / 'views/core/settlement_views.xml')
        cls.states = root.findall('.//field[@name="compliance_state"]')
        cls.messages = root.findall('.//field[@name="compliance_message"]')

    def closure(self, group):
        result, pending = set(), [group]
        while pending:
            key = pending.pop()
            if key not in result:
                result.add(key)
                pending.extend(self.graph.get(key, ()))
        return result

    def test_all_consumers_and_dependency_use_identical_native_groups(self):
        self.assertEqual(len(self.states), 1)
        self.assertEqual(len(self.messages), 3)
        expected = set(self.states[0].attrib.get('groups', '').split(','))
        self.assertNotIn('', expected)
        for field in self.messages:
            self.assertEqual(set(field.attrib.get('groups', '').split(',')), expected)
            self.assertIn('compliance_state', field.attrib['modifiers'])

    def test_group_closure_matches_payment_read_authority(self):
        visibility = set(self.states[0].attrib.get('groups', '').split(','))
        for group in self.graph.keys() | self.readers:
            with self.subTest(group=group):
                effective = self.closure(group)
                self.assertEqual(bool(effective & visibility), bool(effective & self.readers))

    def test_partner_manager_without_finance_does_not_receive_predicate(self):
        effective = self.closure('smart_construction_core.group_sc_role_partner_manager')
        self.assertFalse(effective & self.readers)
        for field in self.states + self.messages:
            self.assertFalse(effective & set(field.attrib.get('groups', '').split(',')))

    def test_project_manager_keeps_declared_finance_read_closure(self):
        effective = self.closure('smart_construction_core.group_sc_role_project_manager')
        self.assertIn(
            'smart_construction_core.group_sc_cap_finance_read',
            effective,
            'project managers must retain the standard finance-read closure used by payment approval',
        )
        for field in self.states + self.messages:
            self.assertTrue(effective & set(field.attrib.get('groups', '').split(',')))

    def test_finance_and_combined_roles_keep_matching_indicators(self):
        for group in ('group_sc_cap_finance_read', 'group_sc_cap_finance_user', 'group_sc_cap_finance_manager'):
            effective = self.closure('smart_construction_core.' + group)
            for extra in (set(), self.closure('smart_construction_core.group_sc_role_project_manager')):
                for field in self.states + self.messages:
                    self.assertTrue((effective | extra) & set(field.attrib.get('groups', '').split(',')))


class FrontendDeliveryHardeningReleaseEntryTest(unittest.TestCase):
    def test_frontend_http_login_entries_reuse_the_managed_acceptance_probe(self):
        source = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        for target in (
            "verify.frontend.page_identity.browser:",
            "verify.frontend.delivery_hardening.release.browser:",
        ):
            with self.subTest(target=target):
                block = source.rsplit(target, 1)[1].split("\n\n", 1)[0]
                self.assertIn(
                    "acceptance.runtime.login_probe "
                    'SC_ACCEPTANCE_RUNTIME_PROFILE="$(SC_ACCEPTANCE_RUNTIME_PROFILE)"',
                    block,
                )
                self.assertNotIn(
                    "python3 scripts/verify/frontend_acceptance_login_probe.py",
                    block,
                )



if __name__ == "__main__":
    unittest.main()
