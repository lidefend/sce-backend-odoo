import assert from 'node:assert/strict';
import { test } from 'node:test';
import { attachmentFieldText, isAttachmentField } from '../src/pages/contract/attachmentField';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';
import { relationWriteColumns } from '../src/pages/contract/relationPersistence';

test('uses native binary and the exact attachment comodel to keep ordinary relations separate', () => {
  assert.equal(isAttachmentField('binary'), true);
  assert.equal(isAttachmentField('many2many', 'ir.attachment'), true);
  assert.equal(isAttachmentField('many2one', 'ir.attachment'), true);
  assert.equal(isAttachmentField('many2many', 'res.users'), false);
  assert.equal(isAttachmentField('char', 'x.ir.attachment'), false);
});

test('renders the declared filename from the same record without rendering the binary payload', () => {
  const binary = 'QUJD'.repeat(20_000);
  const read = (record: Record<string, unknown>, filename = 'file_name') =>
    attachmentFieldText('binary', 'file_data', filename, record);
  assert.equal(read({ file_data: binary, file_name: '附件.xlsx', name: '记录名' }), '附件.xlsx');
  assert.equal(read({ file_data: binary, filename: '其它文件.xlsx' }), '已附文件');
  assert.equal(read({ file_data: binary }, 'file_data'), '已附文件');
  assert.equal(read(Object.assign(Object.create({ file_name: '其它文件.xlsx' }), { file_data: binary })), '已附文件');
  assert.equal(read({ file_data: true }), '附件信息不可用');
  assert.equal(read({ file_data: false, file_name: '旧文件.xlsx' }), '无附件');
  assert.equal(read({ file_name: '旧文件.xlsx' }), '未提供');
});

test('uses only labels belonging to the same attachment field and current members', () => {
  const row = {
    tech_attachment_ids: [7, 2, 9, 4, 2], biz_attachment_ids: [8],
    __display_values: {
      tech_attachment_ids: [{ id: 2, label: '技术报价.pdf' }, { id: 8, label: '商务报价.pdf' }, { id: 9, label: '技术方案.pdf' }],
      biz_attachment_ids: [{ id: 7, label: '技术图纸.pdf' }],
      attachment_ids: [{ id: 7, label: '无关来源.pdf' }],
    },
  };
  assert.equal(attachmentFieldText('many2many', 'tech_attachment_ids', '', row), '技术报价.pdf、技术方案.pdf（4 份附件）');
  assert.equal(attachmentFieldText('many2many', 'biz_attachment_ids', '', row), '1 份附件');
});

test('keeps empty, unread and untyped legacy attachment values distinct', () => {
  const read = (attachments: unknown) => attachmentFieldText('many2many', 'attachments', '', { attachments });
  assert.equal(read(undefined), '未提供');
  assert.equal(read([]), '无附件');
  assert.equal(read(false), '无附件');
  assert.equal(read([3, 4]), '2 份附件');
  assert.equal(read(['资料.pdf | /web/content/3?download=true']), '附件信息不可用');
  assert.equal(read([3, -4]), '附件信息不可用');
  assert.equal(read([{ id: 3, label: '资料.pdf' }]), '附件信息不可用');
  assert.equal(attachmentFieldText('many2one', 'attachment', '', { attachment: [3, '资料.pdf'] }), '资料.pdf');
  assert.equal(attachmentFieldText('many2one', 'attachment', '', { attachment: [0, '资料.pdf'] }), '附件信息不可用');
});

test('excludes binary and attachment membership from generic record create and write', () => {
  const fields = ['id', 'name', 'file_data', 'attachment_id', 'attachment_ids'];
  const row = { id: 7, name: '初始', file_data: 'QUJD', attachment_id: false, attachment_ids: [2] };
  const draft = { ...row, name: '修改', file_data: 'REVG', attachment_id: 5, attachment_ids: [2, 3] };
  const types = new Map([['name', 'char'], ['file_data', 'binary'], ['attachment_id', 'many2one'], ['attachment_ids', 'many2many']]);
  const policies = { attachmentFields: new Set(['attachment_id', 'attachment_ids']), memberFields: new Set(['attachment_ids']) };
  const baseline = captureRecordPersistence({ op: 'read', model: 'x.record', ids: [7], fields }, {}, row);
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'x.record', 7, draft, types, {}, policies)?.vals, { name: '修改' });
  const defaults = captureRecordPersistence({ op: 'default_get', model: 'x.record', fields }, {}, {});
  assert.deepEqual(buildMobilePersistence(defaults, 'create', 'x.record', 0, draft, types, {}, policies)?.vals, { name: '修改' });
});

test('rejects attachment commands and excludes native attachment subview fields even with force_save aliases', () => {
  const baseline = captureRecordPersistence({ op: 'read', model: 'x.record', ids: [7], fields: ['attachment_ids'] }, {}, { id: 7 });
  assert.throws(() => buildMobilePersistence(baseline, 'write', 'x.record', 7, baseline.row,
    new Map([['attachment_ids', 'one2many']]), { attachment_ids: [[4, 2]] },
    { attachmentFields: new Set(['attachment_ids']) }), /明细字段缺少正式/);
  assert.deepEqual(relationWriteColumns({
    tree: { columns: [{ name: 'file_data', ttype: 'char', force_save: true }, { name: 'attachment_id', force_save: true }, 'name'] },
    fields: {
      file_data: { type: 'binary' }, attachment_id: { type: 'many2one', relation: 'ir.attachment' }, name: { type: 'char' },
    },
  }).map(column => column.name), ['name']);
});
