import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  matchesPlainScalarBaseline, normalizePlainScalarValue, plainScalarControl, plainScalarOnchangeValue, plainScalarWriteValue,
  plainTextInput, type PlainScalarPolicy,
} from '../src/pages/contract/plainScalarField';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';
import { buildRelationWriteCommands, normalizeLineValue, relationWriteColumns } from '../src/pages/contract/relationPersistence';

const flag: PlainScalarPolicy = { type: 'boolean', label: '规则有效' };
const bounded: PlainScalarPolicy = { type: 'char', label: '语言', size: 5, trim: true };
const note: PlainScalarPolicy = { type: 'text', label: '说明', trim: false };

test('admits only a compatible native plain scalar control', () => {
  assert.equal(plainScalarControl('boolean', 'checkbox'), 'switch');
  assert.equal(plainScalarControl('char', 'input'), 'input');
  assert.equal(plainScalarControl('text', 'textarea'), 'textarea');
  assert.equal(plainScalarControl('text', 'input'), 'textarea');
  for (const type of ['', 'boolean', 'html', 'json', 'properties', 'reference', 'many2one_reference', 'binary']) {
    assert.equal(plainScalarControl(type, 'input'), null);
  }
  assert.equal(plainScalarControl('char', 'checkbox'), null);
  assert.equal(plainScalarControl('boolean', 'display'), null);
});

test('keeps true, false and a missing boolean distinct', () => {
  assert.equal(normalizePlainScalarValue(true, flag), true);
  assert.equal(normalizePlainScalarValue(false, flag), false);
  assert.equal(normalizePlainScalarValue(null, flag), undefined);
  assert.equal(plainScalarWriteValue(false, true, flag, 'write'), false);
  assert.equal(plainScalarWriteValue(false, null, { ...flag, required: true }, 'create'), false);
  assert.throws(() => plainScalarWriteValue(undefined, undefined, { ...flag, required: true }, 'create'), /请填写/);
  for (const value of ['false', '0', 0, 1, [], {}]) {
    assert.throws(() => normalizePlainScalarValue(value, flag), /只接受开关状态/);
  }
});

test('trims surrounding space only when the contract says so', () => {
  assert.equal(normalizePlainScalarValue('  zh_CN  ', bounded), 'zh_CN');
  assert.equal(normalizePlainScalarValue('  note\n  detail  ', note), '  note\n  detail  ');
  assert.equal(normalizePlainScalarValue('  text  ', { ...note, trim: undefined }), '  text  ');
  assert.equal(normalizePlainScalarValue('  \n标注\n  ', { ...note, trim: true }), '标注');
  assert.throws(() => normalizePlainScalarValue('zh_CN', { ...bounded, trim: 'false' }), /空白处理声明无效/);
});

test('counts Unicode characters and leaves unconstrained multiline text intact', () => {
  assert.equal(normalizePlainScalarValue('项目📐甲乙', bounded), '项目📐甲乙');
  assert.throws(() => normalizePlainScalarValue('项目📐甲乙丙', bounded), /最多允许 5 个字符/);
  assert.throws(() => normalizePlainScalarValue('z', { ...bounded, size: '5' }), /长度声明无效/);
  const long = '保留原文\n'.repeat(80);
  assert.equal(normalizePlainScalarValue(long, note), long);
});

test('preserves missing text defaults and sends an intentional clear', () => {
  assert.equal(plainTextInput(false), '');
  assert.equal(plainScalarWriteValue('', false, note, 'create'), undefined);
  assert.equal(plainScalarWriteValue(' ', '标题', { ...note, trim: true }, 'write'), '');
  assert.equal(plainScalarWriteValue('', '标题', note, 'write'), '');
  assert.equal(plainScalarWriteValue(undefined, undefined, note, 'create'), undefined);
  assert.throws(() => plainScalarWriteValue(' ', '标题', { ...bounded, required: true }, 'write'), /请填写/);
  assert.equal(matchesPlainScalarBaseline('', false, 'char'), true);
  assert.equal(matchesPlainScalarBaseline(false, null, 'boolean'), false);
});

test('preserves untouched server text and refuses malformed edits during onchange', () => {
  assert.equal(plainScalarOnchangeValue(' historical text  ', ' historical text  ', bounded), ' historical text  ');
  assert.equal(plainScalarOnchangeValue('false', 'false', flag), undefined);
  assert.equal(plainScalarOnchangeValue(false, true, flag), false);
  assert.throws(() => plainScalarOnchangeValue({ name: 'not text' }, 'original', note), /只接受文本/);
  assert.throws(() => plainScalarOnchangeValue('false', true, flag), /只接受开关状态/);
});

const read = { op: 'read', model: 'x.record', ids: [7], fields: ['id', 'lang', 'enabled', 'note'] };
const fields = new Map([['lang', 'char'], ['enabled', 'boolean'], ['note', 'text']]);
const policies = { plainScalars: new Map([['lang', bounded], ['enabled', flag], ['note', note]]) };

test('writes trimmed text and explicit false while keeping drafts intact after rejection', () => {
  const row = { id: 7, lang: 'en_US', enabled: true, note: false };
  const baseline = captureRecordPersistence(read, {}, row);
  const save = (draft: Record<string, unknown>) => buildMobilePersistence(baseline, 'write', 'x.record', 7, draft, fields, {}, policies);
  const draft = { ...row, lang: ' zh_CN ', enabled: false, note: '第一行\n第二行' };
  assert.deepEqual(save(draft)?.vals, { lang: 'zh_CN', enabled: false, note: '第一行\n第二行' });
  const rejected = { ...draft, lang: 'too long' };
  assert.throws(() => save(rejected), /最多允许 5 个字符/);
  assert.equal(rejected.lang, 'too long');
  assert.equal(draft.lang, ' zh_CN ');
});

test('does not resend historical invalid booleans or large legacy text when saving another field', () => {
  const row = { id: 7, lang: 'long legacy value', enabled: 'false', note: '旧说明' };
  const baseline = captureRecordPersistence(read, {}, row);
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'x.record', 7, { ...row, note: '新说明' }, fields, {}, policies)?.vals,
    { note: '新说明' });
});

test('consumes the same text declarations for one-to-many draft rows', () => {
  const writeColumns = relationWriteColumns({ tree: { columns: ['name', 'note'] }, fields: {
    name: { type: 'char', size: 5, trim: true }, note: { type: 'text', trim: false },
  } });
  assert.deepEqual(writeColumns.map(column => [column.size, column.trim]), [[5, true], [undefined, false]]);
  assert.throws(() => normalizeLineValue('项目📐甲乙丙', writeColumns[0]), /最多允许 5 个字符/);
  const old = { id: 1, name: '项目', note: false };
  const commands = buildRelationWriteCommands({
    original: { lines: [old] }, draft: { lines: [{ ...old, name: ' 项目 ', note: '  原文\n保留  ' }] },
    parent: { line_ids: [1] }, creating: false, membership: new Map(), bindings: [{
      fieldCode: 'line_ids', dataKey: 'lines', fieldType: 'one2many', canWrite: true,
      editPolicy: { create: true, edit: true, remove: false }, writeColumns,
    }],
  });
  assert.deepEqual(commands, { line_ids: [[1, 1, { note: '  原文\n保留  ' }]] });
});
