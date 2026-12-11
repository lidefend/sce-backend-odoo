import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  matchesNumericBaseline, normalizeNumericValue, numericInputText, numericOnchangeValue, numericWriteValue,
  type NumericFieldPolicy,
} from '../src/pages/contract/numericField';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';
import { buildRelationWriteCommands, normalizeLineValue, relationWriteColumns } from '../src/pages/contract/relationPersistence';

const integer: NumericFieldPolicy = { type: 'integer', label: '件数' };
const decimal: NumericFieldPolicy = { type: 'float', label: '工程量' };
const money: NumericFieldPolicy = { type: 'monetary', label: '申请金额', digits: [7, 2] };

test('keeps missing values, explicit clears and an entered zero distinct', () => {
  assert.equal(normalizeNumericValue(undefined, money), undefined);
  assert.equal(normalizeNumericValue(null, money), undefined);
  assert.equal(normalizeNumericValue('', money), false);
  assert.equal(normalizeNumericValue('   ', money), false);
  assert.equal(normalizeNumericValue('0', money), 0);
  assert.equal(numericWriteValue('', 12, money, 'write'), false);
  assert.equal(numericWriteValue(null, undefined, money, 'create'), undefined);
  assert.equal(numericWriteValue('', undefined, money, 'create'), false);
  assert.equal(numericWriteValue('0', undefined, money, 'create'), 0);
});

test('allows signed safe integers and rejects fractions and unsafe integers', () => {
  assert.equal(normalizeNumericValue('-012', integer), -12);
  assert.equal(normalizeNumericValue('001.00', integer), 1);
  assert.equal(normalizeNumericValue(String(Number.MAX_SAFE_INTEGER), integer), Number.MAX_SAFE_INTEGER);
  for (const value of ['2.5', 2.5, '9007199254740992', '9007199254740993', true, Infinity]) {
    assert.throws(() => normalizeNumericValue(value, integer), /有效的整数|数值范围/);
  }
});

test('rejects incomplete, prefixed and malformed number input before transport', () => {
  for (const value of ['-', '.', '+.', '1.2.3', '0x10', 'NaN', '1e2', '1,234', ['3'], { amount: 3 }]) {
    assert.throws(() => normalizeNumericValue(value, decimal), /有效的数值/);
  }
  assert.equal(normalizeNumericValue('-.25', decimal), -0.25);
  assert.equal(normalizeNumericValue('1.', decimal), 1);
});

test('enforces the declared integer and fraction budgets without rounding', () => {
  assert.equal(normalizeNumericValue('-99999.99', money), -99999.99);
  assert.equal(normalizeNumericValue('12.3400', money), 12.34);
  assert.throws(() => normalizeNumericValue('12.345', money), /5 位整数和 2 位小数/);
  assert.throws(() => normalizeNumericValue('100000.01', money), /5 位整数和 2 位小数/);
  assert.equal(normalizeNumericValue('0.123', { ...money, digits: [3, 3] }), 0.123);
  assert.throws(() => normalizeNumericValue('1', { ...money, digits: [3, 3] }), /0 位整数/);
});

test('honors a zero scale and does not guess a scale when it is absent', () => {
  const wholeCurrency = { ...money, digits: [16, 0] };
  assert.equal(normalizeNumericValue('7.0', wholeCurrency), 7);
  assert.throws(() => normalizeNumericValue('7.1', wholeCurrency), /0 位小数/);
  assert.equal(normalizeNumericValue('7.125', { ...money, digits: undefined }), 7.125);
  for (const digits of [null, [6, 7], ['7', 2], [7, 2.5], [7, 2, 1]]) {
    assert.throws(() => normalizeNumericValue('7', { ...money, digits }), /精度声明无效/);
  }
});

test('prevents decimal JSON precision loss and preserves small numeric receipts', () => {
  assert.throws(() => normalizeNumericValue('99999999999999.99', { ...money, digits: [16, 2] }), /数值范围/);
  assert.throws(() => normalizeNumericValue('0.30000000000000000001', decimal), /数值范围/);
  assert.equal(normalizeNumericValue(1e-7, decimal), 1e-7);
  assert.equal(numericInputText(1e-7), '0.0000001');
  assert.equal(numericInputText(false), '');
  assert.equal(numericInputText('-'), '-');
});

test('onchange and save distinguish invalid input, historical values and a true no-op', () => {
  assert.equal(numericOnchangeValue('01.20', 2, money), 1.2);
  assert.equal(numericOnchangeValue('', 2, money), false);
  assert.equal(numericOnchangeValue(1.234, 1.234, money), 1.234);
  assert.throws(() => numericOnchangeValue('1.234', 2, money), /2 位小数/);
  assert.equal(numericWriteValue('01.20', 1.2, money, 'write'), undefined);
  assert.equal(numericWriteValue('12.34', 'invalid historical number', money, 'write'), 12.34);
  assert.throws(() => numericWriteValue('', 2, { ...money, required: true }, 'write'), /请填写/);
  assert.equal(numericWriteValue(0, null, { ...money, required: true }, 'create'), 0);
  assert.equal(matchesNumericBaseline(12.34, '12.3400', money), true);
});

test('parent save serializes typed numbers and clears without changing the draft', () => {
  const read = { op: 'read', model: 'payment.request', ids: [9], fields: ['id', 'amount', 'count', 'note'] };
  const row = { id: 9, amount: 50, count: 2, note: '原值' };
  const baseline = captureRecordPersistence(read, {}, row);
  const fields = new Map([['amount', 'monetary'], ['count', 'integer'], ['note', 'char']]);
  const policies = new Map([['amount', money], ['count', integer]]);
  const draft = { ...row, amount: '', count: '-12', note: '变更' };
  const save = (data: Record<string, unknown>) => buildMobilePersistence(
    baseline, 'write', 'payment.request', 9, data, fields, {}, new Set(), new Map(), policies,
  );
  assert.deepEqual(save(draft)?.vals, { amount: false, count: -12, note: '变更' });
  assert.throws(() => save({ ...draft, amount: '0.123' }), /2 位小数/);
  assert.equal(draft.amount, '');
});

test('child commands consume the same declared precision, numeric identity and clear value', () => {
  const writeColumns = relationWriteColumns({ tree: { columns: ['amount'] },
    fields: { amount: { type: 'monetary', string: '明细金额', digits: [5, 0] } } });
  assert.deepEqual(writeColumns[0].digits, [5, 0]);
  assert.equal(normalizeLineValue('125', writeColumns[0]), 125);
  assert.throws(() => normalizeLineValue('125.5', writeColumns[0]), /0 位小数/);
  const binding = {
    fieldCode: 'line_ids', dataKey: 'lines', fieldType: 'one2many', canWrite: true,
    editPolicy: { create: true, edit: true, remove: false }, writeColumns,
  };
  const build = (amount: unknown) => buildRelationWriteCommands({
    original: { lines: [{ id: 12, amount: 7.25 }] }, draft: { lines: [{ id: 12, amount }] },
    parent: { line_ids: [12] }, creating: false, bindings: [binding], membership: new Map(),
  });
  assert.throws(() => build(''), /清空值缺少类型声明/);
  assert.deepEqual(build(false), { line_ids: [[1, 12, { amount: false }]] });
  assert.deepEqual(build('8'), { line_ids: [[1, 12, { amount: 8 }]] });
});
