import assert from 'node:assert/strict';
import {
  formatProductMyWorkFact,
  productMyWorkIdentityDisplay,
  productMyWorkTaskFacts,
} from '../../frontend/apps/web/src/app/presentation/productMyWorkPresentation.ts';
import type { ProductMyWorkFact } from '../../frontend/apps/web/src/api/myWork.ts';

const amount: ProductMyWorkFact = {
  key: 'amount',
  label: '金额',
  display_role: 'money',
  money: {
    value: 10000,
    currency: 'CNY',
    currency_symbol: '¥',
    digits: 2,
  },
};

const project: ProductMyWorkFact = {
  key: 'project',
  label: '项目',
  value: '支付台账项目',
  display_role: 'text',
};

const documentDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'document');
try {
  for (const { locale, formattedAmount } of [
    { locale: 'zh-CN', formattedAmount: '¥10,000.00' },
    { locale: 'en-US', formattedAmount: 'CN¥10,000.00' },
  ]) {
    Object.defineProperty(globalThis, 'document', {
      configurable: true,
      value: { documentElement: { lang: locale } },
    });
    const identity = `付款申请 / 支付台账项目 / 德阳蓉钢供应链有限公司 / ${formattedAmount} / PRQ-2026-004`;
    assert.equal(
      productMyWorkIdentityDisplay(identity, amount),
      '付款申请 / 支付台账项目 / 德阳蓉钢供应链有限公司 / PRQ-2026-004',
      `the amount present in the authoritative identity is removed for ${locale}`,
    );
    assert.equal(
      productMyWorkIdentityDisplay('付款申请 / PRQ-2026-004', amount),
      '付款申请 / PRQ-2026-004',
      'an amount absent from the identity must not trigger string rewriting',
    );
    assert.equal(
      productMyWorkIdentityDisplay(identity, { ...amount, money: { ...amount.money!, value: 20000 } }),
      identity,
      'only the exact contract-provided amount is de-duplicated',
    );
  }
} finally {
  if (documentDescriptor) Object.defineProperty(globalThis, 'document', documentDescriptor);
  else Reflect.deleteProperty(globalThis, 'document');
}

assert.deepEqual(
  productMyWorkTaskFacts([project, amount], true).map((fact) => fact.key),
  ['project'],
  'an explicit amount chip owns the money presentation',
);

assert.deepEqual(
  productMyWorkTaskFacts([project, amount], false).map((fact) => fact.key),
  ['project', 'amount'],
  'money remains in facts when no amount chip is rendered',
);

assert.throws(
  () => formatProductMyWorkFact({ ...amount, money: { ...amount.money!, digits: undefined } }),
  { name: 'ContractGapError' },
  'my-work money facts cannot use a frontend precision fallback',
);

console.log('[OK] FE-POLISH-B1 presentation unit: 9 cases');
