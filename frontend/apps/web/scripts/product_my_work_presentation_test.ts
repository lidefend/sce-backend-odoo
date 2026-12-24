import assert from 'node:assert/strict';
import { workItemActionOrigin } from '../src/app/contracts/v2/pageEntry';
import {
  formatProductMyWorkFact,
  partitionProductMyWorkFacts,
  productMyWorkSearchMatches,
  resolveProductMyWorkDetail,
} from '../src/app/presentation/productMyWorkPresentation.ts';

const paymentScene = 'entry.smart_construction_core.menu_sc_user_payment_apply';
const paymentTarget = { scene_key: paymentScene, record_id: 14, route: '/r/payment.request/14', model: 'payment.request' };
assert.deepEqual(resolveProductMyWorkDetail({ target: paymentTarget }), {
  recordId: 14,
  route: `/p/${paymentScene}?record_id=14`,
});
assert.equal(resolveProductMyWorkDetail({ scene_key: paymentScene, target: { ...paymentTarget, scene_key: undefined } })?.recordId, 14);
assert.equal(resolveProductMyWorkDetail({ scene_key: 'entry.other', target: paymentTarget }), null);
for (const scene_key of ['', ' ', '/p/other', 'entry.site?record_id=14']) {
  assert.equal(resolveProductMyWorkDetail({ target: { ...paymentTarget, scene_key } }), null);
}
for (const record_id of [undefined, null, 0, -1, 1.5, -0.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1, true, [], '0x42']) {
  assert.equal(resolveProductMyWorkDetail({
    target: { ...paymentTarget, record_id: record_id as number },
  }), null, `invalid record id: ${String(record_id)}`);
}
assert.equal(resolveProductMyWorkDetail({
  target: { ...paymentTarget, record_id: '14' as unknown as number },
})?.recordId, 14);

const approvalTarget = { ...paymentTarget, work_item_origin: { source: 'tier.review', id: 17 } };
assert.deepEqual(resolveProductMyWorkDetail({ target: approvalTarget }), {
  recordId: 14,
  route: `/p/${paymentScene}?record_id=14&work_item_source=tier.review&work_item_id=17`,
});
const approvalRoute = resolveProductMyWorkDetail({ target: approvalTarget })!.route;
const approvalQuery = Object.fromEntries(new URL(approvalRoute, 'https://fixture.invalid').searchParams);
assert.deepEqual(workItemActionOrigin(approvalQuery), approvalTarget.work_item_origin);
assert.equal(resolveProductMyWorkDetail({ target: { ...approvalTarget, scene_key: '' } }), null);
assert.equal(resolveProductMyWorkDetail({
  target: { ...approvalTarget, work_item_origin: { source: 'tier.review', id: 0 } },
}), null);

const facts = [
  { key: 'project', label: '项目', value: '城市更新项目', field_group: 'business', display_role: 'text' },
  { key: 'amount', label: '申请金额', field_group: 'business', display_role: 'money', money: { value: 50, currency: 'CNY', currency_symbol: '¥', digits: 2 } },
  { key: 'partner', label: '收款单位', value: '示例供应商', field_group: 'business', display_role: 'text' },
  { key: 'created_at', label: '创建时间', value: '2026-09-09T08:30:45', field_group: 'audit', display_role: 'datetime' },
] as const;

assert.match(formatProductMyWorkFact(facts[1], '', 'zh-CN'), /^(?:CN)?¥50\.00$/);
assert.equal(formatProductMyWorkFact(facts[3]), '2026-09-09 08:30');
const previousDocument = Object.getOwnPropertyDescriptor(globalThis, 'document');
Object.defineProperty(globalThis, 'document', {
  configurable: true,
  value: { documentElement: { lang: 'de-DE' } },
});
try {
  assert.equal(
    formatProductMyWorkFact(facts[1]),
    formatProductMyWorkFact(facts[1], '', 'de-DE'),
    'My Work values must use the runtime locale when no locale is supplied',
  );
} finally {
  if (previousDocument) Object.defineProperty(globalThis, 'document', previousDocument);
  else Reflect.deleteProperty(globalThis, 'document');
}
assert.equal(productMyWorkSearchMatches('Approval Request', 'approval', 'en-US'), true);
assert.equal(
  productMyWorkSearchMatches('I', 'i', 'tr-TR'),
  false,
  'My Work search must use the runtime locale case-folding rules',
);
assert.equal(productMyWorkSearchMatches('I', 'ı', 'tr-TR'), true);
assert.equal(productMyWorkSearchMatches('anything', '   ', 'en-US'), true);

const presentation = partitionProductMyWorkFacts([...facts], 2);
assert.deepEqual(presentation.primary.map((entry) => entry.fact.key), ['project', 'amount']);
assert.deepEqual(presentation.supplementary.map((entry) => entry.fact.key), ['partner', 'created_at']);
assert.equal(
  presentation.primary.some((entry) => entry.fact.display_role === 'money'),
  true,
  'the authoritative money fact must remain in the compact summary even when it is not first',
);
assert.equal(
  [...presentation.primary, ...presentation.supplementary].length,
  facts.length,
  'progressive disclosure must keep every contract fact accessible',
);

console.log('[product_my_work_presentation_test] PASS cases=9');
